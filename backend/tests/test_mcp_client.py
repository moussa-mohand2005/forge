"""The official SDK must discover schemas and call the real stdio subprocess."""
import asyncio
import os
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError
from app.mcp_client import local_mcp_client


def test_official_mcp_client_discovery_read_approval_and_errors(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text("# Guide\nSafe project documentation.", encoding="utf-8")
    backend = Path(__file__).resolve().parents[1]
    environment = {**os.environ, "PYTHONPATH": str(backend), "FORGE_WORKSPACE_ROOT": str(tmp_path),
                   "FORGE_DOCUMENTS_ROOT": str(tmp_path / "docs"),
                   "FORGE_MCP_ALLOW_MUTATIONS": "0"}

    async def exercise():
        parameters = StdioServerParameters(command=sys.executable, args=["-m", "app.mcp_server"], env=environment, cwd=str(backend))
        async with stdio_client(parameters) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=20)) as session:
                initialized = await session.initialize()
                assert initialized.serverInfo.name == "forge-local-tools"
                catalog = await session.list_tools()
                docs = next(tool for tool in catalog.tools if tool.name == "documents.read")
                assert docs.inputSchema["properties"]["path"]
                result = await session.call_tool("documents.read", {"path": "guide.md"})
                assert not result.isError
                assert "Safe project documentation" in result.content[0].text
                with pytest.raises(McpError):
                    await session.call_tool("file.edit", {"approved": True})
                with pytest.raises(McpError):
                    await session.call_tool("does.not.exist", {})
                with pytest.raises(McpError) as failure:
                    await session.call_tool("documents.read", {"path": "../private-secret"})
                assert "private-secret" not in str(failure.value)
    asyncio.run(exercise())


def test_local_host_approval_cannot_be_supplied_in_tool_arguments(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGE_WORKSPACE_ROOT", str(tmp_path))
    target = tmp_path / "example.py"
    target.write_text("old", encoding="utf-8")
    arguments = {"workspace_path": ".", "file_path": "example.py", "expected_text": "old", "replacement_text": "new", "approved": True}

    async def exercise():
        async with local_mcp_client(allow_mutations=True) as client:
            with pytest.raises(PermissionError):
                await client.call("file.edit", arguments)
            assert target.read_text(encoding="utf-8") == "old"
            result = await client.call("file.edit", arguments, human_approved=True)
            assert not result.isError
            assert target.read_text(encoding="utf-8") == "new"
    asyncio.run(exercise())
