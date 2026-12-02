"""Reading source chapters and writing translated ones."""

import json
import os
import re
import threading
from pathlib import Path

_NUM = re.compile(r"\d+")
_PARA_SPLIT = re.compile(r"\n\s*\n")


def _parse_text(text):
    """Plain text / Markdown chapter: first line is the title, paragraphs are
    separated by blank lines (or by single newlines when there are none)."""
    text = text.replace("\r\n", "\n").strip()
    head, _, body = text.partition("\n")
    title = head.lstrip("#").strip()
    blocks = _PARA_SPLIT.split(body) if _PARA_SPLIT.search(body) else body.split("\n")
    return title, [" ".join(b.split("\n")).strip() for b in blocks if b.strip()]


def _load_file(path):
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        data = json.loads(text)
        return {"title": data.get("title", ""),
                "paragraphs": list(data.get("paragraphs", [])),
                "number": data.get("number")}
    title, paras = _parse_text(text)
    return {"title": title, "paragraphs": paras, "number": None}


def load_book(path):
    """Chapters from a folder of .txt / .md / .json files, sorted by number.

    A chapter's number is its JSON "number" field, else the first number in
    the file name, else its position in name order."""
    root = Path(path)
    files = sorted(p for p in root.iterdir()
                   if p.suffix in (".txt", ".md", ".json") and p.is_file())
    chapters = []
    for idx, f in enumerate(files, 1):
        ch = _load_file(f)
        if ch["number"] is None:
            m = _NUM.search(f.stem)
            ch["number"] = int(m.group()) if m else idx
        ch["number"] = int(ch["number"])
        chapters.append(ch)
    chapters.sort(key=lambda c: c["number"])
    numbers = [c["number"] for c in chapters]
    if len(set(numbers)) != len(numbers):
        raise ValueError(f"{root}: two files map to the same chapter number")
    return chapters


def chapter_path(out_dir, lang, number):
    return Path(out_dir) / lang / f"{number:04d}.json"


def count_words(paras):
    return sum(len(p.split()) for p in paras)


def write_json_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def export_markdown(out_dir, lang):
    """Join every translated chapter of `lang` into out_dir/<lang>.md."""
    files = sorted((Path(out_dir) / lang).glob("*.json"))
    parts = []
    for f in files:
        ch = read_json(f)
        parts.append(f"## {ch.get('title', '')}\n\n" + "\n\n".join(ch.get("paragraphs", [])))
    dest = Path(out_dir) / f"{lang}.md"
    dest.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
    return dest, len(files)
