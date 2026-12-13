from typing import Dict, List

from .models import Call, CheckResult, Operation


def find_operations(operations_by_surface: Dict[str, List[Operation]], query: str) -> List[Operation]:
    """Match an operation id like 'listBooks', or a route like 'GET /books'.

    The same operation id can exist in more than one surface, so this returns a list.
    """
    query = query.strip()
    words = query.split(None, 1)
    method, path = (words[0].upper(), words[1]) if len(words) == 2 else (None, None)

    matches = []
    for operations in operations_by_surface.values():
        for operation in operations:
            if operation.operation_id == query:
                matches.append(operation)
            elif method == operation.method and path == operation.path:
                matches.append(operation)
    return matches


def callers_of(result: CheckResult, operation: Operation) -> List[Call]:
    return result.used_by.get(operation, [])
