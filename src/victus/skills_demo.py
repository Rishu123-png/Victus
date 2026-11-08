"""Demo skill registry — the shape every real department will follow.

Skills declare capabilities. They do not check permissions, do not call the
model, and do not know a channel exists. That asymmetry is the security model:
authority lives in the kernel, and the skill cannot see it.

This file exists so `victus skills` prints something real and so the Phase 0
tests exercise the kernel against realistic effect classes.
"""

from __future__ import annotations

from .kernel import Capability, Channel, Effect

_TEXT_VOICE = frozenset({Channel.TEXT, Channel.REMOTE, Channel.VOICE})
_TEXT_REMOTE = frozenset({Channel.TEXT, Channel.REMOTE})
_TEXT_ONLY = frozenset({Channel.TEXT})


def demo_registry() -> list[Capability]:
    """Capabilities from the Phase 0/1 slices only — no speculative tools."""
    return [
        # --- Research Lab (read-only, safe)
        Capability(
            "research.fetch",
            Effect.PURE,
            _TEXT_VOICE,
            resources=("https://",),
            reversible_note="network read",
        ),
        Capability("research.summarise", Effect.PURE, _TEXT_VOICE),
        # --- Media Studio (local, reversible)
        Capability(
            "media.render", Effect.REVERSIBLE, _TEXT_REMOTE, resources=("~/VICTUS/exports/",)
        ),
        Capability(
            "media.subtitle", Effect.REVERSIBLE, _TEXT_REMOTE, resources=("~/VICTUS/exports/",)
        ),
        # --- Social Studio (external, irreversible)
        Capability(
            "social.publish",
            Effect.IRREVERSIBLE,
            _TEXT_REMOTE,
            resources=("instagram:axonix", "youtube:axonix"),
        ),
        # --- PC Workspace
        Capability("file.search", Effect.PURE, _TEXT_VOICE),
        Capability("file.move", Effect.REVERSIBLE, _TEXT_ONLY, resources=("~/VICTUS/workspace/",)),
        Capability(
            "file.delete", Effect.IRREVERSIBLE, _TEXT_ONLY, resources=("~/VICTUS/workspace/",)
        ),
        # --- Automation
        Capability("automation.schedule", Effect.REVERSIBLE, _TEXT_REMOTE),
    ]
    # NOTE: there is deliberately no "run shell" capability. Arbitrary shell is
    # not a low-permission tool that needs a guard — it is absent by design.
    # Allowing it later means a versioned library of reviewed scripts with
    # typed arguments, never model-generated command text.
