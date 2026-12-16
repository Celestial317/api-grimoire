"""A small corpus of the ways real code calls an API, each with the answer a person would give.

If a change to the scanner loses one of these, this test says which.
"""

import pytest

from api_grimoire.call_finder import find_calls_in_text

IDS = {"listBooks", "getBook"}

CORPUS = [
    # (name, extension, source, expected [(method, path)])
    ("axios get", ".ts", "axios.get('/books')", [("GET", "/books")]),
    ("axios get with generic", ".ts", "api.get<Book[]>('/books')", [("GET", "/books")]),
    ("axios post body", ".ts", "axios.post('/books', { title })", [("POST", "/books")]),
    ("template with id", ".ts", "axios.delete(`/books/${id}`)", [("DELETE", "/books/{param}")]),
    ("concatenation", ".js", "http.put('/books/' + id, data)", [("PUT", "/books/{param}")]),
    ("base constant", ".ts", "const BASE = '/api'\naxios.get(BASE + '/books')", [("GET", "/api/books")]),
    ("template constant", ".ts", "const U = `/api/books`\naxios.get(U)", [("GET", "/api/books")]),
    ("env base url", ".ts", "axios.get(`${process.env.API}/books`)", [("GET", "/books")]),
    ("full url", ".ts", "axios.get('https://h.example.com/v1/books?page=2')", [("GET", "/v1/books")]),
    ("fetch default", ".ts", "fetch('/books')", [("GET", "/books")]),
    ("fetch post", ".ts", "fetch('/books', { method: 'POST', body })", [("POST", "/books")]),
    ("fetch template", ".ts", "fetch(`${API_URL}/books/${id}`, { method: 'PATCH' })", [("PATCH", "/books/{param}")]),
    ("await fetch json", ".tsx", "const r = await (await fetch('/books')).json()", [("GET", "/books")]),
    ("axios request object", ".ts", "axios.request({ url: '/books', method: 'delete' })", [("DELETE", "/books")]),
    ("axios config call", ".ts", "axios({ url: '/books', method: 'post' })", [("POST", "/books")]),
    ("multiline call", ".ts", "axios\n  .get(\n    '/books',\n    { params: { a: 1 } }\n  )", [("GET", "/books")]),
    ("python requests", ".py", "requests.get('/books')", [("GET", "/books")]),
    ("python f string", ".py", "requests.delete(f'/books/{book_id}')", [("DELETE", "/books/{param}")]),
    ("python session", ".py", "session.post(BASE + '/books', json=data)", [("POST", "/books")]),
    ("python httpx", ".py", "client.patch(f'{BASE}/books/{i}', json={})", [("PATCH", "/books/{param}")]),
    ("python request method", ".py", "s.request('PUT', '/books/1')", [("PUT", "/books/1")]),
    ("dart http", ".dart", "http.get(Uri.parse('$base/books'))", [("GET", "/books")]),
    ("dart dio", ".dart", "dio.post('/books', data: body)", [("POST", "/books")]),
    ("dart interpolation", ".dart", "dio.get('/books/${book.id}/pages')", [("GET", "/books/{param}/pages")]),
    ("dart https", ".dart", "http.get(Uri.https('h.com', '/v1/books'))", [("GET", "/v1/books")]),
    ("kotlin retrofit", ".kt", '@GET("books")\nsuspend fun list(): List<Book>', [("GET", "/books")]),
    ("kotlin retrofit param", ".kt", '@DELETE("books/{id}")\nfun remove()', [("DELETE", "/books/{param}")]),
    ("kotlin ktor", ".kt", 'client.get("$base/books")', [("GET", "/books")]),
    ("swift alamofire", ".swift", 'AF.request("/books", method: .post)', [("POST", "/books")]),
    ("java okhttp style", ".java", 'client.delete("/books/" + id);', [("DELETE", "/books/{param}")]),
    ("generated client", ".ts", "const page = api.listBooks()", [("GET", "__op__")]),
    ("generated client chain", ".ts", "this.api.getBook(id)", [("GET", "__op__")]),
    # things that must NOT be reported as calls
    ("map get", ".ts", "const v = cache.get('books')", []),
    ("map get variable", ".ts", "const v = cache.get(key)", []),
    ("python dict get", ".py", "value = data.get('name')", []),
    ("relative non path", ".ts", "fetch('data.json').then(r => r)", ["dynamic"]),
    ("line comment", ".ts", "// axios.get('/books')", []),
    ("block comment", ".ts", "/* axios.get('/books') */", []),
    ("python comment", ".py", "# requests.get('/books')", []),
    ("string that holds code", ".ts", "const doc = \"call axios.get('/books') to list\"", []),
    ("unrelated method name", ".ts", "obj.render('/books')", []),
    ("own function named like an operation", ".ts", "function listBooks() {}\nlistBooks()", []),
]


@pytest.mark.parametrize("name,extension,source,expected", CORPUS, ids=[row[0] for row in CORPUS])
def test_the_corpus(name, extension, source, expected):
    calls = find_calls_in_text(source, "web", "app", "f", IDS, None, extension)
    found = []
    for call in calls:
        if call.operation_id:
            found.append(("GET", "__op__"))
        elif call.path is None:
            found.append("dynamic")
        else:
            found.append((call.method, call.path))

    assert found == expected
