"""Админка бота: рубрики, тексты и список администраторов."""

from __future__ import annotations

import re

from admins import load_ids, save_ids
from menu import TEXT_LIMIT, URL_LIMIT, Catalog, callback, esc, normalize_url, specialist_url

ALLOWED_TAG = re.compile(r"</?(?:b|i|blockquote)>", re.IGNORECASE)

PAGE = 3600
MAX_RUBRICS = 27
MAX_TOPICS = 29


def plain_html(text: str) -> str:
    text = text.strip()
    parts: list[str] = []
    pos = 0
    for match in ALLOWED_TAG.finditer(text):
        parts.append(esc(text[pos:match.start()]))
        parts.append(match.group(0).lower())
        pos = match.end()
    parts.append(esc(text[pos:]))
    return "".join(parts)


def split_pages(text: str) -> list[str]:
    html = plain_html(text)
    if len(html) <= PAGE:
        return [html]
    pages: list[str] = []
    rest = html
    while rest:
        if len(rest) <= PAGE:
            pages.append(rest)
            break
        cut = rest.rfind("\n", 0, PAGE)
        if cut < PAGE // 2:
            cut = rest.rfind(" ", 0, PAGE)
        if cut < PAGE // 2:
            cut = PAGE
        pages.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    return pages


def home(user_id: int) -> dict:
    return {
        "text": (
            "<h1>Редактирование</h1>\n\n"
            f"Вы вошли как администратор. Ваш id: <b>{user_id}</b>.\n\n"
            "Здесь можно менять рубрики и тексты, ссылку на запись, добавлять админов и открыть инструкцию."
        ),
        "rows": [
            [callback("Рубрики", "adm:rubrics")],
            [callback("Запись к специалисту", "adm:spec")],
            [callback("Админы", "adm:admins")],
            [callback("Инструкция", "adm:help")],
            [callback("В меню бота", "home")],
        ],
    }


def help_screen(user_id: int) -> dict:
    text = (
        "<h1>Инструкция</h1>\n\n"
        f"Ваш id: <b>{user_id}</b>. Его видят только администраторы.\n\n"
        "<b>Рубрики и тексты</b>\n"
        "1. Откройте «Рубрики» и выберите нужную.\n"
        "2. «Приветствие» заменяет текст, который родитель видит при входе в рубрику.\n"
        "3. «Темы» — список статей. У темы можно заменить текст или название.\n"
        "4. «Добавить рубрику»: сначала пришлите название кнопки, затем текст приветствия.\n"
        "5. «Добавить тему»: сначала название, затем текст темы.\n"
        "6. Новый текст пришлите одним сообщением. Старый текст заменится целиком.\n"
        "7. Удаление всегда спрашивает подтверждение.\n\n"
        "<b>Запись к специалисту</b>\n"
        "Откройте «Запись к специалисту» и нажмите «Заменить ссылку».\n"
        "Пришлите новую ссылку одним сообщением. Она должна начинаться с https://\n"
        "После сохранения кнопка в главном меню откроет уже новую форму.\n\n"
        "<b>Оформление текста</b>\n"
        "Так же, как в уже загруженных статьях:\n"
        "жирный — &lt;b&gt;важная мысль&lt;/b&gt;\n"
        "курсив — &lt;i&gt;пояснение&lt;/i&gt;\n"
        "цитата — &lt;blockquote&gt;Вы спросили: «…»&lt;/blockquote&gt;\n"
        "Остальной текст пишите как обычно. Перенос строки сохраняется.\n\n"
        "<b>Админы</b>\n"
        "Новый человек пишет боту команду /id и присылает вам число.\n"
        "Откройте «Админы», нажмите «Добавить» и пришлите это число.\n"
        "Удалить админа можно, только если в списке остаётся ещё хотя бы один.\n\n"
        "Чтобы прервать ввод, нажмите «Отмена» или напишите /admin."
    )
    return {"text": text, "rows": [[callback("Назад", "adm")]]}


def rubrics_screen(catalog: Catalog) -> dict:
    rows = [
        [callback(rubric["title"], f"adm:r:{index}")]
        for index, rubric in enumerate(catalog.rubrics)
    ]
    if len(catalog.rubrics) < MAX_RUBRICS:
        rows.append([callback("Добавить рубрику", "adm:add")])
    rows.append([callback("Назад", "adm")])
    return {
        "text": "<b>Рубрики</b>\n\nВыберите рубрику или добавьте новую.",
        "rows": rows,
    }


def rubric_screen(catalog: Catalog, index: int) -> dict:
    rubric = catalog.rubrics[index]
    return {
        "text": (
            f"<b>{esc(rubric['title'])}</b>\n\n"
            f"Тем: {len(rubric['articles'])}.\n"
            "Можно заменить приветствие, название или перейти к темам."
        ),
        "rows": [
            [callback("Приветствие", f"adm:ew:{index}")],
            [callback("Название", f"adm:rn:{index}")],
            [callback("Темы", f"adm:topics:{index}")],
            [callback("Удалить рубрику", f"adm:del:{index}")],
            [callback("К списку рубрик", "adm:rubrics")],
        ],
    }


def topics_screen(catalog: Catalog, index: int) -> dict:
    rubric = catalog.rubrics[index]
    rows = [
        [callback(article["title"], f"adm:a:{index}:{number}")]
        for number, article in enumerate(rubric["articles"])
    ]
    if len(rubric["articles"]) < MAX_TOPICS:
        rows.append([callback("Добавить тему", f"adm:nt:{index}")])
    rows.append([callback("К рубрике", f"adm:r:{index}")])
    return {
        "text": f"<b>{esc(rubric['title'])}</b>\n\nВыберите тему или добавьте новую.",
        "rows": rows,
    }


def topic_screen(catalog: Catalog, rubric_index: int, article_index: int) -> dict:
    article = catalog.rubrics[rubric_index]["articles"][article_index]
    return {
        "text": f"<b>{esc(article['title'])}</b>\n\nМожно заменить текст или название темы.",
        "rows": [
            [callback("Текст", f"adm:et:{rubric_index}:{article_index}")],
            [callback("Название", f"adm:at:{rubric_index}:{article_index}")],
            [callback("Удалить тему", f"adm:dt:{rubric_index}:{article_index}")],
            [callback("К темам", f"adm:topics:{rubric_index}")],
        ],
    }


def specialist_screen(catalog: Catalog) -> dict:
    url = specialist_url(catalog)
    return {
        "text": (
            "<b>Запись к специалисту</b>\n\n"
            "Сейчас кнопка в главном меню открывает эту ссылку:\n"
            f"{esc(url)}\n\n"
            "Чтобы заменить её, нажмите «Заменить ссылку» и пришлите новый адрес."
        ),
        "rows": [
            [callback("Заменить ссылку", "adm:espec")],
            [callback("Назад", "adm")],
        ],
    }


def admins_screen() -> dict:
    ids = load_ids()
    lines = ["<b>Админы</b>", "", "Сейчас доступ есть у:"]
    lines.extend(f"— {item}" for item in ids)
    rows = [[callback("Добавить", "adm:addadmin")]]
    for item in ids:
        rows.append([callback(f"Удалить {item}", f"adm:rm:{item}")])
    rows.append([callback("Назад", "adm")])
    return {"text": "\n".join(lines), "rows": rows}


def prompt(text: str, back: str) -> dict:
    return {"text": text, "rows": [[callback("Отмена", back)]]}


def confirm(text: str, yes: str, no: str) -> dict:
    return {
        "text": text,
        "rows": [
            [callback("Да, удалить", yes)],
            [callback("Отмена", no)],
        ],
    }


def click(catalog: Catalog, user_id: int, payload: str) -> tuple[dict, dict | None]:
    """Вернуть экран и ожидание текста. None — ввод не нужен."""
    if payload == "adm":
        return home(user_id), None
    if payload == "adm:help":
        return help_screen(user_id), None
    if payload == "adm:rubrics":
        return rubrics_screen(catalog), None
    if payload == "adm:add":
        return prompt("Пришлите название новой рубрики. Так она будет называться на кнопке.", "adm:rubrics"), {
            "action": "new_rubric_title"
        }
    if payload == "adm:spec":
        return specialist_screen(catalog), None
    if payload == "adm:espec":
        return prompt(
            "Пришлите новую ссылку на запись одним сообщением.\nОна должна начинаться с https://",
            "adm:spec",
        ), {"action": "specialist_url"}
    if payload == "adm:admins":
        return admins_screen(), None
    if payload == "adm:addadmin":
        return prompt(
            "Пришлите id нового админа одним числом.\nЧеловек может узнать его, написав боту /id.",
            "adm:admins",
        ), {"action": "add_admin"}
    if payload.startswith("adm:rmok:"):
        target = int(payload.split(":")[2])
        ids = load_ids()
        if target not in ids:
            return admins_screen(), None
        if len(ids) == 1:
            return {
                "text": "Нельзя удалить последнего админа.",
                "rows": [[callback("Назад", "adm:admins")]],
            }, None
        save_ids([item for item in ids if item != target])
        return admins_screen(), None
    if payload.startswith("adm:rm:"):
        target = int(payload.split(":")[2])
        return confirm(f"Удалить админа {target}?", f"adm:rmok:{target}", "adm:admins"), None
    if payload.startswith("adm:delok:"):
        index = int(payload.split(":")[2])
        if len(catalog.rubrics) == 1:
            return {
                "text": "Нельзя удалить последнюю рубрику.",
                "rows": [[callback("Назад", "adm:rubrics")]],
            }, None
        del catalog.rubrics[index]
        catalog.save()
        return rubrics_screen(catalog), None
    if payload.startswith("adm:del:"):
        index = int(payload.split(":")[2])
        title = catalog.rubrics[index]["title"]
        return confirm(f"Удалить рубрику «{esc(title)}» и все её темы?", f"adm:delok:{index}", f"adm:r:{index}"), None
    if payload.startswith("adm:dtok:"):
        _, _, rubric_s, article_s = payload.split(":")
        rubric_index, article_index = int(rubric_s), int(article_s)
        del catalog.rubrics[rubric_index]["articles"][article_index]
        catalog.save()
        return topics_screen(catalog, rubric_index), None
    if payload.startswith("adm:dt:"):
        _, _, rubric_s, article_s = payload.split(":")
        rubric_index, article_index = int(rubric_s), int(article_s)
        title = catalog.rubrics[rubric_index]["articles"][article_index]["title"]
        return confirm(
            f"Удалить тему «{esc(title)}»?",
            f"adm:dtok:{rubric_index}:{article_index}",
            f"adm:a:{rubric_index}:{article_index}",
        ), None
    if payload.startswith("adm:ew:"):
        index = int(payload.split(":")[2])
        return prompt("Пришлите новый текст приветствия одним сообщением. Заголовок рубрики добавится сам.", f"adm:r:{index}"), {
            "action": "welcome",
            "rubric": index,
        }
    if payload.startswith("adm:rn:"):
        index = int(payload.split(":")[2])
        return prompt("Пришлите новое название рубрики.", f"adm:r:{index}"), {"action": "rename_rubric", "rubric": index}
    if payload.startswith("adm:topics:"):
        return topics_screen(catalog, int(payload.split(":")[2])), None
    if payload.startswith("adm:nt:"):
        index = int(payload.split(":")[2])
        return prompt("Пришлите название новой темы.", f"adm:topics:{index}"), {"action": "new_topic_title", "rubric": index}
    if payload.startswith("adm:et:"):
        _, _, rubric_s, article_s = payload.split(":")
        rubric_index, article_index = int(rubric_s), int(article_s)
        return prompt("Пришлите новый текст темы одним сообщением. Старый текст заменится.", f"adm:a:{rubric_index}:{article_index}"), {
            "action": "topic_text",
            "rubric": rubric_index,
            "article": article_index,
        }
    if payload.startswith("adm:at:"):
        _, _, rubric_s, article_s = payload.split(":")
        rubric_index, article_index = int(rubric_s), int(article_s)
        return prompt("Пришлите новое название темы.", f"adm:a:{rubric_index}:{article_index}"), {
            "action": "rename_topic",
            "rubric": rubric_index,
            "article": article_index,
        }
    if payload.startswith("adm:a:"):
        _, _, rubric_s, article_s = payload.split(":")
        return topic_screen(catalog, int(rubric_s), int(article_s)), None
    if payload.startswith("adm:r:"):
        return rubric_screen(catalog, int(payload.split(":")[2])), None
    return home(user_id), None


def take_text(catalog: Catalog, pending: dict, text: str) -> tuple[dict, dict | None]:
    action = pending["action"]
    text = text.strip()
    if not text:
        return prompt("Пустое сообщение не сохраняю. Пришлите текст ещё раз.", "adm"), pending
    if action == "new_rubric_title":
        if len(text) > 128:
            return prompt("Название длиннее 128 символов. Пришлите короче.", "adm:rubrics"), pending
        return prompt("Теперь пришлите текст приветствия этой рубрики.", "adm:rubrics"), {
            "action": "new_rubric_welcome",
            "title": text,
        }
    if action == "new_rubric_welcome":
        body = plain_html(text)
        welcome = f"<h1>{esc(pending['title'])}</h1>\n\n{body}"
        if len(welcome) > TEXT_LIMIT:
            return prompt("Приветствие длиннее 4000 символов. Пришлите короче.", "adm:rubrics"), pending
        catalog.rubrics.append({"title": pending["title"], "welcome": [welcome], "articles": []})
        catalog.save()
        return rubric_screen(catalog, len(catalog.rubrics) - 1), None
    if action == "welcome":
        index = pending["rubric"]
        title = catalog.rubrics[index]["title"]
        welcome = f"<h1>{esc(title)}</h1>\n\n{plain_html(text)}"
        if len(welcome) > TEXT_LIMIT:
            return prompt("Приветствие длиннее 4000 символов. Пришлите короче.", f"adm:r:{index}"), pending
        catalog.rubrics[index]["welcome"] = [welcome]
        catalog.save()
        return rubric_screen(catalog, index), None
    if action == "rename_rubric":
        index = pending["rubric"]
        if len(text) > 128:
            return prompt("Название длиннее 128 символов. Пришлите короче.", f"adm:r:{index}"), pending
        catalog.rubrics[index]["title"] = text
        catalog.save()
        return rubric_screen(catalog, index), None
    if action == "new_topic_title":
        index = pending["rubric"]
        if len(text) > 128:
            return prompt("Название длиннее 128 символов. Пришлите короче.", f"adm:topics:{index}"), pending
        return prompt("Теперь пришлите текст этой темы.", f"adm:topics:{index}"), {
            "action": "new_topic_text",
            "rubric": index,
            "title": text,
        }
    if action == "new_topic_text":
        index = pending["rubric"]
        catalog.rubrics[index]["articles"].append({"title": pending["title"], "pages": split_pages(text)})
        catalog.save()
        return topics_screen(catalog, index), None
    if action == "topic_text":
        rubric_index, article_index = pending["rubric"], pending["article"]
        catalog.rubrics[rubric_index]["articles"][article_index]["pages"] = split_pages(text)
        catalog.save()
        return topic_screen(catalog, rubric_index, article_index), None
    if action == "rename_topic":
        rubric_index, article_index = pending["rubric"], pending["article"]
        if len(text) > 128:
            return prompt("Название длиннее 128 символов. Пришлите короче.", f"adm:a:{rubric_index}:{article_index}"), pending
        catalog.rubrics[rubric_index]["articles"][article_index]["title"] = text
        catalog.save()
        return topic_screen(catalog, rubric_index, article_index), None
    if action == "specialist_url":
        url = normalize_url(text)
        if not url:
            return prompt(
                f"Нужна ссылка, которая начинается с https:// или http://, без пробелов и не длиннее {URL_LIMIT} символов. Пришлите ещё раз.",
                "adm:spec",
            ), pending
        catalog.specialist_url = url
        catalog.save()
        return specialist_screen(catalog), None
    if action == "add_admin":
        if not text.isdigit():
            return prompt("Нужно одно число — id пользователя. Пришлите ещё раз.", "adm:admins"), pending
        ids = load_ids()
        number = int(text)
        if number not in ids:
            ids.append(number)
            save_ids(ids)
        return admins_screen(), None
    return home(0), None
