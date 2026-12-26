"""Minimal MCP (Model Context Protocol) stdio client.

Famous Jarvis repos (e.g. isair/jarvis) MCP tools support karte hain —
Victus bhi bahar ke MCP servers ko apne tools ki tarah use kar sakta hai.
Yeh client newline-delimited JSON-RPC 2.0 par baat karta hai (MCP stdio
transport): initialize -> notifications/initialized -> tools/list ->
tools/call.

Server commands user ki apni data/mcp_servers.json config se aate hain
(trusted local config, plugins ki tarah). Tool calls hamesha executor ke
`mcp.call` capability se hote hain (IRREVERSIBLE = har call par approval).
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from typing import Any, Self


class McpStdioClient:
    def __init__(
        self,
        command: list[str],
        *,
        cwd: str | None = None,
        timeout: float = 20.0,
    ) -> None:
        self.command = [str(c) for c in (command or [])]
        self.cwd = cwd
        self.timeout = float(timeout)
        self._proc: subprocess.Popen[str] | None = None
        self._next_id = 1
        self._stderr_chunks: list[str] = []
        self._read_buf: bytes = b""

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def start(self) -> McpStdioClient:
        if not self.command:
            raise ValueError("MCP command khali hai")
        self._proc = subprocess.Popen(
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=self.cwd,
            bufsize=1,
        )
        assert self._proc.stderr is not None

        def _drain() -> None:
            try:
                for line in self._proc.stderr:  # type: ignore[union-attr]
                    self._stderr_chunks.append(line)
                    if len(self._stderr_chunks) > 200:
                        self._stderr_chunks = self._stderr_chunks[-200:]
            except Exception:
                pass

        threading.Thread(target=_drain, daemon=True).start()
        self._request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "victus", "version": "1.0"},
            },
        )
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        return self

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def _send(self, payload: dict[str, Any]) -> None:
        if not self._proc or not self._proc.stdin:
            raise RuntimeError("MCP server start nahi hai")
        self._proc.stdin.write(json.dumps(payload) + "\n")
        self._proc.stdin.flush()

    def _readline_deadline(self, deadline: float) -> str:
        """Read one newline-terminated line, raising TimeoutError at deadline.

        Previously the deadline was checked only *before* a blocking
        readline(), so a silent/hanging MCP server could block forever.
        POSIX: select()+os.read() against the deadline. Other platforms:
        a daemon reader thread enforces the same bound for the caller.
        """
        assert self._proc is not None and self._proc.stdout is not None
        stream = self._proc.stdout
        if os.name == "posix":
            import select

            fd = stream.fileno()
            while True:
                if b"\n" in self._read_buf:
                    line, self._read_buf = self._read_buf.split(b"\n", 1)
                    return line.decode("utf-8", errors="replace")
                remaining = deadline - time.time()
                if remaining <= 0:
                    raise TimeoutError(f"MCP read timeout after {self.timeout}s")
                ready, _, _ = select.select([fd], [], [], remaining)
                if not ready:
                    raise TimeoutError(f"MCP read timeout after {self.timeout}s")
                chunk = os.read(fd, 65536)
                if not chunk:
                    if self._read_buf:
                        line, self._read_buf = self._read_buf, b""
                        return line.decode("utf-8", errors="replace")
                    return ""
                self._read_buf += chunk
        import queue
        import threading

        result_q: queue.Queue[str] = queue.Queue(maxsize=1)

        def _reader() -> None:
            try:
                result_q.put(stream.readline())
            except Exception:
                result_q.put("")

        threading.Thread(target=_reader, daemon=True).start()
        remaining = deadline - time.time()
        if remaining <= 0:
            raise TimeoutError(f"MCP read timeout after {self.timeout}s")
        try:
            return result_q.get(timeout=remaining)
        except queue.Empty:
            raise TimeoutError(f"MCP read timeout after {self.timeout}s") from None

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        rid = self._next_id
        self._next_id += 1
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        assert self._proc is not None and self._proc.stdout is not None
        deadline = time.time() + self.timeout
        while True:
            if time.time() > deadline:
                raise TimeoutError(f"MCP '{method}' timeout ({self.timeout}s)")
            line = self._readline_deadline(deadline)
            if not line:
                err = "".join(self._stderr_chunks)[-300:]
                raise RuntimeError(f"MCP server band ho gaya. stderr: {err}")
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception:
                continue
            if not isinstance(msg, dict) or msg.get("id") != rid:
                continue
            if "error" in msg:
                raise RuntimeError(f"MCP error: {msg['error']}")
            result = msg.get("result")
            return result if isinstance(result, dict) else {"result": result}

    def list_tools(self) -> list[dict[str, Any]]:
        res = self._request("tools/list", {})
        tools = res.get("tools") or []
        return [t for t in tools if isinstance(t, dict)]

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._request("tools/call", {"name": str(name), "arguments": dict(arguments or {})})
