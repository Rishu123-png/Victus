# Multi-Agent Orchestration (Phase 6)

Boss `orchestrate()` goal ko subtasks me todta hai (`decompose`, max 3 rule
path / LLM) aur har subtask ek specialist agent ko deta hai. Kernel sabke
liye ek hi authority hai — agents sirf scope + planning hint dete hain,
permission nahi (ADR-0001).

## Dependencies aur failure isolation

Har subtask ke paas `depends_on` hai (0-based indices internally, API me
1-based `n1`, `n2`...). Rule fallback me chain banti hai:
research → build → run tests. LLM decomposition bhi `depends_on` de sakta
hai; missing ho to sequential chain default hai.

Execution dependency-aware hai: subtask tabhi chalta hai jab uski saari
dependencies `completed` hon. Failure/approval-block par **sirf dependents
skip** hote hain (`status="skipped"`), independent subtasks phir bhi chalte
hain. Pehle ek failure poori orchestration rok deta tha.

## Forced agent + capability scope

`make_plan(instruction, agent_name=..., extra_context=...)`: orchestrate
assigned agent ko **force** karta hai — pehle `make_plan` instruction
keywords se dobara route karta tha, isiliye decompose ka assignment aksar
kho jata tha. Forced agent par self-brain override bhi nahi lagta.
Planner ko usi agent ki capability set milti hai, isiliye agent apne scope
ke bahar steps plan hi nahi kar sakta (e.g. voice agent `command.run`
kabhi plan nahi karega).

## Handoffs

Dependency complete hone par uska last result detail (max 240 chars)
agale subtask ke planner context me `[handoff n1 (research): ...]` note
ke roop me jata hai. Handoff sirf context hai — execution authority nahi;
kernel approval har step par waisi hi lagti hai.

## Graph

Result `graph` me nodes (`n1..nN`, agent/task/status/depends_on) aur edges
dependency se bante hain. `next_actions` skipped subtasks ke liye bhi
bata hai ki pehle kaunsi dependency poori karni hai.

## Limits

- Execution abhi sequential hai (dependencies respect karke); parallel
  lanes kernel/thread-safety design ke baad aayengi.
- Handoff sirf last detail string hai, structured data-flow nahi.
- Subtask count bound orchestration limit (default 3, max 4) hai.
