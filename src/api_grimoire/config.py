import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import yaml

from .functions import WrapperRule

DEFAULT_CONFIG_NAME = "grimoire.yaml"
DEPRECATED_MODES = ("off", "warn", "error")
HTTP_METHOD_NAMES = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")


class ConfigError(Exception):
    pass


@dataclass
class SurfaceRules:
    """Business rules for one surface, on top of what its spec lists."""

    methods: Optional[List[str]] = None
    forbid_tags: List[str] = field(default_factory=list)
    forbid_paths: List[str] = field(default_factory=list)


@dataclass
class SurfaceConfig:
    name: str
    spec: str
    apps: List[str]
    more_specs: List[str] = field(default_factory=list)
    rules: SurfaceRules = field(default_factory=SurfaceRules)
    uses: List[str] = field(default_factory=list)
    internal: List[str] = field(default_factory=list)

    @property
    def all_specs(self) -> List[str]:
        return [self.spec] + self.more_specs


@dataclass
class Config:
    root: str
    surfaces: List[SurfaceConfig]
    ignore: List[str] = field(default_factory=list)
    wrappers: Dict[str, WrapperRule] = field(default_factory=dict)
    deprecated: str = "warn"
    jobs: int = 0
    cache: bool = False
    clients: List[str] = field(default_factory=list)
    responses: bool = False


    @property
    def uses(self) -> Dict[str, List[str]]:
        return {surface.name: surface.uses for surface in self.surfaces}

    @property
    def internal(self) -> Dict[str, List[str]]:
        return {surface.name: surface.internal for surface in self.surfaces}


def first_line(error: Exception) -> str:
    return (str(error).strip().splitlines() or [type(error).__name__])[0]


def load_config(config_path: str) -> Config:
    if not os.path.isfile(config_path):
        raise ConfigError(f"Config file not found: {config_path}. Run api-grimoire init to create one.")

    try:
        with open(config_path, encoding="utf-8") as config_file:
            raw = yaml.load(config_file, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        raise ConfigError(f"{config_path} is not valid YAML: {first_line(error)}") from error

    if isinstance(raw, dict) and raw.get("surfaces") is None and "surfaces" in raw:
        raise ConfigError("The 'surfaces' section is empty. Add at least one surface with a spec and an apps list.")
    if not isinstance(raw, dict) or not isinstance(raw.get("surfaces"), dict):
        raise ConfigError("The config needs a 'surfaces' section, with one entry per surface.")

    config_dir = os.path.dirname(os.path.abspath(config_path))
    surfaces = [
        read_surface(name, entry, config_dir) for name, entry in raw["surfaces"].items()
    ]

    names = [surface.name for surface in surfaces]
    for surface in surfaces:
        for used in surface.uses:
            if used not in names:
                raise ConfigError(f"Surface '{surface.name}' uses '{used}', which is not a surface in this file.")

    ignore = raw.get("ignore", [])
    if not isinstance(ignore, list):
        raise ConfigError("'ignore' must be a list of folder or file names.")

    rules = raw.get("rules") or {}
    if not isinstance(rules, dict):
        raise ConfigError("'rules' must be a mapping, for example: rules: {deprecated: error}")
    deprecated = rules.get("deprecated", "warn")
    if deprecated is False:
        deprecated = "off"
    deprecated = str(deprecated)
    if deprecated not in DEPRECATED_MODES:
        raise ConfigError(f"rules.deprecated must be one of: {', '.join(DEPRECATED_MODES)}")

    jobs = raw.get("jobs", 0)
    if not isinstance(jobs, int) or jobs < 0:
        raise ConfigError("'jobs' must be a whole number, 0 means choose automatically.")

    return Config(
        root=config_dir,
        surfaces=surfaces,
        ignore=[str(item) for item in ignore],
        wrappers=read_wrappers(raw.get("wrappers")),
        deprecated=deprecated,
        jobs=jobs,
        cache=bool(raw.get("cache", False)),
        clients=[str(item) for item in raw.get("clients", []) or []],
        responses=bool(raw.get("responses", False)),
    )


def read_wrappers(raw: object) -> Dict[str, WrapperRule]:
    """wrappers: {apiGet: GET, apiSend: {method_arg: 0, path_arg: 1}}"""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ConfigError("'wrappers' must map a function name to a method or to its argument positions.")

    wrappers = {}
    for name, entry in raw.items():
        if isinstance(entry, str):
            if entry.upper() not in HTTP_METHOD_NAMES:
                raise ConfigError(f"wrappers.{name}: '{entry}' is not an HTTP method.")
            wrappers[str(name)] = WrapperRule(name=str(name), method=entry.upper())
        elif isinstance(entry, dict):
            method = entry.get("method")
            wrappers[str(name)] = WrapperRule(
                name=str(name),
                method=str(method).upper() if method else None,
                path_arg=int(entry.get("path_arg", 0)),
                method_arg=int(entry["method_arg"]) if "method_arg" in entry else None,
            )
        else:
            raise ConfigError(f"wrappers.{name} must be a method like GET, or a mapping with path_arg and method_arg.")
    return wrappers


def read_surface(name: str, entry: object, config_dir: str) -> SurfaceConfig:
    if not isinstance(entry, dict):
        raise ConfigError(f"Surface '{name}' must have a 'spec' and an 'apps' list.")

    spec = entry.get("spec")
    apps = entry.get("apps")

    specs = spec if isinstance(spec, list) else [spec]
    if not specs or not all(isinstance(item, str) for item in specs):
        raise ConfigError(f"Surface '{name}' has no 'spec' path.")
    if apps is None and "apps" not in entry:
        apps = []
    elif not isinstance(apps, list) or not apps:
        raise ConfigError(f"Surface '{name}' needs an 'apps' list with at least one folder.")

    spec_paths = []
    for item in specs:
        spec_path = os.path.join(config_dir, item)
        if not os.path.isfile(spec_path) and not os.path.isdir(spec_path):
            raise ConfigError(f"Surface '{name}': spec file not found: {spec_path}")
        spec_paths.append(spec_path)

    app_paths = []
    for app in apps:
        app_path = os.path.join(config_dir, str(app))
        if not os.path.isdir(app_path):
            raise ConfigError(f"Surface '{name}': app folder not found: {app_path}")
        app_paths.append(app_path)

    return SurfaceConfig(
        name=str(name),
        spec=spec_paths[0],
        apps=app_paths,
        more_specs=spec_paths[1:],
        rules=read_surface_rules(name, entry.get("rules")),
        uses=read_names(name, entry, "uses", "surface names, like [public]"),
        internal=read_names(name, entry, "internal", "paths, like [/session]"),
    )


def read_names(surface: str, entry: dict, key: str, example: str) -> List[str]:
    names = entry.get(key) or []
    if not isinstance(names, list):
        raise ConfigError(f"Surface '{surface}': '{key}' must be a list of {example}.")
    return [str(item) for item in names]


def read_surface_rules(name: str, raw: object) -> SurfaceRules:
    if raw is None:
        return SurfaceRules()
    if not isinstance(raw, dict):
        raise ConfigError(f"Surface '{name}': 'rules' must be a mapping.")

    methods = raw.get("methods")
    if methods is not None:
        if not isinstance(methods, list) or not all(str(item).upper() in HTTP_METHOD_NAMES for item in methods):
            raise ConfigError(f"Surface '{name}': rules.methods must be a list of HTTP methods, like [GET].")
        methods = [str(item).upper() for item in methods]

    return SurfaceRules(
        methods=methods,
        forbid_tags=[str(item) for item in raw.get("forbid_tags", [])],
        forbid_paths=[str(item) for item in raw.get("forbid_paths", [])],
    )
