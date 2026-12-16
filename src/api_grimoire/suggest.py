from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

from .models import Call, Operation

CUTOFF = 0.72
METHOD_BONUS = 0.05


class RouteSuggester:
    """Finds the route in the app's own spec that looks most like the one the code used.

    Comparing text is the slow part, so the spec side of each comparison is prepared once, and cheap
    upper bounds rule out most routes before the real comparison runs.
    """

    def __init__(self, operations_by_surface: Dict[str, List[Operation]]) -> None:
        self.prepared: Dict[str, List[Tuple[Operation, List[SequenceMatcher]]]] = {}
        for surface, operations in operations_by_surface.items():
            entries = []
            for operation in operations:
                matchers = []
                for candidate in {operation.path, operation.base_path + operation.path}:
                    matcher = SequenceMatcher(None, "", candidate.lower(), autojunk=False)
                    matchers.append(matcher)
                entries.append((operation, matchers))
            self.prepared[surface] = entries
        self.remembered: Dict[Tuple[str, Optional[str], str], Optional[str]] = {}

    def suggest(self, call: Call) -> Optional[str]:
        if call.path is None:
            return None
        key = (call.surface, call.method, call.path)
        if key not in self.remembered:
            self.remembered[key] = self.search(call)
        return self.remembered[key]

    def search(self, call: Call) -> Optional[str]:
        wanted = call.path.lower()
        best = None
        best_score = 0.0

        for operation, matchers in self.prepared.get(call.surface, []):
            bonus = METHOD_BONUS if operation.method == call.method else 0.0
            for matcher in matchers:
                matcher.set_seq1(wanted)
                if matcher.real_quick_ratio() + bonus < max(CUTOFF, best_score):
                    continue
                if matcher.quick_ratio() + bonus < max(CUTOFF, best_score):
                    continue
                score = matcher.ratio() + bonus
                if score > best_score:
                    best, best_score = operation, score

        if best is None or best_score < CUTOFF:
            return None
        return f"{best.method} {best.path}"


def suggest_route(call: Call, operations_by_surface: Dict[str, List[Operation]]) -> Optional[str]:
    return RouteSuggester(operations_by_surface).suggest(call)
