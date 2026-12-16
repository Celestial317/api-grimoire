"""Checks on the specs themselves, across all surfaces."""

import re
from collections import defaultdict
from typing import Dict, List, Tuple

from .models import Operation

Issue = Dict[str, str]


def lint_specs(operations_by_surface: Dict[str, List[Operation]]) -> List[Issue]:
    issues: List[Issue] = []

    for surface, operations in operations_by_surface.items():
        ids: Dict[str, List[Operation]] = defaultdict(list)
        shapes: Dict[Tuple[str, str], List[Operation]] = defaultdict(list)

        for operation in operations:
            if not operation.operation_id:
                issues.append(issue("missing_operation_id", "warning", f"[{surface}] {operation.method} {operation.path} has no operationId, generated clients and impact checks work better with one"))
            else:
                ids[operation.operation_id].append(operation)
            shapes[(operation.method, re.sub(r"\{[^}]*\}", "{}", operation.path))].append(operation)

        for operation_id, same in ids.items():
            if len(same) > 1:
                routes = ", ".join(f"{op.method} {op.path}" for op in same)
                issues.append(issue("duplicate_operation_id", "error", f"[{surface}] operationId {operation_id} is used by more than one operation: {routes}"))

        for (method, shape), same in shapes.items():
            names = {op.path for op in same}
            if len(names) > 1:
                issues.append(issue("path_parameter_conflict", "error", f"[{surface}] {method} {shape} is declared with different parameter names: {', '.join(sorted(names))}"))

    issues.extend(find_drift(operations_by_surface))
    issues.extend(find_id_reuse(operations_by_surface))
    return issues


def find_drift(operations_by_surface: Dict[str, List[Operation]]) -> List[Issue]:
    """The same route in two surfaces should describe the same request."""
    routes: Dict[Tuple[str, str], List[Operation]] = defaultdict(list)
    for operations in operations_by_surface.values():
        for operation in operations:
            routes[(operation.method, operation.path)].append(operation)

    issues = []
    for (method, path), same in routes.items():
        if len(same) < 2:
            continue
        signatures = {signature_of(operation) for operation in same}
        if len(signatures) > 1:
            surfaces = ", ".join(op.surface for op in same)
            issues.append(issue("shared_route_drift", "warning", f"{method} {path} is in {surfaces} but the request is described differently in each"))
    return issues


def find_id_reuse(operations_by_surface: Dict[str, List[Operation]]) -> List[Issue]:
    owners: Dict[str, List[Operation]] = defaultdict(list)
    for operations in operations_by_surface.values():
        for operation in operations:
            if operation.operation_id:
                owners[operation.operation_id].append(operation)

    issues = []
    for operation_id, same in owners.items():
        routes = {(op.method, op.path) for op in same}
        if len({op.surface for op in same}) > 1 and len(routes) > 1:
            where = ", ".join(f"[{op.surface}] {op.method} {op.path}" for op in same)
            issues.append(issue("operation_id_reused", "note", f"operationId {operation_id} means different routes in different surfaces: {where}"))
    return issues


def signature_of(operation: Operation) -> tuple:
    body = tuple(sorted((f.name, f.required) for f in operation.body.fields)) if operation.body else ()
    parameters = tuple(sorted((p.location, p.name, p.required, p.type) for p in operation.parameters))
    return body, parameters


def issue(kind: str, severity: str, message: str) -> Issue:
    return {"kind": kind, "severity": severity, "message": message}


def format_issues(issues: List[Issue]) -> str:
    if not issues:
        return "No spec problems found."
    lines = [f"  {item['severity']:<7} {item['kind']}  {item['message']}" for item in issues]
    errors = sum(1 for item in issues if item["severity"] == "error")
    warnings = sum(1 for item in issues if item["severity"] == "warning")
    notes = len(issues) - errors - warnings
    return "\n".join(lines + ["", f"Errors: {errors}. Warnings: {warnings}. Notes: {notes}."])
