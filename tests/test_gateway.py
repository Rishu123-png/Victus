"""Gateway, cassette and schema tests — all offline."""

from __future__ import annotations

import json

import pytest

from victus.gateway import (
    BudgetExceeded,
    Cassettes,
    FakeProvider,
    Gateway,
    GatewayError,
    Killed,
    ModelProfile,
    ModelUnavailable,
    SchemaViolation,
    parse_json_object,
    require_keys,
)


def gw(provider: FakeProvider | None = None, **kw) -> Gateway:
    return Gateway(provider=provider or FakeProvider(), **kw)


def test_retired_model_id_fails_loudly() -> None:
    g = gw()
    with pytest.raises(ModelUnavailable, match="not in the local catalogue"):
        g.profile("llama-3.3-70b-versatile")


def test_choose_routes_by_requirement_not_by_role() -> None:
    cheap = ModelProfile("cheap", "p", 8_000, tools=False, json_mode=True, cost_per_mtok_in=0.05)
    strong = ModelProfile("strong", "p", 128_000, tools=True, json_mode=True, cost_per_mtok_in=1.0)
    g = gw(
        Gateway(provider=FakeProvider(), catalogue=(cheap, strong)).provider,
        catalogue=(cheap, strong),
    )
    assert g.choose(need_json=True).id == "cheap"
    assert g.choose(need_tools=True).id == "strong"
    assert g.choose(need_tools=True, min_context=10_000).id == "strong"


def test_choose_raises_when_no_profile_can_satisfy() -> None:
    g = gw()
    with pytest.raises(ModelUnavailable, match="no profile"):
        g.choose(need_vision=True)


def test_budget_circuit_breaker_stops_the_call_not_after_it() -> None:
    # 10 + 10 tokens per call; allow only one call's worth
    from victus.gateway import Budget

    g = gw(clock=lambda: "2026-11-08")
    g.budgets["social"] = Budget(tokens_allowed=20)
    msg = [{"role": "user", "content": "hi"}]
    g.complete(model="openai/gpt-oss-20b", messages=msg, department="social")
    with pytest.raises(BudgetExceeded):
        g.complete(model="openai/gpt-oss-20b", messages=msg, department="social")


def test_budget_resets_on_a_new_day() -> None:
    from victus.gateway import Budget

    today = ["2026-11-08"]
    g = gw(clock=lambda: today[0])
    g.budgets["research"] = Budget(tokens_allowed=20)
    msg = [{"role": "user", "content": "hi"}]

    g.complete(model="openai/gpt-oss-20b", messages=msg, department="research")
    with pytest.raises(BudgetExceeded):
        g.complete(model="openai/gpt-oss-20b", messages=msg, department="research")

    # midnight UTC: the budget refills rather than locking the department out
    today[0] = "2026-11-09"
    g.complete(model="openai/gpt-oss-20b", messages=msg, department="research")


def test_kill_switch_blocks_every_call() -> None:
    g = gw(kill_switch=lambda: True)
    with pytest.raises(Killed):
        g.complete(
            model="openai/gpt-oss-20b", messages=[{"role": "user", "content": "hi"}], department="x"
        )


def test_cassettes_make_replay_deterministic_and_offline(tmp_path) -> None:
    path = str(tmp_path / "cassettes.json")
    provider = FakeProvider({"hello": '{"answer":"42"}'})
    msg = [{"role": "user", "content": "hello"}]

    rec = Gateway(provider=provider, cassettes=Cassettes(path, mode="record"))
    first = rec.complete(model="openai/gpt-oss-20b", messages=msg, department="x")

    dead = FakeProvider()  # would return {"ok":true} if it were ever called
    rep = Gateway(provider=dead, cassettes=Cassettes(path, mode="replay"))
    second = rep.complete(model="openai/gpt-oss-20b", messages=msg, department="x")

    assert first == second
    assert dead.calls == [], "replay must not touch the provider"


def test_cassette_miss_in_replay_is_an_error_not_a_live_call(tmp_path) -> None:
    rep = Gateway(
        provider=FakeProvider(), cassettes=Cassettes(str(tmp_path / "empty.json"), mode="replay")
    )
    with pytest.raises(GatewayError, match="cassette miss"):
        rep.complete(
            model="openai/gpt-oss-20b",
            messages=[{"role": "user", "content": "unrecorded"}],
            department="x",
        )


def test_structured_validates_then_repairs_once() -> None:
    # Keys are matched in insertion order, so the repair key comes first:
    # both messages are present in the conversation on the second attempt.
    provider = FakeProvider(
        {
            "Return ONLY a JSON object": '{"steps": [{"id": "s1", "capability": "research.fetch"}]}',
            "plan something": 'Sure! Here is the plan: {"steps": [',
        }
    )
    g = Gateway(provider=provider)
    out = g.structured(
        model="openai/gpt-oss-20b",
        messages=[{"role": "user", "content": "plan something"}],
        department="core",
        validate=lambda obj: require_keys(obj, ["steps"]),
    )
    assert out["steps"][0]["id"] == "s1"
    assert len(provider.calls) == 2


def test_structured_gives_up_after_bounded_attempts() -> None:
    g = Gateway(provider=FakeProvider({"plan": "not json at all"}))
    with pytest.raises(SchemaViolation, match="after 2 attempts"):
        g.structured(
            model="openai/gpt-oss-20b",
            messages=[{"role": "user", "content": "plan"}],
            department="core",
            validate=lambda o: o,
        )


def test_parse_json_survives_markdown_fences() -> None:
    text = '```json\n{"a": 1}\n```'
    assert parse_json_object(text) == {"a": 1}


def test_parse_json_rejects_prose() -> None:
    with pytest.raises(ValueError):
        parse_json_object("I think the answer is probably fine")


def test_require_keys_names_what_is_missing() -> None:
    with pytest.raises(SchemaViolation, match="missing keys: b"):
        require_keys({"a": 1}, ["a", "b"])


def test_require_keys_rejects_non_object() -> None:
    with pytest.raises(SchemaViolation, match="expected object"):
        require_keys([1, 2], ["a"])


def test_cassette_file_is_sorted_and_stable(tmp_path) -> None:
    path = str(tmp_path / "c.json")
    g = Gateway(
        provider=FakeProvider({"x": '{"z":1,"a":2}'}), cassettes=Cassettes(path, mode="record")
    )
    g.complete(
        model="openai/gpt-oss-20b", messages=[{"role": "user", "content": "x"}], department="d"
    )
    with open(path, encoding="utf-8") as fh:
        on_disk = json.load(fh)
    assert list(on_disk) == sorted(on_disk)


def test_strict_budgets_reject_unknown_department() -> None:
    g = gw()
    g.strict_budgets = True
    with pytest.raises(BudgetExceeded, match="no budget configured"):
        g.complete(
            model="openai/gpt-oss-20b",
            messages=[{"role": "user", "content": "hi"}],
            department="unknown",
        )
