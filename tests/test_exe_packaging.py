from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_pyinstaller_spec_bundles_runtime_files() -> None:
    spec = (ROOT / "victus.spec").read_text(encoding="utf-8")
    assert 'name="Victus"' in spec
    assert "dashboard.html" in spec
    assert "models.toml" in spec
    assert "keyring" in spec  # credential store exe me bhi chale


def test_windows_build_script_and_workflow_exist() -> None:
    bat = (ROOT / "build_exe.bat").read_text(encoding="utf-8")
    assert "PyInstaller" in bat
    wf = (ROOT / ".github" / "workflows" / "release-exe.yml").read_text(encoding="utf-8")
    assert "windows-latest" in wf
    assert "PyInstaller" in wf
    assert "gh release upload" in wf
