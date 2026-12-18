import json
import re

from api_grimoire.config import load_config
from api_grimoire.html_report import build_html
from api_grimoire.runner import run


def shop_page(shop_config_path):
    config = load_config(shop_config_path)
    operations_by_surface, result = run(config)
    return build_html(config, operations_by_surface, result)


def test_page_has_the_graph_and_the_matrix(shop_config_path):
    page = shop_page(shop_config_path)

    assert "<svg" in page
    assert "<table>" in page
    assert "GET /books  (listBooks)" in page


def test_every_app_is_a_column_and_a_node(shop_config_path):
    page = shop_page(shop_config_path)

    assert page.count("storefront_app") >= 2
    assert page.count("backoffice_app") >= 2


def test_problems_appear_in_both_views(shop_config_path):
    page = shop_page(shop_config_path)

    assert 'class="node problem"' in page
    assert 'class="edge problem"' in page
    assert 'class="bad">x</td>' in page


def test_click_details_are_embedded_for_every_clickable_key(shop_config_path):
    page = shop_page(shop_config_path)

    data = json.loads(re.search(r'id="details-data">(.*?)</script>', page, re.S).group(1))
    clickable = set(re.findall(r'data-key="([^"]+)"', page))

    assert clickable <= set(data)
    assert "storefront_app/src/catalog.ts:4" in data["op0"] or "storefront_app/src/catalog.ts:4" in "".join(data.values())


def test_text_from_the_code_is_escaped(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "main.ts").write_text("fetch('/<script>alert(1)</script>')\n")
    (tmp_path / "spec.yaml").write_text("paths:\n  /books:\n    get: {}\n")
    (tmp_path / "grimoire.yaml").write_text("surfaces:\n  web:\n    spec: spec.yaml\n    apps: [app]\n")
    config = load_config(str(tmp_path / "grimoire.yaml"))
    operations_by_surface, result = run(config)

    page = build_html(config, operations_by_surface, result)

    assert "<script>alert(1)" not in page


def test_page_header_has_the_spellbook(shop_config_path):
    page = shop_page(shop_config_path)

    assert "pixel art open spellbook" in page
    assert "<h1>api-grimoire</h1>" in page
