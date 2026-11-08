# ADR 0003 — Approvals are payload-bound, nonce'd leases

**Status:** accepted · **Date:** 2026-11-08

## Context

The blueprint said approvals must show the exact caption, account and media, and
must expire. Both correct, both insufficient. Three bypasses remain:

1. **Content swap.** Approve caption A; execute caption B under the same
   approval id. The human approved *the id*, not the bytes.
2. **Replay.** Re-use a valid approval id days later for a different action.
3. **Expiry creep.** A proposal approved to run "tonight" executing at 03:00
   after the operator has stopped paying attention.

Separately, a grant system alone is auto-publishing with extra steps: if
`social.publish` can be permanently granted, the approval gate is decorative.

## Decision

An approval is a lease:

```
lease = {
  lease_id,
  payload_digest = sha256(canonical_json(payload)),   # the exact bytes
  nonce,                                              # single-use, CSPRNG
  device_id,                                          # who approved, on what
  expires_at,                                         # UTC, short
}
```

`approval.verify()` succeeds only if the digest of the payload *about to execute*
equals `payload_digest`, the nonce has never been consumed, `now <= expires_at`,
and the approving device signed the lease.

**Standing grants cannot authorise irreversible effects** (kernel invariant 4).
Every publish, delete or send gets a fresh, narrowly-scoped lease.

Default TTLs: reversible 12 h · irreversible 2 h · destructive 30 min.

Prefer approving irreversible actions from a **different device** than the one
that proposed them. Two-key, not one.

## Rationale

`payload_hash` makes swap impossible. The nonce makes replay impossible. Short
TTLs bound the window in which a stale intent can fire. `device_id` makes the
audit trail answer "who approved this, from where" — necessary once two devices
exist.

None of this is cryptography theatre: the digest is computed by the same
`canonical.py` on both sides of the wire, and the test suite covers dict
reordering, single-character edits and nested payload mutation.

## Rejected alternatives

- **UI checkbox + DB flag.** Replayable, swappable, unprovable.
- **Sign the payload with the device key and execute the signed blob.** Stronger
  (proves nobody swapped it in transit) but adds key management to Phase 1.
  Recorded as a Phase 5 upgrade; the digest binding is the v1 control.
- **Long-lived "auto-approve" for trusted skills.** This is a standing grant
  with extra steps; see above.

## Residual risk

A compromised desktop can request approval for a payload it then shows as
something else. Mitigation: the approval payload is rendered by the *viewer*
from the event log, not passed as a rendering hint from the proposer — and
irreversible approvals are shown on a second device where practical.
