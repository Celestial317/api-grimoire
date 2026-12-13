from typing import List

TITLE = "API-GRIMOIRE"
GAP = 3
LETTER_WIDTH = 3
LETTER_HEIGHT = 5

# One character per pixel.
# . empty   # outline   o cover   p pages   + sparkle   * star cut into the cover
SPRITE = [
    "...+.....+......",
    "................",
    "..############..",
    "..#oooooooooo##.",
    "..#ooooo*ooooo#p",
    "..#oooo***oooo#p",
    "..#ooo*****ooo#p",
    "..#oooo***oooo#p",
    "..#ooooo*ooooo#p",
    "..#oooooooooo##p",
    "..#oo#oooo#oo##p",
    "..############p.",
    "...pppppppppppp.",
    "................",
]

SPRITE_COLORS = {"#": "#2b1b4a", "o": "#6a3fb5", "p": "#f3e9c6", "+": "#ffd54f", "*": "#ffd54f"}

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
}


def build_canvas(title: str = TITLE) -> List[List[bool]]:
    """The spellbook on the left, the title on the right, as filled or empty pixels."""
    sprite_width = len(SPRITE[0])
    title_width = len(title) * (LETTER_WIDTH + 1) - 1
    height = len(SPRITE)
    canvas = [[False] * (sprite_width + GAP + title_width) for _ in range(height)]

    for y, row in enumerate(SPRITE):
        for x, pixel in enumerate(row):
            canvas[y][x] = pixel not in ".*"

    title_top = (height - LETTER_HEIGHT) // 2
    for index, character in enumerate(title):
        left = sprite_width + GAP + index * (LETTER_WIDTH + 1)
        for dy, letter_row in enumerate(FONT[character]):
            for dx, pixel in enumerate(letter_row):
                if pixel == "#":
                    canvas[title_top + dy][left + dx] = True

    return canvas


def banner_text(title: str = TITLE) -> str:
    """Two pixel rows per text row, using half blocks, so every pixel stays square."""
    canvas = build_canvas(title)
    lines = []
    for y in range(0, len(canvas), 2):
        line = ""
        for top, bottom in zip(canvas[y], canvas[y + 1]):
            line += "█" if top and bottom else "▀" if top else "▄" if bottom else " "
        lines.append(line.rstrip())
    return "\n".join(lines)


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
        f'shape-rendering="crispEdges" role="img" aria-label="pixel art spellbook">'
        + "".join(squares)
        + "</svg>"
    )
