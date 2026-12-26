from __future__ import annotations

import pytest

from victus import workspace


def test_list_and_read_and_search(tmp_path) -> None:
    root = tmp_path
    (root / "a.txt").write_text("hello victus\nsecond line\n", encoding="utf-8")
    (root / "sub").mkdir()
    (root / "sub" / "b.py").write_text("print('brain')\n", encoding="utf-8")

    listing = workspace.list_files(str(root), ".")
    paths = {i["path"] for i in listing["items"]}
    assert "a.txt" in paths
    assert "sub/b.py" in paths

    read = workspace.read_file(str(root), "a.txt")
    assert "hello victus" in read["content"]

    found = workspace.search_text(str(root), "victus")
    assert found["count"] >= 1
    assert any(r["path"] == "a.txt" for r in found["results"])


def test_path_escape_blocked(tmp_path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("nope", encoding="utf-8")
    with pytest.raises(ValueError):
        workspace.read_file(str(root), "../secret.txt")


def test_write_file_inside_root(tmp_path) -> None:
    root = tmp_path
    out = workspace.write_file(str(root), "new/dir/file.txt", "hello")
    assert out["written"] is True
    assert (root / "new/dir/file.txt").read_text(encoding="utf-8") == "hello"


from victus.workspace import apply_patch


def test_apply_patch_replaces_once(tmp_path) -> None:
    p = tmp_path / "a.txt"
    p.write_text("hello world\n", encoding="utf-8")
    out = apply_patch(str(tmp_path), "a.txt", "world", "victus")
    assert out["written"] is True
    assert p.read_text(encoding="utf-8") == "hello victus\n"


def test_apply_patch_rejects_multiple_matches(tmp_path) -> None:
    p = tmp_path / "a.txt"
    p.write_text("x x x\n", encoding="utf-8")
    import pytest

    with pytest.raises(ValueError):
        apply_patch(str(tmp_path), "a.txt", "x", "y")
