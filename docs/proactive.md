# Proactive Personal Intelligence (Phase 9)

Roadmap ka aakhri phase. Siddhant: **Victus notice karta hai, user decide
karta hai.** Poora phase read-only signals + advisory suggestions hai —
brief kabhi kuch execute, approve, delete ya fire nahi karta.

## `proactive_brief()` — `GET /proactive`

Signals jo ikatthe hote hain:

1. **Due reminders** — `list_pending()` me se `due_ts <= now` wale
   (peek only; fired mark karna alag explicit kaam hai, neeche dekho).
2. **Approval-pending / failed tasks** — `list_tasks()` fold se; pending
   approvals user-control ke sabse urgent signals hain.
3. **Resource notes** — battery < 20% (unplugged), RAM > 90%, disk free
   < 10% par advisory suggestion. Auto-cleanup ya auto-action **nahi**;
   disk par Victus sirf report karta hai (purani policy).
4. **Project activity (lite)** — workspace me haal me badli top-5 files
   (`data/`, `.git`, venvs skip). Full file-watching daemon is phase me
   nahi hai.

Output shape: `{ok, generated_at, signals{...}, suggestions[{kind, text, hint}]}`.
Dashboard me `#proactiveLine` iska one-line summary dikhata hai
(reminder-due count · approval-pending count · pehla suggestion).

## `fire_due_reminders()` — `POST /reminders/fire`

Ekmatra mutating proactive endpoint, par ye bhi user-triggered hai:
due reminders ko `fired` mark karke announce-list deta hai. Brief khud
kabhi fire nahi karta — peek aur fire alag-alag hain taaki "Victus ne
meri marzi ke bina kuch mark kar diya" jaisi surprise na ho.

## Scheduled briefings?

Server me koi scheduler loop nahi joda gaya (daemon = naya surface,
naye failure modes). `morning_brief()` (date/reminders/PC/headlines)
pehle se on-demand hai; dashboard load par `/proactive` refresh hota
hai. Time-based auto-briefing (subah 8 baje khud bolna) intentionally
deferred hai — pehle laptop par real usage dekhna sahi rahega.

## Multi-device

Nahi. Ek machine, ek user, loopback-first model hi roadmap ke security
constraints ke saath consistent hai. Remote access token-gated HTTP se
maujood hai, par device-sync deliberately out of scope hai.

## Tests

`tests/test_phase9.py`: due-reminder peek (fired nahi hota), explicit
fire, awaiting-approval detection asal plan flow se, recent-files
(data/ excluded) aur suggestion shape lock.
