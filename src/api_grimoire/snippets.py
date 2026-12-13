SNIPPETS = {
    "pre-commit": """\
# Add to .pre-commit-config.yaml
# Needs the tool on your PATH first: pipx install api-grimoire
repos:
  - repo: local
    hooks:
      - id: api-grimoire
        name: api-grimoire check
        entry: api-grimoire check
        language: system
        pass_filenames: false
        types_or: [ts, tsx, javascript, jsx, dart, kotlin, swift, python, yaml]
""",
    "git-hook": """\
#!/bin/sh
# Save as .git/hooks/pre-commit and make it executable (chmod +x).
# This is for projects that do not use the pre-commit framework.
api-grimoire check || exit 1
""",
    "ai-rule": """\
## API contract (api-grimoire)

Each app may only call routes from its own surface in the OpenAPI specs.

- Before you say a task is done, run `api-grimoire check`. It must exit 0.
- If it reports wrong_surface, unknown_route or wrong_method, fix the call in the app. Do not change the spec just to make the check pass, unless the task is to change the API.
- Before you rename, change or remove an API operation, run `api-grimoire impact <operationId>` and update every caller it lists.
- Never skip, delete or silence the check to get a green result.
""",
}
