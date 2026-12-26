# Voice Dictation Agent (`voice`)

Victus now has a **Voice Dictation Agent** — the `voice` agent type in the
army (`src/victus/agents.py`), powered by `src/victus/voice.py`.

The feature set is inspired by [Notype](https://github.com/nishant-Tiwari24/notype)
(MIT) — *hold to talk, get clean text* — re-implemented in Victus' own
Python/agent architecture. No native app code is copied or run, and there is
**no dictation server and no Groq default**: cleanup works fully offline and
deterministically, and only uses a model if *you* enable a brain in Victus
(local-first, e.g. Ollama).

## What it does

| Notype idea | Victus voice agent |
|---|---|
| Hold/toggle to talk, text lands in the app you're in | Dashboard mic button: browser speech → `POST /voice/clean` → cleaned text in the chat box |
| Cleanup: filler out, punctuation in, names spelled right | `voice.clean` — removes `um/uh/you know/like…`, false starts, self-corrections (`no wait…`, `scratch that…`, Hindi `nahi nahi…`), capitalizes, punctuates, formats spoken lists (`one… two… three…` → numbered list) |
| Custom vocabulary | `voice_config.json` (beside the DB, git-ignored): words Victus should always spell right, e.g. `Victus`, `meeting`. Close misspellings are corrected; context words can act as hints |
| Preserve exact wording | `preserve_exact` mode — returns the transcript word-for-word |
| Edit Mode: select text, say *"make this shorter"* | `voice.edit` — shorter / longer / bullets / formal / friendlier / heading / summary / clean, from a spoken instruction |
| Voice routing & submit | `voice.route` — trailing `…press enter` becomes a submit; `google <query>` becomes a search; `type this in whatsapp: …` / `type … in whatsapp` / `…then type this in slack` become app routes (actual typing still goes through approval-gated app control) |
| Voice macros | Exact spoken phrase → replacement text, configured as `command => replacement` lines |
| Local run log (bounded, clearable) | Last 500 cleaned dictations in `voice_history.json` — **no audio is ever stored**; `POST /voice/history/clear` wipes it |

Spoken forms are also understood: `wren at example dot com` → `wren@example.com`,
`twenty five percent` → `25%`, `user underscore id` → `user_id`,
`dash dash fix` → `--fix`, `new line` / `new paragraph` → real breaks.

## Privacy

- No audio is recorded by the backend or stored anywhere. The dashboard uses
  the browser's own speech recognition; only the resulting text reaches Victus.
- Text leaves the machine **only** if you enabled a remote brain provider in
  Brain Setup. With the brain off (default), cleanup is 100% local.
- Transcripts are untrusted input: cleanup returns text, routing returns a
  *description* of the destination. Sending/typing still requires the normal
  approval flow, and WhatsApp remains draft-only (never auto-sent).
- History is a local JSON file capped at 500 entries and can be cleared.

## Use it

**Dashboard:** tap the mic, speak — the cleaned text appears in the chat box.

**Chat:**
- `dictate: um so hello vicuts team meeting at five` → cleaned text back
- `make this formal: yeah i can't send it today thanks` → rewritten text

**Plans (agent army):**
- `dictate <raw transcript>` → `voice.clean` step, voice agent
- `make this shorter:: <text>` → `voice.edit` step
- `voice route type meeting at five in whatsapp` → `voice.route` step

**API:**
- `POST /voice/clean` `{text, vocabulary?, preserve_exact?, context?}`
- `POST /voice/edit` `{text, instruction, vocabulary?}`
- `POST /voice/route` `{text}` — macro / google_search / app_route / dictate
- `POST /voice/dictate` `{text}` — the full pipeline: macro → route → cleanup
- `GET /voice`, `GET|POST /voice/config` — vocabulary, `preserve_exact`, macros
- `GET /voice/history`, `POST /voice/history/clear`

**Config** (`data/voice_config.json`, auto-created):

```json
{
  "vocabulary": ["Victus", "meeting"],
  "preserve_exact": false,
  "macros": "open dashboard => https://example.com/dashboard"
}
```

## Tests

`tests/test_voice.py` covers cleanup, vocabulary, self-corrections (English +
Hinglish), spoken forms, list formatting, edit mode, routing, macros, agent
routing, and the service layer — all deterministic, no live provider needed.

## Attribution

Feature inspiration: [Notype](https://github.com/nishant-Tiwari24/notype) by
Nishant Tiwari (MIT), itself started as a fork of
[FreeFlow](https://github.com/zachlatta/freeflow). This implementation is
original code written for Victus' agent/capability model.
