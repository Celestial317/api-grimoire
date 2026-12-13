from typing import Dict, List, Tuple

from .call_finder import find_calls
from .checker import check
from .config import Config
from .models import CheckResult, Operation
from .spec_reader import read_spec


def run(config: Config) -> Tuple[Dict[str, List[Operation]], CheckResult]:
    operations_by_surface = {
        surface.name: read_spec(surface.name, surface.spec) for surface in config.surfaces
    }

    known_operation_ids = {
        operation.operation_id
        for operations in operations_by_surface.values()
        for operation in operations
        if operation.operation_id
    }

    calls = []
    for surface in config.surfaces:
        for app_path in surface.apps:
            calls.extend(find_calls(surface.name, app_path, known_operation_ids, config.ignore, config.root))

    return operations_by_surface, check(operations_by_surface, calls)
