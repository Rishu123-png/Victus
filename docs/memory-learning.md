# Memory, Embeddings & Skills Lifecycle (Phase 7)

## Local embeddings — `src/victus/embeddings.py`

Deterministic, stdlib-only feature-hashed TF vectors (384-dim, word +
char n-grams, L2-normalized). Ye neural embedding **nahi** hai — lexical-
semantic sketch hai jo offline, bina koi model download kiye chalta hai
(user ki "koi model install na karna pade" requirement). Md5 buckets
process-salted `hash()` se bachte hain, isliye stored vectors hamesha
comparable rehte hain.

Wiring:

- `remember()` har observation ke saath vector store karta hai
  (`vectors` table pehle dormant thi — ab populated hai).
- `recent_memory(query)` `Memory.search` ko `query_vec` bhejta hai —
  hybrid BM25 + cosine fusion ab asal me chalti hai.
- `victus memory backfill` / `POST /memory/backfill`: purane vector-less
  rows embed karta hai. Idempotent hai.

Cosine-only hits ka `source` bhi ab sahi aata hai (pehle khaali tha).

## Consolidation — `Memory.consolidate()`

Exact-duplicate observations (normalized text) hata deta hai, newest
rakhta hai; FTS index aur vectors bhi saaf hote hain. Facts kabhi delete
nahi hote — supersedes/withdrawn audit trail hai. Near-duplicates merge
nahi kiye jate: hashed similarity "read a.txt" / "read b.txt" jaisi alag
notes uda degi, isliye exact-only safe policy hai.
`victus memory consolidate` / `POST /memory/consolidate`.

## Skills lifecycle — `src/victus/skills.py`

- **Permission validation**: har skill/plugin declaration
  `validate_capabilities()` se guzarti hai — sirf kernel-registered
  capabilities (planner ka 18-cap set) rehti hain, unknown strings
  declaration time par drop. Plugin skill `evil.cap` declare kare to
  silently gayab; `skill_report()` me `unknown_capabilities` dikhta hai.
- **Enable/disable**: `set_skill_enabled(name, enabled)`; disabled skills
  `detect_skills()` se bahar. Service isey brain store me persist karta
  hai (`disabled_skills`), naye service instance par wapas apply hota hai.
  API: `GET /skills`, `POST /skills/enabled {name, enabled}`.
- Built-in 10 skills ke saare declared capabilities valid hain — test
  isey lock karta hai taaki registry rot pakda jaye.

## Learning guardrails

Self-brain/learned context sirf advisory hai: planner ki allowed-capability
set agent registry se aati hai, context se nahi. Phase 6 ka forced-agent
test isey lock karta hai (voice agent kabhi `command.run` plan nahi
karta, chahe context kuch bhi kahe).

## Limits

- Embeddings lexical hain; synonyms ("car" ≈ "vehicle") nahi pakadte.
  Real neural embeddings baad me `embed()` ke peeche swap ho sakte hain —
  vectors table `dim` column ke saath ready hai, backfill se re-embed.
- Consolidation exact-duplicates tak seemit hai (safe by design).
- Plugin loading abhi bhi Python exec hai (`VICTUS_ENABLE_PLUGINS=1`
  opt-in, trusted dirs only) — validation capabilities ko bound karti
  hai, code execution risk ko nahi.
