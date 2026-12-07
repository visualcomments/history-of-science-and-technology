"""Проверки CLI поиска с подставным индексом и настоящими файлами txt."""

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "tools" / "rag_search.py"


def _run(root, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "запрос", "-k", "2", *args],
        env={**os.environ, "COURSE_CORPUS_ROOT": str(root), "COURSE_VENV_PY": sys.executable},
        check=True,
        text=True,
        capture_output=True,
    ).stdout


def test_rag_cli_deduplicates_and_locates_unique_passages(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    txt = tmp_path / "txt"
    txt.mkdir()
    overlap = ("Повторяемая часть абзаца содержит существенный фрагмент исходного текста. "
               "Её индекс захватывает дважды.")
    first = f"Начало абзаца. {overlap}"
    second = f"{overlap} Продолжение абзаца."
    (txt / "source.txt").write_text(
        f"Вступление.\n{first}\nПродолжение абзаца.\n", encoding="utf-8"
    )
    (txt / "other.txt").write_text("Первый раздел.\n\nНезависимый фрагмент.\n", encoding="utf-8")
    (scripts / "rag_search.py").write_text(
        "import json, sys\n"
        "assert sys.argv[sys.argv.index('-k') + 1] == '8' and '--json' in sys.argv\n"
        f"rows = {repr([{'file': 'txt/source.txt', 'chunk_id': 3, 'snippet': first},
                        {'file': 'source.txt', 'chunk_id': 4, 'snippet': second},
                        {'file': 'other.txt', 'chunk_id': 1, 'snippet': 'Независимый фрагмент.'}])}\n"
        "print(json.dumps({'query': 'запрос', 'count': 3, 'results': rows}))\n",
        encoding="utf-8",
    )
    payload = json.loads(_run(tmp_path, "--json"))
    assert payload["count"] == 2
    best, other = payload["results"]
    assert best["chunk_id"] == 3 and best["overlapping_chunk_ids"] == [4]
    assert best["location"]["line_start"] == 2
    assert other["location"]["line_start"] == 3
    assert "фрагмент #1 · строка 3" in _run(tmp_path)


def test_rag_cli_keeps_chunk_without_guessing_ambiguous_line(tmp_path):
    (tmp_path / "txt").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "txt" / "repeat.txt").write_text("Заголовок\nЗаголовок\n", encoding="utf-8")
    (tmp_path / "scripts" / "rag_search.py").write_text(
        'import json\nprint(json.dumps([{"file": "repeat.txt", "chunk_id": 1, "text": "Заголовок"}]))\n',
        encoding="utf-8",
    )
    (row,) = json.loads(_run(tmp_path, "--json"))
    assert row["chunk_id"] == 1
    assert "location" not in row
