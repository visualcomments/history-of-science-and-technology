# SPDX-License-Identifier: GPL-3.0-or-later
"""Проверка ключей и контактов API без вывода их значений.

Что проверяется:

* ``OPENALEX_API_KEY`` — необязательный секрет OpenAlex (дневной лимит ×10);
* ``HF_TOKEN`` — секрет для публикации на Hugging Face Hub;
* ``OPENALEX_MAILTO`` / ``CROSSREF_MAILTO`` — контактные e-mail (не секреты).

Офлайн (по умолчанию): задана ли переменная и нет ли типичных ошибок
копирования — кавычек внутри значения, пробелов по краям, чужого формата.

Онлайн (``online=True``) — один бесплатный запрос на ключ:

* OpenAlex: ``GET https://api.openalex.org/rate-limit`` — по документации
  OpenAlex не расходует дневной бюджет; 401 — неверный ключ, 403 — ключ
  не активирован по ссылке из письма;
* Hugging Face: ``GET https://huggingface.co/api/whoami-v2`` — 401 — неверный
  токен; из ответа берётся только роль токена (read/write/fineGrained),
  имя аккаунта не выводится.

Значения переменных никогда не попадают в результат: только факт наличия,
код состояния и безопасные подробности (роль токена, остаток лимита).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Mapping

from . import http

OPENALEX_RATE_LIMIT_URL = "https://api.openalex.org/rate-limit"
HF_WHOAMI_URL = "https://huggingface.co/api/whoami-v2"

# Состояния онлайн-проверки.
VALID = "valid"
INVALID = "invalid"
NOT_ACTIVATED = "not_activated"
UNREACHABLE = "unreachable"
NOT_CHECKED = "not_checked"


@dataclass(frozen=True)
class KeySpec:
    name: str
    secret: bool
    purpose: str


SPECS: tuple[KeySpec, ...] = (
    KeySpec("OPENALEX_API_KEY", True, "OpenAlex: дневной лимит ×10 (необязателен)"),
    KeySpec("HF_TOKEN", True, "публикация PR в датасет Hugging Face"),
    KeySpec("OPENALEX_MAILTO", False, "контакт для вежливого пула OpenAlex"),
    KeySpec("CROSSREF_MAILTO", False, "контакт для вежливого пула Crossref"),
)
KNOWN = {spec.name for spec in SPECS}


@dataclass
class KeyStatus:
    name: str
    purpose: str
    secret: bool
    required: bool
    configured: bool
    online: str = NOT_CHECKED
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        if self.required and not self.configured:
            return False
        return not self.problems and self.online not in {INVALID, NOT_ACTIVATED}


def _format_findings(spec: KeySpec, raw: str) -> tuple[list[str], list[str]]:
    """Ошибки и предупреждения формата; текст не содержит значения."""
    problems: list[str] = []
    warnings: list[str] = []
    value = raw.strip()
    if raw != value:
        warnings.append("пробелы или перевод строки по краям значения (будут отброшены)")
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        problems.append("значение обёрнуто в кавычки: уберите лишние кавычки при export")
    if not spec.secret and value.count("@") != 1:
        problems.append("ожидается адрес e-mail вида name@example.org")
    if spec.name == "HF_TOKEN" and value and not value.strip("\"'").startswith("hf_"):
        warnings.append("токены Hugging Face обычно начинаются с hf_")
    return problems, warnings


def _get_json(fetch: Callable[..., bytes], url: str, key: str) -> dict[str, Any]:
    body = fetch(
        url,
        extra_headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
        timeout=15.0,
        retries=1,
    )
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _online_state(exc: http.HttpError) -> str:
    if exc.status == 401:
        return INVALID
    if exc.status == 403:
        return NOT_ACTIVATED
    return UNREACHABLE


def _check_openalex(status: KeyStatus, key: str, fetch: Callable[..., bytes]) -> None:
    try:
        payload = _get_json(fetch, OPENALEX_RATE_LIMIT_URL, key)
    except http.HttpError as exc:
        status.online = _online_state(exc)
        if status.online == NOT_ACTIVATED:
            status.problems.append("ключ создан, но не активирован: откройте ссылку из письма OpenAlex")
        elif status.online == INVALID:
            status.problems.append("OpenAlex отклонил ключ (401)")
        else:
            status.details["error"] = str(exc)
        return
    status.online = VALID
    # Берём из ответа только числа лимитов, если они есть.
    for name in ("daily_budget_usd", "daily_remaining_usd"):
        value = payload.get(name)
        if isinstance(value, (int, float)):
            status.details[name] = value


def _check_hf(status: KeyStatus, key: str, fetch: Callable[..., bytes]) -> None:
    try:
        payload = _get_json(fetch, HF_WHOAMI_URL, key)
    except http.HttpError as exc:
        status.online = _online_state(exc)
        if status.online in {INVALID, NOT_ACTIVATED}:
            status.online = INVALID
            status.problems.append(f"Hugging Face отклонил токен ({exc.status})")
        else:
            status.details["error"] = str(exc)
        return
    status.online = VALID
    auth = payload.get("auth") if isinstance(payload.get("auth"), dict) else {}
    token = auth.get("accessToken") if isinstance(auth.get("accessToken"), dict) else {}
    role = token.get("role")
    if isinstance(role, str):
        status.details["role"] = role
        if role == "read":
            status.warnings.append(
                "токен только для чтения: для PR в датасет нужен токен write "
                "или fine-grained с правом записи"
            )


def check_keys(
    *,
    env: Mapping[str, str] | None = None,
    online: bool = False,
    required: frozenset[str] | set[str] = frozenset(),
    fetch: Callable[..., bytes] | None = None,
) -> list[KeyStatus]:
    """Проверить все известные ключи. Значения в результат не попадают."""
    env = os.environ if env is None else env
    fetch = fetch or http.get
    unknown = set(required) - KNOWN
    if unknown:
        raise ValueError(f"неизвестные переменные: {', '.join(sorted(unknown))}")

    out: list[KeyStatus] = []
    for spec in SPECS:
        raw = env.get(spec.name, "")
        status = KeyStatus(
            name=spec.name,
            purpose=spec.purpose,
            secret=spec.secret,
            required=spec.name in required,
            configured=bool(raw.strip()),
        )
        if status.configured:
            status.problems, status.warnings = _format_findings(spec, raw)
            if online and not status.problems:
                key = raw.strip()
                if spec.name == "OPENALEX_API_KEY":
                    _check_openalex(status, key, fetch)
                elif spec.name == "HF_TOKEN":
                    _check_hf(status, key, fetch)
        elif status.required:
            status.problems.append("переменная обязательна, но не задана")
        out.append(status)
    return out


def exit_code(statuses: list[KeyStatus]) -> int:
    """0 — всё в порядке; 1 — ключ неверен/испорчен; 2 — нет обязательного;
    3 — проверить онлайн не удалось (сеть/сервис)."""
    if any(s.required and not s.configured for s in statuses):
        return 2
    if any(not s.ok for s in statuses):
        return 1
    if any(s.online == UNREACHABLE for s in statuses):
        return 3
    return 0


def to_json(statuses: list[KeyStatus]) -> list[dict[str, Any]]:
    return [asdict(s) | {"ok": s.ok} for s in statuses]
