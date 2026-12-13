import re
from functools import lru_cache
from typing import Dict, List

from .models import Call, CheckResult, Finding, Operation


def check(operations_by_surface: Dict[str, List[Operation]], calls: List[Call]) -> CheckResult:
    result = CheckResult()
    for operations in operations_by_surface.values():
        for operation in operations:
            result.used_by[operation] = []

    for call in calls:
        if call.operation_id is not None:
            check_operation_call(call, operations_by_surface, result)
        elif call.path is not None:
            check_path_call(call, operations_by_surface, result)
        else:
            add_finding(result, "dynamic_url", "the URL is built at runtime, so it cannot be checked", call)
            result.unchecked_calls.append(call)

    for operation, callers in result.used_by.items():
        if not callers:
            result.findings.append(
                Finding("unused_operation", f"{describe(operation)} is not called by any app")
            )

    return result


def check_operation_call(call: Call, operations_by_surface: Dict[str, List[Operation]], result: CheckResult) -> None:
    for operation in operations_by_surface[call.surface]:
        if operation.operation_id == call.operation_id:
            result.used_by[operation].append(call)
            return

    owners = surfaces_with_operation_id(call.operation_id, operations_by_surface)
    message = f"{call.operation_id}() is not in the '{call.surface}' spec, it belongs to: {', '.join(owners)}"
    add_problem(result, "wrong_surface", message, call)


def check_path_call(call: Call, operations_by_surface: Dict[str, List[Operation]], result: CheckResult) -> None:
    same_path = [op for op in operations_by_surface[call.surface] if path_matches(op, call.path)]
    same_method = [op for op in same_path if op.method == call.method]

    if same_method:
        result.used_by[most_specific(same_method)].append(call)
        return

    owners = surfaces_with_route(call, operations_by_surface)
    if owners:
        message = f"{call.method} {call.path} is not in the '{call.surface}' spec, it belongs to: {', '.join(owners)}"
        add_problem(result, "wrong_surface", message, call)
    elif same_path:
        allowed = ", ".join(sorted(op.method for op in same_path))
        message = f"{call.method} {call.path} is not in the '{call.surface}' spec, this path only allows: {allowed}"
        add_problem(result, "wrong_method", message, call)
    else:
        message = f"{call.method} {call.path} is not in any spec"
        add_problem(result, "unknown_route", message, call)


def surfaces_with_operation_id(operation_id: str, operations_by_surface: Dict[str, List[Operation]]) -> List[str]:
    return [
        surface
        for surface, operations in operations_by_surface.items()
        if any(op.operation_id == operation_id for op in operations)
    ]


def surfaces_with_route(call: Call, operations_by_surface: Dict[str, List[Operation]]) -> List[str]:
    return [
        surface
        for surface, operations in operations_by_surface.items()
        if surface != call.surface
        and any(op.method == call.method and path_matches(op, call.path) for op in operations)
    ]


def most_specific(operations: List[Operation]) -> Operation:
    """/books/mine is a better match than /books/{id}."""
    return min(operations, key=lambda op: op.path.count("{"))


def path_matches(operation: Operation, call_path: str) -> bool:
    if pattern_for(operation.path).match(call_path):
        return True
    return bool(operation.base_path) and bool(pattern_for(operation.base_path + operation.path).match(call_path))


@lru_cache(maxsize=None)
def pattern_for(spec_path: str):
    parts = [
        "[^/]+" if part.startswith("{") and part.endswith("}") else re.escape(part)
        for part in spec_path.split("/")
    ]
    return re.compile("^" + "/".join(parts) + "$")


def describe(operation: Operation) -> str:
    name = f" ({operation.operation_id})" if operation.operation_id else ""
    return f"[{operation.surface}] {operation.method} {operation.path}{name}"


def add_finding(result: CheckResult, kind: str, message: str, call: Call) -> Finding:
    finding = Finding(kind, message, call.file, call.line)
    result.findings.append(finding)
    return finding


def add_problem(result: CheckResult, kind: str, message: str, call: Call) -> None:
    finding = add_finding(result, kind, message, call)
    result.problem_calls.append((call, finding))
