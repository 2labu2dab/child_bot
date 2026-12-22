"""Список администраторов бота. Доступ проверяется по user_id из MAX."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ADMINS_FILE = ROOT / "admins.json"
SEED = 13442051


def load_ids() -> list[int]:
    if not ADMINS_FILE.exists():
        save_ids([SEED])
        return [SEED]
    data = json.loads(ADMINS_FILE.read_text(encoding="utf-8"))
    ids = []
    for item in data.get("ids") or []:
        number = int(item)
        if number not in ids:
            ids.append(number)
    if not ids:
        save_ids([SEED])
        return [SEED]
    return ids


def save_ids(ids: list[int]) -> None:
    unique: list[int] = []
    for item in ids:
        number = int(item)
        if number not in unique:
            unique.append(number)
    if not unique:
        raise ValueError("Должен остаться хотя бы один админ")
    tmp = ADMINS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"ids": unique}, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(ADMINS_FILE)


def is_admin(user_id: int | None) -> bool:
    return user_id is not None and int(user_id) in load_ids()
