# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/corpus_fetch.py: установка без лишних копий корпуса.

После установки в COURSE_CORPUS_ROOT должна остаться ровно одна копия
каждого артефакта: ни пустых index_old/ и txt_old/ после первой загрузки,
ни полной старой копии после --force. При сбое установки прежняя версия
восстанавливается. Сеть не используется: загрузка подменяется.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def load_fetch():
    spec = importlib.util.spec_from_file_location("corpus_fetch", ROOT / "tools" / "corpus_fetch.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cf = load_fetch()


def make_tree(path: Path, content: str) -> Path:
    path.mkdir(parents=True)
    (path / "a.txt").write_text(content, encoding="utf-8")
    return path


def make_zip(path: Path, content: str) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("a.txt", content)
    return path


def fake_download(archive: Path):
    def download(_url, dest):
        shutil.copy(archive, dest)
        return True
    return download


# --- install_dir --------------------------------------------------------------

def test_install_into_empty_root_leaves_no_backup(tmp_path: Path) -> None:
    src = make_tree(tmp_path / "new", "новый")
    dst = tmp_path / "root" / "txt"
    dst.parent.mkdir()
    cf.install_dir(str(src), str(dst))
    assert (dst / "a.txt").read_text(encoding="utf-8") == "новый"
    assert sorted(os.listdir(dst.parent)) == ["txt"]


def test_reinstall_replaces_and_drops_backup(tmp_path: Path) -> None:
    dst = make_tree(tmp_path / "root" / "txt", "старый")
    src = make_tree(tmp_path / "new", "новый")
    cf.install_dir(str(src), str(dst))
    assert (dst / "a.txt").read_text(encoding="utf-8") == "новый"
    assert sorted(os.listdir(dst.parent)) == ["txt"]


def test_failed_install_restores_previous(tmp_path: Path, monkeypatch) -> None:
    dst = make_tree(tmp_path / "root" / "txt", "старый")
    src = make_tree(tmp_path / "new", "новый")
    real_rename = os.rename

    def flaky_rename(a, b):
        if str(a) == str(src):
            raise OSError("диск переполнен")
        return real_rename(a, b)

    def failing_move(*_a, **_k):
        raise OSError("диск переполнен")

    monkeypatch.setattr(cf.os, "rename", flaky_rename)
    monkeypatch.setattr(cf.shutil, "move", failing_move)
    with pytest.raises(OSError):
        cf.install_dir(str(src), str(dst))
    assert (dst / "a.txt").read_text(encoding="utf-8") == "старый"
    assert sorted(os.listdir(dst.parent)) == ["txt"]


# --- fetch_artifact end to end --------------------------------------------------

def test_first_fetch_creates_only_target(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "corpus"
    monkeypatch.setattr(cf, "download", fake_download(make_zip(tmp_path / "t.zip", "текст")))
    status = cf.fetch_artifact("тексты", "https://example.org/t.zip", None, str(root), "texts", "txt", "txt")
    assert status == "ok"
    assert sorted(os.listdir(root)) == ["txt"]  # без txt_old/
    assert (root / "txt" / "a.txt").read_text(encoding="utf-8") == "текст"


def test_forced_refetch_keeps_single_copy(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "corpus"
    make_tree(root / "txt", "старый")
    monkeypatch.setattr(cf, "download", fake_download(make_zip(tmp_path / "t.zip", "новый")))
    status = cf.fetch_artifact("тексты", "https://example.org/t.zip", None, str(root), "texts", "txt", "txt")
    assert status == "ok"
    assert sorted(os.listdir(root)) == ["txt"]
    assert (root / "txt" / "a.txt").read_text(encoding="utf-8") == "новый"


def test_install_failure_is_reported_and_keeps_old(tmp_path: Path, monkeypatch, capsys) -> None:
    root = tmp_path / "corpus"
    make_tree(root / "txt", "старый")
    monkeypatch.setattr(cf, "download", fake_download(make_zip(tmp_path / "t.zip", "новый")))

    def broken_install(_src, _dst):
        raise OSError("нет места")

    monkeypatch.setattr(cf, "install_dir", broken_install)
    status = cf.fetch_artifact("тексты", "https://example.org/t.zip", None, str(root), "texts", "txt", "txt")
    assert status == "install-failed"
    assert "прежняя версия сохранена" in capsys.readouterr().out
    assert (root / "txt" / "a.txt").read_text(encoding="utf-8") == "старый"
