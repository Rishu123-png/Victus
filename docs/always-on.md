# Victus Always-On (Local)

## Windows (recommended for this project)

1. Start manually once:

```powershell
cd <repo>
.\scripts\start_victus.ps1
```

2. Install logon watchdog task (starts/checks Victus at logon):

```powershell
cd <repo>
powershell -ExecutionPolicy Bypass -File .\scripts\install_windows_task.ps1 -Port 8787
```

3. Manual health check/watchdog run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\watchdog.ps1 -Port 8787
```

Dashboard: `http://127.0.0.1:8787`

## Linux

```bash
./scripts/start_victus.sh
# or watchdog-style background start
./scripts/start_victus_watchdog.sh 8787
```

## Notes

- Victus is local-first. Keep it bound to `127.0.0.1` unless you intentionally expose it.
- For remote/mobile access, use a private tailnet/VPN, not a public open port.
