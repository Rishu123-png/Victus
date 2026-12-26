# Victus Jarvis Master Plan

> Vision: build Victus into a local-first personal AI "Jarvis" that runs on the user's laptop, understands natural language, orchestrates an army of agents, can self-code safely, and can operate real laptop workflows (apps, browser, GitHub, messaging) with permission and audit.

## 0. Why "Jarvis" (research benchmark)

From Marvel/Iron Man canon (research summary):

- **J.A.R.V.I.S. = Just A Rather Very Intelligent System** — Tony Stark's natural-language AI assistant.
- **System operator:** runs and takes care of internal systems (Stark home/buildings, workshop, devices, suit systems).
- **Builder partner:** helps design/build/test (fabrication, simulations, diagnostics, holographic workflows).
- **Embedded copilot:** real-time HUD, sensor analysis, tactical advice, life support/suit status.
- **Autonomous execution:** can pilot suits/actions autonomously when needed.
- **Army control (Iron Legion / House Party Protocol):** controls many suits/drones simultaneously as one coordinated intelligence.
- **Security & resilience:** monitors threats, protects systems (e.g., blocks Ultron from nuclear codes), survives by distributing state.
- **Evolves:** replaced/extended by FRIDAY/Vision patterns; continuity of memory/capability.

**Translation for Victus:** not a movie prop, but a real local control plane that can *understand -> plan -> delegate -> execute -> verify -> report*, with human approval for risky actions.

## 1. Product goal (user vision)

Victus should feel like:

- "Mera personal Jarvis" on my laptop.
- Can **discuss problems** and **solve them** (not just run commands).
- Can **control an army of agents** (coding/research/app/browser/system/media).
- Can **self-code/edit/save** its own code and user projects.
- Can use laptop context: files, terminal, browser, GitHub, WhatsApp/messages, etc.
- Can open/use apps that are already available on the laptop and act there directly (with permission).
- Always available / always-on local service + fast UI.

## 2. Current baseline (already in repo)

Victus already has a strong trusted-core base (branch merged to main before this plan):

- **Core safety/runtime:** event store, canonicalization, approval leases, task DAG/guards, executor, kill switch, doctor.
- **Local-first brain config:** OpenAI-compatible/Ollama planner config (`config/models.toml`), env overrides, no Groq required.
- **Tools/capabilities:** workspace list/read/search/write/patch, controlled command runner, web research/fetch (sandbox-allowed hosts), memory/profile.
- **Planning/execution:** structured planner, run/auto-run, repair/rerun, patch proposal, self-heal, boss orchestration.
- **Agent layer:** boss/coding/research/media routing.
- **Interfaces:** CLI + local API server + dashboard (mission control/HUD), chat, voice input + TTS, status, PWA manifest/service worker.
- **Ops helpers:** Windows start/watchdog/task scripts.

This is the **Victus Core / Control Plane**. Jarvis-level features must plug into this, not bypass it.

## 3. North-star architecture ("Victus Jarvis")

```text
User (voice/chat/UI)
        |
   Victus Jarvis (Boss)
   - intent understanding
   - mission planning
   - approval/safety policy
   - memory/profile
        |
   Orchestrator / Mission Engine
   - decomposes goals
   - assigns to agents
   - tracks state/artifacts
   - retries/repairs (bounded)
        |
  ------------------- Agent Army -------------------
  | coding | research | browser | app | system | media | comms |
  |        |          |         |     |        |       |       |
  tools    web/API    DOM/UI   OS   shell/fs  render  WhatsApp/
  git      fetch      actions  apps tests     export  email/etc
        |
   Trusted Core (kernel + approvals + event log + kill switch)
        |
   Laptop resources (files, apps, browser, git, network, devices)
```

### Core rule
**LLM suggests; trusted core decides and enforces.** 
No raw model shell. Every risky action is structured, logged, and approval-gated.

## 4. Capability map (Jarvis -> Victus)

| Jarvis capability | Victus target | Status |
|---|---|---|
| Natural language assistant | Chat + voice + mission command bar | **Started** |
| Runs systems | Local service + runtime + doctor/status | **Started** |
| Build/test partner | Planner + command.run + pytest + repair | **Started** |
| Self-code/edit | workspace read/search/patch/write + self-heal | **Started** |
| Army control (Iron Legion) | Boss decomposition + multi-agent orchestration | **Started (basic)** |
| Opens/uses laptop apps | Desktop/app automation agent (Windows UIA) | Planned |
| GitHub workflow | local git + `gh` + browser fallback | Partial (git/gh available) |
| WhatsApp/messages | WhatsApp Desktop/Web automation bridge | Planned |
| Autonomous but safe | bounded missions + approvals + kill switch + audit | **Started** |
| Always online | watchdog/service + tray/startup + health checks | **Started (scripts)** |
| Memory/personality/context | memory + profile + mission history | **Started** |
| Holographic feel | mission-control HUD + live status/voice | **Started (v1)** |

## 5. The "Iron Legion" model (agent army)

### Boss (Jarvis)
- Receives user goal.
- Understands intent/context.
- Chooses strategy: answer / plan / mission / orchestrate.
- Delegates to specialists.
- Verifies outcomes and reports.

### Specialist agents (v1 -> v2)
1. **Coding Agent** — read/search/patch code, run tests, fix bugs, refactor.
2. **Research Agent** — web/local docs search, summarize, cite sources.
3. **System Agent** — files, processes, local scripts, package/tool checks.
4. **Browser Agent** — open pages, read UI, fill forms, extract info (Playwright/CDP).
5. **App Agent (Windows)** — open/focus/click/type in desktop apps via UI Automation.
6. **Comms Agent** — WhatsApp/Telegram/email/message drafts & send (approval-gated).
7. **GitHub Agent** — issues/PRs/checks/reviews/releases via `gh`/git/browser.
8. **Media Agent** — screenshots, images, video/render/export tasks.
9. **Memory Agent** — stores preferences, decisions, project facts, lessons.

### Orchestration rules
- Max parallel agents: configurable (default 1-3 local, safe).
- Each subtask has: goal, tool budget, timeout, risk level, approval policy.
- Shared blackboard: task state + artifacts + logs.
- Boss can re-plan on failure (bounded retries).
- No uncontrolled background loops; every mission has stop condition.

## 6. Self-coding system (Jarvis builds)

### Goal
Victus can improve code/projects on the laptop end-to-end:

`understand issue -> locate code -> propose patch -> get approval (if risky) -> apply -> run tests -> report`

### Self-coding pipeline
1. **Intent & scope**: what to change, acceptance criteria.
2. **Context gather**: read files, search symbols/errors, inspect failing tests.
3. **Plan**: structured steps (capabilities + inputs).
4. **Patch proposal**: exact diff/old-new (LLM-assisted when enabled).
5. **Approval gate**: required for patch/command/write/irreversible actions.
6. **Apply & verify**: run tests/lint/build.
7. **Repair loop**: if fail, diagnose -> new proposal (bounded attempts).
8. **Report**: what changed, tests, risks, next actions.

### Safety limits (must-have)
- No destructive shell commands by default.
- No secret exfiltration.
- No silent push/merge/publish without explicit user instruction/approval policy.
- Patch must be reviewable (diff shown).
- Bounded retries (no infinite self-edit loop).
- Kill switch always wins.

## 7. Laptop control & app integration (real "my laptop me hai")

### 7.1 Local system control
- Open apps, focus windows, read window titles, type/click (Windows UI Automation / pywinauto style bridge).
- File explorer actions (open folder/file).
- Process/service health checks.
- Clipboard (with user permission).

### 7.2 Browser control
- Playwright/CDP session for browser tasks.
- Use existing logged-in profile only when explicitly configured.
- Read page, extract data, fill forms, draft/post only with approval.

### 7.3 GitHub
- Primary: local `git` + `gh` CLI (already supported).
- Secondary: browser automation for UI-only tasks.
- Capabilities: clone/pull/branch/commit/push/PR/issues/checks/review comments.
- Rule: no merge/push to wrong branch; PR actions explicit.

### 7.4 WhatsApp / messaging
- Preferred safe mode: **draft message + user approval + send**.
- WhatsApp Desktop automation (UIA) or WhatsApp Web automation (Playwright).
- Read recent chats/messages only when user asks and permission is granted.
- Never auto-send unsolicited messages.
- Store minimal logs; redact sensitive content.

### 7.5 "Open already and work there"
Victus should detect active windows/apps and attach to current context:
- "VS Code open hai" -> locate window/project, edit/save/run.
- "Browser me GitHub open hai" -> attach to tab/session and operate.
- "WhatsApp open hai" -> read/draft/respond in that context.

## 8. Voice + Jarvis interaction mode

- Wake word / push-to-talk / mic button.
- Speech-to-text (local preferred: Whisper.cpp / Windows speech; fallback browser STT).
- TTS replies (local voice preferred; browser TTS fallback already present).
- "Mission mode" responses: short status + next action.
- Confirmation prompts for risky actions ("Approve send message?", "Approve patch?").

## 9. Memory & personality

- **Working memory:** current mission, active files, last errors.
- **Project memory:** repo profile, test commands, conventions.
- **User memory:** preferences, approvals style, common workflows.
- **Episodic memory:** what worked/failed before.
- **Personality layer:** calm, precise, Jarvis-like assistant (helpful, not theatrical overclaiming).

## 10. Security / trust model (non-negotiable)

- Local-first by default. No public control plane.
- Least privilege per agent/capability.
- Structured tool calls only (no raw shell from model).
- Approval leases for risky/external actions (already in core).
- Full audit trail (event log) + replayable task history.
- Kill switch + pause/resume.
- Secret handling: env/keychain/OS vault; never log secrets.
- Prompt-injection defense: external content is untrusted data.
- "Observe-only" mode for sensitive apps (WhatsApp/banking/email).

## 11. Phased roadmap

### Phase A — Jarvis Core (DONE / FOUNDATION)
- Trusted kernel, planner, tools, dashboard, memory, approvals, local API.
- Self-heal + basic orchestration.
- PWA/voice basics + startup scripts.

### Phase B — Real Local Brain (NEXT)
- One-click Ollama/local-model setup & health check in dashboard.
- Model routing: small fast model for chat, stronger model for coding/repair.
- Better structured outputs + tool-calling reliability tests.
- Mission reports with evidence (logs, diffs, test results).

### Phase C — Self-Coding Autopilot (SAFE)
- `fix mission` end-to-end: reproduce -> diagnose -> patch proposal -> approve -> apply -> rerun -> summarize.
- Multi-file patch proposals with diff preview.
- Git-aware workflow: branch/status/diff/commit suggestion (no silent push).
- "Code in current project" mode for user-selected folder.

### Phase D — Iron Legion Orchestrator
- Real task graph orchestrator (parallel where safe).
- Agent workers with isolated budgets/timeouts.
- Boss dashboard: army view (agent status, current task, blockers).
- Retry/reassign/fallback strategies.

### Phase E — Laptop App Control
- Windows desktop automation agent (UIA/pywinauto bridge).
- App registry: VS Code, browser, terminal, WhatsApp, Explorer.
- "Attach to open app" capability.
- Screen/context capture for grounding (with permission).

### Phase F — Comms + GitHub + Web Actions
- WhatsApp draft/read/send flow (approval-gated).
- GitHub issue/PR/review workflows.
- Browser agent for authenticated workflows already open.
- Notification center ("what needs your approval").

### Phase G — Always-On Jarvis
- Windows service / Task Scheduler / tray app.
- Boot/startup health watchdog.
- Local-only remote access option via tailnet/VPN.
- Backup/restore of memory/profile/logs.

## 12. Immediate next build order (practical)

1. **Phase B1:** Local brain setup panel (Ollama detect, model select, test chat/structured plan).
2. **Phase C1:** Guided self-heal loop in UI (approve patch -> apply -> rerun tests automatically).
3. **Phase D1:** Mission graph view + real multi-agent queue (bounded).
4. **Phase E1:** Windows app-control bridge MVP (open/focus/type/click) with audit + approvals.
5. **Phase F1:** WhatsApp Desktop draft/send MVP (approval required before send).
6. **Phase F2:** GitHub/browser attach workflows.

## 13. Definition of "Jarvis level" for Victus (realistic)

Victus is "Jarvis-level" for this project when it can reliably:

- take a voice/text goal,
- break it into tasks,
- delegate to agents,
- operate local tools/apps safely,
- edit code and verify fixes,
- report clearly,
- and ask for approval only where risk requires it.

Not magic. Not uncontrolled autonomy. A **trusted local AI operator**.

## 14. First mission examples (target)

- "Victus, is repo me failing tests fix karo." 
- "Victus, GitHub pe latest issue read karo aur fix plan banao."
- "Victus, WhatsApp me Rishu ko draft reply banao (send mat karna)."
- "Victus, browser me open PR review karo aur summary do."
- "Victus, ye project build karo, test chalao, aur mujhe report do."
