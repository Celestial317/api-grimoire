import os
import sys
from typing import List, Optional

TITLE = "API GRIMOIRE"
GAP = 3
LETTER_WIDTH = 3
LETTER_HEIGHT = 5

# The left half of an open book, one character per pixel. The right half is its mirror image.
# . empty   # outline   y pages   o lines of writing   r cover   R shaded cover   + sparkle
HALF_BOOK = [
    ".....+.....",
    "...........",
    "..#########",
    ".#yyyyyyyy#",
    ".#yoooooyy#",
    ".#yyyyyyyy#",
    ".#yooooooy#",
    ".#yyyyyyyy#",
    ".#yoooyyyy#",
    ".#yyyyyyyy#",
    "#rrrrrrrrr#",
    "#RRRRRRRRR#",
    ".##########",
    "...........",
]

SPRITE = [row + row[::-1] for row in HALF_BOOK]

SPRITE_COLORS = {
    "#": "#6b0f1a",
    "y": "#ffd23f",
    "o": "#f28c28",
    "r": "#d62828",
    "R": "#a31621",
    "+": "#fff3b0",
}

# The title fades from yellow on the left to red on the right.
TITLE_FROM = "#ffd23f"
TITLE_TO = "#e5383b"

# Pixels that stay empty when colour is not available, so the writing still shows on the pages.
PLAIN_GAPS = "o"

FONT = {
    "A": [".#.", "#.#", "###", "#.#", "#.#"],
    "P": ["###", "#.#", "###", "#..", "#.."],
    "I": ["###", ".#.", ".#.", ".#.", "###"],
    "G": ["###", "#..", "#.#", "#.#", "###"],
    "R": ["##.", "#.#", "##.", "#.#", "#.#"],
    "M": ["#.#", "###", "###", "#.#", "#.#"],
    "O": ["###", "#.#", "#.#", "#.#", "###"],
    "E": ["###", "#..", "##.", "#..", "###"],
    "-": ["...", "...", "###", "...", "..."],
    " ": ["...", "...", "...", "...", "..."],
}

RESET = "\x1b[0m"


def mix(start: str, end: str, share: float) -> str:
    parts = []
    for index in (1, 3, 5):
        low, high = int(start[index:index + 2], 16), int(end[index:index + 2], 16)
        parts.append(round(low + (high - low) * share))
    return "#{:02x}{:02x}{:02x}".format(*parts)


def build_canvas(title: str = TITLE) -> List[List[Optional[str]]]:
    """The book on the left, the title on the right. Each pixel is a colour, or None when empty."""
    sprite_width = len(SPRITE[0])
    title_width = len(title) * (LETTER_WIDTH + 1) - 1
    height = len(SPRITE)
    canvas: List[List[Optional[str]]] = [[None] * (sprite_width + GAP + title_width) for _ in range(height)]

    for y, row in enumerate(SPRITE):
        for x, pixel in enumerate(row):
            canvas[y][x] = SPRITE_COLORS.get(pixel)

    title_top = (height - LETTER_HEIGHT) // 2
    for index, character in enumerate(title):
        left = sprite_width + GAP + index * (LETTER_WIDTH + 1)
        for dy, letter_row in enumerate(FONT[character]):
            for dx, pixel in enumerate(letter_row):
                if pixel == "#":
                    column = left + dx - sprite_width - GAP
                    canvas[title_top + dy][left + dx] = mix(TITLE_FROM, TITLE_TO, column / max(title_width - 1, 1))

    return canvas


def banner_width(title: str = TITLE) -> int:
    return len(SPRITE[0]) + GAP + len(title) * (LETTER_WIDTH + 1) - 1


def banner_text(title: str = TITLE) -> str:
    """Plain text, two pixel rows per text row, using half blocks so every pixel stays square."""
    canvas = build_canvas(title)
    plain_gaps = {SPRITE_COLORS[key] for key in PLAIN_GAPS}
    lines = []
    for y in range(0, len(canvas), 2):
        line = ""
        for top, bottom in zip(canvas[y], canvas[y + 1]):
            top_on = top is not None and top not in plain_gaps
            bottom_on = bottom is not None and bottom not in plain_gaps
            line += "█" if top_on and bottom_on else "▀" if top_on else "▄" if bottom_on else " "
        lines.append(line.rstrip())
    return "\n".join(lines)


def foreground(color: str) -> str:
    return "\x1b[38;2;{};{};{}m".format(int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16))


def background(color: str) -> str:
    return "\x1b[48;2;{};{};{}m".format(int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16))


def banner_color_lines(title: str = TITLE) -> List[str]:
    """The same banner in full colour. A half block shows the top pixel in the foreground and the bottom one behind it."""
    canvas = build_canvas(title)
    lines = []
    for y in range(0, len(canvas), 2):
        line = ""
        for top, bottom in zip(canvas[y], canvas[y + 1]):
            if top is None and bottom is None:
                line += " "
            elif top == bottom:
                line += foreground(top) + "█" + RESET
            elif bottom is None:
                line += foreground(top) + "▀" + RESET
            elif top is None:
                line += foreground(bottom) + "▄" + RESET
            else:
                line += foreground(top) + background(bottom) + "▀" + RESET
        lines.append(line)
    return lines


def supports_color(stream=None) -> bool:
    stream = stream or sys.stdout
    if os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return False
    if not hasattr(stream, "isatty") or not stream.isatty():
        return False
    if os.name == "nt":
        try:
            import ctypes

            kernel = ctypes.windll.kernel32
            handle = kernel.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
                return False
            kernel.SetConsoleMode(handle, mode.value | 0x0004)
        except (AttributeError, OSError):
            return False
    return True


def can_print(text: str, encoding: str) -> bool:
    try:
        text.encode(encoding or "ascii")
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def sprite_svg(pixel_size: int = 4) -> str:
    width = len(SPRITE[0]) * pixel_size
    height = len(SPRITE) * pixel_size
    squares = []
    for y, row in enumerate(SPRITE):
        for x, pixel in enumerate(row):
            if pixel in SPRITE_COLORS:
                squares.append(
                    f'<rect x="{x * pixel_size}" y="{y * pixel_size}" '
                    f'width="{pixel_size}" height="{pixel_size}" fill="{SPRITE_COLORS[pixel]}"/>'
                )
    return (
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'shape-rendering="crispEdges" role="img" aria-label="pixel art open spellbook">'
        + "".join(squares)
        + "</svg>"
    )
