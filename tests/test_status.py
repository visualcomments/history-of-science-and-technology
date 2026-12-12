# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/status.py: честный отчёт о корпусе.

Проверяется, что статус читает состояние публикации из манифестов, отличает
«опубликовано, но не установлено» от «не опубликовано» и оценивает каждую
make-цель по файлу, который она реально запускает. Сеть не используется.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUS = ROOT / "tools" / "status.py"


def fake_python(tmp_path: Path, missing: str = "") -> Path:
    """Интерпретатор-заглушка: печатает список «отсутствующих» пакетов."""
    path = tmp_path / f"fakepy{len(missing)}"
    path.write_text(f"#!/bin/sh\necho '{missing}'\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def run_status(corpus_root: Path | None, python: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in {"COURSE_CORPUS_ROOT", "COURSE_VENV_PY"}}
    if corpus_root is not None:
        env["COURSE_CORPUS_ROOT"] = str(corpus_root)
    if python is not None:
        env["COURSE_VENV_PY"] = str(python)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(STATUS)], env=env, text=True, encoding="utf-8",
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )


def load_status_module():
    spec = importlib.util.spec_from_file_location("course_status", STATUS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_corpus(root: Path, *, txt=True, index=True, scripts=("rag_search", "verify_quotes")) -> Path:
    if txt:
        (root / "txt").mkdir(parents=True)
        (root / "txt" / "a.txt").write_text("текст", encoding="utf-8")
    if index:
        (root / "index").mkdir(parents=True)
        (root / "index" / "config.json").write_text(
            json.dumps({"n_chunks": 3, "n_files": 1, "backend": "exact-cosine"}), encoding="utf-8")
    if scripts:
        (root / "scripts").mkdir(parents=True)
        for name in scripts:
            (root / "scripts" / f"{name}.py").write_text("", encoding="utf-8")
    return root


def test_without_root_still_reports_gaps_and_next_step() -> None:
    result = run_status(None)
    assert result.returncode == 2
    out = result.stdout
    assert "== Чего сейчас нет ==" in out
    assert "НЕ НАСТРОЕН" in out
    # Манифесты курса опубликованы (url + sha256) — подсказка ведёт к загрузке,
    # а не к устаревшему «тексты не публикуются».
    assert "тексты: опубликованы" in out
    assert "make corpus-fetch" in out
    assert "url и хэши пусты" not in out


def test_empty_root_is_incomplete() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        result = run_status(Path(tmp))
    assert result.returncode == 1
    assert "семантический поиск: НЕДОСТУПЕН (нет индекса)" in result.stdout
    assert "проверка цитат:      НЕДОСТУПНА (нет txt/*.txt)" in result.stdout


def test_index_without_search_script_is_not_searchable(tmp_path: Path) -> None:
    make_corpus(tmp_path, scripts=("verify_quotes",))
    result = run_status(tmp_path)
    assert result.returncode == 1
    assert "НЕДОСТУПЕН (нет scripts/rag_search.py)" in result.stdout


def test_full_corpus_reports_only_missing_api(tmp_path: Path) -> None:
    corpus = make_corpus(tmp_path / "corpus")
    result = run_status(corpus, fake_python(tmp_path))
    assert result.returncode == 0, result.stdout
    assert "семантический поиск" not in result.stdout.split("Чего сейчас нет")[1]
    assert "проверка цитат" not in result.stdout.split("Чего сейчас нет")[1]
    # rag_api.py в опубликованные архивы не входит — make serve честно недоступен.
    assert "RAG-API (make serve): НЕДОСТУПЕН" in result.stdout


def test_full_corpus_with_api_has_no_gaps(tmp_path: Path) -> None:
    corpus = make_corpus(tmp_path / "corpus", scripts=("rag_search", "verify_quotes", "rag_api"))
    result = run_status(corpus, fake_python(tmp_path))
    assert result.returncode == 0
    assert "(ничего — корпус полный)" in result.stdout


def test_missing_search_packages_block_search(tmp_path: Path) -> None:
    """index.zip-скрипт поиска импортирует fastembed — без него поиск не работает."""
    corpus = make_corpus(tmp_path / "corpus", scripts=("rag_search", "verify_quotes", "rag_api"))
    result = run_status(corpus, fake_python(tmp_path, "fastembed"))
    assert result.returncode == 1
    assert "семантический поиск: НЕДОСТУПЕН (нет пакетов: fastembed)" in result.stdout
    assert "pip install fastembed" in result.stdout


def test_missing_modules_detects_absent_package() -> None:
    status = load_status_module()
    assert status.missing_modules(sys.executable, ("json", "no_such_pkg_xyz")) == ["no_such_pkg_xyz"]


def test_publication_requires_url_and_sha(tmp_path: Path, monkeypatch) -> None:
    status = load_status_module()
    monkeypatch.setattr(status, "REPO", str(tmp_path))
    (tmp_path / "corpus-manifest.json").write_text(json.dumps(
        {"version": "v1", "archive": {"url": "https://example.org/t.zip", "sha256": ""}}),
        encoding="utf-8")
    assert status.publication("corpus-manifest.json")[0] is False
    (tmp_path / "corpus-manifest.json").write_text(json.dumps(
        {"version": "v1", "archive": {"url": "https://example.org/t.zip", "sha256": "ab"}}),
        encoding="utf-8")
    assert status.publication("corpus-manifest.json") == (True, "v1", "example.org")
    assert status.publication("absent.json") == (False, None, None)


def test_unpublished_texts_point_to_maintainer() -> None:
    status = load_status_module()
    state = status.corpus_state(None)
    lines = status.missing(state, index_pub=True, texts_pub=False)
    verify_line = next(line for line in lines if line.startswith("проверка цитат"))
    assert "сообщите сопровождающему" in verify_line
    search_line = next(line for line in lines if line.startswith("семантический поиск"))
    assert "make corpus-fetch" in search_line
