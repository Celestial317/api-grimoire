"""A small MCP server, so agents can call api-grimoire as tools instead of running a shell command.

It speaks JSON-RPC over standard input and output, one JSON message per line,
and has no dependencies. Start it with: api-grimoire mcp
"""

import json
import sys
from typing import Callable, List, Optional

from . import __version__
from .config import DEFAULT_CONFIG_NAME, ConfigError, load_config
from .diff import changes_to_dict, diff_operations, load_specs_at
from .impact import find_operations
from .lint import lint_specs
from .outputs import check_to_json, impact_to_json
from .runner import collect, run

PROTOCOL_VERSION = "2024-11-05"

CONFIG_PROPERTY = {"type": "string", "description": f"Path to the config file (default {DEFAULT_CONFIG_NAME})"}

TOOLS: List[dict] = [
    {
        "name": "check",
        "description": "Check that every API call in the apps matches the OpenAPI spec of its own surface. Returns findings as JSON.",
        "inputSchema": {"type": "object", "properties": {"config": CONFIG_PROPERTY}},
    },
    {
        "name": "impact",
        "description": "List the files and lines that call an operation. Query is an operationId or 'METHOD /path'.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "config": CONFIG_PROPERTY},
            "required": ["query"],
        },
    },
    {
        "name": "diff",
        "description": "Compare the specs now with the specs at a git ref and list breaking changes with the calls they hit.",
        "inputSchema": {
            "type": "object",
            "properties": {"against": {"type": "string", "description": "git ref, for example main"}, "config": CONFIG_PROPERTY},
            "required": ["against"],
        },
    },
    {
        "name": "lint",
        "description": "Check the OpenAPI specs themselves for duplicate ids, drift between surfaces and similar problems.",
        "inputSchema": {"type": "object", "properties": {"config": CONFIG_PROPERTY}},
    },
]


def run_tool(name: str, arguments: dict) -> str:
    config = load_config(arguments.get("config") or DEFAULT_CONFIG_NAME)

    if name == "check":
        _, result = run(config)
        return check_to_json(result)
    if name == "impact":
        operations, result = run(config)
        query = str(arguments["query"])
        return impact_to_json(query, find_operations(operations, query), result)
    if name == "diff":
        operations, calls, _stats, _partial = collect(config)
        old = load_specs_at(config, str(arguments["against"]))
        return json.dumps({"changes": changes_to_dict(diff_operations(old, operations, calls, config.uses, config.internal))}, indent=2)
    if name == "lint":
        operations, _calls, _stats, _partial = collect(config)
        return json.dumps({"issues": lint_specs(operations)}, indent=2)
    raise ValueError(f"unknown tool: {name}")


def handle(message: dict) -> Optional[dict]:
    method = message.get("method")
    identifier = message.get("id")

    if method == "initialize":
        return reply(identifier, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "api-grimoire", "version": __version__},
        })
    if method == "ping":
        return reply(identifier, {})
    if method == "tools/list":
        return reply(identifier, {"tools": TOOLS})
    if method == "tools/call":
        params = message.get("params", {})
        try:
            text = run_tool(params.get("name", ""), params.get("arguments", {}) or {})
            return reply(identifier, {"content": [{"type": "text", "text": text}]})
        except (ConfigError, ValueError, KeyError) as error:
            return reply(identifier, {"content": [{"type": "text", "text": f"Error: {error}"}], "isError": True})
    if identifier is None:
        return None
    return {"jsonrpc": "2.0", "id": identifier, "error": {"code": -32601, "message": f"method not found: {method}"}}


def reply(identifier, result: dict) -> Optional[dict]:
    if identifier is None:
        return None
    return {"jsonrpc": "2.0", "id": identifier, "result": result}


def serve(read_line: Callable[[], str] = sys.stdin.readline, write: Callable[[str], None] = None) -> None:
    write = write or (lambda text: (sys.stdout.write(text + "\n"), sys.stdout.flush()))
    while True:
        try:
            line = read_line()
        except KeyboardInterrupt:
            return
        if not line:
            return
        line = line.strip()
        if not line:
            continue
        try:
            response = handle(json.loads(line))
        except ValueError:
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        if response is not None:
            write(json.dumps(response))


def main() -> int:
    serve()
    return 0
