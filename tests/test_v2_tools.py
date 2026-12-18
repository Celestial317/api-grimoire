import json
import pathlib
import subprocess

from api_grimoire.baseline import apply_baseline, read_baseline, write_baseline
from api_grimoire.cli import main
from api_grimoire.config import load_config
from api_grimoire.diff import diff_operations, format_changes, load_specs_at
from api_grimoire.history import append_run, format_history
from api_grimoire.lint import lint_specs
from api_grimoire.mcp_server import handle, serve
from api_grimoire.outputs import check_to_json, check_to_sarif
from api_grimoire.runner import RunOptions, collect, run
from api_grimoire.spec_reader import read_spec
from api_grimoire.scanner import scan_project

from conftest import BOOK_SPEC, write_files

BAD_CALLS = "axios.get('/api/v1/nowhere')\naxios.get('/api/v1/books?genre=x')\n"


def project_result(make_project, source=BAD_CALLS):
    path = make_project({"web/src/a.ts": source})
    config = load_config(path)
    return path, config, run(config)[1]


def test_json_output_has_a_stable_shape(make_project):
    _, _, result = project_result(make_project)
    data = json.loads(check_to_json(result))

    assert data["summary"]["problems"] == 1
    assert {"kind", "severity", "message", "file", "line", "surface", "app", "hint"} <= set(data["findings"][0])


def test_sarif_output_points_at_files_and_lines(make_project):
    _, _, result = project_result(make_project)
    sarif = json.loads(check_to_sarif(result))
    first = sarif["runs"][0]["results"][0]

    assert sarif["version"] == "2.1.0"
    assert first["ruleId"] == "unknown_route"
    assert first["locations"][0]["physicalLocation"]["region"]["startLine"] == 1


def test_a_baseline_hides_known_findings_and_shows_new_ones(make_project, tmp_path):
    path, config, result = project_result(make_project)
    baseline_file = str(tmp_path / "baseline.json")
    assert write_baseline(baseline_file, result) == 1

    write_files(tmp_path, {"web/src/a.ts": "\n\n" + BAD_CALLS + "axios.get('/api/v1/another')\n"})
    _, again = run(config)
    hidden = apply_baseline(again, read_baseline(baseline_file))

    assert hidden == 1
    assert [f.message for f in again.findings if f.severity == "error"] == ["GET /api/v1/another is not in any spec"]
    assert len(again.problem_calls) == 1


def test_a_missing_baseline_file_is_a_clear_error(tmp_path):
    from api_grimoire.config import ConfigError

    try:
        read_baseline(str(tmp_path / "none.json"))
    except ConfigError as error:
        assert "update-baseline" in str(error)
    else:
        raise AssertionError("expected a ConfigError")


def git(folder, *arguments):
    subprocess.run(["git", "-C", str(folder), "-c", "user.email=t@example.com", "-c", "user.name=t", *arguments],
                   check=True, capture_output=True)


def test_diff_names_the_calls_hit_by_a_breaking_change(make_project, tmp_path):
    source = "axios.post('/api/v1/books', { title: 'x', price: 1 })\naxios.get('/api/v1/books?genre=a')\n"
    path = make_project({"web/src/a.ts": source})
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "first")

    changed = BOOK_SPEC.replace("required: [title, price]", "required: [title, price, isbn]").replace(
        "  /books/{id}:", "  /books/removed-soon:\n    get: {operationId: gone}\n  /books/{id}:")
    changed = changed.replace("operationId: listBooks", "operationId: listAllBooks")
    write_files(tmp_path, {"openapi/shop.yaml": changed})

    config = load_config(path)
    operations, calls, _, _ = collect(config)
    changes = diff_operations(load_specs_at(config, "HEAD"), operations, calls)
    hits = {(c.kind, c.detail): len(c.callers) for c in changes if c.breaking}

    assert hits[("body_field_now_required", "body field 'isbn' is now required")] == 1
    assert hits[("renamed_operation_id", "operationId listBooks became listAllBooks")] == 1
    assert "Breaking changes" in format_changes(changes)


def test_diff_reports_removed_operations_with_their_callers(make_project, tmp_path):
    path = make_project({"web/src/a.ts": "axios.get('/api/v1/books?genre=a')\n"})
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "first")
    shorter = BOOK_SPEC.replace("  /admin/stats:\n    get:\n      operationId: stats\n      tags: [admin]\n      responses: {\"200\": {description: ok}}\n", "")
    shorter = shorter.replace("  /books:\n    get:\n      operationId: listBooks", "  /shelf:\n    get:\n      operationId: listBooks")
    write_files(tmp_path, {"openapi/shop.yaml": shorter})

    config = load_config(path)
    operations, calls, _, _ = collect(config)
    removed = [c for c in diff_operations(load_specs_at(config, "HEAD"), operations, calls) if c.kind == "removed"]

    assert {(c.operation.method, c.operation.path, len(c.callers)) for c in removed} == {
        ("GET", "/books", 1), ("POST", "/books", 0), ("GET", "/admin/stats", 0)
    }


def test_the_diff_command_exits_1_when_a_used_operation_breaks(make_project, tmp_path, capsys, monkeypatch):
    path = make_project({"web/src/a.ts": "axios.get('/api/v1/books?genre=a')\n"})
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "first")
    write_files(tmp_path, {"openapi/shop.yaml": BOOK_SPEC.replace("/books:", "/shelf:", 1)})

    assert main(["diff", "--against", "HEAD", "--config", path]) == 1
    assert "hits 1 call(s)" in capsys.readouterr().out


def test_lint_finds_spec_problems():
    from api_grimoire.models import Operation

    operations = {
        "a": [Operation("a", "GET", "/x/{id}", "dup"), Operation("a", "GET", "/y", "dup"), Operation("a", "GET", "/x/{name}", None)],
        "b": [Operation("b", "GET", "/y", "other")],
    }
    kinds = sorted(item["kind"] for item in lint_specs(operations))

    assert kinds == ["duplicate_operation_id", "missing_operation_id", "path_parameter_conflict"]


def test_lint_flags_a_route_described_differently_in_two_surfaces(tmp_path):
    a = "openapi: 3.0.3\npaths:\n  /x:\n    post:\n      operationId: a\n      requestBody:\n        content:\n          application/json:\n            schema: {type: object, required: [n], properties: {n: {type: string}}}\n"
    b = a.replace("required: [n], ", "").replace("operationId: a", "operationId: b")
    write_files(tmp_path, {"a.yaml": a, "b.yaml": b})
    operations = {"a": read_spec("a", str(tmp_path / "a.yaml")), "b": read_spec("b", str(tmp_path / "b.yaml"))}

    assert "shared_route_drift" in [item["kind"] for item in lint_specs(operations)]


def test_history_names_operations_that_stay_unused(make_project, tmp_path):
    _, _, result = project_result(make_project)
    log = str(tmp_path / "history.jsonl")
    for _ in range(3):
        append_run(log, result)

    text = format_history(log)

    assert "3 runs recorded" in text
    assert "[web] GET /books/{id}  no callers in the last 3 runs" in text


def test_changed_scan_only_reads_changed_files_and_skips_unused(make_project, tmp_path):
    path = make_project({"web/src/a.ts": "axios.get('/api/v1/old1')\n", "web/src/b.ts": "x = 1\n"})
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "first")
    write_files(tmp_path, {"web/src/b.ts": "axios.get('/api/v1/new1')\n"})

    _, result = run(load_config(path), RunOptions(changed_since="HEAD"))

    assert result.partial is True
    assert [f.message for f in result.findings] == ["GET /api/v1/new1 is not in any spec"]


def test_a_changed_spec_forces_a_full_scan(make_project, tmp_path):
    path = make_project({"web/src/a.ts": "axios.get('/api/v1/old1')\n"})
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "first")
    write_files(tmp_path, {"openapi/shop.yaml": BOOK_SPEC + "\n"})

    _, result = run(load_config(path), RunOptions(changed_since="HEAD"))

    assert result.partial is False


def test_the_cache_returns_the_same_calls_and_skips_reading(make_project, monkeypatch, tmp_path):
    monkeypatch.setenv("API_GRIMOIRE_CACHE", str(tmp_path / "cache"))
    config = load_config(make_project({"web/src/a.ts": BAD_CALLS}))

    first, stats_first = scan_project(config, set(), use_cache=True)
    second, stats_second = scan_project(config, set(), use_cache=True)

    assert first == second
    assert (stats_first.files_cached, stats_second.files_cached) == (0, 1)


def test_the_cache_notices_a_changed_file(make_project, monkeypatch, tmp_path):
    monkeypatch.setenv("API_GRIMOIRE_CACHE", str(tmp_path / "cache"))
    config = load_config(make_project({"web/src/a.ts": BAD_CALLS}))
    scan_project(config, set(), use_cache=True)

    write_files(tmp_path, {"web/src/a.ts": BAD_CALLS + "axios.get('/api/v1/extra')\n"})
    calls, stats = scan_project(config, set(), use_cache=True)

    assert len(calls) == 3
    assert stats.files_cached == 0


def test_parallel_scanning_gives_the_same_answer(make_project):
    files = {f"web/src/f{n}.ts": f"axios.get('/api/v1/books/{n}')\naxios.get('/api/v1/miss{n}')\n" for n in range(40)}
    config = load_config(make_project(files))

    serial, _ = scan_project(config, set(), jobs=1)
    parallel, _ = scan_project(config, set(), jobs=2)

    assert serial == parallel and len(serial) == 80


def test_minified_and_huge_files_are_skipped(make_project):
    config = load_config(make_project({"web/src/min.js": "axios.get('/a');" * 3000, "web/src/ok.ts": "axios.get('/b')"}))

    calls, stats = scan_project(config, set(), jobs=1)

    assert [call.file for call in calls] == ["web/src/ok.ts"]
    assert stats.files_skipped == 1


def test_mcp_lists_and_runs_tools(make_project):
    path = make_project({"web/src/a.ts": BAD_CALLS})

    listing = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    answer = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                     "params": {"name": "check", "arguments": {"config": path}}})
    bad = handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                  "params": {"name": "check", "arguments": {"config": "missing.yaml"}}})

    assert [tool["name"] for tool in listing["result"]["tools"]] == ["check", "impact", "diff", "lint"]
    assert json.loads(answer["result"]["content"][0]["text"])["summary"]["problems"] == 1
    assert bad["result"]["isError"] is True


def test_mcp_serves_line_by_line():
    lines = iter([json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}) + "\n", "not json\n", ""])
    written = []

    serve(lambda: next(lines), written.append)

    assert json.loads(written[0])["result"]["serverInfo"]["name"] == "api-grimoire"
    assert json.loads(written[1])["error"]["code"] == -32700


def test_cli_json_output_and_baseline_flow(make_project, tmp_path, capsys):
    path = make_project({"web/src/a.ts": BAD_CALLS})
    baseline = str(tmp_path / "base.json")

    assert main(["check", "--config", path, "--format", "json"]) == 1
    assert json.loads(capsys.readouterr().out)["summary"]["problems"] == 1

    assert main(["check", "--config", path, "--update-baseline", baseline]) == 0
    assert main(["check", "--config", path, "--baseline", baseline]) == 0


def test_cli_writes_the_result_to_a_file(make_project, tmp_path):
    path = make_project({"web/src/a.ts": BAD_CALLS})
    target = str(tmp_path / "out.sarif")

    main(["check", "--config", path, "--format", "sarif", "--output", target])

    assert json.loads(pathlib.Path(target).read_text(encoding="utf-8"))["version"] == "2.1.0"


def test_cli_impact_can_answer_in_json(make_project, capsys):
    path = make_project({"web/src/a.ts": BAD_CALLS})

    main(["impact", "listBooks", "--config", path, "--format", "json"])

    assert json.loads(capsys.readouterr().out)["matches"][0]["callers"][0]["file"] == "web/src/a.ts"


def test_cli_lint_and_history_commands(make_project, tmp_path, capsys):
    path = make_project({"web/src/a.ts": BAD_CALLS})
    log = str(tmp_path / "h.jsonl")

    assert main(["lint", "--config", path]) == 0
    main(["check", "--config", path, "--history", log])
    main(["history", log])

    assert "1 runs recorded" in capsys.readouterr().out


def test_unknown_wrappers_in_the_config_are_rejected(tmp_path):
    from api_grimoire.config import ConfigError

    path = make_config(tmp_path, "wrappers: {apiGet: FETCH}\n")

    try:
        load_config(path)
    except ConfigError as error:
        assert "not an HTTP method" in str(error)
    else:
        raise AssertionError("expected a ConfigError")


def make_config(tmp_path, extra):
    write_files(tmp_path, {"openapi/shop.yaml": BOOK_SPEC, "web/src/a.ts": "x", "grimoire.yaml":
                           "surfaces:\n  web:\n    spec: openapi/shop.yaml\n    apps: [web/src]\n" + extra})
    return str(tmp_path / "grimoire.yaml")


def test_python_api_is_importable(make_project):
    from api_grimoire import check_project

    config, operations, result = check_project(make_project({"web/src/a.ts": BAD_CALLS}))

    assert len(operations["web"]) == 4 and len(result.problem_calls) == 1


def test_serve_stops_quietly_on_ctrl_c():
    from api_grimoire.mcp_server import serve

    def interrupted():
        raise KeyboardInterrupt

    serve(read_line=interrupted, write=lambda text: None)
