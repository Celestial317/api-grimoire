"""A baseline records the findings that exist today so that only new ones fail.

A finding is identified by its kind, file and message, not by its line number,
so adding a line above it does not make an old finding look new.
"""

import hashlib
import json
import os
from collections import Counter
from typing import Dict, List

from .config import ConfigError
from .models import CheckResult, Finding

BASELINE_VERSION = 1


def fingerprint(finding: Finding) -> str:
    text = f"{finding.kind}|{finding.file}|{finding.message}"
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def write_baseline(path: str, result: CheckResult) -> int:
    counts = Counter(fingerprint(finding) for finding in result.findings if finding.severity == "error")
    entries = {}
    for finding in result.findings:
        if finding.severity == "error":
            entries[fingerprint(finding)] = {
                "count": counts[fingerprint(finding)],
                "kind": finding.kind,
                "file": finding.file,
                "message": finding.message,
            }
    with open(path, "w", encoding="utf-8") as baseline_file:
        json.dump({"version": BASELINE_VERSION, "findings": entries}, baseline_file, indent=2, sort_keys=True)
        baseline_file.write("\n")
    return sum(item["count"] for item in entries.values())


def read_baseline(path: str) -> Dict[str, int]:
    if not os.path.isfile(path):
        raise ConfigError(f"Baseline file not found: {path}. Create it with: api-grimoire check --update-baseline {path}")
    try:
        with open(path, encoding="utf-8") as baseline_file:
            raw = json.load(baseline_file)
        return {key: int(value["count"]) for key, value in raw["findings"].items()}
    except (ValueError, KeyError, TypeError) as error:
        raise ConfigError(f"Baseline file {path} is not readable: {error}") from error


def apply_baseline(result: CheckResult, allowed: Dict[str, int]) -> int:
    """Remove the findings the baseline already knows. Returns how many were hidden."""
    remaining = dict(allowed)
    kept: List[Finding] = []
    hidden_ids = set()
    hidden = 0

    for finding in result.findings:
        key = fingerprint(finding)
        if finding.severity == "error" and remaining.get(key, 0) > 0:
            remaining[key] -= 1
            hidden_ids.add(id(finding))
            hidden += 1
        else:
            kept.append(finding)

    result.findings = kept
    result.problem_calls = [pair for pair in result.problem_calls if id(pair[1]) not in hidden_ids]
    return hidden
