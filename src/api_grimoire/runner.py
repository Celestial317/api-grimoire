import os
import subprocess
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from .call_finder import to_report_path
from .checker import check
from .config import Config, ConfigError
from .init_config import SPEC_SUFFIXES, looks_like_openapi
from .models import CheckResult, Operation
from .scanner import scan_project
from .spec_reader import read_spec


@dataclass
class RunOptions:
    changed_since: Optional[str] = None
    jobs: Optional[int] = None
    cache: Optional[bool] = None
    responses: Optional[bool] = None


def read_all_specs(config: Config) -> Dict[str, List[Operation]]:
    operations_by_surface: Dict[str, List[Operation]] = {}
    for surface in config.surfaces:
        operations: List[Operation] = []
        for spec in surface.all_specs:
            operations.extend(read_spec(surface.name, spec))
        operations_by_surface[surface.name] = operations
    return operations_by_surface


def collect(config: Config, options: Optional[RunOptions] = None):
    """Read the specs and scan the apps. Returns the operations, the calls found and whether the scan was partial."""
    options = options or RunOptions()
    operations_by_surface = read_all_specs(config)

    known_operation_ids = {
        operation.operation_id
        for operations in operations_by_surface.values()
        for operation in operations
        if operation.operation_id
    }

    only_files = None
    if options.changed_since is not None:
        only_files = changed_files(config, options.changed_since)

    calls, stats = scan_project(config, known_operation_ids, only_files, options.jobs, options.cache, options.responses)
    return operations_by_surface, calls, stats, only_files is not None


def run(config: Config, options: Optional[RunOptions] = None) -> Tuple[Dict[str, List[Operation]], CheckResult]:
    operations_by_surface, calls, stats, partial = collect(config, options)
    surface_rules = {surface.name: surface.rules for surface in config.surfaces}
    result = check(operations_by_surface, calls, surface_rules, config.deprecated, partial,
                   config.uses, config.internal)
    result.stats = stats
    if not partial:
        result.notes = [f"{path} is an OpenAPI file next to your specs, but no surface uses it." for path in unlisted_specs(config)]
    return operations_by_surface, result


def unlisted_specs(config: Config) -> List[str]:
    """OpenAPI files beside the configured ones that the config does not mention."""
    listed = {os.path.abspath(spec) for surface in config.surfaces for spec in surface.all_specs}
    folders = {os.path.dirname(spec) for spec in listed if os.path.isfile(spec)}
    beside = {os.path.join(folder, name) for folder in folders for name in os.listdir(folder) if name.endswith(SPEC_SUFFIXES)}
    return [to_report_path(path, config.root) for path in sorted(beside - listed) if looks_like_openapi(path)]


def changed_files(config: Config, ref: str) -> Optional[Set[str]]:
    """Files that differ from a git ref, plus untracked files. None means: scan everything.

    A changed spec changes what every file is checked against, so then everything is scanned.
    """
    top = git(config.root, "rev-parse", "--show-toplevel")
    if top is None:
        raise ConfigError("--changed needs the project to be inside a git repository.")

    names = git(config.root, "diff", "--name-only", ref, "--") or ""
    untracked = git(config.root, "ls-files", "--others", "--exclude-standard") or ""
    changed = {os.path.abspath(os.path.join(top.strip(), name)) for name in (names + "\n" + untracked).split("\n") if name}

    spec_files = {
        os.path.abspath(path)
        for surface in config.surfaces
        for spec in surface.all_specs
        for path in ([spec] if os.path.isfile(spec) else walk_files(spec))
    }
    if changed & spec_files:
        return None
    return changed


def walk_files(folder: str) -> List[str]:
    return [os.path.join(base, name) for base, _, names in os.walk(folder) for name in names]


def git(folder: str, *arguments: str) -> Optional[str]:
    try:
        completed = subprocess.run(
            ["git", "-C", folder, "-c", "core.quotepath=off", *arguments],
            capture_output=True, encoding="utf-8", errors="replace", check=False, timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout


def check_project(config_path: str, options: Optional[RunOptions] = None):
    """Public entry point for Python code: returns (config, operations_by_surface, result)."""
    from .config import load_config

    config = load_config(config_path)
    operations_by_surface, result = run(config, options)
    return config, operations_by_surface, result
