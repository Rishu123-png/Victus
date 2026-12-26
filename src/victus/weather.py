"""Weather — Jarvis/OpenUltron classic instant command.

wttr.in se current weather (koi API key nahi chahiye). Network na ho to
WeatherError — caller graceful message deta hai. Opener injectable hai
taaki tests bina network ke chalein.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

DEFAULT_CITY = "New Delhi"


class WeatherError(RuntimeError):
    pass


def _default_opener(url: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": "Victus/1.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        data: dict[str, Any] = json.loads(resp.read().decode("utf-8", errors="replace"))
        return data


def fetch_weather(
    city: str | None = None,
    *,
    opener: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    city = (city or DEFAULT_CITY).strip() or DEFAULT_CITY
    url = "https://wttr.in/" + urllib.parse.quote(city) + "?format=j1"
    fn = opener or _default_opener
    try:
        data = fn(url)
    except Exception as e:
        raise WeatherError(f"weather fetch fail: {e}") from e
    try:
        cur = (data.get("current_condition") or [{}])[0]
        desc = ((cur.get("weatherDesc") or [{}])[0] or {}).get("value", "")
        return {
            "city": city,
            "temp_c": int(float(cur.get("temp_C", 0))),
            "feels_like_c": int(float(cur.get("FeelsLikeC", 0))),
            "humidity": int(float(cur.get("humidity", 0))),
            "wind_kmh": int(float(cur.get("windspeedKmph", 0))),
            "condition": str(desc),
        }
    except WeatherError:
        raise
    except Exception as e:
        raise WeatherError(f"weather parse fail: {e}") from e


def summarize_weather(w: dict[str, Any]) -> str:
    return (
        f"{w['city']} me abhi {w['temp_c']}°C hai ({w['condition']}), "
        f"feels like {w['feels_like_c']}°C, humidity {w['humidity']}%, "
        f"hawa {w['wind_kmh']} km/h chal rahi hai."
    )


def _clean_city(city: str) -> str:
    city = city.strip().strip("?.")
    city = re.sub(r"\s+(me|mein|ka|ki)$", "", city, flags=re.IGNORECASE).strip()
    return city


def weather_intent_city(text: str) -> str | None:
    """'weather in Mumbai' / 'Delhi ka mausam' / 'mausam batao' -> city ya None."""
    raw = text or ""
    low = raw.lower()
    if "mausam" not in low and "weather" not in low:
        return None
    m = re.search(r"weather\s+in\s+([a-zA-Z][a-zA-Z ]{1,30})", raw, re.IGNORECASE)
    if m:
        return _clean_city(m.group(1))
    m = re.search(r"([a-zA-Z][a-zA-Z ]{1,30}?)\s+ka\s+mausam", raw, re.IGNORECASE)
    if m:
        return _clean_city(m.group(1))
    m = re.search(r"mausam\s+(?:batao|kaisa hai)\s+([a-zA-Z][a-zA-Z ]{1,30})", raw, re.IGNORECASE)
    if m:
        return _clean_city(m.group(1))
    return DEFAULT_CITY
