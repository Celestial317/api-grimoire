# Changelog

## 0.2.2

- README: a new section on how to read the examples, with You type and You see labels, a key for placeholders such as `<operationId>`, and tables that explain the output of `check` and `impact`.

## 0.2.1

- Running `api-grimoire` with no arguments shows a welcome screen: a boxed layout with a red and yellow open spellbook, the title, and the first commands to try. Colour is used when the terminal supports it, and `NO_COLOR=1` turns it off.
- The `--help` banner and the HTML report use the new open spellbook.
- Pressing Ctrl+C in `api-grimoire mcp` now stops quietly instead of printing a traceback.
- New title image in the README, and a note on fixing a command that is not found on Windows.

## 0.2.0

Everything the 0.1 limits section promised to leave out is now covered, except what needs a real language parser.

New commands
- `diff --against REF`: compares the specs with the specs at a git ref and names every call a breaking change would hit.
- `lint`: duplicate operation ids, missing ids, parameter name conflicts, a route described differently in two surfaces.
- `history FILE`: operations that had no callers for several runs.
- `mcp`: an MCP server with the tools check, impact, diff and lint.

New checks
- Request body fields: unknown, missing required, read-only.
- Query parameters: unknown, missing required.
- Path values written in code against the parameter type.
- Business rules per surface: allowed methods, forbidden tags, forbidden paths, deprecated calls.
- Response fields the code reads (`--responses`, experimental).
- Did-you-mean suggestions for unknown routes, body fields and query parameters.

Finding calls
- Comments are blanked by a string-aware pass instead of a line prefix test.
- Constants, template strings, string joining, Python f-strings, Dart and Kotlin interpolation, Swift interpolation and `Uri.parse` are evaluated into paths.
- Request helpers are found from their definition, or named with `wrappers:`.
- New call shapes: `axios.request`, `session.request('GET', url)`, `AF.request(url, method: .post)`, Retrofit annotations.
- Generated client calls are only trusted on API-client looking receivers (set `clients:`), and a method the file defines itself is never counted.
- `// grimoire-ignore` skips one call.

Specs
- `$ref` links into other files, `allOf`, `oneOf`, a folder of specs, a list of specs per surface, JSON specs.

Machine use and scale
- `--format json` and `--format sarif`, `--output`, baselines, `--changed`.
- Parallel reading, a cache kept outside the project, skipping of huge and minified files.
- `python -m api_grimoire`, a typed package, and `check_project()` for Python code.

Changed
- Findings now carry a severity. Only errors make `check` exit 1.
- `rules.deprecated: off` is accepted even though YAML reads a bare off as false.

## 0.1.2

README images use public URLs. Project links added to the package metadata.

## 0.1.1

First public build: `init`, `check`, `impact`, `snippet`, HTML report.
