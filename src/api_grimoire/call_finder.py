import os
import re
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from .functions import (
    URL_NAME_HINT,
    SourceFile,
    WrapperRule,
    link_rules,
    open_source,
    read_method,
    read_option,
    route_of,
)
from .models import Call
from .source_text import (
    CALL_MARK,
    PARAMETER_MARK,
    SLOT,
    balanced_literal,
    parse_object,
    scan_arguments,
    unwrap_encoder,
)

SOURCE_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".dart", ".kt", ".swift", ".java", ".py")
SKIPPED_FOLDERS = {
    "node_modules", "generated", ".git", "build", "dist", "__pycache__", ".dart_tool",
    "test", "tests", "__tests__",
}
MAX_FILE_BYTES = 1_500_000
IGNORE_MARK = "grimoire-ignore"

VERB_CALL = re.compile(r"\.(get|post|put|patch|delete)\s*(?:<[^>()]*>)?\s*\(")
FETCH_CALL = re.compile(r"(?<![\w$.])fetch\s*\(")
REQUEST_CALL = re.compile(r"(?:\.|(?<![\w$]))(?:request|ajax)\s*\(|(?<![\w$.])(?:axios|\$http|ky|got)\s*\(")
SOCKET_CALL = re.compile(r"\bnew\s+(?:WebSocket|EventSource)\s*\(|\.(?:(?:create|open)?[wW]ebSocket|(?:create|open)Socket)\s*\(")
ANNOTATION_CALL = re.compile(r"@(GET|POST|PUT|PATCH|DELETE)\s*\(\s*(?:value\s*=\s*)?\"([^\"]*)\"")
ANY_METHOD_CALL = re.compile(r"\.(\w+)\s*(?:<[^>()]*>)?\s*\(")
ANY_CALL = re.compile(r"(?<![\w$])([A-Za-z_$][\w$]*)\s*(?:<[^>()]*>)?\s*\(")
ROUTE_WORD = re.compile(r"[A-Za-z][\w-]*(?:/|$)")

BODY_KEYS = ("body", "data", "json")
QUERY_KEYS = ("params", "query", "queryParameters", "query_params")
OBJECT_PROPERTY_BUILTINS = {
    "length", "map", "filter", "forEach", "find", "reduce", "some", "every", "includes", "then", "catch",
    "finally", "status", "statusText", "headers", "ok", "json", "text", "data", "config", "request",
    "toString", "keys", "values", "entries", "push", "slice", "sort", "join", "concat", "indexOf",
}


def find_calls(
    surface: str,
    app_path: str,
    known_operation_ids: Set[str],
    ignore: List[str],
    report_root: str,
    wrappers: Optional[Dict[str, WrapperRule]] = None,
) -> List[Call]:
    """Scan one app folder. The scanner module does the same for many folders, in parallel."""
    app_name = to_report_path(app_path, report_root)
    texts = {}
    for file_path in list_source_files(app_path, ignore):
        text = read_source(file_path)
        if text is not None:
            texts[file_path] = text

    rules = {path: find_function_rules(text, os.path.splitext(path)[1]) for path, text in texts.items()}
    shared, own = link_rules(rules, wrappers or {})
    calls: List[Call] = []
    for path, text in texts.items():
        calls.extend(find_calls_in_text(text, surface, app_name, to_report_path(path, report_root), known_operation_ids,
                                        {**shared, **own.get(path, {})}, os.path.splitext(path)[1]))
    return sorted(calls, key=lambda call: (call.file, call.line))


def read_source(file_path: str) -> Optional[str]:
    try:
        if os.path.getsize(file_path) > MAX_FILE_BYTES:
            return None
        with open(file_path, encoding="utf-8", errors="replace") as source_file:
            text = source_file.read()
    except OSError:
        return None
    if looks_minified(text):
        return None
    return text


def looks_minified(text: str) -> bool:
    if len(text) < 20_000:
        return False
    return len(text) / (text.count("\n") + 1) > 400


def list_source_files(app_path: str, ignore: List[str]) -> List[str]:
    skipped = SKIPPED_FOLDERS | set(ignore)
    files = []

    for folder, subfolders, file_names in os.walk(app_path):
        subfolders[:] = sorted(name for name in subfolders if name not in skipped)
        for file_name in sorted(file_names):
            if file_name in skipped:
                continue
            if file_name.endswith(SOURCE_EXTENSIONS) and not is_test_file(file_name):
                files.append(os.path.join(folder, file_name))

    return files


def is_test_file(file_name: str) -> bool:
    return (
        ".test." in file_name
        or ".spec." in file_name
        or "_test." in file_name
        or file_name.startswith("test_")
    )


def to_report_path(path: str, report_root: str) -> str:
    try:
        return os.path.relpath(path, report_root).replace(os.sep, "/")
    except ValueError:
        return os.path.abspath(path).replace(os.sep, "/")


class FileScan:
    """Looks for calls in one file. Every pass shares the source and the calls found so far.

    rules says what the app's own functions request, see link_rules.
    """

    def __init__(self, text: str, surface: str, app: str, file: str, extension: str,
                 rules: Optional[Dict[str, WrapperRule]] = None, read_responses: bool = False):
        self.source = open_source(text, extension)
        self.masked = self.source.masked
        self.rules = rules or {}
        self.ignored_lines = lines_with_ignore_mark(text)
        self.owner = {"surface": surface, "app": app, "file": file}
        self.read_responses = read_responses
        self.definitions = {function.header for function in self.source.functions}
        self.seen: Set[int] = set()
        self.calls: List[Call] = []
        self._local_names: Optional[Set[str]] = None

    def add(self, position: int, read_response: bool = False, **details) -> None:
        if position in self.seen or inside_string(self.masked, position):
            return
        self.seen.add(position)
        line = line_number(self.masked, position)
        if line in self.ignored_lines:
            return
        if read_response and self.read_responses:
            reads = reads_after_call(self.masked, position, details.get("operation_id") is not None)
            if reads:
                details["response_reads"] = reads
        path = details.get("path")
        function = self.source.function_at(position) if path is None or "{param}" in path else None
        if function and (path or self.is_in_helper(position)):
            details["inside"] = function.name
        self.calls.append(Call(line=line, **self.owner, **details))

    def arguments(self, match) -> list:
        return scan_arguments(self.masked, match.end())[0]

    def url_of(self, arguments: list, index: int = 0):
        """The evaluated URL argument, and what it resolves to (see resolve_url)."""
        value = self.source.evaluate(*arguments[index])
        return value, resolve_url(value)

    def payload(self, arguments: list, method: Optional[str], resolved) -> dict:
        seen_through = [(self.source.look_up(text, position), position) for text, position in arguments]
        return read_payload(seen_through, method, resolved[1], self.source)

    def only_passes_path_along(self, value: Optional[str], position: int) -> bool:
        """True inside a request helper, which forwards a path it was given. The callers of the helper are checked instead."""
        return PARAMETER_MARK in (value or "") and self.is_in_helper(position)

    def is_in_helper(self, position: int) -> bool:
        function = self.source.function_at(position)
        rule = self.source.rules().get(function.start) if function else None
        return rule is not None and rule.is_helper

    def local_names(self) -> Set[str]:
        if self._local_names is None:
            self._local_names = defined_names(self.masked)
        return self._local_names

    def verb_calls(self) -> None:
        """client.get('/books') and friends."""
        for match in VERB_CALL.finditer(self.masked):
            arguments = self.arguments(match)
            if not arguments:
                continue
            value, resolved = self.url_of(arguments)
            if resolved is None:
                if is_url_variable(arguments[0][0]) or (value or "").startswith(CALL_MARK + "/"):
                    self.add(match.start())
            elif resolved != "" and not self.only_passes_path_along(value, match.start()):
                verb = match.group(1).upper()
                self.add(match.start(), read_response=True, method=verb, path=resolved[0],
                         **self.payload(arguments, verb, resolved))

    def fetch_calls(self) -> None:
        for match in FETCH_CALL.finditer(self.masked):
            arguments = [] if is_definition(self.masked, match.start()) else self.arguments(match)
            if not arguments:
                continue
            value, resolved = self.url_of(arguments)
            if not resolved:
                self.add(match.start())
            elif not self.only_passes_path_along(value, match.start()):
                method = self.option_method(arguments[1:])
                self.add(match.start(), method=method, path=resolved[0], **self.payload(arguments, method, resolved))

    def option_method(self, options: list) -> Optional[str]:
        """GET without a method option, None when there is one that cannot be read."""
        text = read_option(self.source, [option for option, _ in options], options[0][1]) if options else ""
        return read_method(text) if text else "GET"

    def request_calls(self) -> None:
        """axios({url, method}), t.request({path, method}), requests.request('GET', url), AF.request(url, method: .post)."""
        for match in REQUEST_CALL.finditer(self.masked):
            arguments = [] if match.end() - 1 in self.definitions else self.arguments(match)
            if not arguments:
                continue
            first, position = arguments[0]
            is_object = first.startswith("{")
            if is_object:
                values = dict(parse_object(first)[0])
                url = values.get("url") or values.get("path")
                if url is None:
                    continue
                method = self.option_method(arguments[:1])
                arguments = [(url, position), arguments[0]]
            elif read_method(first) and len(arguments) > 1:
                method = read_method(first)
                arguments = arguments[1:]
            else:
                method = self.option_method([option for option in arguments[1:] if re.match(r"\{|method\s*[:=]", option[0])])

            value, resolved = self.url_of(arguments)
            if self.only_passes_path_along(value, match.start()):
                continue
            if resolved:
                self.add(match.start(), method=method, path=resolved[0], **self.payload(arguments, method, resolved))
            elif is_object and resolved is None:
                self.add(match.start())

    def socket_calls(self) -> None:
        """new WebSocket(url) and new EventSource(url). Both open with a GET."""
        for match in SOCKET_CALL.finditer(self.masked):
            arguments = self.arguments(match)
            resolved = self.url_of(arguments)[1] if arguments else None
            if resolved:
                self.add(match.start(), method="GET", path=resolved[0])
            elif resolved is None and arguments and is_url_variable(arguments[0][0]):
                self.add(match.start())

    def annotation_calls(self) -> None:
        """Retrofit style: @GET("/books")."""
        for match in ANNOTATION_CALL.finditer(self.masked):
            raw_path = match.group(2)
            path = normalize_path(raw_path if raw_path.startswith("/") else "/" + raw_path)
            if path is not None:
                self.add(match.start(), method=match.group(1), path=path)

    def operation_calls(self, known_operation_ids: Set[str], clients: Optional[List[str]]) -> None:
        """api.listBooks(). The app's own function of that name decides the route. Without one the name is the operation id."""
        for match in ANY_METHOD_CALL.finditer(self.masked):
            name = match.group(1)
            rule = self.rules.get(name)
            has_route = rule is not None and not rule.is_helper
            if name not in known_operation_ids and not has_route:
                continue
            strong = is_client_receiver(self.masked, match.start(), clients)
            if has_route and strong and rule.template:
                self.follow(rule, match, only_with_text=False)
            elif name in known_operation_ids and (strong or name not in self.local_names()):
                exact = strong and is_plain_client(self.masked, match.start())
                self.add(match.start(), read_response=exact, operation_id=name, weak=not strong or has_route)

    def own_function_calls(self) -> None:
        """Calls to the app's own request helpers, like apiGet('/books'), and to functions that take a part of a route."""
        for match in ANY_CALL.finditer(self.masked):
            rule = self.rules.get(match.group(1))
            if rule is None or match.end() - 1 in self.definitions or is_definition(self.masked, match.start()):
                continue
            before = self.masked[max(0, match.start() - 5):match.start()]
            on_an_object = before.endswith(".") and before not in ("this.", "self.")
            if rule.is_helper:
                self.helper_call(rule, match)
            elif rule.template and not on_an_object:
                self.follow(rule, match, only_with_text=True)

    def helper_call(self, rule: WrapperRule, match) -> None:
        arguments = self.arguments(match)
        if len(arguments) <= rule.path_arg:
            return
        value, resolved = self.url_of(arguments, rule.path_arg)
        if self.passes_to_helper(match.start()):
            return
        if resolved is None:
            if is_url_variable(arguments[rule.path_arg][0]) or (value or "").startswith(CALL_MARK + "/"):
                self.add(match.start())
        elif resolved != "":
            method = self.wrapper_method(rule, arguments)
            self.add(match.start(), method=method, path=resolved[0], through=rule.name,
                     **self.payload(arguments, method or "GET", resolved))

    def passes_to_helper(self, position: int) -> bool:
        """A helper that calls another helper only passes the path along too."""
        function = self.source.function_at(position)
        rule = self.rules.get(function.name) if function else None
        return rule is not None and rule.is_helper

    def follow(self, rule: WrapperRule, match, only_with_text: bool) -> None:
        """A call to a function that knows its route. It is checked only when it fills in a part of that route,
        because the request inside the function is checked anyway."""
        arguments = [self.source.evaluate(*argument) for argument in self.arguments(match)]
        filled = any(
            int(index) < len(arguments) and ROUTE_WORD.match(arguments[int(index)] or "")
            for index in SLOT.findall(rule.template)
        )
        resolved = resolve_url(route_of(rule, arguments))
        if resolved and (filled or not only_with_text):
            self.add(match.start(), method=rule.method, path=resolved[0], through=rule.name, only_follows=not filled)

    def wrapper_method(self, rule: WrapperRule, arguments: list) -> Optional[str]:
        """The helper's fixed method, unless the call passes one as an argument."""
        if rule.method_arg is not None and len(arguments) > rule.method_arg:
            given = read_method(self.source.evaluate(*arguments[rule.method_arg]) or "")
            if given:
                return given
        return rule.method


def find_calls_in_text(
    text: str,
    surface: str,
    app: str,
    file: str,
    known_operation_ids: Set[str],
    wrappers: Optional[Dict[str, WrapperRule]] = None,
    extension: str = ".ts",
    clients: Optional[List[str]] = None,
    read_responses: bool = False,
) -> List[Call]:
    scan = FileScan(text, surface, app, file, extension, wrappers, read_responses)
    scan.verb_calls()
    scan.fetch_calls()
    scan.request_calls()
    scan.socket_calls()
    scan.annotation_calls()
    scan.operation_calls(known_operation_ids, clients)
    if scan.rules:
        scan.own_function_calls()
    return sorted(scan.calls, key=lambda call: call.line)


def find_function_rules(text: str, extension: str) -> List[WrapperRule]:
    """What the functions of one file request. Rules with links still need link_rules."""
    return list(open_source(text, extension).rules().values())


DEFINITION_WORDS = ("function", "def", "fun", "func", "private", "public", "protected", "static", "async", "override", "get", "set")


def is_definition(masked: str, position: int) -> bool:
    before = masked[max(0, position - 14):position].rstrip()
    return before.endswith(DEFINITION_WORDS) and not before.endswith(("await", ".get", ".set"))


def resolve_url(value: Optional[str]):
    """Turn an evaluated URL into (path, query text), None when dynamic, '' when not a URL."""
    if value is None or value.startswith(CALL_MARK):
        return None
    path_text, _, query = value.partition("?")
    # In `/books${filters}` the last part can only be a query, a path would need a slash.
    shorter = re.sub(rf"(?<=[\w{PARAMETER_MARK}]){PARAMETER_MARK}$", "", path_text)
    if shorter.strip(PARAMETER_MARK) and shorter != path_text:
        path_text, query = shorter, PARAMETER_MARK
    path = normalize_path(path_text)
    if path is None:
        if PARAMETER_MARK in value and not re.search(r"[A-Za-z0-9]", value.replace(PARAMETER_MARK, "")):
            return None
        return ""
    return path, query


def is_url_variable(expression: str) -> bool:
    expression = expression.strip()
    if not re.match(r"^[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*$", expression):
        return False
    return bool(URL_NAME_HINT.search(expression))


def read_payload(arguments, method: Optional[str], query_text: str, source: SourceFile) -> dict:
    """Which body fields and query parameters does this call send?"""
    body_keys: Optional[Tuple[str, ...]] = None
    body_open = False
    query_keys: Optional[Tuple[str, ...]] = None
    query_open = False

    if query_text:
        names, query_open = read_query_names(query_text)
        query_keys = tuple(names)

    for index, (text, position) in enumerate(arguments[1:], start=1):
        def keys_of(value, place=position):
            return read_literal_keys(source.look_up(unwrap_encoder(value), place))

        keyword = re.match(r"^(\w+)\s*[=:](?!=)\s*(.*)$", text, re.S)
        if keyword and not text.startswith("{"):
            key, value = keyword.group(1), keyword.group(2)
            if key in BODY_KEYS:
                body_keys, body_open = keys_of(value)
            elif key in QUERY_KEYS:
                query_keys, query_open = merge_keys(query_keys, query_open, keys_of(value))
            continue

        literal = balanced_literal(unwrap_encoder(text))
        if literal is None or not literal.startswith("{"):
            continue
        pairs, is_open = parse_object(literal)
        values = dict(pairs)
        looks_like_options = any(key in values for key in BODY_KEYS + QUERY_KEYS + ("headers", "method"))

        if looks_like_options:
            for key in BODY_KEYS:
                if key in values:
                    body_keys, body_open = keys_of(values[key])
            for key in QUERY_KEYS:
                if key in values:
                    query_keys, query_open = merge_keys(query_keys, query_open, keys_of(values[key]))
        elif index == 1 and method in ("POST", "PUT", "PATCH"):
            body_keys = tuple(key for key, _ in pairs)
            body_open = is_open

    return {"body_keys": body_keys, "body_open": body_open, "query_keys": query_keys, "query_open": query_open}


def read_literal_keys(value: str) -> Tuple[Optional[Tuple[str, ...]], bool]:
    literal = balanced_literal(value)
    if literal is None or not literal.startswith("{"):
        return None, False
    pairs, is_open = parse_object(literal)
    return tuple(key for key, _ in pairs), is_open


def merge_keys(existing, existing_open, found):
    keys, is_open = found
    if keys is None:
        return existing, existing_open
    return tuple(dict.fromkeys((existing or ()) + keys)), existing_open or is_open


def read_query_names(query: str) -> Tuple[List[str], bool]:
    names = []
    is_open = False
    for part in query.split("&"):
        name = part.split("=", 1)[0]
        if not name or PARAMETER_MARK in name:
            is_open = True
        else:
            names.append(name)
    return names, is_open


CLIENT_RECEIVER = re.compile(r"api|client|sdk|service|http|backend|gateway|rpc|server", re.I)
NOT_CLIENT_RECEIVER = re.compile(r"auth|firebase|analytics|storage|stripe|logger|console|navigator|router", re.I)
RECEIVER_AT_END = re.compile(r"([A-Za-z_$][\w$]*)\s*(?:\(\s*\))?\s*[?!]?$")
LOCAL_DEFINITIONS = [
    re.compile(r"(?:function\*?|def|fun|func)\s+([A-Za-z_$][\w$]*)"),
    re.compile(r"\b([A-Za-z_$][\w$]*)\s*[:=]\s*(?:async\s*)?(?:function\b|\([^()]*\)\s*(?::[^=]+)?=>|[A-Za-z_$][\w$]*\s*=>)"),
    re.compile(r"^[ \t]*(?:(?:public|private|protected|static|async|override|suspend|open|final)\s+)*"
               r"(?:[\w<>\[\]?,]+\s+)?([A-Za-z_$][\w$]*)\s*\([^()]*\)\s*(?::[^{;=]+)?\{", re.M),
]


def defined_names(masked: str) -> Set[str]:
    """Names of functions and methods this file defines itself. A call to one of them is not a call to the API."""
    names: Set[str] = set()
    for pattern in LOCAL_DEFINITIONS:
        names.update(match.group(1) for match in pattern.finditer(masked))
    return names


def is_plain_client(masked: str, position: int) -> bool:
    """Only a receiver called exactly api, client or sdk is trusted to return the raw response body."""
    found = RECEIVER_AT_END.search(masked[max(0, position - 60):position])
    return found is not None and found.group(1).lower() in ("api", "apiclient", "client", "sdk", "http", "httpclient")


def is_client_receiver(masked: str, position: int, clients: Optional[List[str]]) -> bool:
    """Is the thing the method is called on a plausible API client, like api or apiClient()?"""
    found = RECEIVER_AT_END.search(masked[max(0, position - 60):position])
    if found is None:
        return False
    name = found.group(1)
    if clients:
        return name in clients
    return bool(CLIENT_RECEIVER.search(name)) and not NOT_CLIENT_RECEIVER.search(name)


ASSIGNMENT_BEFORE = re.compile(
    r"(?:const|let|var|val|final)\s+(?:(\{[^}]*\})|([\w$]+))\s*(?::[^=]+)?=\s*\(?\s*(?:await\s+)?[\w$.?!]*$"
)


def reads_after_call(masked: str, position: int, is_operation: bool) -> Tuple[str, ...]:
    """Note which properties of the answer the code reads, when it is easy to tell.

    Only these forms are understood, where the call is the whole right-hand side:
      const res = await axios.get('/x');  ...res.data.title
      const { data } = await axios.get('/x');  ...data.title
      const book = await api.getBook(1);  ...book.title
    """
    line_start = masked.rfind("\n", 0, position) + 1
    assignment = ASSIGNMENT_BEFORE.search(masked[line_start:position])
    if assignment is None:
        return ()

    window = "\n".join(masked[position:].split("\n", 41)[1:41])
    if assignment.group(1) is not None:
        destructured = re.findall(r"\bdata\s*(?::\s*([\w$]+))?", assignment.group(1))
        if not destructured:
            return ()
        name = destructured[0] or "data"
        pattern = rf"(?<![\w$.]){re.escape(name)}\??\.(\w+)"
    else:
        name = assignment.group(2)
        if is_operation:
            pattern = rf"(?<![\w$.]){re.escape(name)}\??\.(?:data\??\.)?(\w+)"
        else:
            pattern = rf"(?<![\w$.]){re.escape(name)}\??\.data\??\.(\w+)"

    reads: List[str] = []
    for found in re.finditer(pattern, window):
        read = found.group(1)
        if read not in OBJECT_PROPERTY_BUILTINS and read not in reads:
            reads.append(read)
    return tuple(reads)


def lines_with_ignore_mark(text: str) -> Set[int]:
    """A call is skipped when its line, or the line above it, says grimoire-ignore."""
    if IGNORE_MARK not in text:
        return set()
    marked: Set[int] = set()
    for number, line in enumerate(text.split("\n"), start=1):
        if IGNORE_MARK in line:
            marked.add(number)
            if line.lstrip().startswith(("//", "#", "/*", "*")):
                marked.add(number + 1)
    return marked


def normalize_path(raw_path: str) -> Optional[str]:
    """Turn what the code wrote into a plain '/books/{param}' path.

    Returns None when no path can be worked out, for example fetch(`${url}`).
    """
    path = raw_path.replace(PARAMETER_MARK, "${}")
    path = path.split("?")[0].split("#")[0]
    if path.startswith(("http", "ws://", "wss://")):
        path = urlparse(path).path
    elif re.match(r"^(\$\{[^}]*\}|\$\w+)https?://", path):
        path = urlparse(re.sub(r"^(\$\{[^}]*\}|\$\w+)", "", path)).path

    path = re.sub(r"^(\$\{[^}]*\}|\$\w+)(?=/)", "", path)
    path = re.sub(r"\$\{[^}]*\}|\$\w+|\{[^}]*\}", "{param}", path)

    if not path.startswith("/"):
        return None
    if len(path) > 1:
        path = path.rstrip("/")
    return path


def inside_string(text: str, position: int) -> bool:
    """Is this position inside a quoted string that opened earlier on the same line? Then it is text, not code."""
    quote = ""
    index = text.rfind("\n", 0, position) + 1
    while index < position:
        character = text[index]
        if quote:
            if character == "\\":
                index += 1
            elif character == quote:
                quote = ""
        elif character in "'\"":
            quote = character
        elif character == "`":
            return False
        index += 1
    return quote != ""


def line_number(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1
