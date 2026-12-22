"""Экраны бота: главное меню, рубрики и страницы статей."""

from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KNOWLEDGE = ROOT / "knowledge.json"
TEXT_LIMIT = 4000
URL_LIMIT = 2048
DEFAULT_SPECIALIST_URL = "https://forms.yandex.ru/u/6b28e8c1c45c07a457e29a2d/"


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def load_knowledge() -> dict:
    return json.loads(KNOWLEDGE.read_text(encoding="utf-8"))


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url or " " in url or len(url) > URL_LIMIT:
        return ""
    if url.startswith("http://") or url.startswith("https://"):
        return url
    return ""


def specialist_url_from(data: dict) -> str:
    saved = normalize_url(str(data.get("specialist_url") or ""))
    if saved:
        return saved
    env_url = normalize_url(os.environ.get("SPECIALIST_URL", ""))
    if env_url:
        return env_url
    return DEFAULT_SPECIALIST_URL


def specialist_url(catalog: Catalog | None = None) -> str:
    if catalog is not None:
        saved = normalize_url(getattr(catalog, "specialist_url", ""))
        if saved:
            return saved
    return specialist_url_from({})


class Catalog:
    def __init__(self, data: dict | None = None) -> None:
        data = data if data is not None else load_knowledge()
        self.garden = data["garden"]
        self.rubrics = data["rubrics"]
        self.specialist_url = specialist_url_from(data)

    def reload(self) -> None:
        data = load_knowledge()
        self.garden = data["garden"]
        self.rubrics = data["rubrics"]
        self.specialist_url = specialist_url_from(data)

    def save(self) -> None:
        payload = {
            "garden": self.garden,
            "specialist_url": self.specialist_url,
            "rubrics": self.rubrics,
        }
        tmp = KNOWLEDGE.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(KNOWLEDGE)

    def screen(self, payload: str, admin: bool = False) -> dict:
        payload = (payload or "home").strip()
        if payload in ("home", "start", "menu"):
            return self.main(admin)
        if payload.startswith("r:"):
            return self.rubric(int(payload.split(":", 1)[1]))
        if payload.startswith("a:"):
            _, rubric, article, page = payload.split(":")
            return self.article(int(rubric), int(article), int(page))
        return self.main()

    def main(self, admin: bool = False) -> dict:
        lines = [
            "Здравствуйте. Вы в «Веселинке». 👋",
            "С нами вы будете лучше понимать ребёнка и шаг за шагом находить ответы даже на самые непростые вопросы. Выберите тему, постройте маршрут — и мы найдём решение вместе 😊",
        ]
        rows: list[list[dict]] = []
        for index, rubric in enumerate(self.rubrics):
            rows.append([callback(rubric["title"], f"r:{index}")])
        url = specialist_url(self)
        if url:
            rows.append([link("Запись к специалисту", url)])
        else:
            rows.append([callback("Запись к специалисту", "spec")])
        if admin:
            rows.append([callback("Редактирование", "adm")])
        return {"text": "\n\n".join(lines), "rows": rows, "notice": None}

    def rubric(self, index: int) -> dict:
        rubric = self.rubrics[index]
        rows = [
            [callback(article["title"], f"a:{index}:{number}:0")]
            for number, article in enumerate(rubric["articles"])
        ]
        rows.append([callback("В главное меню", "home")])
        return {"text": rubric["welcome"][0], "rows": rows}

    def article(self, rubric_index: int, article_index: int, page: int) -> dict:
        article = self.rubrics[rubric_index]["articles"][article_index]
        pages = article["pages"]
        page = max(0, min(page, len(pages) - 1))
        title = f"<b>{esc(article['title'])}</b>"
        if page == 0:
            text = f"{title}\n\n{pages[page]}"
        else:
            text = f"{title}\n<i>продолжение</i>\n\n{pages[page]}"
        if len(pages) > 1:
            text += f"\n\n<i>{page + 1} из {len(pages)}</i>"
        if len(text) > TEXT_LIMIT:
            raise ValueError(f"Страница длиннее {TEXT_LIMIT}: {article['title']} #{page}")

        rows: list[list[dict]] = []
        turns: list[dict] = []
        if page > 0:
            turns.append(callback("Назад", f"a:{rubric_index}:{article_index}:{page - 1}"))
        if page + 1 < len(pages):
            turns.append(callback("Далее", f"a:{rubric_index}:{article_index}:{page + 1}"))
        if turns:
            rows.append(turns)
        rows.append([callback("К темам рубрики", f"r:{rubric_index}")])
        rows.append([callback("В главное меню", "home")])
        return {"text": text, "rows": rows}

    def notice_for(self, payload: str) -> str | None:
        if payload == "spec" and not specialist_url(self):
            return "Ссылку на запись добавим совсем скоро."
        return None


def callback(text: str, payload: str) -> dict:
    label = text.strip()
    if len(label) > 128:
        label = label[:127].rstrip() + "…"
    if len(payload) > 1024:
        raise ValueError("Слишком длинный payload кнопки")
    return {"type": "callback", "text": label, "payload": payload}


def link(text: str, url: str) -> dict:
    return {"type": "link", "text": text, "url": url}


def validate(catalog: Catalog) -> None:
    if not 1 <= len(catalog.rubrics) <= 27:
        raise RuntimeError(f"Рубрик должно быть от 1 до 27, сейчас {len(catalog.rubrics)}")
    screens = [catalog.main(), catalog.main(admin=True)]
    for index, rubric in enumerate(catalog.rubrics):
        if not rubric["welcome"] or len(rubric["welcome"][0]) > TEXT_LIMIT:
            raise RuntimeError(f"Приветствие не влезает в сообщение: {rubric['title']}")
        if len(rubric["articles"]) > 29:
            raise RuntimeError(f"Слишком много тем в рубрике: {rubric['title']}")
        screens.append(catalog.rubric(index))
        for article_index, article in enumerate(rubric["articles"]):
            for page in range(len(article["pages"])):
                screens.append(catalog.article(index, article_index, page))
    for screen in screens:
        if not screen["text"] or len(screen["text"]) > TEXT_LIMIT:
            raise RuntimeError("Пустой или слишком длинный экран")
        if not screen["rows"] or len(screen["rows"]) > 30:
            raise RuntimeError("Неверная клавиатура")
        for row in screen["rows"]:
            if not row or len(row) > 7:
                raise RuntimeError("Неверный ряд кнопок")
            for button in row:
                if not button["text"] or len(button["text"]) > 128:
                    raise RuntimeError(f"Плохая подпись кнопки: {button}")
