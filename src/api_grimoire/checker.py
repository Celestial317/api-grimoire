import fnmatch
import re
from functools import lru_cache
from typing import Dict, List, Optional

from .models import Call, CheckResult, Finding, Operation
from .suggest import RouteSuggester

OperationsBySurface = Dict[str, List[Operation]]


def check(
    operations_by_surface: OperationsBySurface,
    calls: List[Call],
    surface_rules: Optional[dict] = None,
    deprecated_mode: str = "warn",
    partial: bool = False,
    uses: Optional[Dict[str, List[str]]] = None,
    internal: Optional[Dict[str, List[str]]] = None,
) -> CheckResult:
    """Compare calls with the specs.

    surface_rules maps a surface name to its SurfaceRules (business rules from the config).
    uses maps a surface to other surfaces its apps may call too. internal maps a surface to paths the app answers itself.
    partial means only some files were scanned, so unused operations cannot be reported.
    """
    result = CheckResult(partial=partial)
    suggester = RouteSuggester(operations_by_surface)
    surface_rules = surface_rules or {}
    for operations in operations_by_surface.values():
        for operation in operations:
            result.used_by[operation] = []

    allowed = {
        surface: operations + [op for other in (uses or {}).get(surface, []) for op in operations_by_surface.get(other, [])]
        for surface, operations in operations_by_surface.items()
    }
    checked_through = {(call.surface, call.through) for call in calls if call.through and not call.only_follows}

    for call in calls:
        if call.path is not None and is_internal(call.path, (internal or {}).get(call.surface, [])):
            result.internal_calls.append(call)
            continue
        callers_are_checked = (call.surface, call.inside) in checked_through
        if call.operation_id is not None:
            matched = check_operation_call(call, allowed[call.surface], operations_by_surface, result)
        elif call.path is not None:
            matched = check_path_call(call, allowed[call.surface], operations_by_surface, result, suggester, callers_are_checked)
        else:
            if not callers_are_checked:
                add_unchecked(result, "the URL is built at runtime, so it cannot be checked", call)
            continue

        for operation in matched:
            check_details(call, operation, result, surface_rules.get(call.surface), deprecated_mode)

    if not partial:
        for operation, callers in result.used_by.items():
            if not callers:
                result.findings.append(
                    Finding("unused_operation", f"{describe(operation)}: no caller found",
                            severity="warning", surface=operation.surface)
                )

    return result


def is_internal(path: str, internal: List[str]) -> bool:
    """/posts covers /posts itself and everything below it. A * in a pattern stands for anything."""
    return any(fnmatch.fnmatchcase(path, pattern) or path.startswith(pattern.rstrip("/") + "/") for pattern in internal)


def check_operation_call(
    call: Call, allowed: List[Operation], operations_by_surface: OperationsBySurface, result: CheckResult
) -> List[Operation]:
    for operation in allowed:
        if operation.operation_id == call.operation_id:
            result.used_by[operation].append(call)
            return [operation]

    if call.weak:
        return []

    owners = surfaces_with_operation_id(call.operation_id, operations_by_surface)
    if owners:
        message = f"{call.operation_id}() is not in the '{call.surface}' spec, it belongs to: {', '.join(owners)}"
        hint = "matched by its name. If it is your own function, add the folder that defines it to apps"
        add_problem(result, "wrong_surface", message, call, hint=hint)
    else:
        message = f"{call.operation_id}() is in no spec"
        add_problem(result, "unknown_route", message, call)
    return []


def check_path_call(
    call: Call,
    allowed: List[Operation],
    operations_by_surface: OperationsBySurface,
    result: CheckResult,
    suggester: RouteSuggester,
    callers_are_checked: bool,
) -> List[Operation]:
    same_path = [op for op in allowed if path_matches(op, call.path)]
    same_method = [op for op in same_path if call.method is None or op.method == call.method]

    if same_method:
        chosen = most_specific(same_method)
        for operation in (same_method if call.method is None else [chosen]):
            result.used_by[operation].append(call)
        return [] if call.only_follows else [chosen]
    if call.only_follows:
        return []

    reachable = [op for op in allowed if call.method in (None, op.method) and may_reach(op, call.path)]
    if reachable:
        if not callers_are_checked:
            for operation in reachable:
                result.used_by[operation].append(call)
            add_unchecked(result, "a part of the path is chosen at runtime, so it cannot be checked", call)
        return []

    method = call.method or "any method"
    owners = surfaces_with_route(call, operations_by_surface)
    if owners:
        message = f"{method} {call.path} is not in the '{call.surface}' spec, it belongs to: {', '.join(owners)}"
        add_problem(result, "wrong_surface", message, call)
    elif same_path:
        methods = ", ".join(sorted(op.method for op in same_path))
        message = f"{method} {call.path} is not in the '{call.surface}' spec, this path only allows: {methods}"
        add_problem(result, "wrong_method", message, call, hint=f"use {methods}")
    else:
        message = f"{method} {call.path} is not in any spec"
        guess = suggester.suggest(call)
        add_problem(result, "unknown_route", message, call, hint=f"did you mean {guess}?" if guess else "")
    return []


def check_details(call: Call, operation: Operation, result: CheckResult, rules, deprecated_mode: str) -> None:
    """Checks that only make sense once the call is matched to one operation."""
    check_path_parameters(call, operation, result)
    check_body(call, operation, result)
    check_query(call, operation, result)
    check_response_reads(call, operation, result)

    if operation.deprecated and deprecated_mode != "off":
        severity = "error" if deprecated_mode == "error" else "warning"
        add_finding_or_problem(result, "deprecated_call", f"{describe(operation)} is deprecated", call, severity)

    if rules is None:
        return
    if rules.methods is not None and operation.method not in rules.methods:
        allowed = ", ".join(rules.methods)
        add_problem(result, "rule_violation", f"'{call.surface}' may only use {allowed}, this call is {operation.method} {operation.path}", call)
    for tag in operation.tags:
        if tag in rules.forbid_tags:
            add_problem(result, "rule_violation", f"'{call.surface}' must not call operations tagged '{tag}': {operation.method} {operation.path}", call)
    for pattern in rules.forbid_paths:
        if fnmatch.fnmatchcase(operation.path, pattern):
            add_problem(result, "rule_violation", f"'{call.surface}' must not call paths like {pattern}: {operation.method} {operation.path}", call)


def check_path_parameters(call: Call, operation: Operation, result: CheckResult) -> None:
    if call.path is None:
        return
    template_parts = (operation.base_path + operation.path).split("/")
    call_parts = call.path.split("/")
    if len(template_parts) != len(call_parts):
        template_parts = operation.path.split("/")
    if len(template_parts) != len(call_parts):
        return

    types = {parameter.name: parameter for parameter in operation.parameters if parameter.location == "path"}
    for template, actual in zip(template_parts, call_parts):
        if not (template.startswith("{") and template.endswith("}")) or actual == "{param}":
            continue
        parameter = types.get(template[1:-1])
        if parameter is None:
            continue
        problem = literal_does_not_fit(actual, parameter.type, parameter.format)
        if problem:
            add_problem(result, "param_type_mismatch", f"{operation.method} {call.path}: '{actual}' is {problem} for {{{parameter.name}}}", call)


def literal_does_not_fit(value: str, type_name: str, format_name: str) -> str:
    if type_name == "integer" and not re.fullmatch(r"-?\d+", value):
        return "not an integer"
    if type_name == "number" and not re.fullmatch(r"-?\d+(\.\d+)?", value):
        return "not a number"
    if format_name == "uuid" and not re.fullmatch(r"[0-9a-fA-F-]{32,36}", value):
        return "not a uuid"
    return ""


def check_body(call: Call, operation: Operation, result: CheckResult) -> None:
    if call.body_keys is None or operation.body is None or operation.method in ("GET", "HEAD"):
        return
    known = {item.name: item for item in operation.body.fields}
    label = f"{operation.method} {operation.path}"

    if not operation.body.open:
        for key in call.body_keys:
            if key not in known:
                guess = closest_name(key, list(known))
                hint = f"did you mean '{guess}'?" if guess else ""
                add_problem(result, "unknown_field", f"{label}: the body sends '{key}', which the spec does not have", call, hint=hint)

    for key in call.body_keys:
        if key in known and known[key].read_only:
            add_problem(result, "readonly_field", f"{label}: the body sends '{key}', which is read-only in the spec", call)

    if not call.body_open:
        for item in operation.body.fields:
            if item.required and not item.read_only and item.name not in call.body_keys:
                add_problem(result, "missing_field", f"{label}: the body is missing required '{item.name}'", call)


def check_query(call: Call, operation: Operation, result: CheckResult) -> None:
    if call.query_keys is None and not any(p.required and p.location == "query" for p in operation.parameters):
        return
    declared = [p for p in operation.parameters if p.location == "query"]
    label = f"{operation.method} {operation.path}"

    if call.query_keys is not None and not call.query_open and declared:
        names = {p.name for p in declared}
        for key in call.query_keys:
            if key not in names:
                guess = closest_name(key, sorted(names))
                add_problem(result, "unknown_query_param", f"{label}: query parameter '{key}' is not in the spec", call,
                            hint=f"did you mean '{guess}'?" if guess else "")

    if call.query_open or call.query_keys is None:
        return
    for parameter in declared:
        if parameter.required and parameter.name not in call.query_keys:
            add_problem(result, "missing_query_param", f"{label}: required query parameter '{parameter.name}' is missing", call)


def check_response_reads(call: Call, operation: Operation, result: CheckResult) -> None:
    if not call.response_reads or operation.response is None or operation.response.open:
        return
    known = {item.name for item in operation.response.fields}
    if not known:
        return
    for read in call.response_reads:
        if read not in known:
            guess = closest_name(read, sorted(known))
            add_finding(result, "unknown_response_field",
                        f"{operation.method} {operation.path}: the code reads '{read}', the response does not have it", call,
                        "warning", hint=f"did you mean '{guess}'?" if guess else "")


def closest_name(name: str, candidates: List[str]) -> str:
    from difflib import get_close_matches

    matches = get_close_matches(name, candidates, n=1, cutoff=0.6)
    return matches[0] if matches else ""


def surfaces_with_operation_id(operation_id: str, operations_by_surface: OperationsBySurface) -> List[str]:
    return [
        surface
        for surface, operations in operations_by_surface.items()
        if any(op.operation_id == operation_id for op in operations)
    ]


def surfaces_with_route(call: Call, operations_by_surface: OperationsBySurface) -> List[str]:
    return [
        surface
        for surface, operations in operations_by_surface.items()
        if surface != call.surface
        and any((call.method is None or op.method == call.method) and path_matches(op, call.path) for op in operations)
    ]


def most_specific(operations: List[Operation]) -> Operation:
    """/books/mine is a better match than /books/{id}."""
    return min(operations, key=lambda op: op.path.count("{"))


def path_matches(operation: Operation, call_path: str) -> bool:
    if pattern_for(operation.path).match(call_path):
        return True
    return bool(operation.base_path) and bool(pattern_for(operation.base_path + operation.path).match(call_path))


def may_reach(operation: Operation, call_path: str) -> bool:
    """Could `/jobs/{param}/{param}` be this operation, once the unknown parts are filled in?"""
    call_parts = call_path.strip("/").split("/")
    return any(
        len(parts) == len(call_parts)
        and parts[0] == call_parts[0]
        and all(part == given or "{" in part or "{param}" in given for part, given in zip(parts, call_parts))
        for parts in (path.strip("/").split("/") for path in (operation.path, operation.base_path + operation.path))
    )


@lru_cache(maxsize=None)
def pattern_for(spec_path: str):
    parts = [
        "[^/]+" if "{" in part and "}" in part else re.escape(part)
        for part in spec_path.split("/")
    ]
    return re.compile("^" + "/".join(parts) + "$")


def describe(operation: Operation) -> str:
    name = f" ({operation.operation_id})" if operation.operation_id else ""
    return f"[{operation.surface}] {operation.method} {operation.path}{name}"


def add_finding(result: CheckResult, kind: str, message: str, call: Call, severity: str = "error", hint: str = "") -> Finding:
    finding = Finding(kind, message, call.file, call.line, severity=severity, hint=hint, surface=call.surface, app=call.app)
    result.findings.append(finding)
    return finding


def add_unchecked(result: CheckResult, message: str, call: Call) -> None:
    add_finding(result, "dynamic_url", message, call, "warning")
    result.unchecked_calls.append(call)


def add_problem(result: CheckResult, kind: str, message: str, call: Call, hint: str = "") -> None:
    finding = add_finding(result, kind, message, call, "error", hint)
    result.problem_calls.append((call, finding))


def add_finding_or_problem(result: CheckResult, kind: str, message: str, call: Call, severity: str) -> None:
    if severity == "error":
        add_problem(result, kind, message, call)
    else:
        add_finding(result, kind, message, call, severity)
