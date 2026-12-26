# VICTUS — Complete Architecture & Implementation Roadmap

Adopted: 2026-12-26 · Baseline commit: `9d6e17c7898cb701ff2ad66b3111d9ee3f287a4b`
(branch `arena/32ebeb35-victus`, PR #3 verified OPEN against `main` on adoption day)
Evidence: `VICTUS_COMPLETE_TECHNICAL_AUDIT.md` (repo root).

## Architecture decisions (confirmed)

- **Execution model:** Hybrid — local-first execution with optional cloud intelligence.
- **Autonomy:** Supervised — VICTUS independently handles approved workflows; sensitive actions require approval.
- **Foundation:** Evolve the existing repository. Do not replace the working security kernel, task system or event architecture without evidence that a redesign is necessary.

**Central rule:** *The intelligence may decide what needs to happen, but the VICTUS kernel decides what is permitted to happen.* A more capable model never automatically gains more computer, file or network permissions merely because it can reason better.

## 1. Target architecture

Modular, layered, one central authority: the VICTUS Core.

```
VICTUS Experience Layer     Dashboard · Voice · Chat · Windows app · CLI
Cognitive Intelligence      Understanding · Reasoning · Planning · Context · Model routing
VICTUS Trusted Core         Policy kernel · Permission checks · Approvals · Kill switch · Audit
──────── authority boundary ────────
Execution & Agent Runtime   Task orchestration · Specialist agents · Tool execution · Verification · Recovery
Local environment           Models · Files · Apps · Memory · SQLite · Windows tools
Cloud environment           Optional models · Research · External APIs · Remote services
```

Layers communicate through explicit interfaces, not by reaching into each other's internals.
The existing `kernel.py`, `executor.py`, `approval.py`, `events.py` and `canonical.py` remain the security foundation — the audit identifies this core as VICTUS's strongest engineering achievement.

| Layer | Responsibility |
| --- | --- |
| Experience | Communicate with the user, display task state |
| Cognitive | Interpret goals, reason, plan, select models |
| Trusted Core | Decide whether an action is permitted |
| Agent Runtime | Coordinate specialist agents, execute tasks |
| Memory | Supply relevant, sourced context |
| Local/Cloud | Provide models and external capabilities |

## 2. Hybrid intelligence architecture

Hybrid means more than switching between Ollama and Groq. VICTUS gets a **Model Gateway and Routing Engine** selecting a model per task by intent, context, complexity and privacy requirements — considering complexity, latency, cost, availability and privacy.

- **Local model (private by default):** routine tasks, local context, coding assistance, offline fallback.
- **Cloud model (optional):** complex reasoning, long-context research, demanding analysis.
- **Output:** validated structured response — schema validation, policy checks, confidence and evidence.

| Task | Preferred route |
| --- | --- |
| Simple commands | Deterministic local logic |
| Memory retrieval | Local |
| Basic conversation | Local model |
| Complex coding analysis | Cloud or capable local model |
| Sensitive personal context | Local unless explicitly permitted |
| Long research tasks | Cloud-assisted, with source verification |
| No internet available | Local fallback |

Router requirements: provider health checks, timeouts and retry limits, model-specific context budgets, usage/cost tracking, fallback when a provider is unavailable, and **no automatic upload of private files or memory to cloud models**.

Hardware note: the RTX 3050 has 4GB VRAM; the audited default `qwen3:8b` Q4 (~4.7GB weights) exceeds VRAM before KV cache. Benchmark smaller quantized models and context sizes on the actual laptop before choosing defaults — downloadable ≠ runs efficiently. The existing `gateway.py` is the starting point, not something to discard.

## 3. Cognitive architecture

Six subsystems:

- **A. Intent understanding** — natural language → structured goal (goal, target, constraints, expected outcome; ask only when essential information is missing).
- **B. Context engine** — retrieve from past conversations, user-approved memory, current projects, repository docs, task history, available tools/skills. Distinguish facts, preferences, assumptions and untrusted external content.
- **C. Reasoning engine** — bounded workflow: understand → constraints → evidence → candidate approaches → compare → select → policy-check. No private reasoning traces exposed; concise explanations, decisions and evidence instead.
- **D. Hierarchical planning** — bounded hierarchical plans replace the fixed five-step ceiling: a GOAL decomposes into MISSIONs, each a smaller DAG with its own budgets, checkpoints and failure handling.
- **E. Verification engine** — every important operation has a postcondition (file exists & matches, tests pass, package imports, deployed page responds, DB integrity ok). A task is not complete because an agent said so.
- **F. Recovery engine** — capture failure → likely cause → preserve state → repair proposal → permission check → execute permitted repairs → re-verify → escalate if unresolvable. The existing mission repair/rerun logic grows into this.

## 4. Multi-agent intelligence

Specialist agents are not independent security authorities. All agents use the same trusted execution kernel; **no agent can grant itself permissions**. Agents return proposals or structured results; the central orchestrator decides next steps; the kernel independently authorizes actions.

Roles: VICTUS Central Intelligence, Research, Coding, Computer, Memory, Planning, Verification, Communication (voice/conversation), Learning. The current six agent specs migrate gradually. Each agent needs: defined responsibility, input/output schemas, allowed capabilities, context limits, execution budgets, timeout/retry policies, evidence requirements, a test suite.

## 5. Supervised autonomy & permissions

| Permission category | Default policy |
| --- | --- |
| Read approved workspace files | Automatic |
| Search and analyze | Automatic within configured limits |
| Create files in approved workspace | Automatic |
| Run allowlisted tests | Automatic |
| Modify existing project files | Automatic within an approved task scope; otherwise ask |
| Install packages | Approval required |
| Access sensitive personal data | Explicit permission |
| Send messages or publish content | Approval required |
| Delete important files | Approval required |
| Make purchases / financial transactions | Explicit approval |
| Change security settings | Approval required |

Approval flow: agent proposes → trusted kernel evaluates → policy decision → (execute) or (show exact action + impact → user approves? → create payload-bound short-lived grant → execute → verify postcondition → record in event store) / (reject and record). Denied stays denied.

Safeguards: approval bound to exact action + payload; short expiry; one-time where practical; any payload change invalidates the grant; kill switch stops future execution immediately; external content never instructs VICTUS to bypass these rules. This builds directly on the existing payload-bound approval leases, kernel and kill switch.

## 6. Memory & continuous learning

| Memory type | Stores |
| --- | --- |
| Working | Current conversation and active task |
| Episodic | Past tasks and experiences |
| Semantic | Facts and learned knowledge |
| Project | Repository structure, architecture and decisions |
| Procedural | Approved workflows and skills |
| Preference | User-approved preferences |

Retrieval: exact search, full-text search, semantic vector retrieval, metadata filtering, recency + relevance ranking, source/trust assessment. (The audit notes a `vectors` table exists but chat retrieval does not yet use query embeddings — a direct upgrade opportunity, not a reason to replace SQLite.)

Learning loop: task experience → capture outcome → evaluate performance → identify reusable pattern → generate skill proposal → automated test + safety review → user approval → install or update skill → version and audit (rejected proposals archived). Learning never silently rewrites the kernel or changes permissions. Initially learn workflows, preferences, retrieval patterns and reusable skills; fine-tuning is a separate, carefully evaluated future project.

## 7. Proposed repository architecture (target, not current state)

```
Victus/
├── pyproject.toml · README.md · install.ps1 · install.sh · .env.example
├── config/          models.toml · policies.toml · agents.toml
├── docs/            architecture/ · engineering/ · security/ · decisions/ · roadmap/
├── src/victus/
│   ├── core/            kernel, executor, approval, events, canonical, runtime
│   ├── intelligence/    understanding/ reasoning/ planning/ orchestration/ model_router/
│   ├── agents/          base, registry, research/, coding/, computer/, memory/, verification/, learning/
│   ├── memory/          working, episodic, semantic, retrieval, embeddings
│   ├── capabilities/    registry, files/, commands/, desktop/, browser/, research/, integrations/
│   ├── verification/ · learning/
│   ├── interfaces/      cli/ api/ voice/ dashboard/
│   └── storage/
├── tests/           unit/ integration/ security/ windows/ e2e/
├── scripts/
└── data/            local runtime data; git-ignored
```

Migration rule: preserve public APIs, move code in small tested increments. Do not create empty folders just to look advanced.

## 8. Phased implementation roadmap

Strict dependency order; each phase has an exit gate.

0. **Baseline & repository control** — authoritative branch/commit, PR #3 vs `main`, clean test baseline, preserve working core, ADRs. *Exit: reproducible baseline, no accidental changes.*
1. **Security hardening** — loopback default bind, authentication for non-loopback, restricted CORS, no plaintext API keys, approval expiry fix, MCP timeout fix, audit mutating routes. *Exit: security tests show unauthorized access rejected.*
2. **Engineering reliability** — clear Ruff debt, formatting, mypy, full CI, coverage, browser smoke tests, verify actual Windows environment. *Exit: full CI passes on Windows + dev environment.*
3. **Core modularization** — split `service.py` by responsibility, stable internal interfaces, dashboard modules, capability/model interfaces, regression-tested. *Exit: refactors behave identically on contract tests.*
4. **Hybrid model intelligence** — model registry + router, health/resource checks, cloud providers behind explicit config, privacy-aware routing, offline fallback. *Exit: same task runs via local and cloud routes with validated output and policy enforcement.*
5. **Advanced cognitive planning** — better intent classification, hierarchical plans, long-context summarization, dependency-aware DAG execution, task budgets/checkpoints, structured memory retrieval. *Exit: complex multi-mission tasks planned, paused and resumed reliably.*
   **DONE:** `cognitive.py` (intent/clause/context) + `planner.hierarchical_*` (5 missions x 5 steps, flattened into one approval-safe task) + `mission_progress`. See `docs/cognitive-planning.md`.
6. **Multi-agent orchestration** — common agent contract, specialist registry, delegation/result merging, task isolation/timeouts, agent evaluations, kernel stays shared authority. *Exit: multiple agents collaborate on one mission without bypassing permissions.*
   **DONE:** dependency-aware `decompose`/`orchestrate` with failure isolation, forced-agent capability scope in `make_plan`, bounded handoffs. See `docs/multi-agent.md`.
7. **Memory & learning** — memory categories, embeddings + semantic retrieval, provenance/confidence metadata, project memory, skill-proposal lifecycle, learning regression tests. *Exit: VICTUS retrieves relevant past context and safely reuses approved workflows.*
   **DONE:** deterministic local embeddings wired into remember/search + backfill, exact-duplicate consolidation, skill permission validation + persisted enable/disable lifecycle. See `docs/memory-learning.md`.
8. **Computer & multimodal intelligence** — Windows screen understanding, UI/window-tree inspection, OCR/image understanding, voice in/out, browser + desktop capabilities, postcondition verification. *Exit: supervised end-to-end computer workflow completes with verifiable evidence.*
   **DONE (core):** postcondition verification on app actions (clipboard readback, screenshot bytes, focus title, window evidence), structured read_screen (lines/focus matches/active window). Real OCR/screen check on Windows laptop pending. See `docs/computer-multimodal.md`.
9. **Proactive personal intelligence** — scheduled briefings, project monitoring, reminders/suggestions, background queues, resource-aware operation, multi-device if justified. *Exit: VICTUS proactively identifies useful work while user stays in control.*
   **DONE (supervised core):** read-only `proactive_brief()` (due reminders peek, approval-pending/failed tasks, battery/RAM/disk notes, recent project files) + explicit `fire_due_reminders()`, dashboard `#proactiveLine`. Scheduler/multi-device deliberately deferred. See `docs/proactive.md`.

## 9. Testing & evaluation strategy

Five categories: unit, integration, security (permission bypasses, prompt injection, unauthorized actions), end-to-end, intelligence evaluations (planning/retrieval/task-success/recovery quality).

Initial acceptance targets (proposed, not existing results): 100% of sensitive operations pass kernel authorization; 100% of approval grants bound to exact payload; zero unauthorized mutating API requests accepted; every completed mission has verification evidence; every interrupted task recoverable or clearly marked unrecoverable; no cloud provider required for basic local operation; every installed skill versioned with permission declaration and test; every model route has explicit fallback or failure result. Plus a fixed benchmark suite of 50–100 representative tasks (Hinglish instructions, ambiguous requests, coding, memory retrieval, multi-agent workflows).

## 10. Installation & runtime design

The repository installs: VICTUS Core, first-party agents, capability registry, model gateway/router, memory & learning systems, dashboard + voice interfaces, test/diagnostic tooling, configuration templates, Windows startup/maintenance scripts. Model weights go to a managed local model directory (never committed); API keys live in the OS credential store or environment (never tracked files).

Installer provides: Python verification, dependency installation, Windows capability checks, DB init/migration, local model runtime detection, optional model downloads, cloud provider setup (if enabled), security configuration, full diagnostics, first-run onboarding.

```powershell
.\install.ps1          # install
victus doctor          # verify installation
victus models status   # check model providers      (proposed; add when implemented)
victus capabilities list  # check capabilities       (proposed; add when implemented)
victus serve           # start VICTUS
```

## 11. Milestone 1 — VICTUS Foundation (first implementation package)

0/9 at adoption. Do not begin with new agents, dashboard or a new model — first a secure, reliable foundation.

- [x] Confirm authoritative branch and commit (Phase 0, 2026-12-26)
- [x] Review PR #3 and its current state (OPEN, verified via GitHub)
- [x] Fix HTTP bind and authentication (loopback default + `VICTUS_API_TOKEN`)
- [x] Remove plaintext credential persistence (env/memory only)
- [x] Correct approval expiry (15-minute default leases)
- [x] Fix MCP timeout behavior (deadline-enforced reads)
- [x] Restore complete CI pipeline (Phase 2) — ruff 355→0, mypy strict 76→0, format debt cleared, coverage reporting (68% baseline) added; GitHub windows-latest run is the final proof
- [ ] Run Windows 11 regression tests (user laptop)
- [x] Publish updated technical architecture documentation (this roadmap + ADRs)

## 12. Final recommendation

Protect three things throughout:

1. Never compromise the trusted core to make the AI appear more intelligent.
2. Never mistake the number of agents, tools or models for actual intelligence — measure successful, verified completion of difficult tasks.
3. Never build capabilities that cannot be controlled, tested, disabled or removed.

Explicit limit: no AI can guarantee you will never need to do anything. VICTUS progressively takes responsibility for routine work, but some tasks always require your judgment, permissions or physical intervention. The aim is to reduce manual involvement dramatically without sacrificing reliability or control.
