"""Media helpers: SVG card render + social draft files (module-level)."""

from __future__ import annotations

import os
import re
from typing import Any

from .executor import new_id


def _svg_wrap(text: str, width: int = 26, max_lines: int = 4) -> list[str]:
    words = str(text or "").split()
    lines: list[str] = []
    cur = ""
    for w in words:
        if len(cur) + (1 if cur else 0) + len(w) > width and cur:
            lines.append(cur)
            cur = w
            if len(lines) >= max_lines:
                break
        else:
            cur = f"{cur} {w}".strip()
    if cur and len(lines) < max_lines:
        lines.append(cur)
    return lines or ["Victus"]


def render_media_card(root: str, inp: dict[str, Any]) -> dict[str, Any]:
    """Asal local render: title/subtitle se SVG card file banao (exports/ me)."""
    import xml.sax.saxutils as _xml

    title = str(
        inp.get("title")
        or inp.get("text")
        or inp.get("prompt")
        or inp.get("topic")
        or "Victus Card"
    ).strip()
    subtitle = str(
        inp.get("subtitle") or inp.get("description") or inp.get("caption") or ""
    ).strip()
    if subtitle == title:
        subtitle = ""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "card"
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675" viewBox="0 0 1200 675">',
        (
            '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
            '<stop offset="0" stop-color="#04121F"/><stop offset="1" stop-color="#07354D"/></linearGradient></defs>'
        ),
        '<rect width="1200" height="675" fill="url(#g)"/>',
        '<rect x="0" y="0" width="1200" height="10" fill="#22D3EE"/>',
    ]
    y = 300
    for ln in _svg_wrap(title):
        parts.append(
            f'<text x="600" y="{y}" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="64" font-weight="700" fill="#FFFFFF">{_xml.escape(ln)}</text>'
        )
        y += 76
    if subtitle:
        parts.append(
            f'<text x="600" y="{y + 30}" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="34" fill="#9FD8FF">{_xml.escape(subtitle[:90])}</text>'
        )
    parts.append(
        '<text x="600" y="630" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="24" fill="#5FB6D9">VICTUS</text></svg>'
    )
    svg = "".join(parts)
    rel_dir = "exports"
    os.makedirs(os.path.join(root, rel_dir), exist_ok=True)
    fname = f"card-{slug}-{new_id('m')}.svg"
    rel = os.path.join(rel_dir, fname).replace(os.sep, "/")
    with open(os.path.join(root, rel), "w", encoding="utf-8") as fh:
        fh.write(svg)
    return {
        "ok": True,
        "capability": "media.render",
        "path": rel,
        "title": title[:120],
        "format": "svg",
        "rendered": True,
    }


def save_social_draft(root: str, inp: dict[str, Any]) -> dict[str, Any]:
    """social.publish asal me ready draft file banata hai — Victus khud kabhi post nahi karta."""
    platform = str(inp.get("platform") or "instagram").strip().lower() or "instagram"
    text = str(
        inp.get("text") or inp.get("caption") or inp.get("content") or inp.get("title") or ""
    ).strip()
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:30] or "post"
    rel_dir = os.path.join("data", "social_drafts")
    os.makedirs(os.path.join(root, rel_dir), exist_ok=True)
    fname = f"{platform}-{slug}-{new_id('d')}.txt"
    rel = os.path.join(rel_dir, fname).replace(os.sep, "/")
    body = (
        f"Platform: {platform}\n\n{text}\n\n---\n"
        "Draft only — Victus ne khud kuch post nahi kiya. "
        "Asal post karne ke liye tum khud is text ko copy karke platform par lagao."
    )
    with open(os.path.join(root, rel), "w", encoding="utf-8") as fh:
        fh.write(body)
    return {
        "ok": True,
        "capability": "social.publish",
        "posted": False,
        "draft_path": rel,
        "platform": platform,
    }
