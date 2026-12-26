"""Small service layer wiring store, kernel, executor and approvals.

Phase 3 modularization: implementation split by responsibility into
service_brain / service_pc / service_core / service_chat /
service_missions / service_learning / service_voice (mixin sections),
service_media (module-level helpers) and service_base (shared interface).
Public API — VictusService and the re-exported helpers below — is unchanged.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from . import skills
from .kernel import Grant
from .service_brain import BrainMixin
from .service_chat import ChatMixin
from .service_core import CoreMixin, build_executor, demo_caps
from .service_learning import LearningMixin
from .service_media import render_media_card, save_social_draft
from .service_missions import MissionMixin
from .service_pc import PcMixin
from .service_voice import VoiceMixin

__all__ = [
    "VictusService",
    "build_executor",
    "demo_caps",
    "render_media_card",
    "save_social_draft",
]


@dataclass
class VictusService(
    BrainMixin, PcMixin, CoreMixin, ChatMixin, MissionMixin, LearningMixin, VoiceMixin
):
    db_path: str
    grants: tuple[Grant, ...] = ()
    workspace_root: str | None = None
    config_path: str | None = None

    def __post_init__(self) -> None:
        # Opt-in drop-in skill plugins (VICTUS_ENABLE_PLUGINS=1): user ke
        # famous-repo skills Victus ke andar load hote hain. Default OFF.
        if os.environ.get("VICTUS_ENABLE_PLUGINS", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }:
            try:
                base = os.environ.get("VICTUS_PLUGINS_DIR") or os.path.join(
                    os.path.dirname(self.db_path) or ".", "plugins"
                )
                skills.load_plugin_skills(base)
            except Exception:
                pass
        # Persisted disabled skills (set_skill_enabled) dobara apply karo.
        try:
            _store = self._brain_store_load()
            for _disabled_name in _store.get("disabled_skills") or []:
                skills.set_skill_enabled(str(_disabled_name), False)
        except Exception:
            pass
