# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the feedback and correction loop with two recorded agent answers."""

from hashlib import sha256
from pathlib import Path
import sys

HARNESS_DIR = Path(__file__).resolve().parents[1] / "harness"
if str(HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(HARNESS_DIR))

from adapters import RecordingAdapter  # noqa: E402
from core import run_case  # noqa: E402


def test_agent_receives_feedback_and_corrects_length() -> None:
    excerpt = "table-1#row-1 | length | 20 mm"
    case = {
        "case_id": "length-correction",
        "schema_version": "1.0.0",
        "domain": "STR",
        "source": {
            "source_type": "dataset",
            "title": "Synthetic length table",
            "excerpt": excerpt,
            "rights": {
                "reusable": True,
                "redistributable": True,
                "basis": "Synthetic example authored for this test",
            },
        },
        "prompt": "Extract the length in millimetres from row 1.",
        "expected": {
            "constraints": [{
                "name": "length",
                "value": 20,
                "unit": "mm",
                "source_ref": {"location": "table-1#row-1"},
            }],
        },
        "expert_notes": "",
        "provenance": {"method": "synthetic", "sha256": sha256(excerpt.encode()).hexdigest()},
        "split": "test",
        "license": "GPL-3.0-or-later",
    }
    initial = {"values": [{"name": "length", "value": 2, "unit": "mm"}]}
    corrected = {"values": [{"name": "length", "value": 20, "unit": "mm"}]}
    adapter = RecordingAdapter([initial, corrected])

    result = run_case(case, adapter, max_rounds=3)

    assert adapter.calls_made == 2
    first, second = result.rounds
    assert first.answer == initial
    assert len(first.errors) == 1
    assert "'length'.value" in first.errors[0]
    assert first.errors[0] in first.feedback
    retry_context = adapter.calls[1]["context"]
    assert retry_context["errors"] == first.errors
    assert retry_context["feedback"] == first.feedback
    assert second.errors == []
    assert result.final_answer == corrected
    assert result.passed
    assert result.needs_expert_approval
