# Cognitive Planning (Phase 5)

Victus ki "soch" teen hisso me bandi hai — sab deterministic pehle, model
optional. Kernel permission hamesha alag rehti hai (ADR-0001).

## 1. Intent understanding — `src/victus/cognitive.py`

`understand(instruction) -> Intent`: goal, target (file/URL), constraints
(no-delete, only-scope, verify, preserve-existing, no-approval-bypass —
sab advisory tags; kernel policy inhe override nahi karti), expected
outcome, complexity (simple/standard/complex), privacy (normal/sensitive),
missing_info (jaise "recipient missing"), clause_count, agent_hint.
Har plan ke saath intent save hota hai (`plan.proposed` payload + `/plan`
response) taaki baad me audit ho sake ki samajh kya bani thi.

## 2. Hierarchical plans — `planner.hierarchical_plan`

Complex multi-clause instruction ("pehle X, phir Y, last me Z") missions me
banti hai: har clause = ek mission = ≤5 steps ka validated DAG.
Bounds: **max 5 missions · max 5 steps/mission · max 25 total steps**.
Missions sequential hain — agle mission ka pehla step pichhle ke last step
par depend karta hai. Flattened steps **ek hi task** me execute hote hain,
isliye approval pause/resume, kernel gating aur event-fold recovery flat
plans jaise hi kaam karte hain. Mission grouping step-id prefix
(`m1.s1`, `m2.s1`) + task payload `missions` metadata se milti hai;
`mission()` result me `mission_progress` per-mission status deta hai
(completed/active/pending/failed + completed_steps).

Trigger: `intent.complexity == "complex"` (≥3 clauses, ya lambi
instruction, ya 2 clauses + zyada verbs). Hierarchical validation fail ho
to flat plan par graceful fallback — kabhi crash nahi.

## 3. Structured context — `cognitive.build_context`

Purana blind 2000-char truncation gaya. Ab priority-ordered assembly:
profile → self-brain suggestion → learned hints → memories ranked by
query-overlap + recency. Budget exceed ho to kam-relevant purani yaadein
omit hoti hain aur note lagta hai (`(+N purani yaadein ... omit)`).

## Honest limits

- Intent extraction keywords/patterns par hai — ambiguous instructions par
  galat bhi ho sakta hai; isiliye intent sirf metadata + trigger hai,
  execution authority nahi.
- Clause splitting sequence markers par hai; bina marker wale complex
  goals abhi bhi flat plan (≤5 steps) ya LLM decompose se bante hain.
- Per-mission budgets planning bounds hain; runtime token metering
  gateway budgets se hoti hai (alag system).
