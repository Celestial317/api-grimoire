import argparse
import os
import sys
from typing import List, Optional

from . import __version__
from .banner import banner_text, can_print
from .config import DEFAULT_CONFIG_NAME, ConfigError, load_config
from .html_report import build_html
from .impact import find_operations
from .init_config import run_init
from .report import format_check, format_impact, problems_of, unchecked_of
from .runner import run
from .snippets import SNIPPETS

INTRO = "Checks that each app only calls API routes from its own OpenAPI surface."

HELP_EPILOG = f"""\
quick start:
  api-grimoire init                      find the specs and apps, write {DEFAULT_CONFIG_NAME}
  api-grimoire check                     find calls that do not match the specs
  api-grimoire check --html report.html  the same, plus a graph and matrix page
  api-grimoire impact listBooks          who calls this operation?
  api-grimoire impact GET /books         the same, by route
  api-grimoire snippet pre-commit        paste-ready hook (also: git-hook, ai-rule)

{DEFAULT_CONFIG_NAME} (init writes it for you, edit it freely, paths are relative to the file):

  surfaces:
    storefront:                          a name you choose for this surface
      spec: openapi/storefront.yaml      the OpenAPI file of this surface
      apps: [web/src, mobile/lib]        folders whose code must only call it
  ignore: [vendor]                       optional, extra folder names to skip

exit codes: 0 clean, 1 problems found, 2 config or usage error
"""


def help_description() -> str:
    banner = banner_text()
    if can_print(banner, sys.stdout.encoding or "ascii"):
        return f"{banner}\n\n{INTRO}"
    return INTRO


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
        description="Finds calls to routes that are in no spec, in another surface, or have the wrong method.",
    )
    check_command.add_argument("--strict", action="store_true", help="also fail when a URL cannot be checked")
    check_command.add_argument("--html", metavar="FILE", help="also write the graph and matrix page to FILE")

    impact_command = commands.add_parser(
        "impact", parents=[shared], help="show who calls an operation",
        description="Lists every file and line that calls an operation, so you know what a change would touch.",
    )
    impact_command.add_argument(
        "query", nargs="+", help="an operation id like listBooks, or a route like GET /books"
    )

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


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "snippet":
        print(SNIPPETS[args.name], end="")
        return 0

    if args.command == "init":
        root = os.path.abspath(args.path)
        output = args.output or os.path.join(root, DEFAULT_CONFIG_NAME)
        return run_init(root, output, args.yes, args.force, ask, print)

    try:
        config = load_config(args.config)
        operations_by_surface, result = run(config)
    except ConfigError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    if args.command == "impact":
        query = " ".join(args.query)
        matches = find_operations(operations_by_surface, query)
        print(format_impact(query, matches, result))
        return 0

    print(format_check(result))

    if args.html:
        with open(args.html, "w", encoding="utf-8") as page:
            page.write(build_html(config, operations_by_surface, result))
        print(f"Page written to {args.html}")

    failed = bool(problems_of(result)) or (args.strict and bool(unchecked_of(result)))
    return 1 if failed else 0
