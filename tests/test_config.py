import pytest

from api_grimoire.config import ConfigError, load_config


def test_loads_both_surfaces(shop_config_path):
    config = load_config(shop_config_path)

    assert [surface.name for surface in config.surfaces] == ["storefront", "backoffice"]
    assert config.surfaces[0].spec.endswith("storefront.yaml")
    assert config.surfaces[0].apps[0].endswith("storefront_app")


def test_missing_config_file_is_an_error(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(str(tmp_path / "nothing.yaml"))


def test_config_without_surfaces_is_an_error(tmp_path):
    config_file = tmp_path / "grimoire.yaml"
    config_file.write_text("something: else\n")

    with pytest.raises(ConfigError, match="surfaces"):
        load_config(str(config_file))


def test_missing_spec_file_is_an_error(tmp_path):
    (tmp_path / "app").mkdir()
    config_file = tmp_path / "grimoire.yaml"
    config_file.write_text("surfaces:\n  web:\n    spec: nope.yaml\n    apps: [app]\n")

    with pytest.raises(ConfigError, match="spec file not found"):
        load_config(str(config_file))


def test_missing_app_folder_is_an_error(tmp_path):
    (tmp_path / "spec.yaml").write_text("paths: {}\n")
    config_file = tmp_path / "grimoire.yaml"
    config_file.write_text("surfaces:\n  web:\n    spec: spec.yaml\n    apps: [nope]\n")

    with pytest.raises(ConfigError, match="app folder not found"):
        load_config(str(config_file))


def test_empty_surfaces_section_says_so(tmp_path):
    config_file = tmp_path / "grimoire.yaml"
    config_file.write_text("# surfaces:\n#   web: {}\nsurfaces:\n")

    with pytest.raises(ConfigError, match="empty"):
        load_config(str(config_file))


def test_invalid_yaml_in_the_config_is_an_error_not_a_crash(tmp_path):
    path = tmp_path / "grimoire.yaml"
    path.write_text("surfaces: [oops", encoding="utf-8")

    with pytest.raises(ConfigError, match="not valid YAML"):
        load_config(str(path))


@pytest.mark.parametrize("name, content", [("spec.yaml", "openapi: [unclosed"), ("spec.json", "{not json")])
def test_unreadable_spec_is_an_error_not_a_crash(tmp_path, name, content):
    (tmp_path / name).write_text(content, encoding="utf-8")
    (tmp_path / "app").mkdir()
    config = tmp_path / "grimoire.yaml"
    config.write_text(f"surfaces:\n  web:\n    spec: {name}\n    apps: [app]\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="could not be read"):
        from api_grimoire.runner import collect

        collect(load_config(str(config)))
