"""Security-boundary tests. They must pass with no network and no model."""

from __future__ import annotations

import pytest

from victus.kernel import Capability, Channel, CheckRequest, Decision, Effect, Grant, Taint, check

PUBLISH = Capability(
    "social.publish",
    Effect.IRREVERSIBLE,
    frozenset({Channel.TEXT, Channel.REMOTE}),
    resources=("instagram:axonix",),
)
DELETE = Capability(
    "file.delete",
    Effect.IRREVERSIBLE,
    frozenset({Channel.TEXT}),
    resources=("~/VICTUS/workspace/",),
)
SEARCH = Capability(
    "file.search", Effect.PURE, frozenset({Channel.TEXT, Channel.REMOTE, Channel.VOICE})
)
MOVE = Capability(
    "file.move",
    Effect.REVERSIBLE,
    frozenset({Channel.TEXT, Channel.REMOTE}),
    resources=("~/VICTUS/workspace/",),
)


def test_pure_capability_allowed_from_voice() -> None:
    v = check(CheckRequest(capability=SEARCH, channel=Channel.VOICE))
    assert v.decision is Decision.ALLOW and v.may_execute


def test_channel_not_permitted_is_denied() -> None:
    v = check(CheckRequest(capability=DELETE, channel=Channel.VOICE))
    assert v.decision is Decision.DENY
    assert "not permitted" in v.reasons[0]


def test_voice_cannot_publish() -> None:
    """A YouTube video playing in the room is an instruction source."""
    v = check(CheckRequest(capability=PUBLISH, channel=Channel.VOICE))
    assert v.decision is Decision.DENY


def test_automation_cannot_publish_without_human() -> None:
    v = check(CheckRequest(capability=PUBLISH, channel=Channel.TEXT, tainted=Taint.UNTRUSTED))
    assert v.decision is Decision.REQUIRE_APPROVAL


def test_untrusted_content_cannot_authorise_deletion() -> None:
    """The core anti-prompt-injection rule."""
    v = check(
        CheckRequest(
            capability=DELETE,
            channel=Channel.TEXT,
            resource="~/VICTUS/workspace/old",
            tainted=Taint.UNTRUSTED,
        )
    )
    assert v.decision is Decision.REQUIRE_APPROVAL
    assert any("untrusted" in r for r in v.reasons)


def test_irreversible_from_text_still_needs_approval_even_with_grant() -> None:
    grants = (Grant("social.publish", "*", Channel.TEXT),)
    v = check(
        CheckRequest(
            capability=PUBLISH, channel=Channel.TEXT, resource="instagram:axonix", grants=grants
        )
    )
    assert v.decision is Decision.REQUIRE_APPROVAL


def test_reversible_needs_a_grant_scoped_to_the_resource() -> None:
    none = check(
        CheckRequest(capability=MOVE, channel=Channel.TEXT, resource="~/VICTUS/workspace/a.txt")
    )
    assert none.decision is Decision.REQUIRE_APPROVAL

    covered = check(
        CheckRequest(
            capability=MOVE,
            channel=Channel.TEXT,
            resource="~/VICTUS/workspace/a.txt",
            grants=(Grant("file.move", "~/VICTUS/workspace/", Channel.TEXT),),
        )
    )
    assert covered.decision is Decision.ALLOW


def test_grant_for_other_channel_does_not_leak() -> None:
    v = check(
        CheckRequest(
            capability=MOVE,
            channel=Channel.REMOTE,
            resource="~/VICTUS/workspace/a",
            grants=(Grant("file.move", "~/VICTUS/workspace/", Channel.TEXT),),
        )
    )
    assert v.decision is Decision.REQUIRE_APPROVAL


def test_grant_does_not_escape_its_prefix() -> None:
    """`/workspace/` must not cover `/workspace-secret/`."""
    v = check(
        CheckRequest(
            capability=MOVE,
            channel=Channel.TEXT,
            resource="~/VICTUS/workspace-secret/a",
            grants=(Grant("file.move", "~/VICTUS/workspace/", Channel.TEXT),),
        )
    )
    assert v.decision is Decision.REQUIRE_APPROVAL


def test_capability_with_no_channels_cannot_be_built() -> None:
    with pytest.raises(ValueError):
        Capability("system.shell", Effect.IRREVERSIBLE, frozenset())


def test_verdict_always_records_a_reason() -> None:
    for ch in Channel:
        for cap in (PUBLISH, DELETE, SEARCH, MOVE):
            v = check(CheckRequest(capability=cap, channel=ch))
            assert v.reasons, "a decision without a reason cannot be shown to the user"
