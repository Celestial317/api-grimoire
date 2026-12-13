from api_grimoire.config import load_config
from api_grimoire.impact import callers_of, find_operations
from api_grimoire.runner import run


def shop(shop_config_path):
    return run(load_config(shop_config_path))


def test_finds_an_operation_by_id(shop_config_path):
    operations_by_surface, _ = shop(shop_config_path)

    matches = find_operations(operations_by_surface, "listBooks")

    assert [(op.surface, op.method, op.path) for op in matches] == [("storefront", "GET", "/books")]


def test_finds_an_operation_by_method_and_path(shop_config_path):
    operations_by_surface, _ = shop(shop_config_path)

    matches = find_operations(operations_by_surface, "get /orders")

    assert sorted(op.surface for op in matches) == ["backoffice", "storefront"]


def test_unknown_query_finds_nothing(shop_config_path):
    operations_by_surface, _ = shop(shop_config_path)

    assert find_operations(operations_by_surface, "makeCoffee") == []


def test_callers_name_the_file_and_line(shop_config_path):
    operations_by_surface, result = shop(shop_config_path)
    list_books = find_operations(operations_by_surface, "listBooks")[0]

    callers = callers_of(result, list_books)

    assert sorted((call.file, call.line) for call in callers) == [
        ("storefront_app/src/catalog.ts", 4),
        ("storefront_app/src/catalog.ts", 12),
    ]


def test_an_unused_operation_has_no_callers(shop_config_path):
    operations_by_surface, result = shop(shop_config_path)
    get_shelf = find_operations(operations_by_surface, "getShelf")[0]

    assert callers_of(result, get_shelf) == []
