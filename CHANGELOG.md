# Changelog

## 0.3.0

Fixes from using the tool on a real project with four apps. The finder now follows your own functions instead of only matching patterns.

Fewer false alarms
- Your own client functions are followed to the route they really request. A call is no longer reported because its name matches an operation of another surface.
- New config key `internal`: paths the app answers itself are skipped, and counted in the summary.
- New config key `uses`: apps that may also call a shared surface.
- A path with a part chosen at runtime, like `/books/${id}/${action}`, is listed as not checked instead of as an unknown route.
- `/books${filters}` is read as `/books` with a query. A method that cannot be read is no longer taken for GET.

More calls found
- Paths built by a small function (`${bookPath(id)}/pages`) and functions that are given the end of a path (`act(id, 'lend')`).
- Bodies in a variable, and bodies inside `request({ path, body })`.
- `new WebSocket(url)` and `new EventSource(url)`.
- `impact` also lists the screens that call your own client.

Safer to act on
- The list of routes without a caller is now called No caller found, and says that it is not proof. `impact` says the same.
- An OpenAPI file next to your specs that no surface uses is pointed out.
- `init` includes `packages/*/src` inside an app.

Fixes
- `check` stopped with an error on an older Windows console when a path had a character it cannot show.
- `--changed` missed files with letters such as umlauts in their name.
- The cache of an older version was reused after an upgrade.
- A constant that mentions itself could use up all memory.

For scripts: the summary line and the text of `unused_operation` changed. JSON keeps its fields, and adds `notes` and `summary.internal_calls`.

## 0.2.3

- Fix: a broken `grimoire.yaml` or a broken spec file now gives a clear error and exit code 2 instead of a traceback.
- Fix: a call like `api.listJobs()` was skipped when the same file also defined its own function named `listJobs`. It now counts when the receiver looks like an API client.
- Fix: a path that starts with a function result, like `${job(id)}/events`, was read as `/events` and reported as an unknown route. It is now left unchecked. A base URL function such as `${getBaseUrl()}/books` is still checked.
- New: request objects with a `path` key, like `t.request({ method: 'POST', path: '/books' })`, are found.
- Package metadata: classifiers, keywords, Python 3.9 to 3.13, and a `dev` extra for contributors.
- Cleaner code: call finding is split into one small method per kind of call, `diff` and the command line into small functions. Behaviour is unchanged.
- Added CONTRIBUTING.md and a lint setup (`ruff`).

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
