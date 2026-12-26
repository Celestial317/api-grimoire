import os
import re
from dataclasses import dataclass, field
from typing import Callable, List

import yaml

SKIPPED_FOLDERS = {
    "node_modules", ".git", ".venv", "venv", "dist", "build", "target",
    "__pycache__", ".dart_tool", ".expo", ".idea", ".vscode",
}
SPEC_SUFFIXES = (".yaml", ".yml", ".json")
MAX_SPEC_BYTES = 5_000_000
OPENAPI_KEY = re.compile(r"^\s*[\"']?(openapi|swagger)[\"']?\s*:", re.MULTILINE)

APP_MARKERS = (
    "package.json", "pubspec.yaml", "build.gradle", "build.gradle.kts",
    "Package.swift", "pyproject.toml", "requirements.txt",
)
SOURCE_FOLDERS = ("src", "app", "lib", "features", "modules", "pages", "screens")
MAX_APP_DEPTH = 4

GENERIC_SPEC_NAMES = {"openapi", "swagger", "spec", "api"}
IGNORED_WORDS = {"api", "app", "apps", "openapi", "spec", "swagger", "release", "ui", "web", "mobile"}


@dataclass
class PlannedSurface:
    name: str
    spec: str
    app_folders: List[str] = field(default_factory=list)


@dataclass
class Plan:
    root: str
    surfaces: List[PlannedSurface]
    unused_apps: List[str]


def find_specs(root: str) -> List[str]:
    specs = []
    for folder, subfolders, files in os.walk(root):
        subfolders[:] = sorted(name for name in subfolders if name not in SKIPPED_FOLDERS)
        for file_name in sorted(files):
            path = os.path.join(folder, file_name)
            if file_name.endswith(SPEC_SUFFIXES) and looks_like_openapi(path):
                specs.append(path)
    return specs


def looks_like_openapi(path: str) -> bool:
    try:
        if os.path.getsize(path) > MAX_SPEC_BYTES:
            return False
        with open(path, encoding="utf-8") as spec_file:
            text = spec_file.read()
    except (OSError, UnicodeDecodeError):
        return False

    if not OPENAPI_KEY.search(text[:4000]):
        return False

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return False
    return isinstance(data, dict) and isinstance(data.get("paths"), dict) and bool(data["paths"])


def find_apps(root: str, specs: List[str]) -> List[str]:
    """Folders with a project file. A folder that holds a spec is the server, not an app."""
    apps = []
    for folder, subfolders, files in os.walk(root):
        subfolders[:] = sorted(name for name in subfolders if name not in SKIPPED_FOLDERS)

        depth = 0 if folder == root else os.path.relpath(folder, root).count(os.sep) + 1
        if depth >= MAX_APP_DEPTH:
            subfolders[:] = []

        holds_a_spec = any(is_inside(spec, folder) for spec in specs)
        if any(marker in files for marker in APP_MARKERS) and not holds_a_spec:
            apps.append(folder)
            subfolders[:] = []
    return apps


def is_inside(path: str, folder: str) -> bool:
    return os.path.abspath(path).startswith(os.path.abspath(folder) + os.sep)


def source_folders_of(app: str) -> List[str]:
    """The usual source folders, plus the ones of packages kept inside the app, where API clients often live."""
    packages = os.path.join(app, "packages")
    inner = [os.path.join("packages", name, "src") for name in sorted(os.listdir(packages))] if os.path.isdir(packages) else []
    found = [os.path.join(app, name) for name in (*SOURCE_FOLDERS, *inner) if os.path.isdir(os.path.join(app, name))]
    return found or [app]


def words_of(name: str) -> set:
    parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", name)
    words = {part.lower() for part in parts if len(part) > 1 and not part.isdigit()}
    return words - IGNORED_WORDS


def surface_name_of(spec: str) -> str:
    name = os.path.basename(spec).split(".")[0].lower()
    if name in GENERIC_SPEC_NAMES:
        name = os.path.basename(os.path.dirname(spec)).lower()
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-") or "api"


def make_plan(root: str, assume_yes: bool, ask: Callable[[str], str], say: Callable[[str], None]) -> Plan:
    specs = find_specs(root)
    apps = find_apps(root, specs)

    surfaces = []
    taken_names = set()
    for spec in specs:
        name = surface_name_of(spec)
        number = 2
        while name in taken_names:
            name = f"{surface_name_of(spec)}-{number}"
            number += 1
        taken_names.add(name)
        surfaces.append(PlannedSurface(name=name, spec=spec))

    unused_apps = assign_by_name(surfaces, apps)

    if not assume_yes:
        unused_apps = assign_by_asking(root, surfaces, unused_apps, ask, say)

    return Plan(root=root, surfaces=surfaces, unused_apps=unused_apps)


def assign_by_name(surfaces: List[PlannedSurface], apps: List[str]) -> List[str]:
    """An app goes to a surface only when exactly one surface shares the most words with it."""
    unused = []
    for app in apps:
        app_words = words_of(os.path.basename(app))
        scores = [len(app_words & words_of(surface.name)) for surface in surfaces]
        best = max(scores, default=0)
        if best > 0 and scores.count(best) == 1:
            surfaces[scores.index(best)].app_folders.extend(source_folders_of(app))
        else:
            unused.append(app)
    return unused


def assign_by_asking(
    root: str,
    surfaces: List[PlannedSurface],
    apps: List[str],
    ask: Callable[[str], str],
    say: Callable[[str], None],
) -> List[str]:
    remaining = list(apps)
    for surface in surfaces:
        if surface.app_folders or not remaining:
            continue

        say(f"\nNo app matched {surface.name}. Folders left:")
        for number, app in enumerate(remaining, start=1):
            say(f"  {number}. {shown(app, root)}")

        answer = ask(f"Which of them call {surface.name}? Numbers separated by commas, or Enter to skip: ")
        chosen = []
        for piece in answer.split(","):
            piece = piece.strip()
            if piece.isdigit() and 1 <= int(piece) <= len(remaining):
                chosen.append(remaining[int(piece) - 1])

        for app in chosen:
            surface.app_folders.extend(source_folders_of(app))
            remaining.remove(app)
    return remaining


def render_config(plan: Plan, config_dir: str) -> str:
    def relative(path: str) -> str:
        try:
            return os.path.relpath(path, config_dir).replace(os.sep, "/")
        except ValueError:
            return os.path.abspath(path).replace(os.sep, "/")

    lines = [
        "# Made by api-grimoire init. Paths are relative to this file.",
        "# Each surface is one OpenAPI file plus the app folders that must only call it.",
        "surfaces:",
    ]
    for surface in plan.surfaces:
        if surface.app_folders:
            lines.append(f"  {surface.name}:")
            lines.append(f"    spec: {relative(surface.spec)}")
            lines.append("    apps:")
            lines.extend(f"      - {relative(folder)}" for folder in surface.app_folders)
        else:
            lines.append(f"  # {surface.name}: no app found. To check one, add:")
            lines.append(f"  # {surface.name}:")
            lines.append(f"  #   spec: {relative(surface.spec)}")
            lines.append("  #   apps: [path/to/the/app]")
    return "\n".join(lines) + "\n"


def shown(path: str, root: str) -> str:
    return os.path.relpath(path, root).replace(os.sep, "/")


def describe_plan(plan: Plan) -> List[str]:
    lines = []
    for surface in plan.surfaces:
        apps = ", ".join(shown(folder, plan.root) for folder in surface.app_folders) or "no app yet"
        lines.append(f"  {surface.name:<22} {shown(surface.spec, plan.root)}")
        lines.append(f"  {'':<22} apps: {apps}")
    if plan.unused_apps:
        lines.append("  Not used by any surface: " + ", ".join(shown(app, plan.root) for app in plan.unused_apps))
    return lines


def run_init(
    root: str,
    output: str,
    assume_yes: bool,
    force: bool,
    ask: Callable[[str], str],
    say: Callable[[str], None],
) -> int:
    if os.path.exists(output) and not force:
        say(f"{output} already exists. Use --force to replace it.")
        return 2

    plan = make_plan(root, assume_yes, ask, say)
    if not plan.surfaces:
        say(f"No OpenAPI files found under {root}. Looked for yaml, yml and json files with an openapi key and paths.")
        return 2

    say("\nThis is what I found:")
    for line in describe_plan(plan):
        say(line)

    if not assume_yes and ask(f"\nWrite {output}? [Y/n] ").strip().lower() in ("n", "no"):
        say("Nothing written.")
        return 1

    with open(output, "w", encoding="utf-8") as config_file:
        config_file.write(render_config(plan, os.path.dirname(os.path.abspath(output))))

    say(f"\nWrote {output}. Open it and fix anything that looks wrong, then run: api-grimoire check")
    say("To check on every commit, see: api-grimoire snippet pre-commit")
    say("To make AI tools check too, see: api-grimoire snippet ai-rule")
    return 0
