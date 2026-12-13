import os

import pytest

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture
def shop_dir():
    return os.path.join(FIXTURES, "shop")


@pytest.fixture
def shop_config_path(shop_dir):
    return os.path.join(shop_dir, "grimoire.yaml")
