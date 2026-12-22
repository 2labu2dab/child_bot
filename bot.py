"""Бот родительского меню для мессенджера MAX.

Токен и ссылка на запись берутся из окружения или из файла .env рядом с этим скриптом.
Запуск: python bot.py
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import requests
import certifi

from admin import click, home, take_text
from admins import is_admin
from menu import Catalog, validate

API = "https://platform-api2.max.ru"
ROOT = Path(__file__).resolve().parent
MARKER_FILE = ROOT / ".marker"
LOG = logging.getLogger("veselinka")


def load_env() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def ca_bundle() -> str:
    custom = os.environ.get("MAX_CA_BUNDLE", "").strip()
    if custom:
        return custom
    extra = sorted((ROOT / "certs").glob("*.crt"))
    if not extra:
        return certifi.where()
    target = ROOT / "certs" / "ca-bundle.pem"
    parts = [Path(certifi.where()).read_text(encoding="utf-8")]
    parts.extend(path.read_text(encoding="utf-8") for path in extra)
    target.write_text("\n".join(parts), encoding="utf-8")
    return str(target)


class MaxApi:
    def __init__(self, token: str) -> None:
        self.session = requests.Session()
        self.session.headers["Authorization"] = token
        self.session.verify = ca_bundle()

    def call(self, method: str, path: str, **kwargs):
        delay = 1.0
        last = None
        for _ in range(5):
            response = self.session.request(
                method,
                API + path,
                timeout=kwargs.pop("timeout", 40),
                verify=self.session.verify,
                **kwargs,
            )
            if response.status_code == 401:
                raise SystemExit("MAX не принял токен. Проверьте MAX_BOT_TOKEN в файле .env.")
            if response.status_code in (429, 500, 503):
                last = response.text
                time.sleep(delay)
                delay = min(delay * 2, 20)
                continue
            if response.status_code >= 400:
                raise RuntimeError(f"{method} {path} -> {response.status_code} {response.text[:500]}")
            if not response.content:
                return {}
            return response.json()
        raise RuntimeError(f"{method} {path} не ответил: {last}")

    def send(self, chat_id: int | None, user_id: int | None, screen: dict) -> None:
        params = {}
        if chat_id is not None:
            params["chat_id"] = chat_id
        elif user_id is not None:
            params["user_id"] = user_id
        else:
            raise RuntimeError("Нет адресата сообщения")
        self.call(
            "POST",
            "/messages",
            params=params,
            json=body(screen),
            timeout=20,
        )

    def delete(self, message_id: str) -> None:
        self.call(
            "DELETE",
            "/messages",
            params={"message_id": message_id},
            timeout=20,
        )

    def ack(self, callback_id: str) -> None:
        self.call(
            "POST",
            "/answers",
            params={"callback_id": callback_id},
            json={"notification": " "},
            timeout=20,
        )

    def answer(self, callback_id: str, screen: dict | None, notice: str | None) -> None:
        payload: dict = {}
        if screen is not None:
            payload["message"] = body(screen)
        if notice:
            payload["notification"] = notice[:200]
        self.call(
            "POST",
            "/answers",
            params={"callback_id": callback_id},
            json=payload or {"notification": "Готово"},
            timeout=20,
        )


def body(screen: dict) -> dict:
    payload = {"text": screen["text"], "format": "html"}
    if screen.get("rows"):
        payload["attachments"] = [
            {"type": "inline_keyboard", "payload": {"buttons": screen["rows"]}},
        ]
    return payload


def chat_of(message: dict | None) -> tuple[int | None, int | None]:
    if not message:
        return None, None
    recipient = message.get("recipient") or {}
    sender = message.get("sender") or {}
    return recipient.get("chat_id"), sender.get("user_id")


def is_dialog(message: dict | None) -> bool:
    if not message:
        return True
    kind = (message.get("recipient") or {}).get("chat_type")
    return kind in (None, "dialog")


def read_marker() -> int | None:
    if not MARKER_FILE.exists():
        return None
    raw = MARKER_FILE.read_text(encoding="utf-8").strip()
    return int(raw) if raw.isdigit() else None


def write_marker(marker: int | None) -> None:
    if marker is None:
        return
    MARKER_FILE.write_text(str(marker), encoding="utf-8")


def handle(api: MaxApi, catalog: Catalog, pending: dict, update: dict) -> None:
    kind = update.get("update_type")
    if kind == "bot_started":
        user = update.get("user") or {}
        user_id = user.get("user_id")
        pending.pop(user_id, None)
        api.send(update.get("chat_id"), user_id, catalog.main(is_admin(user_id)))
        return
    if kind == "message_created":
        message = update.get("message") or {}
        if not is_dialog(message):
            return
        chat_id, user_id = chat_of(message)
        raw = ((message.get("body") or {}).get("text") or "").strip()
        text = raw.lower()
        if text in {"/id", "id"}:
            api.send(chat_id, user_id, {"text": f"Ваш id: {user_id}", "rows": []})
            return
        if text.startswith("/start") or text in {"старт", "меню", "начать", "start"}:
            pending.pop(user_id, None)
            api.send(chat_id, user_id, catalog.main(is_admin(user_id)))
            return
        if text in {"/admin", "админ", "редактировать"}:
            pending.pop(user_id, None)
            if is_admin(user_id):
                api.send(chat_id, user_id, home(user_id))
            return
        if user_id in pending and is_admin(user_id):
            screen, wait = take_text(catalog, pending[user_id], raw)
            if wait is None:
                pending.pop(user_id, None)
            else:
                pending[user_id] = wait
            api.send(chat_id, user_id, screen)
        return
    if kind != "message_callback":
        return
    callback = update.get("callback") or {}
    payload = callback.get("payload") or "home"
    user = callback.get("user") or {}
    user_id = user.get("user_id")
    callback_id = callback.get("callback_id")
    if not callback_id:
        return
    pending.pop(user_id, None)
    if payload == "adm" or payload.startswith("adm:"):
        if not is_admin(user_id):
            api.answer(callback_id, None, "Этот раздел только для администратора.")
            return
        try:
            screen, wait = click(catalog, int(user_id), payload)
        except (IndexError, KeyError, ValueError):
            screen, wait = home(int(user_id)), None
        if wait is not None:
            pending[user_id] = wait
        api.answer(callback_id, screen, None)
        return
    notice = catalog.notice_for(payload)
    screen = None if payload == "spec" and notice else catalog.screen(payload, is_admin(user_id))
    try:
        api.answer(callback_id, screen, notice)
    except RuntimeError as error:
        LOG.warning("Не удалось обновить сообщение: %s", error)
        chat_id, _ = chat_of(update.get("message"))
        if screen is not None:
            api.send(chat_id, user_id, screen)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    load_env()
    token = os.environ.get("MAX_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Нет токена. Создайте файл .env и запишите в него MAX_BOT_TOKEN=...")
    catalog = Catalog()
    validate(catalog)
    from admins import load_ids

    load_ids()
    api = MaxApi(token)
    pending: dict = {}
    me = api.call("GET", "/me", timeout=20)
    LOG.info("Бот запущен: %s", me.get("name") or me.get("username") or me.get("user_id"))
    marker = read_marker()
    while True:
        params: dict = {
            "timeout": 25,
            "limit": 100,
            "types": "message_created,message_callback,bot_started",
        }
        if marker is not None:
            params["marker"] = marker
        try:
            data = api.call("GET", "/updates", params=params, timeout=40)
        except (requests.RequestException, RuntimeError) as error:
            LOG.warning("Опрос обновлений прервался: %s", error)
            time.sleep(3)
            continue
        marker = data.get("marker", marker)
        write_marker(marker)
        for update in data.get("updates") or []:
            try:
                handle(api, catalog, pending, update)
            except (requests.RequestException, RuntimeError) as error:
                LOG.warning("Событие не обработано: %s", error)


if __name__ == "__main__":
    main()
