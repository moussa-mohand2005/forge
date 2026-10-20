"""Official MCP SDK client for Forge's fixed local server, not arbitrary commands.

Discovery and schema validation happen before execution. The default host never
enables mutation; a separate trusted caller must explicitly supply approval.
"""
from __future__ import annotations

import os
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from app.observability import current_trace_id, current_span_id, trace_event


class ForgeMCPClient:
    def __init__(self, session: ClientSession):
        self.session = session
        self.tools = {}

    async def discover(self):
        result = await self.session.list_tools()
        self.tools = {tool.name: tool for tool in result.tools}
        return result.tools

    async def call(self, name: str, arguments: dict, *, human_approved: bool = False):
        if not self.tools:
            await self.discover()
        tool = self.tools.get(name)
        if tool is None:
            raise ValueError("Unknown MCP tool")
        arguments = dict(arguments)
        # A value in model-supplied arguments is never a host approval.
        arguments.pop("approved", None)
        if not tool.annotations or not tool.annotations.readOnlyHint:
            if human_approved is not True:
                trace_event('approval', 'denied', tool_name=name, approved=False)
                raise PermissionError("Human approval is required")
            arguments["approved"] = True
        if list(Draft202012Validator(tool.inputSchema).iter_errors(arguments)):
            raise ValueError("Invalid MCP tool arguments")
        return await self.session.call_tool(name, arguments)


@asynccontextmanager
async def local_mcp_client(*, allow_mutations: bool = False):
    backend = Path(__file__).resolve().parents[1]
    environment = {**os.environ, "PYTHONPATH": str(backend),
                   "FORGE_MCP_ALLOW_MUTATIONS": "1" if allow_mutations is True else "0"}
    if current_trace_id(): environment['FORGE_TRACE_ID'] = current_trace_id()
    if current_span_id(): environment['FORGE_PARENT_SPAN_ID'] = current_span_id()
    parameters = StdioServerParameters(command=sys.executable, args=["-m", "app.mcp_server"],
                                       env=environment, cwd=str(backend))
    async with stdio_client(parameters) as (read, write):
        async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=30)) as session:
            await session.initialize()
            yield ForgeMCPClient(session)
