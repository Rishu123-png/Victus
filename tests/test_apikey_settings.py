from __future__ import annotations

import json
import sys
import types
from pathlib import Path

from victus.service import VictusService

DASH = Path(__file__).resolve().parents[1] / "src" / "victus" / "dashboard.html"
SECRET = "gsk_test_secret_do_not_leak"


class _FakeKeyring:
    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, account: str, secret: str) -> None:
        self.store[(service, account)] = secret

    def get_password(self, service: str, account: str) -> str | None:
        return self.store.get((service, account))


def _install_fake_keyring(monkeypatch) -> _FakeKeyring:
    fake = _FakeKeyring()
    mod = types.ModuleType("keyring")
    mod.set_password = fake.set_password  # type: ignore[attr-defined]
    mod.get_password = fake.get_password  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "keyring", mod)
    return fake


def test_save_key_stores_in_credential_store_and_memory(tmp_path, monkeypatch) -> None:
    fake = _install_fake_keyring(monkeypatch)
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    out = svc.save_brain_config(
        {"provider": "groq", "api_key": SECRET, "model": "llama-3.3-70b-versatile"}
    )
    assert SECRET not in json.dumps(out)
    assert fake.store[("victus:groq:default", "api_key")] == SECRET
    assert svc.brain_status()["api_key_source"] == "memory"
    assert SECRET not in json.dumps(svc.brain_status())


def test_key_survives_restart_via_credential_store(tmp_path, monkeypatch) -> None:
    _install_fake_keyring(monkeypatch)
    db = str(tmp_path / "t.db")
    svc = VictusService(db, workspace_root=str(tmp_path))
    svc.save_brain_config({"provider": "groq", "api_key": SECRET, "model": "m1"})

    # Naya process simulate karo: ephemeral memory khaali, store se aani chahiye
    svc2 = VictusService(db, workspace_root=str(tmp_path))
    assert svc2._stored_api_key("groq") == SECRET
    assert svc2.brain_status()["api_key_source"] == "credential_store"
    assert svc2._brain_effective("chat")["api_key"] == SECRET


def test_no_keyring_falls_back_to_memory(tmp_path, monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "keyring", None)
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    svc.save_brain_config({"provider": "groq", "api_key": SECRET})
    assert svc._ephemeral_api_key == SECRET
    assert svc._stored_api_key("groq") == ""
    assert svc.brain_status()["api_key_source"] == "memory"


def test_test_brain_with_gateway(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))

    class _GW:
        def complete(self, **kw):
            return {"choices": [{"message": {"content": "VICTUS_OK"}}]}

    svc.build_gateway = lambda **kw: (_GW(), "fake-model")  # type: ignore[method-assign]
    out = svc.test_brain()
    assert out["ok"] is True and out["reply"] == "VICTUS_OK"

    svc.build_gateway = lambda **kw: (None, None)  # type: ignore[method-assign]
    out2 = svc.test_brain()
    assert out2["ok"] is False


def test_dashboard_has_api_key_settings() -> None:
    html = DASH.read_text(encoding="utf-8")
    assert 'id="brainApiKey"' in html
    assert 'type="password" id="brainApiKey"' in html
    assert 'id="brainPreset"' in html
    assert "applyBrainPreset" in html
    assert 'id="brainApiKeyStatus"' in html
    assert "/brain/test" in html
    # key field kabhi prefilled nahi hona chahiye
    api_line = next(ln for ln in html.splitlines() if 'id="brainApiKey"' in ln)
    assert "value=" not in api_line
