import os

from api_grimoire.call_finder import find_calls, find_calls_in_text, normalize_path

KNOWN_IDS = {"listBooks", "removeBook"}


def find(text):
    return find_calls_in_text(text, "web", "app", "file.ts", KNOWN_IDS)


def test_normalize_keeps_a_plain_path():
    assert normalize_path("/books") == "/books"


def test_normalize_turns_variables_into_parameters():
    assert normalize_path("/books/${id}") == "/books/{param}"
    assert normalize_path("/books/$bookId/pages") == "/books/{param}/pages"


def test_normalize_drops_a_leading_base_url_variable():
    assert normalize_path("${baseUrl}/books") == "/books"


def test_normalize_drops_host_query_and_trailing_slash():
    assert normalize_path("https://shop.example.com/api/v1/books/?page=2") == "/api/v1/books"


def test_normalize_gives_up_when_there_is_no_path():
    assert normalize_path("${url}") is None
    assert normalize_path("books") is None


def test_verb_call_gets_its_method_and_path():
    calls = find("axios.post('/books', body)")

    assert (calls[0].method, calls[0].path) == ("POST", "/books")


def test_fetch_defaults_to_get_and_reads_the_method_option():
    plain, with_method = find("fetch('/a')\nfetch('/b', { method: 'DELETE' })")

    assert plain.method == "GET"
    assert with_method.method == "DELETE"


def test_fetch_method_option_is_not_taken_from_the_next_fetch():
    first, second = find("fetch('/a')\nfetch('/b', { method: 'PUT' })")

    assert first.method == "GET"
    assert second.method == "PUT"


def test_string_added_to_a_variable_becomes_a_parameter():
    calls = find("axios.get('/books/' + id)")

    assert calls[0].path == "/books/{param}"


def test_fetch_with_a_variable_is_a_call_without_a_path():
    calls = find("fetch(url)")

    assert calls[0].path is None
    assert calls[0].operation_id is None


def test_known_operation_ids_are_found_and_others_are_not():
    calls = find("api.listBooks()\napi.somethingElse()")

    assert [call.operation_id for call in calls] == ["listBooks"]


def test_lookups_with_a_plain_key_are_not_api_calls():
    assert find("cache.get('books')") == []


def test_commented_out_calls_are_ignored():
    assert find("// fetch('/a')\n/*\n * api.listBooks()\n axios.get('/b')\n*/") == []
    assert find_calls_in_text("# requests.get('/b')", "web", "app", "file.py", KNOWN_IDS, extension=".py") == []


def test_line_numbers_start_at_one():
    calls = find("\n\nfetch('/a')")

    assert calls[0].line == 3


def test_finds_calls_in_the_fixture_apps(shop_dir):
    calls = find_calls(
        "storefront", os.path.join(shop_dir, "storefront_app"), {"listBooks", "removeBook"}, [], shop_dir
    )

    files = {call.file for call in calls}
    assert files == {"storefront_app/src/catalog.ts", "storefront_app/src/orders.ts"}
    assert calls[0].app == "storefront_app"

    routes = {(call.method, call.path) for call in calls if call.path}
    assert ("GET", "/api/v1/books/{param}") in routes
    assert ("DELETE", "/api/v1/orders") in routes
    assert ("GET", "/api/v1/commented-out-route") not in routes


def test_ignore_list_skips_a_folder(shop_dir):
    calls = find_calls("storefront", os.path.join(shop_dir, "storefront_app"), set(), ["src"], shop_dir)

    assert calls == []
