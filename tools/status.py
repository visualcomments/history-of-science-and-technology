#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Status: reports what is available for the agent — repo layout, corpus presence
(COURSE_CORPUS_ROOT), RAG index, quote-verification state, and, importantly,
what is NOT available. A status tool that only prints what exists teaches the
agent to assume the rest is fine.

Publication state is read from the manifests (index-manifest.json,
corpus-manifest.json), not hard-coded: "published, but not installed here" and
"not published at all" need different actions, and an outdated hint is worse
than none.

Each make target is reported against the file it actually runs:
  make search -> <root>/index/config.json + <root>/scripts/rag_search.py
                 + numpy и fastembed в COURSE_VENV_PY (или текущем python)
  make verify -> <root>/txt/*.txt          + <root>/scripts/verify_quotes.py
  make serve  -> <root>/index/config.json + <root>/scripts/rag_api.py

Usage:  python tools/status.py
Exit:   0 — corpus complete; 1 — corpus incomplete; 2 — COURSE_CORPUS_ROOT unset.
"""
import glob
import json
import os
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, ".."))

INDEX_MANIFEST = "index-manifest.json"
TEXTS_MANIFEST = "corpus-manifest.json"
# Пакеты, которые импортирует <root>/scripts/rag_search.py из index.zip.
SEARCH_MODULES = ("numpy", "fastembed")
WITHOUT_CORPUS = ("make session n=NN, make assignment n=NN, make order, "
                  "syllabus.md, lectures/, citations.md, verification/REPORT.md")


def load_json(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def publication(name):
    """(published, version, host) for a manifest in the repo root.

    Published means: the archive has both a url and a sha256 — exactly what
    tools/corpus_fetch.py needs to download and verify it.
    """
    data = load_json(os.path.join(REPO, name)) or {}
    archive = data.get("archive") or {}
    url = (archive.get("url") or "").strip()
    published = bool(url and (archive.get("sha256") or "").strip())
    version = data.get("index_version") or data.get("version")
    host = url.split("/")[2] if url.count("/") >= 2 else None
    return published, version, host


def search_python():
    """Интерпретатор, которым tools/rag_search.py запускает поиск."""
    py = os.environ.get("COURSE_VENV_PY") or sys.executable
    return py if os.path.exists(py) else sys.executable


def missing_modules(python, modules=SEARCH_MODULES):
    """Какие из modules не импортируются в python (без импорта самих пакетов)."""
    code = ("import importlib.util, sys; "
            "print(' '.join(m for m in sys.argv[1:] if importlib.util.find_spec(m) is None))")
    try:
        out = subprocess.run([python, "-c", code, *modules], text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=60, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return list(modules)
    return out.split()


def corpus_state(root):
    """What is installed under root (root may be None)."""
    if not root:
        return {"root": None, "txt": 0, "index": None, "search_deps": [],
                "rag_search": False, "verify_quotes": False, "rag_api": False}
    cfg = os.path.join(root, "index", "config.json")
    scripts = os.path.join(root, "scripts")
    return {
        "root": root,
        "txt": len(glob.glob(os.path.join(root, "txt", "*.txt"))),
        "index": (load_json(cfg) or {}) if os.path.exists(cfg) else None,
        "rag_search": os.path.exists(os.path.join(scripts, "rag_search.py")),
        "verify_quotes": os.path.exists(os.path.join(scripts, "verify_quotes.py")),
        "rag_api": os.path.exists(os.path.join(scripts, "rag_api.py")),
        "search_deps": missing_modules(search_python()),
    }


def missing(state, index_pub, texts_pub):
    """Lines for «Чего сейчас нет»: what is missing and what to do about it."""
    out = []
    fetch_hint = ("export COURSE_CORPUS_ROOT=<папка>" if not state["root"] else None)
    if not state["root"]:
        out.append("корпус:              НЕ НАСТРОЕН — не задан COURSE_CORPUS_ROOT")

    def how(published):
        if published:
            steps = [fetch_hint, "make corpus-fetch"]
            return "скачать: " + " && ".join(s for s in steps if s)
        return ("в манифесте нет ссылки — сообщите сопровождающему курса "
                "(свою ссылку не подставлять)")

    if state["index"] is None or not state["rag_search"]:
        why = "нет индекса" if state["index"] is None else "нет scripts/rag_search.py"
        out.append(f"семантический поиск: НЕДОСТУПЕН ({why}); {how(index_pub)}")
    elif state["search_deps"]:
        deps = " ".join(state["search_deps"])
        out.append(f"семантический поиск: НЕДОСТУПЕН (нет пакетов: {deps}); "
                   f"pip install {deps} — в окружение COURSE_VENV_PY или текущий python")
    if not state["txt"] or not state["verify_quotes"]:
        if not state["txt"]:
            why, fix = "нет txt/*.txt", how(texts_pub)
        else:
            why, fix = "нет scripts/verify_quotes.py", f"скрипт входит в архив индекса, {how(index_pub)}"
        out.append(f"проверка цитат:      НЕДОСТУПНА ({why}); {fix}")
    if state["root"] and not state["rag_api"]:
        out.append("RAG-API (make serve): НЕДОСТУПЕН — нет scripts/rag_api.py "
                   "(в опубликованные архивы не входит)")
    return out


def main():
    root = os.environ.get("COURSE_CORPUS_ROOT") or None

    print("== Репозиторий курса ==")
    print(f"repo root: {REPO}")
    lecs = sorted(glob.glob(os.path.join(REPO, "lectures", "*.md")))
    print(f"занятий: {len(lecs)}")
    report = os.path.join(REPO, "verification", "REPORT.md")
    if os.path.exists(report):
        with open(report, encoding="utf-8") as f:
            for line in f.read().splitlines()[:4]:
                print("  " + line)
    sy = load_json(os.path.join(REPO, "syllabus.json"))
    if sy:
        print(f"syllabus.json: {sy['meta']['sessions_total']} занятий, "
              f"модулей: {len(sy['modules'])}")

    index_pub, index_ver, index_host = publication(INDEX_MANIFEST)
    texts_pub, texts_ver, texts_host = publication(TEXTS_MANIFEST)
    print()
    print("== Публикация корпуса (по манифестам) ==")
    for label, name, pub, ver, host in (
        ("индекс", INDEX_MANIFEST, index_pub, index_ver, index_host),
        ("тексты", TEXTS_MANIFEST, texts_pub, texts_ver, texts_host),
    ):
        state = f"опубликован{'ы' if label == 'тексты' else ''}" if pub else "НЕ опубликован"
        details = f" (версия {ver}, {host})" if pub else f" — в {name} нет url/sha256"
        print(f"{label}: {state}{details}")

    state = corpus_state(root)
    print()
    print("== Локальный корпус ==")
    if root:
        print(f"корпус root: {root}")
        print(f"txt файлов: {state['txt']}")
        if state["index"] is not None:
            c = state["index"]
            print(f"RAG-индекс: {c.get('n_chunks')} чанков, {c.get('n_files')} файлов, "
                  f"backend: {c.get('backend')}")
        else:
            print("RAG-индекс: НЕ НАЙДЕН")
        for script in ("rag_search", "verify_quotes", "rag_api"):
            print(f"scripts/{script}.py: {'есть' if state[script] else 'нет'}")
        deps = state["search_deps"]
        print(f"пакеты поиска ({' '.join(SEARCH_MODULES)}): "
              f"{'есть' if not deps else 'нет ' + ' '.join(deps)}")
    else:
        print("не настроен: установите COURSE_CORPUS_ROOT (см. CORPUS.md)")

    # --- чего НЕТ: говорим прямо, иначе агент считает отсутствующее рабочим ---
    print()
    print("== Чего сейчас нет ==")
    gaps = missing(state, index_pub, texts_pub)
    for line in gaps or ["(ничего — корпус полный)"]:
        print("  " + line)
    print()
    print("  что доступно без корпуса: " + WITHOUT_CORPUS)

    if not root:
        return 2
    complete = state["index"] is not None and state["txt"] and state["rag_search"] \
        and state["verify_quotes"] and not state["search_deps"]
    return 0 if complete else 1


if __name__ == "__main__":
    sys.exit(main())
