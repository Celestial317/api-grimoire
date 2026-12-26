from typing import List

from .models import Call, CheckResult, Finding, Operation

QUIET_KINDS = ("dynamic_url", "unused_operation")
NOT_PROOF = "This is not proof that a route is unused: an app outside the config, or a call listed as not checked, may use it."


def problems_of(result: CheckResult) -> List[Finding]:
    return [finding for finding in result.findings if finding.severity == "error"]


def warnings_of(result: CheckResult) -> List[Finding]:
    return [
        finding for finding in result.findings
        if finding.severity == "warning" and finding.kind not in QUIET_KINDS
    ]


def unchecked_of(result: CheckResult) -> List[Finding]:
    return [finding for finding in result.findings if finding.kind == "dynamic_url"]


def unused_of(result: CheckResult) -> List[Finding]:
    return [finding for finding in result.findings if finding.kind == "unused_operation"]


def format_check(result: CheckResult) -> str:
    problems = problems_of(result)
    unchecked = unchecked_of(result)
    unused = unused_of(result)

    lines = []
    if problems:
        lines.append(f"Problems ({len(problems)})")
        lines.extend(describe_finding(finding) for finding in problems)
        lines.append("")
    warnings = warnings_of(result)
    if warnings:
        lines.append(f"Warnings ({len(warnings)})")
        lines.extend(describe_finding(finding) for finding in warnings)
        lines.append("")
    if unchecked:
        lines.append(f"Could not check ({len(unchecked)})")
        lines.extend(f"  {finding.file}:{finding.line}  {finding.message}" for finding in unchecked)
        lines.append("")
    if unused:
        lines.append(f"No caller found ({len(unused)})")
        lines.append(f"  {NOT_PROOF}")
        lines.extend(f"  {finding.message}" for finding in unused)
        lines.append("")
    if result.notes:
        lines.append("Notes")
        lines.extend(f"  {note}" for note in result.notes)
        lines.append("")

    lines.append(summary_line(result))
    if result.partial:
        lines.append("Partial scan: only changed files were read, so unused operations are not reported.")
    return "\n".join(lines)


def describe_finding(finding: Finding) -> str:
    text = f"  {finding.file}:{finding.line}  {finding.kind}  {finding.message}"
    if finding.hint:
        text += f"  ({finding.hint})"
    return text


def summary_line(result: CheckResult) -> str:
    text = (
        f"Problems: {len(problems_of(result))}. "
        f"Could not check: {len(unchecked_of(result))}. "
        f"No caller found: {len(unused_of(result))}."
    )
    warnings = len(warnings_of(result))
    if warnings:
        text += f" Warnings: {warnings}."
    if result.internal_calls:
        text += f" Internal calls, not checked: {len(result.internal_calls)}."
    return text


def format_impact(query: str, matches: List[Operation], result: CheckResult) -> str:
    if not matches:
        return f"No operation found for '{query}'. Try an operation id like listBooks, or a route like 'GET /books'."

    blocks = []
    for operation in matches:
        callers = result.used_by.get(operation, [])
        title = f"[{operation.surface}] {operation.method} {operation.path}"
        if operation.operation_id:
            title += f" ({operation.operation_id})"

        if not callers:
            blocks.append(f"{title}\n  No caller found. {NOT_PROOF}")
            continue

        lines = [title, f"  Called from {len(callers)} places in {len(apps_of(callers))} app(s):"]
        for app in apps_of(callers):
            lines.append(f"  {app}")
            lines.extend(f"    {call.file}:{call.line}" for call in callers if call.app == app)
        blocks.append("\n".join(lines))

    return "\n\n".join(blocks)


def apps_of(calls: List[Call]) -> List[str]:
    return sorted({call.app for call in calls})
