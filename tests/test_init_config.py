import os
import pathlib

import yaml

from api_grimoire.config import load_config
from api_grimoire.init_config import (
    find_apps, find_specs, make_plan, render_config, run_init, surface_name_of, words_of,
)

SPEC = "openapi: 3.0.3\ninfo: {title: x, version: '1'}\npaths:\n  /books:\n    get:\n      operationId: listBooks\n"


def write(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def make_workspace(tmp_path):
    root = str(tmp_path)
    write(os.path.join(root, "server", "openapi", "storefront-app.v1.yaml"), SPEC)
    write(os.path.join(root, "server", "openapi", "staff-api.v1.yaml"), SPEC)
    write(os.path.join(root, "server", "openapi", "admin-dashboard.v1.yaml"), SPEC)
    write(os.path.join(root, "server", "openapi", "warehouse-dashboard.v1.yaml"), SPEC)
    write(os.path.join(root, "server", "openapi", "shared.yaml"), "components: {}\n")
    write(os.path.join(root, "server", "package.json"), "{}")
    write(os.path.join(root, "storefront-release", "package.json"), "{}")
    write(os.path.join(root, "storefront-release", "src", "main.ts"))
    write(os.path.join(root, "storefront-release", "node_modules", "dep", "package.json"), "{}")
    write(os.path.join(root, "staffTablet", "package.json"), "{}")
    write(os.path.join(root, "staffTablet", "app", "index.ts"))
    write(os.path.join(root, "warehouse-ui", "pubspec.yaml"))
    write(os.path.join(root, "warehouse-ui", "lib", "main.dart"))
    write(os.path.join(root, "backDashboard", "package.json"), "{}")
    return root


def no_questions(prompt):
    raise AssertionError(f"should not ask: {prompt}")


def test_words_split_names_and_drop_noise():
    assert words_of("storefront-release") == {"storefront"}
    assert words_of("fooBarDashboard") == {"foo", "bar", "dashboard"}
    assert words_of("staff-api.v1") == {"staff"}


def test_surface_name_comes_from_the_file_name():
    assert surface_name_of("/x/openapi/storefront-app.v1.yaml") == "storefront-app"
    assert surface_name_of("/x/billing/openapi.yaml") == "billing"


def test_finds_only_real_specs(tmp_path):
    root = make_workspace(tmp_path)

    names = [os.path.basename(spec) for spec in find_specs(root)]

    assert names == [
        "admin-dashboard.v1.yaml", "staff-api.v1.yaml", "storefront-app.v1.yaml", "warehouse-dashboard.v1.yaml"
    ]


def test_finds_apps_but_not_the_server_or_node_modules(tmp_path):
    root = make_workspace(tmp_path)

    apps = [os.path.basename(app) for app in find_apps(root, find_specs(root))]

    assert sorted(apps) == ["backDashboard", "staffTablet", "storefront-release", "warehouse-ui"]


def test_apps_are_matched_by_name_and_ties_are_left_alone(tmp_path):
    root = make_workspace(tmp_path)

    plan = make_plan(root, assume_yes=True, ask=no_questions, say=print)

    by_name = {surface.name: surface for surface in plan.surfaces}
    assert [os.path.basename(f) for f in by_name["storefront-app"].app_folders] == ["src"]
    assert [os.path.basename(f) for f in by_name["staff-api"].app_folders] == ["app"]
    assert [os.path.basename(f) for f in by_name["warehouse-dashboard"].app_folders] == ["lib"]
    assert by_name["admin-dashboard"].app_folders == []
    assert [os.path.basename(app) for app in plan.unused_apps] == ["backDashboard"]


def test_it_asks_about_a_surface_it_could_not_match(tmp_path):
    root = make_workspace(tmp_path)
    prompts = []

    def answer(prompt):
        prompts.append(prompt)
        return "1"

    plan = make_plan(root, assume_yes=False, ask=answer, say=lambda text: None)

    admin = [s for s in plan.surfaces if s.name == "admin-dashboard"][0]
    assert [os.path.basename(f) for f in admin.app_folders] == ["backDashboard"]
    assert len(prompts) == 1
    assert plan.unused_apps == []


def test_skipping_the_question_leaves_the_surface_without_an_app(tmp_path):
    root = make_workspace(tmp_path)

    plan = make_plan(root, assume_yes=False, ask=lambda prompt: "", say=lambda text: None)

    admin = [s for s in plan.surfaces if s.name == "admin-dashboard"][0]
    assert admin.app_folders == []


def test_written_config_loads_and_unmatched_surfaces_are_comments(tmp_path):
    root = make_workspace(tmp_path)
    plan = make_plan(root, assume_yes=True, ask=no_questions, say=print)

    text = render_config(plan, root)

    assert "# admin-dashboard: no app found" in text
    assert list(yaml.safe_load(text)["surfaces"]) == ["staff-api", "storefront-app", "warehouse-dashboard"]
    config_path = os.path.join(root, "grimoire.yaml")
    write(config_path, text)
    assert len(load_config(config_path).surfaces) == 3


def test_run_init_writes_the_file(tmp_path):
    root = make_workspace(tmp_path)
    output = os.path.join(root, "grimoire.yaml")
    said = []

    code = run_init(root, output, assume_yes=True, force=False, ask=no_questions, say=said.append)

    assert code == 0
    assert os.path.isfile(output)
    assert any("snippet pre-commit" in line for line in said)


def test_run_init_does_not_overwrite_without_force(tmp_path):
    root = make_workspace(tmp_path)
    output = os.path.join(root, "grimoire.yaml")
    write(output, "keep me")

    code = run_init(root, output, assume_yes=True, force=False, ask=no_questions, say=print)

    assert code == 2
    assert pathlib.Path(output).read_text() == "keep me"


def test_run_init_stops_when_the_user_says_no(tmp_path):
    root = make_workspace(tmp_path)
    output = os.path.join(root, "grimoire.yaml")

    code = run_init(root, output, assume_yes=False, force=False, ask=lambda prompt: "n", say=lambda text: None)

    assert code == 1
    assert not os.path.exists(output)


def test_run_init_with_no_specs_explains_what_it_looked_for(tmp_path):
    said = []

    code = run_init(str(tmp_path), str(tmp_path / "grimoire.yaml"), True, False, no_questions, said.append)

    assert code == 2
    assert "No OpenAPI files found" in said[0]
