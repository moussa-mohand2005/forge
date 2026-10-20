import asyncio
from pathlib import Path

from app.mcp_server import handle_rpc
import app.git_ci as git_ci
import app.sandbox as sandbox


def test_mcp_initialize_advertises_tools_capability():
    response = asyncio.run(handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}))

    assert response["result"]["capabilities"]["tools"] == {}
    assert response["result"]["serverInfo"]["name"] == "forge-local-tools"


def test_mcp_tools_list_matches_allowlist():
    response = asyncio.run(handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}))

    names = {item["name"] for item in response["result"]["tools"]}
    assert names == {"documents.read", "github.read", "database.read", "git.inspect", "ci.plan", "quality.scan", "security.audit", "deploy.plan", "project.manifest", "context.select", "audit.summary", "sandbox.run", "file.edit"}


def test_mcp_rejects_unknown_method():
    response = asyncio.run(handle_rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/delete", "params": {}}))

    assert response["error"]["code"] == -32601


def test_mcp_notifications_have_no_response():
    assert asyncio.run(handle_rpc({"jsonrpc": "2.0", "method": "notifications/initialized"})) is None


def test_mcp_discovery_has_validated_tool_fields():
    response = asyncio.run(handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}))
    edit = next(tool for tool in response["result"]["tools"] if tool["name"] == "file.edit")
    assert "file_path" in edit["inputSchema"]["required"]
    assert edit["annotations"]["readOnlyHint"] is False


def test_mcp_string_approval_cannot_execute_or_echo_secrets(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    response = asyncio.run(handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "file.edit", "arguments": {"approved": "false", "file_path": "secret-value"}}}))
    assert response["error"]["code"] in {-32602, -32001}
    assert "secret-value" not in str(response)


def test_mcp_unavailable_read_is_a_tool_error_without_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("FORGE_READ_DATABASES", raising=False)
    response = asyncio.run(handle_rpc({"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {
        "name": "database.read", "arguments": {"source": "reporting", "table": "issues"}}}))
    assert response["result"]["isError"] is True
    assert "configuration_missing" in response["result"]["content"][0]["text"]


def test_mcp_enforces_tool_approval_and_allows_read_only_plan(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(git_ci, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr(sandbox, "AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")

    denied = asyncio.run(handle_rpc({
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {"name": "sandbox.run", "arguments": {"workspace_path": ".", "command": ["pytest", "--version"]}},
    }))
    assert denied["error"]["code"] == -32001

    allowed = asyncio.run(handle_rpc({
        "jsonrpc": "2.0",
        "id": 5,
        "method": "tools/call",
        "params": {"name": "ci.plan", "arguments": {"workspace_path": "."}},
    }))
    assert allowed["result"]["isError"] is False
    assert '"name": "ci.plan"' in allowed["result"]["content"][0]["text"]

    manifest = asyncio.run(handle_rpc({
        "jsonrpc": "2.0",
        "id": 6,
        "method": "tools/call",
        "params": {"name": "project.manifest", "arguments": {"workspace_path": "."}},
    }))
    assert manifest["result"]["isError"] is False
    assert '"name": "project.manifest"' in manifest["result"]["content"][0]["text"]
