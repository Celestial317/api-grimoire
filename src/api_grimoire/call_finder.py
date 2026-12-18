import os
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from .models import Call
from .source_text import (
    CALL_MARK,
    PARAMETER_MARK,
    balanced_literal,
    evaluate_string,
    find_constants,
    mask_comments,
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
VERBS = ("get", "post", "put", "patch", "delete")
HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
IGNORE_MARK = "grimoire-ignore"

VERB_CALL = re.compile(r"\.(get|post|put|patch|delete)\s*(?:<[^>()]*>)?\s*\(")
FETCH_CALL = re.compile(r"(?<![\w$.])fetch\s*\(")
REQUEST_CALL = re.compile(r"(?:\.|(?<![\w$]))(?:request|ajax)\s*\(|(?<![\w$.])(?:axios|\$http|ky|got)\s*\(")
ANNOTATION_CALL = re.compile(r"@(GET|POST|PUT|PATCH|DELETE)\s*\(\s*(?:value\s*=\s*)?\"([^\"]*)\"")
ANY_METHOD_CALL = re.compile(r"\.(\w+)\s*\(")

URL_NAME_HINT = re.compile(r"(url|uri|path|endpoint|route)", re.I)
BODY_KEYS = ("body", "data", "json")
QUERY_KEYS = ("params", "query", "queryParameters", "query_params")
OBJECT_PROPERTY_BUILTINS = {
    "length", "map", "filter", "forEach", "find", "reduce", "some", "every", "includes", "then", "catch",
    "finally", "status", "statusText", "headers", "ok", "json", "text", "data", "config", "request",
    "toString", "keys", "values", "entries", "push", "slice", "sort", "join", "concat", "indexOf",
}

WRAPPER_DEFINITIONS = [
    re.compile(r"function\s+(\w+)\s*(?:<[^>]*>)?\s*\(([^)]*)\)"),
    re.compile(r"(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?(?:function\s*)?\(([^)]*)\)\s*(?::[^={]+)?(?:=>|\{)"),
    re.compile(r"\bdef\s+(\w+)\s*\(([^)]*)\)"),
    re.compile(r"\bfun\s+(\w+)\s*\(([^)]*)\)"),
    re.compile(r"\b(?:async\s+)?(\w+)\s*\(([^()]*)\)\s*(?::[^={;]+)?(?:async\s*)?\{"),
]
NOT_FUNCTION_NAMES = {"if", "for", "while", "switch", "catch", "function", "return", "else", "when", "with"}
NETWORK_WORDS = re.compile(r"\b(?:fetch|axios|requests|http|dio|client|session|ky|got|request)\b|\.(?:get|post|put|patch|delete)\s*\(")
HELPER_HINT = re.compile(
    r"(?:\bfetch|\baxios|\bky|\bgot|\.(?:get|post|put|patch|delete|request)|requests\.\w+|\bhttp\.\w+)\s*(?:<[^>()]*>)?\s*\(\s*"
    r"(?:`[^`\n]{0,80}\$\{|\{|[A-Za-z_$][\w$.]*\s*(?:[,)+]|$)|[\"'][^\"'\n]{0,80}[\"']\s*[,+]|f[\"'][^\"'\n]{0,80}\{)"
)
WRAPPER_NAME_BLOCKED = set(VERBS) | {"fetch", "request", "ajax", "send"}


@dataclass(frozen=True)
class WrapperRule:
    """A function of the app that sends a request on behalf of its caller."""

    name: str
    method: Optional[str] = None
    path_arg: int = 0
    method_arg: Optional[int] = None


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
    calls: List[Call] = []
    wrappers = dict(wrappers or {})
    texts = []

    for file_path in list_source_files(app_path, ignore):
        text = read_source(file_path)
        if text is None:
            continue
        shown_path = to_report_path(file_path, report_root)
        texts.append((shown_path, file_path, text))
        for rule in find_wrapper_definitions(text, os.path.splitext(file_path)[1]):
            wrappers.setdefault(rule.name, rule)
        calls.extend(find_calls_in_text(text, surface, app_name, shown_path, known_operation_ids,
                                        extension=os.path.splitext(file_path)[1]))

    for shown_path, file_path, text in texts:
        calls.extend(find_wrapper_calls(text, surface, app_name, shown_path, wrappers,
                                        extension=os.path.splitext(file_path)[1]))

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
    """Looks for calls in one file. Every pass shares the masked text and the calls found so far."""

    def __init__(self, text: str, surface: str, app: str, file: str, extension: str, read_responses: bool = False):
        self.masked = mask_comments(text, extension)
        self.constants = find_constants(self.masked)
        self.ignored_lines = lines_with_ignore_mark(text)
        self.owner = {"surface": surface, "app": app, "file": file}
        self.read_responses = read_responses
        self.seen: Set[int] = set()
        self.calls: List[Call] = []
        self._helper_spans: Optional[List[Tuple[int, int]]] = None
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
        self.calls.append(Call(line=line, **self.owner, **details))

    def arguments(self, match) -> list:
        return scan_arguments(self.masked, match.end())[0]

    def url_of(self, arguments: list, index: int = 0):
        """The evaluated URL argument, and what it resolves to (see resolve_url)."""
        value = evaluate_string(arguments[index][0], self.constants)
        return value, resolve_url(arguments[index][0], value)

    def payload(self, arguments: list, method: str, resolved) -> dict:
        return read_payload(arguments, method, resolved[1], self.constants)

    def only_passes_path_along(self, value: Optional[str], position: int) -> bool:
        """True inside a request helper, which forwards a path it was given. The callers of the helper are checked instead."""
        if PARAMETER_MARK not in (value or ""):
            return False
        if self._helper_spans is None:
            self._helper_spans = wrapper_body_spans(self.masked)
        return any(start <= position < end for start, end in self._helper_spans)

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
                if is_url_variable(arguments[0][0]):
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
                method = read_method_option(arguments[1][0] if len(arguments) > 1 else "") or "GET"
                self.add(match.start(), method=method, path=resolved[0], **self.payload(arguments, method, resolved))

    def request_calls(self) -> None:
        """axios({...}), client.request(...) and similar."""
        for match in REQUEST_CALL.finditer(self.masked):
            arguments = self.arguments(match)
            found = read_request_call(arguments, self.constants) if arguments else None
            if found is not None:
                method, _, resolved = found
                self.add(match.start(), method=method, path=resolved[0], **self.payload(arguments, method, resolved))

    def annotation_calls(self) -> None:
        """Retrofit style: @GET("/books")."""
        for match in ANNOTATION_CALL.finditer(self.masked):
            raw_path = match.group(2)
            path = normalize_path(raw_path if raw_path.startswith("/") else "/" + raw_path)
            if path is not None:
                self.add(match.start(), method=match.group(1), path=path)

    def operation_calls(self, known_operation_ids: Set[str], clients: Optional[List[str]]) -> None:
        """Generated clients: api.listBooks(). A name that is not a known operation id is ignored."""
        for match in ANY_METHOD_CALL.finditer(self.masked):
            name = match.group(1)
            if name not in known_operation_ids:
                continue
            strong = is_client_receiver(self.masked, match.start(), clients)
            if name in self.local_names() and not strong:
                continue
            exact = strong and is_plain_client(self.masked, match.start())
            self.add(match.start(), read_response=exact, operation_id=name, weak=not strong)

    def wrapper_calls(self, wrappers: Dict[str, WrapperRule]) -> None:
        """Calls to the app's own request helpers, like apiGet('/books')."""
        names = "|".join(re.escape(name) for name in sorted(wrappers, key=len, reverse=True))
        pattern = re.compile(rf"(?<![\w$])({names})\s*(?:<[^>()]*>)?\s*\(")
        for match in pattern.finditer(self.masked):
            if match.start() in self.seen or is_definition(self.masked, match.start()):
                continue
            rule = wrappers[match.group(1)]
            arguments = self.arguments(match)
            if len(arguments) <= rule.path_arg:
                continue
            _, resolved = self.url_of(arguments, rule.path_arg)
            if resolved is None:
                if is_url_variable(arguments[rule.path_arg][0]):
                    self.add(match.start())
            elif resolved != "":
                method = self.wrapper_method(rule, arguments)
                self.add(match.start(), method=method, path=resolved[0],
                         **self.payload(arguments, method or "GET", resolved))

    def wrapper_method(self, rule: WrapperRule, arguments: list) -> Optional[str]:
        """The helper's fixed method, unless the call passes one as an argument."""
        if rule.method_arg is not None and len(arguments) > rule.method_arg:
            given = evaluate_string(arguments[rule.method_arg][0], self.constants)
            if given and given.upper() in HTTP_METHODS:
                return given.upper()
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
    scan = FileScan(text, surface, app, file, extension, read_responses)
    scan.verb_calls()
    scan.fetch_calls()
    scan.request_calls()
    scan.annotation_calls()
    scan.operation_calls(known_operation_ids, clients)
    if wrappers and any(name in text for name in wrappers):
        scan.wrapper_calls(wrappers)
    return sorted(scan.calls, key=lambda call: call.line)


def find_wrapper_calls(
    text: str, surface: str, app: str, file: str, wrappers: Dict[str, WrapperRule], extension: str = ".ts"
) -> List[Call]:
    if not wrappers or not any(name in text for name in wrappers):
        return []
    scan = FileScan(text, surface, app, file, extension)
    scan.wrapper_calls(wrappers)
    return scan.calls


DEFINITION_WORDS = ("function", "def", "fun", "func", "private", "public", "protected", "static", "async", "override", "get", "set")


def is_definition(masked: str, position: int) -> bool:
    before = masked[max(0, position - 14):position].rstrip()
    return before.endswith(DEFINITION_WORDS) and not before.endswith(("await", ".get", ".set"))


NEXT_FUNCTION = re.compile(r"\n\s*(?:export\s+|async\s+|public\s+|private\s+)*(?:function|def|fun|class)\s")


def iter_definitions(masked: str):
    """Yield (name, parameter text, body start) for every function the text defines."""
    for pattern in WRAPPER_DEFINITIONS:
        for match in pattern.finditer(masked):
            if match.group(1) not in NOT_FUNCTION_NAMES:
                yield match.group(1), match.group(2), match.end()


def body_after(masked: str, start: int) -> str:
    body = masked[start:start + 700]
    next_function = NEXT_FUNCTION.search(body)
    return body[:next_function.start()] if next_function else body


def find_wrapper_definitions(text: str, extension: str) -> List[WrapperRule]:
    """Find small functions that hand a path they were given on to a network call."""
    if not HELPER_HINT.search(text):
        return []

    masked = mask_comments(text, extension)
    constants = find_constants(masked)
    rules: Dict[str, WrapperRule] = {}

    for name, raw_parameters, start in iter_definitions(masked):
        if name in WRAPPER_NAME_BLOCKED or name in rules:
            continue
        body = body_after(masked, start)
        if NETWORK_WORDS.search(body) is None:
            continue
        parameters = read_parameter_names(raw_parameters)
        if not parameters:
            continue
        rule = read_wrapper_body(name, parameters, body, constants)
        if rule is not None:
            rules[name] = rule

    return list(rules.values())


def wrapper_body_spans(masked: str) -> List[Tuple[int, int]]:
    """Where in the text the bodies of request helpers are. Calls inside them only pass a path along."""
    if not HELPER_HINT.search(masked):
        return []
    constants = find_constants(masked)
    spans = []
    for name, raw_parameters, start in iter_definitions(masked):
        body = body_after(masked, start)
        if NETWORK_WORDS.search(body) is None:
            continue
        parameters = read_parameter_names(raw_parameters)
        if parameters and read_wrapper_body(name, parameters, body, constants) is not None:
            spans.append((start, start + len(body)))
    return spans


def read_parameter_names(raw: str) -> List[str]:
    names = []
    for part in raw.replace("{", "").replace("}", "").split(","):
        part = part.strip()
        if not part or part in ("self", "cls", "this"):
            continue
        head = re.split(r"[:=]", part)[0].strip().rstrip("?")
        words = head.split()
        if not words:
            continue
        name = words[-1].lstrip("*&")
        if name in ("self", "cls", "this"):
            continue
        names.append(name)
    return names


def read_wrapper_body(name: str, parameters: List[str], body: str, constants: Dict[str, str]) -> Optional[WrapperRule]:
    """A request helper takes the path itself, like apiGet(path). A function that only puts an id
    into a fixed path, like getBook(id), is an ordinary endpoint function and is not a helper."""
    if NETWORK_WORDS.search(body) is None:
        return None

    url_expression = first_network_url(body)
    if url_expression is None:
        return None

    path_arg = None
    for index, parameter in enumerate(parameters):
        if not re.search(rf"(?<![\w$]){re.escape(parameter)}(?![\w$])", url_expression):
            continue
        evaluated = evaluate_string(url_expression, {**constants, parameter: "\x01"})
        if evaluated is not None and "\x01" in evaluated and not evaluated.split("\x01")[0].endswith("/"):
            path_arg = index
            break
    if path_arg is None:
        return None

    method = None
    method_arg = None
    option = re.search(r"""method\s*[:=]\s*['"]?(?:HttpMethod\.|\.)?(\w+)""", body)
    if option and option.group(1).upper() in HTTP_METHODS:
        method = option.group(1).upper()
    elif option and option.group(1) in parameters:
        method_arg = parameters.index(option.group(1))
    else:
        verb = re.search(r"\.(get|post|put|patch|delete)\s*\(", body)
        if verb:
            method = verb.group(1).upper()
        else:
            hint = re.match(r"(?:api|http|do|send|raw|json)?_?(get|post|put|patch|delete)", name, re.I)
            if hint:
                method = hint.group(1).upper()
    if method is None and method_arg is None and "method" in parameters:
        method_arg = parameters.index("method")

    return WrapperRule(name=name, method=method, path_arg=path_arg, method_arg=method_arg)


def first_network_url(body: str) -> Optional[str]:
    for match in re.finditer(r"(?:\bfetch|\.(?:get|post|put|patch|delete|request)|\baxios|\bky|\bgot)\s*(?:<[^>()]*>)?\s*\(", body):
        arguments, end = scan_arguments(body, match.end())
        if not arguments:
            continue
        first = arguments[0][0]
        if first.startswith("{"):
            pairs, _ = parse_object(first)
            for key, value in pairs:
                if key == "url":
                    return value
            continue
        if re.match(r"^['\"]?(GET|POST|PUT|PATCH|DELETE)['\"]?$", first, re.I) and len(arguments) > 1:
            return arguments[1][0]
        return first
    return None


def resolve_url(expression: str, value: Optional[str]):
    """Turn an evaluated expression into (path, query text), None when dynamic, '' when not a URL."""
    if value is None or value.startswith(CALL_MARK):
        return None
    query = value.split("?", 1)[1] if "?" in value else ""
    path = normalize_path(value)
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


def read_request_call(arguments, constants):
    """axios.request({url, method}), t.request({path, method}), requests.request('GET', url), AF.request(url, method: .post)."""
    first = arguments[0][0]

    if first.startswith("{"):
        pairs, _ = parse_object(first)
        values = dict(pairs)
        url = next((values[key] for key in ("url", "path") if key in values), None)
        resolved = url and resolve_url(url, evaluate_string(url, constants))
        if not resolved:
            return None
        return method_from_text(values.get("method", "")) or "GET", url, resolved

    method_word = evaluate_string(first, constants)
    if method_word and method_word.upper() in HTTP_METHODS and len(arguments) > 1:
        resolved = resolve_url(arguments[1][0], evaluate_string(arguments[1][0], constants))
        return (method_word.upper(), arguments[1][0], resolved) if resolved else None

    resolved = resolve_url(first, evaluate_string(first, constants))
    if not resolved:
        return None
    keyword = next((text for text, _ in arguments[1:] if re.match(r"^method\s*[:=]", text)), "")
    return method_from_text(keyword.split(":", 1)[-1].split("=", 1)[-1]) or "GET", first, resolved


def method_from_text(text: str) -> Optional[str]:
    match = re.search(r"""['"]?\.?(?:HttpMethod\.)?([A-Za-z]+)['"]?\s*$""", text.strip())
    if match and match.group(1).upper() in HTTP_METHODS:
        return match.group(1).upper()
    return None


def read_method_option(options: str) -> Optional[str]:
    options = options.strip()
    if options.startswith("{"):
        pairs, _ = parse_object(options)
        for key, value in pairs:
            if key == "method":
                return method_from_text(value)
        return None
    match = re.search(r"""method\s*:\s*['"](\w+)['"]""", options)
    return match.group(1).upper() if match else None


def read_payload(arguments, method: str, query_text: str, constants) -> dict:
    """Which body fields and query parameters does this call send?"""
    body_keys: Optional[Tuple[str, ...]] = None
    body_open = False
    query_keys: Optional[Tuple[str, ...]] = None
    query_open = False

    if query_text:
        names, query_open = read_query_names(query_text)
        query_keys = tuple(names)

    for position, (text, _) in enumerate(arguments[1:], start=1):
        keyword = re.match(r"^(\w+)\s*[=:](?!=)\s*(.*)$", text, re.S)
        if keyword and not text.startswith("{"):
            key, value = keyword.group(1), keyword.group(2)
            if key in BODY_KEYS:
                body_keys, body_open = read_literal_keys(value, body_keys, body_open)
            elif key in QUERY_KEYS:
                query_keys, query_open = merge_keys(query_keys, query_open, read_literal_keys(value, None, False))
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
                    body_keys, body_open = read_literal_keys(values[key], body_keys, body_open)
            for key in QUERY_KEYS:
                if key in values:
                    query_keys, query_open = merge_keys(query_keys, query_open, read_literal_keys(values[key], None, False))
        elif position == 1 and method in ("POST", "PUT", "PATCH"):
            body_keys = tuple(key for key, _ in pairs)
            body_open = is_open

    return {"body_keys": body_keys, "body_open": body_open, "query_keys": query_keys, "query_open": query_open}


def read_literal_keys(value: str, previous, previous_open: bool):
    literal = balanced_literal(unwrap_encoder(value.strip()))
    if literal is None or not literal.startswith("{"):
        return previous, previous_open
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
    if path.startswith("http"):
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
