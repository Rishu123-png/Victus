"""Advanced round 2: weather, jokes, timer, youtube play, clipboard write,
brightness validation, PC temp junk, routing."""

import platform

import pytest

from victus import agents, app_control, planner, system_info, weather
from victus.service import VictusService


def test_weather_fetch_fake_opener() -> None:
    seen = []

    def fake(url):
        seen.append(url)
        return {
            "current_condition": [
                {
                    "temp_C": "29",
                    "FeelsLikeC": "32",
                    "humidity": "64",
                    "windspeedKmph": "11",
                    "weatherDesc": [{"value": "Sunny"}],
                }
            ]
        }

    w = weather.fetch_weather("Delhi", opener=fake)
    assert seen and "wttr.in/Delhi" in seen[0]
    assert w["temp_c"] == 29 and w["feels_like_c"] == 32 and w["condition"] == "Sunny"
    assert "29°C" in weather.summarize_weather(w)
    with pytest.raises(weather.WeatherError):
        weather.fetch_weather(
            "Delhi", opener=lambda u: (_ for _ in ()).throw(ConnectionError("down"))
        )


def test_weather_intent_cities() -> None:
    assert weather.weather_intent_city("weather in Mumbai") == "Mumbai"
    assert weather.weather_intent_city("Delhi ka mausam kaisa hai") == "Delhi"
    assert weather.weather_intent_city("mausam batao") == weather.DEFAULT_CITY
    assert weather.weather_intent_city("hello victus") is None


def test_planner_round2_shortcuts() -> None:
    p = planner.rule_plan("play lofi music on youtube")
    s = p["steps"][0]
    assert s["input"]["action"] == "open_url"
    assert "search_query=lofi+music" in s["input"]["args"]["url"]

    p2 = planner.rule_plan("copy karo: hello victus world")
    s2 = p2["steps"][0]
    assert s2["input"]["action"] == "clipboard_write"
    assert s2["input"]["args"]["text"] == "hello victus world"

    p3 = planner.rule_plan("5 minute ka timer lagao")
    s3 = p3["steps"][0]
    assert s3["capability"] == "reminder.set"
    assert s3["input"]["delay_seconds"] == 300


def test_routing_weather_timer() -> None:
    assert agents.route_instruction("Delhi ka mausam kaisa hai").name == "research"
    assert agents.route_instruction("5 minute ka timer lagao").name == "boss"


def test_clipboard_write_and_brightness_validation() -> None:
    r = app_control.perform_action("clipboard_write", {"text": "hello"})
    assert r["action"] == "clipboard_write"
    with pytest.raises(ValueError):
        app_control.perform_action("set_brightness", {"level": "abc"})
    if platform.system().lower() != "windows":
        r2 = app_control.perform_action("set_brightness", {"level": 50})
        assert r2["supported"] is False  # Linux: graceful unsupported, no crash


def test_system_info_temp_junk() -> None:
    info = system_info.gather_system_info(".")
    assert isinstance(info["temp_junk_mb"], int)
    assert info["temp_junk_mb"] >= 0


def test_chat_joke_timer_weather(tmp_path, monkeypatch) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))

    r = svc.chat("joke sunao")
    assert r["mode"] == "joke" and r["reply"]

    r2 = svc.chat("5 minute ka timer lagao")
    assert r2["mode"] == "timer"
    assert any("Timer" in x["text"] for x in svc.list_reminders()["reminders"])

    monkeypatch.setattr(
        weather,
        "fetch_weather",
        lambda city=None, **k: {
            "city": city or "Delhi",
            "temp_c": 30,
            "feels_like_c": 33,
            "humidity": 55,
            "wind_kmh": 9,
            "condition": "Sunny",
        },
    )
    r3 = svc.chat("weather in Mumbai")
    assert r3["mode"] == "weather"
    assert "°C" in r3["reply"] and "Mumbai" in r3["reply"]
