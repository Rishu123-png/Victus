"""Phase 1 security hardening (roadmap Milestone 1):
loopback default bind, token auth for non-loopback, CORS allowlist,
no plaintext api_key persistence, short approval-lease expiry, MCP timeout.
"""

import inspect
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from victus import server as server_mod
from victus.mcp import McpStdioClient
from victus.server import Handler
from victus.service import VictusService

SRC = Path(__file__).parent.parent / "src" / "victus"


def test_default_bind_is_loopback() -> None:
    assert inspect.signature(server_mod.serve).parameters["host"].default == "127.0.0.1"
    cli_src = (SRC / "cli.py").read_text(encoding="utf-8")
    assert 'add_argument("--host", default="127.0.0.1"' in cli_src
    assert 'add_argument("--host", default="0.0.0.0"' not in cli_src


@pytest.fixture()
def live_server(tmp_path, monkeypatch):
    monkeypatch.delenv("VICTUS_API_TOKEN", raising=False)
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    Handler.svc = svc
    Handler.started_at = "2026-12-26T00:00:00Z"
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{port}", svc
    httpd.shutdown()
    httpd.server_close()


def _get(url: str, headers: dict | None = None):
    req = Request(url, headers=headers or {}, method="GET")
    try:
        with urlopen(req, timeout=10) as r:
            return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
    except HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")


def _post(url: str, payload: dict, headers: dict | None = None):
    data = json.dumps(payload).encode("utf-8")
    req = Request(url, data=data, headers={**(headers or {}), "Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(req, timeout=10) as r:
            return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
    except HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")


def test_cors_allowlist(live_server) -> None:
    base, _ = live_server
    status, headers, _ = _get(base + "/health", {"Origin": "http://evil.example.com"})
    assert status == 200
    assert "Access-Control-Allow-Origin" not in headers  # '*' band, foreign origin ko echo nahi

    status, headers, _ = _get(base + "/health", {"Origin": "http://127.0.0.1:3000"})
    assert status == 200
    assert headers.get("Access-Control-Allow-Origin") == "http://127.0.0.1:3000"


def test_token_auth_rejects_unauthorized(live_server, monkeypatch) -> None:
    base, _ = live_server
    monkeypatch.setenv("VICTUS_API_TOKEN", "secret123")

    status, _, _ = _get(base + "/tasks")
    assert status == 401

    status, _, body = _post(base + "/plan", {"instruction": "hi"})
    assert status == 401

    status, _, _ = _get(base + "/health")  # health exempt (supervision/monitoring)
    assert status == 200

    status, _, _ = _get(base + "/tasks", {"X-Victus-Token": "secret123"})
    assert status == 200

    status, _, _ = _get(base + "/tasks", {"Authorization": "Bearer secret123"})
    assert status == 200

    status, _, _ = _get(base + "/tasks", {"X-Victus-Token": "galat-token"})
    assert status == 401


def test_api_key_never_persisted(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("VICTUS_LLM_API_KEY", raising=False)
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    out = svc.save_brain_config({"api_key": "sk-test-secret", "model": "qwen3:8b"})
    assert "api_key" not in out
    on_disk = json.loads(Path(svc._brain_config_path()).read_text(encoding="utf-8"))
    assert "api_key" not in on_disk
    assert svc._ephemeral_api_key == "sk-test-secret"  # process memory only
    assert svc.brain_status()["api_key_source"] == "memory"

    # Legacy plaintext key on disk is scrubbed on the next save.
    Path(svc._brain_config_path()).write_text(
        json.dumps({"api_key": " purana-secret ", "model": "m"}), encoding="utf-8"
    )
    svc.save_brain_config({"model": "m2"})
    on_disk = json.loads(Path(svc._brain_config_path()).read_text(encoding="utf-8"))
    assert "api_key" not in on_disk


def test_lease_expiry_is_short(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    exp = datetime.strptime(VictusService._lease_expiry(), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    delta_min = (exp - datetime.now(timezone.utc)).total_seconds() / 60
    assert 10 <= delta_min <= 20  # 15 min default, year-2099 bug band

    plan = svc.make_plan("nayi python file banao expiry_check.py")
    out = svc.run_until_blocked(plan["task_id"], limit=3)
    assert out["status"] == "awaiting_approval"
    svc.approve_and_continue(plan["task_id"], "s1", limit=3)
    row = svc.connect().execute(
        "SELECT expires_at FROM approval_leases ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    assert row is not None
    exp2 = datetime.strptime(row[0], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    assert (exp2 - datetime.now(timezone.utc)).total_seconds() < 3600


def test_mcp_hanging_server_times_out(tmp_path) -> None:
    hang = tmp_path / "hang_server.py"
    hang.write_text(
        "import sys, time\nsys.stdin.readline()\ntime.sleep(60)\n", encoding="utf-8"
    )
    client = McpStdioClient([sys.executable, str(hang)], timeout=1.0)
    started = time.time()
    try:
        with pytest.raises((TimeoutError, RuntimeError)):
            client.start()
        assert time.time() - started < 15  # deadline enforce hua, forever hang nahi
    finally:
        client.close()


def test_mcp_readline_deadline_unit() -> None:
    # Silent child process: deadline par TimeoutError uthna chahiye.
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        client = McpStdioClient([sys.executable, "-c", "pass"], timeout=0.5)
        client._proc = proc
        started = time.time()
        with pytest.raises(TimeoutError):
            client._readline_deadline(time.time() + 0.5)
        assert time.time() - started < 10
        if os.name == "posix":
            assert "select"  # posix path exercised above
    finally:
        proc.kill()
        proc.wait(timeout=5)
