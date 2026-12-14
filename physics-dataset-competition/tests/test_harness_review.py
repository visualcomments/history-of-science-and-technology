# SPDX-License-Identifier: GPL-3.0-or-later
"""P15: решение эксперта и состав выгрузки записей без обращения к сети."""

import json
import sys
from pathlib import Path

import pytest

MODULE_ROOT = Path(__file__).resolve().parents[1]
for path in (MODULE_ROOT, MODULE_ROOT / "src"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from harness import core, run  # noqa: E402
from physics_ds.publish import hf  # noqa: E402

CHECKED_AT = "2026-10-24T10:00:00Z"


@pytest.fixture
def candidate() -> dict:
    path = MODULE_ROOT / "tests" / "fixtures" / "provenance_record.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["conditions"] = {"Re": 3000000, "Ma": 0.2, "alpha": 4.0}
    record["validation"]["notes"] = "Предложение агента"
    return record


def review(record: dict, decision: str, comment: str, reviewer: str = "expert") -> dict:
    return core.review_record(
        record,
        decision=decision,
        comment=comment,
        reviewer_role_id=reviewer,
        checked_at=CHECKED_AT,
    )


def test_approve_keeps_expert_comment_and_source(candidate, tmp_path, capsys):
    path = tmp_path / "candidate.json"
    path.write_text(json.dumps(candidate), encoding="utf-8")
    comment = "Скорость 12 м/с совпадает с источником."
    assert run.main([
        "review", "approve", str(path), "--comment", comment,
        "--reviewer-role-id", "expert", "--checked-at", CHECKED_AT,
    ]) == 0
    accepted = json.loads(capsys.readouterr().out)
    assert accepted["validation"] == {
        "status": "accepted",
        "checked_by_role_id": "expert",
        "checked_at": CHECKED_AT,
        "notes": comment,
    }
    assert accepted["values"] == candidate["values"]
    assert core.validate_record(accepted) == []
    assert json.loads(path.read_text(encoding="utf-8")) == candidate


def test_reject_preserves_reason_and_blocks_empty_export(candidate, tmp_path, capsys):
    candidate["values"][0]["value"] = 21
    reason = "В источнике указано 12 м/с."
    rejected = review(candidate, "reject", reason)
    assert rejected["validation"]["status"] == "rejected"
    path = tmp_path / "reviews.jsonl"
    path.write_text(json.dumps(rejected) + "\n", encoding="utf-8")
    assert hf.main(["--records", str(path), "--dry-run"]) == 1
    output = capsys.readouterr()
    assert not output.out
    assert "нет записей" in json.loads(output.err)["error"]
    assert json.loads(path.read_text(encoding="utf-8"))["validation"]["notes"] == reason


def test_agent_cannot_replace_expert_comment(candidate):
    agent = candidate["provenance"]["agent_role_id"]
    candidate["provenance"]["agent_role_id"] = f" {agent} "
    with pytest.raises(ValueError, match="агент"):
        review(candidate, "approve", "Всё верно", reviewer=agent)
    rejected = review(candidate, "reject", "Неверная единица")
    with pytest.raises(ValueError, match="уже принято"):
        review(rejected, "approve", "Единица верна", reviewer=agent)
    candidate["validation"]["notes"] = "Новый текст агента"
    assert rejected["validation"]["notes"] == "Неверная единица"


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_review_requires_expert_comment(candidate, decision):
    with pytest.raises(ValueError, match="комментарий"):
        review(candidate, decision, "   ")


def test_export_excludes_rejected_record(candidate, tmp_path, monkeypatch, capsys):
    accepted = review(candidate, "approve", "Сверено с источником")
    candidate["record_id"] = "AERO-1234ABCE"
    candidate["values"][0].update(name="Cx", value=21, unit="-")
    rejected = review(candidate, "reject", "Значение вне диапазона")
    path = tmp_path / "reviews.jsonl"
    # В журнале может остаться исходный черновик с тем же record_id.
    data = "".join(json.dumps(r) + "\n" for r in (candidate, rejected, accepted))
    path.write_text(data, encoding="utf-8")
    args = ["--records", str(path)]
    assert hf.main([*args, "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["records"] == 1

    sent = []
    monkeypatch.setattr(hf, "_publish", lambda records, **kwargs: sent.extend(records))
    assert hf.main(args) == 0
    assert sent == [accepted]
    assert sent[0]["values"][0]["value"] == 12
