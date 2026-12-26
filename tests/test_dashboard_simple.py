"""Dashboard simplicity regression tests (simple-core restart).

The dashboard must stay a single clean screen: orb + chat + mic, with
Brain/Voice/Safety in the settings drawer. Backend detail panels from
the old dashboard must not come back.
"""

from __future__ import annotations

from pathlib import Path

DASH = Path(__file__).resolve().parents[1] / "src" / "victus" / "dashboard.html"


def _html() -> str:
    return DASH.read_text(encoding="utf-8")


def test_dashboard_is_small_single_screen() -> None:
    html = _html()
    # old dashboard was ~89 KB of panels; the simple one stays lean
    # (limit bumped when router/proactive lines + API-key settings landed)
    assert len(html.encode("utf-8")) < 70_000
    for required in (
        "orbPanel",
        "messages",
        "instruction",
        "micBtn",
        "approvalCard",
        "drawer",
        "chatToggleBtn",
        "chatPanel",
        "chatCloseBtn",
        "brainCanvas",
        "agentLayer",
    ):
        assert f'id="{required}"' in html


def test_dashboard_has_no_backend_detail_panels() -> None:
    html = _html()
    for gone in (
        "armyBox",
        "memoryLog",
        "taskList",
        "stepsBox",
        "lastOutput",
        "agentsBox",
        "healthBox",
        "profileBox",
        "missionReportBox",
        "Army Mission Graph",
        "Live Events / Audit",
        "Mission Report",
    ):
        assert gone not in html, f"old clutter came back: {gone}"


def test_dashboard_wires_the_core_flows() -> None:
    html = _html()
    for needle in (
        "/voice/clean",  # mic speech is cleaned before it lands in chat
        "/chat",  # talk first
        "/plan",  # action requests become plans
        "/run_auto",  # plans actually run
        "/approve_and_continue",
        "/reject",
        "/brain/test",
        "/voice/config",
    ):
        assert needle in html


def test_dashboard_premium_orb_and_flow_feedback() -> None:
    html = _html()
    # Jarvis-premium orb: layered rings + floating particles, status only
    for marker in (
        "brainCanvas",
        "brain-core",
        "ring-a",
        "orbWrap",
        "requestAnimationFrame",
        "corner c-tl",
        "speaking",
        "listening",
        "edges.forEach",
        "pulses",
        "thinking",
        "anode",
        "orb-zoom",
        "pollAgents",
        "office-floor",
        "boss-node",
        "mindspace-bg",
        "/assets/mindspace.jpg",
        "marker",
        "mini-orb",
        "holo-table",
        "bubble",
        "flowSvg",
        "miniLayer",
        "mindStatus",
        "neural-edge",
        "neuralNodes",
        "spawnPulse",
        "brain/detect",
        "wakeBtn",
        "toggleWake",
        "__victusConverse",
        "brainLearnLine",
        "reflectBrain",
        "selfBrainLine",
        "buildBrain",
        "knowledgeLine",
        "layersLine",
    ):
        assert marker in html
    # the old ring-layer orb is gone — the brain sphere replaces it
    for gone in ("tick-ring", "seg-ring", "orb-textring", 'class="orb-core"'):
        assert gone not in html
        assert marker in html
    # no silent failures: health check, request timeouts, typing
    # indicator and retry actions must all be wired
    for marker in (
        "/health",
        "AbortController",
        "showTyping",
        "Dobara try karo",
        "Dobara bhejo",
        "pickVoice",
        "hi-IN",
        "en-IN",
        "getVoices",
    ):
        assert marker in html


def test_approval_card_hidden_until_needed() -> None:
    html = _html()
    # approval UI exists but stays hidden until the backend asks
    assert "#approvalCard{" in html
    assert "display:none" in html.split("#approvalCard{", 1)[1].split("}", 1)[0]
    assert "showApproval" in html and "hideApproval" in html


def test_chat_hidden_until_toggle_clicked() -> None:
    html = _html()
    # chat starts parked off-screen; the floating Chat button opens it
    assert 'id="chatToggleBtn"' in html
    assert 'onclick="openChat()"' in html
    assert 'onclick="closeChat()"' in html
    assert "body.chat-open .chat-panel" in html
    assert "translateX(calc(100% + 44px))" in html
    assert "body.chat-open #chatToggleBtn{display:none}" in html
