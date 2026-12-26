"""internal, uses, notes, and output that is safe to act on."""

import io
import os
import sys

import pytest

from api_grimoire.cli import main
from api_grimoire.config import ConfigError, load_config
from api_grimoire.init_config import source_folders_of
from api_grimoire.report import format_check, format_impact, problems_of, unchecked_of
from api_grimoire.runner import check_project, changed_files
from api_grimoire.impact import find_operations


def spec(base, *routes):
    lines = ["openapi: 3.0.0", "info: {title: t, version: '1'}", f"servers: [{{url: {base}}}]", "paths:"]
    for route in routes:
        method, path, name = route.split()
        lines += [f"  {path}:", f"    {method}:", f"      operationId: {name}", "      responses: {'200': {description: ok}}"]
    return "\n".join(lines) + "\n"


@pytest.fixture
def project(tmp_path):
    def make(code, extra="", files=None):
        written = {
            "specs/shop.yaml": spec("/api/shop/v1", "get /books listBooks", "post /books/{id}/lend lendBook", "post /books/{id}/keep keepBook"),
            "specs/public.yaml": spec("/api/public/v1", "post /letters sendLetter"),
            "web/a.ts": code,
            "grimoire.yaml": "surfaces:\n  shop:\n    spec: specs/shop.yaml\n    apps: [web]\n" + extra,
            **(files or {}),
        }
        for name, text in written.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return str(tmp_path / "grimoire.yaml")
    return make


PUBLIC = "  public:\n    spec: specs/public.yaml\n"


def test_internal_paths_are_skipped_and_counted(project):
    path = project("api.get('/session')\napi.post('/session/refresh')\napi.get('/sessions')", "    internal: [/session]\n")
    result = check_project(path)[2]

    assert [finding.message for finding in problems_of(result)] == ["GET /sessions is not in any spec"]
    assert "Internal calls, not checked: 2." in format_check(result)


def test_an_app_may_call_the_surfaces_it_uses(project):
    code = "fetch(`${HOST}/api/public/v1/letters`, { method: 'POST' })"

    assert [f.kind for f in problems_of(check_project(project(code, PUBLIC))[2])] == ["wrong_surface"]
    assert problems_of(check_project(project(code, "    uses: [public]\n" + PUBLIC))[2]) == []


def test_uses_must_name_a_surface(project):
    with pytest.raises(ConfigError, match="uses 'nowhere'"):
        load_config(project("", "    uses: [nowhere]\n"))
    with pytest.raises(ConfigError, match="'internal' must be a list"):
        load_config(project("", "    internal: /session\n"))


def test_a_part_chosen_at_runtime_is_not_an_unknown_route(project):
    result = check_project(project("export const act = (id, what) => api.post(`/books/${id}/${what}`)"))[2]

    assert problems_of(result) == []
    assert len(unchecked_of(result)) == 1
    assert "lendBook" not in format_check(result)


def test_when_the_callers_fill_in_the_part_they_are_checked_instead(project):
    code = "const act = (id, what) => api.post(`/books/${id}/${what}`)\nconst a = () => act(1, 'lend')\nconst b = () => act(1, 'burn')"
    result = check_project(project(code))[2]

    assert [(f.kind, f.line) for f in problems_of(result)] == [("unknown_route", 3)]
    assert unchecked_of(result) == []


def test_a_request_helper_is_unchecked_only_when_nobody_was_seen_calling_it(project):
    helper = "export function load(path) { return fetch(BASE + path) }\n"

    assert len(unchecked_of(check_project(project(helper))[2])) == 1
    assert unchecked_of(check_project(project(helper + "load('/books')"))[2]) == []


def test_impact_lists_the_screens_that_use_the_own_client(project):
    files = {"web/client.ts": "export const c = (t) => ({ loadAll: () => t.request({ path: '/books' }) })"}
    _, operations, result = check_project(project("\nawait api.loadAll()", files=files))

    assert "web/a.ts:2" in format_impact("listBooks", find_operations(operations, "listBooks"), result)


def test_a_wrong_route_in_the_own_client_is_reported_once(project):
    files = {"web/client.ts": "export const c = (t) => ({ loadAll: () => t.request({ path: '/bookz' }) })"}
    result = check_project(project("api.loadAll()\napi.loadAll()", files=files))[2]

    assert [f.file for f in problems_of(result)] == ["web/client.ts"]


def test_a_spec_that_is_not_in_the_config_is_pointed_out(project):
    notes = check_project(project(""))[2].notes

    assert len(notes) == 1 and "specs/public.yaml" in notes[0]
    assert check_project(project("", PUBLIC))[2].notes == []


def test_no_caller_is_never_called_proof(project):
    _, operations, result = check_project(project(""))

    assert "not proof" in format_check(result)
    assert "not proof" in format_impact("listBooks", find_operations(operations, "listBooks"), result)


def test_init_includes_packages_inside_an_app(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "packages" / "client" / "src").mkdir(parents=True)

    assert source_folders_of(str(tmp_path)) == [str(tmp_path / "src"), os.path.join(str(tmp_path), "packages", "client", "src")]


def test_an_old_windows_console_does_not_stop_the_check(project, monkeypatch):
    printed = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(printed, encoding="cp1252"))

    assert main(["check", "--config", project("api.get('/price/₹')")]) == 1
    sys.stdout.flush()
    assert b"/price/\\u20b9" in printed.getvalue()


def test_the_cache_of_another_version_is_not_used(project, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("API_GRIMOIRE_CACHE", str(tmp_path / "cache"))
    path = project("api.get('/books')")
    arguments = ["check", "--config", path, "--cache", "--stats"]

    main(arguments)
    assert "so the next run is faster" in capsys.readouterr().err
    main(arguments)
    assert "1 from cache" in capsys.readouterr().err
    monkeypatch.setattr("api_grimoire.scanner.__version__", "0.0.0")
    main(arguments)
    assert "0 from cache" in capsys.readouterr().err


def test_changed_files_with_other_letters_in_the_name_are_found(project, tmp_path):
    from test_v2_tools import git

    path = project("")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "first")
    (tmp_path / "web" / "bücher.ts").write_text("api.get('/x')", encoding="utf-8")

    assert any(name.endswith("bücher.ts") for name in changed_files(load_config(path), "HEAD"))
