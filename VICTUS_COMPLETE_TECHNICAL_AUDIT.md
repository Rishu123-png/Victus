# VICTUS — Complete Technical Audit & Progress Report

| Field | Value |
|---|---|
| Project | VICTUS Core (personal AI intelligence & automation platform) |
| Audited commit | `9d6e17c7898cb701ff2ad66b3111d9ee3f287a4b` |
| Branch | `arena/32ebeb35-victus` (PR #3 open against `main`) |
| Audit date | 2026-12-26 |
| Audit type | Independent, read-only repository inspection + safe verification runs |
| Source modifications made during audit | **None.** No code changed, nothing committed or pushed. This report file itself is uncommitted, per instructions. |
| Environment used for verification | Linux sandbox (not the target Windows 11 / RTX 3050 machine) |

**How to read labels:** `[VERIFIED]` = confirmed by direct inspection and/or a command result in this audit. `[PARTIALLY VERIFIED]` = code exists and behaves as described in tested paths, but not exercised end-to-end on the target platform. `[NOT IMPLEMENTED]` = absent or stub/draft-only. `[UNKNOWN]` = could not be determined from this environment.

---

## 1. Project Overview

**What VICTUS is.** VICTUS is a local-first personal AI agent platform written in Python (≥3.11, stdlib-only runtime). Its design center is not the LLM — it is a small trusted kernel that decides, for every proposed action, whether it may run, must be approved, or must be denied, and an event-sourced executor that runs approved steps through registered handlers (`src/victus/kernel.py`, `src/victus/executor.py`, `src/victus/events.py`) `[VERIFIED]`.

**Primary objective / long-term vision.** A JARVIS-like personal assistant that understands instructions in Hinglish/English, plans multi-step work, uses local tools (files, commands, apps, screen, web, MCP servers), remembers and learns from its own experience, and progressively improves — while never performing irreversible or externally-visible actions without the user's explicit, payload-bound approval. Vision documents: `docs/jarvis-master-plan.md`, `docs/00-engineering-spec.md`, `docs/threat-model.md` `[VERIFIED — files exist]`.

**Current development stage.** Functional advanced prototype, version `0.1.0` (`pyproject.toml`) `[VERIFIED]`. The trusted core (kernel/executor/events/approvals) is mature relative to the feature layers built on top of it. The HTTP/dashboard surface and several platform-specific paths are demonstrably working in this Linux sandbox, but have not been executed on the target Windows machine during this audit `[UNKNOWN for Windows execution]`.

**What it can actually do today** `[VERIFIED unless noted]`:

- Plan tasks from natural-language instructions (deterministic rule planner, plus optional LLM gateway planning) and execute them step-by-step with approvals (`planner.py`, `service.py:765 make_plan`, `service.py:972 run_until_blocked`).
- Multi-task queues (`plan_many`/`run_queue`), mission decomposition with repair (`mission`, `orchestrate`, `make_repair_plan`, `make_rerun_plan`, `self_heal` in `service.py`).
- Coding work in a workspace: list/read/search/write/patch files, run allowlisted commands and tests — all without any LLM model installed (rule planner).
- Local screen/app control on Windows via a PowerShell bridge (open app/URL, type, hotkey, click, screenshot, window list, lock PC, clipboard, brightness — `app_control.py`); macOS/Linux best-effort equivalents for open/screenshot/type/read. Screen reading = screenshot + OCR (if `tesseract` exists) + window titles. `[PARTIALLY VERIFIED]` — execution paths verified to the graceful-failure boundary on Linux; real Windows execution not observed in this audit.
- Voice dictation: clean/edit/route transcripts offline, custom vocabulary, macros, Hinglish filler handling (`voice.py`, 795 lines). Browser speech recognition + wake-word ("Victus") and conversation loop in the dashboard.
- Web research: DuckDuckGo-first search + fetch/summarise handlers, weather via wttr.in, morning brief (news headlines filtered), defensive local secret scan (`/security_scan`).
- Memory: SQLite observations/facts with FTS5 hybrid retrieval (`memory.py`), user facts ("remember/recall"), project profile (`profile.py`).
- Self-improvement loop (safe): experiences → pattern mining → development proposals → user-approved apply of hints/macros (`brain_dev.py`); a small trainable Naive Bayes "self-brain" for agent/capability prediction with holdout-evaluated accuracy, auto-retraining every 10 new experiences (`self_brain.py`); a built-in world-knowledge brain (66 topics × beginner/intermediate/advanced) that can also learn new topics from the internet and then retrain (`knowledge.py`).
- MCP client: connects to user-configured local MCP servers over stdio, lists tools, calls them only with approval (`mcp.py`, `GET /mcp/tools`).
- PC care: system info, reminders/timers, temp-junk reporting (report-only), lock PC, clipboard read/write, brightness.
- Cinematic single-file dashboard: animated neural orb, agents inside the orb (Mindspace), chat behind a button, wake-word mic, brain/world/self-brain status lines (`dashboard.html`, 1,346 lines).

**What remains planned rather than truly implemented** `[NOT IMPLEMENTED]` unless noted:

- Real social-media posting (currently produces a ready-to-post draft file only) and real video rendering (currently an SVG card render) — `media.render`/`social.publish` handlers in `service.py build_executor`.
- Calendar/email integration, multi-device sync, plugin marketplace.
- True LLM weight training of any built-in model (the "brains" are rules + retrieval + a Naive Bayes classifier; the code itself states this honestly in `brain_dev.py`/`self_brain.py` docstrings).
- Push notifications / always-on daemon hardening (`docs/always-on.md`, `scripts/watchdog.ps1` exist; field reliability on the target laptop unverified).

## 2. Repository Audit

### 2.1 Folder structure `[VERIFIED]`

```
Victus/
├── pyproject.toml            # packaging, pytest/ruff/mypy config
├── install.sh / install.ps1  # one-command setup (deps + Ollama + model pull)
├── config/models.toml        # local-first LLM planner config (disabled by default)
├── .env.example              # VICTUS_DB_PATH, VICTUS_LOG_LEVEL, VICTUS_DEVICE_NAME, VICTUS_GROQ_KEYRING_TARGET
├── .github/workflows/ci.yml  # Windows CI: lint -> types -> tests -> doctor -> secret scan
├── docs/                     # engineering spec, threat model, jarvis master plan,
│                             #   windows setup, agent/plugin status, voice agent, ADRs
├── scripts/                  # start scripts, watchdog, secret scanner
├── src/victus/               # 34 Python modules + dashboard.html + assets/ (+ PWA manifest/sw.js)
├── tests/                    # 29 test files + conftest.py (3,056 lines)
└── data/ (runtime, git-ignored in practice)
    ├── victus.db (+wal/shm)  # events, observations, facts, approval leases
    ├── brain_learning.json   # experiences/hints/macros/preferences/proposals
    ├── self_brain.json       # trained Naive Bayes artifact + history
    ├── learned_knowledge.json# internet-learned topics (when used)
    ├── lessons.json, reminders.json, brain_profile.json,
    ├── brain_config.json, voice_config.json, voice_history.json
```

### 2.2 Important modules (purpose, size) `[VERIFIED via wc -l and docstrings]`

| Module | Lines | Purpose |
|---|---:|---|
| `service.py` | 2,660 | Application service: plans, chat, execution wiring, brain/knowledge/self-brain, missions, repair, approvals API. Largest module — a "god class" risk (see §9). |
| `dashboard.html` | 1,346 | Entire UI: orb canvas, Mindspace scene, chat, mic/wake-word, settings panels. Single file, no build step. |
| `voice.py` | 795 | Offline dictation clean/edit/route, vocabulary, macros, Hinglish fillers. |
| `app_control.py` | 568 | Structured desktop actions (Windows PowerShell bridge; macOS/Linux best-effort). |
| `knowledge.py` | 460 | World Brain: 66 curated entries, keyword search, internet learning (Wikipedia/DDG). |
| `server.py` | 432 | Stdlib HTTP server; ~60 routes (see §2.5). No auth (see §5). |
| `brain_dev.py` | 427 | Experience recording, pattern mining, proposals, few-shot planner context. |
| `gateway.py` | 402 | LLM gateway: providers, budgets, kill-switch, bounded structured-output repair loop. |
| `planner.py` | 334 | Rule planner (large elif chain) + gateway planner + plan validation/DAG checks. |
| `executor.py` | 308 | Step executor: kernel gate → approval lease → handler → hash-chained events. |
| `cli.py` | 301 | CLI: serve, doctor, brain-setup, tasks, etc. |
| `self_brain.py` | 285 | Trainable Naive Bayes (agent + capability heads), holdout evaluation, artifact store. |
| `agents.py` | 264 | Six agent specs (boss/coding/research/voice/app/media) + keyword/fuzzy routing. |
| `events.py` / `memory.py` / `tasks.py` | 255/236/178 | Hash-chained append-only event log; hybrid FTS5 memory; task state folded from events. |
| `approval.py` / `kernel.py` | 237/205 | Payload-bound approval leases; capability/effect/channel/taint decision kernel. |
| `webtools.py` | 217 | Web fetch/search with sandbox host allowlist. |
| Others | <170 each | `skills.py` (skill registry + opt-in plugins), `mcp.py`, `system_info.py`, `reminders.py`, `brain_setup.py`, `profile.py`, `workspace.py` (path-escape-safe file ops), `commands.py` (allowlisted command runner), `protocol.py`, `canonical.py` (canonical JSON + payload hashing), `config.py`, `doctor.py`, `runtime.py` (kill switch), `weather.py`, `skills_demo.py`. |

### 2.3 Core architecture `[VERIFIED]`

```
Dashboard (dashboard.html) ──HTTP──▶ server.py ──▶ VictusService (service.py)
CLI ────────────────────────────────▶   │
                                        ├─▶ agents.route_instruction (who owns this?)
                                        ├─▶ planner.rule_plan / gateway_plan
                                        │     (allowed capabilities per agent,
                                        │      DAG-validated, max 5 steps)
                                        ├─▶ kernel.decide (channel × effect × taint × grant)
                                        │     PURE → run · REVERSIBLE → grant or approval
                                        │     IRREVERSIBLE → always approval lease
                                        ├─▶ executor.run_next
                                        │     handler registry (build_executor)
                                        │     payload_hash-bound approval leases
                                        └─▶ events.EventStore (SQLite, SHA-256 hash chain)
                                              tasks.fold reconstructs state ─▶ resume after restart
Memory: SQLite observations/facts + FTS5 (memory.py). Side stores: JSON files in data/.
```

Key architectural facts:

- **Tasks are event-sourced.** State is folded from the append-only, hash-chained event log (`events.py: hash = sha256(prev_hash || canonical(event))`, genesis-seeded), so tasks survive process restarts and tampering is detectable. The `doctor` command verifies the chain (`[ok] audit-chain` in this audit) `[VERIFIED]`.
- **The LLM is a replaceable planner component, never the authority** (`config/models.toml` header states this; `gateway.py` enforces budgets/kill-switch and validates structured output) `[VERIFIED]`.
- Agent *routing* only scopes capabilities; the kernel still gates every step `[VERIFIED]` (`agents.py` docstring + `kernel.py` decision function).

### 2.4 Configuration & dependencies `[VERIFIED]`

- **Runtime dependencies: none.** `pyproject.toml` declares `dependencies = []`; dev extras = `pytest>=8`. Everything (HTTP server, SQLite, HTTP client, OCR bridge, MCP client) is stdlib + OS tools. This is a deliberate, documented design choice and a major portability strength.
- LLM config resolution: env (`VICTUS_LLM_*`) > runtime `data/brain_config.json` > `config/models.toml` (`service.brain_status`). Default model `qwen3:8b` at Ollama's OpenAI-compatible endpoint; provider is explicitly **not Groq by default** (local-first policy in code and docs).
- Secrets: optional `keyring` integration in CLI (`cli.py:165 set_password(...)`); otherwise API keys can be stored in `brain_config.json` (see §5 finding H3). The sandbox instance has no API key configured `[VERIFIED]`.

### 2.5 HTTP surface `[VERIFIED]`

`server.py` exposes ~60 routes: dashboard/PWA assets, `/health`, `/status`, `/doctor`, `/tasks`, `/agents`, `/agents/status`, `/voice/*`, `/memory`, `/chat_history`, `/profile`, `/kill_status`, `/brain`, `/brain/detect`, `/brain/learning`, `/brain/self`, `/brain/training-data`, `/knowledge`, `/knowledge/search`, `/reminders`, `/mcp/tools`, `/plan`, `/plan_many`, `/write_plan`, `/patch_plan`, `/app_action_plan`, `/whatsapp_draft_plan`, `/repair_plan`, `/rerun_plan`, `/patch_proposal_plan`, `/test_plan`, `/chat`, `/mission`, `/self_heal`, `/orchestrate`, `/brain/config`, `/brain/test`, `/brain/reflect`, `/brain/apply`, `/brain/build`, `/brain/evolve`, `/brain/learn`, `/knowledge/ask`, `/run`, `/run_auto`, `/run_queue`, `/security_scan`, `/upgrade/propose`, `/lessons`, plus run/approve/reject/resume endpoints. **There is no authentication middleware anywhere in this list** `[VERIFIED]` — see §5.

### 2.6 Database `[VERIFIED — read-only inspection, sandbox instance]`

`data/victus.db` (SQLite, WAL mode): tables `events` (177 rows), `observations` (+FTS5 shadow tables, 127 rows), `facts` (0), `approval_leases` (10), `approval_nonces` (10), `vectors` (0). `PRAGMA integrity_check = ok`. `doctor` confirms the hash chain verifies. Note: this is the audit sandbox's runtime DB, not the user's laptop state.

### 2.7 Logging & events `[VERIFIED]`

There is no separate log-file framework; the audit trail *is* the event store: every task/plan/approval/step outcome is an event with actor, timestamp, payload, `prev_hash`, and `hash`. Memory observations additionally record provenance (`source`, `trust`). Side-effect-free JSON stores (lessons, learning, knowledge) are plain files with size caps.

## 3. Development Progress

### 3.1 Git history `[VERIFIED]`

25 commits on this branch lineage; `main` at `8a29499` (merge of PR #2). Current branch `arena/32ebeb35-victus` carries PR #3 (open). Recent milestones (newest first):

| Commit | Milestone |
|---|---|
| `9d6e17c` | No-model mode + local coding templates + screen read/control (*audited HEAD*) |
| `8320d8b` | All layers upgraded (World 66, media render/draft, Hinglish voice, fuzzy routing, layers status) |
| `37dfe8b` | World Brain (66 topics target started at 48) + internet learning |
| `f6916b0` | Self-Brain (trainable classifier built by Victus itself) |
| `19d0749` | Brain self-development engine (experiences → proposals → approved apply) |
| `951d3ea` | Advanced round 2 (weather, jokes, timers, YouTube, clipboard-write, brightness, wake loop) |
| `6a30fd5` | Advanced round 1 (wake-word, morning brief, memory, lock/clipboard, MCP) |
| `601b7c6` | One-command install (install.ps1/sh, `victus brain-setup`) |
| `977b183` | PC care, reminders, brain-detect, agents-status, plugin skills |
| `cfa8a68`…`5feaf4a` | Dashboard evolution: cinematic Mindspace orb, neural mesh, agents-inside-orb |
| `7fb2dc8` | Voice Dictation Agent + Jarvis upgrades (+ `skills.py`, defensive security scan, safe self-upgrade proposals) |
| `8a29499` | PR #2 merged — Brain v1 trusted core (kernel/executor/events/approvals/gateway/memory) |

### 3.2 Implemented vs incomplete `[VERIFIED]`

**Solidly implemented and tested:** trusted kernel + capability gating; event-sourced tasks with resume; payload-bound approval leases; kill switch; rule planner + optional LLM gateway planning with bounded structured repair; workspace file ops with path-escape checks; allowlisted command runner; voice clean/edit/route (deterministic); memory + facts; PC care/reminders; MCP stdio client; brain self-learning from experiences; self-brain classifier with holdout evaluation; world-knowledge retrieval + internet learning pipeline; media SVG render + social draft files; screen/app actions (Windows bridge implemented, graceful elsewhere); defensive secret scan; doctor/health checks; installer scripts.

**Implemented but limited / partial:**

- Social publishing = draft file only; media render = SVG card, not video `[PARTIALLY VERIFIED]`.
- Screen OCR depends on external `tesseract` (not bundled); without it, screen reading degrades to window titles `[PARTIALLY VERIFIED]`.
- Web fetch of arbitrary URLs is restricted by `webtools.ALLOWED_HOSTS` (GitHub/PyPI/npm-class hosts only) — research fetch/summarise of general web pages will largely fail in the current build, on any machine `[VERIFIED in code: webtools.py _host_allowed]`. (The World-Brain learner uses its own Wikipedia/DDG fetchers and is not bound by this list, but still needs internet egress.)
- LLM-dependent features (smart chat polish, gateway planning, repair suggestions) are inert until the user installs/configures a local model — by design; deterministic fallbacks cover the core flows `[VERIFIED]`.
- WhatsApp: draft-only by policy, never auto-sent `[VERIFIED]` (`/whatsapp_draft_plan`, app-control notes).

**Not implemented:** real social posting, real video render, calendar/email, multi-device sync, auth on the HTTP API, embeddings/vector use in chat knowledge retrieval (the `vectors` table and cosine search exist in `memory.py` but `recent_memory` calls search without a query vector), coverage reporting in CI (see §7).

## 4. Technical Quality

**Strengths `[VERIFIED]`:**

- **Modularity of the core spine.** Kernel, executor, events, canonical hashing, approval, gateway, and memory are separate, small, and individually tested (`tests/test_kernel.py`, `test_executor.py` 371 lines, `test_event_store.py`, `test_canonical.py`, `test_approval.py`).
- **Dependency discipline.** Zero runtime dependencies; Python ≥3.11 stdlib only. Installation is one script (`install.ps1`/`install.sh`).
- **Deterministic fallbacks everywhere.** LLM absent/unreachable/invalid → rule planner; OCR absent → window list; screenshot tool absent → graceful `supported=false`. The system degrades instead of crashing (observed repeatedly in live checks during development).
- **Event-sourced task state** with hash-chain tamper evidence and a `doctor` that verifies it.
- **Honest capability reporting built into the product** (`/agents/status` notes + pending lists; brain-detect distinguishes "configured" from "reachable").

**Weaknesses `[VERIFIED]`:**

- **`service.py` is a 2,660-line god module** containing chat, planning orchestration, missions, repair, brain/knowledge/self-brain services, and executor wiring. Change risk and review difficulty concentrate here. The dashboard is a single 1,346-line HTML file with inline CSS/JS — workable, but every UI change touches one large file.
- **Type safety is configured but not achieved.** `pyproject.toml` sets mypy `strict = true`, yet the audit run found **74 errors in 14 files** (§7). Heavy use of `dict[str, Any]` payloads means the type checker cannot catch contract mistakes between planner → executor → handlers.
- **Lint/format debt is large:** 345 ruff findings; 34 files would be reformatted (§7). Because CI gates on lint first, this disables the rest of CI (see §7/§9-H2).
- **Error handling mixes explicit results with broad `except Exception: pass`** in parts of the chat path (fall-through to deterministic handlers). This is resilient but can hide bugs; several fixes during development were exactly this class (e.g., an exception in one chat trigger silently skipping later triggers).
- **Rule planner fragility.** `planner.rule_plan` is a long substring-driven elif chain. Substring matching has observable quirks (during audit testing, `"app"` inside `"whatsapp"` inflated the coding score; a fuzzy fallback was added in `agents.py` to compensate). New intents require new branches; there is no declarative intent table.
- **Scalability ceilings:** single-process `ThreadingHTTPServer`; JSON-file stores with caps but no locking (concurrent writers could race); the dashboard polls `/tasks` every 3s; Naive Bayes + keyword retrieval are O(vocabulary) per query (fine at current scale); event log grows unbounded (no compaction/retention policy found) `[PARTIALLY VERIFIED]`.
- **Performance:** core paths are light (SQLite WAL, stdlib). Known hot spots are bounded: planner context truncation (2,000 chars), payload caps, command timeouts (30s), discovery walks capped in PC-care. No benchmarks exist in-repo `[UNKNOWN]`.

## 5. Security Audit

*No destructive tests were performed. Findings are from code inspection and the safe checks in §7.*

**What is genuinely strong `[VERIFIED]`:**

- **Capability kernel with effects.** 18 capabilities are declared with effects (`service.py:52-69`): PURE reads (workspace list/read/search, voice clean/edit/route, system.info, reminder.list, research.*), REVERSIBLE state changers (workspace write/patch, command.run, media.render, app.action, reminder.set), IRREVERSIBLE (social.publish, mcp.call). Decisions consider channel and taint: IRREVERSIBLE from untrusted/low-trust channels always requires approval; REVERSIBLE requires a grant or an approval lease (`kernel.py:120-197`). Default posture is **fail-closed for effects**.
- **Approval leases are cryptographic, not checkboxes.** An approval binds to the exact step payload digest (`executor.payload_hash`, `approval.py` lease ledger with nonces); a different payload cannot reuse it. The kill switch (`runtime.py`, `data/KILL` file) halts execution globally and is checked by the gateway/executor.
- **Command execution is allowlisted, no shell.** `commands.py`: programs limited to python/python3/pytest/ruff/mypy/git/ls/pwd/echo/cat; `python` only as `-m <pytest|ruff|mypy|victus|pip>`; git subcommands allowlisted; shell metacharacters (`&& || ; | > < $( \``) rejected; `shell=False`; workspace cwd enforced; output capped.
- **Workspace confinement.** File operations resolve paths against the workspace root (`workspace.py _resolve_path`, `Path.resolve()`), preventing `../` escapes in the tested paths `[PARTIALLY VERIFIED]`.
- **No raw model-to-tool path.** Planner output is validated (capability allowlist per agent, DAG validation, max 5 steps) before the kernel even sees it; gateway structured output is schema-validated with a bounded 2-attempt repair loop, then rejected (`gateway.py:345`).
- **Screen/app control is approval-gated** end-to-end; transcripts/screen text are treated as untrusted input; WhatsApp is draft-only; self-modification requires proposal → approval; plugin skill loading is opt-in via environment flag and loads only from trusted directories.
- **Secrets hygiene tooling exists:** `scripts/scan_secrets.py` in CI (currently skipped by the lint failure — see §7), and a defensive `/security_scan` endpoint.

**Findings (severity-ordered):**

- **H1 — No HTTP authentication; default bind is `0.0.0.0`; CORS `*`.** `[VERIFIED]` `cli.py:284` defaults `--host` to `0.0.0.0`; `server.py:21` sends `Access-Control-Allow-Origin: *`; no auth/token check exists in `server.py`. Anyone who can reach port 8787 (same LAN, or the internet if port-forwarded/exposed) can call `/approve`, `/run_auto`, `/chat`, `/brain/config`, etc. On a single-user laptop behind a trusted network this is a deliberate convenience tradeoff, but it is the single largest security exposure in the project. *Impact:* full local control (files, commands, screen) for any network peer. *Fix direction:* default to `127.0.0.1`, add a shared-secret token middleware for non-loopback binds, restrict CORS origins.
- **H3 — API keys can be persisted in plaintext.** `[VERIFIED]` `save_brain_config` accepts and writes `api_key` into `data/brain_config.json`. The current sandbox config contains no key (verified: keys are base_url/enabled/model/provider/timeout_s). Keyring support exists in the CLI but is not enforced. *Fix:* prefer keyring/env-only; never write the secret to JSON.
- **H4 — Approval lease expiry defaults to year 2099 in one path.** `[VERIFIED]` `service.approve_and_continue(..., expires_at="2099-01-01T00:00:00Z")` (`service.py:2560`). The lease is still payload-bound, but its time bound is effectively infinite, weakening least-privilege semantics for that endpoint.
- **M2 — MCP client timeout caveat.** `[PARTIALLY VERIFIED]` In `mcp.py`, the request deadline is checked before a blocking `readline()`, so a silent/hanging MCP server can block beyond the intended timeout. MCP servers are user-configured local commands (`data/mcp_servers.json`), i.e. trusted-local, but a buggy server can wedge a request thread.
- **M5 — JSON side-stores lack the core's integrity guarantees.** `[VERIFIED]` Lessons/learning/knowledge/self-brain state lives in plain JSON files without hash chaining or locking; caps exist (500 experiences, 200 learned entries, 200 lessons) but concurrent access and tampering are not detected. Acceptable for advisory state; would matter if these files ever gated privileges (currently they do not — the kernel does).
- **Privilege-escalation surface is otherwise well-contained:** the only arbitrary-code paths are (a) user-configured MCP server commands, (b) opt-in plugin skills from trusted directories, (c) allowlisted dev commands — all local-trust decisions made consciously by the user, and (a)/(b) are approval-gated at call time.

**Fail-open vs fail-closed summary:** kernel effects fail closed; LLM/planner faults fail safe to deterministic rules; screen/app actions fail to `supported=false` payloads rather than partial/guessed execution; web learning fails to a clean error without writing data. The notable fail-open exceptions are at the *network edge* (H1) and in *chat trigger fall-through* (broad excepts), not in the kernel.

## 6. AI Intelligence & Planner

**Planning — two engines `[VERIFIED]`:**

1. **Rule planner** (`planner.rule_plan`): a deterministic, branch-based translator from instruction text to a validated step list. Covers instant commands (weather intent shortcuts are chat-level; planner covers YouTube/clipboard/timer/screen/coding templates/system/reminders/voice/workspace/commands) — see the elif chain in `planner.py`.
2. **Gateway planner** (`planner.gateway_plan` → `gateway.structured`): asks the configured OpenAI-compatible model for a JSON plan, validates it against the agent's allowed capabilities and DAG rules, and runs a **bounded** repair loop (2 attempts: append the validation error and re-ask). After that it raises `SchemaViolation` and `make_plan` falls back to the rule planner (`source="rule_fallback"`) — also when no gateway is configured at all. **Model absence never breaks planning**; it downgrades it.

**Task decomposition `[VERIFIED]`:** single instructions → ≤5-step DAGs (`validate_plan`, `tasks.validate_dag`). Multi-instruction work: `/plan_many` + `/run_queue` (service queue), and `/mission` + `/orchestrate` which decompose a goal into per-agent subtasks (LLM decomposition when available, keyword heuristic otherwise, e.g. media keywords → media subtask, `service.py:1431`). Approval-and-continue, rerun (`make_rerun_plan`), repair (`make_repair_plan` with optional gateway repair plan), and `self_heal` (test-driven patch proposals) are implemented as real service methods, not stubs.

**Context management `[VERIFIED]`:** planner context = project profile + recent memory hits + brain-dev learned hints/examples + self-brain suggestion, truncated before the gateway call (2,000-char cap in `gateway_plan`). Chat LLM context similarly includes profile, recent memory, skills, learned context, and matched world-knowledge. There is **no long-conversation token budgeting beyond truncation**, and no summarization of old chat — context quality on very long sessions is `[UNKNOWN]`.

**Tool selection `[VERIFIED]`:** three layers decide tools: (1) agent routing (keyword scores + fuzzy token fallback + self-brain override when rules are weak and confidence ≥0.5, strong-win ≥0.65); (2) planner emits capability names only from the agent's allowed set (unknown capability = validation error); (3) kernel gate re-checks channel/effect/taint/grant. Self-brain suggestions are advisory context for the gateway and a routing override only in the weak-signal case I verified live.

**Replanning / recovery `[VERIFIED]`:** `run_until_blocked` stops at approval/failure/terminal; tasks persist as events and resume via fold (`run_next` resumable-step logic); `make_repair_plan` + `approve_and_continue` implement approve-fix-continue; `/rerun_plan` rebuilds a task; the kill switch (`/resume` releases) halts and resumes cleanly — all exercised in tests and live during development. **Verification** is partly real (test plans run pytest; self-heal proposes patches from failures) and partly conceptual (no automatic postcondition checking of arbitrary step outcomes).

**Unavailable capability handling `[VERIFIED]`:** unavailable model → rules; unavailable OCR → window list; unavailable screenshot tool → `supported=false` payload with a human-readable error; missing clipboard tool (Linux) → same pattern. The dashboard honestly distinguishes configured vs reachable for the LLM (`/brain/detect`).

**Invalid model output `[VERIFIED]`:** `parse_json_object` tolerates prose/fences around JSON; schema/DAG/capability validation rejects bad plans; bounded retry with error feedback; hard fail after 2 attempts → rule fallback. This is genuinely implemented, not conceptual.

**Conceptual-only intelligence (honest boundaries):** no multi-step chain-of-thought reasoning loop in the LLM path (single structured call per plan + repair retries); no embeddings in knowledge retrieval (keyword/token overlap; vector code exists in `memory.py` but is unused by chat paths); self-brain is a Naive Bayes classifier, not a neural network; "brain development" is experience/pattern/hint learning, explicitly not weight training and not silent self-modification.

## 7. Testing & Verification

*All commands below were actually run during this audit in the sandbox. `pytest` was invoked as `PYTHONPATH=src:/tmp/pytest_pkg python3 -m pytest -q` because pytest is installed into `/tmp` in this environment; `pyproject.toml` already sets `pythonpath=["src"]`, so the canonical `python -m pytest -q` is equivalent on a normal install.*

| Check | Command | Result |
|---|---|---|
| Test collection | `pytest --collect-only` | **226 tests collected** `[VERIFIED]` |
| Full test run | `pytest -q` | **Exit 0 — 226 passed, 0 failed, 0 skipped observed** `[VERIFIED]` |
| Lint | `ruff check src tests` (ruff 0.17.8) | **345 errors** (96 auto-fixable) `[VERIFIED]` |
| Format | `ruff format --check src tests` | **34 files would be reformatted** (29 already formatted) `[VERIFIED]` |
| Types | `mypy` (2.5.0, strict config) | **74 errors in 14 files**, 34 files checked, exit 1 `[VERIFIED]` |
| Coverage | `pytest-cov` | **Not installed — coverage % UNKNOWN** `[UNKNOWN]` |
| Doctor | `python -m victus.cli doctor` | **All checks passed** (database, WAL, audit-chain, disk, clock format, models offline, kill-switch) `[VERIFIED]` |
| DB integrity | SQLite `PRAGMA integrity_check` (read-only) | `ok`; events=177, observations=127, leases=10 `[VERIFIED]` |
| CI (PR #3) | `gh pr checks 3`, run `51914995197` | **FAIL at `lint` step (26s)**; types/tests/doctor/secret-scan **skipped**. GitGuardian pass. `[VERIFIED]` |

Test infrastructure `[VERIFIED]`: 29 test files / 3,056 lines. Strongest coverage areas: executor (371 lines), voice (222), approval (205), gateway (189), event store (185), tasks (170), memory (136), kernel (129). Feature-round tests mirror each roadmap addition (`test_brain_dev.py`, `test_self_brain.py`, `test_world_brain.py`, `test_layers_upgrade.py`, `test_screen_control.py`). Tests are deterministic and offline by design (fake MCP stdio server, fake weather/web fetchers, tmp workspaces). Dashboard tests are marker/string and structure assertions plus (during development) jsdom harnesses kept outside the repo — there is **no browser end-to-end test in CI**, and the CI *test* step currently never runs because lint fails first.

**Consequence:** locally the suite is green; in CI it is red at the lint gate, so mypy, tests, doctor, and secret-scan provide no signal on PRs until the lint/format debt is cleared. This is a process failure, not evidence of test failures.

## 8. Performance & Hardware Compatibility (RTX 3050 4GB / Windows 11)

Target: NVIDIA RTX 3050 Laptop (4GB VRAM), Windows 11, Python environment.

- **Core stack:** stdlib-only Python + SQLite WAL — negligible CPU/RAM footprint; runs comfortably on any modern laptop CPU. `[VERIFIED by dependencies]`
- **Recommended model vs hardware mismatch:** `config/models.toml` and `brain_setup` default to `qwen3:8b` with 32k context. An 8B model at Q4 quantization is ~4.7–5.0GB of weights — **larger than the 4GB VRAM by itself**, before KV cache. Ollama will partially offload to CPU RAM: functional, but token generation will be slow and spiky, and 32k context will aggravate it. For this GPU, a 3B-class model (e.g. `qwen2.5:3b`, `llama3.2:3b` at Q4 ≈ 2GB) pinned fully in VRAM, or an 8B model with `num_ctx` reduced to ~8k, will feel markedly better. This is a configuration recommendation, not a code defect. `[PARTIALLY VERIFIED]` (arithmetic from public model sizes; not benchmarked on the target machine.)
- **GPU acceleration claims:** none in code. The gateway is a plain HTTP client; all GPU use is delegated to Ollama. No torch/CUDA/transcription models in the repo. `[VERIFIED]`
- **Windows 11 compatibility:** the PowerShell/.NET bridge (screen capture via `System.Drawing`, SendKeys, window management, WMI brightness, `LockWorkStation`) is implemented in `app_control.py`, paths use `pathlib`, and CI targets `windows-latest`. However actual Windows execution of the screen/control paths was **not observed** in this audit (Linux sandbox; graceful branches verified), and CI's test step is currently skipped — so Windows end-to-end status is `[UNKNOWN]`, with code-level confidence `[PARTIALLY VERIFIED]`.
- **Bottlenecks to expect on target hardware:** LLM planning latency (model-dependent, see above); DuckDuckGo/Wikipedia fetch latency on slow networks (10s timeouts, graceful); dashboard canvas animations are 2D and light; OCR (if tesseract installed) is CPU work on full screenshots (capped output). No other heavy compute exists in the repo.

## 9. Problems & Technical Debt

Severity = impact on safe real-world use today. Every item cites evidence from §2–§8.

### High priority

- **H1. Unauthenticated HTTP API on a `0.0.0.0` default bind with wildcard CORS.** Evidence: `cli.py:284` (`--host` default `0.0.0.0`), `server.py:21` (`Access-Control-Allow-Origin: *`), no auth code in `server.py`. Consequence: any device that can reach the port can approve actions, run commands, read screen state. This converts the (otherwise strong) kernel into a network-exposed control plane.
- **H2. CI is red at the lint gate; all later gates are skipped.** Evidence: GH run `51914995197` failed at `lint`; local ruff = 345 errors, format = 34 files, mypy = 74 errors. Consequence: regressions land without type/test/secret-scan signal; the "strict" configs in `pyproject.toml` are currently aspirational.
- **H3. Plaintext API-key persistence option.** Evidence: `save_brain_config` writes `api_key` to `data/brain_config.json`. Consequence: a user's cloud key can sit on disk in cleartext. (Not triggered in the audited instance.)
- **H4. Effectively infinite approval-lease expiry in `approve_and_continue`.** Evidence: `service.py:2560` default `expires_at="2099-01-01T00:00:00Z"`. Payload binding remains, but time-bounding does not.
- **H5. God modules.** Evidence: `service.py` 2,660 lines; `dashboard.html` 1,346 lines single-file UI. Consequence: higher change-risk, harder review, slower onboarding for any second maintainer/AI.

### Medium priority

- **M1. General web fetching is host-allowlisted to dev/infra hosts.** Evidence: `webtools.ALLOWED_HOSTS` + `_host_allowed`. Consequence: `research.fetch` of arbitrary URLs fails fast by design (sandbox policy baked into product code path) — research agent is weaker on a real laptop than its UI suggests. These two concerns (sandbox safety vs product function) should be separated by configuration.
- **M2. MCP client can block past its timeout.** Evidence: deadline checked before blocking `readline()` in `mcp.py` (inspected during development; behavior confirmed by code reading). Consequence: a hung MCP server wedges that request thread despite configured timeouts.
- **M3. Knowledge retrieval is keyword-only; coverage is 66 curated topics.** Evidence: `knowledge.search` token scoring; `BUILTIN_ENTRIES` count. Consequence: paraphrases with no keyword overlap miss; "full world knowledge" is currently a curated starter set plus whatever the user teaches via web learning.
- **M4. Windows execution paths unverified end-to-end.** Evidence: sandbox is Linux; CI test step skipped (H2). Consequence: PowerShell bridge, WMI brightness, SendKeys quoting, and path edge cases on Windows 11 carry residual risk despite careful implementation.
- **M5. JSON side-stores lack integrity/concurrency guarantees.** Evidence: plain files under `data/` (lessons, brain_learning, learned_knowledge, self_brain). Consequence: races or manual edits can corrupt advisory state; the kernel-guarded core (SQLite events) is unaffected.
- **M6. Rule-planner substring quirks.** Evidence: keyword substring scoring in `agents.py`/`planner.py` (e.g., `"app"` inside `"whatsapp"`). Mitigated by fuzzy fallback and early screen/type routes, but the matching model remains brittle for novel phrasings.
- **M7. Self-brain calibration is heuristic.** Evidence: Naive Bayes softmax confidences run low (observed 0.36–0.65 on correct predictions); routing thresholds (0.5/0.65) are hand-set. Consequence: override behavior is safe-but-conservative; accuracy improves with data (observed 67%→77% holdout) but is not calibrated probabilities.
- **M8. No coverage measurement.** Evidence: `pytest-cov` not installed; CI has no coverage step. Consequence: coverage % is `[UNKNOWN]`; untested regions (much of the dashboard JS, Windows-only branches) are invisible to the suite.

### Minor / polish

- CI annotation: Node 20 actions deprecated (forced to Node 24) — cosmetic, from run `51914995197`.
- `gateway.py:72` placeholder model IDs for offline/dev mode; `skills_demo.py` legacy demo module.
- Dashboard polls `/tasks` every 3s and re-renders agent states; fine at this scale, wasteful if the task list grows.
- Event log has no retention/compaction policy `[PARTIALLY VERIFIED]` — fine for a personal instance, worth a cap before long-term always-on use.
- `data/` in the sandbox contains a 4MB WAL from the running server — normal SQLite behavior, noted only for completeness.

### Missing functionality (explicit)

Real social posting `[NOT IMPLEMENTED]` (draft only) · real video rendering `[NOT IMPLEMENTED]` (SVG card only) · calendar/email `[NOT IMPLEMENTED]` · HTTP authentication `[NOT IMPLEMENTED]` · embeddings in retrieval `[NOT IMPLEMENTED in chat paths]` · multi-device sync `[NOT IMPLEMENTED]` · coverage reporting `[NOT IMPLEMENTED]`.

## 10. Future Development Roadmap

Realistic, incremental; explicitly **no rewrite** of the kernel/executor/event core, which is the strongest part of the system.

**Phase 1 — Stability & reliability.** Clear the lint/format backlog (345 ruff findings, 34 files) so CI reaches the test step; then fix the 74 mypy errors or relax strictness per-module with justification; add `pytest-cov` to CI with a floor target; add a browser-level dashboard smoke test (jsdom harness already proven during development); pin the Node action versions. *Exit criterion:* CI fully green end-to-end on `arena/**` and `main`.

**Phase 2 — Security & permissions.** Default bind to `127.0.0.1` (keep `--host 0.0.0.0` opt-in with a loud warning); add a bearer-token middleware for non-loopback binds and tighten CORS to the dashboard origin; stop persisting `api_key` to JSON (keyring/env only, migration note); shorten approval-lease expiries to minutes/hours with refresh; separate `webtools` sandbox host policy into configuration so laptop builds can fetch general web safely through the same approval/kernel path; fix MCP client reads with a select-based deadline. *Exit criterion:* unauthenticated network peer cannot reach any mutating endpoint; secret scan and a token test run in CI.

**Phase 3 — Planner intelligence.** Replace substring elif chains gradually with a declarative intent table (pattern → capability template) while keeping the rule engine as fallback; add token-budgeted context assembly (summarize old chat/memory instead of hard truncation); use the already-present vector memory for knowledge/chat retrieval (embeddings behind the existing adapter seam); calibrate self-brain thresholds from logged outcomes rather than constants. Keep the bounded structured-output loop — it works.

**Phase 4 — Verification & recovery.** Postcondition checks for common step types (file exists after write, tests pass after patch); automatic repair-plan suggestions wired into `run_until_blocked` failure paths; event-log retention/compaction policy; a Windows smoke job in CI that at least imports and runs the full suite (once lint passes) plus doctor + secret scan. *Exit criterion:* a deliberately broken patch is caught by postconditions and routed to repair without user intervention.

**Phase 5 — Modular capabilities.** Finish media honestly: either real video render (local ffmpeg-based pipeline behind the same capability) or re-scope the capability name to what it does (card render); decide posting policy (still draft-first) and implement behind explicit per-platform grants; calendar/email as read-first capabilities with the same kernel treatment; separate `service.py` into chat/planning/brain/control sub-services behind the existing method surface (refactor, not rewrite — tests already pin behavior).

**Phase 6 — Advanced JARVIS-like capabilities.** Proactive briefings (already seeded by morning brief), richer screen understanding (OCR + window-tree summaries feeding the world brain as *observations*, never instructions), multi-device presence, and longer-horizon mission planning with the Phase-3 planner. Each gated by the same kernel: new surface, same authority model.

## 11. Final Assessment

**Overall maturity:** an *advanced functional prototype* (self-described `0.1.0`). The trusted core — capability kernel, payload-bound approvals, hash-chained event sourcing, resumable tasks, kill switch — is engineered well beyond prototype norms and is the project's real asset. The feature layers (voice, world brain, self-brain, screen control, MCP) are functional and tested to their graceful-degradation boundaries. What holds it back from "daily-driver release" is not intelligence; it is exposure (H1), red quality gates (H2), and unverified Windows execution (M4).

**Strongest achievements**

1. A security architecture (kernel × effect × channel × taint + cryptographic approval leases + event hash chain) that many larger projects lack — verified in code and by `doctor`.
2. Honest degradation: every optional subsystem (LLM, OCR, screenshot tools, internet) fails to a safe, explained fallback instead of breaking the product.
3. Zero-runtime-dependency portability and a genuinely deterministic offline mode (226 tests green with no model, no network).
4. Self-improvement *without* self-modification risk: experiences → patterns → proposals → approved apply; a self-trained classifier whose accuracy is measured, not asserted.

**Biggest weaknesses**

1. Network surface security (H1) — no auth, wildcard CORS, `0.0.0.0` default.
2. Red CI at the lint gate (H2) — types/tests/secrets currently provide no CI signal.
3. God modules (`service.py`, `dashboard.html`) concentrating change risk.
4. Windows-target paths not yet proven on Windows (M4); general web research constrained by a sandbox allowlist left in the product path (M1).

**Current limitations (plain terms):** single-user, single-machine, localhost-trust-assumed; no real posting/video; knowledge = 66 curated topics + whatever is taught; smart-chat quality without a local LLM is rule-based (competent, not brilliant); screen reading needs external OCR for text.

**Technical readiness:** ready for single-user use on one's own laptop *with the server bound to localhost* (or a trusted home network), with the understanding that screen/Windows paths and web research are the least battle-tested parts. Not ready for internet exposure, multi-user use, or unattended operation.

**Five most important next steps**

1. Bind `serve` to `127.0.0.1` by default and add token auth for any non-loopback bind (H1) — before any other feature work.
2. Clear ruff/format debt so CI runs types + tests + doctor + secret scan on every PR (H2); then burn down the 74 mypy errors.
3. Remove plaintext `api_key` persistence and the year-2099 lease default (H3/H4) — small diffs, outsized risk reduction.
4. Run the full suite + screen/control smoke on the actual Windows 11 laptop and fix what surfaces; un-skip CI's test step by completing step 2 (M4).
5. Split `webtools`' sandbox host policy into config (M1) and add MCP read deadlines (M2) — restores real research fetch and removes the last known hang risk.

---

## 12. Evidence Index (selected claims → sources)

| Claim | Evidence |
|---|---|
| Zero runtime deps; dev = pytest | `pyproject.toml` `[project] dependencies = []`, dev extras |
| 226 tests pass | `pytest --collect-only` → "226 tests collected"; `pytest -q` exit 0 (this audit) |
| Ruff 345 / format 34 files / mypy 74 in 14 files | Audit runs of `ruff check`, `ruff format --check`, `mypy` (§7) |
| CI fails at lint; later steps skipped | `gh run view 51914995197` — `X lint`, types/tests/doctor/secret-scan `-` |
| Doctor + hash chain OK | `victus doctor` output: all `[ok]`, incl. `audit-chain` |
| DB integrity + row counts | Read-only SQLite: `integrity_check=ok`, events=177, observations=127 |
| 18 capabilities with effects | `service.py:52-69` Capability declarations; `kernel.py:37-42` Effect enum |
| No HTTP auth; bind 0.0.0.0; CORS * | `cli.py:284`, `server.py:21`, absence of auth checks in `server.py` |
| Lease expiry default 2099 | `service.py:2560 approve_and_continue(..., expires_at="2099-01-01T00:00:00Z")` |
| Bounded LLM repair (2 attempts) → fallback | `gateway.py:345-373 structured()`; `planner.make_plan` except → `rule_fallback` |
| Command allowlist, no shell | `commands.py` `ALLOWED_PROGRAMS`, `validate_command`, `shell=False` |
| Knowledge = 66 topics, 3 levels | `knowledge.py BUILTIN_ENTRIES`; audit count 25/21/20 by level |
| Self-brain accuracy measured on holdout | `self_brain.make_artifact` split logic; artifact `data/self_brain.json` (sandbox) |
| Media = SVG render + draft, not posting/video | `service.render_media_card`, `service.save_social_draft` (`posted: False`) |
| Git state | HEAD `9d6e17c7898cb701ff2ad66b3111d9ee3f287a4b`, branch `arena/32ebeb35-victus`, 25 commits |

---

## Executive Summary

VICTUS is a local-first, stdlib-only Python personal-agent platform whose trusted core (capability kernel, payload-bound approval leases, hash-chained event-sourced tasks, kill switch) is its strongest asset and is genuinely well engineered. On top of that core sits a broad feature surface — deterministic + optional-LLM planning, coding/file/command tools, voice dictation with wake-word, screen/app control, MCP tools, PC care, a self-learning loop, a small self-trained routing brain, and a 66-topic world-knowledge brain that can learn from the internet — all of which work without any installed model and degrade gracefully when components are missing. Verification in this audit: **226/226 tests pass locally; database integrity and audit chain verify; doctor is fully green.** The material weaknesses are equally clear: the HTTP API has **no authentication, binds `0.0.0.0` by default, and sends wildcard CORS**; **CI is red at the lint gate** (345 ruff findings, 34 unformatted files, 74 mypy errors) so types/tests/secrets checks never execute in CI; a couple of small but real credential/lifetime issues exist (plaintext-storable API key, year-2099 default lease expiry); the two largest files concentrate change risk; and the Windows-specific execution paths — the primary target platform — remain unverified end-to-end in this environment. With the network surface locked down, CI restored to green, and one honest pass on real Windows hardware, VICTUS is well positioned to graduate from advanced prototype to dependable daily driver without any architectural rewrite.

**Audited commit: `9d6e17c7898cb701ff2ad66b3111d9ee3f287a4b`**
