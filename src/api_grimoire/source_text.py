"""Small text tools for reading source code without a real parser.

Nothing here knows about APIs. It masks comments, splits call arguments,
reads object literals and works out what string an expression builds.
"""

import re
from typing import Dict, List, Optional, Sequence, Tuple

PARAMETER_MARK = "\x00"
# A function result that starts a URL, like ${job(id)}/events. Unlike a base URL it is part of the path, so the path is unknown.
CALL_MARK = "\x02"
# \x01N\x01 stands for the Nth argument of a function, until a call fills it in.
SLOT = re.compile("\x01(\\d+)\x01")
BASE_URL_NAME = re.compile(r"base|host|origin|root|server|url|endpoint|domain", re.I)
MAX_SCAN = 6000
# Longer is no URL. It also stops a constant that mentions itself from growing without end.
MAX_CONSTANT = 2000
# A `template`, also when its ${...} parts hold strings, objects or other templates.
TEMPLATE_STRING = (
    r"`(?:\\.|\$\{(?:[^{}`]|`[^`]*`|\{[^{}]*\})*\}|\$(?!\{)|[^`\\$])*`"
    r"|`(?:\\.|[^`\\])*`"
)
TEMPLATE = re.compile(TEMPLATE_STRING, re.S)
INTERPOLATION = re.compile(r"\$\{((?:[^{}]|\{[^{}]*\})*)\}")

# A JavaScript regex like /["']/ holds quotes that open no string. It can only stand where a value starts.
REGEX_LITERAL = (
    r"(?:(?<=[(,=:\[!&|?{;])|(?<=[(,=:\[!&|?{;]\s)|(?<=\breturn\s))/(?![/*])"
    r"(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*"
)

C_STYLE_TOKENS = re.compile(
    REGEX_LITERAL
    + r"""|//[^\n]*|/\*.*?\*/|\"\"\".*?\"\"\"|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|"""
    + TEMPLATE_STRING,
    re.S,
)
PYTHON_TOKENS = re.compile(
    r"""\"\"\".*?\"\"\"|'''.*?'''|#[^\n]*|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'""",
    re.S,
)

STRING_LITERAL = re.compile(
    r"""^\s*([rRfFbBuU]{0,2})(\"\"\"|'''|"|'|`)((?:\\.|(?!\2)[^\\])*)\2\s*""", re.S
)
IDENTIFIER_CHAIN = re.compile(r"^\s*([A-Za-z_$][\w$]*(?:\s*(?:\?\.|\.|!\.)\s*[A-Za-z_$][\w$]*)*)\s*")
NUMBER = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*")

URL_WRAPPERS = re.compile(
    r"^\s*(?:new\s+)?(?:Uri\.parse|Uri\.https|Uri\.http|URL|URI\.create|URI|Url|Uri)\s*\(\s*(?:string\s*:\s*)?", re.I
)


def mask_comments(text: str, extension: str) -> str:
    """Blank out comments but keep every line and column where they were."""
    pattern = PYTHON_TOKENS if extension == ".py" else C_STYLE_TOKENS

    def blank(match: "re.Match[str]") -> str:
        token = match.group(0)
        if not token.startswith("#" if extension == ".py" else ("//", "/*")):
            return token
        return re.sub(r"[^\n]", " ", token)

    return pattern.sub(blank, text)


def scan_arguments(text: str, start: int) -> Tuple[List[Tuple[str, int]], int]:
    """Split call arguments. start is the index just after the opening bracket.

    Returns each argument with its position, and the index of the closing bracket.
    The end is -1 when the call is never closed within a sensible distance.
    """
    arguments: List[Tuple[str, int]] = []
    depth = 0
    argument_start = start
    index = start
    limit = min(len(text), start + MAX_SCAN)
    opening = "([{"
    closing = ")]}"

    while index < limit:
        character = text[index]
        if character in "'\"`":
            index = skip_string(text, index, limit)
            continue
        if character in opening:
            depth += 1
        elif character in closing:
            if depth == 0:
                piece = text[argument_start:index]
                if piece.strip():
                    arguments.append((piece.strip(), argument_start + len(piece) - len(piece.lstrip())))
                return arguments, index
            depth -= 1
        elif character == "," and depth == 0:
            piece = text[argument_start:index]
            arguments.append((piece.strip(), argument_start + len(piece) - len(piece.lstrip())))
            argument_start = index + 1
        index += 1

    return arguments, -1


def skip_string(text: str, index: int, limit: int) -> int:
    quote = text[index]
    if quote == "`":
        template = TEMPLATE.match(text, index, limit)
        return template.end() if template else limit
    index += 1
    while index < limit:
        if text[index] == "\\":
            index += 2
            continue
        if text[index] == quote:
            return index + 1
        if text[index] == "\n":
            return index
        index += 1
    return limit


def balanced_literal(text: str) -> Optional[str]:
    """Return the {...} or [...] literal at the start of text, brackets included."""
    text = text.strip()
    if not text or text[0] not in "{[":
        return None
    closer = "}" if text[0] == "{" else "]"
    _, end = scan_arguments(text, 1)
    if end == -1 or text[end] != closer:
        return None
    return text[: end + 1]


def parse_object(literal: str) -> Tuple[List[Tuple[str, str]], bool]:
    """Read a {...} literal. Returns (key, value text) pairs and whether it is not fully known.

    The second value is True when the literal has a spread like ...other or a computed key.
    """
    inner = literal.strip()[1:-1]
    items, _ = scan_arguments(inner + ")", 0)
    pairs: List[Tuple[str, str]] = []
    is_open = False

    for item, _position in items:
        if not item:
            continue
        if item.startswith(("...", "**")):
            is_open = True
            continue
        keyed = re.match(r"""^(?:(['"])(.+?)\1|([\w$-]+))\s*:\s*(.*)$""", item, re.S)
        if keyed:
            pairs.append((keyed.group(2) or keyed.group(3), keyed.group(4).strip()))
            continue
        if re.match(r"^[\w$]+$", item):
            pairs.append((item, item))
            continue
        is_open = True

    return pairs, is_open


def unwrap_encoder(value: str) -> str:
    """JSON.stringify({a: 1}) and jsonEncode({a: 1}) become {a: 1}."""
    match = re.match(r"^(?:JSON\.stringify|jsonEncode|json\.dumps|Json\.encodeToString|toJson)\s*\(", value.strip())
    if not match:
        return value
    arguments, end = scan_arguments(value.strip(), match.end())
    if end == -1 or not arguments:
        return value
    return arguments[0][0]


CONSTANT_START = re.compile(r"""[=:](?![=>])\s*(?=[rRfFbB]{0,2}['"`]|[A-Za-z_$][\w$.]*\s*\+)""")
CONSTANT_NAME = re.compile(r"""([A-Za-z_$][\w$]*)\s*(?::\s*[\w<>?\[\]., ]+?)?\s*$""")
STATEMENT_END = re.compile(r"[^\n;]*")


def slot(index: int) -> str:
    return f"\x01{index}\x01"


def fill_slots(template: str, arguments: Sequence[Optional[str]]) -> str:
    """Put the arguments of a call into a template. An argument that is missing or not a string stays unknown."""
    def fill(match: "re.Match[str]") -> str:
        index = int(match.group(1))
        return (arguments[index] if index < len(arguments) else None) or PARAMETER_MARK

    return SLOT.sub(fill, template)


def find_constants(masked_text: str, known: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Collect names that are assigned a plain string, like const BASE = '/api'.

    A name assigned different strings in the same file is dropped, since it is ambiguous.
    """
    candidates = []
    for match in CONSTANT_START.finditer(masked_text):
        before = masked_text[max(0, match.start() - 80):match.start()]
        name = CONSTANT_NAME.search(before)
        if name is None:
            continue
        expression = STATEMENT_END.match(masked_text, match.end()).group(0).rstrip().rstrip(",)")
        candidates.append((name.group(1), expression))

    constants: Dict[str, str] = {}
    for _ in range(3):
        found: Dict[str, str] = {}
        ambiguous = set()
        for name, expression in candidates:
            value = evaluate_string(expression, {**constants, **(known or {})})
            if value is None or not has_text(value) or len(value) > MAX_CONSTANT:
                continue
            if name in found and found[name] != value:
                ambiguous.add(name)
            found[name] = value
        found = {name: value for name, value in found.items() if name not in ambiguous}
        if found == constants:
            break
        constants = found

    return constants


def has_text(value: str) -> bool:
    return bool(value.replace(PARAMETER_MARK, "").strip())


def evaluate_string(expression: str, constants: Dict[str, str]) -> Optional[str]:
    """Work out the string an expression builds. Unknown parts become PARAMETER_MARK.

    Returns None when the expression is not made of strings, names and plus signs.
    """
    expression = expression.strip()
    if not expression:
        return None

    wrapper = URL_WRAPPERS.match(expression)
    if wrapper:
        arguments, end = scan_arguments(expression, wrapper.end())
        if end == -1 or not arguments:
            return None
        has_host_first = re.match(r"^\s*Uri\.https?", wrapper.group(0)) is not None
        chosen = arguments[1][0] if has_host_first and len(arguments) > 1 else arguments[0][0]
        return evaluate_string(chosen, constants)

    pieces: List[str] = []
    remaining = expression

    while remaining:
        literal = STRING_LITERAL.match(remaining)
        if remaining[0] == "`":
            end = skip_string(remaining, 0, len(remaining))
            pieces.append(decode_string("", "`", remaining[1:end - 1], constants))
            remaining = remaining[end:]
        elif literal:
            pieces.append(decode_string(literal.group(1), literal.group(2), literal.group(3), constants))
            remaining = remaining[literal.end():]
        else:
            number = NUMBER.match(remaining)
            chain = IDENTIFIER_CHAIN.match(remaining)
            if number:
                pieces.append(number.group(1))
                remaining = remaining[number.end():]
            elif chain:
                name = re.split(r"\s*(?:\?\.|\.|!\.)\s*", chain.group(1))[-1]
                remaining = remaining[chain.end():]
                if remaining.startswith("("):
                    arguments, end = scan_arguments(remaining, 1)
                    if end == -1:
                        return None
                    remaining = remaining[end + 1:]
                    pieces.append(call_value(name, arguments, constants) or PARAMETER_MARK)
                else:
                    pieces.append(constants.get(name, PARAMETER_MARK))
            else:
                return None

        remaining = remaining.lstrip()
        if not remaining:
            break
        if remaining[0] == "+":
            remaining = remaining[1:]
            continue
        if remaining[0] == "." and remaining.startswith((".toString", ".trim")):
            _, end = scan_arguments(remaining, remaining.find("(") + 1)
            remaining = remaining[end + 1:].lstrip() if end != -1 else ""
            continue
        return None

    if not pieces:
        return None
    joined = "".join(pieces)
    return joined[:1] + joined[1:].replace(CALL_MARK, PARAMETER_MARK)


def call_value(name: str, arguments: List[Tuple[str, int]], constants: Dict[str, str]) -> Optional[str]:
    """The path a small function like job(id) builds, when the file defines one. They are stored as 'job('."""
    template = constants.get(name + "(")
    if template is None:
        return None
    return fill_slots(template, [evaluate_string(text, constants) for text, _ in arguments])


def decode_string(prefix: str, quote: str, body: str, constants: Dict[str, str]) -> str:
    is_python_format = "f" in prefix.lower()
    is_template = quote == "`" or (not prefix and quote in "\"'")

    def replace_expression(inner: str) -> str:
        inner = inner.strip()
        if re.match(r"^[A-Za-z_$][\w$]*$", inner) and inner in constants:
            return constants[inner]
        if re.match(r"^[\w$.]+$", inner):
            tail = re.split(r"[.]", inner)[-1]
            if tail in constants and "." in inner and inner.split(".")[0] in ("this", "self", "Config", "config"):
                return constants[tail]
        called = re.match(r"^(?:[\w$]+\.)*([\w$]+)\(", inner)
        if called and inner.endswith(")"):
            value = call_value(called.group(1), scan_arguments(inner, called.end())[0], constants)
            if value is not None:
                return value
        if "(" in inner and not BASE_URL_NAME.search(inner.split("(")[0]):
            return CALL_MARK
        return PARAMETER_MARK

    if is_python_format:
        body = re.sub(r"\{([^{}]*)\}", lambda m: replace_expression(m.group(1)), body)
    if is_template:
        body = INTERPOLATION.sub(lambda m: replace_expression(m.group(1)), body)
        body = re.sub(r"\\\(([^()]*)\)", lambda m: replace_expression(m.group(1)), body)
        body = re.sub(r"\$([A-Za-z_]\w*)", lambda m: replace_expression(m.group(1)), body)
    return body
