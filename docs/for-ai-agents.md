# Using api-grimoire from an AI agent

This page is written for agents and for people configuring them.

## When to run it

Run `api-grimoire check` whenever you:

- add, rename or remove an API call in client code;
- change an OpenAPI file;
- are asked whether an endpoint is safe to change.

Run `api-grimoire impact METHOD /path` or `api-grimoire impact operationId` before changing an operation, to see which apps call it. Run `api-grimoire diff --against main` after editing a spec, to see which calls the edit would break.

## Rules

1. Never invent a route or a field. Open the app's surface spec and use only operations and fields listed there.
2. After editing client code, run `api-grimoire check` and fix every error it reports.
3. A `wrong_surface` finding means the app is calling an operation it should not use. Remove or replace the call; do not edit the config to hide it.
4. A `dynamic_url` finding means the tool could not check that call. Check it by hand against the spec. An `unused_operation` finding means no caller was found. It is not proof, so never delete a route because of it.
5. Do not edit `grimoire.yaml`, add `grimoire-ignore` comments or record a baseline to make a finding disappear unless the user asked for it.
6. Report the result in plain words: how many problems, which files.

## Three ways to use it

| Way | Setup | Best for |
|---|---|---|
| Shell command | `api-grimoire snippet ai-rule >> AGENTS.md` | Any agent that can run commands (Codex, Cursor, Copilot agents, Claude Code) |
| Skill | Copy `skills/api-grimoire` to `~/.claude/skills/` or `.claude/skills/` | Claude Code |
| MCP server | `api-grimoire mcp`, registered as shown below | Agents that cannot run a shell, or that want structured answers |

MCP registration (the setting name differs by client, the command is the same):

```json
{ "mcpServers": { "api-grimoire": { "command": "api-grimoire", "args": ["mcp"] } } }
```

Tools offered: `check`, `impact` (argument `query`), `diff` (argument `against`) and `lint`. Each takes an optional `config` path and answers in JSON.

## Reading the JSON

`api-grimoire check --format json` gives `summary` and a `findings` list. Each finding has `kind`, `severity` (`error` or `warning`), `message`, `file`, `line`, `surface`, `app` and `hint`. A `hint` is a concrete correction such as `did you mean GET /books?`. Only `error` findings make the exit code 1.

## Commands an agent can rely on

| Command | Use |
|---|---|
| `api-grimoire check` | Verify all calls, exit code 1 if there are errors |
| `api-grimoire check --changed` | Same, only for files changed since HEAD (fast) |
| `api-grimoire check --strict` | Also fail on calls it could not check |
| `api-grimoire impact GET /books` | Which files call this operation |
| `api-grimoire diff --against main` | Which calls a spec change would break |
| `api-grimoire lint` | Problems inside the specs |

On Windows Git Bash, a path argument starting with `/` can be rewritten by the shell. Use PowerShell or cmd, or pass the operation id instead.

## Running without installing

With uv installed: `uvx api-grimoire check`. This downloads and runs the latest release in a temporary environment.

## Limits agents should know

The tool finds calls by reading text. It does not know variable types, so a call through an oddly named client may be missed; the config keys `clients` and `wrappers` fix that. List the folder of the app's own API client in `apps`, so its functions can be followed. A clean result means no call it could see breaks the spec, not that every call in the app is correct.
