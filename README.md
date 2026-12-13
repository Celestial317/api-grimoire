<p>
  <img src="https://raw.githubusercontent.com/Celestial317/api-grimoire/main/assets/grimoireBook.gif" alt="Pixel art open spellbook with sparkles" width="170">
  <img src="https://raw.githubusercontent.com/Celestial317/api-grimoire/main/assets/grimoireTitle.png" alt="API-GRIMOIRE" width="560">
</p>

**Your apps and your API agree on paper. This checks that they agree in code.**

`api-grimoire` reads your OpenAPI files and your apps' source code, and tells you every place an app calls a route it should not: a route that does not exist, a route that belongs to a different surface, or a route with the wrong HTTP method. It works with any server (Go, Django, FastAPI, Flask, Express, anything that has an OpenAPI file) and any app language.

It is a small, fast, plain-text tool. No server to run, no account, no network calls.

---

## 📜 Contents

- [Why it exists](#-why-it-exists)
- [Install](#-install)
- [Quick start](#-quick-start)
- [Core ideas](#-core-ideas)
- [Commands](#-commands)
- [The config file](#-the-config-file)
- [What it reports](#-what-it-reports)
- [The HTML report](#-the-html-report)
- [Impact check](#-impact-check)
- [Run it automatically](#-run-it-automatically)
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
| Which routes does no app use any more? | `api-grimoire check` (see the unused list) |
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

**Trying the TestPyPI build?** TestPyPI does not carry PyYAML, so pip needs the real index as a fallback:

```
pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ api-grimoire
```

---

## 🚀 Quick start

Three commands, from the folder that holds your specs and your apps.

**1. Create the config.** `init` looks for OpenAPI files and app folders, matches them by name, asks about the ones it cannot match, and writes `grimoire.yaml`.

```
api-grimoire init
```

```
This is what I found:
  storefront-app         server/openapi/storefront-app.v1.yaml
                         apps: storefront-release/src
  staff-api              server/openapi/staff-api.v1.yaml
                         apps: staffTablet/app

Write grimoire.yaml? [Y/n]
```

**2. Check.**

```
api-grimoire check
```

```
Problems (3)
  web/src/orders.ts:17  wrong_surface  POST /api/v1/books is not in the 'storefront' spec, it belongs to: backoffice
  web/src/orders.ts:21  wrong_method   DELETE /api/v1/orders is not in the 'storefront' spec, this path only allows: GET, POST
  web/src/orders.ts:29  wrong_surface  removeBook() is not in the 'storefront' spec, it belongs to: backoffice

Not called by any app (2)
  [storefront] GET /shelf (getShelf) is not called by any app
  [backoffice] GET /orders (listAllOrders) is not called by any app

Problems: 3. Could not check: 0. Not called by any app: 2.
```

**3. Look at the picture.**

```
api-grimoire check --html report.html
```

Open `report.html` in a browser. Details are in [The HTML report](#-the-html-report).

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

Run `api-grimoire --help` for the short version of everything below. Every command has its own help too, for example `api-grimoire init --help`.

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
5. In each app it picks the source folders (`src`, `app`, `lib`, `features`, `modules`, `pages`, `screens`) that exist. If none exist, it uses the whole app folder.
6. It shows you the result and asks before writing.

The file it writes is plain YAML with comments. Open it and fix anything that looks wrong.

### `check` ✅

Finds every call that does not match the specs.

```
api-grimoire check [--config FILE] [--strict] [--html FILE]
```

| Option | What it does |
|---|---|
| `--config FILE` | Config to use. Default is `grimoire.yaml` in the current folder. |
| `--strict` | Also fail when a URL is built at runtime and cannot be checked. |
| `--html FILE` | Also write the graph and matrix page. |

### `impact` 💥

Shows every file and line that calls one operation. Use it before you change or remove a route.

```
api-grimoire impact listBooks
api-grimoire impact GET /books
```

You can give an operation id or a method and a path. No quotes needed. See [Impact check](#-impact-check).

### `snippet` 🧩

Prints a paste-ready block for your project setup.

```
api-grimoire snippet pre-commit
api-grimoire snippet git-hook
api-grimoire snippet ai-rule
```

See [Run it automatically](#-run-it-automatically).

### Exit codes

| Code | Meaning |
|---|---|
| `0` | No problems |
| `1` | Problems found (`check` with problems, or `--strict` with unchecked URLs, or `init` when you answered no) |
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
| `surfaces.NAME.spec` | Required. Path to the OpenAPI file. Yaml and json both work. |
| `surfaces.NAME.apps` | Required. One or more folders whose code must only call this surface. |
| `ignore` | Optional. Extra folder or file names to skip, on top of the built-in list. |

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

| Finding | Meaning | Usual fix |
|---|---|---|
| `unknown_route` | The call matches no route in any spec. | Typo, or the route was removed. Fix the call. |
| `wrong_surface` | The route exists, but only in another surface. The server would answer 403 or 404. | The app is using a route meant for another kind of app. Use the right route or ask for one on this surface. |
| `wrong_method` | The path exists in the app's own spec, but not with that HTTP method. | Use the method the spec lists. The message tells you which ones are allowed. |
| `dynamic_url` | The URL is built at runtime, so it cannot be checked. | Not a failure by default. Use `--strict` if you want it to fail. |
| `unused_operation` | A spec operation that no app calls. | Candidate for removal, or an app that is missing from the config. |

Calls that cannot be checked are reported as such. The tool never guesses.

**The order of questions** for each call, first answer wins:

1. Is it in the app's own surface? Fine, and the operation counts as used.
2. Is the same method and path in another surface? `wrong_surface`.
3. Is the path in the app's own surface with a different method? `wrong_method`.
4. Otherwise `unknown_route`.

---

## 📊 The HTML report

`api-grimoire check --html report.html` writes one self-contained page. No internet, no libraries, you can email it.

| Part | What you see |
|---|---|
| **Graph** | Apps on the left, operations on the right, grouped by surface. Green lines are correct calls. Red lines go into red problem boxes. A dashed orange line is a call that could not be checked. Grey boxes are operations no app calls. |
| **Matrix** | One row per operation, one column per app. A green cell shows how many calls that app makes to it. A red cell is a problem. A dash means the app belongs to a different surface. |
| **Details panel** | Click an operation, an app or a problem anywhere on the page. Both views highlight it and the yellow panel lists the files and lines. |

---

## 💥 Impact check

Before you rename, change or delete an API route, ask who uses it:

```
api-grimoire impact listBooks
```

```
[storefront] GET /books (listBooks)
  Called from 2 places in 1 app(s):
  storefront_app
    storefront_app/src/catalog.ts:4
    storefront_app/src/catalog.ts:12
```

- The same operation id can exist in more than one surface. You get one block per surface.
- An operation with no callers says so: changing it breaks nothing the tool can see.
- Give a route instead of an id if you prefer: `api-grimoire impact GET /orders`.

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

No framework? Print a plain git hook and save it as `.git/hooks/pre-commit`:

```
api-grimoire snippet git-hook
```

Either way a wrong call is stopped before it is committed.

### AI coding tools

This is where the check pays for itself. Tell your AI assistant to run it, and to look at the impact of a change before making one. One command adds the rule to your instruction file:

```
api-grimoire snippet ai-rule >> CLAUDE.md
```

The same block works for `AGENTS.md`, `.cursor/rules` and `.github/copilot-instructions.md`. It says:

```
## API contract (api-grimoire)

Each app may only call routes from its own surface in the OpenAPI specs.

- Before you say a task is done, run `api-grimoire check`. It must exit 0.
- If it reports wrong_surface, unknown_route or wrong_method, fix the call in the app. Do not change the spec just to make the check pass, unless the task is to change the API.
- Before you rename, change or remove an API operation, run `api-grimoire impact <operationId>` and update every caller it lists.
- Never skip, delete or silence the check to get a green result.
```

Because the exit code is 0 or 1, an agent can read the result without any extra tooling.

---

## 🧬 How it finds calls

It reads source files as plain text with a few careful patterns. There is no parser, which is why one tool works for TypeScript, JavaScript, Dart, Kotlin, Swift, Java and Python alike.

| Pattern | Examples it understands |
|---|---|
| A verb call with a path string | `axios.get('/books')`, `dio.post('/books', data: body)`, `requests.put('/books/1', json=body)` |
| fetch | `fetch('/books')`, and the `method:` option next to it |
| A generated client call | `api.listBooks()`. Only names that are real operation ids in your specs count. |

Rules for paths:

- The string must start with a slash or with http to count. So `cache.get('key')` is ignored.
- Parts like `${id}` or `$id` become path parameters, so `/books/${id}` matches `/books/{bookId}`.
- A leading variable such as `${baseUrl}/books` is dropped.
- A string joined to a variable, like `'/books/' + id`, is read as `/books/{param}`.
- Host, query string and a trailing slash are removed before matching.
- Lines that start as comments are ignored.

Files with these extensions are scanned: `.ts` `.tsx` `.js` `.jsx` `.mjs` `.dart` `.kt` `.swift` `.java` `.py`.

---

## 🧱 Limits

It is version 0.1, and it is honest about what it does not do.

| Limit | What to know |
|---|---|
| It reads text, not code | A path stored in a variable is not followed. Only `fetch(variable)` is recognised and reported as a URL that cannot be checked. Other calls with a variable are simply not seen. |
| Any verb call with a slash path counts | `thing.get('/something')` is treated as an API call even if it is really a map lookup. |
| Wrapper functions are invisible | A call like `request('/books')` through your own helper is not seen unless it is a plain verb call or an operation id. |
| Routes and methods only | It does not check request fields, response shapes, auth or status codes. |
| Specs are read from one file | References to other files are not followed. Only the `paths` section is used. |
| One base path | The first entry of `servers` is used. |
| `init` guesses by name | If your folders and specs share no words, it asks you. It stops at the first project file it meets, so a repo that holds many apps inside one root project needs a hand-edited config. |

---

## 🩺 Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `Config file not found` | Run it from the folder that holds `grimoire.yaml`, pass `--config`, or create one with `api-grimoire init`. Exit code 2. |
| `spec file not found` or `app folder not found` | A path in the config is wrong. Paths are relative to the config file. Exit code 2. |
| `has no paths section` | That file is not an OpenAPI file, or it keeps its routes in another file. |
| The summary shows no calls at all | The finder did not recognise how your app calls the API. Check that the app folders in the config are right, then see How it finds calls. |
| Too many URLs that could not be checked | The app builds URLs at runtime. Not a failure unless you use `--strict`. |
| A problem that is not a real API call | Probably a lookup like `map.get('/key')`. Rename the key, or add the folder to `ignore`. |
| `impact GET /books` reports a strange path like C:/Program Files/Git/books | Git Bash on Windows rewrites any argument that starts with a slash. Use the operation id instead (`api-grimoire impact listBooks`), set `MSYS_NO_PATHCONV=1`, or use PowerShell. |
| `init` found no apps | Your app folders have no project file. Write the config by hand, it is five lines. |
| `init` says the file already exists | It never overwrites silently. Add `--force`. |

---

## 🛠 Development

```
git clone https://github.com/Celestial317/api-grimoire
cd api-grimoire
python -m venv .venv
.venv/Scripts/pip install -e . pytest
.venv/Scripts/python -m pytest
```

The code is small on purpose. One job per file:

| File | Job |
|---|---|
| `models.py` | The few data shapes everything shares |
| `config.py` | Reads and checks `grimoire.yaml` |
| `spec_reader.py` | OpenAPI file into a list of operations |
| `call_finder.py` | Source files into a list of calls |
| `checker.py` | Matches calls to operations and produces the findings |
| `impact.py` | Finds an operation and its callers |
| `report.py` | The text output |
| `html_report.py` | The graph and matrix page |
| `init_config.py` | Finds specs and apps and writes the config |
| `snippets.py` | The paste-ready blocks |
| `banner.py` | The pixel spellbook, drawn from one grid |
| `cli.py` | The command line |

Tests use an invented bookshop API with deliberate mistakes in its apps, one of each kind.

## 📄 License

MIT
