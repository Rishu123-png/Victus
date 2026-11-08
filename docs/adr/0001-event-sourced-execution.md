# ADR 0001 — Event-sourced execution

**Status:** accepted · **Date:** 2026-11-08

## Context

v1 of the blueprint described "task planning and multi-step execution" but no
execution *model*: no definition of a task as data, no crash recovery, no
cancellation semantics, no defined behaviour when step 3 of 7 fails. Those were
to be built separately in the UI, the audit log and the automation module —
four implementations of the same idea, each subtly different.

## Decision

State is derived from an append-only event log. `EventStore.append()` is the only
write path; `tasks.fold()` rebuilds `TaskState` deterministically.

Consequences intended:

- The audit log *is* the log. No parallel audit trail.
- Crash recovery is `fold()` + `resume_point()`, not a bespoke recovery path.
- The UI renders from `event.feed?since_seq=` — a reconnecting phone resumes
  exactly, with no polling and no divergent cache.
- Recipes become "record a successful run and parameterise it" rather than a
  separate workflow engine.
- The debug inspector (replay any task, diff two runs, fork from step N) is a
  query, not a feature.

## Constraints that follow

1. **Total order.** One writer, one sequence. SQLite serialises it; when p95
   write latency exceeds 50 ms, `events.py` moves behind an RPC boundary without
   changing its API.
2. **Hash chain.** `hash = sha256(prev_hash ‖ canonical(event))`. Tampering is
   detectable; `victus verify` runs nightly and `victus doctor` checks it.
3. **Canonical JSON** is frozen (`canonical.py`). Changing it invalidates every
   historical hash — a migration, not an edit.
4. **Events are facts about the past.** No update, no delete. Corrections are new
   events (`approval.rejected`, `task.cancelled`, `fact.withdrawn`).

## Rejected alternatives

- **Mutable task rows + separate audit table.** Two sources of truth, guaranteed
  drift, and no replay.
- **Full CQRS/event-sourcing framework.** Overkill for a single-writer local
  system; a 100-line store beats a dependency.
- **CRDTs for offline sync.** The phone is a cache + outbox, not a replica
  (ADR 0006). If that changes, HLC timestamps + per-device logs merge without
  adopting a CRDT library.

## Cost

Storage grows monotonically (acceptable: text events, not media). Projections
must be rebuilt on schema change (cheap at this scale). Requires discipline: any
code that mutates state outside `append()` is a defect.
