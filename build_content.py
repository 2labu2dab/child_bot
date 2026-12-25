"""Собрать knowledge.json из Word-файла со структурой бота."""

from __future__ import annotations

import json
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DOCX = Path(r"c:\Users\filinaa\Downloads\ЧАТ БОТ (структура сборки).docx")
OUT = Path(__file__).with_name("knowledge.json")
REPORT = Path(__file__).with_name("build_report.txt")

PAGE_LIMIT = 3700


def load_styles(z: zipfile.ZipFile) -> dict[str, str]:
    root = ET.fromstring(z.read("word/styles.xml"))
    names = {}
    for style in root.iter(W + "style"):
        sid = style.get(W + "styleId")
        name = style.find(W + "name")
        names[sid] = name.get(W + "val") if name is not None else sid
    return names


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def paragraph_parts(p: ET.Element) -> list[tuple[str, bool]]:
    parts: list[tuple[str, bool]] = []

    def add_run(run: ET.Element) -> None:
        bold = False
        rpr = run.find(W + "rPr")
        if rpr is not None:
            b = rpr.find(W + "b")
            if b is not None and b.get(W + "val") not in ("0", "false", "False"):
                bold = True
        chunks: list[str] = []
        for node in run:
            tag = node.tag.split("}")[-1]
            if tag == "t":
                chunks.append(node.text or "")
            elif tag in ("br", "cr"):
                chunks.append("\n")
            elif tag == "tab":
                chunks.append(" ")
        if chunks:
            parts.append(("".join(chunks), bold))

    for child in p:
        tag = child.tag.split("}")[-1]
        if tag == "r":
            add_run(child)
        elif tag == "hyperlink":
            for run in child.findall(W + "r"):
                add_run(run)
    return parts


def parse_paragraphs(z: zipfile.ZipFile) -> tuple[list[dict], list[tuple[str, str]]]:
    styles = load_styles(z)
    root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    paragraphs: list[dict] = []
    rows: list[tuple[str, str]] = []
    for child in list(body):
        tag = child.tag.split("}")[-1]
        if tag == "tbl":
            for tr in child.findall(W + "tr"):
                cells = []
                for tc in tr.findall(W + "tc"):
                    texts = [t.text or "" for t in tc.iter(W + "t")]
                    cells.append(re.sub(r"\s+", " ", "".join(texts)).strip())
                if cells:
                    rows.append((cells[0], cells[1] if len(cells) > 1 else ""))
            continue
        if tag != "p":
            continue
        ppr = child.find(W + "pPr")
        style = ""
        is_list = False
        if ppr is not None:
            ps = ppr.find(W + "pStyle")
            if ps is not None:
                style = styles.get(ps.get(W + "val"), ps.get(W + "val") or "")
            if ppr.find(W + "numPr") is not None:
                is_list = True
        if "List" in style:
            is_list = True
        parts = paragraph_parts(child)
        text = "".join(piece for piece, _ in parts).strip()
        if not text:
            continue
        paragraphs.append(
            {
                "text": text,
                "parts": parts,
                "style": style,
                "list": is_list,
                "heading": style.lower().startswith("heading") or style.lower().startswith("заголовок"),
            }
        )
    return paragraphs, rows


def norm(text: str) -> str:
    text = text.lower().replace("ё", "е")
    text = text.replace("«", " ").replace("»", " ").replace("—", " ").replace("–", " ")
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def score(paragraph: str, title: str, heading: bool = False) -> int:
    left, right = norm(paragraph), norm(title)
    if not left or not right:
        return 0
    if left == right:
        return 100
    if left.startswith(right) and len(right) >= 12:
        return 93
    if right.startswith(left + " ") and len(left) >= 12 and len(left.split()) >= 2:
        return 90
    left_words = [w for w in left.split() if len(w) > 2]
    right_words = [w for w in right.split() if len(w) > 2]
    if (
        heading
        and len(left_words) >= 2
        and len(right_words) >= 2
        and left_words[0] == right_words[0]
        and left_words[1] == right_words[1]
        and len(left) <= 160
    ):
        return 86
    def stems(words: list[str]) -> list[str]:
        return [w[:5] for w in words]

    left_stems = stems(left_words)
    right_stems = stems(right_words)
    if (
        right_stems
        and len(left) <= 140
        and len(left_stems) <= len(right_stems) + 3
        and all(any(stem == other or stem.startswith(other) or other.startswith(stem) for other in left_stems) for stem in right_stems)
    ):
        return 87
    return 0


def is_title_candidate(para: dict) -> bool:
    if para["heading"]:
        return True
    text = para["text"]
    return (not para["list"]) and len(text) <= 160 and not text.startswith("Вы спросили")


def find_title(paragraphs: list[dict], title: str, start: int) -> int:
    fallback = None
    for idx in range(start, len(paragraphs)):
        para = paragraphs[idx]
        if not is_title_candidate(para):
            continue
        value = score(para["text"], title, para["heading"])
        if value >= 90:
            return idx
        if value >= 84 and fallback is None:
            fallback = idx
    if fallback is None:
        raise LookupError(f"Не найдена тема «{title}»")
    return fallback


def find_header(paragraphs: list[dict], rubric_no: int, start: int, limit: int) -> int:
    pattern = re.compile(rf"^\s*{rubric_no}\s*рубрика\b", re.IGNORECASE)
    for idx in range(start, limit):
        if pattern.search(paragraphs[idx]["text"]):
            return idx
    return start


def inline_html(parts: list[tuple[str, bool]]) -> str:
    chunks = []
    for text, bold in parts:
        piece = esc(text)
        if bold and piece.strip():
            chunks.append(f"<b>{piece}</b>")
        else:
            chunks.append(piece)
    return "".join(chunks).strip()


def block_html(para: dict) -> str:
    text = para["text"].strip()
    body = inline_html(para["parts"]).strip() or esc(text)
    style = para["style"].lower()
    if text.startswith("Вы спросили"):
        return f"<blockquote>{body}</blockquote>"
    if style.startswith("heading 1") or style.startswith("заголовок 1"):
        return f"<h1>{esc(text)}</h1>"
    if para["heading"] or style.startswith("heading"):
        return f"<b>{esc(text)}</b>"
    if para["list"] or text.startswith("- ") or text.startswith("• "):
        cleaned = re.sub(r"^[-•]\s*", "", text)
        return "— " + esc(cleaned)
    if re.match(r"^[—–-]\s+\S", text) and len(text) <= 220:
        return f"<b>{esc(text)}</b>"
    return body


STRUCTURAL = re.compile(
    r"^(приветственная ветка( рубрики)?|\d+\s*рубрика\b.*)$",
    re.IGNORECASE,
)


def same_title(text: str, title: str) -> bool:
    return score(text, title, heading=True) >= 90


def clean_blocks(paragraphs: list[dict], title: str | None, steal_lead: bool) -> list[str]:
    items = list(paragraphs)
    if steal_lead:
        while items and items[0]["text"].startswith("Вы спросили"):
            items = items[1:]
    while items and STRUCTURAL.match(items[0]["text"].strip()):
        items = items[1:]
    if title:
        while items and same_title(items[0]["text"], title):
            items = items[1:]
    return [block_html(p) for p in items]


def take_lead(paragraphs: list[dict]) -> tuple[list[dict], list[dict]]:
    """Строка «Вы спросили…» перед заголовком темы относится к теме, а не к приветствию."""
    rest = list(paragraphs)
    lead: list[dict] = []
    while rest and rest[-1]["text"].startswith("Вы спросили"):
        lead.insert(0, rest.pop())
    return lead, rest


def paginate(blocks: list[str]) -> list[str]:
    if not blocks:
        return []
    pages: list[str] = []
    current: list[str] = []
    size = 0
    for block in blocks:
        pieces = [block]
        if len(block) > PAGE_LIMIT:
            pieces = split_long(block)
        for piece in pieces:
            extra = len(piece) + (2 if current else 0)
            if current and size + extra > PAGE_LIMIT:
                pages.append("\n\n".join(current))
                current = [piece]
                size = len(piece)
            else:
                current.append(piece)
                size += extra
    if current:
        pages.append("\n\n".join(current))
    return pages


def split_long(block: str) -> list[str]:
    words = block.split(" ")
    chunks = []
    buf: list[str] = []
    size = 0
    for word in words:
        extra = len(word) + (1 if buf else 0)
        if buf and size + extra > PAGE_LIMIT:
            chunks.append(" ".join(buf))
            buf = [word]
            size = len(word)
        else:
            buf.append(word)
            size += extra
    if buf:
        chunks.append(" ".join(buf))
    return chunks


def rubric_key(title: str) -> str:
    title = re.sub(r"\s+", " ", title).strip()
    title = re.sub(r"^Рубрика\s+", "", title, flags=re.IGNORECASE)
    title = re.sub(r"\([^)]*\)", " ", title)
    return norm(title)


def map_rubrics(rows: list[tuple[str, str]]) -> list[dict]:
    rubrics: list[dict] = []
    current = None
    for rubric, article in rows[1:]:
        if rubric == "Общая":
            break
        key = rubric_key(rubric)
        if current is None or current["key"] != key:
            current = {
                "key": key,
                "title": button_title(rubric),
                "welcome_label": None,
                "articles": [],
            }
            rubrics.append(current)
        elif len(button_title(rubric)) > len(current["title"]):
            current["title"] = button_title(rubric)
        article = article.strip()
        if not article or article.lower().startswith("приветственная ветка"):
            current["welcome_label"] = article or None
            continue
        current["articles"].append(article)
    return rubrics


def button_title(title: str) -> str:
    title = re.sub(r"\s+", " ", title).strip()
    title = re.sub(r"^Рубрика\s+", "", title)
    if len(title) <= 128:
        return title
    return title[:127].rstrip() + "…"


def build() -> dict:
    with zipfile.ZipFile(DOCX) as z:
        paragraphs, rows = parse_paragraphs(z)
    rubrics = map_rubrics(rows)
    anchors: list[tuple[int, int]] = []
    cursor = 0
    for r_index, rubric in enumerate(rubrics, start=1):
        found = []
        search_from = cursor
        for title in rubric["articles"]:
            idx = find_title(paragraphs, title, search_from)
            found.append(idx)
            search_from = idx + 1
        header = find_header(paragraphs, r_index, cursor, found[0])
        anchors.append((header, found[-1]))
        cursor = found[-1] + 1
    data = rebuild_with_bounds(paragraphs, rubrics, anchors)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    validate(data)
    return data


def rebuild_with_bounds(paragraphs: list[dict], rubrics: list[dict], anchors: list[tuple[int, int]]) -> dict:
    """Повторная нарезка: конец последней темы рубрики — заголовок следующей."""
    built = []
    report = []
    for r_index, rubric in enumerate(rubrics):
        header, _last = anchors[r_index]
        titles = rubric["articles"]
        found = []
        search_from = header
        for title in titles:
            idx = find_title(paragraphs, title, search_from)
            found.append(idx)
            search_from = idx + 1
        next_header = anchors[r_index + 1][0] if r_index + 1 < len(anchors) else len(paragraphs)
        if found[-1] >= next_header:
            raise RuntimeError(f"Тема вышла за границы рубрики «{rubric['title']}»")
        welcome_src = paragraphs[header:found[0]]
        lead, welcome_src = take_lead(welcome_src)
        welcome_blocks = clean_blocks(welcome_src, None, steal_lead=False)
        if not welcome_blocks:
            welcome_blocks = [
                f"<h1>{esc(button_title(rubric['title']))}</h1>",
                "Здравствуйте! Выберите тему ниже — в каждой коротко собрано главное для родителей.",
            ]
        else:
            welcome_blocks.insert(0, f"<h1>{esc(button_title(rubric['title']))}</h1>")
        articles = []
        bounds = found + [next_header]
        for a_index, title in enumerate(titles):
            chunk = paragraphs[bounds[a_index] : bounds[a_index + 1]]
            if a_index == 0 and lead:
                chunk = lead + chunk
            blocks = clean_blocks(chunk, title, steal_lead=False)
            pages = paginate(blocks)
            if not any(re.sub(r"<[^>]+>", "", p).strip() for p in pages):
                raise RuntimeError(f"Пустая тема «{title}»")
            articles.append({"title": title, "pages": pages})
            report.append(
                f"R{r_index+1}.{a_index+1} @{bounds[a_index]}–{bounds[a_index+1]} «{title}» pages={len(pages)} chars={sum(len(p) for p in pages)}"
            )
        welcome_pages = paginate(welcome_blocks)
        report.append(
            f"R{r_index+1}.0 @{header}–{found[0]} WELCOME «{rubric['title']}» pages={len(welcome_pages)} chars={sum(len(p) for p in welcome_pages)} lead={len(lead)}"
        )
        built.append({"title": button_title(rubric["title"]), "welcome": welcome_pages, "articles": articles})
    REPORT.write_text("\n".join(report), encoding="utf-8")
    return {"garden": "МБДОУ «Детский сад №22 «Веселинка»», г. Елизово", "rubrics": built}


def validate(data: dict) -> None:
    if len(data["rubrics"]) != 9:
        raise RuntimeError(f"Ожидалось 9 рубрик, получилось {len(data['rubrics'])}")
    for rubric in data["rubrics"]:
        if not rubric["welcome"]:
            raise RuntimeError(f"Нет приветствия: {rubric['title']}")
        if len(rubric["title"]) > 128:
            raise RuntimeError(f"Слишком длинная кнопка: {rubric['title']}")
        for article in rubric["articles"]:
            if len(article["title"]) > 128:
                raise RuntimeError(f"Слишком длинная кнопка: {article['title']}")
            for page in article["pages"] + rubric["welcome"]:
                if len(page) > 4000:
                    raise RuntimeError(f"Страница длиннее 4000: {article['title']}")


if __name__ == "__main__":
    data = build()
    print(f"rubrics={len(data['rubrics'])} file={OUT}")
