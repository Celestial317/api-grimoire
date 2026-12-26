"""Knows the functions of a source file: where each one ends, what is in scope, and which route it requests.

Three small algorithms do the work, for every language the tool reads:

  brackets    one pass with a stack pairs every opening bracket with its closing one
  scopes      a name means the nearest declaration in a block around the place that uses it
  call graph  every function gets a rule that says what it requests. link_rules then follows
              functions that call other functions until nothing changes, so that
              acceptJob(id) -> act(id, 'accept') -> POST /jobs/{id}/accept is understood
"""

import bisect
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

from .source_text import (
    CALL_MARK,
    PARAMETER_MARK,
    REGEX_LITERAL,
    SLOT,
    TEMPLATE_STRING,
    evaluate_string,
    fill_slots,
    find_constants,
    mask_comments,
    parse_object,
    scan_arguments,
    skip_string,
    slot,
)

HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
# Names too common to stand for one route.
UNFOLLOWED_NAMES = {"get", "post", "put", "patch", "delete", "fetch", "request", "ajax", "send"}
NOT_FUNCTION_NAMES = {"if", "for", "while", "switch", "catch", "function", "return", "else", "when", "with", "await"}
MAX_LINK_ROUNDS = 5

BRACKET_OR_STRING = re.compile(
    REGEX_LITERAL + r'|"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"|' r"'(?:\\.|[^'\\\n])*'|" + TEMPLATE_STRING + r"|[()\[\]{}]"
)
PARTNER = {")": "(", "]": "[", "}": "{"}

GENERICS = r"(?:<[^<>()]*(?:<[^<>()]*>[^<>()]*)*>)?"
# What stands right before the bracket of a parameter list: `name = async` or `name`.
ASSIGNED_NAME = re.compile(
    rf"(?<![\w$])([A-Za-z_$][\w$]*)\s*(?::[^=;{{}}()\n]*=|[:=])\s*(?:async\b\s*)?(?:function\b\*?\s*[\w$]*\s*)?{GENERICS}\s*$"
)
OWN_NAME = re.compile(rf"(?<![\w$])([A-Za-z_$][\w$]*)\s*{GENERICS}\s*$")
ONE_PARAMETER_ARROW = re.compile(r"(?<![\w$])([A-Za-z_$][\w$]*)\s*[:=]\s*(?:async\s+)?([A-Za-z_$][\w$]*)\s*=>")
FUNCTION_TAIL = re.compile(r"\s*(?::|\{|=>|->|=(?!=)|async\b\s*\*?\s*(?:\{|=>|->|throws\b)|throws\b)")
GOES_ON = re.compile(r"\s*(?:[.?:+|&]|as\b)")
RETURN = re.compile(r"\s*return\s+")

NETWORK_CALL = re.compile(
    r"(?:(?<![\w$])(?P<plain>fetch|axios|ky|got)|\.(?P<member>get|post|put|patch|delete|request|fetch))"
    r"\s*(?:<[^>()]*>)?\s*\("
)
PLAIN_CALL = re.compile(r"(?:(?<![\w$.])|(?<=this\.)|(?<=self\.))([A-Za-z_$][\w$]*)\s*(?:<[^<>()]*>)?\s*\(")
QUOTED_PATH = re.compile(r"[`'\"]/")
URL_NAME_HINT = re.compile(r"(url|uri|path|endpoint|route)", re.I)
PATH_ARGUMENT = re.compile(rf"{QUOTED_PATH.pattern}|{URL_NAME_HINT.pattern}", re.I)
REQUESTER = re.compile(r"(?:api|client|http|axios|dio|requests|session|request|server|backend)\w*(?:\(\))?$", re.I)
QUERY_NAME = re.compile(r"query|search|params|filter|suffix|^qs?$", re.I)
ASSIGNMENT = re.compile(
    r"(?P<keyword>\b(?:const|let|var|val|final)\s+(?:[\w<>?,]+\s+)?)?(?<![\w$.])(?P<name>[A-Za-z_$][\w$]*)"
    r"\s*(?::\s*[^=;\n(){}]+)?=(?![=>])\s*"
)


@dataclass(frozen=True)
class WrapperRule:
    """What a call to one of the app's own functions requests.

    It is one of three kinds:
      a request helper is given the path, like apiGet(path): path_arg says where
      an endpoint function has a template, like '/books/{id}'. Empty means: a request, but the route is unclear
      a function with links only calls other functions. link_rules turns it into one of the first two
    """

    name: str
    method: Optional[str] = None
    path_arg: int = 0
    method_arg: Optional[int] = None
    template: Optional[str] = None
    links: Tuple[Tuple[str, Tuple[Optional[str], ...]], ...] = ()

    @property
    def is_helper(self) -> bool:
        return self.template is None and not self.links


@dataclass(frozen=True)
class Function:
    name: str
    parameters: Tuple[str, ...]
    start: int
    end: int
    header: int = -1


@dataclass(frozen=True)
class Assignment:
    """`const name = value`. declares is False for a plain `name = value`."""

    position: int
    value: int
    declares: bool


class Nesting:
    """Answers which spans hold a position, innermost first, without looking at all of them."""

    def __init__(self, spans: List[Tuple[int, int]]) -> None:
        self.spans = sorted(spans)
        self.starts = [start for start, _ in self.spans]
        self.parents: List[int] = []
        open_spans: List[int] = []
        for index, (start, _) in enumerate(self.spans):
            while open_spans and self.spans[open_spans[-1]][1] <= start:
                open_spans.pop()
            self.parents.append(open_spans[-1] if open_spans else -1)
            open_spans.append(index)

    def around(self, position: int) -> Iterator[int]:
        index = bisect.bisect_right(self.starts, position) - 1
        while index >= 0:
            if self.spans[index][1] > position:
                yield index
            index = self.parents[index]


class SourceFile:
    """One file, with its comments blanked out. The parts that take work are made when first needed."""

    def __init__(self, text: str, extension: str) -> None:
        self.extension = extension
        self.masked = mask_comments(text, extension)
        self.brackets = match_brackets(self.masked)
        self.functions = read_functions(self.masked, self.brackets, extension)
        self.function_nesting = Nesting([(function.start, function.end) for function in self.functions])
        self.block_nesting = Nesting([span for span in self.brackets.items() if self.masked[span[0]] == "{"])
        self.constants = find_constants(self.masked)
        paths = path_functions(self)
        if paths:
            self.constants = {**find_constants(self.masked, paths), **paths}
        self._rules: Optional[Dict[int, WrapperRule]] = None
        self._matches: Optional[Dict[str, list]] = None
        self._assignments: Dict[str, Dict[Tuple[int, int], List[Assignment]]] = {}
        self._values: Dict[Tuple[str, Tuple[int, int]], Optional[str]] = {}

    def function_at(self, position: int) -> Optional[Function]:
        """The innermost named function around a position."""
        return next((self.functions[index] for index in self.function_nesting.around(position)), None)

    def blocks_around(self, position: int) -> Iterator[Tuple[int, int]]:
        """The blocks around a position, innermost first. In Python a function is the block. The file itself comes last."""
        nesting = self.function_nesting if self.extension == ".py" else self.block_nesting
        yield from (nesting.spans[index] for index in nesting.around(position) if nesting.spans[index][0] < position)
        yield -1, len(self.masked)

    def assignments(self, name: str) -> Dict[Tuple[int, int], List[Assignment]]:
        """Every place that sets a name, by the block it is in."""
        if self._matches is None:
            self._matches = {}
            for match in ASSIGNMENT.finditer(self.masked):
                self._matches.setdefault(match.group("name"), []).append(match)
        if name not in self._assignments:
            found = self._assignments[name] = {}
            for match in self._matches.get(name, []):
                block = next(self.blocks_around(match.start("name")))
                found.setdefault(block, []).append(Assignment(match.start("name"), match.end(), bool(match.group("keyword"))))
        return self._assignments[name]

    def value_of(self, name: str, position: int) -> Optional[str]:
        """The text a name was given, when it is declared once in scope and never changed after that."""
        known = self.assignments(name)
        for block in self.blocks_around(position) if known else ():
            earlier = [given for given in known.get(block, []) if given.position < position]
            if earlier:
                break
        else:
            return None
        if self.is_parameter(name, position, after=block[0]):
            return None
        if (name, block) not in self._values:
            end = expression_end(self.masked, earlier[-1].value, self.brackets)
            text = self.masked[earlier[-1].value:end].strip()
            self._values[name, block] = None if self.is_changed(name, block) else text
        return self._values[name, block]

    def is_changed(self, name: str, block: Tuple[int, int]) -> bool:
        """Is the variable of this block set twice, or its object edited, like body.title = 'x'?"""
        known = self.assignments(name)
        set_again = len(known[block]) > 1 or any(
            block[0] < inner[0] < block[1] and not all(given.declares for given in given_there)
            for inner, given_there in known.items()
        )
        edited = re.compile(
            rf"(?<![\w$.]){re.escape(name)}\s*(?:\.[\w$.]+|\[[^\]]*\])\s*[-+*/|&?]*=(?!=)"
            rf"|(?:Object\.assign\(\s*|\bdelete\s+){re.escape(name)}\b|(?<![\w$.]){re.escape(name)}\.(?:update|pop|setdefault)\("
        )
        return set_again or edited.search(self.masked, max(block[0], 0), block[1]) is not None

    def is_parameter(self, name: str, position: int, after: int = -1) -> bool:
        around = (self.functions[index] for index in self.function_nesting.around(position))
        return any(function.start > after and name in function.parameters for function in around)

    def look_up(self, expression: str, position: int) -> str:
        """Swap a plain variable for the text it was given. Anything else comes back as it is."""
        if not re.fullmatch(r"\s*[A-Za-z_$][\w$]*\s*", expression):
            return expression
        return self.value_of(expression.strip(), position) or expression

    def evaluate(self, expression: str, position: int) -> Optional[str]:
        """The string an expression builds at this place in the file."""
        name = expression.strip()
        if self.is_parameter(name, position) and self.value_of(name, position) is None:
            return PARAMETER_MARK
        return evaluate_string(self.look_up(expression, position), self.constants)

    def rules(self) -> Dict[int, WrapperRule]:
        """What each function requests, by the position where its body starts."""
        if self._rules is None:
            self._rules = find_rules(self)
        return self._rules


@lru_cache(maxsize=1024)
def open_source(text: str, extension: str) -> SourceFile:
    """Each file is read twice, for its functions and then for its calls. The work is kept in between."""
    return SourceFile(text, extension)


def match_brackets(masked: str) -> Dict[int, int]:
    """Pair every opening bracket with its closing one. Brackets inside strings do not count."""
    pairs: Dict[int, int] = {}
    waiting: List[Tuple[str, int]] = []
    for match in BRACKET_OR_STRING.finditer(masked):
        token = match.group(0)
        if token in ("(", "[", "{"):
            waiting.append((token, match.start()))
        elif token in PARTNER:
            # A bracket that was never closed is skipped, a closing one without a partner is ignored.
            depth = next((back for back in range(1, min(len(waiting), 20) + 1) if waiting[-back][0] == PARTNER[token]), 0)
            if depth:
                pairs[waiting[-depth][1]] = match.start()
                del waiting[-depth:]
    return pairs


def read_functions(masked: str, brackets: Dict[int, int], extension: str) -> List[Function]:
    """Every named function with the exact extent of its body, in the order they start."""
    found: Dict[int, Function] = {}
    for opening, closing in brackets.items():
        if masked[opening] != "(" or not FUNCTION_TAIL.match(masked, closing + 1):
            continue
        before = masked[max(0, opening - 160):opening]
        name = ASSIGNED_NAME.search(before) or OWN_NAME.search(before)
        if name is None or name.group(1) in NOT_FUNCTION_NAMES:
            continue
        if extension == ".py":
            body = python_body(masked, opening - len(before) + name.start(), closing + 1)
        else:
            body = body_after(masked, closing + 1, brackets, extension)
        if body is not None and body[0] not in found:
            parameters = tuple(read_parameter_names(masked[opening + 1:closing]))
            found[body[0]] = Function(name.group(1), parameters, body[0], body[1], opening)

    for match in ONE_PARAMETER_ARROW.finditer(masked):
        start, end = arrow_body(masked, match.end(), brackets)
        found.setdefault(start, Function(match.group(1), (match.group(2),), start, end))
    return [found[start] for start in sorted(found)]


def body_after(masked: str, index: int, brackets: Dict[int, int], extension: str) -> Optional[Tuple[int, int]]:
    """The body that follows a parameter list, past a return type like `: Promise<{ id: string }>`."""
    before = ")"
    angles = 0
    limit = min(len(masked), index + 400)
    while index < limit:
        character = masked[index]
        if masked.startswith("=>", index):
            return arrow_body(masked, index + 2, brackets)
        if character == "=":
            return (index + 1, expression_end(masked, index + 1, brackets)) if extension == ".kt" else None
        if character == "{" and angles == 0 and before not in ":|&":
            return (index, brackets[index]) if index in brackets else None
        if character in "({[":
            if index not in brackets:
                return None
            index = brackets[index]
        elif masked.startswith("->", index):
            index += 1
        elif character in "<>":
            angles += 1 if character == "<" else -1
        elif character in ")]};" or character == "," and angles == 0:
            return None
        if not character.isspace():
            before = character
        index += 1
    return None


def arrow_body(masked: str, index: int, brackets: Dict[int, int]) -> Tuple[int, int]:
    while index < len(masked) and masked[index].isspace():
        index += 1
    if masked.startswith("{", index) and index in brackets:
        return index, brackets[index]
    return index, expression_end(masked, index, brackets)


def python_body(masked: str, name_start: int, index: int) -> Optional[Tuple[int, int]]:
    line_start = masked.rfind("\n", 0, name_start) + 1
    header = re.match(r"(\s*)(?:async\s+)?def\s", masked[line_start:name_start])
    colon = masked.find(":", index)
    if header is None or colon == -1:
        return None
    end = re.compile(rf"\n[ \t]{{0,{len(header.group(1))}}}[^\s)]").search(masked, colon)
    return colon + 1, end.start() if end else len(masked)


def expression_end(masked: str, index: int, brackets: Dict[int, int]) -> int:
    """Where the expression that starts at index stops."""
    started, last = False, " "
    while index < len(masked):
        character = masked[index]
        if character in "'\"`":
            index = skip_string(masked, index, len(masked))
            started, last = True, character
            continue
        if character in "([{":
            index = brackets.get(index, index)
        elif character in ",;)]}" or (
            character == "\n" and started and last not in "+?:|&=" and not GOES_ON.match(masked, index)
        ):
            return index
        if not character.isspace():
            started, last = True, character
        index += 1
    return index


def read_parameter_names(raw: str) -> List[str]:
    """Names by position, for `id: string`, `String id`, `id = 1` and `*args`. An object pattern has no name."""
    names = []
    for part, _ in scan_arguments(raw + ")", 0)[0]:
        words = re.split(r"[:=]", part)[0].replace("?", " ").split()
        name = words[-1].lstrip("*&") if words else ""
        if name not in ("self", "cls", "this"):
            names.append(name if re.fullmatch(r"[\w$]+", name) else "")
    return names


def path_functions(source: SourceFile) -> Dict[str, str]:
    """Functions that only build a path, like job = (id) => `/jobs/${id}`. Stored as constants named 'job('."""
    found: Dict[str, str] = {}
    unclear = set()
    for function in source.functions:
        body = source.masked[function.start:function.end]
        if body.startswith("{"):
            body = body[1:]
        given_back = RETURN.match(body)
        if given_back:
            body = body[given_back.end():].rstrip().rstrip(";")
        if not QUOTED_PATH.search(body[:200]):
            continue
        value = evaluate_string(body, {**source.constants, **slots_of(function)})
        if value is None or not re.match(r"[\x00]?/|https?://", value):
            continue
        key = function.name + "("
        if found.setdefault(key, value) != value:
            unclear.add(key)
    return {key: value for key, value in found.items() if key not in unclear}


def slots_of(function: Function) -> Dict[str, str]:
    return {name: slot(index) for index, name in enumerate(function.parameters) if name}


def find_rules(source: SourceFile) -> Dict[int, WrapperRule]:
    """One rule for each function that sends a request itself, or hands a path to another function."""
    rules: Dict[int, WrapperRule] = {}
    for match in NETWORK_CALL.finditer(source.masked):
        owner = source.function_at(match.start())
        if owner is None or not owner.name:
            continue
        rule = read_request(source, owner, match)
        if rule is None:
            continue
        known = rules.setdefault(owner.start, rule)
        if known.template is not None and known.template != rule.template:
            rules[owner.start] = WrapperRule(owner.name, template="")

    own_names = {function.name for function in source.functions}
    headers = {function.header for function in source.functions}
    links: Dict[int, list] = {}
    for match in PLAIN_CALL.finditer(source.masked):
        opening = match.end() - 1
        closing = source.brackets.get(opening)
        if closing is None or opening in headers or match.group(1) in NOT_FUNCTION_NAMES:
            continue
        if match.group(1) not in own_names and not PATH_ARGUMENT.search(source.masked, opening, min(closing, opening + 300)):
            continue
        owner = source.function_at(match.start())
        if owner is None or owner.start in rules:
            continue
        known_here = {**source.constants, **slots_of(owner)}
        arguments = tuple(evaluate_string(text, known_here) for text, _ in scan_arguments(source.masked, match.end())[0])
        links.setdefault(owner.start, []).append((match.group(1), arguments))

    names = {function.start: function.name for function in source.functions}
    rules.update({start: WrapperRule(names[start], links=tuple(found)) for start, found in links.items()})
    return rules


def read_request(source: SourceFile, owner: Function, match) -> Optional[WrapperRule]:
    """Read one network call inside a function, with the function's own parameters kept as slots."""
    arguments = [text for text, _ in scan_arguments(source.masked, match.end())[0]]
    if not arguments:
        return None
    parameters = slots_of(owner)
    verb = match.group("member") if match.group("member") not in ("request", "fetch") else None
    url, options = arguments[0], arguments[1:]
    method_text = verb or ""

    if url.startswith("{"):
        values = dict(parse_object(url)[0])
        options = [url]
        url = values.get("url") or values.get("path") or ""
    elif not verb and len(arguments) > 1 and is_method(url, parameters):
        method_text, url = url, arguments[1]

    url = source.look_up(url, match.start())
    value = evaluate_string(url, {**source.constants, **parameters})
    if value is None:
        return None
    # listeners.delete(callback) is a set, http.delete(address) is a request.
    receiver = source.masked[max(0, match.start() - 40):match.start()].rstrip("?!")
    if verb and SLOT.fullmatch(value) and not URL_NAME_HINT.search(url) and not REQUESTER.search(receiver):
        return None
    if not method_text:
        method_text = read_option(source, options, match.start())

    method = read_method(method_text) if method_text else "GET"
    method_arg = owner.parameters.index(method_text) if method_text in parameters else None
    return classify(WrapperRule(owner.name, method, method_arg=method_arg), value, owner.parameters)


def is_method(text: str, parameters: Dict[str, str]) -> bool:
    return read_method(text) is not None or text in parameters and "method" in text.lower()


def read_option(source: SourceFile, options: List[str], position: int) -> str:
    """The text of the method option. '' means there is none, '?' that there may be one we cannot see."""
    for option in options:
        option = source.look_up(option, position)
        keyword = re.match(r"^method\s*[:=]\s*(.+)$", option, re.S)
        if keyword:
            return keyword.group(1).strip()
        if option.startswith("{"):
            pairs, is_open = parse_object(option)
            if "method" in dict(pairs):
                return dict(pairs)["method"]
            if is_open:
                return "?"
        elif re.fullmatch(r"[\w$.]+", option):
            return "?"
    return ""


def read_method(text: str) -> Optional[str]:
    """'post', "POST", .post and HttpMethod.Post become POST. Anything that is not plainly a method is None."""
    match = re.fullmatch(r"""['"`]?(?:HttpMethod)?\.?([A-Za-z]+)['"`]?(?:\s+as\s+const)?""", text.strip())
    return match.group(1).upper() if match and match.group(1).upper() in HTTP_METHODS else None


def classify(rule: WrapperRule, value: str, parameters: Tuple[str, ...]) -> Optional[WrapperRule]:
    """Is the path handed in by the caller, or does the function know the route itself?"""
    given = SLOT.search(value)
    if given and not value[:given.start()].endswith("/"):
        index = int(given.group(1))
        name = parameters[index] if index < len(parameters) else ""
        if not (value[:given.start()].strip(PARAMETER_MARK) and QUERY_NAME.search(name)):
            return replace(rule, path_arg=index, template=None, links=())
    if value.startswith(CALL_MARK) or "/" not in value:
        return None
    return replace(rule, template=value, links=())


def link_rules(
    files: Dict[str, List[WrapperRule]], configured: Dict[str, WrapperRule]
) -> Tuple[Dict[str, WrapperRule], Dict[str, Dict[str, WrapperRule]]]:
    """Follow functions that call functions. Returns the rules everyone shares, and per file the ones that differ.

    A name in the same file always wins over the same name somewhere else.
    """
    files = {file: list(rules) for file, rules in files.items()}
    shared = share(files.values(), configured)
    for _ in range(MAX_LINK_ROUNDS):
        changed = False
        for rules in files.values():
            local = {rule.name: rule for rule in rules if not rule.links}
            for index, rule in enumerate(rules):
                followed = follow(rule, local, shared) if rule.links else None
                if followed is not None:
                    rules[index] = followed
                    changed = True
        if not changed:
            break
        shared = share(files.values(), configured)

    own = {
        file: {rule.name: rule for rule in rules if not rule.links and rule.name not in configured and shared.get(rule.name) != rule}
        for file, rules in files.items()
    }
    return shared, {file: rules for file, rules in own.items() if rules}


def share(files: Iterable[List[WrapperRule]], configured: Dict[str, WrapperRule]) -> Dict[str, WrapperRule]:
    shared = dict(configured)
    for rules in files:
        for rule in rules:
            if rule.links or rule.name in configured or rule.name.lower() in UNFOLLOWED_NAMES:
                continue
            known = shared.setdefault(rule.name, rule)
            if known != rule and not known.is_helper:
                shared[rule.name] = WrapperRule(rule.name, template="")
    return shared


def follow(rule: WrapperRule, local: Dict[str, WrapperRule], shared: Dict[str, WrapperRule]) -> Optional[WrapperRule]:
    for name, arguments in rule.links:
        target = local.get(name) or shared.get(name)
        if target is None or name == rule.name:
            continue
        value = route_of(target, arguments)
        if value:
            method = target.method
            if target.method_arg is not None and target.method_arg < len(arguments):
                method = read_method(arguments[target.method_arg] or "") or method
            # The names of the parameters do not matter here: a slot at the start is a path.
            return classify(WrapperRule(rule.name, method), value, ())
    return None


def route_of(rule: WrapperRule, arguments: Tuple[Optional[str], ...]) -> Optional[str]:
    """The path a call with these arguments requests."""
    if rule.template is None:
        return arguments[rule.path_arg] if rule.path_arg < len(arguments) else None
    return fill_slots(rule.template, arguments)
