"""Shared interface for VictusService mixins (Phase 3 modularization).

Har section-module (service_brain/service_core/...) apni methods rakhta hai;
dusre sections ki methods jo yahan se call hoti hain unke signatures yahan
stubs ke roop me hain taaki mypy har mixin ko standalone type-check kar sake.
Runtime par asal implementation hamesha kisi mixin se milti hai (ServiceBase
MRO me sabse peeche hai). Dataclass fields yahan bhi isi order/defaults ke
saath declare hain taaki VictusService.__init__ signature bilkul same rahe.
"""

from __future__ import annotations

from typing import Any

from . import reminders, tasks
from .events import EventStore
from .gateway import Gateway
from .kernel import Grant


class ServiceBase:
    db_path: str
    grants: tuple[Grant, ...] = ()
    workspace_root: str | None = None
    config_path: str | None = None

    def _brain_learn_summary(self) -> dict[str, Any]:
        raise NotImplementedError

    def _knowledge_summary(self) -> dict[str, Any]:
        raise NotImplementedError

    def _self_brain_summary(self) -> dict[str, Any]:
        raise NotImplementedError

    def brain_learning_report(self) -> dict[str, Any]:
        raise NotImplementedError

    def self_brain_status(self) -> dict[str, Any]:
        raise NotImplementedError

    def _brain_learned_context(self, instruction: str) -> str:
        raise NotImplementedError

    def _self_brain_suggest(self, instruction: str) -> dict[str, Any] | None:
        raise NotImplementedError

    def build_gateway(
        self, purpose: str = "planner", *, complexity: str = "standard", privacy: str = "normal"
    ) -> tuple[Gateway | None, str | None]:
        raise NotImplementedError

    def reflect_task(self, task_id: str) -> dict[str, Any]:
        raise NotImplementedError

    def make_patch_proposal_plan(
        self, task_id: str, *, extra: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        raise NotImplementedError

    def security_scan(self, *, limit: int = 50) -> dict[str, Any]:
        raise NotImplementedError

    def mcp_list_tools(self) -> dict[str, Any]:
        raise NotImplementedError

    def brain_learn_from_chat(self, kind: str, text: str) -> dict[str, Any]:
        raise NotImplementedError

    def brain_learn_web(self, topic: str, fetcher: Any = None) -> dict[str, Any]:
        raise NotImplementedError

    def knowledge_ask(
        self, question: str, level: str | None = None, try_web: bool = False
    ) -> dict[str, Any]:
        raise NotImplementedError

    def knowledge_report(self) -> dict[str, Any]:
        raise NotImplementedError

    def evolve_brain(self) -> dict[str, Any]:
        raise NotImplementedError

    def _reminder_store(self) -> reminders.ReminderStore:
        raise NotImplementedError

    def brain_reflect(self) -> dict[str, Any]:
        raise NotImplementedError

    def propose_self_upgrade(self) -> dict[str, Any]:
        raise NotImplementedError

    def build_self_brain(self, *, source: str = "manual") -> dict[str, Any]:
        raise NotImplementedError

    def _knowledge_context(self, msg: str) -> str:
        raise NotImplementedError

    def recent_memory(self, query: str = "", limit: int = 5) -> list[dict[str, Any]]:
        raise NotImplementedError

    def memory_backfill(self) -> dict[str, Any]:
        raise NotImplementedError

    def memory_consolidate(self) -> dict[str, Any]:
        raise NotImplementedError

    def skills_status(self) -> dict[str, Any]:
        raise NotImplementedError

    def set_skill_enabled(self, name: str, enabled: bool) -> dict[str, Any]:
        raise NotImplementedError

    def get_profile(self) -> dict[str, Any]:
        raise NotImplementedError

    def remember(
        self,
        kind: str,
        text: str,
        *,
        source: str = "service",
        task_id: str | None = None,
        trust: str = "trusted",
    ) -> None:
        raise NotImplementedError

    def morning_brief(self) -> dict[str, Any]:
        raise NotImplementedError

    def list_tasks(self) -> list[dict[str, Any]]:
        raise NotImplementedError

    def proactive_brief(self) -> dict[str, Any]:
        raise NotImplementedError

    def fire_due_reminders(self) -> dict[str, Any]:
        raise NotImplementedError

    def voice_dictate(
        self,
        text: str,
        *,
        vocabulary: list[str] | None = None,
        preserve_exact: bool | None = None,
        context: str = "",
    ) -> dict[str, Any]:
        raise NotImplementedError

    def voice_edit(
        self, text: str, instruction: str, *, vocabulary: list[str] | None = None
    ) -> dict[str, Any]:
        raise NotImplementedError

    def make_plan(
        self, instruction: str, *, agent_name: str | None = None, extra_context: str = ""
    ) -> dict[str, Any]:
        raise NotImplementedError

    def run_until_blocked(
        self, task_id: str, *, limit: int = 5, channel: str = "text", tainted: bool = False
    ) -> dict[str, Any]:
        raise NotImplementedError

    def task_state(self, task_id: str) -> tasks.TaskState:
        raise NotImplementedError

    def make_test_plan(self, command: str | None = None) -> dict[str, Any]:
        raise NotImplementedError

    def failure_context(
        self, task_id: str, *, extra: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        raise NotImplementedError

    def store(self) -> EventStore:
        raise NotImplementedError

    def profile_context(self) -> str:
        raise NotImplementedError

    def brain_record_experience(
        self,
        *,
        instruction: str,
        agent: str = "",
        capabilities: list[str] | None = None,
        status: str = "completed",
        failures: list[str] | None = None,
        source: str = "task",
    ) -> dict[str, Any]:
        raise NotImplementedError

    def _load_lessons(self) -> list[dict[str, Any]]:
        raise NotImplementedError

    def update_profile(self, patch: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError
