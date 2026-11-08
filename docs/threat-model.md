# VICTUS threat model

Scope: VICTUS 1.0 — Windows desktop Core, PWA client, local models and the
integrations named in the engineering spec. Reviewed whenever a new capability
or channel appears.

Method: assets → adversaries → attack paths → controls → residual risk.
Every control marked **[test]** has an executable assertion in `tests/`.

## 1. Assets

| Asset | Why it matters |
|---|---|
| API credentials (Groq, platform tokens) | Direct financial and reputational loss |
| Personal memory (facts, notes, projects) | Highly sensitive; life context |
| Generated content (unpublished drafts) | Pre-release business assets |
| Capability authority | The right to act as the user |
| Audit log | The only way to know what happened |
| Git repos and local files | Work product |

## 2. Adversaries

- **A1 Remote content** — a malicious or compromised web page/PDF/repo README
  read by Research Lab. Fully attacker-controlled text.
- **A2 Compromised dependency** — a malicious package in the toolchain.
- **A3 Local network** — someone on the same Wi-Fi, or a device on the tailnet.
- **A4 Stolen phone** — physical access to an authenticated client.
- **A5 Malicious skill** — a plugin or generated script that tries to escalate.
- **A6 The user's own mistakes** — the realistic majority: a mistyped path, a
  mis-transcribed voice command, an ambiguous instruction.
- **A7 Model failure** — hallucinated tool arguments, malformed plans, confident
  wrongness. Not an attacker, but it produces the same damage as one.

## 3. Attack paths and controls

### 3.1 Prompt injection → destructive action (A1)

*Path:* fetched page contains instructions; planner treats them as user intent;
`file.delete` runs.

*Controls:* taint tracking on all fetched content **[test]**; irreversible
effects from untrusted taint require a human **[test]**; quarantined tool-less
reader (ADR 0002 appendix); no shell capability to reach; approvals bound to the
exact payload **[test]**.

*Residual:* a human can still approve a destructive action while tired. Mitigated
by reasons-in-verdict (the UI explains *why* approval is requested) and a
second-device preference for irreversible actions.

### 3.2 Approval bypass (A1, A5, A7)

*Path:* approval id reused, or the executed payload differs from what was shown.

*Controls:* payload digest binding **[test]**, single-use nonce **[test]**,
short expiry **[test]**, device identity on the lease.

*Residual:* a fully compromised desktop can render payload A and queue payload B
— it would have to also produce a digest matching B, which `verify()` rejects.

### 3.3 Voice as an instruction channel (A1, A3, A6)

*Path:* audio in the room (video, bystander, ad) becomes an instruction.

*Controls:* capabilities declare channels; destructive and publishing
capabilities are text-only **[test]**; wake word is not shipped; tap-to-talk only.

*Residual:* a phone left unlocked near a TV. Mitigated by session TTL and queue
visibility.

### 3.4 Remote exposure (A3)

*Path:* an exposed Core port is scanned and attacked.

*Controls:* bind loopback + tailnet only; device pairing with a one-use code;
short-lived sessions; no port forwarding, no relay.

*Residual:* tailnet compromise. Out of scope beyond standard device hygiene.

### 3.5 Credential exfiltration (A2, A5)

*Path:* a skill reads a token out of a file or environment.

*Controls:* credentials only in OS credential manager; no plaintext fallback path
in `victus credentials` **[by construction]**; skills receive typed arguments and
never construct HTTP auth themselves; secret scanning in pre-commit.

*Residual:* a malicious skill calling the gateway legitimately. Mitigated by
per-department budgets and audit of capability use.

### 3.6 Tampering with history (A5, A6, local malware)

*Path:* edit or delete events so an action appears not to have happened.

*Controls:* hash chain **[test]**; `victus verify` nightly; `victus doctor`
reports a broken chain as a security event.

*Residual:* an attacker can rewrite the *whole* chain from genesis. True
tamper-evidence needs an external anchor — out of scope for v1, noted for later
(append the daily tip hash to a second location).

### 3.7 Runaway automation (A7)

*Path:* a scheduled recipe loops, burning quota or acting repeatedly.

*Controls:* per-department token budgets with a pre-call breaker **[test]**;
global kill switch as a kernel primitive **[test]**; step caps; execution logs.

### 3.8 Data at rest (A4 physical)

*Path:* local SQLite copied off the machine.

*Controls (Phase 2):* database encryption (SQLCipher or field-level with
DPAPI/Keystore-wrapped keys); restricted application directory; backups encrypted.

*Residual:* an unlocked, running session. Out of scope.

## 4. Explicitly not defended

Stated so nobody assumes otherwise:

- **Kernel-level sandboxing of skills on Windows.** There is no seccomp. Until
  AppContainer / low-integrity job objects or WSL2 isolation exists, "sandboxed
  plugins" is not a claim this project makes.
- **Screen-scraping vision on hostile UIs.** Treated as untrusted content;
  never an authorisation source.
- **A compromised OS.** If the kernel is hostile, no application-layer control
  holds.
- **Nation-state-grade endpoints.** Not the threat model for a personal system.

## 5. Review checklist for new capabilities

1. Effect class justified? (`irreversible` by default when unsure.)
2. Minimum channel set — why is voice needed, if at all?
3. Resource scopes concrete, not `*`?
4. Does it read untrusted content? Then the quarantined reader is in path.
5. Reversible? If not, does it need a lease type with a shorter TTL?
6. Does it introduce a new file-format parser or network destination?
7. Is there a test asserting the deny path, not just the allow path?
