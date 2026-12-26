---
name: api-grimoire
description: Check that client apps only call API routes, bodies and parameters that their own OpenAPI spec allows, find which app files call a given operation, and see which calls a spec change would break. Use when adding, changing or removing API calls in client code, when editing an OpenAPI file, or before renaming or deleting an endpoint.
---

# api-grimoire

A deterministic checker. It reads OpenAPI files and scans app source for API calls. No LLM, no network, same answer every run.

## Setup

Check for `grimoire.yaml` in the repo root.

- Missing: run `api-grimoire init` (install with `pip install api-grimoire`, or use `uvx api-grimoire`). Ask the user before writing a config.
- Present: use it as is.

## After changing client code

1. Run `api-grimoire check` (add `--changed` on a big repo, `--format json` if you want to parse it).
2. Fix every error:
   - `unknown_route`: the route is not in any spec. Use the `hint` if there is one, or find the right operation in the app's spec.
   - `wrong_surface`: the app is calling an operation from another surface. Replace the call.
   - `wrong_method`: the path exists but not with that method. Fix the method.
   - `unknown_field`, `missing_field`, `readonly_field`: fix the request body to match the spec.
   - `unknown_query_param`, `missing_query_param`, `param_type_mismatch`: fix the query or the path value.
   - `rule_violation`: the call breaks a rule in the config. Remove the call.
3. Warnings (`dynamic_url`, `deprecated_call`, `unused_operation`) do not fail the run. `dynamic_url` means the call could not be checked: verify it by hand against the spec. `unused_operation` means no caller was found. It is not proof: never delete a route because of it.
4. Re-run until it exits with code 0.

## Before changing an API operation

- `api-grimoire impact GET /path` or `api-grimoire impact operationId` lists every file that calls it. Update or warn about each caller.
- After editing a spec, `api-grimoire diff --against main` lists breaking changes and the calls they hit.

## Rules

- Never invent routes or fields. Use only what the app's spec lists.
- Do not edit `grimoire.yaml`, add `grimoire-ignore` comments or record a baseline to silence a finding unless the user asks.
- On Windows Git Bash, paths starting with `/` get rewritten by the shell. Use PowerShell or the operation id.
- A clean result covers only calls the scanner can see. A call through an unusual client name needs `clients:` in the config, an unusual request helper needs `wrappers:`, and the folder of the app's own API client must be listed in `apps`.
- If the app answers some paths itself, they belong in `internal`. If it may call a second spec, that surface belongs in `uses`. Suggest this to the user, do not add it on your own.
- If the agent can use MCP tools, `api-grimoire mcp` offers check, impact, diff and lint as tools.
