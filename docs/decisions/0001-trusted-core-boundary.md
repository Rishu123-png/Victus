# ADR-0001 — Trusted core boundary & supervised autonomy

- Status: Accepted (2026-12-26)
- Baseline: commit `9d6e17c7898cb701ff2ad66b3111d9ee3f287a4b`, branch `arena/32ebeb35-victus`, PR #3
- Evidence: `VICTUS_COMPLETE_TECHNICAL_AUDIT.md`

## Context

The audit found VICTUS's strongest component is its trusted core (`kernel.py`, `executor.py`,
`approval.py`, `events.py`, `canonical.py`): capability-gated, payload-hash-bound approval
leases, hash-chained event store, kill switch, allowlisted no-shell commands. Intelligence
(rule planner + optional LLM gateway) is already separated from authority, but the HTTP
surface had gaps: default bind `0.0.0.0`, no authentication, CORS `*`, plaintext-capable
`api_key` persistence, year-2099 default lease expiry, and an MCP read path that could block
past its timeout.

## Decision

1. **The kernel decides what is permitted; intelligence only decides what to propose.**
   No model, agent or skill gains permissions by reasoning better. This boundary is the
   product's defining safety property and is never traded away for capability.
2. **Evolve, don't replace.** The working kernel/task/event architecture stays. New layers
   (model router, hierarchical planning, verification, recovery, memory categories) are
   added around it in the phased order of `docs/architecture/roadmap.md`, each behind the
   existing capability/effect/lease machinery.
3. **Supervised autonomy by default.** Reads/search/workspace creates inside approved scope
   are automatic; installs, sends, publishes, deletes, purchases and security changes
   require payload-bound, short-lived (15-minute default), single-use approval grants.
4. **Credentials never touch disk in plaintext.** Provider keys come from environment
   variables (or the OS credential store) or process memory only; legacy plaintext keys in
   `data/brain_config.json` are scrubbed on save and read only as a compatibility fallback.
5. **Network surface is loopback-first.** Default bind `127.0.0.1`. Non-loopback binds
   require `VICTUS_API_TOKEN` (`X-Victus-Token` header; dashboard accepts `?victus_token=`
   once and stores it locally). CORS echoes only loopback or same-host origins.

## Consequences

- Local single-user use needs zero configuration; exposing VICTUS on a LAN is an explicit,
  authenticated choice.
- Cloud models (future Phase 4) must route through the same gateway validation and must
  never receive private files/memory automatically.
- Every future capability ships with: capability registration, effect classification,
  approval behaviour, postcondition verification where applicable, and tests.
