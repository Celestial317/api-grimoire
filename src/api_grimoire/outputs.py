"""Machine-readable results: JSON for scripts and agents, SARIF for editors and code scanning."""

import json
from typing import Dict, List

from . import __version__
from .models import CheckResult, Finding, Operation
from .report import problems_of, unchecked_of, unused_of, warnings_of

RULE_TEXT = {
    "unknown_route": "The call matches no operation in any spec",
    "wrong_surface": "The call uses an operation that belongs to another surface",
    "wrong_method": "The path exists, but not with this HTTP method",
    "dynamic_url": "The URL is built at runtime and could not be checked",
    "unused_operation": "No caller of this operation was found, which is not proof that it is unused",
    "unknown_field": "The request body sends a field the spec does not have",
    "missing_field": "The request body leaves out a required field",
    "readonly_field": "The request body sends a read-only field",
    "unknown_query_param": "The call sends a query parameter the spec does not have",
    "missing_query_param": "The call leaves out a required query parameter",
    "param_type_mismatch": "A path value does not fit the parameter type",
    "unknown_response_field": "The code reads a response field the spec does not have",
    "deprecated_call": "The call uses a deprecated operation",
    "rule_violation": "The call breaks a rule from the config",
}


def finding_to_dict(finding: Finding) -> dict:
    return {
        "kind": finding.kind,
        "severity": finding.severity,
        "message": finding.message,
        "file": finding.file,
        "line": finding.line,
        "surface": finding.surface,
        "app": finding.app,
        "hint": finding.hint,
    }


def check_to_json(result: CheckResult) -> str:
    payload = {
        "tool": "api-grimoire",
        "version": __version__,
        "partial": result.partial,
        "summary": {
            "problems": len(problems_of(result)),
            "warnings": len(warnings_of(result)),
            "could_not_check": len(unchecked_of(result)),
            "unused_operations": len(unused_of(result)),
            "internal_calls": len(result.internal_calls),
        },
        "stats": {
            "files_scanned": result.stats.files_scanned,
            "files_from_cache": result.stats.files_cached,
            "files_skipped": result.stats.files_skipped,
            "wrappers_detected": result.stats.wrappers_found,
            "seconds": result.stats.seconds,
        },
        "notes": result.notes,
        "findings": [finding_to_dict(finding) for finding in result.findings],
    }
    return json.dumps(payload, indent=2)


def check_to_sarif(result: CheckResult) -> str:
    kinds = sorted({finding.kind for finding in result.findings})
    levels = {"error": "error", "warning": "warning"}
    results = []

    for finding in result.findings:
        text = finding.message + (f" ({finding.hint})" if finding.hint else "")
        entry = {"ruleId": finding.kind, "level": levels.get(finding.severity, "note"), "message": {"text": text}}
        if finding.file:
            entry["locations"] = [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": finding.file},
                        "region": {"startLine": max(finding.line, 1)},
                    }
                }
            ]
        results.append(entry)

    sarif = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "api-grimoire",
                        "version": __version__,
                        "informationUri": "https://github.com/Celestial317/api-grimoire",
                        "rules": [
                            {"id": kind, "shortDescription": {"text": RULE_TEXT.get(kind, kind)}} for kind in kinds
                        ],
                    }
                },
                "results": results,
            }
        ],
    }
    return json.dumps(sarif, indent=2)


def impact_to_json(query: str, matches: List[Operation], result: CheckResult) -> str:
    entries = []
    for operation in matches:
        callers = result.used_by.get(operation, [])
        entries.append(
            {
                "surface": operation.surface,
                "method": operation.method,
                "path": operation.path,
                "operation_id": operation.operation_id,
                "deprecated": operation.deprecated,
                "callers": [{"app": call.app, "file": call.file, "line": call.line} for call in callers],
            }
        )
    return json.dumps({"query": query, "matches": entries}, indent=2)


def lint_to_json(items: List[Dict[str, str]]) -> str:
    return json.dumps({"issues": items}, indent=2)
