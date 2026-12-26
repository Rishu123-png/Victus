"""Dashboard smoke (Phase 2): page asal server se serve hota hai, key UI
mounts present hain, aur inline JS syntax-valid hai (node --check)."""

import re
import shutil
import subprocess
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

import pytest

from victus.server import Handler
from victus.service import VictusService

DASH = Path(__file__).parent.parent / "src" / "victus" / "dashboard.html"


def test_dashboard_served_with_key_mounts(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    Handler.svc = svc
    Handler.started_at = "2026-12-26T00:00:00Z"
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    try:
        with urlopen(f"http://127.0.0.1:{port}/", timeout=10) as r:
            assert r.status == 200
            html = r.read().decode("utf-8")
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert "<title>Victus</title>" in html
    for mount in (
        'id="orbWrap"',
        'id="chatPanel"',
        'id="micBtn"',
        'id="sendBtn"',
        'id="messages"',
        'id="approvalCard"',
        'id="brainCanvas"',
        'id="wakeBtn"',
    ):
        assert mount in html, mount


def test_dashboard_js_syntax_valid(tmp_path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available for JS syntax check")
    html = DASH.read_text(encoding="utf-8")
    scripts = re.findall(r"<script>(.*?)</script>", html, re.DOTALL)
    assert scripts, "dashboard me inline script mili hi nahi"
    for i, js in enumerate(scripts):
        f = tmp_path / f"dash_{i}.js"
        f.write_text(js, encoding="utf-8")
        r = subprocess.run(
            [node, "--check", str(f)], capture_output=True, text=True, timeout=30, check=False
        )
        assert r.returncode == 0, f"script #{i} syntax invalid:\n{r.stderr}"
