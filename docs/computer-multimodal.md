# Computer & Multimodal (Phase 8)

## Postcondition verification — `app_control.perform_action`

Pehle: action chal gaya aur tool ne "ok" bola = step complete, chahe asal
me kuch hua ho ya nahi. Ab `perform_action` dispatch ke baad asar verify
karta hai aur result me `postcondition` lagata hai:

```json
{"checked": true, "passed": true, "evidence": "active window: Notes - Notepad"}
```

Policy — sirf **strong contrary evidence** par fail:

| Action | Probe | Fail kab |
|---|---|---|
| `clipboard_write` | clipboard readback | text match na ho |
| `screenshot` | file exists + size > 0 | file missing/empty |
| `focus_window` | foreground window title | title me expected substring nahi |
| `open_app` | window list (pehle/baad) | kabhi fail nahi — match/new-window = pass, warna `passed: null` (background launch possible) |
| `open_url` | browser window titles | kabhi fail nahi — launch slow ho sakta hai |

Probe unavailable (headless Linux, wmctrl/xclip absent) ho to
`{checked: false, passed: null}` — unknown kabhi jhootha fail nahi banta.
Strong fail par result `ok: false` + `postcondition_failed: true` ho jata
hai, isliye executor step ko `failed` mark karta hai evidence ke saath.

Evidence me **kabhi user content nahi** jata: clipboard par sirf char
lengths, screenshot par bytes, windows par titles.

## Screen understanding — `read_screen`

Screenshot + OCR (tesseract agar ho) + window list ke saath ab:

- `screen_lines`: saaf OCR lines (max 60)
- `active_window`: foreground window title (Windows probe)
- `focus` arg: `read_screen(focus="Save")` → `focus_matches` me sirf
  matching lines — "screen par Save button dhundho" jaisi queries ke liye

Siddhant wahi hain: screen sirf approval ke baad padhi jati hai
(`app.action` gate), headless machine par graceful `supported: false`,
kabhi jhootha data nahi.

## Honest limits

- OCR ke liye tesseract chahiye; bina uske sirf window titles milte hain.
  Sandbox me OCR/`supported` real nahi verify ho sakta — Windows laptop
  par asal check pending hai.
- Voice: Victus ke paas voice **text** pipeline hai (clean/edit/route,
  history) — built-in speech-to-text/engine is phase me nahi joda gaya;
  dictation text Victus tak aata hai, audio store nahi hota.
- Browser automation `open_url` + window-evidence tak seemit hai; page ke
  andar click/type browser-specific tree-walk nahi hai (desktop actions
  hi gate hain).
- `type_text`/hotkey/click jaise actions ke postconditions weak-evidence
  hone ki wajah se verify nahi hote — claim waisa ka waisa rehta hai.
