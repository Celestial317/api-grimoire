import html
import json
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List

from .banner import sprite_svg
from .call_finder import to_report_path
from .config import Config
from .models import Call, CheckResult, Operation
from .report import summary_line

ROW_HEIGHT = 26
GRAPH_TOP = 20
APP_X, APP_WIDTH = 10, 200
OPERATION_X, OPERATION_WIDTH = 440, 340
GRAPH_WIDTH = 800
LABEL_LIMIT = 46

PAGE_STYLE = """
body { font-family: system-ui, sans-serif; margin: 24px; color: #222; }
.brand { display: flex; align-items: center; gap: 16px; margin-bottom: 8px; }
.brand h1 { font-size: 24px; margin: 0; letter-spacing: 1px; }
.brand p { margin: 2px 0 0 0; color: #666; }
.brand svg { border: none; background: none; }
h2 { font-size: 16px; margin-top: 32px; }
.summary { color: #555; margin-bottom: 12px; }
#details { position: sticky; top: 0; background: #fffbe6; border: 1px solid #e6dc9a;
           padding: 8px 12px; margin: 0 0 12px 0; white-space: pre-wrap; font-size: 13px; z-index: 1; }
svg { border: 1px solid #ddd; background: #fafafa; max-width: 100%; }
svg text { font-size: 12px; dominant-baseline: middle; pointer-events: none; }
svg .node { cursor: pointer; }
svg .node rect { fill: #fff; stroke: #999; }
svg .node.app rect { fill: #e3f2fd; stroke: #1976d2; }
svg .node.unused rect { fill: #f2f2f2; stroke: #ccc; }
svg .node.unused text { fill: #888; }
svg .node.problem rect { fill: #ffebee; stroke: #c62828; }
svg .node.unchecked rect { fill: #fff3e0; stroke: #ef6c00; }
svg .header { font-weight: bold; fill: #555; }
svg .edge { fill: none; stroke-width: 1.5; }
svg .edge.good { stroke: #43a047; }
svg .edge.problem { stroke: #c62828; }
svg .edge.unchecked { stroke: #ef6c00; stroke-dasharray: 4 3; }
.has-selection svg [data-keys]:not(.selected) { opacity: 0.12; }
svg .selected rect { stroke-width: 3; }
svg .edge.selected { stroke-width: 3; }
table { border-collapse: collapse; font-size: 13px; }
th, td { border: 1px solid #ddd; padding: 4px 10px; text-align: center; }
th { background: #f5f5f5; cursor: pointer; }
td.route { text-align: left; font-family: ui-monospace, monospace; }
tr.surface td { background: #eceff1; font-weight: bold; text-align: left; }
tr[data-key] { cursor: pointer; }
tr.selected td, td.selected, th.selected { outline: 2px solid #1976d2; }
td.used { background: #c8e6c9; }
td.free { background: #f2f2f2; }
td.na { color: #bbb; }
td.bad { background: #ffcdd2; }
td.unknown { background: #ffe0b2; }
"""

PAGE_SCRIPT = """
const details = JSON.parse(document.getElementById('details-data').textContent);
const panel = document.getElementById('details');
const hint = 'Click an operation, an app or a red problem to see where it is used.';
let selectedKey = null;

function clearSelection() {
  document.body.classList.remove('has-selection');
  document.querySelectorAll('.selected').forEach(function (element) {
    element.classList.remove('selected');
  });
}

document.addEventListener('click', function (event) {
  const clicked = event.target.closest('[data-key]');
  clearSelection();

  if (!clicked || clicked.dataset.key === selectedKey) {
    selectedKey = null;
    panel.textContent = hint;
    return;
  }

  selectedKey = clicked.dataset.key;
  document.body.classList.add('has-selection');
  document.querySelectorAll('[data-keys~="' + selectedKey + '"]').forEach(function (element) {
    element.classList.add('selected');
  });
  panel.textContent = details[selectedKey];
});

panel.textContent = hint;
"""


@dataclass
class AppColumn:
    key: str
    name: str
    surface: str


def build_html(
    config: Config, operations_by_surface: Dict[str, List[Operation]], result: CheckResult
) -> str:
    apps = collect_apps(config)
    operation_keys = number_operations(operations_by_surface)

    details = collect_details(apps, operation_keys, result)
    details_json = json.dumps(details).replace("<", "\\u003c")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>API contract check</title>
<style>{PAGE_STYLE}</style>
</head>
<body>
<div class="brand">
{sprite_svg(5)}
<div><h1>api-grimoire</h1><p>API contract check</p></div>
</div>
<div class="summary">{html.escape(summary_line(result))}</div>
<pre id="details"></pre>
<h2>Graph</h2>
{graph_svg(apps, operations_by_surface, operation_keys, result)}
<h2>Matrix</h2>
{matrix_html(apps, operations_by_surface, operation_keys, result)}
<script type="application/json" id="details-data">{details_json}</script>
<script>{PAGE_SCRIPT}</script>
</body>
</html>
"""


def collect_apps(config: Config) -> List[AppColumn]:
    apps = []
    for surface in config.surfaces:
        for app_path in surface.apps:
            apps.append(AppColumn(f"app{len(apps)}", to_report_path(app_path, config.root), surface.name))
    return apps


def number_operations(operations_by_surface: Dict[str, List[Operation]]) -> Dict[Operation, str]:
    keys = {}
    for operations in operations_by_surface.values():
        for operation in operations:
            keys[operation] = f"op{len(keys)}"
    return keys


def route_label(operation: Operation) -> str:
    label = f"{operation.method} {operation.path}"
    if operation.operation_id:
        label += f"  ({operation.operation_id})"
    return label


def call_label(call: Call) -> str:
    if call.operation_id:
        return f"{call.operation_id}()"
    return f"{call.method or 'any method'} {call.path}"


def shorten(text: str) -> str:
    return text if len(text) <= LABEL_LIMIT else text[: LABEL_LIMIT - 1] + "…"


def collect_details(
    apps: List[AppColumn], operation_keys: Dict[Operation, str], result: CheckResult
) -> Dict[str, str]:
    details = {}

    for operation, key in operation_keys.items():
        callers = result.used_by[operation]
        lines = [f"[{operation.surface}] {route_label(operation)}"]
        if callers:
            lines.append(f"Called from {len(callers)} place(s):")
            lines.extend(f"  {call.file}:{call.line}" for call in callers)
        else:
            lines.append("No caller found.")
        details[key] = "\n".join(lines)

    for index, (call, finding) in enumerate(result.problem_calls):
        details[f"bad{index}"] = f"{finding.message}\n  {call.file}:{call.line}"

    details["unchecked"] = "URLs built at runtime, these cannot be checked:\n" + "\n".join(
        f"  {call.file}:{call.line}" for call in result.unchecked_calls
    )

    for app in apps:
        calls_here = sum(1 for callers in result.used_by.values() for call in callers if call.app == app.name)
        problems_here = sum(1 for call, _ in result.problem_calls if call.app == app.name)
        details[app.key] = (
            f"{app.name}  (surface: {app.surface})\n"
            f"{calls_here} correct calls, {problems_here} problems"
        )

    return details


def matrix_html(
    apps: List[AppColumn],
    operations_by_surface: Dict[str, List[Operation]],
    operation_keys: Dict[Operation, str],
    result: CheckResult,
) -> str:
    column_count = len(apps) + 1
    header_cells = "".join(
        f'<th data-key="{app.key}" data-keys="{app.key}">{html.escape(app.name)}'
        f"<br><small>{html.escape(app.surface)}</small></th>"
        for app in apps
    )
    rows = [f"<tr><th>Operation</th>{header_cells}</tr>"]

    for surface, operations in operations_by_surface.items():
        rows.append(f'<tr class="surface"><td colspan="{column_count}">{html.escape(surface)}</td></tr>')
        for operation in operations:
            key = operation_keys[operation]
            calls_per_app = Counter(call.app for call in result.used_by[operation])
            cells = "".join(operation_cell(app, operation, calls_per_app) for app in apps)
            rows.append(
                f'<tr data-key="{key}" data-keys="{key}">'
                f'<td class="route">{html.escape(route_label(operation))}</td>{cells}</tr>'
            )

    if result.problem_calls:
        rows.append(f'<tr class="surface"><td colspan="{column_count}">Problems</td></tr>')
        for index, (call, finding) in enumerate(result.problem_calls):
            rows.append(problem_row(f"bad{index}", f"{finding.kind}: {call_label(call)}", "bad", call, apps))

    if result.unchecked_calls:
        rows.append(f'<tr class="surface"><td colspan="{column_count}">Could not check</td></tr>')
        for call in result.unchecked_calls:
            rows.append(problem_row("unchecked", f"URL built at runtime ({call.file}:{call.line})", "unknown", call, apps))

    return "<table>\n" + "\n".join(rows) + "\n</table>"


def operation_cell(app: AppColumn, operation: Operation, calls_per_app: Counter) -> str:
    count = calls_per_app.get(app.name, 0)
    if count:
        return f'<td class="used" data-keys="{app.key}">{count}</td>'
    if app.surface == operation.surface:
        return f'<td class="free" data-keys="{app.key}"></td>'
    return '<td class="na">-</td>'


def problem_row(key: str, label: str, css_class: str, call: Call, apps: List[AppColumn]) -> str:
    cells = "".join(
        f'<td class="{css_class}">x</td>' if app.name == call.app else "<td></td>" for app in apps
    )
    return (
        f'<tr data-key="{key}" data-keys="{key}">'
        f'<td class="route">{html.escape(label)}</td>{cells}</tr>'
    )


def graph_svg(
    apps: List[AppColumn],
    operations_by_surface: Dict[str, List[Operation]],
    operation_keys: Dict[Operation, str],
    result: CheckResult,
) -> str:
    column = []
    for surface, operations in operations_by_surface.items():
        column.append(("header", surface, "", "", ""))
        for operation in operations:
            key = operation_keys[operation]
            css_class = "used" if result.used_by[operation] else "unused"
            column.append(("node", key, shorten(route_label(operation)), route_label(operation), css_class))

    if result.problem_calls:
        column.append(("header", "Problems", "", "", ""))
        for index, (call, finding) in enumerate(result.problem_calls):
            column.append(("node", f"bad{index}", shorten(call_label(call)), finding.message, "problem"))

    if result.unchecked_calls:
        column.append(("header", "Could not check", "", "", ""))
        column.append(("node", "unchecked", "URL built at runtime", "These URLs cannot be checked", "unchecked"))

    column_y = {}
    nodes = []
    for position, (kind, key, label, tooltip, css_class) in enumerate(column):
        y = GRAPH_TOP + position * ROW_HEIGHT
        if kind == "header":
            nodes.append(f'<text class="header" x="{OPERATION_X}" y="{y + ROW_HEIGHT / 2}">{html.escape(key)}</text>')
        else:
            column_y[key] = y + ROW_HEIGHT / 2
            nodes.append(node_svg(key, OPERATION_X, y, OPERATION_WIDTH, label, tooltip, css_class))

    height = GRAPH_TOP * 2 + len(column) * ROW_HEIGHT
    app_y = {}
    for index, app in enumerate(apps):
        app_y[app.name] = height * (index + 0.5) / len(apps)
        nodes.append(node_svg(app.key, APP_X, app_y[app.name] - ROW_HEIGHT / 2, APP_WIDTH, shorten(app.name), app.name, "app"))

    edges = []
    app_key = {app.name: app.key for app in apps}
    for operation, callers in result.used_by.items():
        for app_name, count in Counter(call.app for call in callers).items():
            edges.append(edge_svg(app_name, app_y, app_key, operation_keys[operation], column_y, "good", count))
    for index, (call, _) in enumerate(result.problem_calls):
        edges.append(edge_svg(call.app, app_y, app_key, f"bad{index}", column_y, "problem", 1))
    for app_name, count in Counter(call.app for call in result.unchecked_calls).items():
        edges.append(edge_svg(app_name, app_y, app_key, "unchecked", column_y, "unchecked", count))

    return (
        f'<svg width="{GRAPH_WIDTH}" height="{height}" viewBox="0 0 {GRAPH_WIDTH} {height}">\n'
        + "\n".join(edges + nodes)
        + "\n</svg>"
    )


def node_svg(key: str, x: float, y: float, width: float, label: str, tooltip: str, css_class: str) -> str:
    return (
        f'<g class="node {css_class}" data-key="{key}" data-keys="{key}">'
        f"<title>{html.escape(tooltip)}</title>"
        f'<rect x="{x}" y="{y + 2}" width="{width}" height="{ROW_HEIGHT - 4}" rx="4"/>'
        f'<text x="{x + 8}" y="{y + ROW_HEIGHT / 2}">{html.escape(label)}</text>'
        f"</g>"
    )


def edge_svg(
    app_name: str,
    app_y: Dict[str, float],
    app_key: Dict[str, str],
    target_key: str,
    column_y: Dict[str, float],
    css_class: str,
    count: int,
) -> str:
    start_x, start_y = APP_X + APP_WIDTH, app_y[app_name]
    end_x, end_y = OPERATION_X, column_y[target_key]
    middle_x = (start_x + end_x) / 2
    return (
        f'<path class="edge {css_class}" data-keys="{app_key[app_name]} {target_key}" '
        f'd="M {start_x} {start_y} C {middle_x} {start_y}, {middle_x} {end_y}, {end_x} {end_y}">'
        f"<title>{count} call(s)</title></path>"
    )
