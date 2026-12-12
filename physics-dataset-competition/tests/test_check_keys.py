# SPDX-License-Identifier: GPL-3.0-or-later
"""Проверка ключей API: статусы, коды возврата и отсутствие утечек.

Сеть не используется: ответы OpenAlex и Hugging Face подменяются.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

MODULE_ROOT = Path(__file__).resolve().parents[1]
SRC = MODULE_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from physics_ds.collection import http, keys, openalex  # noqa: E402

OA_KEY = "oa-test-secret-1234567890"
HF_KEY = "hf_test-secret-abcdefghij"


def _load_cli():
    spec = importlib.util.spec_from_file_location(
        "check_keys_cli", MODULE_ROOT / "scripts" / "check_keys.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake_fetch(responses: dict[str, object], calls: list[dict] | None = None):
    """responses: URL → dict (200) или int (HTTP-ошибка с этим кодом)."""

    def fetch(url, **kwargs):
        if calls is not None:
            calls.append({"url": url, **kwargs})
        result = responses[url]
        if isinstance(result, int):
            raise http.HttpError(f"HTTP {result} для {url}", status=result)
        return json.dumps(result).encode("utf-8")

    return fetch


def _by_name(statuses):
    return {s.name: s for s in statuses}


def test_offline_reports_presence_without_network() -> None:
    def no_network(*_a, **_k):
        raise AssertionError("офлайн-режим не должен ходить в сеть")

    env = {"OPENALEX_API_KEY": OA_KEY, "OPENALEX_MAILTO": "student@example.org"}
    statuses = _by_name(keys.check_keys(env=env, fetch=no_network))
    assert statuses["OPENALEX_API_KEY"].configured
    assert statuses["OPENALEX_API_KEY"].online == keys.NOT_CHECKED
    assert not statuses["HF_TOKEN"].configured
    assert keys.exit_code(list(statuses.values())) == 0


def test_valid_keys_online() -> None:
    calls: list[dict] = []
    fetch = _fake_fetch(
        {
            keys.OPENALEX_RATE_LIMIT_URL: {"daily_budget_usd": 1, "daily_remaining_usd": 0.97},
            keys.HF_WHOAMI_URL: {
                "name": "someone",
                "auth": {"accessToken": {"role": "write", "displayName": "x"}},
            },
        },
        calls,
    )
    env = {"OPENALEX_API_KEY": OA_KEY, "HF_TOKEN": HF_KEY}
    statuses = keys.check_keys(env=env, online=True, fetch=fetch)
    by = _by_name(statuses)
    assert by["OPENALEX_API_KEY"].online == keys.VALID
    assert by["OPENALEX_API_KEY"].details == {"daily_budget_usd": 1, "daily_remaining_usd": 0.97}
    assert by["HF_TOKEN"].details == {"role": "write"}  # имя аккаунта не берётся
    assert keys.exit_code(statuses) == 0
    # Ключ уходит заголовком, а не в URL.
    for call in calls:
        assert OA_KEY not in call["url"] and HF_KEY not in call["url"]
        assert call["extra_headers"]["Authorization"].startswith("Bearer ")


def test_invalid_openalex_key_gives_exit_1() -> None:
    fetch = _fake_fetch({keys.OPENALEX_RATE_LIMIT_URL: 401})
    statuses = keys.check_keys(env={"OPENALEX_API_KEY": OA_KEY}, online=True, fetch=fetch)
    assert _by_name(statuses)["OPENALEX_API_KEY"].online == keys.INVALID
    assert keys.exit_code(statuses) == 1


def test_not_activated_openalex_key_is_explained() -> None:
    fetch = _fake_fetch({keys.OPENALEX_RATE_LIMIT_URL: 403})
    status = _by_name(
        keys.check_keys(env={"OPENALEX_API_KEY": OA_KEY}, online=True, fetch=fetch)
    )["OPENALEX_API_KEY"]
    assert status.online == keys.NOT_ACTIVATED
    assert any("не активирован" in p for p in status.problems)


def test_read_only_hf_token_warns() -> None:
    fetch = _fake_fetch({keys.HF_WHOAMI_URL: {"auth": {"accessToken": {"role": "read"}}}})
    statuses = keys.check_keys(env={"HF_TOKEN": HF_KEY}, online=True, fetch=fetch)
    status = _by_name(statuses)["HF_TOKEN"]
    assert status.online == keys.VALID
    assert any("write" in w for w in status.warnings)
    assert keys.exit_code(statuses) == 0


def test_network_failure_gives_exit_3() -> None:
    fetch = _fake_fetch({keys.HF_WHOAMI_URL: 503})
    statuses = keys.check_keys(env={"HF_TOKEN": HF_KEY}, online=True, fetch=fetch)
    assert _by_name(statuses)["HF_TOKEN"].online == keys.UNREACHABLE
    assert keys.exit_code(statuses) == 3


def test_missing_required_gives_exit_2() -> None:
    statuses = keys.check_keys(env={}, required={"HF_TOKEN"})
    assert keys.exit_code(statuses) == 2


def test_unknown_required_name_is_rejected() -> None:
    with pytest.raises(ValueError):
        keys.check_keys(env={}, required={"HF_TOKN"})


def test_quoted_value_is_caught_before_network() -> None:
    def no_network(*_a, **_k):
        raise AssertionError("испорченный ключ не отправляется в сеть")

    statuses = keys.check_keys(env={"HF_TOKEN": f'"{HF_KEY}"'}, online=True, fetch=no_network)
    status = _by_name(statuses)["HF_TOKEN"]
    assert any("кавычки" in p for p in status.problems)
    assert keys.exit_code(statuses) == 1


def test_bad_mailto_is_reported() -> None:
    statuses = keys.check_keys(env={"CROSSREF_MAILTO": "not-an-email"})
    assert _by_name(statuses)["CROSSREF_MAILTO"].problems
    assert keys.exit_code(statuses) == 1


@pytest.mark.parametrize("as_json", [False, True])
def test_cli_never_prints_secret_values(monkeypatch, capsys, as_json: bool) -> None:
    monkeypatch.setenv("OPENALEX_API_KEY", OA_KEY)
    monkeypatch.setenv("HF_TOKEN", f"  {HF_KEY}\n")
    monkeypatch.setenv("OPENALEX_MAILTO", "student@example.org")
    monkeypatch.setattr(
        keys.http,
        "get",
        _fake_fetch(
            {
                keys.OPENALEX_RATE_LIMIT_URL: 401,
                keys.HF_WHOAMI_URL: {"name": "secret-user", "auth": {"accessToken": {"role": "write"}}},
            }
        ),
    )
    cli = _load_cli()
    code = cli.main(["--online"] + (["--json"] if as_json else []))
    out = capsys.readouterr()
    text = out.out + out.err
    assert code == 1
    for secret in (OA_KEY, HF_KEY, "student@example.org", "secret-user"):
        assert secret not in text


def test_openalex_search_sends_key_as_header(monkeypatch) -> None:
    calls: list[dict] = []

    def fake_get(url, **kwargs):
        calls.append({"url": url, **kwargs})
        return b'{"results": []}'

    monkeypatch.setattr(openalex, "get", fake_get)
    monkeypatch.setenv("OPENALEX_API_KEY", OA_KEY)
    openalex.search("airfoil", domain="AERO", limit=1)
    assert calls[0]["extra_headers"] == {"Authorization": f"Bearer {OA_KEY}"}
    assert "api_key" not in calls[0]["params"]

    calls.clear()
    monkeypatch.delenv("OPENALEX_API_KEY")
    openalex.search("airfoil", domain="AERO", limit=1)
    assert calls[0]["extra_headers"] is None


def test_http_error_keeps_status_without_query(monkeypatch) -> None:
    import urllib.error

    def raise_401(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr(http.urllib.request, "urlopen", raise_401)
    with pytest.raises(http.HttpError) as info:
        http.get("https://api.openalex.org/works", params={"search": "x", "api_key": OA_KEY}, retries=0)
    assert info.value.status == 401
    assert OA_KEY not in str(info.value)
