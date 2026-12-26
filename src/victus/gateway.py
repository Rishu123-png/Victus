"""AI Gateway: provider-independent model access.

Four rules, and they are the reason this file exists at all:

1. **Model IDs are data, not code.** Providers retire/rename models without
   warning. Any model string hardcoded in a department is a scheduled outage.
   Profiles live in `config/models.toml`.
2. **Every routing/planning output is schema-validated** before it is trusted.
   A model that returns prose where JSON was required has failed, not
   "approximately succeeded".
3. **Every call is recorded or replayed.** Cassettes make the test suite
   offline, deterministic and free. Without them tests get flaky, then
   expensive, then abandoned.
4. **Cost is a resource with a budget and a circuit breaker**, per department,
   and the kill switch is checked before the call, not after.

The gateway is the only module allowed to know provider/endpoint details.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from .canonical import payload_hash


class GatewayError(RuntimeError):
    pass


class SchemaViolation(GatewayError):
    """Model output did not match the required schema."""


class BudgetExceeded(GatewayError):
    """Daily token/cost budget for this department is exhausted."""


class Killed(GatewayError):
    """Global stop control is engaged. Nothing runs."""


class ModelUnavailable(GatewayError):
    """Model id is retired/unknown. Fail loudly: this is an ops event."""


# --------------------------------------------------------------------- models
@dataclass(frozen=True, slots=True)
class ModelProfile:
    """What a model *is*, so routing can be by requirement, not by role."""

    id: str
    provider: str
    context: int
    tools: bool = False
    json_mode: bool = False
    vision: bool = False
    cost_per_mtok_in: float = 0.0
    cost_per_mtok_out: float = 0.0
    latency: str = "fast"  # fast | normal | slow
    notes: str = ""


# Default catalogue. Local-first defaults; real deployments should configure
# config/models.toml. These IDs are placeholders for offline/dev mode.
DEFAULT_CATALOGUE: tuple[ModelProfile, ...] = (
    ModelProfile(
        "local-small",
        "local",
        32_768,
        True,
        True,
        latency="fast",
        notes="local routing/classification (configure real model in config/models.toml)",
    ),
    ModelProfile(
        "local-planner",
        "local",
        32_768,
        True,
        True,
        latency="normal",
        notes="local planning/synthesis (configure real model in config/models.toml)",
    ),
)


class Provider(Protocol):
    def complete(
        self,
        *,
        model: str,
        messages: Sequence[Mapping[str, str]],
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]: ...


class FakeProvider:
    """Deterministic provider for tests. Never touches the network.

    Script keys match against the message text by substring. The *first* key in
    insertion order that appears wins, so put specific keys before generic ones.
    """

    def __init__(
        self, scripted: Mapping[str, str] | None = None, default: str = '{"ok": true}'
    ) -> None:
        self._scripted = dict(scripted or {})
        self._default = default
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        *,
        model: str,
        messages: Sequence[Mapping[str, str]],
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        self.calls.append({"model": model, "messages": list(messages)})
        blob = "\n".join(m["content"] for m in messages)
        key = next((k for k in self._scripted if k in blob), None)
        text = self._scripted[key] if key else self._default
        return {
            "choices": [{"message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 10},
        }


class OpenAICompatibleProvider:
    """Minimal stdlib HTTP client for OpenAI-compatible chat completions endpoints.

    Local-first: works with Ollama/LM Studio/llama.cpp/vLLM by setting base_url
    (e.g. http://127.0.0.1:11434/v1). Also works with hosted OpenAI-compatible
    APIs when api_key and a remote base_url are provided.
    """

    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        timeout: float = 60.0,
        provider_name: str = "openai-compatible",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or ""
        self._timeout = timeout
        self.provider_name = provider_name

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def complete(
        self,
        *,
        model: str,
        messages: Sequence[Mapping[str, str]],
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        body = json.dumps(
            {
                "model": model,
                "messages": list(messages),
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
        ).encode()
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(self.endpoint, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                parsed: dict[str, Any] = json.loads(r.read())
                return parsed
        except urllib.error.HTTPError as e:
            detail = e.read()[:400].decode("utf-8", "replace")
            if e.code in (400, 404) and "model" in detail.lower():
                raise ModelUnavailable(f"{model}: {detail}") from e
            raise GatewayError(f"{self.provider_name} HTTP {e.code}: {detail}") from e
        except urllib.error.URLError as e:
            raise GatewayError(
                f"{self.provider_name} unreachable at {self.base_url}: {e.reason}"
            ) from e


class GroqProvider(OpenAICompatibleProvider):
    """Backward-compat Groq adapter (optional, not default)."""

    def __init__(self, api_key: str, timeout: float = 30.0) -> None:
        if not api_key:
            raise GatewayError("missing Groq credential; run: victus credentials set groq")
        super().__init__(
            base_url="https://api.groq.com/openai/v1",
            api_key=api_key,
            timeout=timeout,
            provider_name="groq",
        )


# ------------------------------------------------------------------- cassettes
class Cassettes:
    """Record/replay of provider responses, keyed by request digest."""

    def __init__(self, path: str | None, mode: str = "replay") -> None:
        self.path = path
        self.mode = mode if path else "off"
        self.data: dict[str, Any] = {}
        if self.path and os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as fh:
                self.data = json.load(fh)

    def _key(self, model: str, messages: Sequence[Mapping[str, str]]) -> str:
        return payload_hash({"model": model, "messages": list(messages)})[:32]

    def load(self, model: str, messages: Sequence[Mapping[str, str]]) -> dict[str, Any] | None:
        if self.mode == "off":
            return None
        hit = self.data.get(self._key(model, messages))
        if hit is None and self.mode == "replay":
            raise GatewayError("cassette miss in replay mode — record it first")
        return hit

    def save(
        self, model: str, messages: Sequence[Mapping[str, str]], response: Mapping[str, Any]
    ) -> None:
        if not self.path:
            return
        self.data[self._key(model, messages)] = dict(response)
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, indent=1, sort_keys=True)


# ---------------------------------------------------------------- cost control
@dataclass
class Budget:
    """Per-department daily token budget. Prevents silent quota burn."""

    tokens_allowed: int
    tokens_used: int = 0
    day: str = ""

    def charge(self, tokens: int, today: str) -> None:
        if self.day != today:
            self.day, self.tokens_used = today, 0
        if self.tokens_used + tokens > self.tokens_allowed:
            raise BudgetExceeded(
                f"daily budget of {self.tokens_allowed} tokens exhausted ({self.tokens_used} used)"
            )
        self.tokens_used += tokens


@dataclass
class Gateway:
    """Provider-agnostic entry point used by every department."""

    provider: Provider
    catalogue: Sequence[ModelProfile] = DEFAULT_CATALOGUE
    cassettes: Cassettes = field(default_factory=lambda: Cassettes(None))
    budgets: dict[str, Budget] = field(default_factory=dict)
    default_budget_tokens: int = 1_000_000
    strict_budgets: bool = False
    kill_switch: Callable[[], bool] = lambda: False
    clock: Callable[[], str] = lambda: time.strftime("%Y-%m-%d", time.gmtime())

    def profile(self, model_id: str) -> ModelProfile:
        for p in self.catalogue:
            if p.id == model_id:
                return p
        raise ModelUnavailable(
            f"model '{model_id}' is not in the local catalogue. Providers retire "
            "models without warning; update config/models.toml and run: victus doctor"
        )

    def choose(
        self,
        *,
        need_tools: bool = False,
        need_json: bool = False,
        need_vision: bool = False,
        min_context: int = 0,
        latency: str | None = None,
    ) -> ModelProfile:
        """Route by *requirement*, not by hardcoded role."""
        candidates = [
            p
            for p in self.catalogue
            if (p.tools or not need_tools)
            and (p.json_mode or not need_json)
            and (p.vision or not need_vision)
            and p.context >= min_context
            and (latency is None or p.latency == latency)
        ]
        if not candidates:
            raise ModelUnavailable("no profile satisfies the requested requirements")
        return min(candidates, key=lambda p: p.cost_per_mtok_in + p.cost_per_mtok_out)

    def complete(
        self,
        *,
        model: str,
        messages: Sequence[Mapping[str, str]],
        department: str,
        max_tokens: int = 1024,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        if self.kill_switch():
            raise Killed("global stop control engaged")

        replay = self.cassettes.load(model, messages)
        if replay is not None:
            return replay

        response = self.provider.complete(
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        self.cassettes.save(model, messages, response)

        usage = response.get("usage", {})
        tokens = int(usage.get("prompt_tokens", 0)) + int(usage.get("completion_tokens", 0))
        # Departments get a configured ceiling so a runaway automation loop cannot
        # silently burn a day's quota. Unknown departments are rejected in strict mode.
        budget = self.budgets.get(department)
        if budget is None:
            if self.strict_budgets:
                raise BudgetExceeded(f"no budget configured for department '{department}'")
            budget = Budget(tokens_allowed=self.default_budget_tokens)
            self.budgets[department] = budget
        budget.charge(tokens, self.clock())
        return response

    # --------------------------------------------------------- structured out
    def structured(
        self,
        *,
        model: str,
        messages: Sequence[Mapping[str, str]],
        department: str,
        validate: Callable[[Any], Any],
        attempts: int = 2,
    ) -> Any:
        """Call and *validate*. A bounded repair loop, never an unbounded one."""
        last: Exception | None = None
        convo = list(messages)
        for _ in range(attempts):
            resp = self.complete(model=model, messages=convo, department=department)
            text = resp["choices"][0]["message"]["content"]
            try:
                return validate(parse_json_object(text))
            except (ValueError, SchemaViolation) as exc:
                last = exc
                convo = [
                    *convo,
                    {"role": "assistant", "content": text},
                    {
                        "role": "user",
                        "content": f"Invalid. Return ONLY a JSON object matching the schema. "
                        f"Error: {exc}",
                    },
                ]
        raise SchemaViolation(f"model output invalid after {attempts} attempts: {last}")


def parse_json_object(text: str) -> Any:
    """Extract the first JSON object/array from a model response.

    Models wrap JSON in prose and fences even when told not to. Rejecting that
    politely is better than a regex that eats a trailing brace.
    """
    stripped = text.strip()
    start = min(
        (i for i in (stripped.find("{"), stripped.find("[")) if i != -1),
        default=-1,
    )
    if start == -1:
        raise ValueError("no JSON in response")
    end = max(stripped.rfind("}"), stripped.rfind("]"))
    if end <= start:
        raise ValueError("unterminated JSON in response")
    return json.loads(stripped[start : end + 1])


def require_keys(obj: Any, keys: Sequence[str]) -> dict[str, Any]:
    """Tiny schema check used by planner/verifier validators."""
    if not isinstance(obj, dict):
        raise SchemaViolation(f"expected object, got {type(obj).__name__}")
    missing = [k for k in keys if k not in obj]
    if missing:
        raise SchemaViolation(f"missing keys: {', '.join(missing)}")
    return obj
