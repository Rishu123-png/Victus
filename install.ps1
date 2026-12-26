# Victus one-command install (Windows): venv + deps + Ollama + model + brain config.
# Usage (PowerShell me repo folder se):
#   powershell -ExecutionPolicy Bypass -File .\install.ps1
# Model badalna hai to:  $env:VICTUS_MODEL="qwen2.5:7b"; .\install.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$Model = if ($env:VICTUS_MODEL) { $env:VICTUS_MODEL } else { "qwen3:8b" }

Write-Host "== Victus install (Windows) ==" -ForegroundColor Cyan

# --- Python ---
$py = Get-Command py -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python -ErrorAction SilentlyContinue }
if (-not $py) {
  Write-Host "Python nahi mila. https://www.python.org/downloads/ se Python 3.11+ install karo (installer me 'Add python.exe to PATH' tick karo), phir ye script dobara chalao." -ForegroundColor Red
  exit 1
}
if (-not (Test-Path .venv)) { & $py.Source -m venv .venv }
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -e .

# --- Ollama ---
if (Get-Command ollama -ErrorAction SilentlyContinue) {
  Write-Host "Ollama pehle se installed hai."
} else {
  Write-Host "Ollama install kar raha hoon (winget se, ~2 GB download hoga)..."
  try {
    winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
  } catch {
    Write-Host "winget se nahi hua. Manual karo: https://ollama.com/download se OllamaSetup.exe install karo, phir ye script dobara chalao." -ForegroundColor Yellow
    exit 1
  }
  $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
}

# --- Model pull (Ollama tray app/server chalta hona chahiye) ---
if (Get-Command ollama -ErrorAction SilentlyContinue) {
  $have = ""
  try { $have = (ollama list 2>$null | Out-String) } catch {}
  if ($have -match [regex]::Escape($Model.Split(":")[0])) {
    Write-Host "Model $Model pehle se installed hai."
  } else {
    Write-Host "Model pull kar raha hoon: $Model (pehli baar GBs lagega)..."
    Write-Host "Agar server nahi chal raha to pehle Ollama app tray se start karo, phir: ollama pull $Model"
    try { ollama pull $Model } catch { Write-Host "Pull fail hua — upar wala note dekho." -ForegroundColor Yellow }
  }
} else {
  Write-Host "NOTE: Ollama command PATH me nahi dikha. Ek baar PowerShell band karke dobara kholo, phir: ollama pull $Model" -ForegroundColor Yellow
}

# --- Brain config (data\brain_config.json) ---
New-Item -ItemType Directory -Force data | Out-Null
if (-not (Test-Path data\brain_config.json)) {
  $cfg = [ordered]@{ enabled = $true; provider = "ollama"; base_url = "http://127.0.0.1:11434/v1"; model = $Model; timeout_s = 120 }
  $cfg | ConvertTo-Json | Set-Content data\brain_config.json -Encoding UTF8
  Write-Host "Brain config likh diya (model=$Model): data\brain_config.json"
} else {
  Write-Host "Brain config pehle se hai (data\brain_config.json) — skip."
}

Write-Host ""
Write-Host "== Ho gaya! ==" -ForegroundColor Green
Write-Host "Victus start karo:"
Write-Host '  $env:PYTHONPATH="src"; .\.venv\Scripts\python.exe -m victus.cli serve --host 127.0.0.1 --port 8787'
Write-Host "Phir browser kholo: http://127.0.0.1:8787"
Write-Host "Dashboard me Brain Test dabao — OK aaya to brain ON hai."
Write-Host "Ya pehle se setup check karne ke liye: victus brain-setup"
