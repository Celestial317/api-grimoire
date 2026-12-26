# When to use api-grimoire

## Good fits

| Situation | Command |
| --- | --- |
| Setting it up in a project for the first time | `api-grimoire init` |
| Before committing or merging client changes | `api-grimoire check` |
| Before changing or removing an API operation | `api-grimoire impact GET /books` |
| Reviewing code an AI assistant wrote | `api-grimoire check --strict` |
| Before merging a spec change | `api-grimoire diff --against main` |
| Checking the specs against each other | `api-grimoire lint` |
| Keeping a pre-commit hook fast on a big repo | `api-grimoire check --changed` |
| Adopting it on a codebase with old problems | `api-grimoire check --update-baseline b.json`, then `--baseline b.json` |
| Feeding results to a script or an editor | `--format json` or `--format sarif` |
| Looking for dead endpoints | read the `unused_operation` part of `check` as a hint, then confirm in the code and the server logs |
| Showing the team how apps map to the API | `api-grimoire check --html report.html` |
| Stopping bad calls reaching the repo | `api-grimoire snippet pre-commit` |

## Poor fits

- A single app with a single API and no surfaces: it still works, but the surface checks add nothing.
- Projects with no OpenAPI file. Write or generate one first.
- Code where nearly every call goes through a custom wrapper that builds URLs at runtime. Most calls will show as `dynamic_url`.
- Checking response data. It is experimental (`--responses`). Request bodies, queries and path values are checked.
- Domain rules, like a limit on refunds. Those belong in server logic and its tests.

## How to roll it out

1. Run `api-grimoire init` and answer the questions. It writes `grimoire.yaml`.
2. Run `api-grimoire check`. Read the first report with a skeptical eye: confirm a few findings by hand.
3. Fix real problems. For a call the scanner misreads, add `// grimoire-ignore` above it. For old problems you will fix later, record a baseline.
4. Add the pre-commit hook with `api-grimoire snippet pre-commit`.
5. Add the AI rule with `api-grimoire snippet ai-rule` to `CLAUDE.md`, `AGENTS.md` or your assistant's rules file.
6. Add rules that fit your product (`methods`, `forbid_tags`, `forbid_paths`) to the config.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Clean |
| 1 | Problems found (or `--strict` with unchecked URLs, or `diff` with a breaking change an app uses) |
| 2 | Config or usage error |
