<p>
  <img src="https://raw.githubusercontent.com/Celestial317/api-grimoire/main/assets/grimoireBook.gif" alt="Pixel art open spellbook with sparkles" width="170">
  <img src="https://raw.githubusercontent.com/Celestial317/api-grimoire/main/assets/grimoireTitle.png" alt="API-GRIMOIRE" width="560">
</p>

**Your apps and your API agree on paper. This checks that they agree in code.**

`api-grimoire` reads your OpenAPI files and your apps' source code, and tells you every place an app calls a route it should not: a route that does not exist, a route that belongs to a different surface, or a route with the wrong HTTP method. It also checks the request body, query parameters and path values of each call against the spec, enforces your own rules per surface, and tells you which calls a spec change would break before you merge it. It works with any server (Go, Django, FastAPI, Flask, Express, anything that has an OpenAPI file) and any app language.

It is a small, fast, plain-text tool. No server to run, no account, no network calls, and no AI model: the same input always gives the same answer, so it is safe to run on every commit and for an AI agent to run in a loop.

---

## 📜 Contents

- [Why it exists](#-why-it-exists)
- [Install](#-install)
- [How to read the examples](#-how-to-read-the-examples)
- [Quick start](#-quick-start)
- [Core ideas](#-core-ideas)
- [Commands](#-commands)
- [The config file](#-the-config-file)
- [What it reports](#-what-it-reports)
- [Business rules](#-business-rules)
- [The HTML report](#-the-html-report)
- [Impact check](#-impact-check)
- [What breaks if the spec changes](#-what-breaks-if-the-spec-changes)
- [Machine output](#-machine-output)
- [Big projects](#-big-projects)
- [Run it automatically](#-run-it-automatically)
- [For AI agents](#-for-ai-agents)
- [How it finds calls](#-how-it-finds-calls)
- [Limits](#-limits)
- [Troubleshooting](#-troubleshooting)
- [Development](#-development)

---

## 🪄 Why it exists

Once you have one server and several apps, the contract between them lives in many heads and many files. A customer app, a staff app and an admin dashboard each get their own slice of the API, and nothing stops one app from calling a route that belongs to another slice. The code compiles, the tests pass, and the bug shows up in production as a 403 or a 404.

It gets worse when AI tools write the code. They rename a field, pick the wrong route, or fix a call in one app and break it in another, and everything still looks fine.

`api-grimoire` is the check that never gets tired:

| Question | Command |
|---|---|
| Does every call in my apps match the spec of its own surface? | `api-grimoire check` |
| What breaks if I change or remove this route? | `api-grimoire impact listBooks` |
| What will this spec change break? | `api-grimoire diff --against main` |
| Does an app send the right body, query and path values? | `api-grimoire check` |
| For which routes was no caller found? | `api-grimoire check` (a hint, not proof) |
| Are the specs themselves consistent? | `api-grimoire lint` |
| How do I get set up the first time? | `api-grimoire init` |

---

## 📦 Install

You need Python 3.9 or newer. The cleanest way is `pipx`, which gives the tool its own isolated environment and puts the command on your PATH:

```
pipx install api-grimoire
```

Or with `pip`, or run it once without installing:

```
pip install api-grimoire
uvx api-grimoire check
```

Check it works:

```
api-grimoire --version
```

Run it with no arguments and you get a welcome screen with the open spellbook and the first commands to try. Colour is used when your terminal supports it, and `NO_COLOR=1` turns it off.

If your shell says the command is not found, `pip` put it in a Scripts folder that is not on your PATH (common with the Microsoft Store Python). Use `pipx install api-grimoire` and then `pipx ensurepath`, or run it as `python -m api_grimoire`, which always works.

---

## 🔍 How to read the examples

Every example is split in two, so you always know what is yours to type and what the tool answers.

| Label | Meaning |
|---|---|
| **You type** | A command for your terminal. Copy it. |
| **You see** | What the tool prints back. Do not copy it. |

Inside a command, some words are fixed and some are yours:

| Written like this | What it means |
|---|---|
| `api-grimoire check` | Plain text is typed exactly as shown. |
| `<operationId>` | A placeholder. Replace it, brackets included, with your own value. |
| `[--html FILE]` | Square brackets mean optional. Leave them out, or type the part inside without the brackets. |
| `text\|json` | Pick one of the choices. |
| `FILE`, `REF`, `PATH` | Capital letters mean a value you choose: a file name, a git branch or tag, a folder. |

A worked example. In the README you will see:

```
api-grimoire impact <operationId>
```

You replace `<operationId>` with the id of a route from your own spec, for example `listBooks`:

```
api-grimoire impact listBooks
│            │      └── your value: the operationId of a route in your spec
│            └── the command to run
└── the program
```

So `listBooks` is only an example of a value. It is not a keyword of the tool.

---

## 🚀 Quick start

Three commands, from the folder that holds your specs and your apps.

**1. Create the config.** `init` looks for OpenAPI files and app folders, matches them by name, asks about the ones it cannot match, and writes `grimoire.yaml`.

You type:

```
api-grimoire init
```

You see:

```
This is what I found:
  storefront-app         server/openapi/storefront-app.v1.yaml
                         apps: storefront-release/src
  staff-api              server/openapi/staff-api.v1.yaml
                         apps: staffTablet/app

Write grimoire.yaml? [Y/n]
```

Press Enter to accept, or type n to stop.

**2. Check.** Reads your app code and compares every call with the specs.

You type:

```
api-grimoire check
```

You see:

```
Problems (3)
  web/src/orders.ts:17  wrong_surface  POST /api/v1/books is not in the 'storefront' spec, it belongs to: backoffice
  web/src/orders.ts:21  wrong_method   DELETE /api/v1/orders is not in the 'storefront' spec, this path only allows: GET, POST
  web/src/orders.ts:29  wrong_surface  removeBook() is not in the 'storefront' spec, it belongs to: backoffice

No caller found (2)
  This is not proof that a route is unused: an app outside the config, or a call listed as not checked, may use it.
  [storefront] GET /shelf (getShelf): no caller found
  [backoffice] GET /orders (listAllOrders): no caller found

Problems: 3. Could not check: 0. No caller found: 2.
```

How to read a problem line:

| Part | Example | Meaning |
|---|---|---|
| Place | `web/src/orders.ts:17` | The file and the line number of the call. |
| Kind | `wrong_surface` | What kind of problem it is. All kinds are listed in [What it reports](#-what-it-reports). |
| Message | `POST /api/v1/books is not in the 'storefront' spec, ...` | What is wrong and what to do. |

The last line is the summary. The exit code is 0 when there are no problems and 1 when there are.

**3. Look at the picture.** The same check, plus a page you can open in a browser.

You type:

```
api-grimoire check --html report.html
```

`report.html` is a file name you choose. Open it in a browser. Details are in [The HTML report](#-the-html-report).

---

## 🧠 Core ideas

| Word | Meaning |
|---|---|
| **Surface** | One slice of your API meant for one kind of app. Example: a customer surface, a staff surface, an admin surface. Each has its own OpenAPI file. |
| **Spec** | The OpenAPI file of a surface. Every route in it is an **operation**. |
| **Operation** | One method plus one path, usually with an operationId. Example: GET /books, listBooks. |
| **App** | The source folders of one client. Web, mobile, dashboard, anything. |
| **Call** | A place in app code that talks to the API, found by file and line. |

The rule it enforces is simple: **an app may only call operations from the surface it belongs to.**

```
        your repo                                   api-grimoire
 ┌──────────────────────┐
 │ openapi/*.yaml       │──── one spec per surface ──▶  read operations
 │ app source folders   │──── text scan, any language ▶  find calls
 └──────────────────────┘
                                                        match each call to
                                                        its own surface first,
                                                        then to the others
                                                              │
                              ┌───────────────────────────────┼─────────────────────┐
                              ▼                               ▼                     ▼
                      text report + exit code          report.html            impact lookup
```

---

## 🔧 Commands

Run `api-grimoire --help` for the short version of everything below. Every command has its own help too, for example `api-grimoire init --help`. Placeholders such as `<operationId>` and `FILE` are explained in [How to read the examples](#-how-to-read-the-examples).

### `init` 🧭

Finds your specs and apps and writes the config file.

```
api-grimoire init [PATH] [--output FILE] [--yes] [--force]
```

| Option | What it does |
|---|---|
| `PATH` | Folder to search. Default is the current folder. |
| `--output FILE` | Where to write the config. Default is `grimoire.yaml` inside PATH. |
| `--yes` | Ask nothing. Only matches it is sure of are used. |
| `--force` | Replace the config if it already exists. Without it, an existing file is never touched. |

How it decides:

1. It finds OpenAPI files: yaml, yml or json files with an `openapi` or `swagger` key and a `paths` section. Folders like `node_modules`, `.git`, `dist` and `build` are skipped.
2. It finds app folders by their project file: `package.json`, `pubspec.yaml`, `build.gradle`, `Package.swift`, `pyproject.toml` or `requirements.txt`. A folder that holds a spec is treated as the server and left out.
3. It matches an app to a surface by shared words in the names. `storefront-release` matches `storefront-app.v1.yaml` because both contain storefront. Words like api, app, release and v1 are ignored.
4. If one app fits two surfaces equally well, or no surface at all, it does not guess. It lists the leftover folders and asks you.
5. In each app it picks the source folders (`src`, `app`, `lib`, `features`, `modules`, `pages`, `screens`) that exist, and `packages/*/src` inside the app, where a shared API client often lives. If none exist, it uses the whole app folder.
6. It shows you the result and asks before writing.

The file it writes is plain YAML with comments. Open it and fix anything that looks wrong.

### `check` ✅

Finds every call that does not match the specs.

```
api-grimoire check [--config FILE] [--strict] [--html FILE] [--format text|json|sarif]
                   [--output FILE] [--changed [REF]] [--baseline FILE] [--update-baseline FILE]
                   [--history FILE] [--jobs N] [--cache] [--responses] [--stats]
```

| Option | What it does |
|---|---|
| `--config FILE` | Config to use. Default is `grimoire.yaml` in the current folder. |
| `--strict` | Also fail when a URL is built at runtime and cannot be checked. |
| `--html FILE` | Also write the graph and matrix page. |
| `--format` | `text` (default), `json` for scripts and agents, `sarif` for editors and code scanning. |
| `--output FILE` | Write the result to a file instead of the screen. |
| `--changed [REF]` | Only read files changed since a git ref (default `HEAD`). Fast enough for a pre-commit hook. If a spec changed, everything is read. Unused operations are not reported in this mode. |
| `--baseline FILE` | Hide the findings recorded in FILE, so only new ones fail. |
| `--update-baseline FILE` | Record today's findings in FILE and exit 0. |
| `--history FILE` | Add this run to a log, see `history` below. |
| `--jobs N` | Worker processes. Default is automatic: parallel from about 600 files. |
| `--cache` | Remember unchanged files between runs. The first run fills the cache, the runs after it are faster. The cache lives in your user cache folder, never in your project. |
| `--responses` | Also compare response fields the code reads with the spec. Experimental, off by default. |
| `--stats` | Print how many files were read, how many came from the cache, and the time. |

### `diff` 🔀

Compares the specs now with the specs at a git ref and names every call the change would break. See [What breaks if the spec changes](#-what-breaks-if-the-spec-changes).

```
api-grimoire diff --against <ref> [--config FILE] [--format text|json] [--strict]
```

| Part | What it is |
|---|---|
| `<ref>` | A git branch, tag or commit to compare with, for example `main`. |

### `lint` 🧹

Checks the specs themselves, across surfaces: duplicate operation ids, operations without an id, path parameters named differently for the same route, the same route described differently in two surfaces, and an operation id that means different routes in different surfaces.

```
api-grimoire lint [--config FILE] [--format text|json]
```

### `history` 📈

`check --history runs.jsonl` adds one line per run. `api-grimoire history runs.jsonl` then lists operations that had no callers in the last several runs, which is a better sign of a dead endpoint than one quiet day.

### `mcp` 🔌

Starts a small server on standard input and output, so an AI agent can call `check`, `impact`, `diff` and `lint` as tools. See [For AI agents](#-for-ai-agents).

### `impact` 💥

Shows every file and line that calls one operation. Use it before you change or remove a route.

Two ways to name the operation:

```
api-grimoire impact <operationId>
api-grimoire impact <METHOD> <path>
```

| Placeholder | What you put there | Example |
|---|---|---|
| `<operationId>` | The `operationId` of the route in your spec. | `listBooks` |
| `<METHOD> <path>` | The HTTP method and the route, separated by a space. No quotes needed. | `GET /books` |

Examples with real values:

```
api-grimoire impact listBooks
api-grimoire impact GET /books
```

Here `listBooks` and `/books` come from the example spec. Use names from your own spec. See [Impact check](#-impact-check).

### `snippet` 🧩

Prints a paste-ready block for your project setup.

```
api-grimoire snippet <name>
```

| `<name>` | What it prints |
|---|---|
| `pre-commit` | A block for `.pre-commit-config.yaml`. |
| `git-hook` | A plain git hook script. |
| `ai-rule` | Rules for your AI assistant, for `CLAUDE.md` or `AGENTS.md`. |

See [Run it automatically](#-run-it-automatically).

### Exit codes

| Code | Meaning |
|---|---|
| `0` | No problems |
| `1` | Problems found (`check` with problems, or `--strict` with unchecked URLs, `diff` with a breaking change that an app uses, `lint` with errors, or `init` when you answered no) |
| `2` | The config or a spec could not be read, or the command was used wrongly |

---

## 🗂 The config file

`grimoire.yaml` says which spec belongs to which apps. `init` writes it, and you can edit it by hand.

```yaml
surfaces:
  storefront:
    spec: openapi/storefront.yaml
    apps:
      - web/src
      - mobile/lib

  backoffice:
    spec: openapi/backoffice.yaml
    apps:
      - admin/src

ignore: [vendor]
```

| Key | Meaning |
|---|---|
| `surfaces` | Required. One entry per surface, with a name you choose. |
| `surfaces.NAME.spec` | Required. Path to the OpenAPI file, a list of files, or a folder of them. Yaml and json both work, and `$ref` links into other files are followed. |
| `surfaces.NAME.apps` | One or more folders whose code must only call this surface. Include the folder of your own API client. Leave `apps` out for a surface that is only named in `uses`. |
| `surfaces.NAME.uses` | Optional. Other surfaces these apps may call too, see below. |
| `surfaces.NAME.internal` | Optional. Paths the app answers itself, see below. |
| `surfaces.NAME.rules` | Optional. Business rules for this surface, see [Business rules](#-business-rules). |
| `wrappers` | Optional. Your own request helpers, see below. |
| `clients` | Optional. Names that hold your generated API client, for example `[api, shop]`. |
| `rules.deprecated` | Optional. `warn` (default), `error` or `off` for calls to deprecated operations. Write it as `off` in quotes, because YAML reads a bare off as false (both are accepted). |
| `responses` | Optional. `true` turns on the response field check for every run. |
| `jobs`, `cache` | Optional. Speed settings, see [Big projects](#-big-projects). |
| `ignore` | Optional. Extra folder or file names to skip, on top of the built-in list. |

**Your own request helpers.** Many apps send requests through a small function of their own. `api-grimoire` finds the common shape by itself: a function that takes a path and passes it to `fetch`, axios, `requests`, dio and the like. If yours is unusual, name it:

```yaml
wrappers:
  apiGet: GET                         always GET, path is the first argument
  send: {method_arg: 0, path_arg: 1}  send('DELETE', '/books/3')
```

**An app that also calls a shared API.** A public website API, for example, is often called by several apps. Give it a surface of its own and name it in `uses`:

```yaml
surfaces:
  storefront:
    spec: openapi/storefront.yaml
    apps: [web/src]
    uses: [public]
  public:
    spec: openapi/public.yaml
```

**Paths that never reach the server.** Some apps route their own names inside the app: a screen asks for `/shelf`, and a file in the app turns that into the real call. Name those paths in `internal`, and they are skipped and counted in the summary. `/shelf` covers `/shelf` and everything below it.

```yaml
  backoffice:
    spec: openapi/backoffice.yaml
    apps: [admin/src]
    internal: [/shelf, /session]
```

**Skip one call.** Put a comment on the same line, or on the line above:

```
// grimoire-ignore
fetch('/legacy/route')
```

**Paths are relative to the config file.** That means your specs and apps do not have to be in the same repo. If the server is next to your app repo, point at it with `..`:

```yaml
surfaces:
  customer:
    spec: ../server/openapi/customer.yaml
    apps: [src]
```

**Always skipped:** folders named `node_modules`, `generated`, `build`, `dist`, `test`, `tests`, `__tests__`, `.git`, `__pycache__` and `.dart_tool`, and test files like `*.test.ts`, `*.spec.ts`, `*_test.dart` and `test_*.py`.

**One base path is understood.** If the spec says `servers: - url: https://host/api/v1`, then both `/books` and `/api/v1/books` in your code match the operation `/books`.

---

## 🔎 What it reports

| Finding | Severity | Meaning | Usual fix |
|---|---|---|---|
| `unknown_route` | error | The call matches no route in any spec. A close route is suggested when there is one. | Typo, or the route was removed. Fix the call. |
| `wrong_surface` | error | The route exists, but only in another surface. The server would answer 403 or 404. | Use the right route or ask for one on this surface. |
| `wrong_method` | error | The path exists in the app's own spec, but not with that HTTP method. | Use a method the message lists. |
| `unknown_field` | error | The request body sends a field the spec does not have. A close name is suggested. | Fix the name or update the spec. |
| `missing_field` | error | The request body leaves out a required field. | Send it. |
| `readonly_field` | error | The request body sends a field the spec marks read-only. | Stop sending it. |
| `unknown_query_param` / `missing_query_param` | error | A query parameter is not in the spec, or a required one is missing. | Fix the call or the spec. |
| `param_type_mismatch` | error | A path value written in the code does not fit the type, like `/books/abc` for an integer id. | Fix the value. |
| `rule_violation` | error | The call breaks one of your own rules, see [Business rules](#-business-rules). | Remove the call or change the rule. |
| `deprecated_call` | warning | The call uses a deprecated operation. Set `rules.deprecated: error` to fail on it. | Move to the replacement. |
| `unknown_response_field` | warning | The code reads a response field the spec does not have (`--responses`). | Fix the read or the spec. |
| `dynamic_url` | warning | The URL, or a part of its path, is built at runtime, so it cannot be checked. | Not a failure unless you use `--strict`. |
| `unused_operation` | warning | No caller of this operation was found. This is not proof that it is unused. | Look for an app or a client folder missing from the config. Search the code and the server logs before you remove a route. |

Errors make `check` exit 1. Warnings are shown and never fail the run. Calls that cannot be checked are reported as such. The tool never guesses.

**The order of questions** for each call, first answer wins:

1. Is it in the app's own surface, or in one it `uses`? Fine, and the operation counts as used. Then the body, query, path values and your rules are checked.
2. Is the same method and path in another surface? `wrong_surface`.
3. Is the path in the app's own surface with a different method? `wrong_method`.
4. Otherwise `unknown_route`.

Body checks run when the body is an object in the call, like `axios.post('/books', { title, price })`, or a variable that is given one object and not changed after that. A body that is changed later, or built by a function, is left alone. One with a spread (`{ ...book }`) is never reported as missing fields.

---

## 🏛 Business rules

The spec says what exists. Your rules say what an app is allowed to use. They are plain config, checked on every run:

```yaml
surfaces:
  storefront:
    spec: openapi/storefront.yaml
    apps: [web/src]
    rules:
      methods: [GET, POST]          this app may never PUT, PATCH or DELETE
      forbid_tags: [admin, internal]  never call operations with these tags
      forbid_paths: ["/admin/*"]      never call paths that match
rules:
  deprecated: error                 calls to deprecated operations fail the build
```

Tags come from the spec, so the rule follows the spec when an operation is retagged. A broken rule is a `rule_violation` error with the file and line.

This covers rules about **who may call what**. It does not know your domain rules, like a refund being limited to 30 days. Those live in server logic and need tests there.

---

## 📊 The HTML report

`api-grimoire check --html report.html` writes one self-contained page. No internet, no libraries, you can email it.

| Part | What you see |
|---|---|
| **Graph** | Apps on the left, operations on the right, grouped by surface. Green lines are correct calls. Red lines go into red problem boxes. A dashed orange line is a call that could not be checked. Grey boxes are operations without a caller that was found. |
| **Matrix** | One row per operation, one column per app. A green cell shows how many calls that app makes to it. A red cell is a problem. A dash means the app belongs to a different surface. |
| **Details panel** | Click an operation, an app or a problem anywhere on the page. Both views highlight it and the yellow panel lists the files and lines. |

---

## 💥 Impact check

Before you rename, change or delete an API route, ask who uses it.

You type:

```
api-grimoire impact <operationId>
```

For example, with the operation id listBooks from the example spec:

```
api-grimoire impact listBooks
```

You see:

```
[storefront] GET /books (listBooks)
  Called from 2 places in 1 app(s):
  storefront_app
    storefront_app/src/catalog.ts:4
    storefront_app/src/catalog.ts:12
```

How to read it:

| Part | Example | Meaning |
|---|---|---|
| Header | `[storefront] GET /books (listBooks)` | The surface, the method and path, and the operation id. |
| Count | `Called from 2 places in 1 app(s)` | How many calls were found, and in how many apps. |
| App | `storefront_app` | The app folder that makes the calls. |
| Calls | `storefront_app/src/catalog.ts:4` | The file and line of each call. |

- The same operation id can exist in more than one surface. You get one block per surface.
- An operation without callers says `No caller found`. That is not proof that nothing uses it.
- When your app has its own client, you see both the request in the client and the screens that call it.
- Give a route instead of an id if you prefer: `api-grimoire impact GET /orders`.
- `--format json` gives the same answer as data.

---

## 🔀 What breaks if the spec changes

Run this before a spec change is merged.

You type:

```
api-grimoire diff --against <ref>
```

For example, to compare with the branch main:

```
api-grimoire diff --against main
```

It reads the specs as they were at the git ref you give (main here), compares them with the specs now, and lists every difference that can break a caller, with the exact files and lines that would be hit.

You see:

```
Breaking changes (2)
  [storefront] POST /books: body field 'isbn' is now required
    hits 1 call(s):
      web/src/catalog.ts:21
  [storefront] GET /books: the operation no longer exists
    hits 2 call(s):
      web/src/catalog.ts:4
      web/src/catalog.ts:12

Breaking: 2. Breaking and used by an app: 2. Other: 1.
```

What it detects: removed operations, a renamed operation id, a new required body field, a body field that was removed, a new required query or path parameter, a parameter that became required or changed type, a removed query parameter, a removed response field, and (as non-breaking) new and newly deprecated operations. It exits 1 when a breaking change is used by an app. `--strict` exits 1 for any breaking change.

It needs the project to be in a git repository, and the old specs to be in the same repository.

---

## 🧾 Machine output

`--format json` gives a stable shape for scripts and agents:

```json
{
  "tool": "api-grimoire",
  "summary": {"problems": 1, "warnings": 0, "could_not_check": 0, "unused_operations": 3},
  "findings": [
    {"kind": "unknown_route", "severity": "error", "file": "web/src/a.ts", "line": 1,
     "surface": "web", "app": "web/src", "message": "GET /api/v1/bookss is not in any spec",
     "hint": "did you mean GET /books?"}
  ]
}
```

`--format sarif` is SARIF 2.1.0, which editors and code-scanning dashboards read and show next to the code.

**Baselines** let you adopt the tool on a codebase that already has problems. Record today's findings once, then fail only on new ones. A finding is identified by its kind, file and message, not its line number, so moving code does not make an old finding look new.

You type, first to record and then on every later run:

```
api-grimoire check --update-baseline grimoire-baseline.json
api-grimoire check --baseline grimoire-baseline.json
```

`grimoire-baseline.json` is a file name you choose. Use the same name in both commands.

---

## 🏔 Big projects

| Measure | What it does |
|---|---|
| Parallel reading | From about 600 files the files are read by several worker processes. Set `--jobs N` or `jobs:` in the config to choose. |
| Cache | `--cache` (or `cache: true`) remembers the result for each file by its modified time and size, so a second run only reads files that changed. A new version of the tool starts with an empty cache. The cache is stored in your user cache folder (`API_GRIMOIRE_CACHE` overrides it) and nothing is ever written into your project. |
| Changed files only | `--changed` reads only what git says changed. It is the right mode for a pre-commit hook. |
| Skipped files | Files over 1.5 MB and minified files are skipped, and counted in `--stats`. |

---


## 🤖 Run it automatically

A check that people have to remember is a check that people skip. Put it where it runs by itself.

### Pre-commit hook

If you use the [pre-commit](https://pre-commit.com) framework, paste this into `.pre-commit-config.yaml`. It needs the tool on your PATH, so install it with `pipx install api-grimoire` first.

```yaml
repos:
  - repo: local
    hooks:
      - id: api-grimoire
        name: api-grimoire check
        entry: api-grimoire check
        language: system
        pass_filenames: false
        types_or: [ts, tsx, javascript, jsx, dart, kotlin, swift, python, yaml]
```

No framework? Print a plain git hook and save it as `.git/hooks/pre-commit`.

You type:

```
api-grimoire snippet git-hook
```

Either way a wrong call is stopped before it is committed.

### AI coding tools

This is where the check pays for itself. Tell your AI assistant to run it, and to look at the impact of a change before making one. One command adds the rule to your instruction file.

You type:

```
api-grimoire snippet ai-rule >> CLAUDE.md
```

`>>` adds the text to the end of `CLAUDE.md`. Use another file name if your tool reads a different file.

The same block works for `AGENTS.md`, `.cursor/rules` and `.github/copilot-instructions.md`. It says:

```
## API contract (api-grimoire)

Each app may only call routes from its own surface in the OpenAPI specs, with the bodies and parameters the spec lists.

- Never invent a route or a field. Use only what the app's spec lists.
- Before you say a task is done, run `api-grimoire check`. It must exit 0.
- If it reports an error (unknown_route, wrong_surface, wrong_method, unknown_field, missing_field and so on), fix the call in the app. Do not change the spec just to make the check pass, unless the task is to change the API.
- Before you rename, change or remove an API operation, run `api-grimoire impact <operationId>` and update every caller it lists. After editing a spec, run `api-grimoire diff --against main`.
- Never skip, delete, baseline or silence the check to get a green result.
```

Because the exit code is 0 or 1, an agent can read the result without any extra tooling.

---

## 🤖 For AI agents

Three ways to give an agent the tool, from lightest to richest:

| Way | How |
|---|---|
| Instruction file | `api-grimoire snippet ai-rule >> AGENTS.md` (or `CLAUDE.md`, `.cursor/rules`). The agent runs the command itself. |
| Skill | Copy `skills/api-grimoire` from this repository into `~/.claude/skills/` (or your project's `.claude/skills/`) for Claude Code. The skill tells the agent when to check and how to read the answer. |
| MCP server | `api-grimoire mcp` speaks the Model Context Protocol over standard input and output and offers the tools `check`, `impact`, `diff` and `lint`, each answering in JSON. |

To register the MCP server in a client that reads an `mcpServers` setting:

```json
{ "mcpServers": { "api-grimoire": { "command": "api-grimoire", "args": ["mcp"] } } }
```

Agents are best at writing code and worst at remembering every route. The tool gives them what they lack: a complete, repeatable answer from outside their context window. More in [docs/for-ai-agents.md](docs/for-ai-agents.md).

---

## 🧬 How it finds calls

It reads source files as text. There is no parser for each language, which is why one tool works for TypeScript, JavaScript, Dart, Kotlin, Swift, Java and Python alike. Patterns only spot where a call might be. What the call means is worked out by these steps:

1. **Comments are blanked out** by a pass that knows about strings, so a comment mark inside a URL is kept and a real comment never counts.
2. **Brackets are paired** in one pass with a stack, so the tool knows exactly where every function and block ends.
3. **Names are looked up by scope.** `url` or `body` means the nearest declaration around the call. If the variable is set twice or edited, the tool does not guess.
4. **Strings are evaluated.** A constant like `const BASE = '/api'`, a template string, string joining with `+`, a Python f-string, Dart and Kotlin `$name` interpolation, Swift `\(name)`, and URL wrappers like `Uri.parse(...)` are all worked out into a path. A part that cannot be known becomes a path parameter.
5. **Functions are followed** to the route they request, through other functions and other files of the same surface:

```
api.lendBook(id)  ──▶  act(id, 'lend')  ──▶  request({ method: 'POST', path: `/books/${id}/${action}` })
                                                          │
                                                          ▼
                                                 POST /books/{id}/lend
```

The route your own function requests always wins over its name. If your `listBooks()` asks for `/staff/books`, that is what is checked, even when the spec has another operation called listBooks.

| Pattern | Examples it understands |
|---|---|
| A verb call | `axios.get(BOOKS)`, `dio.post('/books', data: body)`, `requests.put(f'/books/{id}', json=body)`, `http.get(Uri.parse('$base/books'))` |
| fetch and request | `fetch('/books', { method: 'POST' })`, `axios.request({ url, method })`, `session.request('PATCH', '/x')`, `AF.request(url, method: .post)` |
| Sockets | `new WebSocket(url)` and `new EventSource(url)`, checked as a GET |
| Annotations | Retrofit style `@GET("books/{id}")` |
| A generated client call | `api.listBooks()`. Only names that are real operation ids count, and only on something that looks like an API client (a name containing api, client, sdk, service, http, backend, gateway, rpc or server). Set `clients:` to choose exactly. A method that your own file defines is never counted. |
| Your own functions | `apiGet('/books')`, `act(id, 'lend')`, `${bookPath(id)}/pages`. Found by their definition. An unusual request helper can be named in `wrappers:` |

Rules for paths:

- The result must start with a slash or http to count. So `cache.get('key')` is ignored.
- `/books/${id}` matches `/books/{bookId}`. A leading base URL variable is dropped.
- Host, query string and a trailing slash are removed before matching, and the query names are kept for the query check.

Files with these extensions are scanned: `.ts` `.tsx` `.js` `.jsx` `.mjs` `.dart` `.kt` `.swift` `.java` `.py`.

---

## 🧱 Limits

It does a lot with text, and a few things need a real language parser or a running program. These are the honest edges:

| Limit | What to know |
|---|---|
| Text, not types | It cannot know the type of a variable. A call through an object with an unusual name needs `clients:`, a helper with an unusual shape needs `wrappers:`. |
| Any verb call with a slash path counts | `thing.get('/something')` is treated as an API call even if it is really a map lookup. |
| Bodies it can see in full | A body that is edited after it is made, or returned by a function such as a validator, is not checked field by field. |
| No caller found is not proof | A route can be used by an app outside the config, by a call that could not be checked, or by a language feature the tool does not follow. |
| It never calls your server | It compares code with the spec. Whether the server keeps to the spec needs a test that sends real requests. |
| Response checks are heuristic | They only follow `const res = await call(...)` then `res.data.x` and a few similar forms, which is why they are off by default. |
| URLs from data | A constant or path builder imported from another file, or a URL from data, is reported as `dynamic_url`, not guessed. |
| Routes, shapes and your rules | It does not check status codes, auth, or domain rules such as how long a refund is allowed. |
| One base path | The first entry of `servers` is used. |
| `init` guesses by name | If your folders and specs share no words, it asks you. |

---

## 🩺 Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `Config file not found` | Run it from the folder that holds `grimoire.yaml`, pass `--config`, or create one with `api-grimoire init`. Exit code 2. |
| `spec file not found` or `app folder not found` | A path in the config is wrong. Paths are relative to the config file. Exit code 2. |
| `has no paths section` | That file is not an OpenAPI file, or it keeps its routes in another file. |
| The summary shows no calls at all | The finder did not recognise how your app calls the API. Check that the app folders in the config are right, then see How it finds calls. |
| `wrong_surface` with the hint matched by its name | The call goes to your own client, and the folder that defines it is not in the config. Add it to `apps`, for example `packages/client/src`. |
| Many `unknown_route` problems for names only your app knows | The app routes them itself. List them in `internal`. |
| A shared API is reported as another surface | Add that surface to `uses`. |
| Too many URLs that could not be checked | The app builds URLs at runtime. Not a failure unless you use `--strict`. |
| A problem that is not a real API call | Probably a lookup like `map.get('/key')`. Rename the key, add `// grimoire-ignore` above it, or add the folder to `ignore`. |
| A generated client call is not seen | The thing it is called on has an unusual name. Add it to `clients:` in the config. |
| `diff` says it could not read the specs at a ref | Pass a ref that exists and that holds the spec folder, for example `main` or `HEAD~1`. |
| Rules do nothing when written with `off` | YAML reads a bare off as false. Both forms are accepted for `rules.deprecated`. |
| `impact GET /books` reports a strange path like C:/Program Files/Git/books | Git Bash on Windows rewrites any argument that starts with a slash. Use the operation id instead (`api-grimoire impact listBooks`), set `MSYS_NO_PATHCONV=1`, or use PowerShell. |
| `init` found no apps | Your app folders have no project file. Write the config by hand, it is five lines. |
| `init` says the file already exists | It never overwrites silently. Add `--force`. |

---

## 🛠 Development

```
git clone https://github.com/Celestial317/api-grimoire
cd api-grimoire
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"
.venv/Scripts/python -m pytest
.venv/Scripts/ruff check src tests
```

Contributions are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) has the ground rules.

The code is small on purpose. One job per file:

| File | Job |
|---|---|
| `models.py` | The few data shapes everything shares |
| `config.py` | Reads and checks `grimoire.yaml` |
| `spec_reader.py` | OpenAPI files, with `$ref` links, into a list of operations |
| `source_text.py` | Comment masking, argument and object reading, string evaluation |
| `functions.py` | Where functions end, what is in scope, and which route each function requests |
| `call_finder.py` | Source text into a list of calls |
| `scanner.py` | Reads many files: parallel workers, cache, skipping |
| `checker.py` | Matches calls to operations and produces the findings |
| `suggest.py` | The did-you-mean route |
| `baseline.py` | Known findings that should not fail the run |
| `diff.py` | Spec changes and the calls they break |
| `lint.py` | Problems inside the specs |
| `history.py` | The run log and dead-endpoint report |
| `outputs.py` | JSON and SARIF |
| `mcp_server.py` | The MCP server |
| `impact.py` | Finds an operation and its callers |
| `report.py` | The text output |
| `html_report.py` | The graph and matrix page |
| `init_config.py` | Finds specs and apps and writes the config |
| `snippets.py` | The paste-ready blocks |
| `banner.py` | The open spellbook and title, drawn from one grid in red and yellow |
| `welcome.py` | The boxed welcome screen shown with no arguments |
| `cli.py` | The command line |

Tests use an invented bookshop API with deliberate mistakes in its apps, one of each kind.

## 📄 License

MIT
