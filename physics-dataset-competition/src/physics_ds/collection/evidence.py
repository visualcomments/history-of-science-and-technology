# SPDX-License-Identifier: GPL-3.0-or-later
"""Локальная проверка текстового слоя источника после проверки прав."""

import re
import subprocess
from pathlib import Path

from ..extract.autofill import extract_conditions, extract_numbers
from .download import download_policy, fetch_candidate

_CAPTION = re.compile(
    r"^\s*(table|fig(?:ure)?\.?|таблица|рис(?:унок)?\.?)\s*[A-ZА-Я]?\d",
    re.IGNORECASE,
)
_TERM = re.compile(r"[^\W_]{3,}", re.UNICODE)
_HTML = re.compile(r"<!doctype\s+html|<html\b|<head\b|<body\b", re.IGNORECASE)


def _read_pages(path: Path) -> tuple[list[str], bool]:
    raw = path.read_bytes()
    if raw.startswith(b"%PDF-"):
        result = subprocess.run(
            ["pdftotext", "-layout", "-enc", "UTF-8", str(path.resolve()), "-"],
            capture_output=True,
            check=True,
            timeout=30,
        )
        return result.stdout.decode("utf-8").split("\f"), True
    text = raw.decode("utf-8-sig")
    if _HTML.search(text[:4096]) or "\x00" in text:
        raise ValueError("получен HTML или нет поддерживаемого текстового слоя")
    return [text], False


def _find_passages(pages: list[str], is_pdf: bool, query: str) -> list[dict]:
    terms = set(_TERM.findall(query.casefold()))
    matches: list[tuple[int, dict]] = []
    for page_number, page in enumerate(pages, 1):
        lines = page.splitlines()
        for index, line in enumerate(lines):
            caption = _CAPTION.match(line)
            numbers = extract_numbers(line)
            conditions = extract_conditions(line)
            # PDF layout сохраняет пробелы между колонками таблицы.
            columns = re.split(r"\s{2,}|\t|\|", line.strip())
            table_row = sum(bool(re.search(r"\d", col)) for col in columns) >= 2
            if not (caption or numbers or conditions or table_row):
                continue
            start = max(0, index - 1)
            end = min(len(lines), index + 3)
            snippet = "\n".join(lines[start:end]).strip()
            kinds = []
            if caption:
                kinds.append("caption")
            if table_row:
                kinds.append("possible_table_row")
            if numbers or conditions:
                kinds.append("measurement")
            hit = {
                "page": page_number if is_pdf else None,
                "line": index + 1,
                "snippet": snippet[:1000],
                "signals": kinds,
                "matched_terms": sorted(terms.intersection(_TERM.findall(snippet.casefold()))),
            }
            matches.append((len(hit["matched_terms"]), hit))
    matches.sort(key=lambda match: match[0], reverse=True)
    return [hit for _, hit in matches[:5]]


def attach_evidence(rows: list[dict], query: str, limit: int, out_dir: Path) -> None:
    """Обогатить до limit допустимых к загрузке кандидатов в порядке выдачи."""
    attempted = 0
    for row in rows:
        if attempted >= limit:
            break
        _, _, reason = download_policy(row)
        if reason:
            row["full_text_evidence"] = {"status": "blocked", "reason": reason}
            continue

        attempted += 1
        outcome = fetch_candidate(row, out_dir=out_dir)
        evidence = {"source": outcome.to_dict()}
        if outcome.status != "downloaded" or outcome.path is None:
            evidence.update(status="unavailable", reason=outcome.reason)
        else:
            try:
                pages, is_pdf = _read_pages(Path(outcome.path))
            except FileNotFoundError:
                evidence.update(status="unsupported", reason="файл или pdftotext недоступен")
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                evidence.update(status="unsupported", reason=str(exc))
            else:
                passages = _find_passages(pages, is_pdf, query)
                if not any(page.strip() for page in pages):
                    evidence.update(status="unsupported", reason="текстовый слой пуст")
                else:
                    status = "possible_evidence" if passages else "no_evidence_found"
                    evidence.update(status=status, passages=passages)
        row["full_text_evidence"] = evidence
