from api_grimoire.banner import FONT, SPRITE, TITLE, banner_text, build_canvas, can_print, sprite_svg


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
    assert max(len(line) for line in lines) <= 70


def test_can_print_checks_the_encoding():
    assert can_print(banner_text(), "utf-8")
    assert not can_print(banner_text(), "cp1252")


def test_svg_has_a_square_for_every_coloured_pixel():
    svg = sprite_svg(pixel_size=4)

    coloured = sum(1 for row in SPRITE for pixel in row if pixel != ".")
    assert svg.count("<rect") == coloured
    assert svg.startswith("<svg")
