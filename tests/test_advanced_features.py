"""Advanced (OpenUltron/Jarvis-style): wake helpers backend, morning brief,
yaad-rakho memory, lock/clipboard planner, MCP client + tools."""

import json
import sys

from victus import agents, app_control, mcp, planner, webtools
from victus.service import VictusService, demo_caps

FAKE_MCP_SERVER = """
import json, sys
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    method = msg.get("method")
    mid = msg.get("id")
    if method == "initialize":
        print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": "2024-11-05", "capabilities": {}, "serverInfo": {"name": "fake", "version": "1"}}}), flush=True)
    elif method == "tools/list":
        print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"tools": [{"name": "echo", "description": "Echo text", "inputSchema": {"type": "object"}}]}}), flush=True)
    elif method == "tools/call":
        args = (msg.get("params") or {}).get("arguments") or {}
        print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": str(args.get("text", ""))}]}}), flush=True)
"""


def _fake_server(tmp_path):
    script = tmp_path / "fake_mcp.py"
    script.write_text(FAKE_MCP_SERVER, encoding="utf-8")
    return script


def test_mcp_client_list_and_call(tmp_path) -> None:
    script = _fake_server(tmp_path)
    with mcp.McpStdioClient([sys.executable, str(script)]) as client:
        tools = client.list_tools()
        assert [t["name"] for t in tools] == ["echo"]
        res = client.call_tool("echo", {"text": "hello victus"})
        assert res["content"][0]["text"] == "hello victus"


def test_mcp_list_tools_service(tmp_path) -> None:
    script = _fake_server(tmp_path)
    (tmp_path / "mcp_servers.json").write_text(
        json.dumps({"servers": [{"name": "fake", "command": [sys.executable, str(script)]}]}),
        encoding="utf-8",
    )
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    data = svc.mcp_list_tools()
    assert data["servers"][0]["ok"] is True
    assert data["servers"][0]["tools"][0]["name"] == "echo"
    assert "mcp.call" in {c.name for c in demo_caps()}


def test_clipboard_and_lock_actions() -> None:
    r = app_control.perform_action("clipboard_read", {})
    assert r["action"] == "clipboard_read"  # Linux sandbox: tool na ho to bhi graceful dict
    p = planner.rule_plan("lock my pc")
    assert p["steps"][0]["capability"] == "app.action"
    assert p["steps"][0]["input"]["action"] == "lock_pc"
    p2 = planner.rule_plan("clipboard me kya hai")
    assert p2["steps"][0]["input"]["action"] == "clipboard_read"


def test_morning_brief_and_memory_chat(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        webtools,
        "search_web",
        lambda *a, **k: {
            "results": [{"title": "Test headline aaj ki", "url": "https://example.com"}]
        },
    )
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    svc.set_reminder("test oven chalana", 600)

    brief = svc.morning_brief()
    assert brief["mode"] == "morning_brief"
    assert "test oven chalana" in brief["reply"]
    assert "Test headline aaj ki" in brief["reply"]
    assert brief["brief"]["reminders"]

    r = svc.chat("yaad rakho ki meri favourite chai adrak wali hai")
    assert r["mode"] == "remember" and "adrak" in r["reply"]
    r2 = svc.chat("yaad hai maine kya bola tha?")
    assert r2["mode"] == "recall"
    assert "adrak wali" in r2["reply"]


def test_routing_lock_clipboard_to_app() -> None:
    assert agents.route_instruction("clipboard me kya hai").name == "app"
    assert agents.route_instruction("lock my pc").name == "app"
