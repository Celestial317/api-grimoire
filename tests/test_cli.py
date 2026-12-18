import os

from api_grimoire.cli import main


def test_check_prints_the_report_and_fails_on_problems(shop_config_path, capsys):
    exit_code = main(["check", "--config", shop_config_path])

    assert exit_code == 1
    assert "Problems (5)" in capsys.readouterr().out


def test_check_passes_when_there_are_no_problems(tmp_path, capsys):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "main.ts").write_text("fetch('/books')\n")
    (tmp_path / "spec.yaml").write_text("paths:\n  /books:\n    get:\n      operationId: listBooks\n")
    (tmp_path / "grimoire.yaml").write_text("surfaces:\n  web:\n    spec: spec.yaml\n    apps: [app]\n")

    exit_code = main(["check", "--config", str(tmp_path / "grimoire.yaml")])

    assert exit_code == 0
    assert "Problems: 0." in capsys.readouterr().out


def test_strict_fails_on_a_call_that_cannot_be_checked(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "main.ts").write_text("fetch(url)\n")
    (tmp_path / "spec.yaml").write_text("paths:\n  /books:\n    get: {}\n")
    config_path = str(tmp_path / "grimoire.yaml")
    (tmp_path / "grimoire.yaml").write_text("surfaces:\n  web:\n    spec: spec.yaml\n    apps: [app]\n")

    assert main(["check", "--config", config_path]) == 0
    assert main(["check", "--config", config_path, "--strict"]) == 1


def test_a_config_problem_exits_with_2(tmp_path, capsys):
    exit_code = main(["check", "--config", str(tmp_path / "missing.yaml")])

    assert exit_code == 2
    assert "Config file not found" in capsys.readouterr().err


def test_impact_prints_the_callers(shop_config_path, capsys):
    exit_code = main(["impact", "listBooks", "--config", shop_config_path])

    assert exit_code == 0
    assert "storefront_app/src/catalog.ts:4" in capsys.readouterr().out


def test_html_option_writes_the_page(shop_config_path, tmp_path):
    page_path = str(tmp_path / "report.html")

    main(["check", "--config", shop_config_path, "--html", page_path])

    assert os.path.isfile(page_path)


def test_impact_takes_a_route_without_quotes(shop_config_path, capsys):
    exit_code = main(["impact", "GET", "/books", "--config", shop_config_path])

    assert exit_code == 0
    assert "[storefront] GET /books (listBooks)" in capsys.readouterr().out


def test_missing_config_points_to_init(tmp_path, capsys):
    main(["check", "--config", str(tmp_path / "missing.yaml")])

    assert "api-grimoire init" in capsys.readouterr().err


def test_snippet_prints_each_block(capsys):
    for name, expected in [("pre-commit", "language: system"), ("git-hook", "api-grimoire check"), ("ai-rule", "api-grimoire impact")]:
        assert main(["snippet", name]) == 0
        assert expected in capsys.readouterr().out


def test_init_writes_a_config_that_check_can_use(tmp_path, capsys):
    shop = os.path.join(os.path.dirname(__file__), "fixtures", "shop")

    config_path = str(tmp_path / "grimoire.yaml")

    init_code = main(["init", shop, "--yes", "--output", config_path])
    capsys.readouterr()
    check_code = main(["check", "--config", config_path])

    assert init_code == 0
    assert check_code == 1
    assert "Problems (5)" in capsys.readouterr().out


def test_help_explains_the_config_file(capsys):
    try:
        main(["--help"])
    except SystemExit as stop:
        assert stop.code == 0

    text = capsys.readouterr().out
    assert "surfaces:" in text
    assert "api-grimoire init" in text
    assert "exit codes" in text


def test_no_arguments_shows_the_welcome_screen(capsys):
    assert main([]) == 0

    output = capsys.readouterr().out
    assert "Get started" in output
    assert "api-grimoire init" in output
