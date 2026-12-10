# SPDX-License-Identifier: GPL-3.0-or-later
"""Check agent answers against a reference measurement with an absolute tolerance."""

import json
from pathlib import Path
import sys

import pytest

MODULE_ROOT = Path(__file__).resolve().parents[1]
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

from harness.core import check_answer_against_expected  # noqa: E402


@pytest.fixture
def expected_length() -> dict:
    fixture = Path(__file__).parent / "fixtures" / "length_tolerance.json"
    return json.loads(fixture.read_text(encoding="utf-8"))["expected"]


def test_accepts_length_at_tolerance_limit(expected_length: dict) -> None:
    answer = {"values": [{"name": "length", "value": 100.5, "unit": "mm"}]}
    assert check_answer_against_expected(answer, expected_length) == []


def test_reports_length_outside_tolerance(expected_length: dict) -> None:
    answer = {"values": [{"name": "length", "value": 101, "unit": "mm"}]}
    errors = check_answer_against_expected(answer, expected_length)
    assert len(errors) == 1
    assert errors[0].startswith("constraint[0] 'length'.value:")
