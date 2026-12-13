"""Web/research tools for Victus (stdlib-only, sandbox-safe).

Sandbox allows outbound internet only to:
github.com, codeload.github.com, api.github.com, registry.npmjs.org, pypi.org, files.pythonhosted.org

Fetched content is untrusted external data.
"""

from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from typing import Any


ALLOWED_HOSTS = {
    "github.com",
    "codeload.github.com",
    "api.github.com",
    "registry.npmjs.org",
    "pypi.org",
    "files.pythonhosted.org",
}


def _host_allowed(url: str) -> bool:
    try:
        host = urllib.parse.urlparse(url).hostname or ""
    except Exception:
        return False
    return host in ALLOWED_HOSTS


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript"}:
            self._skip += 1
        if tag in {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "tr", "pre"}:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self._skip > 0:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if self._skip == 0:
            t = data.strip()
            if t:
                self._parts.append(t)

    def text(self) -> str:
        s = "\n".join(self._parts)
        s = re.sub(r"\n{3,}", "\n\n", s)
        return s.strip()


def _get_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "Victus/0.1", "Accept": "application/json"}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(300000).decode("utf-8", errors="replace"))


def fetch_url(url: str, *, timeout: int = 20, max_chars: int = 12000) -> dict[str, Any]:
    if not _host_allowed(url):
        return {"url": url, "error": f"host not allowed in sandbox; allowed={sorted(ALLOWED_HOSTS)}"}
    req = urllib.request.Request(url, headers={"User-Agent": "Victus/0.1"}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(300000)
        content_type = r.headers.get("Content-Type", "")
        final_url = r.geturl()
    text_raw = raw.decode("utf-8", errors="replace")
    # JSON
    if "application/json" in content_type.lower():
        try:
            obj = json.loads(text_raw)
            text = json.dumps(obj, indent=2, ensure_ascii=False)[:max_chars]
        except Exception:
            text = text_raw[:max_chars]
    elif "html" in content_type.lower() or "<html" in text_raw.lower():
        p = _TextExtractor()
        p.feed(text_raw)
        text = p.text()
    else:
        text = text_raw
    text = html.unescape(text)
    if len(text) > max_chars:
        text = text[:max_chars] + "\n...[truncated]"
    return {"url": url, "final_url": final_url, "content_type": content_type, "text": text}


def _clean_search_query(query: str) -> str:
    q = query.lower().strip()
    for p in ("search ", "find ", "best ", "top ", "latest ", "how to ", "what is ", "who is "):
        if q.startswith(p):
            q = q[len(p):]
    return q.strip() or query


def search_github_repos(query: str, *, max_results: int = 5) -> list[dict[str, Any]]:
    q_clean = _clean_search_query(query)
    q = urllib.parse.quote_plus(q_clean)
    url = f"https://api.github.com/search/repositories?q={q}&per_page={max_results}&sort=stars&order=desc"
    data = _get_json(url)
    items = []
    for it in (data.get("items") or [])[:max_results]:
        desc = (it.get("description") or "").strip()
        items.append({
            "title": it.get("full_name"),
            "url": it.get("html_url"),
            "snippet": desc[:300],
            "stars": it.get("stargazers_count"),
            "language": it.get("language"),
        })
    # prefer results with description
    items.sort(key=lambda x: (0 if x.get("snippet") else 1, -(x.get("stars") or 0)))
    return items


def search_pypi(query: str, *, max_results: int = 5) -> list[dict[str, Any]]:
    # PyPI simple search API is limited; use the package endpoint heuristic and /simple index fallback.
    # Best-effort: try exact/project name, then search via pypi.org/search/?q= (HTML) is not JSON.
    results: list[dict[str, Any]] = []
    name = query.strip().lower().replace(" ", "-")
    for candidate in [name, query.strip().lower().replace(" ", "_")]:
        try:
            url = f"https://pypi.org/pypi/{urllib.parse.quote(candidate)}/json"
            data = _get_json(url)
            info = data.get("info") or {}
            results.append({
                "title": info.get("name") or candidate,
                "url": info.get("project_url") or f"https://pypi.org/project/{candidate}/",
                "snippet": (info.get("summary") or "")[:300],
                "version": info.get("version"),
            })
            break
        except Exception:
            continue
    return results[:max_results]


def search_web(query: str, *, max_results: int = 5, timeout: int = 20) -> dict[str, Any]:
    """Best-effort search within sandbox-allowed hosts (GitHub/PyPI)."""
    results: list[dict[str, Any]] = []
    errors: list[str] = []
    ql = query.lower()

    # Heuristics
    try:
        if "pypi" in ql or "python package" in ql or "pip " in ql:
            results.extend(search_pypi(query, max_results=max_results))
        else:
            results.extend(search_github_repos(query, max_results=max_results))
    except Exception as e:
        errors.append(f"github/pypi search: {e}")

    # If query looks like python package and github gave nothing useful, try pypi
    if not results:
        try:
            results.extend(search_pypi(query, max_results=max_results))
        except Exception as e:
            errors.append(f"pypi: {e}")

    return {
        "query": query,
        "results": results[:max_results],
        "count": len(results[:max_results]),
        "source": "sandbox_allowed_hosts (github/pypi)",
        "note": "General web/Google search is not available in this sandbox; Victus searched allowed sources (GitHub/PyPI).",
        "errors": errors,
    }
