# Victus — Windows Laptop Setup (Screen Control + Ollama Brain)

Ye guide tumhare Windows laptop pe Victus ko real mode me chalane ke liye hai.

## 0) Sabse asaan (ek command) — Victus + Ollama brain, sab install

Repo folder me PowerShell kholo:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Ye script karega: Python `.venv` + Victus deps → **Ollama install** (winget) →
**model pull** (`qwen3:8b`, pehli baar kuch GB download hoga) →
`data\brain_config.json` auto-likh dega. Phir neeche wala step 1 (Victus run) follow karo.

- Linux/macOS par wahi kaam: `./install.sh`
- Sirf check / dobara setup: `victus brain-setup` (detect karega, config likhega;
  `--pull` lagane se model bhi khinch lega)
- Model badalna hai: `$env:VICTUS_MODEL="qwen2.5:7b"` pehle set karke install chalao



## 1) Victus run karo (Windows)

PowerShell me repo folder me jao:

```powershell
cd path\to\Victus
.\scripts\start_victus.ps1
```

Phir browser me kholo:
- http://127.0.0.1:8787

> Screen/app control (Chrome/WhatsApp/GitHub/open URL/screenshot/click/type) **Windows bridge** se chalega.
> Har risky action approval-gated hai (Allow/Not now).

## 2) Local Ollama brain connect (smart mode)

1. Ollama install karo (Windows).
2. Ollama start karo:
   ```powershell
   ollama serve
   ```
3. Ek model pull karo (example):
   ```powershell
   ollama pull qwen2.5:7b
   ```
4. Victus UI me Settings (gear) kholo → Brain Setup:
   - **Use Ollama (local)** dabao
   - Base URL: `http://127.0.0.1:11434/v1`
   - Model: `qwen2.5:7b` (jo tumne pull kiya)
   - **Save** dabao
   - **Test brain** dabao

Agar test pass ho gaya, Victus LLM brain use karega (local-first).  
Agar test fail ho, rule/local mode fallback chalega.

## 3) Screen control demo (safe)

Victus chat me try karo:
- `open github`
- `open chrome`
- `open whatsapp`
- `screenshot`

Victus action plan banayega, phir **Allow & Continue** sirf tab aayega jab permission zaroori hogi.

## 4) WhatsApp draft (no auto-send)

Settings → Laptop / Screen Control → WhatsApp draft
- Contact/window title + message bharo
- "Plan WhatsApp draft" dabao
- Ye sirf draft type karega (open + focus + type). **Send/Enter auto nahi karega.**

## Notes

- Web search normal internet pe best kaam karta hai.
- Approval-gated actions: app/screen control, command run, file write/patch.
- Kill switch emergency stop ke liye hai.
