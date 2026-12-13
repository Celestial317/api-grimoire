from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class Operation:
    """One route of one surface, as written in its OpenAPI file."""

    surface: str
    method: str
    path: str
    operation_id: Optional[str]
    base_path: str = ""


@dataclass(frozen=True)
class Call:
    """One place in an app's source code that talks to the API.

    A call either has a path (a raw request like fetch("/books")),
    or an operation id (a generated client call like api.listBooks()),
    or neither when the URL is built at runtime.
    """

    surface: str
    app: str
    file: str
    line: int
    method: Optional[str] = None
    path: Optional[str] = None
    operation_id: Optional[str] = None


@dataclass(frozen=True)
class Finding:
    kind: str
    message: str
    file: str = ""
    line: int = 0


@dataclass
class CheckResult:
    findings: List[Finding] = field(default_factory=list)
    used_by: Dict[Operation, List[Call]] = field(default_factory=dict)
    problem_calls: List[Tuple[Call, Finding]] = field(default_factory=list)
    unchecked_calls: List[Call] = field(default_factory=list)
