# SPDX-License-Identifier: GPL-3.0-or-later
"""C3 — неуверенность: без страницы или локатора запись нельзя принять как факт."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

MODULE_ROOT = Path(__file__).resolve().parents[1]
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

from harness.core import value_confidence, validate_record  # noqa: E402


@pytest.fixture
def record() -> dict:
    fixture = MODULE_ROOT / "tests" / "fixtures" / "provenance_record.json"
    return json.loads(fixture.read_text(encoding="utf-8"))


def with_location(record: dict, location: str | None) -> dict:
    value = record["values"][0]
    if location is None:
        value.pop("source_ref", None)
    else:
        value["source_ref"] = {"location": location}
    return record


def accepted(record: dict) -> dict:
    record["validation"]["status"] = "accepted"
    return record


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("book.pdf#page=12", "high"),
        ("scan.txt#L3", "high"),
        ("paper.pdf#figure=2&axis=y&series=B&point=2", "high"),
        ("table.md#table=1", "high"),
        ("article.pdf#source.abstract", "low"),
        ("article.pdf#раздел 3", "low"),
        ("article.pdf", "low"),
        (None, "low"),
    ],
)
def test_confidence_follows_locator(record: dict, location, expected: str) -> None:
    assert value_confidence(with_location(record, location)["values"][0]) == expected


def test_accepted_record_with_point_locator_is_valid(record: dict) -> None:
    assert validate_record(accepted(with_location(record, "book.pdf#page=12"))) == []


def test_accepted_record_without_point_locator_requires_expert(record: dict) -> None:
    errors = validate_record(accepted(with_location(record, "article.pdf#source.abstract")))
    assert any("требуют проверки эксперта" in error for error in errors), errors
    assert any("values[0]" in error for error in errors), errors


def test_value_without_locator_stays_undetermined(record: dict) -> None:
    errors = validate_record(accepted(with_location(record, None)))
    assert any("source_ref.location" in error for error in errors), errors
    assert any("требуют проверки эксперта" in error for error in errors), errors


def test_uncertain_record_may_wait_for_expert(record: dict) -> None:
    pending = with_location(deepcopy(record), "article.pdf#source.abstract")
    pending["validation"]["status"] = "needs-expert"
    assert validate_record(pending) == []
