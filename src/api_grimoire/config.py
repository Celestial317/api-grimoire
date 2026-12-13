import os
from dataclasses import dataclass, field
from typing import List

import yaml

DEFAULT_CONFIG_NAME = "grimoire.yaml"


class ConfigError(Exception):
    pass


@dataclass
class SurfaceConfig:
    name: str
    spec: str
    apps: List[str]


@dataclass
class Config:
    root: str
    surfaces: List[SurfaceConfig]
    ignore: List[str] = field(default_factory=list)


def load_config(config_path: str) -> Config:
    if not os.path.isfile(config_path):
        raise ConfigError(f"Config file not found: {config_path}. Run api-grimoire init to create one.")

    with open(config_path, encoding="utf-8") as config_file:
        raw = yaml.safe_load(config_file)

    if isinstance(raw, dict) and raw.get("surfaces") is None and "surfaces" in raw:
        raise ConfigError("The 'surfaces' section is empty. Add at least one surface with a spec and an apps list.")
    if not isinstance(raw, dict) or not isinstance(raw.get("surfaces"), dict):
        raise ConfigError("The config needs a 'surfaces' section, with one entry per surface.")

    config_dir = os.path.dirname(os.path.abspath(config_path))
    surfaces = [
        read_surface(name, entry, config_dir) for name, entry in raw["surfaces"].items()
    ]

    ignore = raw.get("ignore", [])
    if not isinstance(ignore, list):
        raise ConfigError("'ignore' must be a list of folder or file names.")

    return Config(root=config_dir, surfaces=surfaces, ignore=[str(item) for item in ignore])


def read_surface(name: str, entry: object, config_dir: str) -> SurfaceConfig:
    if not isinstance(entry, dict):
        raise ConfigError(f"Surface '{name}' must have a 'spec' and an 'apps' list.")

    spec = entry.get("spec")
    apps = entry.get("apps")

    if not isinstance(spec, str):
        raise ConfigError(f"Surface '{name}' has no 'spec' path.")
    if not isinstance(apps, list) or not apps:
        raise ConfigError(f"Surface '{name}' needs an 'apps' list with at least one folder.")

    spec_path = os.path.join(config_dir, spec)
    if not os.path.isfile(spec_path):
        raise ConfigError(f"Surface '{name}': spec file not found: {spec_path}")

    app_paths = []
    for app in apps:
        app_path = os.path.join(config_dir, str(app))
        if not os.path.isdir(app_path):
            raise ConfigError(f"Surface '{name}': app folder not found: {app_path}")
        app_paths.append(app_path)

    return SurfaceConfig(name=str(name), spec=spec_path, apps=app_paths)
