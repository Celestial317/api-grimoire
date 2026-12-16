from api_grimoire.config import load_config
from api_grimoire.runner import run


def kinds(make_project, source, config=None, name="web/src/a.ts"):
    files = {name: source}
    path = make_project(files, config) if config else make_project(files)
    _, result = run(load_config(path))
    return result, sorted(finding.kind for finding in result.findings if finding.kind != "unused_operation")


def test_a_body_with_an_unknown_field_is_a_problem(make_project):
    _, found = kinds(make_project, "axios.post('/api/v1/books', { title: 'x', price: 1, subtitle: 's' })")

    assert found == ["unknown_field"]


def test_an_unknown_field_gets_a_suggestion(make_project):
    result, _ = kinds(make_project, "axios.post('/api/v1/books', { titel: 'x', price: 1 })")
    unknown = [f for f in result.findings if f.kind == "unknown_field"][0]

    assert unknown.hint == "did you mean 'title'?"


def test_a_missing_required_field_is_a_problem(make_project):
    _, found = kinds(make_project, "axios.post('/api/v1/books', { title: 'x' })")

    assert found == ["missing_field"]


def test_a_spread_body_cannot_be_missing_fields(make_project):
    _, found = kinds(make_project, "axios.post('/api/v1/books', { ...book, title: 'x' })")

    assert found == []


def test_sending_a_read_only_field_is_a_problem(make_project):
    _, found = kinds(make_project, "axios.post('/api/v1/books', { id: 1, title: 'x', price: 1 })")

    assert found == ["readonly_field"]


def test_query_parameters_are_checked(make_project):
    _, found = kinds(make_project, "axios.get('/api/v1/books', { params: { colour: 'x' } })")

    assert found == ["missing_query_param", "unknown_query_param"]


def test_a_complete_valid_call_is_clean(make_project):
    _, found = kinds(make_project, "axios.get('/api/v1/books?genre=x&limit=2')")

    assert found == []


def test_a_literal_that_does_not_fit_the_path_parameter_type(make_project):
    _, found = kinds(make_project, "axios.get('/api/v1/books/abc')")

    assert "param_type_mismatch" in found


def test_a_matching_literal_is_fine(make_project):
    _, found = kinds(make_project, "axios.get('/api/v1/books/12')", config=CONFIG_NO_DEPRECATION)

    assert found == []


CONFIG_NO_DEPRECATION = "surfaces:\n  web:\n    spec: openapi/shop.yaml\n    apps: [web/src]\nrules: {deprecated: off}\n"


def test_deprecated_calls_warn_by_default(make_project):
    result, found = kinds(make_project, "axios.get('/api/v1/books/1')")
    deprecated = [f for f in result.findings if f.kind == "deprecated_call"]

    assert found == ["deprecated_call"] and deprecated[0].severity == "warning"


def test_deprecated_calls_can_be_made_errors(make_project):
    config = "surfaces:\n  web:\n    spec: openapi/shop.yaml\n    apps: [web/src]\nrules: {deprecated: error}\n"
    result, _ = kinds(make_project, "axios.get('/api/v1/books/1')", config=config)

    assert [f.severity for f in result.findings if f.kind == "deprecated_call"] == ["error"]


def test_forbidden_tags_are_enforced(make_project):
    config = "surfaces:\n  web:\n    spec: openapi/shop.yaml\n    apps: [web/src]\n    rules: {forbid_tags: [admin]}\n"
    _, found = kinds(make_project, "axios.get('/api/v1/admin/stats')", config=config)

    assert found == ["rule_violation"]


def test_forbidden_paths_use_patterns(make_project):
    config = "surfaces:\n  web:\n    spec: openapi/shop.yaml\n    apps: [web/src]\n    rules: {forbid_paths: ['/admin/*']}\n"
    _, found = kinds(make_project, "axios.get('/api/v1/admin/stats')", config=config)

    assert found == ["rule_violation"]


def test_a_read_only_surface_rejects_writes(make_project):
    config = "surfaces:\n  web:\n    spec: openapi/shop.yaml\n    apps: [web/src]\n    rules: {methods: [GET]}\n"
    _, found = kinds(make_project, "axios.post('/api/v1/books', { title: 'x', price: 1 })", config=config)

    assert found == ["rule_violation"]


def test_response_fields_that_the_spec_does_not_have_warn(make_project):
    source = "const res = await axios.get('/api/v1/books?genre=g')\nuse(res.data.items, res.data.count)"
    config = "surfaces:\n  web:\n    spec: openapi/shop.yaml\n    apps: [web/src]\nresponses: true\n"
    result, found = kinds(make_project, source, config=config)

    assert found == ["unknown_response_field"]
    assert result.findings[0].severity == "warning"


def test_unknown_routes_get_a_did_you_mean(make_project):
    result, _ = kinds(make_project, "axios.get('/api/v1/bookss')")
    unknown = [f for f in result.findings if f.kind == "unknown_route"][0]

    assert unknown.hint == "did you mean GET /books?"


def test_a_partial_run_does_not_report_unused_operations(make_project):
    from api_grimoire.checker import check
    from api_grimoire.runner import collect

    operations, calls, _, _ = collect(load_config(make_project({"web/src/a.ts": "x = 1"})))

    assert [f.kind for f in check(operations, calls, partial=True).findings] == []
    assert any(f.kind == "unused_operation" for f in check(operations, calls).findings)


def test_the_ignore_comment_silences_a_call(make_project):
    _, found = kinds(make_project, "// grimoire-ignore\naxios.get('/nowhere')")

    assert found == []
