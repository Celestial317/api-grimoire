"""What breaks if the specs change?

Compares the specs as they were at a git ref with the specs as they are now, and
names every call in the apps that the change would hit. No model is involved:
the old spec is checked against the code, and the differences are looked up.
"""

import io
import os
import subprocess
import tarfile
import tempfile
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from .checker import check
from .config import Config, ConfigError
from .models import Call, Operation
from .spec_reader import SPEC_EXTENSIONS, read_spec

OperationsBySurface = Dict[str, List[Operation]]


@dataclass
class SpecChange:
    surface: str
    kind: str
    operation: Operation
    detail: str
    breaking: bool
    callers: List[Call] = field(default_factory=list)


def diff_operations(
    old: OperationsBySurface, new: OperationsBySurface, calls: List[Call], uses=None, internal=None
) -> List[SpecChange]:
    old_usage = check(old, calls, partial=True, uses=uses, internal=internal).used_by
    changes: List[SpecChange] = []

    for surface in sorted(set(old) | set(new)):
        old_by_route = {(op.method, op.path): op for op in old.get(surface, [])}
        new_by_route = {(op.method, op.path): op for op in new.get(surface, [])}

        for route, operation in old_by_route.items():
            callers = old_usage.get(operation, [])
            if route not in new_by_route:
                changes.append(SpecChange(surface, "removed", operation, "the operation no longer exists", True, callers))
                continue
            changes.extend(compare_operation(operation, new_by_route[route], callers))

        for route, operation in new_by_route.items():
            if route not in old_by_route:
                changes.append(SpecChange(surface, "added", operation, "new operation", False))

    return changes


Add = Callable[..., None]


def compare_operation(old: Operation, new: Operation, callers: List[Call]) -> List[SpecChange]:
    found: List[SpecChange] = []

    def add(kind: str, detail: str, breaking: bool, affected: Optional[List[Call]] = None) -> None:
        found.append(SpecChange(old.surface, kind, old, detail, breaking, callers if affected is None else affected))

    if old.operation_id != new.operation_id and old.operation_id:
        add("renamed_operation_id", f"operationId {old.operation_id} became {new.operation_id}", True)
    if new.deprecated and not old.deprecated:
        add("deprecated", "the operation is now deprecated", False)

    compare_parameters(old, new, callers, add)
    compare_body(old, new, callers, add)
    compare_response(old, new, callers, add)
    return found


def compare_parameters(old: Operation, new: Operation, callers: List[Call], add: Add) -> None:
    old_params = {(p.location, p.name): p for p in old.parameters}
    new_params = {(p.location, p.name): p for p in new.parameters}

    for key, parameter in new_params.items():
        before = old_params.get(key)
        where = f"{parameter.location} parameter '{parameter.name}'"
        if before is None and parameter.required:
            add("new_required_parameter", f"new required {where}", True)
        elif before is not None and not before.required and parameter.required:
            add("parameter_now_required", f"{where} is now required", True)
        elif before is not None and (before.type, before.format) != (parameter.type, parameter.format):
            add("parameter_type_changed", f"{where} changed type", True)

    for key, parameter in old_params.items():
        if key not in new_params and parameter.location == "query":
            sending = [c for c in callers if c.query_keys and parameter.name in c.query_keys]
            if sending:
                add("parameter_removed", f"query parameter '{parameter.name}' was removed", True, sending)


def compare_body(old: Operation, new: Operation, callers: List[Call], add: Add) -> None:
    if old.body is None or new.body is None:
        return
    old_fields = {item.name: item for item in old.body.fields}
    new_fields = {item.name: item for item in new.body.fields}

    for name, item in new_fields.items():
        if item.required and (name not in old_fields or not old_fields[name].required):
            lacking = [c for c in callers if c.body_keys is not None and not c.body_open and name not in c.body_keys]
            unknown = [c for c in callers if c.body_keys is None]
            add("body_field_now_required", f"body field '{name}' is now required", True, lacking + unknown)

    if not new.body.open:
        for name in (name for name in old_fields if name not in new_fields):
            sending = [c for c in callers if c.body_keys is not None and name in c.body_keys]
            add("body_field_removed", f"body field '{name}' was removed", True, sending)


def compare_response(old: Operation, new: Operation, callers: List[Call], add: Add) -> None:
    if old.response is None or new.response is None:
        return
    removed = {item.name for item in old.response.fields} - {item.name for item in new.response.fields}
    for name in sorted(removed):
        reading = [c for c in callers if name in c.response_reads]
        add("response_field_removed", f"response field '{name}' was removed", True, reading)


def load_specs_at(config: Config, ref: str) -> OperationsBySurface:
    """Read every surface spec as it was at a git ref."""
    spec_paths = [os.path.abspath(path) for surface in config.surfaces for path in surface.all_specs]
    top = run_git(config.root, ["rev-parse", "--show-toplevel"])
    if top is None:
        raise ConfigError("diff needs the project to be inside a git repository.")
    top = os.path.abspath(top.decode().strip())

    folders = [path if os.path.isdir(path) else os.path.dirname(path) for path in spec_paths]
    try:
        common = os.path.commonpath(folders)
    except ValueError as error:
        raise ConfigError("The spec files are on different drives, diff cannot compare them.") from error
    relative = os.path.relpath(common, top).replace(os.sep, "/")
    relative = "" if relative == "." else relative

    archive = run_git(top, ["archive", "--format=tar", ref] + ([relative] if relative else []))
    if archive is None:
        raise ConfigError(f"Could not read the specs at '{ref}'. Is it a valid git ref that has the spec folder?")

    with tempfile.TemporaryDirectory(prefix="grimoire-old-") as folder:
        with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
            for member in bundle.getmembers():
                if member.isfile() and member.name.endswith(SPEC_EXTENSIONS):
                    target = os.path.join(folder, member.name)
                    if not os.path.abspath(target).startswith(os.path.abspath(folder)):
                        continue
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with open(target, "wb") as written:
                        written.write(bundle.extractfile(member).read())

        old: OperationsBySurface = {}
        for surface in config.surfaces:
            operations: List[Operation] = []
            for spec in surface.all_specs:
                old_path = os.path.join(folder, os.path.relpath(os.path.abspath(spec), top))
                if os.path.exists(old_path):
                    operations.extend(read_spec(surface.name, old_path))
            old[surface.name] = operations
        return old


def run_git(folder: str, arguments: List[str]) -> Optional[bytes]:
    try:
        completed = subprocess.run(["git", "-C", folder, *arguments], capture_output=True, check=False, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout if completed.returncode == 0 else None


def format_changes(changes: List[SpecChange]) -> str:
    breaking = [c for c in changes if c.breaking]
    other = [c for c in changes if not c.breaking]
    lines: List[str] = []

    if breaking:
        lines.append(f"Breaking changes ({len(breaking)})")
        for change in breaking:
            op = change.operation
            lines.append(f"  [{change.surface}] {op.method} {op.path}: {change.detail}")
            if change.callers:
                lines.append(f"    hits {len(change.callers)} call(s):")
                lines.extend(f"      {call.file}:{call.line}" for call in change.callers)
            else:
                lines.append("    no call in the apps is affected")
        lines.append("")
    if other:
        lines.append(f"Other changes ({len(other)})")
        lines.extend(f"  [{c.surface}] {c.operation.method} {c.operation.path}: {c.detail}" for c in other)
        lines.append("")

    hit = sum(1 for c in breaking if c.callers)
    lines.append(f"Breaking: {len(breaking)}. Breaking and used by an app: {hit}. Other: {len(other)}.")
    return "\n".join(lines)


def changes_to_dict(changes: List[SpecChange]) -> List[dict]:
    return [
        {
            "surface": c.surface,
            "kind": c.kind,
            "method": c.operation.method,
            "path": c.operation.path,
            "detail": c.detail,
            "breaking": c.breaking,
            "callers": [{"app": call.app, "file": call.file, "line": call.line} for call in c.callers],
        }
        for c in changes
    ]


def breaking_with_callers(changes: List[SpecChange]) -> Tuple[int, int]:
    breaking = [c for c in changes if c.breaking]
    return len(breaking), sum(1 for c in breaking if c.callers)
