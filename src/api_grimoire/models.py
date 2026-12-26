from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class Field:
    """One property of a request body, as the spec describes it."""

    name: str
    required: bool = False
    read_only: bool = False


@dataclass(frozen=True)
class BodyShape:
    """The properties a request body may carry.

    open means the spec does not pin the shape down (oneOf, additionalProperties),
    so unknown names must not be reported.
    """

    fields: Tuple[Field, ...] = ()
    open: bool = False


@dataclass(frozen=True)
class Parameter:
    name: str
    location: str
    required: bool = False
    type: str = ""
    format: str = ""


@dataclass(frozen=True)
class Operation:
    """One route of one surface, as written in its OpenAPI file."""

    surface: str
    method: str
    path: str
    operation_id: Optional[str]
    base_path: str = ""
    deprecated: bool = False
    tags: Tuple[str, ...] = ()
    parameters: Tuple[Parameter, ...] = ()
    body: Optional[BodyShape] = None
    response: Optional[BodyShape] = None


@dataclass(frozen=True)
class Call:
    """One place in an app's source code that talks to the API.

    A call either has a path (a raw request like fetch("/books")),
    or an operation id (a generated client call like api.listBooks()),
    or neither when the URL is built at runtime.

    inside is the function that holds the call. through is the app's own function that was called,
    when the route was read from that function. only_follows means it adds a caller for impact, and
    the request itself is checked where it is written.
    """

    surface: str
    app: str
    file: str
    line: int
    method: Optional[str] = None
    path: Optional[str] = None
    operation_id: Optional[str] = None
    body_keys: Optional[Tuple[str, ...]] = None
    body_open: bool = False
    query_keys: Optional[Tuple[str, ...]] = None
    query_open: bool = False
    response_reads: Tuple[str, ...] = ()
    weak: bool = False
    inside: str = ""
    through: str = ""
    only_follows: bool = False


@dataclass(frozen=True)
class Finding:
    kind: str
    message: str
    file: str = ""
    line: int = 0
    severity: str = "error"
    hint: str = ""
    surface: str = ""
    app: str = ""


@dataclass
class ScanStats:
    files_scanned: int = 0
    files_skipped: int = 0
    files_cached: int = 0
    wrappers_found: int = 0
    seconds: float = 0.0


@dataclass
class CheckResult:
    findings: List[Finding] = field(default_factory=list)
    used_by: Dict[Operation, List[Call]] = field(default_factory=dict)
    problem_calls: List[Tuple[Call, Finding]] = field(default_factory=list)
    unchecked_calls: List[Call] = field(default_factory=list)
    stats: ScanStats = field(default_factory=ScanStats)
    partial: bool = False
    internal_calls: List[Call] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
