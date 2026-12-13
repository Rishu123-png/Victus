# Run this in PowerShell as the user (Admin not required for -Scope CurrentUser tasks).
param(
  [string]$TaskName = "VictusCore",
  [int]$Port = 8787
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$script = Join-Path $root "scripts\watchdog.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -Port $Port"
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Description "Start/watchdog for Victus local core" -Force
Write-Host "Installed scheduled task '$TaskName'. Victus will be checked at logon."
Write-Host "Manual test: powershell -ExecutionPolicy Bypass -File `"$script`" -Port $Port"
