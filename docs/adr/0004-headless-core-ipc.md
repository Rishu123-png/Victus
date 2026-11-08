# ADR 0004 — Headless Core, contract-first clients

**Status:** accepted · **Date:** 2026-11-08

## Context

The blueprint's desktop imported Python objects directly into QML. That couples
the intelligence engine to a GUI framework and to a display server, and it makes
three cheap things expensive:

- testing Phase 1 criteria without Qt,
- keeping automations running when the window is closed or the UI has crashed,
- adding a second client (PWA, then native Android) without duplicating logic.

## Decision

VICTUS Core is a **headless service**. Every surface is a client of
`protocol.py`:

- **CLI** — in-process calls; the acceptance harness and the daily driver.
- **Desktop (QML)** — JSON-RPC over WebSocket, loopback + tailnet.
- **PWA** — the same WebSocket contract, transport-agnostic.

### Contract rules

1. Every mutating method carries an `idempotency_key`. The phone's outbox
   depends on it; a retry after a dropped connection must not double-publish.
2. Every mutating call carries the `channel` it arrived on, and the server
   verifies it from the transport — a client cannot claim `text` while being
   voice.
3. Every response returns the `events` it produced. Clients render from the log,
   not from a cached API response that can disagree with the truth.
4. Streaming is an ordered feed with a cursor (`since_seq`). Reconnection is
   exact-resume, never a full refresh.
5. The **Core owns the clock**; clients never assert time (lease expiry depends
   on it).
6. Device scopes gate methods; the kernel still decides capabilities. Device
   scope is never a substitute for a capability check.

## Consequences

- The Core never imports Qt, Android types, or a UI framework.
- Phase 1 acceptance runs as `pytest` with no display server.
- A UI crash cannot corrupt task state.
- A native Android app later reuses the contract unchanged.
- Cost: one extra layer of indirection, and every new feature must be expressed
  as a method. This is the tax we accept deliberately.

## Rejected alternatives

- **In-process Qt bindings.** Faster to start, permanently couples the engine to
  a GUI, and makes headless CI and automation fragile.
- **gRPC.** Better typing and streaming, but generated stubs and a heavier
  toolchain for two clients. JSON-RPC over WebSocket is enough and debuggable
  with `websocat`.
- **REST.** Poor fit for a live event feed; polling reintroduces the drift this
  ADR exists to prevent.
