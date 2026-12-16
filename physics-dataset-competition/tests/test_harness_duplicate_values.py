# SPDX-License-Identifier: GPL-3.0-or-later
"""Повтор имени величины в ответе агента — ошибка, а не выбор первого значения."""

from __future__ import annotations

from pathlib import Path
import sys

MODULE_ROOT = Path(__file__).resolve().parents[1]
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

from harness.core import check_answer_against_expected  # noqa: E402


EXPECTED = {"constraints": [{"name": "длина", "value": 20.0, "unit": "мм"}]}


def test_single_value_passes() -> None:
    answer = {"values": [{"name": "длина", "value": 20.0, "unit": "мм"}]}
    assert check_answer_against_expected(answer, EXPECTED) == []


def test_duplicate_name_is_rejected_even_if_one_value_is_right() -> None:
    answer = {
        "values": [
            {"name": "длина", "value": 2.0, "unit": "мм"},
            {"name": "длина", "value": 20.0, "unit": "мм"},
        ]
    }
    errors = check_answer_against_expected(answer, EXPECTED)
    duplicates = [error for error in errors if "несколько раз" in error]
    assert len(duplicates) == 1, errors


def test_duplicate_name_does_not_hide_a_wrong_value() -> None:
    answer = {
        "values": [
            {"name": "длина", "value": 2.0, "unit": "мм"},
            {"name": "длина", "value": 20.0, "unit": "мм"},
        ]
    }
    # Первое значение неверное — проверка обязана это показать, а не подменить его вторым.
    errors = check_answer_against_expected(answer, EXPECTED)
    assert any("ожидалось 20.0" in error for error in errors), errors
