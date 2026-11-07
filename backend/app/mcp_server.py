"""Small stdio JSON-RPC bridge exposing Forge's allowlisted tools.

The bridge keeps the protocol boundary separate from tool policy. It does not
grant new permissions: all calls still pass through ``app.tools``.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any

from app.tools import ToolApprovalRequired, ToolCallRequest, call_tool, tool_catalog, tool_input_schema, TOOL_INDEX


def _error(request_id: object, code: int, message: str) -> dict[str, object]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


async def _handle_rpc(message: dict[str, Any]) -> dict[str, object] | None:
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return _error(None, -32600, "Invalid request")
    request_id = message.get("id")
    method = message.get("method")
    if "id" not in message:
        return None
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return _error(request_id, -32602, "Invalid parameters")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "forge-local-tools", "version": "0.1.0"},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    if method == "tools/list":
        tools = []
        for definition in tool_catalog():
            tools.append({
                "name": definition["name"],
                "description": definition["description"],
                "inputSchema": tool_input_schema(definition["name"]),
                "annotations": {"readOnlyHint": definition["permission"] == "read",
                                "destructiveHint": definition["permission"] != "read",
                                "openWorldHint": definition["name"] in {"github.read", "database.read"}},
            })
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": tools}}
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return _error(request_id, -32602, "Invalid tools/call parameters")
        arguments = dict(arguments)
        approved = arguments.pop("approved", False)
        if type(approved) is not bool:
            return _error(request_id, -32602, "Approval must be a boolean supplied by the host")
        definition = TOOL_INDEX.get(name)
        if definition is None:
            return _error(request_id, -32602, "Unknown tool")
        # Untrusted tool arguments cannot enable mutations in the default server.
        if definition.requires_approval and os.getenv("FORGE_MCP_ALLOW_MUTATIONS") != "1":
            return _error(request_id, -32001, "Mutations are disabled by the server; human approval is required")
        schema = tool_input_schema(name)
        if set(arguments) - set(schema.get("properties", {})):
            return _error(request_id, -32602, "Unknown tool arguments")
        try:
            result = await call_tool(ToolCallRequest(name=name, payload=arguments, approved=approved))
        except ToolApprovalRequired as error:
            return _error(request_id, -32001, str(error))
        except (ValueError, TypeError):
            return _error(request_id, -32602, "Invalid tool arguments")
        except Exception:
            return {"jsonrpc": "2.0", "id": request_id, "result": {
                "content": [{"type": "text", "text": "Tool unavailable or execution failed"}], "isError": True}}
        tool_result = result.get("result", {})
        source_error = (name == "database.read" and tool_result.get("ok") is not True) or (
            name in {"documents.read", "github.read"} and tool_result.get("status") != "configured")
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}], "isError": source_error},
        }
    return _error(request_id, -32601, "Method not found")


async def handle_rpc(message: dict[str, Any]) -> dict[str, object] | None:
    if not isinstance(message, dict) or message.get('method') != 'tools/call':
        return await _handle_rpc(message)
    from app.audit import record_audit_event
    from app.observability import trace_run
    params = message.get('params')
    name = params.get('name') if isinstance(params, dict) else None
    with trace_run('tool', tool_name=name) as state:
        result = await _handle_rpc(message)
        code = (result or {}).get('error', {}).get('code')
        failed = bool((result or {}).get('result', {}).get('isError'))
        status = 'denied' if code == -32001 else 'failed' if code is not None or failed else 'completed'
        state['status'] = status
        record_audit_event('mcp.tool_call', status, metadata={'tool': name if isinstance(name, str) and name in TOOL_INDEX else 'unknown'})
        return result


async def serve_stdio() -> None:
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            response = await handle_rpc(json.loads(line))
        except (ValueError, TypeError):
            response = _error(None, -32700, "Parse error")
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    asyncio.run(serve_stdio())
