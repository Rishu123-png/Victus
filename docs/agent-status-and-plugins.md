# Agent Status, Brain Install aur Plugin Skills

## Har agent ka asal status (live `/agents/status`)

| Agent | Status | Kya chalta hai | Kya baki hai |
|---|---|---|---|
| **boss** | Working | Intent, routing, approvals, chat, multi-task queue | Brain LLM (Ollama) mile tab planning/smart chat aur behtar; bina model rule-based local mode |
| **coding** | Working | Workspace read/write/patch/search, allowlisted commands, tests run | LLM brain par iterative debug loop aur strong hoga |
| **research** | Working | DDG-first web search, fetch + summarise | Network chahiye; LLM summarise brain par better |
| **voice** | Working | Offline clean/edit/route, vocabulary, macros (Notype-style) | LLM polish brain ON hone par; browser wake-word abhi nahi |
| **app** | Partial (Windows pe full) | PC care (`system.info`), reminders, open/focus/type/hotkey/screenshot (approval-gated), WhatsApp draft-only | `app.action` sirf **Windows laptop** par — Linux par unsupported |
| **media** | Partial | Research + content draft | `media.render` / `social.publish` abhi **stub** hain (plan banta hai, asal render/post nahi hota) |

Live check: `GET /agents/status` har agent ke `status`, `notes` (kya working) aur
`pending` (kya baki) calls deta hai.

## Brain install — isme dikh kyun nahi raha tha?

Victus ka **brain software installed hai** (gateway + planner + config; dashboard
Brain settings me endpoint/model set hota hai). Lekin **LLM model server**
(Ollama + pulled model jaise `qwen3:8b`) har machine par alag se install hota hai.
Jis machine par Ollama nahi hai, wahan `/brain/test` connection-refused deta hai
aur Victus safe rule-based local mode me chalta hai — yahi wajah thi.

Laptop par Brain ON karne ke liye:

Sabse asaan: Windows par `install.ps1` / Linux-macOS par `./install.sh` chalao — Victus + Ollama + model + brain config sab ek command me. Ya `victus brain-setup` se sirf brain setup karo. Manual steps:

1. [ollama.com](https://ollama.com) se Ollama install karo (Windows/macOS/Linux).
2. Model pull karo: `ollama pull qwen3:8b` (ya apna pasandeeda chhota model).
3. Victus dashboard → Brain settings: Base URL `http://127.0.0.1:11434/v1`,
   Model `qwen3:8b`, Provider `ollama` → **Save** → **Test**.
4. Ya seedha check karo: `GET /brain/detect` batayega reachable hai ya nahi,
   kaun se models installed hain, aur exact agla step kya hai.
   Dashboard ka orb-sub bhi ab jhooth nahi bolega — asli detect result dikhayega.

## Famous repos se kya liya (native implementation)

Poori external repos Victus ke andar wholesale copy **nahi** ki gayi (size,
security, license aur Victus ki stdlib-first architecture ki wajah se). Unke
sabse strong features Victus style me native banaye gaye hain:

| Repo (GitHub) | Unka strong feature | Victus me status |
|---|---|---|
| [codeWithNitish01/OpenUltron](https://github.com/codeWithNitish01/OpenUltron) (Apache-2.0) | PC care / system status, reminders+timers, instant commands (no AI), "asks before risky", Pilot PC control | ✅ `system.info`, `reminder.*`, chat instant commands, Pilot-lite `app.action` (pehle se, approval-gated) |
| [Open-Ultron/OpenUltron](https://github.com/Open-Ultron/OpenUltron) (MIT) | Neural orb HUD, Ollama fallback, offline wake-word | ✅ Orb + Mindspace HUD, `/brain/detect` fallback check · ⏳ wake-word pending |
| [GauravSingh9356/J.A.R.V.I.S](https://github.com/GauravSingh9356/J.A.R.V.I.S) (MIT) | System commands, news, OCR/email tasks | ✅ System commands + news/search · ⏳ OCR/email pending (draft-only safety rule rahegi) |
| LangChain / CrewAI / MetaGPT / AutoGen | Multi-agent frameworks | ✅ Victus ka apna 6-agent registry + boss orchestrator · ✅ ab drop-in plugin skills |

Abhi baki (roadmap): wake-word, vision/camera explain, asal media render,
calendar/Gmail, phone companion. Capability add hote hi `/agents/status`
update ho jayega.

## Plugin skills install karna (repos ke andar ke skills Victus me)

Koi bhi repo/skill file Victus ke andar drop-in ho sakti hai:

1. `data/plugins/` folder banao (DB wale folder ke andar) — ya
   `VICTUS_PLUGINS_DIR` env se apna folder do.
2. Ek `.py` file rakho jo `PLUGIN_SKILLS` define kare:

   ```python
   PLUGIN_SKILLS = [
       {
           "name": "weather",
           "description": "Mausam batao",
           "keywords": ["mausam", "weather"],
           "allowed_capabilities": ["research.fetch"],
       }
   ]
   ```
   Ya `register_skills()` function jo `Skill`/dict list return kare.
   Naam automatically `<file>:<name>` namespace me merge hota hai.
3. Server start se pehle `VICTUS_ENABLE_PLUGINS=1` set karo (default OFF hai).
4. Broken plugin files skip ho jati hain; dusre skills par asar nahi padta.

⚠️ Plugin files Python code hain — sirf trusted repos/folders se load karo.
Yahi rule hai jo actual repo install karne par bhi lagega.

## Aur advanced features (OpenUltron / Jarvis repos se)

Victus me ab yeh bhi installed hai:

- **Wake-word**: dashboard chat me **Wake button** dabao, phir "Victus" bolo —
  chat khulegi, greeting bolegi, aur tumhari baat seedha send ho jayegi
  (browser SpeechRecognition, `en-IN`). Band karne ke liye button dobara dabao.
- **Morning brief**: chat me `morning brief` / `good morning` bolo — date/time,
  pending reminders, PC status aur aaj ki headlines ek saath.
- **Yaad rakho / recall**: `yaad rakho ki meri favourite chai adrak wali hai`
  bolke save karo; `yaad hai maine kya bola tha?` bolke wapas suno.
- **Lock PC + clipboard**: `lock my pc` (Windows, approval-gated) aur
  `clipboard me kya hai?` (tumne jo copy kiya hai, Victus padhke batayega).
- **MCP tools**: `data/mcp_servers.json` me servers add karo:

  ```json
  {"servers": [{"name": "files", "command": ["python3", "path/to/mcp_server.py"]}]}
  ```

  Chat me `mcp tools dikhao` bolo to list aayegi. Tool call `mcp.call`
  capability se hota hai — har call par approval (external tool = hamesha poochh ke).

## Advanced round 2 (Jarvis/OpenUltron classics)

- **Conversation follow-up**: Wake-word bolne ke baad Victus greeting bolega aur
  khud mic ON kar dega — tumhari agli baat seedha chat me send ho jayegi
  (ek flow me baat-cheet, dobara wake-word nahi chahiye).
- **Weather**: `weather in Mumbai` / `Delhi ka mausam kaisa hai` → temp, feels-like,
  humidity, hawa (wttr.in, koi key nahi). Network na ho to graceful message.
- **Jokes**: `joke sunao` → Hinglish joke.
- **Timer**: `5 minute ka timer lagao` → reminder store me timer; time par yaad aayega.
- **YouTube play**: `play lofi music on youtube` → YouTube search khulega (Windows par).
- **Clipboard write**: `copy karo: <text>` → clipboard me copy (Windows/macOS/Linux tools).
- **Brightness**: `set_brightness` action (Windows WMI, laptop monitors par; 0–100, approval-gated).
- **PC care extra**: system status me temp-folder junk ka size bhi report hota hai
  (Victus auto-delete nahi karta — sirf batata hai).

## Advanced round 3 — khud se develop hone wala brain (brain_dev.py)

Victus ka brain ab apne experiences se khud seekhta hai:

1. **Experiences yaad** — har completed/failed task (instruction, agent,
   capabilities, failures) `data/brain_learning.json` me record hota hai
   (task terminal hone par auto-reflect hota hai).
2. **Patterns → proposals** — "Brain Reflect" (dashboard button, chat:
   `brain reflect karo`, ya `POST /brain/reflect`) experiences scan karke
   development proposals banata hai:
   - baar-baar aane wala kaam (≥3 baar) → **macro** proposal,
   - baar-baar failure (≥2 baar) → **reliability hint** proposal,
   - sabse zyada use hone wala agent (≥5) → **routing hint** proposal.
3. **Approval se apply** — `POST /brain/apply {proposal_id}`. Apply sirf
   memory/hints/macros save karta hai. **Source code kabhi silently change
   nahi hota** — code changes ke liye purana patch-proposal flow hi hai.
4. **Few-shot seekhna** — successful purane plans planner ko context me milte
   hain (`brain_learned=`), isliye planning khud-be-khud behtar hoti hai.
   LLM weights train nahi hote — imaandari se yehi sach hai.
5. **Chat se seekhna** — "mera naam Rishu hai" → naam profile me save
   (greeting personal ho jati hai); "meri pasandida X hai" / "hamesha ..."
   → preference; "aise nahi, aise karo: ..." → correction hint.
6. **Report** — chat: `kya seekha hai tumne`; API: `GET /brain/learning`
   (stage, success rate, capability reliability, hints/macros/proposals);
   dashboard Brain panel me ek chhoti learning line. Future fine-tune ke
   liye `GET /brain/training-data` successful (instruction → plan) pairs deta hai.

## Advanced round 4 — Self-Brain: Victus apna brain khud banata hai (self_brain.py)

Ab Victus ke paas **apna khud ka trainable brain** hai (Ollama se alag):

- **Banana khud se**: `POST /brain/build`, dashboard "Brain Banao" button,
  ya chat *"apna brain banao"* → Victus apne experiences + 45 seed examples
  par ek Naive Bayes classifier train karta hai (agent pehchanna +
  pehla capability pehchanna), khud ko holdout data par test karta hai,
  accuracy measure karke `data/self_brain.json` me version save karta hai.
- **Status**: `GET /brain/self`, chat *"tumhara brain kitna smart hai"*,
  dashboard Brain panel me self-brain line (version · accuracy · samples).
- **Evolve**: chat *"brain evolve karo"* / `POST /brain/evolve` →
  pehle reflect (patterns/proposals), phir brain rebuild — before/after
  accuracy report ke saath. History har version ki save rehti hai.
- **Auto-retrain**: har 10 naye experiences par brain khud-be-khud retrain
  ho jata hai (source="auto") — use badhega to brain banta rahega.
- **Use**: rule-routing kamzor ho (koi strong keyword na mile) aur
  self-brain ≥0.5 confidence se agent bataye, to wahi agent route hota hai;
  ≥0.65 par strong win. Gateway planner ko bhi `self_brain_suggestion:`
  context me milta hai.
- **Imaandari**: ye chhota offline brain hai (tez pehchan ke liye), Ollama
  bada LLM sochne ke liye. Source code kabhi auto-change nahi hota — sirf
  brain ke weights (JSON) bante hain, purana version history me safe.

## Advanced round 5 — World Brain: duniya ki jaankari + internet se khud seekhna (knowledge.py)

Victus ka brain ab ek **world knowledge brain** hai, Jarvis ki tarah:

- **Built-in duniya ki jaankari (48 topics)** — space, science, nature,
  human body, geography, India, history, technology, AI/computers, maths,
  roz-marra — har topic **beginner / intermediate / advanced** teeno levels
  par (black hole, photosynthesis, DNA, climate, internet, Constitution,
  quantum, relativity, neural networks, calculus...). Hinglish me jawab.
- **Poochho aur jawab pao** — chat: `black hole kya hai`,
  `photosynthesis aasan me samjhao`, `black hole deep me samjhao`
  (level shabdon se pehchanti hai: aasan→beginner, deep→advanced).
  API: `POST /knowledge/ask`, `GET /knowledge/search?q=...&level=...`,
  `GET /knowledge`.
- **Internet se khud seekhna** — chat: `internet se seekho <topic>`,
  API: `POST /brain/learn {topic}`. Victus Wikipedia/web se jaankari
  gather karta hai, source URL ke saath brain me jodta hai, hint save
  karta hai aur self-brain ko retrain karta hai. Dobara poochhne par
  bina internet ke jawab dega. Pehle se pata ho to dup nahi banega.
- **Offline imaandari** — network na ho to graceful error (jhootha data
  kabhi nahi). Sandbox me internet blocked hai isliye live learn graceful
  error dega; tests fake-fetcher se poora flow verify karte hain.
  Laptop par internet se asal seekhna chalega.
- Dashboard Brain panel me World Brain line (topics level-wise + seekhe hue).

## Advanced round 6 — saare layers advanced

Har layer ko ek real upgrade mila:

1. **World Brain layer** — 48 → **66 topics** (beginner 25 · intermediate 21 ·
   advanced 20): Mars, bhukamp, pachan, Bharat ki nadiyan, blockchain,
   programming languages, cyber-suraksha, statistics, immune system,
   Mughal Samrajya, Mars colonies, immunology, Bayes, cryptography,
   videsh neeti, compilers...
2. **Self-Brain layer** — ab World Brain ke topics bhi training data hain
   (har topic = ek research sample): 111 samples, holdout accuracy
   **67% → 77%** (agent), 33% → 64% (capability). `suggest()` ab top-3
   agents confidence ke saath deta hai. Knowledge badhega to brain aur tez hoga.
3. **Learning layer (brain_dev)** — planner context me capability reliability:
   "Pakka chalne wale kaam" (≥3 success, 0 fail) aur "Dhyan do — fail hue hain"
   warnings; mining me nayi **stable_capability** proposals.
4. **Media layer (stub → asal)** — `media.render` ab asal me **SVG card file**
   banata hai (`exports/`), `social.publish` asal me **ready draft file**
   banata hai (`data/social_drafts/`, posted=false — Victus khud kabhi post
   nahi karta). Asal video render/posting abhi baki hai (imaandari se note me).
5. **Voice layer** — Hinglish fillers: sentence-shuru "matlab/arey/arre/oye"
   strip, medial ", matlab," parenthetical hatao, trailing "samajh gaye" hatao —
   asli matlab ("iska matlab kya hai") bacha rehta hai.
6. **Routing layer (agents)** — fuzzy token-overlap fallback: koi keyword score
   na mile to bhi sahi agent (jaise "chrome par yeh page kholo" → app).
   Strong signals aur defaults bilkul waise hi.
7. **Dashboard/status layer** — `GET /agents/status` me **layers** summary
   (core, brain_llm, self_brain, world_brain, learning, voice, mcp, media)
   aur Brain panel me ek saaf **Layers line**.

## Advanced round 7 — bina model ke poora Victus + screen read/control + local coding

User: "koi model install na karna pade, coding part bhi install karo, screen read aur control
kar sake — 'open this', 'do this' bolo to karta rahe."

- **No-Model Mode**: Victus bina Ollama/model ke apne built-in brain
  (World Brain + Self-Brain + learning + rules) se chalta hai — coding,
  screen control, planning, routing sab. `GET /brain` me
  `offline_capable: true, model_required: false`. Ollama sirf extra smart
  baat-cheet ke liye optional. Dashboard ke messages bhi yahi kehte hain.
- **Local Coding (bina model)**: planner shortcuts —
  `nayi python file banao calc.py` (script scaffold),
  `test file banao test_calc.py` (test scaffold),
  `calculate function banao` / `function banao greet` (function stub) →
  `workspace.write` (approval-gated). File read/patch/search/tests pehle se asal hain.
- **Screen padhna (`read_screen`)**: screenshot + OCR (tesseract ho to) +
  khuli windows ki list ek saath. Windows par PowerShell bridge,
  macOS `screencapture`/osascript, Linux par scrot/ImageMagick/wmctrl —
  headless par graceful "supported=false" (jhootha data kabhi nahi).
- **Screen/app control (cross-platform)**: `open_app` (Windows bridge +
  macOS `open -a` + Linux program search), `type_text` (Windows SendKeys +
  macOS keystroke + Linux xdotool), `screenshot` teeno platforms par.
  Sarre `app.action` ki tarah **approval-gated** — bina tumhari haan ke
  Victus screen nahi padhega, kuch type nahi karega.
- **Chat/voice commands**: `screen par kya hai`, `screenshot lo`,
  `chrome kholo` / `notepad kholo`, `yeh type karo: <text>`,
  `python file banao demo.py` — mic se bolo, Victus plan banakar approval
  mangega, approve karte hi asal me karega ("open this, do this" wala flow).
