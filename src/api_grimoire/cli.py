import argparse
import json
import os
import sys
from typing import List, Optional

from . import __version__
from .banner import banner_color_lines, banner_text, can_print, supports_color
from .config import DEFAULT_CONFIG_NAME, ConfigError, load_config
from .baseline import apply_baseline, read_baseline, write_baseline
from .diff import breaking_with_callers, changes_to_dict, diff_operations, format_changes, load_specs_at
from .history import append_run, format_history
from .html_report import build_html
from .impact import find_operations
from .init_config import run_init
from .lint import format_issues, lint_specs
from .outputs import check_to_json, check_to_sarif, impact_to_json, lint_to_json
from .report import format_check, format_impact, problems_of, unchecked_of
from .runner import RunOptions, collect, run
from .snippets import SNIPPETS
from .welcome import welcome_text

INTRO = "Checks that each app only calls API routes from its own OpenAPI surface."

HELP_EPILOG = f"""\
quick start:
  api-grimoire init                      find the specs and apps, write {DEFAULT_CONFIG_NAME}
  api-grimoire check                     find calls that do not match the specs
  api-grimoire check --html report.html  the same, plus a graph and matrix page
  api-grimoire impact listBooks          who calls this operation?
  api-grimoire impact GET /books         the same, by route
  api-grimoire diff --against main       which calls would a spec change break?
  api-grimoire lint                      problems inside the specs themselves
  api-grimoire check --changed           only files changed since HEAD (fast, for hooks)
  api-grimoire check --format json       for scripts and agents (also: sarif)
  api-grimoire mcp                       serve the checks as tools to an AI agent
  api-grimoire snippet pre-commit        paste-ready hook (also: git-hook, ai-rule)

{DEFAULT_CONFIG_NAME} (init writes it for you, edit it freely, paths are relative to the file):

  surfaces:
    storefront:                          a name you choose for this surface
      spec: openapi/storefront.yaml      the OpenAPI file of this surface
      apps: [web/src, mobile/lib]        folders whose code must only call it
      rules:                             optional business rules for this surface
        methods: [GET]                   this app may only read
        forbid_tags: [admin]             never call operations with this tag
        forbid_paths: ["/internal/*"]    never call these paths
      uses: [public]                     optional, other surfaces these apps may call too
      internal: [/session]               optional, paths the app answers itself, not the server
  wrappers: {{apiGet: GET}}                optional, your own request helpers
  rules: {{deprecated: error}}             optional: off, warn (default) or error
  ignore: [vendor]                       optional, extra folder names to skip

  A call can be skipped with a comment: // grimoire-ignore (same line or the line above).

exit codes: 0 clean, 1 problems found, 2 config or usage error
"""


def help_description() -> str:
    banner = banner_text()
    if not can_print(banner, sys.stdout.encoding or "ascii"):
        return INTRO
    if supports_color():
        banner = "\n".join(banner_color_lines())
    return f"{banner}\n\n{INTRO}"


def show_welcome() -> int:
    color = supports_color()
    text = welcome_text(__version__, os.getcwd(), color)
    if not can_print(text, sys.stdout.encoding or "ascii"):
        build_parser().print_help()
        return 0
    print(text)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="api-grimoire",
        description=help_description(),
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--config", default=DEFAULT_CONFIG_NAME, help=f"config file (default: {DEFAULT_CONFIG_NAME})"
    )

    init_command = commands.add_parser(
        "init",
        help=f"find specs and apps and write {DEFAULT_CONFIG_NAME}",
        description=f"Looks for OpenAPI files and app folders, matches them by name, asks about the ones "
        f"it cannot match, and writes {DEFAULT_CONFIG_NAME}.",
    )
    init_command.add_argument("path", nargs="?", default=".", help="folder to search (default: current folder)")
    init_command.add_argument("--output", metavar="FILE", help=f"where to write (default: PATH/{DEFAULT_CONFIG_NAME})")
    init_command.add_argument("--yes", action="store_true", help="do not ask anything, use only the matches it is sure of")
    init_command.add_argument("--force", action="store_true", help="replace the file if it already exists")

    check_command = commands.add_parser(
        "check", parents=[shared], help="find calls that do not match the specs",
        description="Finds calls to routes that are in no spec, in another surface, or have the wrong method, "
        "and bodies, query parameters and path values that do not fit the spec.",
    )
    check_command.add_argument("--strict", action="store_true", help="also fail when a URL cannot be checked")
    check_command.add_argument("--html", metavar="FILE", help="also write the graph and matrix page to FILE")
    check_command.add_argument("--format", choices=["text", "json", "sarif"], default="text", help="output format")
    check_command.add_argument("--output", metavar="FILE", help="write the result to FILE instead of the screen")
    check_command.add_argument("--changed", nargs="?", const="HEAD", metavar="REF",
                               help="only scan files changed since a git ref (default HEAD)")
    check_command.add_argument("--baseline", metavar="FILE", help="ignore the findings recorded in FILE")
    check_command.add_argument("--update-baseline", metavar="FILE", help="record today's findings in FILE and exit 0")
    check_command.add_argument("--history", metavar="FILE", help="append this run to a history file")
    check_command.add_argument("--jobs", type=int, metavar="N", help="worker processes (default: automatic)")
    check_command.add_argument("--cache", action="store_true", help="remember unchanged files between runs")
    check_command.add_argument("--responses", action="store_true",
                               help="also compare the response fields the code reads with the spec (experimental)")
    check_command.add_argument("--stats", action="store_true", help="print how many files were read and how long it took")

    impact_command = commands.add_parser(
        "impact", parents=[shared], help="show who calls an operation",
        description="Lists every file and line that calls an operation, so you know what a change would touch.",
    )
    impact_command.add_argument(
        "query", nargs="+", help="an operation id like listBooks, or a route like GET /books"
    )
    impact_command.add_argument("--format", choices=["text", "json"], default="text", help="output format")

    diff_command = commands.add_parser(
        "diff", parents=[shared], help="show which calls a spec change would break",
        description="Compares the specs now with the specs at a git ref and names every call in the apps "
        "that the change would hit.",
    )
    diff_command.add_argument("--against", required=True, metavar="REF", help="git ref with the old specs, like main")
    diff_command.add_argument("--format", choices=["text", "json"], default="text", help="output format")
    diff_command.add_argument("--strict", action="store_true", help="fail on any breaking change, even an unused one")

    lint_command = commands.add_parser(
        "lint", parents=[shared], help="check the specs themselves",
        description="Finds duplicate operation ids, parameter name conflicts and routes described differently in two surfaces.",
    )
    lint_command.add_argument("--format", choices=["text", "json"], default="text", help="output format")

    history_command = commands.add_parser(
        "history", help="show operations that have had no callers for several runs",
        description="Reads a file written by check --history and lists operations that look dead.",
    )
    history_command.add_argument("file", help="the history file")

    commands.add_parser("mcp", help="serve the checks to an AI agent over MCP (standard input and output)")

    snippet_command = commands.add_parser(
        "snippet", help="print a paste-ready setup block",
        description="Prints a block you can paste into your project, for example: api-grimoire snippet ai-rule >> CLAUDE.md",
    )
    snippet_command.add_argument("name", choices=sorted(SNIPPETS), help="pre-commit, git-hook or ai-rule")

    return parser


def ask(prompt: str) -> str:
    try:
        return input(prompt)
    except EOFError:
        return ""


def run_snippet(args) -> int:
    print(SNIPPETS[args.name], end="")
    return 0


def run_init_command(args) -> int:
    root = os.path.abspath(args.path)
    output = args.output or os.path.join(root, DEFAULT_CONFIG_NAME)
    return run_init(root, output, args.yes, args.force, ask, print)


def run_history(args) -> int:
    print(format_history(args.file))
    return 0


def run_mcp(args) -> int:
    from .mcp_server import serve

    serve()
    return 0


# Commands that do not need the config file.
STANDALONE_COMMANDS = {"snippet": run_snippet, "init": run_init_command, "history": run_history, "mcp": run_mcp}


def never_fail_on_print() -> None:
    """An older Windows console cannot show every character. Print a code for those instead of stopping."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")


def main(argv: Optional[List[str]] = None) -> int:
    never_fail_on_print()
    if (sys.argv[1:] if argv is None else argv) == []:
        return show_welcome()
    args = build_parser().parse_args(argv)

    if args.command in STANDALONE_COMMANDS:
        return STANDALONE_COMMANDS[args.command](args)

    try:
        config = load_config(args.config)
        if args.command == "diff":
            return run_diff(config, args)
        if args.command == "lint":
            return run_lint(config, args)
        operations_by_surface, result = run(config, run_options(args))
        baseline = read_baseline(args.baseline) if getattr(args, "baseline", None) else None
    except ConfigError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    if args.command == "impact":
        return run_impact(args, operations_by_surface, result)
    return run_check(args, config, operations_by_surface, result, baseline)


def run_options(args) -> RunOptions:
    return RunOptions(
        changed_since=getattr(args, "changed", None),
        jobs=getattr(args, "jobs", None),
        cache=True if getattr(args, "cache", False) else None,
        responses=True if getattr(args, "responses", False) else None,
    )


def run_impact(args, operations_by_surface, result) -> int:
    query = " ".join(args.query)
    matches = find_operations(operations_by_surface, query)
    show = impact_to_json if args.format == "json" else format_impact
    print(show(query, matches, result))
    return 0


def run_check(args, config, operations_by_surface, result, baseline) -> int:
    if args.update_baseline:
        count = write_baseline(args.update_baseline, result)
        print(f"Baseline written to {args.update_baseline} with {count} finding(s).")
        return 0

    hidden = apply_baseline(result, baseline) if baseline is not None else 0
    if args.history:
        append_run(args.history, result)

    text = render_check(result, args.format)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as output_file:
            output_file.write(text + "\n")
        print(f"Result written to {args.output}", file=sys.stderr)
    else:
        print(text)

    if hidden:
        print(f"{hidden} known finding(s) hidden by the baseline.", file=sys.stderr)
    if args.stats:
        stats = result.stats
        print(
            f"Read {stats.files_scanned} files, {stats.files_cached} from cache, skipped {stats.files_skipped}, "
            f"{stats.wrappers_found} request helper(s) detected, {stats.seconds}s.",
            file=sys.stderr,
        )
        if (args.cache or config.cache) and not stats.files_cached:
            print("The cache was empty. It is filled now, so the next run is faster.", file=sys.stderr)
    if args.html:
        with open(args.html, "w", encoding="utf-8") as page:
            page.write(build_html(config, operations_by_surface, result))
        print(f"Page written to {args.html}", file=sys.stderr if args.format != "text" else sys.stdout)

    failed = bool(problems_of(result)) or (args.strict and bool(unchecked_of(result)))
    return 1 if failed else 0


def render_check(result, output_format: str) -> str:
    if output_format == "json":
        return check_to_json(result)
    if output_format == "sarif":
        return check_to_sarif(result)
    return format_check(result)


def run_diff(config, args) -> int:
    operations_by_surface, calls, _stats, _partial = collect(config)
    old = load_specs_at(config, args.against)
    changes = diff_operations(old, operations_by_surface, calls, config.uses, config.internal)

    if args.format == "json":
        print(json.dumps({"against": args.against, "changes": changes_to_dict(changes)}, indent=2))
    else:
        print(format_changes(changes))

    breaking, hitting = breaking_with_callers(changes)
    failed = breaking > 0 if args.strict else hitting > 0
    return 1 if failed else 0


def run_lint(config, args) -> int:
    operations_by_surface, _calls, _stats, _partial = collect(config)
    issues = lint_specs(operations_by_surface)
    print(lint_to_json(issues) if args.format == "json" else format_issues(issues))
    return 1 if any(item["severity"] == "error" for item in issues) else 0
