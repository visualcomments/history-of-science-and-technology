#!/usr/bin/env python3
"""Запуск поиска по корпусу с дедупликацией выдачи и координатами в txt."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath


def _source_path(root, filename):
    # Индекс может содержать пути со старого компьютера, включая Windows.
    parts = PurePosixPath(filename.replace("\\", "/")).parts
    if "txt" in parts:
        parts = parts[parts.index("txt") + 1 :]
    elif len(parts) != 1:
        return None
    if not parts or ".." in parts:
        return None
    path = root.joinpath(*parts).resolve()
    return path if path.is_relative_to(root) else None


def _location(source, snippet):
    words = snippet.split()
    if not words:
        return None
    pattern = r"\s+".join(map(re.escape, words))
    matches = re.finditer(pattern, source)
    match = next(matches, None)
    if match is None or next(matches, None) is not None:
        return None
    start, end = match.span()
    return {
        "line_start": source.count("\n", 0, start) + 1,
        "line_end": source.count("\n", 0, end - 1) + 1,
        "char_start": start,
        "char_end": end,
    }


def _overlap(first, second):
    if not first or not second:
        return False
    if first in second or second in first:
        return first == second or min(len(first), len(second)) >= 60
    # Не считаем совпадение одного короткого оборота за повтор фрагмента.
    for size in range(min(len(first), len(second)), 59, -1):
        if first.endswith(second[:size]) or second.endswith(first[:size]):
            return True
    return False


def prepare_results(rows, root, limit):
    txt_root = (root / "txt").resolve()
    sources = {}
    kept = []
    for row in rows:
        filename = row.get("file") or ""
        chunk_id = row.get("chunk_id")
        snippet = row.get("text") or row.get("snippet") or ""
        normalized = " ".join(snippet.split())
        path = _source_path(txt_root, filename) if filename else None
        source_key = path or filename
        for item, previous_key, previous_text in kept:
            if not source_key or source_key != previous_key:
                continue
            if (chunk_id is not None and chunk_id == item.get("chunk_id")) or _overlap(
                normalized, previous_text
            ):
                if chunk_id is not None and chunk_id != item.get("chunk_id"):
                    overlaps = item.setdefault("overlapping_chunk_ids", [])
                    if chunk_id not in overlaps:
                        overlaps.append(chunk_id)
                break
        else:
            if len(kept) >= limit:
                continue
            if path is not None and path not in sources:
                try:
                    sources[path] = path.read_text(encoding="utf-8-sig")
                except (OSError, UnicodeError):
                    sources[path] = None
            source = sources.get(path)
            location = _location(source, snippet) if source is not None else None
            enriched = dict(row)
            if location is not None:
                enriched["location"] = location
            kept.append((enriched, source_key, normalized))
    return [item for item, _, _ in kept]


def _print_text(rows):
    if not rows:
        print("Подходящих фрагментов не найдено.")
    for row in rows:
        label = f"{row.get('file', '?')} · фрагмент #{row.get('chunk_id', '?')}"
        location = row.get("location")
        if location:
            first, last = location["line_start"], location["line_end"]
            label += f" · строка {first}" if first == last else f" · строки {first}–{last}"
        if "score" in row:
            label += f" · score={row['score']}"
        print(label)
        print(row.get("snippet") or row.get("text") or "")
        print()


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    root_value = os.environ.get("COURSE_CORPUS_ROOT")
    if not root_value:
        print("[tools] Установите COURSE_CORPUS_ROOT. См. CORPUS.md.", file=sys.stderr)
        return 2
    root = Path(root_value)
    script = root / "scripts" / "rag_search.py"
    if not script.is_file():
        print(f"[tools] скрипт корпуса не найден: {script}. См. CORPUS.md.", file=sys.stderr)
        return 2
    py = os.environ.get("COURSE_VENV_PY") or sys.executable
    command = [py if os.path.exists(py) else sys.executable, str(script)]
    if "-h" in argv or "--help" in argv:
        return subprocess.call(command + argv)

    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--json", action="store_true")
    options, backend_args = parser.parse_known_args(argv)
    if options.k < 1:
        parser.error("-k должен быть положительным")

    # Запрашиваем запас за один запуск модели, чтобы заполнить выдачу после дедупа.
    result = subprocess.run(
        command + ["-k", str(options.k * 4), "--json", *backend_args],
        stdout=subprocess.PIPE,
        encoding="utf-8",
    )
    if result.returncode:
        if result.stdout:
            print(result.stdout, end="")
        return result.returncode
    try:
        payload = json.loads(result.stdout)
        rows = payload.get("results") if isinstance(payload, dict) else payload
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("ожидался список результатов")
    except ValueError as exc:
        print(f"[tools] не удалось прочитать JSON поиска: {exc}", file=sys.stderr)
        return 2

    prepared = prepare_results(rows, root, options.k)
    if options.json:
        if isinstance(payload, dict):
            prepared = {**payload, "count": len(prepared), "results": prepared}
        print(json.dumps(prepared, ensure_ascii=False))
    else:
        _print_text(prepared)
    return 0


if __name__ == "__main__":
    sys.exit(main())
