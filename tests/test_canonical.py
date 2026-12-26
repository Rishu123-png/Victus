"""Canonical JSON rules are security-sensitive (hash/signature boundary)."""

from __future__ import annotations

import math

import pytest

from victus.canonical import canonical_json, payload_hash, sha256_hex


def test_canonical_json_sorts_keys_and_has_no_spaces() -> None:
    assert canonical_json({"b": 2, "a": 1}) == '{"a":1,"b":2}'


def test_canonical_json_preserves_unicode() -> None:
    assert canonical_json({"name": "café"}) == '{"name":"café"}'


def test_canonical_json_accepts_valid_nested_types() -> None:
    value = {
        "ok": True,
        "no": False,
        "n": None,
        "i": -7,
        "s": "hi",
        "list": [1, "two", {"z": 1, "a": 2}],
    }
    assert (
        canonical_json(value)
        == '{"i":-7,"list":[1,"two",{"a":2,"z":1}],"n":null,"no":false,"ok":true,"s":"hi"}'
    )


def test_canonical_json_rejects_floats() -> None:
    with pytest.raises(ValueError, match="floats are not allowed"):
        canonical_json({"price": 1.5})


def test_canonical_json_rejects_nested_floats() -> None:
    with pytest.raises(ValueError, match="floats are not allowed"):
        canonical_json({"outer": [1, {"inner": 2.0}]})


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_canonical_json_rejects_nan_and_infinity(bad: float) -> None:
    with pytest.raises(ValueError, match="floats are not allowed"):
        canonical_json({"v": bad})


def test_canonical_json_rejects_non_string_keys() -> None:
    with pytest.raises(TypeError, match="keys must be strings"):
        canonical_json({1: "x"})  # type: ignore[dict-item]


def test_bool_is_not_treated_as_float() -> None:
    assert canonical_json({"a": True, "b": False}) == '{"a":true,"b":false}'


def test_payload_hash_is_stable_for_same_semantic_object() -> None:
    a = {"b": 2, "a": 1}
    b = {"a": 1, "b": 2}
    assert payload_hash(a) == payload_hash(b)


def test_sha256_hex_supports_str_and_bytes() -> None:
    assert sha256_hex("abc") == sha256_hex(b"abc")
