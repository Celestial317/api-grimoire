from api_grimoire.config import load_config
from api_grimoire.runner import run


def shop_result(shop_config_path):
    return run(load_config(shop_config_path))[1]


def findings_of_kind(result, kind):
    return [finding for finding in result.findings if finding.kind == kind]


def test_unknown_route(shop_config_path):
    unknown = findings_of_kind(shop_result(shop_config_path), "unknown_route")

    assert [(f.file, f.message) for f in unknown] == [
        ("storefront_app/src/orders.ts", "PUT /api/v1/orders/{param} is not in any spec")
    ]


def test_wrong_surface_for_raw_calls_and_for_operation_calls(shop_config_path):
    wrong = findings_of_kind(shop_result(shop_config_path), "wrong_surface")

    messages = sorted(f.message for f in wrong)
    assert messages == [
        "GET /api/v1/books/{param} is not in the 'backoffice' spec, it belongs to: storefront",
        "POST /api/v1/books is not in the 'storefront' spec, it belongs to: backoffice",
        "removeBook() is not in the 'storefront' spec, it belongs to: backoffice",
    ]


def test_wrong_method_lists_what_the_path_allows(shop_config_path):
    wrong = findings_of_kind(shop_result(shop_config_path), "wrong_method")

    assert [f.message for f in wrong] == [
        "DELETE /api/v1/orders is not in the 'storefront' spec, this path only allows: GET, POST"
    ]


def test_dynamic_url(shop_config_path):
    dynamic = findings_of_kind(shop_result(shop_config_path), "dynamic_url")

    assert len(dynamic) == 1
    assert dynamic[0].file == "storefront_app/src/orders.ts"


def test_unused_operations(shop_config_path):
    unused = [f.message for f in findings_of_kind(shop_result(shop_config_path), "unused_operation")]

    assert any("getShelf" in message for message in unused)
    assert any("removeBook" in message for message in unused)
    assert any("listAllOrders" in message for message in unused)
    assert not any("listBooks" in message for message in unused)


def test_calls_are_recorded_against_the_operation_they_used(shop_config_path):
    used_by = shop_result(shop_config_path).used_by

    list_books = [op for op in used_by if op.operation_id == "listBooks"][0]
    assert len(used_by[list_books]) == 2


def test_problem_calls_are_kept_for_the_report(shop_config_path):
    result = shop_result(shop_config_path)

    assert len(result.problem_calls) == 5
