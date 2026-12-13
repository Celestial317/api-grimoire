import os
import re
from typing import List, Optional, Set
from urllib.parse import urlparse

from .models import Call

SOURCE_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".dart", ".kt", ".swift", ".java", ".py")
SKIPPED_FOLDERS = {
    "node_modules", "generated", ".git", "build", "dist", "__pycache__", ".dart_tool",
    "test", "tests", "__tests__",
}
COMMENT_STARTS = ("//", "#", "*", "/*")

# .get('/books')  .post("https://host/books")  .put(`/books/${id}`)
VERB_CALL = re.compile(r"\.(get|post|put|patch|delete)\(\s*(['\"`])((?:/|https?://)[^'\"`\n]*)\2")
# fetch('/books')  fetch(`${base}/books`)
FETCH_WITH_TEXT = re.compile(r"\bfetch\(\s*(['\"`])([^'\"`\n]*)\1")
# fetch(url)  fetch(options.url)
FETCH_WITH_VARIABLE = re.compile(r"\bfetch\(\s*([A-Za-z_][\w.]*)\s*[,)]")
# .listBooks(
ANY_METHOD_CALL = re.compile(r"\.(\w+)\s*\(")
FETCH_METHOD_OPTION = re.compile(r"""method\s*:\s*['"](\w+)['"]""")

LEADING_VARIABLE = re.compile(r"^(\$\{[^}]*\}|\$\w+)(?=/)")
ANY_VARIABLE = re.compile(r"\$\{[^}]*\}|\$\w+")


def find_calls(
    surface: str,
    app_path: str,
    known_operation_ids: Set[str],
    ignore: List[str],
    report_root: str,
) -> List[Call]:
    app_name = to_report_path(app_path, report_root)
    calls = []

    for file_path in list_source_files(app_path, ignore):
        with open(file_path, encoding="utf-8", errors="replace") as source_file:
            text = source_file.read()
        shown_path = to_report_path(file_path, report_root)
        calls.extend(find_calls_in_text(text, surface, app_name, shown_path, known_operation_ids))

    return calls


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


def find_calls_in_text(
    text: str, surface: str, app: str, file: str, known_operation_ids: Set[str]
) -> List[Call]:
    calls = []

    def add(position: int, **details) -> None:
        if is_commented_out(text, position):
            return
        calls.append(Call(surface=surface, app=app, file=file, line=line_number(text, position), **details))

    for match in VERB_CALL.finditer(text):
        path = normalize_path(with_trailing_parameter(text, match.group(3), match.end()))
        if path is None:
            add(match.start())
        else:
            add(match.start(), method=match.group(1).upper(), path=path)

    for match in FETCH_WITH_TEXT.finditer(text):
        path = normalize_path(with_trailing_parameter(text, match.group(2), match.end()))
        if path is None:
            add(match.start())
        else:
            add(match.start(), method=read_fetch_method(text, match.end()), path=path)

    for match in FETCH_WITH_VARIABLE.finditer(text):
        add(match.start())

    for match in ANY_METHOD_CALL.finditer(text):
        if match.group(1) in known_operation_ids:
            add(match.start(), operation_id=match.group(1))

    return sorted(calls, key=lambda call: call.line)


def with_trailing_parameter(text: str, raw_path: str, end: int) -> str:
    """'/books/' + id  becomes  '/books/{param}'."""
    next_characters = text[end:end + 10].lstrip()
    if raw_path.endswith("/") and next_characters.startswith("+"):
        return raw_path + "{param}"
    return raw_path


def read_fetch_method(text: str, end: int) -> str:
    options = text[end:end + 200]
    next_fetch = options.find("fetch(")
    if next_fetch != -1:
        options = options[:next_fetch]

    option = FETCH_METHOD_OPTION.search(options)
    return option.group(1).upper() if option else "GET"


def normalize_path(raw_path: str) -> Optional[str]:
    """Turn what the code wrote into a plain '/books/{param}' path.

    Returns None when no path can be worked out, for example fetch(`${url}`).
    """
    path = raw_path
    if path.startswith("http"):
        path = urlparse(path).path

    path = LEADING_VARIABLE.sub("", path)
    path = path.split("?")[0].split("#")[0]
    path = ANY_VARIABLE.sub("{param}", path)

    if not path.startswith("/"):
        return None
    if len(path) > 1:
        path = path.rstrip("/")
    return path


def line_number(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1


def is_commented_out(text: str, position: int) -> bool:
    line_start = text.rfind("\n", 0, position) + 1
    return text[line_start:position].lstrip().startswith(COMMENT_STARTS)
