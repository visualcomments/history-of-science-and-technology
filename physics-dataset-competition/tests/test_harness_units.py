# SPDX-License-Identifier: GPL-3.0-or-later
"""C2 — единицы: сравнение по каноническому обозначению без потери исходного.

«5 МПа» и «5 MPa» — одна и та же единица, «кПа» и «Па» — разные. Проверка
сравнивает канонические обозначения, но исходное значение единицы в записи
не переписывает: эксперт видит то, что было в источнике.
"""

from __future__ import annotations

from pathlib import Path
import sys

MODULE_ROOT = Path(__file__).resolve().parents[1]
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

from harness.core import check_answer_against_expected, normalize_unit  # noqa: E402


EXPECTED = {
    "constraints": [
        {"name": "предел прочности", "value": 400.0, "unit": "МПа", "tolerance": 0.0},
        {"name": "скорость", "value": 6.0, "unit": "м/с", "tolerance": 0.0},
    ]
}


def answer(strength_unit: str, speed_unit: str) -> dict:
    return {
        "values": [
            {"name": "предел прочности", "value": 400.0, "unit": strength_unit},
            {"name": "скорость", "value": 6.0, "unit": speed_unit},
        ]
    }


def test_same_unit_in_other_script_is_accepted() -> None:
    assert check_answer_against_expected(answer("MPa", "m/s"), EXPECTED) == []


def test_whitespace_and_case_do_not_matter() -> None:
    assert check_answer_against_expected(answer(" мпа ", "М/С "), EXPECTED) == []


def test_different_prefix_is_still_rejected() -> None:
    errors = check_answer_against_expected(answer("кПа", "м/с"), EXPECTED)
    assert len(errors) == 1 and "unit" in errors[0], errors


def test_original_unit_spelling_is_preserved() -> None:
    checked = answer("MPa", "М/С")
    assert check_answer_against_expected(checked, EXPECTED) == []
    # Сравнение нормализует единицу только у себя, запись остаётся как в источнике.
    assert [value["unit"] for value in checked["values"]] == ["MPa", "М/С"]


def test_unknown_unit_is_compared_as_is() -> None:
    assert normalize_unit("чего-то") == "чего-то"
    errors = check_answer_against_expected(answer("MPa", "км/ч"), EXPECTED)
    assert len(errors) == 1 and "км/ч" in errors[0], errors
