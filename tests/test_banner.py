from api_grimoire.banner import (
    FONT,
    SPRITE,
    SPRITE_COLORS,
    TITLE,
    banner_color_lines,
    banner_text,
    build_canvas,
    can_print,
    sprite_svg,
    supports_color,
)
from api_grimoire.welcome import welcome_text


def test_every_sprite_row_has_the_same_width():
    assert len({len(row) for row in SPRITE}) == 1


def test_the_font_has_every_letter_of_the_title():
    assert all(character in FONT for character in TITLE)
    assert all(len(rows) == 5 and all(len(row) == 3 for row in rows) for rows in FONT.values())


def test_canvas_has_an_even_height_so_half_blocks_fit():
    assert len(build_canvas()) % 2 == 0


def test_banner_fits_in_a_terminal():
    lines = banner_text().split("\n")

    assert len(lines) == 7
    assert max(len(line) for line in lines) <= 74


def test_can_print_checks_the_encoding():
    assert can_print(banner_text(), "utf-8")
    assert not can_print(banner_text(), "cp1252")


def test_svg_has_a_square_for_every_coloured_pixel():
    svg = sprite_svg(pixel_size=4)

    coloured = sum(1 for row in SPRITE for pixel in row if pixel != ".")
    assert svg.count("<rect") == coloured
    assert svg.startswith("<svg")


def test_every_sprite_pixel_has_a_colour():
    used = {pixel for row in SPRITE for pixel in row} - {"."}

    assert used <= set(SPRITE_COLORS)


def test_book_is_red_and_yellow():
    assert SPRITE_COLORS["r"] == "#d62828"
    assert SPRITE_COLORS["y"] == "#ffd23f"


def test_colour_banner_has_the_same_rows_as_the_plain_one():
    colour = banner_color_lines()

    assert len(colour) == len(banner_text().split("\n"))
    assert all("\x1b[38;2;" in line for line in colour[1:-1])


def test_no_colour_when_output_is_not_a_terminal(monkeypatch):
    class Pipe:
        def isatty(self):
            return False

    assert not supports_color(Pipe())


def test_no_colour_flag_wins(monkeypatch):
    class Terminal:
        def isatty(self):
            return True

    monkeypatch.setenv("NO_COLOR", "1")

    assert not supports_color(Terminal())


def test_welcome_box_lines_all_have_the_same_width():
    lines = welcome_text("1.2.3", "/some/folder", color=False).split("\n")

    assert len({len(line) for line in lines}) == 1
    assert "api-grimoire v1.2.3" in lines[0]
    assert any("api-grimoire init" in line for line in lines)


def test_welcome_box_shortens_a_long_folder():
    lines = welcome_text("1.0.0", "/very/long/" * 20, color=False).split("\n")

    assert len({len(line) for line in lines}) == 1
