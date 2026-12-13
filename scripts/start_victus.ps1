$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONPATH = "src"
if (-not $env:VICTUS_DB_PATH) { $env:VICTUS_DB_PATH = "./data/victus.db" }
if (-not $env:VICTUS_WORKSPACE_ROOT) { $env:VICTUS_WORKSPACE_ROOT = $root }
Write-Host "Starting Victus on http://127.0.0.1:8787 ..."
python -m victus.cli serve --host 127.0.0.1 --port 8787
