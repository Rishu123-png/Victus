# ADR 0005 — AI Gateway: routing by requirement, model IDs as data

**Status:** accepted · **Date:** 2026-11-08

## Context

The blueprint routed by role — "conversation model", "research model", "coding
model". That hardcodes vendor decisions into logic and makes a provider change a
refactor.

It also assumed a stable catalogue. It is not stable. Groq retired
`llama-3.3-70b-versatile` and `llama-3.1-8b-instant` on **2026-08-16**, and its
own recommended replacement `qwen/qwen3.6-27b` was retired **2026-09-14**.
`meta-llama/llama-4-maverick` (the vision model) was shut down **2026-03-09**.
Any model string in source code is a scheduled outage.

## Decision

1. **Route by requirement.** A caller asks for
   `{need_tools, need_json, need_vision, min_context, latency}`;
   `Gateway.choose()` returns the cheapest profile that satisfies it. Roles are
   not a concept in the gateway.
2. **Model IDs are data** in `config/models.toml`, loaded into `ModelProfile`
   records. `ModelUnavailable` is raised loudly, never silently downgraded.
3. **Catalogue probe** at startup and nightly; `victus doctor` reports retired
   IDs. A health check that says "ok" because a cached response replayed is a
   known failure mode and is explicitly rejected: the probe calls the provider.
4. **Structured output is mandatory** for planning and routing — validated by a
   Pydantic-style validator with a **bounded 2-attempt** repair loop. Prose where
   JSON was required is a failure, not a partial success.
5. **Cassettes** record/replay every response. Tests are offline, deterministic,
   free. A cassette miss in replay mode raises; it never silently goes live.
6. **Budgets are per department** with a circuit breaker checked *before* the
   call, plus the global kill switch.
7. **Fallback needs a provider, not just a model.** A single vendor's catalogue
   decision must not take VICTUS offline.
8. **Vision is optional.** Groq is open-weight only, so vision is a pluggable
   capability rather than a core assumption.

## Consequences

- Provider swap is a config edit plus an adapter.
- Requests for capability that no profile satisfies fail at `choose()`, before
  spending tokens.
- Tests never touch the network, so they stay trustworthy.
- Cost: a little ceremony per call; cassette files must be regenerated when
  prompts change intentionally.

## Rejected alternatives

- **Provider SDK (e.g. `groq` package) directly in departments.** Locks every
  department to one vendor and one SDK version.
- **Let a department pick its own model name.** Exactly the coupling this ADR
  removes.
- **Silent model fallback.** Hides a deprecation until quality degrades; failing
  loudly with a fix hint is better.
