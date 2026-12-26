"""PC care: local system status (OpenUltron/JARVIS-style instant command).

Read-only, stdlib-only, works on Windows + Linux. No network, no tracking:
sirf apni machine ki woh info jo user ne maangi.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any


def _mem_linux() -> dict[str, Any]:
    try:
        info: dict[str, int] = {}
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                key, _, rest = line.partition(":")
                info[key.strip()] = int(rest.split()[0])  # kB
        total = info.get("MemTotal", 0)
        avail = info.get("MemAvailable")
        return {
            "total_mb": round(total / 1024),
            "available_mb": round(avail / 1024) if avail else None,
            "used_mb": round((total - avail) / 1024) if avail else None,
        }
    except Exception:
        return {}


def _windll() -> Any:
    """Windows-only ctypes.windll; dusre platforms par None (caller try/except me hai)."""
    import ctypes

    return getattr(ctypes, "windll", None)


def _mem_windows() -> dict[str, Any]:
    try:
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        ms = MS()
        ms.dwLength = ctypes.sizeof(MS)
        if _windll().kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
            return {
                "total_mb": round(ms.ullTotalPhys / 1048576),
                "available_mb": round(ms.ullAvailPhys / 1048576),
                "used_mb": round((ms.ullTotalPhys - ms.ullAvailPhys) / 1048576),
                "load_percent": ms.dwMemoryLoad,
            }
    except Exception:
        pass
    return {}


def _battery_linux() -> dict[str, Any] | None:
    try:
        base = "/sys/class/power_supply"
        for name in os.listdir(base):
            if not name.startswith("BAT"):
                continue
            cap = Path(base, name, "capacity").read_text(encoding="utf-8").strip()
            status = Path(base, name, "status").read_text(encoding="utf-8").strip()
            return {"percent": int(cap), "status": status}
    except Exception:
        pass
    return None


def _battery_windows() -> dict[str, Any] | None:
    try:
        import ctypes

        class SPS(ctypes.Structure):
            _fields_ = [
                ("ACLineStatus", ctypes.c_ubyte),
                ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte),
                ("Reserved1", ctypes.c_ubyte),
                ("BatteryLifeTime", ctypes.c_ulong),
                ("BatteryFullLifeTime", ctypes.c_ulong),
            ]

        s = SPS()
        if _windll().kernel32.GetSystemPowerStatus(ctypes.byref(s)) and s.BatteryLifePercent != 255:
            return {"percent": int(s.BatteryLifePercent), "plugged_in": bool(s.ACLineStatus)}
    except Exception:
        pass
    return None


def _uptime_seconds() -> float | None:
    try:
        with open("/proc/uptime", encoding="utf-8") as fh:
            return float(fh.read().split()[0])
    except Exception:
        pass
    try:
        return float(_windll().kernel32.GetTickCount64()) / 1000.0
    except Exception:
        return None


def _top_processes(limit: int = 5) -> list[dict[str, Any]]:
    # Linux /proc (utime+stime ticks after the comm field)
    try:
        procs: list[dict[str, Any]] = []
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open(f"/proc/{pid}/stat", encoding="utf-8") as fh:
                    head, _, rest = fh.read().rpartition(") ")
                comm = head.split("(", 1)[-1]
                fields = rest.split()
                ticks = int(fields[11]) + int(fields[12])
                procs.append({"pid": int(pid), "name": comm, "cpu_ticks": ticks})
            except Exception:
                continue
        procs.sort(key=lambda p: -p["cpu_ticks"])
        return procs[:limit]
    except Exception:
        pass
    # Windows best-effort via PowerShell
    try:
        out = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-Process | Sort-Object CPU -Descending | Select-Object -First 5 Name,Id | ConvertTo-Csv -NoTypeInformation",
            ],
            capture_output=True,
            text=True,
            timeout=6,
            check=False,
        )
        lines = [l for l in out.stdout.splitlines() if l.strip()][1:]
        res: list[dict[str, Any]] = []
        for line in lines:
            cols = [c.strip().strip('"') for c in line.split(",")]
            if len(cols) >= 2:
                res.append({"name": cols[0], "pid": int(cols[1]) if cols[1].isdigit() else None})
        return res
    except Exception:
        return []


def summarize(info: Mapping[str, Any]) -> str:
    lines = [
        f"PC status — {info.get('platform')} {info.get('platform_release')} ({info.get('hostname')})"
    ]
    m = info.get("memory_mb") or {}
    if m.get("total_mb"):
        lines.append(
            f"RAM: {m.get('used_mb')} MB used / {m.get('total_mb')} MB total ({m.get('available_mb')} MB free)"
        )
    d = info.get("disk") or {}
    if d.get("total_mb"):
        lines.append(
            f"Disk ({d.get('path')}): {d.get('used_mb', 0) / 1024:.1f} GB used / "
            f"{d.get('total_mb', 0) / 1024:.1f} GB ({d.get('free_mb', 0) / 1024:.1f} GB free)"
        )
    b = info.get("battery")
    if b:
        extra = ""
        if b.get("status"):
            extra = f" ({b['status']})"
        elif b.get("plugged_in"):
            extra = " (plugged-in)"
        lines.append(f"Battery: {b.get('percent')}%" + extra)
    if info.get("uptime_minutes") is not None:
        mins = info["uptime_minutes"]
        lines.append(
            f"Uptime: {mins} minutes ({mins / 60:.1f} hours) · CPU cores: {info.get('cpu_count')}"
        )
    if info.get("temp_junk_mb"):
        lines.append(
            f"Temp files: {info['temp_junk_mb']} MB (Victus auto-delete nahi karta — sirf report)"
        )
    tp = info.get("top_processes") or []
    if tp:
        lines.append("Top processes: " + ", ".join(str(p.get("name")) for p in tp))
    return "\n".join(lines)


def _dir_size_mb(path: str, max_entries: int = 8000) -> int:
    total = 0
    count = 0
    try:
        for _root, _dirs, files in os.walk(path):
            for name in files:
                count += 1
                if count > max_entries:
                    return total // 1048576
                try:
                    total += os.path.getsize(os.path.join(_root, name))
                except Exception:
                    pass
    except Exception:
        pass
    return total // 1048576


def gather_system_info(root: str | None = None) -> dict[str, Any]:
    root = root or os.getcwd()
    info: dict[str, Any] = {
        "ok": True,
        "platform": platform.system(),
        "platform_release": platform.release(),
        "machine": platform.machine(),
        "python_version": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "hostname": platform.node(),
    }
    info["memory_mb"] = _mem_linux() or _mem_windows()
    try:
        du = shutil.disk_usage(root)
        info["disk"] = {
            "path": str(root),
            "total_mb": du.total // 1048576,
            "used_mb": du.used // 1048576,
            "free_mb": du.free // 1048576,
        }
    except Exception:
        info["disk"] = {}
    info["battery"] = _battery_linux() or _battery_windows()
    up = _uptime_seconds()
    info["uptime_minutes"] = int(up // 60) if up else None
    _getloadavg = getattr(os, "getloadavg", None)  # POSIX-only; Windows par None
    info["load_average"] = [f"{x:.2f}" for x in _getloadavg()] if _getloadavg else None
    info["top_processes"] = _top_processes()
    info["temp_junk_mb"] = _dir_size_mb(tempfile.gettempdir())
    info["summary"] = summarize(info)
    return info
