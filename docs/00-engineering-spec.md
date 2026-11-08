# VICTUS Engineering Specification

**Version 1.0 — implementation baseline**
Status: approved direction. Vision lives in `docs/product-vision.md` (unchanged).
This document is the one that gets built.

---

## 0. Decisions locked

| Decision | Value | Consequence |
|---|---|---|
| Desktop | Windows 11 + PySide6/QML | Core never imports Qt |
| Mobile | **PWA first**, native Android later | One IPC contract, two clients |
| Primary weekly job | Axonix content package | v1 ships Research + Media only |
| Core topology | Headless Python service | CLI and PWA are peers of the desktop |
| Truth | Event log (append-only, hash-chained) | State is a projection, never a source |
| Authority | Capability kernel + approval leases | No department grants its own permission |
| Finance | Research + simulation only, `Decimal` | No broker adapters, ever |
| Publishing | Human lease required, always | Export package is a first-class output |
| Repo | Private GitHub, `uv`, ruff, mypy on core | CI gates on the same commands locally |

**One-line test for every future feature:** does it make the *next* Axonix content
package more reliable? If no, it is not v1.

---

## 1. Repository map

```
src/victus/
  canonical.py     canonical JSON + payload digests (shared by every hash)
  events.py        append-only hash-chained store; total order; replay
  tasks.py         TaskState projection, resume point, DAG validation
  kernel.py        capability + channel + taint decision engine  ← security core
  approval.py      payload-bound, nonce'd, expiring leases        ← security core
  executor.py      the only place a capability is invoked
  gateway.py       provider-independent AI access, cassettes, budgets
  memory.py        observations → facts, hybrid retrieval
  protocol.py      the IPC contract every client speaks
  doctor.py        "why is it broken?"
  cli.py           headless client — the acceptance harness
  skills_demo.py   registry shape for real departments (Phase 1+)

tests/             unit + security + acceptance (offline, deterministic)
docs/adr/          decisions and their consequences
config/            models.toml, skills/*.yaml (data, never code)
apps/{desktop,pwa}/  clients (Phase 3+)
```

Rules enforced by review:

1. `kernel.py` and `approval.py` are pure. No I/O, no clock, no network, no model.
2. Only `executor.py` invokes a capability handler.
3. Only `gateway.py` names a model provider.
4. Only `events.py` writes state that must survive a crash.
5. A skill never sees a `Channel` or a `Grant`. It receives typed arguments
   and returns typed results.

---

## 2. Runtime model (decide once, not later)

```
                 ┌──────────────────────────────────────┐
   QML desktop ──┤                                      │
   PWA (mobile) ─┤  IPC: JSON-RPC over WebSocket        │
   CLI ──────────┤  (loopback + tailnet only)           │
                 └───────────────┬──────────────────────┘
                                 │
                    ┌────────────▼────────────┐
                    │   VICTUS Core (asyncio) │
                    │  planner → executor     │
                    │  kernel · leases · log  │
                    └───┬───────────┬─────────┘
                        │           │
             ┌──────────▼──┐   ┌────▼───────────────┐
             │ SQLite WAL  │   │ process pool        │
             │ single      │   │ whisper · ffmpeg ·  │
             │ writer      │   │ embeddings · sims   │
             └─────────────┘   └────────────────────┘
```

- **One asyncio loop.** CPU-bound work goes to a `ProcessPoolExecutor` — never a
  thread (GIL), never the loop.
- **SQLite writes serialised** through one writer coroutine. Readers get their
  own connections. `busy_timeout=5000`, WAL on.
- **The Core owns the clock.** Clients never assert time; lease expiry is judged
  server-side to prevent a skewed phone extending an approval.
- **Transport is replaceable.** CLI calls the core in-process; PWA calls the same
  methods over WebSocket. Every method has one implementation.

---

## 3. Execution lifecycle

```
instruction
   → task.created            (instruction, origin channel, device)
   → plan.proposed           (typed DAG: steps, deps, idempotency, timeouts)
   → step.started
   → kernel.check            allow | require_approval | deny   (pure)
        ├ deny       → step.failed (reasons recorded)
        ├ approve?   → approval.requested  … resume on approval.granted
        └ allow      → handler → step.completed (result_digest, result_keys)
   → task.completed | task.failed | task.cancelled
```

Hard limits, because planning reliability is the ceiling on the whole product:

- **Max 5 steps** per plan in v1. Longer work is a recipe, not a plan.
- **Every step's output is validated** against its declared schema before the
  next step runs. A 7-step unverified plan is a demo.
- **Checkpoint after every step.** `resume_point()` derives the next step from
  completion markers, never from in-memory intent.
- **Non-idempotent steps without a completion marker are surfaced as
  `uncertain`**, never retried automatically. A crash mid-upload must not become
  a double publish.

---

## 4. Security model (the part that must not be softened)

### 4.1 Four inputs to every decision

| Input | Source | Why it matters |
|---|---|---|
| `Effect` | capability manifest | pure / reversible / irreversible |
| `Channel` | transport, verified server-side | voice & automation are low trust |
| `Taint` | provenance of context content | web text cannot authorise actions |
| `Grant` | user consent, stored in event log | standing permission, scoped |

### 4.2 Invariants (each has a test in `tests/test_kernel.py`)

1. A capability not declared for a channel cannot run from it.
2. Untrusted content can never, alone, authorise an irreversible effect.
3. **A standing grant can never authorise an irreversible effect.** Every
   publish, delete or send needs a fresh lease bound to its exact payload.
4. Irreversible effects from voice/automation always need a human.
5. Reversible effects need a grant scoped to capability + resource prefix +
   channel. Prefix matching cannot escape (`/workspace/` ≠ `/workspace-secret/`).
6. A capability that permits no channel cannot be constructed at all.
7. Every verdict carries human-readable reasons — the approval UI shows *why*.

### 4.3 Approvals are leases, not checkboxes

```
lease = { lease_id, payload_digest, nonce, device_id, expires_at }
```

Honoured only if the *executed* payload hashes to the approved digest, the nonce
is unused, the lease has not expired, and the approving device signed it. That
defeats content swap, replay and expiry creep — the three ways approval systems
get bypassed. Default TTL: 12h. Publishing TTL: 2h.

Where possible, an irreversible action should be approved from a **different
device** than the one that proposed it. Two-key, not one.

### 4.4 Quarantined reader (dual-LLM) — Phase 1, not later

All untrusted content passes through a **tool-less** model that emits only
structured extractions with quotes and spans. The tool-capable planner never
reads raw web text. ~200 lines, closes the largest injection surface, and no
domain allowlist substitutes for it.

### 4.5 Not in the codebase, by design

- No `run_shell` capability. Not guarded — **absent**. Later, a versioned
  library of ~20 reviewed scripts with typed arguments and dry-run modes; the
  model selects and fills parameters, never writes command text.
- No real-money broker integration.
- No credentials in `.env`, SQLite or Git. OS credential manager only.

### 4.6 Threat model

See `docs/threat-model.md`. Windows-specific caveat recorded there: there is no
`seccomp`; untrusted skills need AppContainer/low-integrity job objects or
WSL2, and until that exists we do not claim "sandboxed plugins."

---

## 5. Memory

Six stores: working, episodic, semantic, project, procedural, preference — but
only two tables carry the semantics:

- `observations` — cheap, append-only, every item carries `source` + `trust`.
- `facts` — distilled, with `confidence`, `source`, `supersedes`, `withdrawn`.

**Consolidation** is a nightly job: observations → facts, contradictions detected,
supersession recorded. Forgetting withdraws a fact; it never deletes history.

**Retrieval is hybrid**: FTS5 BM25 + local embeddings + recency, fused with
explicit weights. Vectors as BLOB, brute-force cosine, fine to ~50k rows; adopt
`sqlite-vec` when profiling demands it. Embeddings are local (`fastembed`/ONNX) —
Groq serves no embedding endpoint, so a local model is not optional.

**Encryption at rest** (Phase 2): SQLCipher, or field-level encryption with keys
wrapped by DPAPI/Keystore. Your memory will contain things about your life.

---

## 6. AI Gateway

- **Routing by requirement**, not role: `{need_tools, need_json, need_vision,
  min_context, latency}` → cheapest satisfying profile.
- **Model IDs are data** (`config/models.toml`). Groq retired
  `llama-3.3-70b-versatile` and `llama-3.1-8b-instant` on 2026-08-16, and its
  own recommended replacement `qwen/qwen3.6-27b` was retired 2026-09-14. A model
  string in source code is a scheduled outage.
- **Catalogue probe** at startup and nightly. A retired model raises
  `ModelUnavailable` — loudly. `victus doctor` reports it.
- **Structured output is mandatory** for planning/routing, validated with a
  bounded 2-attempt repair loop. Prose where JSON was required is a failure.
- **Cassettes**: record/replay every provider response. Tests are offline,
  deterministic and free. Cassette miss in replay mode is an error, never a live
  call.
- **Budgets per department** with a circuit breaker *before* the call, plus a
  global kill switch checked by executor and gateway both.
- Fallback needs a **provider**, not just a model. A single vendor decision must
  not take VICTUS offline. Vision is the weakest requirement: Groq is
  open-weight only and its Llama-4 vision model was retired, so image
  understanding is an optional pluggable capability, never a core assumption.

---

## 7. Cross-device

- **Laptop is the authority.** The phone holds a cache and a request *outbox*;
  it never authors task or memory state.
- **Transport**: WireGuard mesh (Tailscale/Headscale). Core binds loopback +
  tailnet only — never `0.0.0.0`. No port forwarding, no dynamic DNS, no public
  relay in v1.
- **Pairing**: keypair on first boot (private half in Android Keystore / Windows
  DPAPI), public half registered by a short-TTL one-use code shown on the laptop.
- **Sessions** are short-lived signed tokens, not long-lived API keys.
- **Every mutating call carries an idempotency key**, so an outbox retry after a
  dropped connection cannot double-post. This is in the contract from day one
  because retrofitting it means rewriting every client.
- **HLC timestamps** on events (Phase 5, when the outbox goes live) let logs
  merge without a CRDT library.
- **Degraded states are visible at all times**: online / local-only / read-only /
  disconnected / degraded / awaiting-approval. The product never pretends a
  queued request has executed.

---

## 8. Phase plan with acceptance criteria

Each phase ends in something demoable and something CI-checkable. "Done" means
the criteria run in `pytest`, not that they were observed once.

### Phase 0 — Foundation *(this commit)*
Repo, `pyproject`, canonical JSON, event store, task projection, kernel,
approval leases, gateway + cassettes, memory, IPC contract, doctor, CLI.
**Acceptance** — `pytest` green (79 tests); `victus doctor` passes; `victus kill`
blocks the executor; audit chain detects tampering.

### Phase 1 — Real core (4–6 weeks)
Wire the CLI to a real instruction flow: planner via gateway (structured output,
≤5 steps), quarantined reader for web fetches, `victus run "..."` end-to-end with
cassettes.
**Acceptance**: 20 golden tasks recorded; planner produces a valid DAG for each;
a retired model ID fails with a clear message; replay is byte-identical; kill
switch aborts mid-plan.

### Phase 2 — Memory that earns its place (3–4 weeks)
Local embeddings, consolidation job, provenance UI data, encryption at rest.
**Acceptance**: hybrid retrieval beats lexical-only on a 30-query eval set;
supersession resolves a seeded contradiction; a withdrawn fact stops appearing
but its history is inspectable.

### Phase 3 — Axonix vertical slice (6–8 weeks)
Research + Media skills only. Recipe engine (YAML → plan). Export package as the
primary artefact; publishing is a later adapter behind the same lease.
**Acceptance**: one command produces topic → sourced research → Hinglish script
→ scene prompts → captions → media manifest → quality checks → export folder,
and a human approves the package. Run it 5 weeks in a row without intervention.

### Phase 4 — Desktop shell (4–6 weeks)
QML on the IPC contract. Five screens only: Overview, Chat, Tasks, Approvals,
Inbox. Live from the event feed (no polling).
**Acceptance**: the shell can be closed mid-task with no effect on execution;
reopening replays current state from `since_seq`.

### Phase 5 — PWA (3–4 weeks)
Installable, service worker, IndexedDB outbox, push where available, approvals
with device signature, digest.
**Acceptance**: approve a post from the phone over the tailnet; kill the laptop's
network mid-approval and confirm no double action; queue an instruction offline
and see it marked *pending*, never *done*.

### Phase 6 — Next department, chosen by pain
Not before. Market Lab and PC Workspace are candidates; the deciding input is
what annoyed you most during Phase 3–5.

### Deliberately deferred
Wake word · native Android · visual workflow canvas · screenshot vision ·
multi-provider routing · real Instagram/YouTube publishing · four departments ·
plugin marketplace.

---

## 9. Quality gates

| Gate | Mechanism | Blocks merge |
|---|---|---|
| Unit + security | `pytest` (offline) | yes |
| Golden tasks | recorded event logs, 20+ | yes, from Phase 1 |
| Retrieval eval | 30-query set, hybrid ≥ lexical | yes, from Phase 2 |
| Types | `mypy --strict` on `src/victus` | yes |
| Lint | `ruff` | yes |
| Secrets | pre-commit scan | yes |
| Chain integrity | `victus verify` | nightly |
| Doctor | `victus doctor` | on release |

Known effort for the full vision is ~3,000–4,000 h. At 10 h/week that is not a
plan; it is a regret. v1 above is roughly 900–1,200 h, which is a plan.

---

## 10. Risk register

| Risk | Likelihood | Mitigation | Trigger to revisit |
|---|---|---|---|
| Provider retires a model | **Certain** (happened twice in 2026) | IDs in config, probe, doctor, provider fallback | new deprecation notice |
| Scope creep | High | §0 one-line test; cut list is explicit | any feature not serving Axonix |
| Planning failures | High | ≤5 steps, schema-validated outputs, checkpoints | >10% plan failure in goldens |
| Prompt injection via web | High | quarantined reader + taint + leases | any untrusted tool path added |
| Android background limits | Certain (later) | PWA first; tap-to-talk, not wake word | native app phase |
| Windows lacks seccomp | Certain | don't claim sandboxing; AppContainer or WSL2 | untrusted skills |
| SQLite write contention | Medium | single writer, WAL, RPC boundary ready | p95 write > 50 ms |
| Disk pressure (512 GB) | Medium | exports off-drive, disk check in doctor | free < 20 GB |
| Solo-developer fatigue | High | phase demos; each phase independently useful | any phase > 8 weeks |

---

## 11. Open questions (needed before Phase 1 code, not before this commit)

1. **GPU/VRAM** — determines whether local Whisper + embeddings + a routing-class
   fallback model are viable offline. Unknown today; design assumes CPU-safe.
2. **Groq tier** — free tier rate limits shape the planner's retry behaviour.
3. **India market data licensing** — NSE/BSE constraints mean Market Lab data
   sources are a legal question, not only a technical one.
4. **Instagram account type** — publishing needs Business/Creator + Page + app
   review; confirm the account can be converted before Phase 6 planning.
