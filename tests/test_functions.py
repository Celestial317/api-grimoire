"""Functions, scopes and the call graph: which route does a call end up at?"""

import pytest

from api_grimoire.call_finder import find_calls_in_text, find_function_rules
from api_grimoire.functions import SourceFile, link_rules
from api_grimoire.source_text import find_constants


def calls_in(files, ids=(), extension=".ts"):
    """Scan one or more files of an app together, the way the scanner does."""
    files = {"a": files} if isinstance(files, str) else files
    shared, own = link_rules({name: find_function_rules(text, extension) for name, text in files.items()}, {})
    return [
        call
        for name, text in files.items()
        for call in find_calls_in_text(text, "web", "app", name, set(ids), {**shared, **own.get(name, {})}, extension)
    ]


def routes(files, **options):
    return [(call.method, call.path) for call in calls_in(files, **options)]


def names_and_bodies(text, extension=".ts"):
    source = SourceFile(text, extension)
    return {function.name: source.masked[function.start:function.end + 1].strip() for function in source.functions}


# Where a function ends


@pytest.mark.parametrize("extension, text, name, inside", [
    (".ts", "async function one(a = pick(), b?: { c: string }): Promise<{ id: string }> { return 1 }\nafter()", "one", "return 1"),
    (".ts", "const one = async (a: string): Promise<Map<string, Book>> => load(a, { b: 1 });\nafter()", "one", "load(a, { b: 1 })"),
    (".ts", "const api = { zero: 1, one: (id) => load(id), two: 2 }\nafter()", "one", "load(id)"),
    (".ts", "const one = id => load(id)\nafter()", "one", "load(id)"),
    (".dart", "Future<Book> one(String id) async => load(id);\nafter();", "one", "load(id)"),
    (".kt", "fun one(id: String): Book = load(id)\nafter()", "one", "load(id)"),
    (".java", "public Book one(String id) throws IOException { return load(id); }\nafter();", "one", "return load(id)"),
    (".swift", "func one(id: String) async throws -> Book { return load(id) }\nafter()", "one", "return load(id)"),
    (".py", "def one(self, id):\n    if id:\n        return load(id)\n\nafter()", "one", "return load(id)"),
])
def test_a_function_ends_where_its_body_ends(extension, text, name, inside):
    body = names_and_bodies(text, extension)[name]

    assert inside in body
    assert "after" not in body


def test_brackets_and_quotes_inside_strings_and_regexes_do_not_count():
    text = "function one(s) {\n  const t = '}'\n  return /[\"'{]/.test(s) ? `\"${s.replace(/\"/g, '')}}\"` : s\n}\nafter()"

    assert names_and_bodies(text)["one"].endswith(": s\n}")


def test_a_call_followed_by_a_function_is_not_a_definition():
    assert list(names_and_bodies("const x = useState(false)\n\nasync function submit() { go() }")) == ["submit"]


# Following functions to their route


def test_a_path_built_by_a_small_function():
    text = "const book = (id) => `/books/${encodeURIComponent(id)}`\napi.post(`${book(id)}/loan`)\napi.get(book(id))"

    assert routes(text) == [("POST", "/books/{param}/loan"), ("GET", "/books/{param}")]


def test_an_argument_of_a_path_function_is_filled_in():
    assert routes("const page = (id, part) => `/books/${id}/${part}`\napi.get(page(id, 'cover'))") == [("GET", "/books/{param}/cover")]


def test_a_function_that_is_given_the_end_of_a_path():
    text = (
        "const act = (id, action, body) =>\n  t.request({ method: 'POST', path: `/books/${enc(id)}/${action}`, body })\n"
        "const api = { lend: (id) => act(id, 'lend'), giveBack: (id) => act(id, 'give-back') }"
    )

    assert routes(text) == [("POST", "/books/{param}/{param}"), ("POST", "/books/{param}/lend"), ("POST", "/books/{param}/give-back")]


def test_the_own_function_decides_the_route_and_not_the_operation_id():
    files = {
        "client": "export const books = (t) => ({ listBooks: (page) => t.request({ path: '/staff/books', query: page }) })",
        "screen": "const books = await api.listBooks()",
    }
    calls = calls_in(files, ids=["listBooks"])

    assert [(call.path, call.operation_id, call.only_follows) for call in calls] == [("/staff/books", None, False), ("/staff/books", None, True)]


def test_functions_are_followed_through_several_files():
    files = {
        "http": "export function callShop(path, method) { return fetch(BASE + path, { method }) }",
        "short": "export const read = (path) => callShop(path, 'GET')",
        "books": "export const loadBook = (id) => read(`/books/${id}`)",
        "screen": "api.loadBook(7)",
    }

    found = [(call.file, call.path) for call in calls_in(files)]

    assert ("books", "/books/{param}") in found
    assert ("screen", "/books/7") in found


def test_one_name_with_two_routes_is_not_guessed():
    files = {
        "a": "const books = { list: () => http.get('/books') }",
        "b": "const loans = { list: () => http.get('/loans') }",
        "screen": "api.list()",
    }

    assert routes(files) == [("GET", "/books"), ("GET", "/loans")]


def test_a_function_in_the_same_file_wins_over_one_elsewhere():
    files = {
        "a": "const act = (id, what) => http.post(`/books/${id}/${what}`)\nconst x = () => act(1, 'lend')",
        "b": "const act = (id, what) => http.post(`/loans/${id}/${what}`)\nconst y = () => act(1, 'extend')",
    }

    assert ("POST", "/books/1/lend") in routes(files)
    assert ("POST", "/loans/1/extend") in routes(files)


def test_functions_that_call_each_other_do_not_loop():
    assert routes("const a = (p) => b(p, '/x')\nconst b = (p) => a(p, '/x')\na('/books')") == []


def test_a_set_or_a_map_is_not_a_request_helper():
    text = "function onChange(fn) { listeners.delete(fn) }\nfunction avg(list) { return cache.get(list) }\nonChange(callback)\navg(rows)"

    assert routes(text) == []


def test_python_and_dart_functions_are_followed_too():
    python = "def act(self, id, what):\n    return requests.post(f'/books/{id}/{what}')\n\ndef lend(self, id):\n    return self.act(id, 'lend')\n"
    dart = "Future act(String id, String what) => dio.post('/books/$id/$what');\nFuture lend(String id) => act(id, 'lend');"

    assert ("POST", "/books/{param}/lend") in routes(python, extension=".py")
    assert ("POST", "/books/{param}/lend") in routes(dart, extension=".dart")


# Variables


def body_of(text, extension=".ts"):
    call, = calls_in(text, extension=extension)
    return call.body_keys


def test_a_body_in_a_variable_is_read():
    assert body_of("const book = { title: t, price }\napi.post('/books', book)") == ("title", "price")
    assert body_of("const body = { title: t }\nfetch('/books', { method: 'POST', body: JSON.stringify(body) })") == ("title",)
    assert body_of("def f():\n    book = {'title': t}\n    requests.post('/books', json=book)", ".py") == ("title",)


def test_a_body_inside_a_request_object_is_read():
    assert body_of("t.request({ method: 'POST', path: '/books', body: { title: t } })") == ("title",)


@pytest.mark.parametrize("text", [
    "const book = { title: t }\nbook.price = 3\napi.post('/books', book)",
    "const book = { title: t }\nbook['price'] = 3\napi.post('/books', book)",
    "const book = { title: t }\nObject.assign(book, more)\napi.post('/books', book)",
    "let book = { title: t }\nif (x) { book = other }\napi.post('/books', book)",
    "const book = { title: t }\nfunction save(book) { api.post('/books', book) }",
    "function a() { const book = { title: t } }\nfunction b() { api.post('/books', book) }",
])
def test_a_body_that_may_be_something_else_is_left_alone(text):
    assert body_of(text) is None


def test_the_nearest_variable_wins():
    text = "const book = { wrong: 1 }\nfunction save() {\n  const book = { title: t }\n  return api.post('/books', book)\n}"

    assert body_of(text) == ("title",)


def test_two_functions_can_use_the_same_name_for_different_urls():
    text = "function a() { const url = `/books/${id}`; return api.get(url) }\nfunction b() { const url = '/loans'; return api.get(url) }"

    assert routes(text) == [("GET", "/books/{param}"), ("GET", "/loans")]


# Methods and paths that are only partly known


def test_a_method_that_cannot_be_read_is_unknown_and_not_get():
    assert routes("fetch('/books', options)") == [(None, "/books")]
    assert routes("fetch('/books', { ...init })") == [(None, "/books")]
    assert routes("fetch('/books', { method: isNew ? 'POST' : 'PUT' })") == [(None, "/books")]
    assert routes("const options = { method: 'POST' }\nfetch('/books', options)") == [("POST", "/books")]


def test_an_unknown_part_glued_to_the_end_is_a_query():
    call, = calls_in("api.get(`/books${filters}`)")

    assert (call.path, call.query_open) == ("/books", True)


def test_a_template_inside_a_template_is_read():
    assert routes("api.get(`/books/${id}${page ? `?page=${page}` : ''}`)") == [("GET", "/books/{param}")]


def test_a_web_socket_is_a_get():
    assert routes("new WebSocket(`${base}/live`)\nplatform.openSocket('wss://shop.example/live')") == [("GET", "/live"), ("GET", "/live")]


def test_a_constant_that_mentions_itself_stops_growing():
    assert len(find_constants("const a = `" + "${a}/" * 60 + "`").get("a", "")) <= 2000
