import os

import pytest

from api_grimoire.config import ConfigError
from api_grimoire.spec_reader import read_spec


def storefront_spec(shop_dir):
    return os.path.join(shop_dir, "openapi", "storefront.yaml")


def test_reads_one_operation_per_method(shop_dir):
    operations = read_spec("storefront", storefront_spec(shop_dir))

    routes = [(op.method, op.path) for op in operations]
    assert ("GET", "/books") in routes
    assert ("GET", "/orders") in routes
    assert ("POST", "/orders") in routes
    assert len(operations) == 5


def test_keeps_operation_ids_and_surface(shop_dir):
    operations = read_spec("storefront", storefront_spec(shop_dir))

    ids = {op.operation_id for op in operations}
    assert ids == {"listBooks", "getBook", "listMyOrders", "placeOrder", "getShelf"}
    assert all(op.surface == "storefront" for op in operations)


def test_reads_the_base_path_from_the_server_url(shop_dir):
    operations = read_spec("storefront", storefront_spec(shop_dir))

    assert operations[0].base_path == "/api/v1"


def test_file_without_paths_is_an_error(tmp_path):
    not_a_spec = tmp_path / "other.yaml"
    not_a_spec.write_text("hello: world\n")

    with pytest.raises(ConfigError, match="no 'paths'"):
        read_spec("web", str(not_a_spec))
