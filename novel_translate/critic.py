"""Quality review: a second model scores translations 1–5 in batches, and
every language below the bar is re-translated with the critic's notes and
kept only if the new version scores higher."""

import json
import re

from .book import chapter_path, read_json, write_json_atomic
from .clean import clean_source
from .glossary import filter_for_chapter
from .llm import LLMError, extract_json
from .prompts import critic_prompt
from .translate import build_user_message, parse_paragraphs
from .validate import validate_output


def _series_header(series):
    synopsis = series.get("description") or ""
    head = f"{series.get('title', '')}\n{synopsis}".strip()
    return f"[SERIES]\n{head}" if head else None


def _translation_block(lang, title, paras):
    return f"\n--- TRANSLATION ({lang}) ---\n" + "\n\n".join([title, *paras])


def build_batch_critic_message(items, source_lang, *, series, gloss_lines=None,
                               prev_context=None):
    """One critic call for N chapters. Each item is {"number", "source_blocks",
    "translations": {lang: (title, paragraphs)}}."""
    parts = [p for p in [_series_header(series)] if p]
    if gloss_lines:
        parts.append("[GLOSSARY] — the canonical rendering of every term; a "
                     "translation that diverges from these is wrong:\n"
                     + "\n".join(gloss_lines))
    if prev_context:
        parts.append("[PRECEDING CHAPTER] — reference for continuity of names, "
                     "terms and voice. Context only — do NOT score it:\n"
                     + prev_context)
    parts.append(f"[CHAPTERS BATCH] — score each of these {len(items)} chapters "
                 "INDEPENDENTLY against its own source.")
    for item in items:
        parts.append(f"\n=== CHAPTER {item['number']} ===")
        parts.append(f"SOURCE ({source_lang}):\n" + "\n\n".join(item["source_blocks"]))
        for lang, (title, paras) in item["translations"].items():
            parts.append(_translation_block(lang, title, paras))
    keys = ", ".join(f'"{item["number"]}"' for item in items)
    parts.append(
        "\nReturn ONE JSON object — no markdown fences, no prose. Top-level key "
        f"is `chapters`. Every chapter in this batch ({keys}) MUST have an entry, "
        "keyed by its number as a string, with `scores` (integer 1-5 per "
        "language) and `issues` (string per language; empty when the score is "
        "4 or 5):\n"
        '{"chapters": {"<chapter_number>": {"scores": {"ru": 5, "en": 4}, '
        '"issues": {"ru": "", "en": "para 3 mistranslates ..."}}}}'
    )
    return "\n".join(parts)


def _slice_balanced_object(text, start):
    """The balanced `{...}` starting at text[start], ignoring braces inside
    JSON strings; None if it never closes."""
    if start >= len(text) or text[start] != "{":
        return None
    depth, in_str, escape = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if escape:
            escape = False
        elif ch == "\\":
            escape = True
        elif ch == '"':
            in_str = not in_str
        elif not in_str and ch == "{":
            depth += 1
        elif not in_str and ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return None


def _keys(n):
    return [str(n), f"ch_{n}", f"chapter_{n}", f"{n:04d}"]


def _fallback_extract_chapter(text, n):
    """Parse just the `"<n>": {...}` block of a reply whose overall JSON is
    broken, so one malformed chapter does not lose the whole batch."""
    for key in _keys(n):
        m = re.search(rf'"{re.escape(key)}"\s*:\s*(\{{)', text)
        block = m and _slice_balanced_object(text, m.start(1))
        if not block:
            continue
        for candidate in (block, re.sub(r",(\s*[}\]])", r"\1", block)
                          .replace("“", '"').replace("”", '"')):
            try:
                return json.loads(candidate)
            except ValueError:
                pass
    return None


def _collect(entry, langs):
    raw_scores = entry.get("scores") or {}
    raw_issues = entry.get("issues") or {}
    scores, issues = {}, {}
    for lang in langs:
        s = raw_scores.get(lang)
        if isinstance(s, (int, float)):
            scores[lang] = int(s)
        iss = raw_issues.get(lang)
        if isinstance(iss, list):
            iss = " ".join(str(x).strip() for x in iss if str(x).strip())
        issues[lang] = iss.strip() if isinstance(iss, str) else ""
    return scores, issues


def parse_batch_critic_json(raw, numbers, langs):
    """{chapter_number: (scores, issues)} for every chapter that parsed.
    Missing chapters are simply absent; the next review run retries them."""
    try:
        obj = extract_json(raw)
        chapters = obj.get("chapters") or obj
    except ValueError:
        chapters = {}
    out = {}
    for n in numbers:
        entry = next((chapters[k] for k in _keys(n)
                      if isinstance(chapters.get(k), dict)), None)
        if entry is None:
            entry = _fallback_extract_chapter(raw, n)
        if isinstance(entry, dict):
            out[n] = _collect(entry, langs)
    return out


def correct_language(client, system, chapter, lang, problems, *, series,
                     gloss_lines, source_lang, max_tokens=32000, rejected=None):
    """Re-translate one language with the critic's notes as a correction
    brief. (title, paragraphs), or None when the reply is short or corrupt;
    a validator rejection reason is appended to `rejected`."""
    title, paras = clean_source(chapter, source_lang)
    blocks = ([title] if title else []) + paras
    user = build_user_message(blocks, series, gloss_lines, source_lang, [lang])
    if problems:
        user = (f"[CORRECTION] The previous translation into '{lang}' had these "
                f"problems:\n{problems}\nProduce a corrected translation that "
                "fixes every one of them while still following all the rules "
                "below.\n\n" + user)
    out = parse_paragraphs(
        client.chat(system, user, temperature=0.3, max_tokens=max_tokens), lang)
    if not out or len(out) < max(1, int(len(blocks) * 0.6)):
        return None
    reason = validate_output(lang, out, source_lang)
    if reason:
        if rejected is not None:
            rejected.append(reason)
        return None
    return out[0], out[1:]


def _prev_context(chapter, targets, source_lang, out_dir):
    if chapter is None:
        return None
    title, paras = clean_source(chapter, source_lang)
    parts = [f"SOURCE ({source_lang}):\n" + "\n\n".join(([title] if title else []) + paras)]
    for lang in targets:
        path = chapter_path(out_dir, lang, chapter["number"])
        if path.exists():
            d = read_json(path)
            parts.append(_translation_block(lang, d.get("title", ""), d.get("paragraphs", [])))
    return "\n".join(parts)


def review_book(critic_client, translator, chapters, targets, systems, *,
                series, glossary, source_lang, opts, out_dir, force=False,
                log=print):
    """Score every translated chapter not yet reviewed; fix the weak ones.

    `opts` is the `critic` config section. Returns the number of chapter
    files whose translation was replaced by a correction."""
    system = critic_prompt()
    prev_by_number = {c["number"]: p for p, c in zip([None, *chapters], chapters)}
    todo = []
    for ch in chapters:
        paths = {lang: chapter_path(out_dir, lang, ch["number"]) for lang in targets}
        data = {lang: read_json(p) for lang, p in paths.items() if p.exists()}
        if force:
            pending = data
        else:
            pending = {lang: d for lang, d in data.items() if not d.get("critiqued")}
        if pending:
            todo.append((ch, pending))
    if not todo:
        log("Nothing to review.")
        return 0
    log(f"Reviewing {len(todo)} chapter(s) with {critic_client.model}")
    fixed = 0
    for i in range(0, len(todo), max(1, opts.batch)):
        batch = todo[i:i + opts.batch]
        items = []
        for ch, pending in batch:
            title, paras = clean_source(ch, source_lang)
            items.append({
                "number": ch["number"],
                "source_blocks": ([title] if title else []) + paras,
                "translations": {lang: (d.get("title", ""), d.get("paragraphs", []))
                                 for lang, d in pending.items()},
            })
        gloss = filter_for_chapter(glossary, [b for it in items for b in it["source_blocks"]])
        prev = _prev_context(prev_by_number[batch[0][0]["number"]], targets,
                             source_lang, out_dir)
        langs = sorted({lang for _, pending in batch for lang in pending})
        try:
            raw = critic_client.chat(
                system,
                build_batch_critic_message(items, source_lang, series=series,
                                           gloss_lines=gloss, prev_context=prev),
                temperature=0.0, max_tokens=opts.max_tokens)
        except LLMError as exc:
            log(f"  batch from ch.{items[0]['number']} FAILED: {exc}")
            continue
        verdicts = parse_batch_critic_json(raw, [it["number"] for it in items], langs)
        for (ch, pending), item in zip(batch, items):
            n = ch["number"]
            if n not in verdicts:
                log(f"  ch.{n}: no verdict, retry on the next run")
                continue
            scores, issues = verdicts[n]
            for lang, data in pending.items():
                score = scores.get(lang)
                if score is None:
                    continue
                critiqued = True
                if score < opts.min_score:
                    result, critiqued = _try_fix(
                        critic_client, translator, system, systems[lang], ch,
                        item, lang, score, issues.get(lang, ""), series=series,
                        gloss=gloss, source_lang=source_lang, log=log)
                    if result:
                        (data["title"], data["paragraphs"]), score = result
                        data.pop("count_mismatch", None)
                        fixed += 1
                data["quality_score"] = score
                if critiqued:
                    data["critiqued"] = True
                write_json_atomic(chapter_path(out_dir, lang, n), data)
                log(f"  ch.{n} [{lang}] score {score}")
    return fixed


def _try_fix(critic_client, translator, critic_system, system, chapter, item,
             lang, score, problems, *, series, gloss, source_lang, log):
    """((title, paragraphs), new_score) when a correction beats `score`,
    else None; plus whether the chapter counts as reviewed."""
    n = chapter["number"]
    rejected = []
    try:
        fix = correct_language(translator, system, chapter, lang, problems,
                               series=series, gloss_lines=gloss,
                               source_lang=source_lang, rejected=rejected)
    except LLMError as exc:
        log(f"  ch.{n} [{lang}] correction FAILED: {exc}")
        return None, False
    if fix is None:
        log(f"  ch.{n} [{lang}] correction rejected: {rejected or 'short reply'}")
        return None, False
    rescore_item = dict(item, translations={lang: fix})
    try:
        raw = critic_client.chat(
            critic_system,
            build_batch_critic_message([rescore_item], source_lang, series=series,
                                       gloss_lines=gloss),
            temperature=0.0, max_tokens=8000)
    except LLMError:
        return None, True
    new = parse_batch_critic_json(raw, [n], [lang]).get(n, ({}, {}))[0].get(lang)
    if new is not None and new > score:
        log(f"  ch.{n} [{lang}] corrected {score} -> {new}")
        return (fix, new), True
    return None, True
