from __future__ import annotations

from victus import app_control

# Postcondition probes are monkeypatched: headless CI has no real windows /
# clipboard, and the logic under test is pass/fail/unknown decision making.


def _stub_dispatch(monkeypatch, result):
    monkeypatch.setattr(app_control, "_dispatch_action", lambda action, args=None: dict(result))


def test_focus_window_postcondition_pass(monkeypatch) -> None:
    _stub_dispatch(monkeypatch, {"ok": True, "action": "focus_window"})
    monkeypatch.setattr(app_control, "_window_titles", lambda: ["Notes - Notepad"])
    monkeypatch.setattr(app_control, "_active_window_title", lambda: "Notes - Notepad")
    r = app_control.perform_action("focus_window", {"title": "Notes"})
    assert r["ok"] is True
    assert r["postcondition"]["passed"] is True


def test_focus_window_postcondition_strong_fail(monkeypatch) -> None:
    _stub_dispatch(monkeypatch, {"ok": True, "action": "focus_window"})
    monkeypatch.setattr(app_control, "_window_titles", lambda: ["Calculator"])
    monkeypatch.setattr(app_control, "_active_window_title", lambda: "Calculator")
    r = app_control.perform_action("focus_window", {"title": "Notes"})
    assert r["ok"] is False
    assert r["postcondition_failed"] is True
    assert r["postcondition"]["passed"] is False


def test_probe_unavailable_is_unknown_not_failure(monkeypatch) -> None:
    _stub_dispatch(monkeypatch, {"ok": True, "action": "focus_window"})
    monkeypatch.setattr(app_control, "_window_titles", lambda: None)
    monkeypatch.setattr(app_control, "_active_window_title", lambda: None)
    r = app_control.perform_action("focus_window", {"title": "Notes"})
    assert r["ok"] is True
    assert r["postcondition"] == {"checked": False, "passed": None, "evidence": ""}


def test_clipboard_readback_match_and_mismatch(monkeypatch) -> None:
    _stub_dispatch(monkeypatch, {"ok": True, "action": "clipboard_write"})
    monkeypatch.setattr(
        app_control, "_clipboard_read", lambda: {"ok": True, "text": "expected text"}
    )
    r = app_control.perform_action("clipboard_write", {"text": "expected text"})
    assert r["ok"] is True and r["postcondition"]["passed"] is True

    monkeypatch.setattr(
        app_control, "_clipboard_read", lambda: {"ok": True, "text": "something else entirely"}
    )
    r2 = app_control.perform_action("clipboard_write", {"text": "expected text"})
    assert r2["ok"] is False
    assert "expected text" not in r2["postcondition"]["evidence"]  # no content leak


def test_screenshot_postcondition(tmp_path, monkeypatch) -> None:
    shot = tmp_path / "s.png"
    shot.write_bytes(b"\x89PNG")
    _stub_dispatch(monkeypatch, {"ok": True, "action": "screenshot", "path": str(shot)})
    r = app_control.perform_action("screenshot", {"path": str(shot)})
    assert r["ok"] is True and r["postcondition"]["passed"] is True

    _stub_dispatch(
        monkeypatch,
        {"ok": True, "action": "screenshot", "path": str(tmp_path / "gone.png")},
    )
    r2 = app_control.perform_action("screenshot", {"path": str(tmp_path / "gone.png")})
    assert r2["ok"] is False and r2["postcondition"]["passed"] is False


def test_open_app_weak_evidence_stays_unknown(monkeypatch) -> None:
    _stub_dispatch(monkeypatch, {"ok": True, "action": "open_app"})
    seq = iter([["Existing Window"], ["Existing Window"]])
    monkeypatch.setattr(app_control, "_window_titles", lambda: next(seq))
    r = app_control.perform_action("open_app", {"app": "chrome"})
    assert r["ok"] is True  # background launch possible — never a false fail
    assert r["postcondition"]["passed"] is None


def test_open_app_new_window_passes(monkeypatch) -> None:
    _stub_dispatch(monkeypatch, {"ok": True, "action": "open_app"})
    seq = iter([["Existing Window"], ["Existing Window", "New Tab - Google Chrome"]])
    monkeypatch.setattr(app_control, "_window_titles", lambda: next(seq))
    r = app_control.perform_action("open_app", {"app": "chrome"})
    assert r["ok"] is True and r["postcondition"]["passed"] is True


def test_screen_lines_and_focus_matches() -> None:
    text = "  File   Edit  \n\nSave As...\nCancel\n  Quit  "
    lines = app_control._screen_lines(text)
    assert lines == ["File   Edit", "Save As...", "Cancel", "Quit"]
    assert app_control._focus_matches(lines, "save") == ["Save As..."]
    assert app_control._focus_matches(lines, "") == []


def test_validation_still_raises_before_dispatch() -> None:
    import pytest

    with pytest.raises(ValueError):
        app_control.perform_action("open_app", {"app": "victusnonexistentapp123"})
    with pytest.raises(ValueError):
        app_control.perform_action("read_screen_typo", {})
