# SPDX-License-Identifier: GPL-3.0-or-later
"""Тесты оркестратора run_assignment: полный прогон на заглушках, без сети.

HTTP и HF подменяются: ``search_fn`` и ``fetch_fn`` передаются явно, а вызов
publisher'а подменяется на заглушку, пишущую план в stdout без сети.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

MODULE_ROOT = Path(__file__).resolve().parents[1]
SRC = MODULE_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
SCRIPTS = MODULE_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import collect  # noqa: E402
import run_assignment  # noqa: E402
from physics_ds.collection import arxiv, crossref, download, internet_archive, ntrs, openalex  # noqa: E402
from physics_ds.collection.download import FetchOutcome  # noqa: E402
from physics_ds.collection import rerank  # noqa: E402

FIXTURES = MODULE_ROOT / "tests" / "fixtures"


def _candidate(name: str, **overrides) -> dict:
    data = (FIXTURES / name).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    cand = {
        "service": "arxiv",
        "service_id": f"2401.{abs(hash(name)) % 100000:05d}v1",
        "title": f"Fixture {name}",
        "oa_url": "https://arxiv.org/pdf/2401.00001v1",
        "source_url": "https://arxiv.org/abs/2401.00001v1",
        "license": "cc-by-4.0",
        "year": 2024,
        "provenance_service": "export.arxiv.org",
        "_fixture": name,
        "_sha": sha,
    }
    cand.update(overrides)
    return cand


def _fake_fetch(row, *, out_dir, max_bytes=None):  # noqa: ARG001
    """Заглушка загрузки: «скачивает» фикстуру в workdir и возвращает хэш."""
    name = row.get("_fixture")
    if not name:
        return FetchOutcome(
            service_id=row.get("service_id"), status="skipped", reason="no fixture"
        )
    dest = Path(out_dir) / name
    body = (FIXTURES / name).read_bytes()
    dest.write_bytes(body)
    return FetchOutcome(
        service_id=row.get("service_id"),
        status="downloaded",
        path=str(dest),
        sha256=hashlib.sha256(body).hexdigest(),
        bytes=len(body),
        extra={"url": row.get("oa_url"), "license": row.get("license")},
    )


def _namespace(tmp_path: Path, **overrides):
    import argparse

    values = dict(
        domain="AERO",
        query="wind tunnel airfoil drag",
        slug="test-slug",
        service="all",
        limit=15,
        target_records=1,
        workdir="",
        retrieved_at="2026-10-05T00:00:00Z",
        seed=42,
        sample=1.0,
        max_items=0,
        agent_role_id="agent",
        publish=False,
        dry_run=True,
    )
    values.update(overrides)
    values["workdir"] = str(tmp_path)
    return argparse.Namespace(**values)


def test_run_reaches_bundle(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(run_assignment, "_hf_main", lambda argv: 0)
    args = _namespace(tmp_path)
    rc = run_assignment.run(
        args,
        search_fn=lambda service, domain, query, limit: [
            _candidate("bronze_sample.txt")
        ],
        fetch_fn=_fake_fetch,
    )
    assert rc == run_assignment.EXIT_OK
    bundle = json.loads(
        (tmp_path / "validation-bundle.json").read_text(encoding="utf-8")
    )
    assert bundle["requires_expert_validation"] is True
    assert bundle["counts"]["records"] >= 1
    assert bundle["expert_must_confirm"]
    # прогресс-лог печатается построчно JSON
    lines = [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()
        if line.strip().startswith("{")
    ]
    steps = {entry.get("step") for entry in lines}
    assert {
        "search",
        "filter",
        "fetch",
        "autofill",
        "extract",
        "validate_sample",
        "bundle",
    } <= steps


def test_run_exits_insufficient_when_too_few_sources(
    tmp_path, monkeypatch, capsys
) -> None:
    monkeypatch.setattr(run_assignment, "_hf_main", lambda argv: 0)
    args = _namespace(tmp_path, target_records=3)
    rc = run_assignment.run(
        args,
        search_fn=lambda service, domain, query, limit: [
            _candidate("bronze_sample.txt")
        ],
        fetch_fn=_fake_fetch,
    )
    assert rc == run_assignment.EXIT_INSUFFICIENT
    err = capsys.readouterr().out
    assert "insufficient redistributable sources" in err


def test_run_blocked_when_no_redistributable(tmp_path, capsys) -> None:
    def _no_fetch(row, *, out_dir, max_bytes=None):  # noqa: ARG001
        return FetchOutcome(
            service_id=row.get("service_id"), status="skipped", reason="x"
        )

    args = _namespace(tmp_path)
    rc = run_assignment.run(
        args,
        search_fn=lambda service, domain, query, limit: [
            _candidate("bronze_sample.txt", license=None)
        ],
        fetch_fn=_no_fetch,
    )
    assert rc == run_assignment.EXIT_INSUFFICIENT


def test_filter_candidates_rejects_non_redistributable_and_bad_host() -> None:
    rows = [
        _candidate("bronze_sample.txt"),  # ok
        _candidate("bronze_sample.txt", license=None),  # not redistributable
        _candidate("bronze_sample.txt", oa_url="http://arxiv.org/pdf/1"),  # not https
        _candidate(
            "bronze_sample.txt", oa_url="https://evil.example.org/x.pdf"
        ),  # bad host
    ]
    selected, skipped = run_assignment.filter_candidates(rows)
    assert len(selected) == 1
    assert len(skipped) == 3
    reasons = " ".join(str(s["reason"]) for s in skipped)
    assert "redistributable" in reasons
    assert "https" in reasons
    assert "allow-list" in reasons


def test_run_does_not_print_token(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("HF_TOKEN", "hf_supersecrettokenvalue1234567890")
    monkeypatch.setattr(run_assignment, "_hf_main", lambda argv: 0)
    args = _namespace(tmp_path, publish=True, dry_run=False)
    rc = run_assignment.run(
        args,
        search_fn=lambda service, domain, query, limit: [
            _candidate("bronze_sample.txt")
        ],
        fetch_fn=_fake_fetch,
    )
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert "hf_supersecrettokenvalue1234567890" not in combined
    assert rc == run_assignment.EXIT_OK


def test_run_publish_blocked_without_token(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.delenv("HF_TOKEN", raising=False)
    args = _namespace(tmp_path, publish=True, dry_run=False)
    rc = run_assignment.run(
        args,
        search_fn=lambda service, domain, query, limit: [
            _candidate("bronze_sample.txt")
        ],
        fetch_fn=_fake_fetch,
    )
    assert rc == run_assignment.EXIT_BLOCKED
    assert "HF_TOKEN not set" in capsys.readouterr().out


def test_all_search_interleaves_in_both_entry_points(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(openalex, "search", lambda *a, **kw: [
        {"title": "OpenAlex 1"}, {"title": "OpenAlex 2"}, {"title": "OpenAlex 3"},
        {"title": "OpenAlex 4"}, {"title": "OpenAlex 5"},
    ])
    monkeypatch.setattr(arxiv, "search", lambda *a, **kw: [{"title": "arXiv 1"}])
    monkeypatch.setattr(crossref, "search", lambda *a, **kw: [
        {"title": "Crossref 1"}, {"title": "Crossref 2"},
    ])

    out = tmp_path / "candidates.jsonl"
    assert collect.main([
        "search", "--service", "all", "--domain", "STR", "--query", "fatigue",
        "--limit", "5", "--out", str(out),
    ]) == 0
    manual_rows = [json.loads(line) for line in out.read_text().splitlines()]
    assignment_rows = run_assignment._run_search("all", "STR", "fatigue", 5)
    expected = ["OpenAlex 1", "arXiv 1", "Crossref 1", "OpenAlex 2", "Crossref 2"]
    assert [row["title"] for row in manual_rows] == expected
    assert [row["title"] for row in assignment_rows] == expected


@pytest.mark.parametrize("service,adapter", [("ntrs", ntrs), ("internet_archive", internet_archive)])
def test_collect_search_accepts_archive_services(service, adapter, tmp_path, monkeypatch) -> None:
    def fake_search(query, *, domain, limit):
        assert (query, domain, limit) == ("fatigue", "STR", 3)
        return [{"service": service, "title": "Fixture"}]

    monkeypatch.setattr(adapter, "search", fake_search)
    out = tmp_path / "candidates.jsonl"
    assert collect.main([
        "search", "--service", service, "--domain", "STR", "--query", "fatigue",
        "--limit", "3", "--out", str(out),
    ]) == 0
    assert json.loads(out.read_text())["service"] == service


def test_search_deduplicates_before_limit_and_preserves_download_rights(monkeypatch) -> None:
    monkeypatch.setattr(openalex, "search", lambda *a, **kw: [
        {"service": "openalex", "service_id": "W1", "doi": "https://doi.org/10.1234/TEST"},
        {"service": "openalex", "service_id": "W2", "title": "Another paper"},
    ])
    monkeypatch.setattr(arxiv, "search", lambda *a, **kw: [
        {"service": "arxiv", "service_id": "fixture", "doi": "doi:10.1234/test",
         "license": "cc-by", "oa_url": "https://arxiv.org/pdf/fixture"},
    ])
    monkeypatch.setattr(crossref, "search", lambda *a, **kw: [])
    rows = run_assignment._run_search("all", "STR", "fatigue", 2)
    assert [row["service_id"] for row in rows] == ["fixture", "W2"]
    assert rows[0]["duplicate_sources"][0]["service_id"] == "W1"
    assert not download.download_policy(rows[0])[2]


def test_collect_evidence_uses_rights_gate_and_records_passage(tmp_path, monkeypatch) -> None:
    rows = [
        {"service": "openalex", "service_id": "blocked",
         "oa_url": "https://arxiv.org/pdf/blocked"},
        {"service": "openalex", "service_id": "allowed", "license": "cc-by",
         "oa_url": "https://arxiv.org/pdf/allowed.txt"},
        {"service": "openalex", "service_id": "over-limit", "license": "cc-by",
         "oa_url": "https://arxiv.org/pdf/over-limit.txt"},
    ]
    monkeypatch.setattr(openalex, "search", lambda *a, **kw: rows)
    requested = []

    def fake_get(url, *, max_bytes, check_redirect):
        assert not check_redirect("http://arxiv.org/file")[0]
        assert not check_redirect("https://example.org/file")[0]
        requested.append(url)
        return b"Abstract\nTable 1. Fatigue results\nStress was 240 MPa.\n"

    monkeypatch.setattr(download.http, "get", fake_get)
    out = tmp_path / "candidates.jsonl"
    args = [
        "search", "--service", "openalex", "--domain", "STR", "--query", "fatigue",
        "--limit", "3", "--out", str(out), "--evidence-dir", str(tmp_path / "sources"),
    ]

    assert collect.main(args) == 0
    assert requested == []
    assert collect.main(args + ["--evidence-limit", "1"]) == 0
    assert requested == ["https://arxiv.org/pdf/allowed.txt"]
    blocked, allowed, unexamined = [json.loads(line) for line in out.read_text().splitlines()]
    assert blocked["full_text_evidence"]["status"] == "blocked"
    assert "full_text_evidence" not in unexamined
    evidence = allowed["full_text_evidence"]
    assert evidence["status"] == "possible_evidence"
    assert evidence["source"]["sha256"]
    caption, measurement = evidence["passages"]
    assert (caption["page"], caption["line"], caption["signals"]) == (None, 2, ["caption"])
    assert measurement["line"] == 3
    assert "240 MPa" in measurement["snippet"]


def test_collect_cross_encoder_reranks_before_cutoff_and_evidence(
    tmp_path, monkeypatch, capsys
) -> None:
    def fake_search(query, *, domain, limit):
        assert (query, domain, limit) == ("aluminum fatigue", "STR", 6)
        return [
            {"service_id": "1", "title": "General aluminum overview"},
            {"service_id": "2", "title": "Fatigue methods"},
            {"service_id": "3", "title": "Aluminum fatigue tests",
             "abstract": "Crack growth measurements", "duplicate_sources": [{"service": "arxiv"}]},
            {"service_id": "4"},
        ]

    class FixtureModel:
        def predict(self, pairs, *, batch_size, show_progress_bar):
            assert [query for query, _ in pairs] == ["aluminum fatigue"] * 3
            assert pairs[2][1] == "Aluminum fatigue tests\nCrack growth measurements"
            return [0.2, 0.6, 0.9]

    def fake_evidence(rows, query, limit, out_dir):
        assert limit == 1
        assert [row["service_id"] for row in rows] == ["3", "2"]

    monkeypatch.setattr(openalex, "search", fake_search)
    monkeypatch.setattr(rerank, "_load_model", lambda name: FixtureModel())
    monkeypatch.setattr(collect, "attach_evidence", fake_evidence)
    out = tmp_path / "candidates.jsonl"
    assert collect.main([
        "search", "--service", "openalex", "--domain", "STR", "--query", "aluminum fatigue",
        "--limit", "2", "--out", str(out), "--rerank-model", "--evidence-limit", "1",
    ]) == 0
    best, second = [json.loads(line) for line in out.read_text().splitlines()]
    assert (best["service_id"], best["rerank_score"]) == ("3", 0.9)
    assert best["duplicate_sources"] == [{"service": "arxiv"}]
    assert second["service_id"] == "2"
    assert json.loads(capsys.readouterr().out)["rerank"] == {
        "model": rerank.DEFAULT_MODEL, "pool_size": 4, "scored": 3,
    }
