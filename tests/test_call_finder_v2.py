from api_grimoire.call_finder import WrapperRule, find_calls_in_text, find_function_rules

IDS = {"listBooks"}


def find(text, extension=".ts", wrappers=None, responses=True):
    return find_calls_in_text(text, "web", "app", "file", IDS, wrappers, extension, None, responses)


def only(text, **kwargs):
    calls = find(text, **kwargs)
    assert len(calls) == 1, calls
    return calls[0]


def test_a_url_held_in_a_constant_is_resolved():
    call = only("const BASE = '/api'\nconst BOOKS = `${BASE}/books`\naxios.get(BOOKS)")

    assert (call.method, call.path) == ("GET", "/api/books")


def test_a_variable_named_like_a_url_that_cannot_be_resolved_is_reported_as_dynamic():
    call = only("axios.get(requestUrl)")

    assert call.path is None


def test_a_plain_variable_in_get_is_not_a_call():
    assert find("const value = cache.get(key)") == []


def test_python_f_strings_are_read():
    call = only("requests.put(f'/books/{book_id}', json={'title': t})", extension=".py")

    assert (call.method, call.path) == ("PUT", "/books/{param}")
    assert call.body_keys == ("title",)


def test_dart_interpolation_and_uri_parse_are_read():
    call = only("final r = await http.get(Uri.parse('$baseUrl/books/$id'));", extension=".dart")

    assert call.path == "/books/{param}"


def test_swift_style_request_with_a_method_keyword():
    call = only('AF.request("/books", method: .post)', extension=".swift")

    assert (call.method, call.path) == ("POST", "/books")


def test_request_with_a_config_object():
    call = only("axios.request({ url: '/books', method: 'delete' })")

    assert (call.method, call.path) == ("DELETE", "/books")


def test_python_request_with_the_method_first():
    call = only("session.request('PATCH', '/books/1')", extension=".py")

    assert (call.method, call.path) == ("PATCH", "/books/1")


def test_retrofit_annotations_are_read():
    call = only('interface Api {\n  @GET("books/{id}")\n  fun one(@Path("id") id: Int): Book\n}', extension=".kt")

    assert (call.method, call.path) == ("GET", "/books/{param}")


def test_query_string_names_are_collected():
    call = only("fetch(`/books?limit=${n}&genre=x`)")

    assert call.query_keys == ("limit", "genre")


def test_params_option_names_are_collected():
    call = only("axios.get('/books', { params: { limit: 1, genre: g } })")

    assert call.query_keys == ("limit", "genre")


def test_post_body_is_read_from_the_second_argument():
    call = only("axios.post('/books', { title: t, price })")

    assert call.body_keys == ("title", "price")
    assert call.body_open is False


def test_fetch_body_is_read_from_json_stringify():
    call = only("fetch('/books', { method: 'POST', body: JSON.stringify({ title: t }) })")

    assert (call.method, call.body_keys) == ("POST", ("title",))


def test_a_spread_makes_the_body_open():
    call = only("axios.post('/books', { ...book, title: t })")

    assert call.body_keys == ("title",)
    assert call.body_open is True


def test_a_body_held_in_a_variable_is_unknown():
    assert only("axios.post('/books', payload)").body_keys is None


def test_the_ignore_comment_skips_the_next_line_and_the_same_line():
    text = "// grimoire-ignore\naxios.get('/a')\naxios.get('/b') // grimoire-ignore\naxios.get('/c')"

    assert [call.path for call in find(text)] == ["/c"]


def test_response_reads_are_noted_for_axios_style_results():
    calls = find("const res = await axios.get('/books')\nconsole.log(res.data.items, res.data.total, res.status)")

    assert calls[0].response_reads == ("items", "total")


def test_response_reads_are_noted_for_a_destructured_data():
    calls = find("const { data } = await axios.get('/books')\nuse(data.items)")

    assert calls[0].response_reads == ("items",)


def test_response_reads_are_noted_for_generated_client_results():
    calls = find("const page = await api.listBooks()\nshow(page.total)")

    assert calls[0].response_reads == ("total",)


def test_a_configured_wrapper_is_followed_with_its_method():
    wrappers = {"apiGet": WrapperRule("apiGet", method="GET")}
    call = only("apiGet('/books')", wrappers=wrappers)

    assert (call.method, call.path) == ("GET", "/books")


def test_a_configured_wrapper_can_take_the_method_as_an_argument():
    wrappers = {"send": WrapperRule("send", path_arg=1, method_arg=0)}
    call = only("send('DELETE', '/books/3')", wrappers=wrappers)

    assert (call.method, call.path) == ("DELETE", "/books/3")


def test_a_wrapper_with_a_dynamic_path_is_reported_as_unchecked():
    wrappers = {"apiGet": WrapperRule("apiGet", method="GET")}

    assert only("apiGet(endpointUrl)", wrappers=wrappers).path is None


def test_a_request_helper_is_detected_from_its_definition():
    rules = find_function_rules(
        "const BASE = '/api'\nexport function apiPost(path, body) {\n  return fetch(BASE + path, { method: 'POST', body })\n}\n",
        ".ts",
    )

    assert [(rule.name, rule.method, rule.path_arg) for rule in rules] == [("apiPost", "POST", 0)]


def test_an_endpoint_function_that_only_adds_an_id_is_not_a_helper():
    rules = find_function_rules("function getBook(id) {\n  return axios.get(`/books/${id}`)\n}\n", ".ts")

    assert [rule.is_helper for rule in rules] == [False]


def test_the_body_of_a_helper_that_adds_to_a_base_path_is_not_reported():
    text = "function apiGet(path) {\n  return fetch(`/api${path}`)\n}\n"

    assert find(text, wrappers={"apiGet": WrapperRule("apiGet", method="GET")}) == []


def test_a_call_that_goes_through_a_detected_helper_is_checked():
    calls = find(
        "function apiGet(path) { return fetch(`/api${path}`) }\napiGet('/books')",
        wrappers={"apiGet": WrapperRule("apiGet", method="GET")},
    )

    assert [(call.method, call.path) for call in calls] == [("GET", "/books")]


def test_a_method_with_the_name_of_an_operation_on_an_unrelated_object_is_weak():
    call = only("await authSession.listBooks()")

    assert call.weak is True


def test_a_method_on_an_api_client_is_strong():
    assert only("await api.listBooks()").weak is False
    assert only("await apiClient().listBooks()").weak is False


def test_configured_client_names_decide_what_is_strong():
    calls = find_calls_in_text("shop.listBooks()\napi.listBooks()", "web", "app", "f", IDS, None, ".ts", ["shop"])

    assert [call.weak for call in calls] == [False, True]


def test_a_function_the_file_defines_itself_is_not_an_api_call():
    assert find("function listBooks() { return 1 }\nlistBooks()\nthis.listBooks()") == []
    assert find("class A {\n  listBooks(page) {\n    return 1\n  }\n}\nobj.listBooks()") == []


def test_response_reads_need_the_call_to_be_the_whole_right_hand_side():
    calls = find("const types = useLoad(() => api.listBooks())\nshow(types.loading, types.error)")

    assert calls[0].response_reads == ()


def test_response_reads_are_off_unless_asked_for():
    assert find("const res = await axios.get('/books')\nuse(res.data.items)", responses=False)[0].response_reads == ()


def test_a_method_that_is_named_fetch_is_a_definition_not_a_call():
    assert find("class Q {\n  private fetch(e: Entry): Promise<void> {\n    return x\n  }\n}") == []


def test_api_call_counts_even_when_the_file_defines_a_function_of_the_same_name():
    text = "export function listBooks() { return api.listBooks({ limit: 1 }) }"

    assert [call.operation_id for call in find(text)] == ["listBooks"]


def test_same_name_on_an_unrelated_object_is_still_ignored():
    text = "function listBooks() {}\nreader.listBooks()"

    assert find(text) == []


def test_request_object_with_a_path_key_is_a_call():
    call = only("t.request({ method: 'POST', path: '/books' })")

    assert (call.method, call.path) == ("POST", "/books")


def test_request_object_without_a_method_is_a_get():
    assert only("t.request({ path: '/books' })").method == "GET"


def test_path_that_starts_with_an_unknown_function_is_reported_as_unchecked():
    assert only("t.request({ path: `${job(id)}/events` })").path is None
    assert only("api.get(`${job(id)}/events`)").path is None


def test_path_that_starts_with_a_base_url_function_is_still_checked():
    assert only("api.get(`${getBaseUrl()}/books`)").path == "/books"


def test_function_result_inside_a_path_is_a_parameter():
    assert only("api.get(`/books/${encode(id)}`)").path == "/books/{param}"
