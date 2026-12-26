"""Canonical JSON encoding.

Every hash, signature and stored event in VICTUS is computed over *canonical*
JSON: sorted keys, no whitespace, UTF-8, no NaN/Infinity. If two components
disagree about canonicalisation, an approval hash computed on the laptop will
not match the one verified on the phone — so this is a single shared
implementation that everything imports, never a per-module variant.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def _reject_unsafe_numbers(value: Any) -> None:
    """Reject floats (including NaN/Infinity) so hashes are not float-format dependent.

    Bools are accepted (they are ints in Python but have a stable JSON form).
    """
    # bool is a subclass of int; check bool before int/float logic.
    if isinstance(value, bool):
        return
    if isinstance(value, int):
        return
    if isinstance(value, float):
        raise ValueError(  # noqa: TRY004 -- disallowed value in canonical form; ValueError is this module's contract
            "floats are not allowed in canonical JSON; use int or a string/Decimal string"
        )
    if isinstance(value, str) or value is None:
        return
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                raise TypeError(f"canonical JSON keys must be strings, got {type(k).__name__}")
            _reject_unsafe_numbers(v)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _reject_unsafe_numbers(item)
        return
    # For any other type, fall through to json.dumps which will raise TypeError.


def canonical_json(value: Any) -> str:
    """Return the canonical JSON text for `value`.

    Rules (frozen — changing these invalidates every stored hash):
      - object keys sorted, separators are ',' and ':'
      - UTF-8 output, non-ASCII escaped as-is (not \\uXXXX)
      - floats rejected: use Decimal/str/int for money and measurements
      - NaN/Infinity rejected
    """
    _reject_unsafe_numbers(value)
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def sha256_hex(data: str | bytes) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def payload_hash(payload: Any) -> str:
    """Hash an arbitrary payload for approval binding.

    A single-use approval lease is bound to this digest. If the proposal's
    content changes by one character, the digest changes and the lease fails
    closed.
    """
    return sha256_hex(canonical_json(payload))
