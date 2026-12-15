# SPDX-License-Identifier: GPL-3.0-or-later
"""B4. Проверка точки графика по записанному ответу агента."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

MODULE_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = MODULE_ROOT / "tests" / "fixtures" / "graph_case.json"


@pytest.fixture
def graph_case() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def run_graph_case(
    tmp_path: Path, case: dict, value: int, unit: str
) -> tuple[int, dict, dict]:
    source = FIXTURE.relative_to(MODULE_ROOT.parent).as_posix()
    point = {
        "name": "speed",
        "value": value,
        "unit": unit,
        "source_ref": {"location": f"{source}#figure=2&axis=y&series=B&point=2"},
    }
    # CLI принимает по одному кейсу и ответу на строку JSONL.
    cases = tmp_path / "cases.jsonl"
    responses = tmp_path / "responses.jsonl"
    events = tmp_path / "events.jsonl"
    cases.write_text(json.dumps(case) + "\n", encoding="utf-8")
    responses.write_text(json.dumps({"values": [point]}) + "\n", encoding="utf-8")
    proc = subprocess.run(
        [
            sys.executable,
            str(MODULE_ROOT / "harness" / "run.py"),
            "run",
            str(cases),
            "--responses",
            str(responses),
            "--events",
            str(events),
            "--max-rounds",
            "1",
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode in (0, 1) and events.is_file(), proc.stderr
    log = [json.loads(line) for line in events.read_text(encoding="utf-8").splitlines()]
    result = next(event for event in log if event["kind"] == "case_result")
    attempt = next(event for event in log if event["kind"] == "round")
    return proc.returncode, result, attempt


def test_graph_point_keeps_location_for_review(tmp_path, graph_case):
    excerpt = graph_case["source"]["excerpt"].encode("utf-8")
    assert hashlib.sha256(excerpt).hexdigest() == graph_case["provenance"]["sha256"]
    code, result, attempt = run_graph_case(tmp_path, graph_case, 6, "m/s")

    assert code == 0, attempt["errors"]
    assert result["passed"]
    assert result["needs_expert_approval"]
    expected = graph_case["expected"]["constraints"][0]["source_ref"]["location"]
    assert attempt["answer"]["values"][0]["source_ref"]["location"] == expected


@pytest.mark.parametrize(
    ("value", "unit", "field"),
    [
        pytest.param(4, "m/s", "value", id="series-A"),
        pytest.param(12, "m/s", "value", id="next-point"),
        pytest.param(2, "s", "unit", id="x-axis"),
    ],
)
def test_wrong_graph_reading_is_rejected(tmp_path, graph_case, value, unit, field):
    code, result, attempt = run_graph_case(tmp_path, graph_case, value, unit)

    assert code == 1
    assert not result["passed"]
    assert any(f".{field}" in error for error in attempt["errors"]), attempt["errors"]
