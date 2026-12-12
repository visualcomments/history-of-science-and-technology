#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Проверить ключи API перед сбором статей и публикацией.

Использование:
  python scripts/check_keys.py                     # офлайн: заданы ли и нет ли ошибок формата
  python scripts/check_keys.py --online            # + один бесплатный запрос на ключ
  python scripts/check_keys.py --online --require HF_TOKEN   # перед публикацией
  python scripts/check_keys.py --json              # машиночитаемая сводка

Коды возврата: 0 — всё в порядке; 1 — ключ неверен, не активирован или
испорчен при копировании; 2 — не задана обязательная переменная;
3 — онлайн-проверка не удалась (сеть или сервис недоступны).

Значения ключей не печатаются ни в одном режиме.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

MODULE_ROOT = Path(__file__).resolve().parent.parent
SRC = MODULE_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from physics_ds.collection import keys  # noqa: E402

_ONLINE_RU = {
    keys.VALID: "ключ принят",
    keys.INVALID: "ключ отклонён",
    keys.NOT_ACTIVATED: "ключ не активирован",
    keys.UNREACHABLE: "проверить не удалось",
    keys.NOT_CHECKED: "",
}


def _human(statuses: list[keys.KeyStatus], online: bool) -> str:
    lines = []
    for s in statuses:
        mark = "OK " if s.ok else "ERR"
        state = "задан" if s.configured else "не задан"
        if s.required:
            state += " (обязателен)"
        extra = _ONLINE_RU.get(s.online, s.online) if online and s.configured else ""
        head = f"[{mark}] {s.name}: {state}"
        if extra:
            head += f"; {extra}"
        lines.append(f"{head} — {s.purpose}")
        for key, value in s.details.items():
            lines.append(f"      {key}: {value}")
        for msg in s.problems:
            lines.append(f"      ошибка: {msg}")
        for msg in s.warnings:
            lines.append(f"      внимание: {msg}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Проверка ключей API без вывода значений.")
    parser.add_argument("--online", action="store_true", help="Проверить ключи запросом к сервису.")
    parser.add_argument(
        "--require",
        action="append",
        default=[],
        choices=sorted(keys.KNOWN),
        help="Переменная, без которой проверка не проходит (можно несколько раз).",
    )
    parser.add_argument("--json", action="store_true", help="Вывести JSON.")
    args = parser.parse_args(argv)

    statuses = keys.check_keys(online=args.online, required=set(args.require))
    code = keys.exit_code(statuses)
    if args.json:
        print(json.dumps({"exit_code": code, "keys": keys.to_json(statuses)}, ensure_ascii=False, indent=2))
    else:
        print(_human(statuses, args.online))
    return code


if __name__ == "__main__":
    sys.exit(main())
