"""A small log of every run, so dead endpoints can be told from endpoints that are just quiet today."""

import json
import os
from datetime import datetime, timezone
from typing import Dict, List

from .models import CheckResult, Operation
from .report import problems_of, unchecked_of, unused_of


def operation_key(operation: Operation) -> str:
    return f"[{operation.surface}] {operation.method} {operation.path}"


def append_run(path: str, result: CheckResult) -> None:
    if result.partial:
        return
    entry = {
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "problems": len(problems_of(result)),
        "could_not_check": len(unchecked_of(result)),
        "unused": len(unused_of(result)),
        "calls": {operation_key(operation): len(callers) for operation, callers in result.used_by.items()},
    }
    with open(path, "a", encoding="utf-8") as history_file:
        history_file.write(json.dumps(entry) + "\n")


def read_runs(path: str) -> List[dict]:
    if not os.path.isfile(path):
        return []
    runs = []
    with open(path, encoding="utf-8") as history_file:
        for line in history_file:
            line = line.strip()
            if line:
                try:
                    runs.append(json.loads(line))
                except ValueError:
                    continue
    return runs


def format_history(path: str, minimum_runs: int = 2) -> str:
    runs = read_runs(path)
    if not runs:
        return f"No runs recorded in {path}. Record one with: api-grimoire check --history {path}"

    quiet: Dict[str, str] = {}
    for key in runs[-1]["calls"]:
        streak_start = None
        streak = 0
        for run in reversed(runs):
            if run["calls"].get(key, 0) == 0:
                streak += 1
                streak_start = run["time"]
            else:
                break
        if streak >= minimum_runs:
            quiet[key] = f"no callers in the last {streak} runs, since {streak_start}"

    lines = [f"{len(runs)} runs recorded. Problems now: {runs[-1]['problems']}, before: {runs[0]['problems']}."]
    if quiet:
        lines.append("")
        lines.append(f"No caller found for several runs ({len(quiet)}), check before you remove one:")
        lines.extend(f"  {key}  {reason}" for key, reason in sorted(quiet.items()))
    else:
        lines.append("No operation has gone unused for several runs.")
    return "\n".join(lines)
