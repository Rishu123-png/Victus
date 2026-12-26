# VICTUS

**Personal AI intelligence and automation platform.** Windows-first, one central
intelligence, independent specialist departments, human authority over anything
irreversible.

> Intelligence. Control. Creation.

This repository currently contains the **kernel and spine**, not the interface.
That is deliberate: the desktop and mobile clients are built on top of a Core
that is already provably correct, replayable and testable without a display
server.

## Status — Phase 0 complete

```
79 tests passing · offline · deterministic · no network required
```

| Concern | Where | State |
|---|---|---|
| Append-only hash-chained event log | `src/victus/events.py` | done |
| Task lifecycle, crash recovery, DAG validation | `src/victus/tasks.py` | done |
| Capability + channel + taint kernel | `src/victus/kernel.py` | done |
| Payload-bound, nonce'd approval leases | `src/victus/approval.py` | done |
| Executor (the only invoker) | `src/victus/executor.py` | done |
| AI gateway, cassettes, budgets | `src/victus/gateway.py` | done |
| Memory: observations → facts, hybrid retrieval | `src/victus/memory.py` | done |
| IPC contract (desktop/PWA/CLI) | `src/victus/protocol.py` | done |
| Diagnostics | `src/victus/doctor.py` | done |
| CLI client + acceptance harness | `src/victus/cli.py` | done |
| Voice Dictation Agent (cleanup, vocabulary, edit mode, routing, macros) | `src/victus/voice.py` | done |

Next: Phase 1 (real instruction flow), then the Axonix vertical slice.

## Quick start

```bash
python -m venv .venv
One-command pura setup (Victus + Ollama brain + model): Windows `.\install.ps1` · Linux/macOS `./install.sh` — guide: `docs/windows-laptop-setup.md`
.venv/bin/pip install -e ".[dev]"          # Windows: .venv\Scripts\pip
export PYTHONPATH=src                       # Windows: $env:PYTHONPATH="src"

.venv/bin/python -m pytest -q               # 79 passed
.venv/bin/python -m victus.cli doctor       # all checks passed
.venv/bin/python -m victus.cli echo "research a new AI tool and prepare a reel"
.venv/bin/python -m victus.cli tasks
.venv/bin/python -m victus.cli skills       # the real permission policy
.venv/bin/python -m victus.cli kill         # global stop control
.venv/bin/python -m victus.cli verify       # audit chain integrity
```

`victus log <task_id>` replays a task's events — the debug inspector.

## The four rules

1. **The event log is the only source of truth.** State is a projection. This is
   why audit, recovery, cancellation and replay are one mechanism, not four.
2. **The kernel decides; skills never do.** A skill receives typed arguments and
   returns typed results. It cannot see a permission, so it cannot grant itself
   one.
3. **Irreversible actions need a payload-bound lease.** Not a checkbox. Not a
   standing grant. Standing grants may *never* authorise an irreversible effect.
4. **The Core never imports Qt, Android or a UI framework.** Every surface is a
   client of one contract.

## What is intentionally absent

- **No arbitrary shell capability.** Not guarded — absent. Adding one later means
  a reviewed script library with typed arguments, never model-composed commands.
- **No real-money broker integration.** Market Lab is research and simulation.
- **No credentials in files.** OS credential manager only, with no plaintext
  fallback path.
- **No wake word, no native Android, no visual workflow canvas** in v1. All three
  cost weeks and protect nothing.

## Documentation

| Document | Contents |
|---|---|
| [`docs/00-engineering-spec.md`](docs/00-engineering-spec.md) | The buildable specification, phase plan, quality gates, risk register |
| [`docs/threat-model.md`](docs/threat-model.md) | Assets, adversaries, attack paths, controls, and what is *not* defended |
| [`docs/adr/0001-event-sourced-execution.md`](docs/adr/0001-event-sourced-execution.md) | Why the log is the truth |
| [`docs/adr/0002-capability-kernel.md`](docs/adr/0002-capability-kernel.md) | Channel scoping, taint tracking, quarantined reader |
| [`docs/adr/0003-approval-leases.md`](docs/adr/0003-approval-leases.md) | Why approvals are cryptographic leases |
| [`docs/adr/0004-headless-core-ipc.md`](docs/adr/0004-headless-core-ipc.md) | Contract-first clients |
| [`docs/adr/0005-ai-gateway.md`](docs/adr/0005-ai-gateway.md) | Routing by requirement; model IDs as data |
| [`docs/adr/0006-mobile-cache-outbox.md`](docs/adr/0006-mobile-cache-outbox.md) | The phone is a cache and an outbox, not a replica |
| [`docs/voice-dictation-agent.md`](docs/voice-dictation-agent.md) | Voice agent: features, privacy, API, config |
- Agent status, Brain install & plugin skills: `docs/agent-status-and-plugins.md`

## Definition of done

A phase is done when its acceptance criteria run in `pytest`, not when they were
observed once. `victus doctor` passes, the audit chain verifies, and the golden
task suite is green. Everything else is a demo.
