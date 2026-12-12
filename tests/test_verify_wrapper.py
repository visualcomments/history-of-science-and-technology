# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/verify_quotes.py: «0 цитат, 0 ошибок» не должно выглядеть успехом.

Рабочий скрипт корпуса (из index.zip) ищет лекции в COURSE_REPO_DIR, а без
неё — в родителе своей папки, т.е. в корпусе. Обёртка обязана передать путь
к репозиторию и не выдавать код 0, если не проверено ни одной цитаты.

Обёртка копируется во временный «репозиторий», а скрипт корпуса подменяется,
поэтому настоящий verification/REPORT.md не трогается.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WRAPPER = ROOT / "tools" / "verify_quotes.py"

# Поддельный скрипт корпуса: ведёт себя по переменной FAKE_MODE.
FAKE_SCRIPT = textwrap.dedent(
    """
    import os, sys
    here = os.path.dirname(os.path.abspath(__file__))
    repo = os.environ.get("COURSE_REPO_DIR") or os.path.join(here, "..")
    mode = os.environ["FAKE_MODE"]
    if mode == "legacy":          # старое поведение: пишет в корпус
        repo = os.path.join(here, "..")
    if mode == "fail":
        sys.exit(1)
    n = {"zero": 0, "legacy": 0, "ok": 3}[mode]
    os.makedirs(os.path.join(repo, "verification"), exist_ok=True)
    with open(os.path.join(repo, "verification", "REPORT.md"), "w", encoding="utf-8") as f:
        f.write("# Отчёт\\n\\nПроверено цитат: **%d**; неудач: **0**.\\n" % n)
    with open(os.path.join(here, "seen_repo.txt"), "w", encoding="utf-8") as f:
        f.write(os.environ.get("COURSE_REPO_DIR", ""))
    """
)


def make_layout(tmp_path: Path) -> tuple[Path, Path]:
    repo = tmp_path / "repo"
    (repo / "tools").mkdir(parents=True)
    (repo / "verification").mkdir()
    shutil.copy(WRAPPER, repo / "tools" / "verify_quotes.py")
    # Старый отчёт с 64 цитатами: его нельзя принять за результат нового прогона.
    (repo / "verification" / "REPORT.md").write_text(
        "Проверено цитат: **64**; неудач: **0**.\n", encoding="utf-8")
    corpus = tmp_path / "corpus"
    (corpus / "scripts").mkdir(parents=True)
    (corpus / "scripts" / "verify_quotes.py").write_text(FAKE_SCRIPT, encoding="utf-8")
    return repo, corpus


def run(repo: Path, corpus: Path, mode: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in {"COURSE_REPO_DIR", "COURSE_VENV_PY"}}
    env.update({"COURSE_CORPUS_ROOT": str(corpus), "FAKE_MODE": mode, "PYTHONIOENCODING": "utf-8"})
    return subprocess.run(
        [sys.executable, str(repo / "tools" / "verify_quotes.py")], env=env, text=True,
        encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )


def test_passes_repo_dir_and_succeeds(tmp_path: Path) -> None:
    repo, corpus = make_layout(tmp_path)
    result = run(repo, corpus, "ok")
    assert result.returncode == 0, result.stdout
    assert (corpus / "scripts" / "seen_repo.txt").read_text(encoding="utf-8") == str(repo)
    assert "**3**" in (repo / "verification" / "REPORT.md").read_text(encoding="utf-8")


def test_zero_quotes_is_not_success(tmp_path: Path) -> None:
    repo, corpus = make_layout(tmp_path)
    result = run(repo, corpus, "zero")
    assert result.returncode == 2
    assert "0 цитат" in result.stdout


def test_stale_report_is_not_success(tmp_path: Path) -> None:
    """Скрипт написал отчёт не туда: старые «64» в отчёте курса не считаются."""
    repo, corpus = make_layout(tmp_path)
    result = run(repo, corpus, "legacy")
    assert result.returncode == 2
    assert (corpus / "verification" / "REPORT.md").exists()


def test_failures_pass_through(tmp_path: Path) -> None:
    repo, corpus = make_layout(tmp_path)
    assert run(repo, corpus, "fail").returncode == 1


def test_missing_corpus_script_is_code_2(tmp_path: Path) -> None:
    repo, corpus = make_layout(tmp_path)
    (corpus / "scripts" / "verify_quotes.py").unlink()
    assert run(repo, corpus, "ok").returncode == 2
