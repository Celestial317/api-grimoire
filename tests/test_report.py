from api_grimoire.config import load_config
from api_grimoire.impact import find_operations
from api_grimoire.report import format_check, format_impact, problems_of, unchecked_of, unused_of
from api_grimoire.runner import run


def shop(shop_config_path):
    return run(load_config(shop_config_path))


def test_splits_findings_into_three_groups(shop_config_path):
    _, result = shop(shop_config_path)

    assert len(problems_of(result)) == 5
    assert len(unchecked_of(result)) == 1
    assert len(unused_of(result)) == 3


def test_check_report_lists_each_problem_with_file_and_line(shop_config_path):
    _, result = shop(shop_config_path)

    text = format_check(result)

    assert "Problems (5)" in text
    assert "storefront_app/src/orders.ts:13  unknown_route  PUT /api/v1/orders/{param} is not in any spec" in text
    assert "Problems: 5. Could not check: 1. Not called by any app: 3." in text


def test_check_report_for_a_clean_run_is_one_line(shop_config_path):
    _, result = shop(shop_config_path)
    result.findings.clear()

    assert format_check(result) == "Problems: 0. Could not check: 0. Not called by any app: 0."


def test_impact_report_groups_callers_by_app(shop_config_path):
    operations_by_surface, result = shop(shop_config_path)
    matches = find_operations(operations_by_surface, "listBooks")

    text = format_impact("listBooks", matches, result)

    assert "[storefront] GET /books (listBooks)" in text
    assert "Called from 2 places in 1 app(s):" in text
    assert "    storefront_app/src/catalog.ts:4" in text


def test_impact_report_for_an_unused_operation(shop_config_path):
    operations_by_surface, result = shop(shop_config_path)
    matches = find_operations(operations_by_surface, "getShelf")

    assert "No app calls this" in format_impact("getShelf", matches, result)


def test_impact_report_when_nothing_matches(shop_config_path):
    _, result = shop(shop_config_path)

    assert "No operation found for 'nope'" in format_impact("nope", [], result)
