"""Laptop/app/screen control bridge (local-first, approval-gated).

This module defines structured desktop actions. Execution is platform-specific:
- Windows: uses PowerShell/.NET bridge (Start-Process, SendKeys, user32, drawing).
- Other OS: returns unsupported (planning/UI still works).

Safety: no raw shell from model. Structured actions only. Caller must go through approvals.
"""

from __future__ import annotations

import base64
import json
import os
import platform
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


ALLOWED_ACTIONS = {
    "open_app", "focus_window", "type_text", "hotkey", "list_windows",
    "open_url", "screen_info", "screenshot", "active_window",
    "click", "double_click", "right_click", "move_mouse", "scroll",
    "lock_pc", "clipboard_read", "clipboard_write", "set_brightness",
}
ALLOWED_APPS = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "explorer": "explorer.exe",
    "vscode": "code",
    "code": "code",
    "chrome": "chrome",
    "google chrome": "chrome",
    "edge": "msedge",
    "msedge": "msedge",
    "firefox": "firefox",
    "brave": "brave",
    "whatsapp": "whatsapp:",
    "telegram": "telegram:",
    "terminal": "wt.exe",
    "powershell": "powershell.exe",
    "cmd": "cmd.exe",
    "github desktop": "github",
    "settings": "ms-settings:",
}
ALLOWED_HOTKEYS = {
    "ctrl+c", "ctrl+v", "ctrl+x", "ctrl+a", "ctrl+s", "ctrl+z", "ctrl+shift+z",
    "alt+tab", "alt+f4", "enter", "esc", "tab", "shift+tab", "win+d", "win+e",
    "ctrl+t", "ctrl+w", "ctrl+l", "ctrl+f", "ctrl+r", "f5", "ctrl+shift+i",
}


def _is_windows() -> bool:
    return platform.system().lower() == "windows"


def validate_action(action: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    args = dict(args or {})
    action = str(action or "").strip().lower()
    if action not in ALLOWED_ACTIONS:
        raise ValueError(f"action not allowed: {action}")
    if action == "open_app":
        app = str(args.get("app") or "").strip().lower()
        if not app:
            raise ValueError("open_app requires 'app'")
        if app not in ALLOWED_APPS and not app.endswith((".exe", ".lnk")):
            if not (len(app) > 3 and app[1:3] == ":\\"):
                raise ValueError(f"app not in allowlist: {app}")
        args["app"] = app
    if action == "open_url":
        url = str(args.get("url") or "").strip()
        if not (url.startswith("https://") or url.startswith("http://")):
            raise ValueError("open_url requires http/https url")
        args["url"] = url[:2000]
    if action == "focus_window":
        title = str(args.get("title") or "").strip()
        if not title:
            raise ValueError("focus_window requires 'title'")
        args["title"] = title[:200]
    if action == "type_text":
        text = str(args.get("text") or "")
        if not text:
            raise ValueError("type_text requires 'text'")
        if len(text) > 4000:
            raise ValueError("text too long (max 4000 chars)")
        args["text"] = text
        if "title" in args:
            args["title"] = str(args["title"])[:200]
    if action == "hotkey":
        key = str(args.get("keys") or args.get("key") or "").strip().lower()
        if key not in ALLOWED_HOTKEYS:
            raise ValueError(f"hotkey not allowed: {key}")
        args["keys"] = key
    if action in {"click", "double_click", "right_click", "move_mouse"}:
        for k in ("x", "y"):
            if k not in args:
                raise ValueError(f"{action} requires '{k}'")
            v = int(args[k])
            if v < 0 or v > 10000:
                raise ValueError(f"{k} out of range")
            args[k] = v
    if action == "clipboard_write":
        text = str(args.get("text") or "")
        if not text:
            raise ValueError("clipboard_write requires 'text'")
        if len(text) > 4000:
            raise ValueError("text too long (max 4000 chars)")
        args["text"] = text
    if action == "set_brightness":
        try:
            level = int(args.get("level", 50))
        except Exception:
            raise ValueError("set_brightness level int hona chahiye (0-100)")
        args["level"] = max(0, min(100, level))
    if action == "scroll":
        amount = int(args.get("amount", -500))
        if abs(amount) > 10000:
            raise ValueError("scroll amount too large")
        args["amount"] = amount
    return {"action": action, "args": args}


def _powershell() -> str:
    return shutil.which("powershell") or shutil.which("powershell.exe") or shutil.which("pwsh") or "powershell"


def _run_powershell(script: str, *, timeout_s: int = 30) -> dict[str, Any]:
    ps = _powershell()
    proc = subprocess.run(
        [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True, text=True, timeout=timeout_s, shell=False,
    )
    return {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "stdout": (proc.stdout or "")[:12000],
        "stderr": (proc.stderr or "")[:12000],
    }


def _unsupported(action: str, args: dict[str, Any]) -> dict[str, Any]:
    return {
        "ok": False,
        "supported": False,
        "platform": platform.system(),
        "action": action,
        "args": args,
        "error": "Desktop/screen control is supported on Windows laptop runtime. This runtime is not Windows.",
        "hint": "Run Victus on your Windows laptop; this action will execute via the local PowerShell bridge.",
    }


def _clipboard_read() -> dict[str, Any]:
    """Clipboard padho (sirf jab user maange). Cross-platform best-effort."""
    plat = platform.system()
    try:
        if plat == "Windows":
            r = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
                capture_output=True, text=True, timeout=10,
            )
            return {"ok": r.returncode == 0, "action": "clipboard_read", "supported": True,
                    "platform": plat, "text": (r.stdout or "")[:4000]}
        if plat == "Darwin":
            r = subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=10)
            return {"ok": r.returncode == 0, "action": "clipboard_read", "supported": True,
                    "platform": plat, "text": (r.stdout or "")[:4000]}
        for cmd in (["xclip", "-o", "-selection", "clipboard"],
                    ["xsel", "--clipboard", "--output"],
                    ["wl-paste"]):
            if shutil.which(cmd[0]):
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
                return {"ok": r.returncode == 0, "action": "clipboard_read", "supported": True,
                        "platform": plat, "text": (r.stdout or "")[:4000]}
        return {"ok": False, "action": "clipboard_read", "supported": False, "platform": plat,
                "error": "Linux par clipboard tool (xclip/xsel/wl-clipboard) installed nahi hai"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "action": "clipboard_read", "supported": True,
                "platform": plat, "error": str(e)}


def _clipboard_write(text: str) -> dict[str, Any]:
    """Clipboard me likho (sirf jab user bole). Cross-platform best-effort."""
    plat = platform.system()
    data = str(text or "")
    try:
        if plat == "Windows":
            enc = base64.b64encode(data.encode("utf-8")).decode("ascii")
            script = f"$t=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{enc}')); Set-Clipboard -Value $t; 'ok'"
            r = _run_powershell(script)
            r.update({"action": "clipboard_write", "supported": True, "platform": plat, "chars": len(data)})
            return r
        if plat == "Darwin":
            r = subprocess.run(["pbcopy"], input=data, text=True, capture_output=True, timeout=10)
            return {"ok": r.returncode == 0, "action": "clipboard_write", "supported": True,
                    "platform": plat, "chars": len(data)}
        for cmd in (["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"], ["wl-copy"]):
            if shutil.which(cmd[0]):
                r = subprocess.run(cmd, input=data, text=True, capture_output=True, timeout=10)
                return {"ok": r.returncode == 0, "action": "clipboard_write", "supported": True,
                        "platform": plat, "chars": len(data)}
        return {"ok": False, "action": "clipboard_write", "supported": False, "platform": plat,
                "error": "Linux par clipboard tool (xclip/xsel/wl-clipboard) installed nahi hai"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "action": "clipboard_write", "supported": True,
                "platform": plat, "error": str(e)}


def perform_action(action: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = validate_action(action, args)
    action = spec["action"]
    args = spec["args"]

    if action == "clipboard_read":
        return _clipboard_read()

    if action == "clipboard_write":
        return _clipboard_write(str(args.get("text") or ""))

    if not _is_windows():
        return _unsupported(action, args)

    if action == "list_windows":
        script = "Get-Process | Where-Object {$_.MainWindowTitle} | Select-Object -First 40 Id,ProcessName,MainWindowTitle | ConvertTo-Json -Compress"
        r = _run_powershell(script); r.update({"action": action, "supported": True, "platform": "Windows"}); return r

    if action == "lock_pc":
        r = _run_powershell("rundll32.exe user32.dll,LockWorkStation; 'locked'")
        r.update({"action": action, "supported": True, "platform": "Windows"}); return r

    if action == "set_brightness":
        level = int(args.get("level", 50))
        r = _run_powershell(f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {level}); 'ok'")
        r.update({"action": action, "supported": True, "platform": "Windows", "level": level}); return r

    if action == "active_window":
        script = r"""
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public class U {
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);
}
"@
$h = [U]::GetForegroundWindow(); $sb = New-Object System.Text.StringBuilder 1024; [U]::GetWindowText($h,$sb,$sb.Capacity) | Out-Null; $sb.ToString()
"""
        r = _run_powershell(script); r.update({"action": action, "supported": True, "platform": "Windows"}); return r

    if action == "screen_info":
        script = r"""
Add-Type -AssemblyName System.Windows.Forms
$s = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
@{width=$s.Width;height=$s.Height;x=$s.X;y=$s.Y} | ConvertTo-Json -Compress
"""
        r = _run_powershell(script); r.update({"action": action, "supported": True, "platform": "Windows"}); return r

    if action == "screenshot":
        out = str(args.get("path") or "").strip()
        if not out:
            out = os.path.join(tempfile.gettempdir(), "victus_screenshot.png")
        out = out.replace("'", "''")
        script = rf"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
$bmp.Save('{out}', [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose(); '{out}'
"""
        r = _run_powershell(script)
        r.update({"action": action, "supported": True, "platform": "Windows", "path": out})
        return r

    if action == "open_app":
        app = str(args["app"])
        target = ALLOWED_APPS.get(app, app)
        if target.endswith(":"):
            script = f"Start-Process '{target}'; 'ok'"
        else:
            script = f"Start-Process {json.dumps(target)}; 'ok'"
        r = _run_powershell(script); r.update({"action": action, "app": app, "target": target, "supported": True, "platform": "Windows"}); return r

    if action == "open_url":
        url = str(args["url"])
        script = f"Start-Process {json.dumps(url)}; 'ok'"
        r = _run_powershell(script); r.update({"action": action, "url": url, "supported": True, "platform": "Windows"}); return r

    if action == "focus_window":
        title = str(args["title"]).replace("'", "''")
        script = (
            "$wshell = New-Object -ComObject WScript.Shell; "
            f"$ok = $wshell.AppActivate('{title}'); "
            "if ($ok) { 'ok' } else { Write-Error 'window not found'; exit 1 }"
        )
        r = _run_powershell(script); r.update({"action": action, "title": args["title"], "supported": True, "platform": "Windows"}); return r

    if action == "type_text":
        text = str(args["text"])
        def _sk(s: str) -> str:
            out = []
            for ch in s:
                if ch in "{}()+^%~[]":
                    out.append("{" + ch + "}")
                elif ch == "\n":
                    out.append("{ENTER}")
                elif ch == "\t":
                    out.append("{TAB}")
                else:
                    out.append(ch)
            return "".join(out)
        payload = _sk(text)
        focus = ""
        if args.get("title"):
            t = str(args["title"]).replace("'", "''")
            focus = f"$wshell.AppActivate('{t}') | Out-Null; Start-Sleep -Milliseconds 200; "
        script = ("$wshell = New-Object -ComObject WScript.Shell; " + focus +
                  f"$wshell.SendKeys('{payload.replace(chr(39), chr(39)+chr(39))}'); 'ok'")
        r = _run_powershell(script); r.update({"action": action, "supported": True, "platform": "Windows", "chars": len(text)}); return r

    if action == "hotkey":
        keys = str(args["keys"])
        sendkeys_map = {
            "ctrl+c": "^c", "ctrl+v": "^v", "ctrl+x": "^x", "ctrl+a": "^a", "ctrl+s": "^s",
            "ctrl+z": "^z", "ctrl+shift+z": "^+z", "alt+tab": "%{TAB}", "alt+f4": "%{F4}",
            "enter": "{ENTER}", "esc": "{ESC}", "tab": "{TAB}", "shift+tab": "+{TAB}",
            "win+d": "^{ESC}d", "win+e": "^{ESC}e",
            "ctrl+t": "^t", "ctrl+w": "^w", "ctrl+l": "^l", "ctrl+f": "^f", "ctrl+r": "^r",
            "f5": "{F5}", "ctrl+shift+i": "^+{I}",
        }
        sk = sendkeys_map.get(keys)
        if not sk:
            return {"ok": False, "supported": True, "platform": "Windows", "action": action, "error": f"hotkey not mapped: {keys}"}
        script = "$wshell = New-Object -ComObject WScript.Shell; " + f"$wshell.SendKeys('{sk}'); 'ok'"
        r = _run_powershell(script); r.update({"action": action, "keys": keys, "supported": True, "platform": "Windows"}); return r

    if action in {"click", "double_click", "right_click", "move_mouse"}:
        x, y = int(args["x"]), int(args["y"])
        click_flag = {
            "move_mouse": "",
            "click": "[M]::mouse_event(0x0002,0,0,0,0); [M]::mouse_event(0x0004,0,0,0,0);",
            "double_click": "[M]::mouse_event(0x0002,0,0,0,0); [M]::mouse_event(0x0004,0,0,0,0); Start-Sleep -Milliseconds 80; [M]::mouse_event(0x0002,0,0,0,0); [M]::mouse_event(0x0004,0,0,0,0);",
            "right_click": "[M]::mouse_event(0x0008,0,0,0,0); [M]::mouse_event(0x0010,0,0,0,0);",
        }[action]
        script = f"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class M {{ [DllImport("user32.dll")] public static extern void mouse_event(int f,int dx,int dy,int d,int e); }}
"@
[System.Windows.Forms.Cursor]::Position = New-Object System.Drawing.Point({x},{y})
Start-Sleep -Milliseconds 100
{click_flag}
'ok'
"""
        r = _run_powershell(script); r.update({"action": action, "x": x, "y": y, "supported": True, "platform": "Windows"}); return r

    if action == "scroll":
        amount = int(args["amount"])
        script = f"""
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class M {{ [DllImport("user32.dll")] public static extern void mouse_event(int f,int dx,int dy,int d,int e); }}
"@
[M]::mouse_event(0x0800,0,0,{amount},0); 'ok'
"""
        r = _run_powershell(script); r.update({"action": action, "amount": amount, "supported": True, "platform": "Windows"}); return r

    return {"ok": False, "error": f"unhandled action: {action}"}
