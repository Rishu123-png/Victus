# ADR 0006 — The phone is a cache and an outbox, not a replica

**Status:** accepted · **Date:** 2026-11-08

## Context

The blueprint promised mobile "local-only mode" with its own memory and its own
task queue, plus "read-only mode" and later sync. Read carefully, that defines a
**second authoritative Core**: two writers of task and memory state, and an
undefined conflict story. That is where offline-first product designs quietly
become distributed-systems projects.

## Decision

1. **The laptop Core is the single authority** for task, approval and memory
   state. The phone never authors an event.
2. **The phone holds a read cache and a request outbox.**
   - Cache: last known event feed, rendered optimistically.
   - Outbox: instructions composed offline, each with an `idempotency_key`.
   - On reconnect the outbox replays in order; duplicates are absorbed by the
     idempotency key. Items are marked **pending**, never **done**.
3. **Nothing is claimed that has not happened.** A queued request is visibly
   queued. This is a product rule, not just an implementation detail.
4. **Transport**: WireGuard mesh (Tailscale/Headscale). Core binds loopback +
   tailnet only. No port forwarding, no dynamic DNS, no public relay.
5. **Pairing**: keypair on first boot (private half in Android Keystore / Windows
   DPAPI); public half registered via a short-TTL one-use code shown on the
   laptop. Sessions are short-lived signed tokens.
6. **HLC timestamps** are introduced when the outbox ships, so per-device logs
   merge deterministically if a future version ever needs multi-writer.

## Local capabilities on the phone

Genuinely local, no Core required: quick notes, voice notes, viewing cached
content, drafting captions offline, reading already-received notifications.
Everything requiring reasoning, tools, memory or PC control requires the Core,
and the UI says so plainly.

## Rejected alternatives

- **Offline-first with bidirectional sync.** Requires conflict resolution,
  per-field merge policy and a second model of authority. The cost is weeks of
  work for a case that mostly amounts to "note something while on a train."
- **Public API endpoint with auth.** Attractive, and wrong: it means exposing and
  defending a service on the open internet from day one. Tailscale does this
  correctly for free.
- **Long-lived API keys on the phone.** A stolen phone becomes a permanent
  credential. Short-lived tokens plus device keys are the minimum bar.

## Consequences

- No conflict resolution logic, at all.
- The PWA is installable and offline-capable without being a database replica.
- When native Android arrives it reuses the contract unchanged.
