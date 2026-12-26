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
from typing import Any

ALLOWED_ACTIONS = {
    "open_app",
    "focus_window",
    "type_text",
    "hotkey",
    "list_windows",
    "open_url",
    "screen_info",
    "screenshot",
    "active_window",
    "click",
    "double_click",
    "right_click",
    "move_mouse",
    "scroll",
    "lock_pc",
    "clipboard_read",
    "clipboard_write",
    "set_brightness",
    "read_screen",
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
    "spotify": "spotify",
    "discord": "Discord",
    "paint": "mspaint.exe",
    "wordpad": "write.exe",
    "vlc": "vlc.exe",
    "files": "explorer.exe",
}
KNOWN_OPEN_APPS = set(ALLOWED_APPS) | {"spotify", "discord", "paint", "wordpad", "vlc", "files"}
ALLOWED_HOTKEYS = {
    "ctrl+c",
    "ctrl+v",
    "ctrl+x",
    "ctrl+a",
    "ctrl+s",
    "ctrl+z",
    "ctrl+shift+z",
    "alt+tab",
    "alt+f4",
    "enter",
    "esc",
    "tab",
    "shift+tab",
    "win+d",
    "win+e",
    "ctrl+t",
    "ctrl+w",
    "ctrl+l",
    "ctrl+f",
    "ctrl+r",
    "f5",
    "ctrl+shift+i",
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
        if (
            app not in ALLOWED_APPS
            and not app.endswith((".exe", ".lnk"))
            and not (len(app) > 3 and app[1:3] == ":\\")
        ):
            raise ValueError(f"app not in allowlist: {app}")
        args["app"] = app
    if action == "open_url":
        url = str(args.get("url") or "").strip()
        if not url.startswith(("https://", "http://")):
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
    if action == "read_screen":
        args["focus"] = str(args.get("focus") or "")[:120]
    return {"action": action, "args": args}


def _powershell() -> str:
    return (
        shutil.which("powershell")
        or shutil.which("powershell.exe")
        or shutil.which("pwsh")
        or "powershell"
    )


def _run_powershell(script: str, *, timeout_s: int = 30) -> dict[str, Any]:
    ps = _powershell()
    proc = subprocess.run(
        [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        text=True,
        timeout=timeout_s,
        shell=False,
        check=False,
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
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            return {
                "ok": r.returncode == 0,
                "action": "clipboard_read",
                "supported": True,
                "platform": plat,
                "text": (r.stdout or "")[:4000],
            }
        if plat == "Darwin":
            r = subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=10, check=False)
            return {
                "ok": r.returncode == 0,
                "action": "clipboard_read",
                "supported": True,
                "platform": plat,
                "text": (r.stdout or "")[:4000],
            }
        for cmd in (
            ["xclip", "-o", "-selection", "clipboard"],
            ["xsel", "--clipboard", "--output"],
            ["wl-paste"],
        ):
            if shutil.which(cmd[0]):
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False)
                return {
                    "ok": r.returncode == 0,
                    "action": "clipboard_read",
                    "supported": True,
                    "platform": plat,
                    "text": (r.stdout or "")[:4000],
                }
        return {
            "ok": False,
            "action": "clipboard_read",
            "supported": False,
            "platform": plat,
            "error": "Linux par clipboard tool (xclip/xsel/wl-clipboard) installed nahi hai",
        }
    except Exception as e:
        return {
            "ok": False,
            "action": "clipboard_read",
            "supported": True,
            "platform": plat,
            "error": str(e),
        }


def _clipboard_write(text: str) -> dict[str, Any]:
    """Clipboard me likho (sirf jab user bole). Cross-platform best-effort."""
    plat = platform.system()
    data = str(text or "")
    try:
        if plat == "Windows":
            enc = base64.b64encode(data.encode("utf-8")).decode("ascii")
            script = f"$t=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{enc}')); Set-Clipboard -Value $t; 'ok'"
            r = _run_powershell(script)
            r.update(
                {
                    "action": "clipboard_write",
                    "supported": True,
                    "platform": plat,
                    "chars": len(data),
                }
            )
            return r
        if plat == "Darwin":
            cp = subprocess.run(
                ["pbcopy"], input=data, text=True, capture_output=True, timeout=10, check=False
            )
            return {
                "ok": cp.returncode == 0,
                "action": "clipboard_write",
                "supported": True,
                "platform": plat,
                "chars": len(data),
            }
        for cmd in (
            ["xclip", "-selection", "clipboard"],
            ["xsel", "--clipboard", "--input"],
            ["wl-copy"],
        ):
            if shutil.which(cmd[0]):
                cp = subprocess.run(
                    cmd, input=data, text=True, capture_output=True, timeout=10, check=False
                )
                return {
                    "ok": cp.returncode == 0,
                    "action": "clipboard_write",
                    "supported": True,
                    "platform": plat,
                    "chars": len(data),
                }
        return {
            "ok": False,
            "action": "clipboard_write",
            "supported": False,
            "platform": plat,
            "error": "Linux par clipboard tool (xclip/xsel/wl-clipboard) installed nahi hai",
        }
    except Exception as e:
        return {
            "ok": False,
            "action": "clipboard_write",
            "supported": True,
            "platform": plat,
            "error": str(e),
        }


def _screenshot_windows(out_path: str) -> dict[str, Any]:
    script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "Add-Type -AssemblyName System.Drawing; "
        "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
        "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height; "
        "$g=[System.Drawing.Graphics]::FromImage($bmp); "
        "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size); "
        "$bmp.Save($env:VICTUS_SHOT,[System.Drawing.Imaging.ImageFormat]::Png); "
        "$g.Dispose(); $bmp.Dispose(); 'ok'"
    )
    env = dict(os.environ)
    env["VICTUS_SHOT"] = out_path
    proc = subprocess.run(
        [_powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        text=True,
        timeout=25,
        env=env,
        shell=False,
        check=False,
    )
    return {"ok": proc.returncode == 0 and os.path.exists(out_path), "exit_code": proc.returncode}


def _xplat_screenshot(out: str) -> dict[str, Any]:
    """Screenshot (macOS/Linux best-effort; Windows bridge alag hai)."""
    plat = platform.system()
    try:
        if plat == "Darwin":
            r = subprocess.run(
                ["screencapture", out], capture_output=True, text=True, timeout=20, check=False
            )
            if r.returncode == 0 and os.path.exists(out):
                return {
                    "ok": True,
                    "supported": True,
                    "action": "screenshot",
                    "platform": plat,
                    "path": out,
                }
            return {
                "ok": False,
                "supported": True,
                "action": "screenshot",
                "platform": plat,
                "error": (r.stderr or "screencapture fail")[:300],
            }
        if plat != "Windows":
            for cmd in (
                ["scrot", out],
                ["import", "-window", "root", out],
                ["gnome-screenshot", "-f", out],
                ["wayshot", "-f", out],
            ):
                if shutil.which(cmd[0]):
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
                    if r.returncode == 0 and os.path.exists(out):
                        return {
                            "ok": True,
                            "supported": True,
                            "action": "screenshot",
                            "platform": plat,
                            "path": out,
                        }
            return {
                "ok": False,
                "supported": False,
                "action": "screenshot",
                "platform": plat,
                "error": "Linux par screenshot tool (scrot/ImageMagick/gnome-screenshot) nahi mila",
            }
    except Exception as e:
        return {
            "ok": False,
            "supported": True,
            "action": "screenshot",
            "platform": plat,
            "error": str(e)[:300],
        }
    return {
        "ok": False,
        "supported": False,
        "action": "screenshot",
        "platform": plat,
        "error": "unsupported platform",
    }


def _xplat_open_app(app: str) -> dict[str, Any]:
    """App kholo (macOS/Linux; Windows par existing PowerShell bridge)."""
    plat = platform.system()
    name = str(app or "").strip().lower()
    try:
        if plat == "Darwin":
            mac = {
                "chrome": "Google Chrome",
                "google chrome": "Google Chrome",
                "notepad": "TextEdit",
                "wordpad": "TextEdit",
                "calculator": "Calculator",
                "vscode": "Visual Studio Code",
                "code": "Visual Studio Code",
                "explorer": "Finder",
                "files": "Finder",
                "whatsapp": "WhatsApp",
                "spotify": "Spotify",
                "discord": "Discord",
                "telegram": "Telegram",
                "terminal": "Terminal",
                "settings": "System Settings",
                "edge": "Microsoft Edge",
                "firefox": "Firefox",
                "vlc": "VLC",
                "paint": "Paint",
            }
            r = subprocess.run(
                ["open", "-a", mac.get(name, name)],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if r.returncode == 0:
                return {
                    "ok": True,
                    "supported": True,
                    "action": "open_app",
                    "app": name,
                    "platform": plat,
                    "started": True,
                }
            return {
                "ok": False,
                "supported": True,
                "action": "open_app",
                "app": name,
                "platform": plat,
                "error": (r.stderr or "open -a fail")[:300],
            }
        if plat == "Windows":
            return {
                "ok": False,
                "supported": True,
                "action": "open_app",
                "app": name,
                "platform": plat,
                "error": "handled by windows bridge",
            }
        linux_open = {
            "chrome": ["google-chrome", "chromium", "chromium-browser"],
            "google chrome": ["google-chrome", "chromium"],
            "firefox": ["firefox"],
            "edge": ["microsoft-edge"],
            "code": ["code"],
            "vscode": ["code"],
            "notepad": ["gedit", "gnome-text-editor", "mousepad", "kate"],
            "wordpad": ["libreoffice", "gedit"],
            "calculator": ["gnome-calculator", "qalculate", "kcalc"],
            "calc": ["gnome-calculator"],
            "terminal": ["gnome-terminal", "konsole", "xterm"],
            "whatsapp": ["whatsapp"],
            "telegram": ["telegram"],
            "spotify": ["spotify"],
            "discord": ["discord"],
            "vlc": ["vlc"],
            "paint": ["pinta", "kolourpaint"],
            "settings": ["gnome-control-center"],
            "explorer": ["nautilus"],
            "files": ["nautilus", "dolphin"],
        }
        for cand in linux_open.get(name, [name]):
            exe = shutil.which(cand)
            if exe:
                args = [exe]
                if name in {"explorer", "files"}:
                    args.append(os.path.expanduser("~"))
                proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return {
                    "ok": True,
                    "supported": True,
                    "action": "open_app",
                    "app": name,
                    "platform": plat,
                    "started": True,
                    "pid": int(proc.pid),
                }
        return {
            "ok": False,
            "supported": False,
            "action": "open_app",
            "app": name,
            "platform": plat,
            "error": f"Linux par '{name}' ka program nahi mila (install karo ya sahi naam batao)",
        }
    except Exception as e:
        return {
            "ok": False,
            "supported": True,
            "action": "open_app",
            "app": name,
            "platform": plat,
            "error": str(e)[:300],
        }


def _xplat_type_text(text: str) -> dict[str, Any]:
    """Type karo (macOS/Linux best-effort; Windows SendKeys bridge alag)."""
    plat = platform.system()
    data = str(text or "")
    try:
        if plat == "Darwin":
            lines = []
            for ln in data.split("\n"):
                esc = ln.replace("\\", "\\\\").replace('"', '\\"')
                lines.append(f'"{esc}"')
            expr = " & return & ".join(lines) if lines else '""'
            script = f'tell application "System Events" to keystroke ({expr})'
            r = subprocess.run(
                ["osascript", "-e", script], capture_output=True, text=True, timeout=20, check=False
            )
            if r.returncode == 0:
                return {
                    "ok": True,
                    "supported": True,
                    "action": "type_text",
                    "platform": plat,
                    "chars": len(data),
                }
            return {
                "ok": False,
                "supported": True,
                "action": "type_text",
                "platform": plat,
                "error": (r.stderr or "osascript fail")[:300],
            }
        if plat != "Windows":
            if shutil.which("xdotool"):
                r = subprocess.run(
                    ["xdotool", "type", "--clearmodifiers", "--delay", "12", "--", data],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                if r.returncode == 0:
                    return {
                        "ok": True,
                        "supported": True,
                        "action": "type_text",
                        "platform": plat,
                        "chars": len(data),
                    }
                return {
                    "ok": False,
                    "supported": True,
                    "action": "type_text",
                    "platform": plat,
                    "error": (r.stderr or "xdotool fail")[:300],
                }
            return {
                "ok": False,
                "supported": False,
                "action": "type_text",
                "platform": plat,
                "error": "Linux par xdotool installed nahi hai (type_text ke liye chahiye)",
            }
    except Exception as e:
        return {
            "ok": False,
            "supported": True,
            "action": "type_text",
            "platform": plat,
            "error": str(e)[:300],
        }
    return {
        "ok": False,
        "supported": False,
        "action": "type_text",
        "platform": plat,
        "error": "unsupported platform",
    }


def _read_screen(focus: str = "") -> dict[str, Any]:
    """Screen padho: screenshot + OCR (agar tesseract ho) + khuli windows ki list.

    Sirf approval ke baad chalta hai (app.action gate). Headless machine par
    graceful supported=false deta hai — jhootha data kabhi nahi.
    """
    plat = platform.system()
    fd, out_path = tempfile.mkstemp(prefix="victus_readscreen_", suffix=".png")
    os.close(fd)
    shot_ok = False
    try:
        if plat == "Windows":
            shot_ok = bool(_screenshot_windows(out_path).get("ok"))
        elif plat == "Darwin":
            cp = subprocess.run(
                ["screencapture", out_path], capture_output=True, text=True, timeout=20, check=False
            )
            shot_ok = cp.returncode == 0 and os.path.exists(out_path)
        else:
            for cmd in (
                ["scrot", out_path],
                ["import", "-window", "root", out_path],
                ["gnome-screenshot", "-f", out_path],
            ):
                if shutil.which(cmd[0]):
                    cp = subprocess.run(
                        cmd, capture_output=True, text=True, timeout=20, check=False
                    )
                    if cp.returncode == 0 and os.path.exists(out_path):
                        shot_ok = True
                        break
    except Exception:
        shot_ok = False
    ocr_text = ""
    if shot_ok:
        tess = shutil.which("tesseract")
        if tess:
            try:
                cp = subprocess.run(
                    [tess, out_path, "stdout"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                ocr_text = (cp.stdout or "")[:3500].strip()
            except Exception:
                ocr_text = ""
    windows: list[str] = []
    try:
        if plat == "Windows":
            r = _run_powershell(
                "Get-Process | Where-Object {$_.MainWindowTitle} | Select-Object -First 20 -ExpandProperty MainWindowTitle"
            )
            windows = [ln.strip() for ln in (r.get("stdout") or "").splitlines() if ln.strip()][:20]
        elif plat == "Darwin":
            cp = subprocess.run(
                [
                    "osascript",
                    "-e",
                    'tell application "System Events" to get name of first process whose frontmost is true',
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if (cp.stdout or "").strip():
                windows = [cp.stdout.strip()]
        else:
            if shutil.which("wmctrl"):
                cp = subprocess.run(
                    ["wmctrl", "-l"], capture_output=True, text=True, timeout=10, check=False
                )
                for ln in (cp.stdout or "").splitlines():
                    parts = ln.split(None, 3)
                    if len(parts) == 4 and parts[3].strip():
                        windows.append(parts[3].strip())
    except Exception:
        windows = windows or []
    if not shot_ok and not windows:
        return {
            "ok": False,
            "supported": False,
            "action": "read_screen",
            "platform": plat,
            "error": "Screen padh nahi paya — is machine par screenshot/window tool nahi mila (headless ho sakta hai). Windows laptop par PowerShell bridge se asal screen padhega; Linux par scrot/ImageMagick/wmctrl install karo.",
        }
    lines = _screen_lines(ocr_text)
    out: dict[str, Any] = {
        "ok": True,
        "supported": True,
        "action": "read_screen",
        "platform": plat,
        "screenshot_path": out_path if shot_ok else "",
        "screen_text": ocr_text,
        "screen_lines": lines,
        "active_window": _active_window_title() or "",
        "windows": windows[:20],
        "note": "OCR text approval ke baad mili hai. OCR tool na ho to windows list hi summary hai.",
    }
    if focus:
        out["focus"] = focus
        out["focus_matches"] = _focus_matches(lines, focus)
    return out


def _window_titles() -> list[str] | None:
    """Open window titles, ya None agar probe unavailable hai (unknown != fail)."""
    plat = platform.system()
    try:
        if plat == "Windows":
            r = _run_powershell(
                "Get-Process | Where-Object {$_.MainWindowTitle} | "
                "Select-Object -First 40 -ExpandProperty MainWindowTitle"
            )
            if not r.get("ok"):
                return None
            return [ln.strip() for ln in (r.get("stdout") or "").splitlines() if ln.strip()]
        if plat == "Darwin":
            return None
        if shutil.which("wmctrl"):
            cp = subprocess.run(
                ["wmctrl", "-l"], capture_output=True, text=True, timeout=10, check=False
            )
            titles: list[str] = []
            for ln in (cp.stdout or "").splitlines():
                parts = ln.split(None, 3)
                if len(parts) == 4 and parts[3].strip():
                    titles.append(parts[3].strip())
            return titles
    except Exception:
        return None
    return None


def _active_window_title() -> str | None:
    """Foreground window title (Windows); dusre platform par None (weak probe)."""
    if platform.system() != "Windows":
        return None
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
    try:
        r = _run_powershell(script)
        title = (r.get("stdout") or "").strip()
        return title or None
    except Exception:
        return None


def _screen_lines(text: str) -> list[str]:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return [ln[:160] for ln in lines[:60]]


def _focus_matches(lines: list[str], focus: str) -> list[str]:
    needle = (focus or "").strip().lower()
    if not needle:
        return []
    return [ln for ln in lines if needle in ln.lower()][:20]


_VERIFIABLE_ACTIONS = frozenset(
    {"clipboard_write", "screenshot", "focus_window", "open_app", "open_url"}
)


def _postcondition(
    action: str,
    args: dict[str, Any],
    result: dict[str, Any],
    pre_titles: list[str] | None,
) -> dict[str, Any]:
    """Action ke baad asal asar verify karo — sirf STRONG contrary evidence
    par fail hota hai; probe unavailable ho to passed=None (unknown), kabhi
    jhootha fail nahi. Evidence me kabhi user content (clipboard text) nahi
    jata — sirf lengths/window titles."""
    unknown: dict[str, Any] = {"checked": False, "passed": None, "evidence": ""}
    if not result.get("ok"):
        return unknown
    try:
        if action == "clipboard_write":
            rb = _clipboard_read()
            if rb.get("ok"):
                want = str(args.get("text") or "")
                got = str(rb.get("text") or "")
                if got == want or got.strip() == want.strip():
                    return {
                        "checked": True,
                        "passed": True,
                        "evidence": "clipboard readback match",
                    }
                return {
                    "checked": True,
                    "passed": False,
                    "evidence": (
                        f"clipboard readback mismatch (got {len(got)} chars, want {len(want)})"
                    ),
                }
            return unknown
        if action == "screenshot":
            path = str(result.get("path") or args.get("path") or "")
            if not path:
                return unknown
            size = os.path.getsize(path) if os.path.exists(path) else 0
            if size > 0:
                return {
                    "checked": True,
                    "passed": True,
                    "evidence": f"screenshot file {size} bytes",
                }
            return {
                "checked": True,
                "passed": False,
                "evidence": "screenshot file missing/empty",
            }
        if action == "focus_window":
            active = _active_window_title()
            if active:
                want = str(args.get("title") or "")
                return {
                    "checked": True,
                    "passed": want.lower() in active.lower(),
                    "evidence": f"active window: {active[:80]}",
                }
            return unknown
        if action == "open_app":
            titles = _window_titles()
            if titles is None:
                return unknown
            app = str(args.get("app") or "").lower()
            target = str(ALLOWED_APPS.get(app, app)).lower()
            needles = {n for n in (app, target) if n}
            hit = any(n in t.lower() for t in titles for n in needles)
            new_window = pre_titles is not None and len(titles) > len(pre_titles)
            if hit or new_window:
                return {
                    "checked": True,
                    "passed": True,
                    "evidence": f"window mila (total {len(titles)})",
                }
            return {
                "checked": True,
                "passed": None,
                "evidence": (
                    f"window match nahi mila — app background me ho sakta hai (total {len(titles)})"
                ),
            }
        if action == "open_url":
            titles = _window_titles()
            if titles is None:
                return unknown
            browsers = ("chrome", "edge", "firefox", "brave", "safari", "opera")
            hits = [t for t in titles if any(b in t.lower() for b in browsers)]
            if hits:
                return {
                    "checked": True,
                    "passed": True,
                    "evidence": f"browser window: {hits[0][:80]}",
                }
            return {
                "checked": True,
                "passed": None,
                "evidence": "browser window abhi nahi dikha — launch slow ho sakta hai",
            }
    except Exception:
        return unknown
    return unknown


def perform_action(action: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate + dispatch + postcondition verification (Phase 8).

    "ok" tabhi rehta hai jab asar verify bhi ho jaye (jahan probe strong
    ho). Strong mismatch par result ok=False — executor isey step.failed
    banata hai, evidence ke saath. Probe unavailable ho to passed=None
    (unknown), claim waise ka waisa.
    """
    try:
        spec_args: dict[str, Any] = validate_action(action, args)["args"]
    except Exception:
        spec_args = dict(args or {})
    pre_titles = _window_titles() if action in ("open_app", "focus_window", "open_url") else None
    result = _dispatch_action(action, args)
    if isinstance(result, dict) and result.get("ok") and action in _VERIFIABLE_ACTIONS:
        pc = _postcondition(action, spec_args, result, pre_titles)
        result["postcondition"] = pc
        if pc["checked"] and pc["passed"] is False:
            result["ok"] = False
            result["postcondition_failed"] = True
            result["error"] = f"postcondition failed: {pc['evidence']}"
    return result


def _dispatch_action(action: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = validate_action(action, args)
    action = spec["action"]
    args = spec["args"]

    if action == "clipboard_read":
        return _clipboard_read()

    if action == "clipboard_write":
        return _clipboard_write(str(args.get("text") or ""))

    if action == "read_screen":
        return _read_screen(str(args.get("focus") or ""))

    if not _is_windows():
        if action == "open_app":
            return _xplat_open_app(str(args["app"]))
        if action == "screenshot":
            _out = str(args.get("path") or "").strip() or os.path.join(
                tempfile.gettempdir(), "victus_screenshot.png"
            )
            return _xplat_screenshot(_out)
        if action == "type_text":
            return _xplat_type_text(str(args.get("text") or ""))
        return _unsupported(action, args)

    if action == "list_windows":
        script = "Get-Process | Where-Object {$_.MainWindowTitle} | Select-Object -First 40 Id,ProcessName,MainWindowTitle | ConvertTo-Json -Compress"
        r = _run_powershell(script)
        r.update({"action": action, "supported": True, "platform": "Windows"})
        return r

    if action == "lock_pc":
        r = _run_powershell("rundll32.exe user32.dll,LockWorkStation; 'locked'")
        r.update({"action": action, "supported": True, "platform": "Windows"})
        return r

    if action == "set_brightness":
        level = int(args.get("level", 50))
        r = _run_powershell(
            f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {level}); 'ok'"
        )
        r.update({"action": action, "supported": True, "platform": "Windows", "level": level})
        return r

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
        r = _run_powershell(script)
        r.update({"action": action, "supported": True, "platform": "Windows"})
        return r

    if action == "screen_info":
        script = r"""
Add-Type -AssemblyName System.Windows.Forms
$s = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
@{width=$s.Width;height=$s.Height;x=$s.X;y=$s.Y} | ConvertTo-Json -Compress
"""
        r = _run_powershell(script)
        r.update({"action": action, "supported": True, "platform": "Windows"})
        return r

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
        r = _run_powershell(script)
        r.update(
            {
                "action": action,
                "app": app,
                "target": target,
                "supported": True,
                "platform": "Windows",
            }
        )
        return r

    if action == "open_url":
        url = str(args["url"])
        script = f"Start-Process {json.dumps(url)}; 'ok'"
        r = _run_powershell(script)
        r.update({"action": action, "url": url, "supported": True, "platform": "Windows"})
        return r

    if action == "focus_window":
        title = str(args["title"]).replace("'", "''")
        script = (
            "$wshell = New-Object -ComObject WScript.Shell; "
            f"$ok = $wshell.AppActivate('{title}'); "
            "if ($ok) { 'ok' } else { Write-Error 'window not found'; exit 1 }"
        )
        r = _run_powershell(script)
        r.update(
            {"action": action, "title": args["title"], "supported": True, "platform": "Windows"}
        )
        return r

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
        script = (
            "$wshell = New-Object -ComObject WScript.Shell; "
            + focus
            + f"$wshell.SendKeys('{payload.replace(chr(39), chr(39) + chr(39))}'); 'ok'"
        )
        r = _run_powershell(script)
        r.update({"action": action, "supported": True, "platform": "Windows", "chars": len(text)})
        return r

    if action == "hotkey":
        keys = str(args["keys"])
        sendkeys_map = {
            "ctrl+c": "^c",
            "ctrl+v": "^v",
            "ctrl+x": "^x",
            "ctrl+a": "^a",
            "ctrl+s": "^s",
            "ctrl+z": "^z",
            "ctrl+shift+z": "^+z",
            "alt+tab": "%{TAB}",
            "alt+f4": "%{F4}",
            "enter": "{ENTER}",
            "esc": "{ESC}",
            "tab": "{TAB}",
            "shift+tab": "+{TAB}",
            "win+d": "^{ESC}d",
            "win+e": "^{ESC}e",
            "ctrl+t": "^t",
            "ctrl+w": "^w",
            "ctrl+l": "^l",
            "ctrl+f": "^f",
            "ctrl+r": "^r",
            "f5": "{F5}",
            "ctrl+shift+i": "^+{I}",
        }
        sk = sendkeys_map.get(keys)
        if not sk:
            return {
                "ok": False,
                "supported": True,
                "platform": "Windows",
                "action": action,
                "error": f"hotkey not mapped: {keys}",
            }
        script = (
            "$wshell = New-Object -ComObject WScript.Shell; " + f"$wshell.SendKeys('{sk}'); 'ok'"
        )
        r = _run_powershell(script)
        r.update({"action": action, "keys": keys, "supported": True, "platform": "Windows"})
        return r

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
        r = _run_powershell(script)
        r.update({"action": action, "x": x, "y": y, "supported": True, "platform": "Windows"})
        return r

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
        r = _run_powershell(script)
        r.update({"action": action, "amount": amount, "supported": True, "platform": "Windows"})
        return r

    return {"ok": False, "error": f"unhandled action: {action}"}
