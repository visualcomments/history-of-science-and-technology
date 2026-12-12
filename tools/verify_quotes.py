"""
Обёртка проверки цитат. Запускает рабочий скрипт корпуса
(`<COURSE_CORPUS_ROOT>/scripts/verify_quotes.py`): проверяет каждую цитату
курса по локальному корпусу и пишет `verification/REPORT.md`.

Коды возврата (важно для агента и CI):
  0 — все цитаты подтверждены;
  1 — есть неподтверждённые цитаты (рабочий скрипт вернул 1);
  2 — корпус не подключён: нет COURSE_CORPUS_ROOT или нет самого скрипта.
      Это НЕ значит «цитаты неверны»: это значит, что проверить их нечем,
      и курс в таком состоянии не готов к занятиям по цитатам.
      Тот же код — если скрипт не проверил ни одной цитаты: «0 цитат,
      0 ошибок» — это не успех, а признак того, что лекции не найдены.

Рабочий скрипт ищет лекции в ``COURSE_REPO_DIR``, а без неё — в родителе
своей папки, то есть в корпусе, где лекций нет. Поэтому обёртка передаёт
``COURSE_REPO_DIR`` = корень этого репозитория (если он не задан явно).
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, ".."))
REPORT = os.path.join(REPO, "verification", "REPORT.md")
ROOT = os.environ.get("COURSE_CORPUS_ROOT")
if not ROOT:
    sys.stderr.write(
        "[tools] Установите COURSE_CORPUS_ROOT (каталог с txt/, index/, scripts/ корпуса).\n"
        "См. CORPUS.md в корне репозитория.\n")
    sys.exit(2)
SCRIPT = os.path.join(ROOT, "scripts", "verify_quotes.py")


def main():
    if not os.path.exists(SCRIPT):
        sys.stderr.write(
            f"[tools] корпус не найден: {SCRIPT}\n"
            "Проверить цитаты нечем. Это не значит, что цитаты неверны —\n"
            "значит, что корпус не установлен: make corpus-status\n"
            "См. CORPUS.md\n")
        return 2
    py = os.environ.get("COURSE_VENV_PY") or sys.executable
    exe = py if os.path.exists(py) else sys.executable
    env = dict(os.environ)
    env.setdefault("COURSE_REPO_DIR", REPO)
    before = report_mtime()
    code = subprocess.call([exe, SCRIPT] + sys.argv[1:], env=env)
    if code == 0 and env["COURSE_REPO_DIR"] == REPO and (
            report_mtime() == before or checked_quotes() == 0):
        sys.stderr.write(
            "[tools] проверено 0 цитат — это не успех: рабочий скрипт не нашёл\n"
            f"лекции курса или не записал отчёт в {REPORT}.\n")
        return 2
    return code


def report_mtime():
    try:
        return os.stat(REPORT).st_mtime_ns
    except OSError:
        return None


def checked_quotes():
    """Число проверенных цитат из отчёта курса (0, если отчёта нет)."""
    try:
        with open(REPORT, encoding="utf-8") as f:
            head = f.read(2000)
    except OSError:
        return 0
    m = re.search(r"Проверено цитат:\s*\*\*(\d+)\*\*", head)
    return int(m.group(1)) if m else 0


if __name__ == "__main__":
    sys.exit(main())
