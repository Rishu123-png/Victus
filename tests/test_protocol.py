"""Contract tests: the rules that keep desktop, PWA and CLI in agreement."""

from __future__ import annotations

import pytest

from victus.protocol import Client, Method, Request, allowed


def req(method: Method, **kw) -> Request:
    return Request(id="1", method=method, **kw)


@pytest.mark.parametrize(
    "method",
    sorted(
        m
        for m in Method
        if m.value
        in {
            "task.submit",
            "task.cancel",
            "approval.grant",
            "approval.reject",
            "memory.withdraw",
            "kill",
            "resume",
        }
    ),
)
def test_mutating_calls_require_an_idempotency_key(method: Method) -> None:
    with pytest.raises(ValueError, match="idempotency_key"):
        req(method).validate()


def test_read_calls_need_no_idempotency_key() -> None:
    req(Method.TASK_LIST).validate()
    req(Method.EVENT_FEED, params={"since_seq": 10}).validate()


def test_blank_idempotency_key_is_rejected() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        req(Method.TASK_SUBMIT, idempotency_key="   ").validate()


def test_device_without_scope_cannot_call_a_mutating_method() -> None:
    phone = Client(
        "dev1", "phone", "pub", frozenset({"task.submit", "approval.grant"}), "2026-11-01T00:00:00Z"
    )
    assert allowed(phone, Method.TASK_SUBMIT)
    assert allowed(phone, Method.APPROVAL_GRANT)
    assert not allowed(phone, Method.KILL), "a phone must not kill the laptop by default"


def test_read_surfaces_are_always_available_to_paired_devices() -> None:
    silent = Client("dev2", "watch", "pub", frozenset(), "2026-11-01T00:00:00Z")
    for m in (Method.HELLO, Method.EVENT_FEED, Method.DOCTOR):
        assert allowed(silent, m)
