from api_grimoire.source_text import (
    PARAMETER_MARK,
    balanced_literal,
    evaluate_string,
    find_constants,
    mask_comments,
    parse_object,
    scan_arguments,
    unwrap_encoder,
)


def test_comments_are_blanked_but_lines_stay_in_place():
    masked = mask_comments("a // one\nb /* two\nthree */ c", ".ts")

    assert masked.split("\n")[0].strip() == "a"
    assert masked.count("\n") == 2
    assert masked.rstrip().endswith("c")


def test_comment_marks_inside_strings_are_kept():
    assert "https://host/x" in mask_comments("fetch('https://host/x') // note", ".ts")


def test_python_hash_comments_are_blanked_only_in_python_files():
    assert "get" not in mask_comments("# requests.get('/a')", ".py")
    assert "private" in mask_comments("#private = 1", ".ts")


def test_arguments_are_split_at_the_top_level_only():
    arguments, end = scan_arguments("'/a', {b: 1, c: [1, 2]}, f(x, y))", 0)

    assert [text for text, _ in arguments] == ["'/a'", "{b: 1, c: [1, 2]}", "f(x, y)"]
    assert end == len("'/a', {b: 1, c: [1, 2]}, f(x, y)")


def test_an_unclosed_call_gives_up():
    assert scan_arguments("'/a', 'b'", 0)[1] == -1


def test_object_keys_are_read_with_spreads_and_shorthand():
    pairs, is_open = parse_object("{title: 'x', 'price-eur': 2, isbn, ...extra}")

    assert [key for key, _ in pairs] == ["title", "price-eur", "isbn"]
    assert is_open is True


def test_balanced_literal_cuts_at_the_matching_bracket():
    assert balanced_literal("{a: {b: 1}} , more") == "{a: {b: 1}}"
    assert balanced_literal("variable") is None


def test_encoders_are_unwrapped():
    assert unwrap_encoder("JSON.stringify({a: 1})") == "{a: 1}"
    assert unwrap_encoder("jsonEncode({'a': 1})") == "{'a': 1}"


def test_constants_are_followed_through_other_constants():
    constants = find_constants("const BASE = 'https://h.com/api';\nconst URL = `${BASE}/books`;\n")

    assert constants["URL"] == "https://h.com/api/books"


def test_a_name_with_two_different_values_is_dropped():
    assert "PATH" not in find_constants("const PATH = '/a';\nfunction f() { const PATH = '/b'; }\n")


def test_strings_are_evaluated_in_many_languages():
    constants = {"BASE": "/api"}

    assert evaluate_string("BASE + '/books/' + id", constants) == "/api/books/" + PARAMETER_MARK
    assert evaluate_string("`${BASE}/books/${id}`", constants) == "/api/books/" + PARAMETER_MARK
    assert evaluate_string("f'/p/{pid}'", {}) == "/p/" + PARAMETER_MARK
    assert evaluate_string("Uri.parse('$base/z/$id')", {}) == PARAMETER_MARK + "/z/" + PARAMETER_MARK
    assert evaluate_string("'/x/\\(item)'", {}) == "/x/" + PARAMETER_MARK


def test_calls_inside_an_expression_become_parameters():
    assert evaluate_string("'/a/' + encodeURIComponent(name)", {}) == "/a/" + PARAMETER_MARK


def test_an_expression_that_is_not_a_string_gives_none():
    assert evaluate_string("{a: 1}", {}) is None
