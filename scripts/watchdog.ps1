param(
  [int]$Port = 8787,
  [string]$HostAddr = "127.0.0.1"
)
$ErrorActionPreference = "SilentlyContinue"
$root = Split-Path -Parent $PSScriptRoot
$healthUrl = "http://$HostAddr`:$Port/health"
try {
  $r = Invoke-WebRequest -Uri $healthUrl -UseBasicParsing -TimeoutSec 3
  if ($r.StatusCode -eq 200) { exit 0 }
} catch {}
# Not healthy, start Victus
Set-Location $root
$env:PYTHONPATH = "src"
if (-not $env:VICTUS_DB_PATH) { $env:VICTUS_DB_PATH = "./data/victus.db" }
if (-not $env:VICTUS_WORKSPACE_ROOT) { $env:VICTUS_WORKSPACE_ROOT = $root }
Start-Process -FilePath "python" -ArgumentList "-m","victus.cli","serve","--host",$HostAddr,"--port",$Port -WorkingDirectory $root -WindowStyle Hidden
