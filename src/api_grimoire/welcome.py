import textwrap
from typing import List

from .banner import RESET, banner_color_lines, banner_text, banner_width, foreground

BORDER = "#f28c28"
ACCENT = "#ffd23f"
MUTED = "#a89f91"
BOLD = "\x1b[1m"

SUMMARY = "Checks that each app only calls API routes from its own OpenAPI surface."

COMMANDS = [
    ("api-grimoire init", "find specs and apps, write the config"),
    ("api-grimoire check", "find calls that do not match the specs"),
    ("api-grimoire impact listBooks", "who calls this operation?"),
    ("api-grimoire --help", "every command and option"),
]


def shorten_left(text: str, width: int) -> str:
    return text if len(text) <= width else "…" + text[-(width - 1):]


def welcome_text(version: str, folder: str, color: bool) -> str:
    inner = banner_width() + 4
    content = inner - 4

    def tint(text: str, code: str) -> str:
        return code + text + RESET if color else text

    rows: List = [("", 0)]
    banner = banner_color_lines() if color else banner_text().split("\n")
    for line in banner:
        rows.append((line, content if color else len(line)))
    rows.append(("", 0))
    for line in textwrap.wrap(SUMMARY, content):
        rows.append((line, len(line)))
    rows.append(("", 0))
    rows.append((tint("Get started", BOLD), len("Get started")))
    longest = max(len(command) for command, _ in COMMANDS)
    for command, note in COMMANDS:
        text = "  " + command.ljust(longest) + "  " + note
        plain = text if len(text) <= content else text[:content]
        styled = "  " + tint(command.ljust(longest), foreground(ACCENT) if color else "") + "  " + tint(note, foreground(MUTED) if color else "")
        rows.append((styled if len(text) <= content else plain, len(plain)))
    rows.append(("", 0))
    where = "in " + shorten_left(folder, content - 3)
    rows.append((tint(where, foreground(MUTED) if color else ""), len(where)))
    rows.append(("", 0))

    edge = (foreground(BORDER) if color else "")
    end = RESET if color else ""
    title = f" api-grimoire v{version} "
    top = edge + "╭─" + title + "─" * (inner - len(title) - 1) + "╮" + end
    bottom = edge + "╰" + "─" * inner + "╯" + end
    lines = [top]
    for text, visible in rows:
        lines.append(edge + "│" + end + "  " + text + " " * (content - visible) + "  " + edge + "│" + end)
    lines.append(bottom)
    return "\n".join(lines)
