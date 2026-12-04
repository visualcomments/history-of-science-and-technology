# SPDX-License-Identifier: GPL-3.0-or-later
"""P11: compare extracted measurements with synthetic text references."""

import json
import re
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
SRC = TESTS.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from physics_ds.extract.autofill import extract_numbers  # noqa: E402

CASES = json.loads((TESTS / "fixtures" / "extraction_quality.json").read_text(encoding="utf-8"))


def check_measurement(text, expected):
    proposals = extract_numbers(text)
    assert len(proposals) == 1, f"Expected one measurement, got {len(proposals)}: {proposals}"
    actual = proposals[0].copy()

    # Autofill exposes context only. Require one unambiguous page marker in it.
    pages = re.findall(r"\[p\.\s*(\d+)\]", actual.get("context") or "")
    actual["locator"] = int(pages[0]) if len(pages) == 1 else None

    lines = []
    matches = []
    for field in ("name", "value", "unit", "locator"):
        want, got = expected[field], actual.get(field)
        matches.append(want == got)
        status = "OK" if want == got else "DIFF"
        lines.append(f"{field} {status}: expected={want!r}, actual={got!r}")

    report = "\n".join(lines)
    print(report)
    if not all(matches):
        raise AssertionError(report)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["expected"]["name"])
def test_extraction_quality(case):
    check_measurement(case["text"], case["expected"])


def test_wrong_unit_is_reported_separately():
    case = next(case for case in CASES if case["expected"]["name"] == "speed")
    with pytest.raises(AssertionError) as error:
        check_measurement(case["text"], {**case["expected"], "unit": "km/h"})

    report = str(error.value)
    assert "unit DIFF: expected='km/h', actual='m/s'" in report
    for field in ("name", "value", "locator"):
        assert f"{field} OK:" in report
