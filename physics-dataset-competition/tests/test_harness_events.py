# SPDX-License-Identifier: GPL-3.0-or-later
"""P07: журнал запуска агентского харнесса (--events / --report).

Проверяют:
  * структуру событий (stage, status, reason);
  * маскирование секретов и e-mail в итоговых JSONL/JSON;
  * успешный и неуспешный прогоны с точными кодами завершения;
  * сохранение полезной диагностики;
  * обратную совместимость cmd_replay / cmd_report.

Сеть, реальные секреты и внешние сервисы не используются.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pytest

MODULE_ROOT = Path(__file__).resolve().parents[1]
HARNESS = MODULE_ROOT / "harness"
for _p in (str(HARNESS),):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from core import redact_text, redact_tree  # noqa: E402
from run import (  # noqa: E402
    EXIT_OK,
    EXIT_VALIDATION,
    cmd_report,
    cmd_replay,
    cmd_run,
)

FIXTURES = MODULE_ROOT / "tests" / "fixtures"

SECRET = "hf_testtoken12345678"
EMAIL = "agent@example.com"


def _ns(tmp_path: Path, cases: str, responses: str, events: str, report: str) -> argparse.Namespace:
    return argparse.Namespace(
        cases=cases,
        responses=responses,
        max_rounds=3,
        timeout=30.0,
        max_output_bytes=512 * 1024,
        events=events,
        report=report,
        json=False,
    )


def _read_events(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


# --- успешный запуск -------------------------------------------------------

def test_successful_run_writes_events(tmp_path, capsys):
    events_path = tmp_path / "events.jsonl"
    report_path = tmp_path / "report.json"
    captured = capsys.readouterr()
    rc = cmd_run(_ns(
        tmp_path,
        str(FIXTURES / "harness_case_success.jsonl"),
        str(FIXTURES / "harness_responses_success.jsonl"),
        str(events_path),
        str(report_path),
    ))
    _ = captured.out + captured.err
    assert rc == EXIT_OK

    assert events_path.is_file()
    assert report_path.is_file()

    events = _read_events(events_path)
    assert events, "журнал событий не должен быть пустым"
    kinds = {e.get("kind") for e in events}
    assert "case_result" in kinds, kinds
    assert "round" in kinds, kinds

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert "summary" in report
    assert "cases" in report


def test_event_structure_success(tmp_path):
    events_path = tmp_path / "events.jsonl"
    report_path = tmp_path / "report.json"
    rc = cmd_run(_ns(
        tmp_path,
        str(FIXTURES / "harness_case_success.jsonl"),
        str(FIXTURES / "harness_responses_success.jsonl"),
        str(events_path),
        str(report_path),
    ))
    assert rc == EXIT_OK

    events = _read_events(events_path)
    for event in events:
        assert isinstance(event.get("stage"), str) and event["stage"], event
        assert event.get("status") in ("ok", "failed", "error"), event
        assert isinstance(event.get("reason"), str) and event["reason"], event

    case_results = [e for e in events if e["kind"] == "case_result"]
    assert case_results, "ожидалось событие case_result"
    cr = case_results[0]
    assert cr["stage"] == "case_result"
    assert cr["status"] == "ok"
    assert cr["reason"] == "все автопроверки пройдены"

    rounds = [e for e in events if e["kind"] == "round"]
    assert rounds, "ожидалось событие round"
    r = rounds[0]
    assert r["stage"] == "round"
    assert r["status"] == "ok"
    assert r["reason"] == "автопроверка пройдена"


# --- неуспешный запуск -----------------------------------------------------

def test_failed_run_writes_events(tmp_path):
    events_path = tmp_path / "events.jsonl"
    report_path = tmp_path / "report.json"
    rc = cmd_run(_ns(
        tmp_path,
        str(FIXTURES / "harness_case_failure.jsonl"),
        str(FIXTURES / "harness_responses_failure.jsonl"),
        str(events_path),
        str(report_path),
    ))
    assert rc == EXIT_VALIDATION

    events = _read_events(events_path)
    assert events, "журнал событий не должен быть пустым при неудаче"
    kinds = {e.get("kind") for e in events}
    assert "case_result" in kinds
    assert "round" in kinds

    case_results = [e for e in events if e["kind"] == "case_result"]
    assert case_results
    cr = case_results[0]
    assert cr["stage"] == "case_result"
    assert cr["status"] == "failed"
    assert isinstance(cr["reason"], str) and cr["reason"], "причина неудачи не пуста"

    rounds = [e for e in events if e["kind"] == "round"]
    assert rounds
    for r in rounds:
        assert r["stage"] == "round"
        assert r["status"] == "failed", r
        assert isinstance(r["reason"], str) and r["reason"], r


# --- секреты и e-mail ------------------------------------------------------

def test_secret_and_email_not_leaked(tmp_path):
    events_path = tmp_path / "events.jsonl"
    report_path = tmp_path / "report.json"
    rc = cmd_run(_ns(
        tmp_path,
        str(FIXTURES / "harness_case_success.jsonl"),
        str(FIXTURES / "harness_responses_success.jsonl"),
        str(events_path),
        str(report_path),
    ))
    assert rc == EXIT_OK

    events_text = events_path.read_text(encoding="utf-8")
    report_text = report_path.read_text(encoding="utf-8")

    assert SECRET not in events_text
    assert EMAIL not in events_text
    assert SECRET not in report_text
    assert EMAIL not in report_text
    # маска действительно применялась (секрет был в ответе агента)
    assert "[REDACTED]" in events_text

    events = _read_events(events_path)
    rounds = [e for e in events if e["kind"] == "round"]
    assert rounds
    answer = rounds[0].get("answer")
    assert answer is not None
    diag = answer.get("diagnostics")
    assert diag is not None
    assert diag.get("token") == "[REDACTED]"
    assert diag.get("contact") == "[REDACTED]"


def test_useful_diagnostics_preserved(tmp_path):
    events_path = tmp_path / "events.jsonl"
    report_path = tmp_path / "report.json"
    rc = cmd_run(_ns(
        tmp_path,
        str(FIXTURES / "harness_case_failure.jsonl"),
        str(FIXTURES / "harness_responses_failure.jsonl"),
        str(events_path),
        str(report_path),
    ))
    assert rc == EXIT_VALIDATION

    events = _read_events(events_path)
    rounds = [e for e in events if e["kind"] == "round"]
    assert rounds
    r = rounds[0]
    assert isinstance(r.get("errors"), list) and r["errors"], r
    assert isinstance(r.get("feedback"), str) and r["feedback"], r
    combined = " ".join(r["errors"]) + " " + r["feedback"]
    assert "ожидалось 99" in combined, combined


def test_redaction_covers_nested_errors_and_keys():
    blob = {
        "errors": [f"утечка {SECRET} и {EMAIL}"],
        "nested": {"deep": {"token": SECRET, "contact": EMAIL}},
    }
    cleaned = redact_tree(blob)
    serialized = json.dumps(cleaned, ensure_ascii=False)
    assert SECRET not in serialized
    assert EMAIL not in serialized
    assert "[REDACTED]" in serialized


# --- секреты в ключах словарей ----------------------------------------------

def test_secret_keys_not_leaked_in_events(tmp_path):
    """Секреты в качестве ключей вложенного словаря answer не утекают в JSONL."""
    events_path = tmp_path / "events.jsonl"
    report_path = tmp_path / "report.json"
    rc = cmd_run(_ns(
        tmp_path,
        str(FIXTURES / "harness_case_success.jsonl"),
        str(FIXTURES / "harness_responses_secret_keys.jsonl"),
        str(events_path),
        str(report_path),
    ))
    assert rc == EXIT_OK

    events_text = events_path.read_text(encoding="utf-8")
    report_text = report_path.read_text(encoding="utf-8")

    assert SECRET not in events_text
    assert EMAIL not in events_text
    assert SECRET not in report_text
    assert EMAIL not in report_text
    assert "[REDACTED]" in events_text

    events = _read_events(events_path)
    rounds = [e for e in events if e["kind"] == "round"]
    assert rounds
    answer = rounds[0].get("answer")
    assert answer is not None
    diagnostics = answer.get("diagnostics")
    assert diagnostics is not None
    # Ключи-секреты заменены на [REDACTED] / [REDACTED_1] и т.п.
    assert "hf_testtoken12345678" not in json.dumps(diagnostics, ensure_ascii=False)
    assert "agent@example.com" not in json.dumps(diagnostics, ensure_ascii=False)
    assert any(k == "[REDACTED]" or k.startswith("[REDACTED_") for k in diagnostics.keys())
    # Обычные ключи сохранены
    assert "values" in answer


# --- секреты в build_report (errors) ----------------------------------------

def test_build_report_redacts_secrets_in_errors(tmp_path):
    """Секреты в HarnessResult.errors замаскированы в report.json, диагностика сохранена."""
    events_path = tmp_path / "events.jsonl"
    report_path = tmp_path / "report.json"
    rc = cmd_run(_ns(
        tmp_path,
        str(FIXTURES / "harness_case_failure.jsonl"),
        str(FIXTURES / "harness_responses_report_secret.jsonl"),
        str(events_path),
        str(report_path),
    ))
    assert rc == EXIT_VALIDATION

    report_text = report_path.read_text(encoding="utf-8")
    assert SECRET not in report_text
    assert EMAIL not in report_text
    assert "[REDACTED]" in report_text

    report = json.loads(report_text)
    cases = report["cases"]
    assert cases, "отчёт не пуст"
    case_errors = cases[0]["errors"]
    assert case_errors, "ошибки валидации présentes в отчёте"
    combined = " ".join(case_errors)
    assert SECRET not in combined
    assert EMAIL not in combined
    assert "[REDACTED]" in combined
    # Полезная диагностика сохранена (ожидаемое значение 99 из 케이са)
    assert "ожидалось 99" in combined


# --- обратная совместимость replay / report --------------------------------

def test_replay_deterministic_with_secrets(tmp_path, capsys):
    events_path = tmp_path / "events.jsonl"
    report_path = tmp_path / "report.json"
    rc = cmd_run(_ns(
        tmp_path,
        str(FIXTURES / "harness_case_success.jsonl"),
        str(FIXTURES / "harness_responses_success.jsonl"),
        str(events_path),
        str(report_path),
    ))
    assert rc == EXIT_OK

    replay_rc = cmd_replay(argparse.Namespace(
        cases=str(FIXTURES / "harness_case_success.jsonl"),
        baseline=str(report_path),
        responses=str(FIXTURES / "harness_responses_success.jsonl"),
        command=None,
        max_rounds=3,
        timeout=30.0,
        max_output_bytes=512 * 1024,
        json=False,
    ))
    _ = capsys.readouterr()
    assert replay_rc == EXIT_OK, "повторный запуск должен совпадать с эталоном"

    # отчёт仍可 читается командой report
    report_rc = cmd_report(argparse.Namespace(report=str(report_path), json=False))
    _ = capsys.readouterr()
    assert report_rc == EXIT_OK


def test_replay_detects_real_differences(tmp_path, capsys):
    """Replay обнаруживает реальные различия результатов валидации."""
    # 1. Реальный успешный запуск → эталонный отчёт с passed=True
    events_path = tmp_path / "events.jsonl"
    report_path = tmp_path / "report.json"
    rc = cmd_run(_ns(
        tmp_path,
        str(FIXTURES / "harness_case_success.jsonl"),
        str(FIXTURES / "harness_responses_success.jsonl"),
        str(events_path),
        str(report_path),
    ))
    assert rc == EXIT_OK

    # 2. Формируем эталон с иным результатом (passed=False) — реальное различие
    import json as _json
    baseline_path = tmp_path / "baseline_diff.json"
    real_report = _json.loads(report_path.read_text(encoding="utf-8"))
    baseline_report = dict(real_report)
    baseline_report["summary"] = dict(real_report["summary"], passed=0, failed=1, pass_rate=0.0)
    baseline_report["cases"] = [
        {**c, "passed": False} for c in real_report["cases"]
    ]
    baseline_path.write_text(_json.dumps(baseline_report, ensure_ascii=False, indent=2))

    # 3. Replay с этим эталоном должен обнаружить различие
    replay_rc = cmd_replay(argparse.Namespace(
        cases=str(FIXTURES / "harness_case_success.jsonl"),
        baseline=str(baseline_path),
        responses=str(FIXTURES / "harness_responses_success.jsonl"),
        command=None,
        max_rounds=3,
        timeout=30.0,
        max_output_bytes=512 * 1024,
        json=False,
    ))
    _ = capsys.readouterr()
    assert replay_rc == EXIT_VALIDATION, "replay должен обнаружить реальное различие"
