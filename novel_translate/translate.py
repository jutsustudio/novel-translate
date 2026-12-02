"""Chapter translation: one LLM call per (chapter, language), long chapters
in chunks, every reply checked for paragraph count and corrupt text.

Each chunk must come back with exactly as many paragraphs as it was sent.
That hard gate catches the model silently merging or dropping paragraphs,
which otherwise drifts the whole chapter out of alignment."""

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from .book import chapter_path, count_words, read_json, write_json_atomic
from .clean import clean_source
from .glossary import filter_for_chapter
from .llm import LLMError
from .prompts import lang_name
from .validate import validate_output

CONTEXT_TAIL = 3            # paragraphs carried from one chunk to the next
MAX_TOKENS_PER_PARA = 320

_LANG_MARKER = re.compile(r"\[\[\[\s*lang:([a-zA-Z]{2})\s*\]\]\]")
_END_MARKER = re.compile(r"\[\[\[\s*end\s*\]\]\]")
_ANY_MARKER = re.compile(r"\[\[\[\s*(?:lang:\w+|end)\s*\]\]\]")


class ChapterBudgetExceeded(RuntimeError):
    """A chapter ran past translate.chapter_budget_s."""


def _check_budget(deadline, what):
    if deadline is not None and time.monotonic() > deadline:
        raise ChapterBudgetExceeded(f"time budget exceeded before {what}")


def parse_lang_blocks(text):
    """Split a delimited multi-language reply into {lang: chapter text}."""
    parts = _LANG_MARKER.split(_END_MARKER.split(text)[0])
    return {parts[i].lower(): parts[i + 1].strip()
            for i in range(1, len(parts) - 1, 2)}


def parse_paragraphs(raw, lang):
    """Paragraphs of the `lang` block. Falls back to the whole reply when the
    model dropped the marker but still wrote paragraphed text."""
    text = parse_lang_blocks(raw).get(lang)
    if not text:
        cleaned = _ANY_MARKER.sub("", raw).strip()
        text = cleaned if "\n\n" in cleaned else ""
    paras = [b.strip() for b in re.split(r"\n{2,}", text) if b.strip()]
    # "Title\nFirst paragraph": the model sometimes skips the blank line.
    if paras and "\n" in paras[0]:
        head, rest = paras[0].split("\n", 1)
        paras[0:1] = [head.strip(), rest.strip()]
    return paras or None


def build_user_message(blocks, series, gloss_lines, source_lang, target_langs,
                       context_prev=None):
    parts = [
        (f"[SERIES] {series.get('title', '')}. "
         f"Original language: {lang_name(source_lang)}."),
        f"[TARGET_LANGUAGES] {', '.join(target_langs)}",
    ]
    if gloss_lines:
        parts.append("[GLOSSARY]\n" + "\n".join(gloss_lines))
    if context_prev:
        ctx = []
        for lang, n, tail in context_prev:
            label = "previous part" if n < 0 else f"ch.{n}"
            ctx.append(f"  --- {lang}, {label} closing ---")
            ctx.extend(f"  {p}" for p in tail)
        parts.append("[CONTEXT_PREV]\n" + "\n".join(ctx))
    parts.append("[SOURCE]\n" + "\n\n".join(blocks))
    parts.append("[END]")
    return "\n".join(parts)


_tail_cache = {}
_tail_lock = threading.Lock()


def _read_tail(path, n):
    key = (str(path), n)
    with _tail_lock:
        if key not in _tail_cache:
            try:
                paras = read_json(path).get("paragraphs") or []
            except (OSError, ValueError):
                paras = []
            _tail_cache[key] = [p for p in paras[-n:] if isinstance(p, str) and p.strip()]
        return _tail_cache[key]


def collect_context_prev(out_dir, lang, number, n_prev=2, tail=4):
    """Closing paragraphs of the `n_prev` nearest translated chapters before
    `number`, oldest first, as [(lang, chapter, paragraphs)]."""
    found = []
    for n in range(number - 1, max(0, number - 30), -1):
        if len(found) >= n_prev:
            break
        path = chapter_path(out_dir, lang, n)
        if path.exists():
            paras = _read_tail(path, tail)
            if paras:
                found.append((lang, n, paras))
    return found[::-1]


def translate_chunk(client, system, blocks, lang, *, series, gloss_lines,
                    source_lang, context_prev, chunk_idx=0, total_chunks=1,
                    retries=5, max_tokens=32000, deadline=None, mismatch=None):
    """Translate `blocks`, insisting on exactly len(blocks) paragraphs back.

    After `retries` attempts the closest reply within 10% of the expected
    count is accepted and flagged through `mismatch`; anything farther off
    returns None so the chapter fails cleanly."""
    expected = len(blocks)
    user = build_user_message(blocks, series, gloss_lines, source_lang, [lang],
                              context_prev)
    if total_chunks > 1:
        user = (f"[CHUNK_INFO] This is chunk {chunk_idx + 1} of {total_chunks}. "
                f"Translate every one of the {expected} source paragraphs below. "
                f"Output MUST contain exactly {expected} paragraphs in the same "
                "order — no merging, no splitting, no skipping.\n" + user)
    # A clean translation of N paragraphs fits in N*320+600 tokens; the cap
    # stops a reasoning model from ballooning a small chunk.
    cap = min(max_tokens, expected * MAX_TOKENS_PER_PARA + 600)
    validation_fail, best, best_diff = None, None, expected + 1
    for attempt in range(retries):
        _check_budget(deadline, f"chunk {chunk_idx + 1}/{total_chunks} "
                                f"attempt {attempt + 1}")
        paras = parse_paragraphs(
            client.chat(system, user, temperature=0.3, max_tokens=cap), lang)
        if paras is None:
            continue
        reason = validate_output(lang, paras, source_lang)
        if reason:
            validation_fail = reason
            continue
        diff = abs(len(paras) - expected)
        if diff == 0:
            return paras
        if diff < best_diff:
            best, best_diff = paras, diff
    if validation_fail and best is None:
        raise LLMError(f"validation failed after retries: {validation_fail}")
    if best is not None and best_diff <= max(1, expected // 10):
        if mismatch is not None:
            mismatch.append(True)
        return best
    return None


def translate_chapter(client, system, chapter, lang, *, series, glossary,
                      source_lang, opts, out_dir=None, mismatch=None,
                      max_tokens=32000):
    """(title, paragraphs) of `chapter` in `lang`, or None on failure.

    Chapters over `opts.chunk_threshold` paragraphs go in `opts.chunk_size`
    pieces; each piece gets the previous piece's closing paragraphs as
    context so voice and pronouns carry across the seam."""
    deadline = (time.monotonic() + opts.chapter_budget_s
                if opts.chapter_budget_s else None)
    title, paras = clean_source(chapter, source_lang)
    blocks = ([title] if title else []) + paras
    if not blocks:
        return None
    gloss = filter_for_chapter(glossary, blocks)
    context = []
    if out_dir is not None and opts.context_chapters:
        context = collect_context_prev(out_dir, lang, chapter["number"],
                                       n_prev=opts.context_chapters)
    size = len(blocks) if len(blocks) <= opts.chunk_threshold else opts.chunk_size
    chunks = [blocks[i:i + size] for i in range(0, len(blocks), size)]
    out = []
    for idx, chunk in enumerate(chunks):
        _check_budget(deadline, f"chunk {idx + 1}/{len(chunks)}")
        result = translate_chunk(
            client, system, chunk, lang, series=series, gloss_lines=gloss,
            source_lang=source_lang, context_prev=context, chunk_idx=idx,
            total_chunks=len(chunks), retries=opts.chunk_retries,
            max_tokens=max_tokens, deadline=deadline, mismatch=mismatch)
        if result is None:
            return None
        out.extend(result)
        context = [(lang, -1, result[-CONTEXT_TAIL:])]
    return out[0], out[1:]


def translate_book(client, chapters, targets, systems, *, series, glossary,
                   source_lang, opts, out_dir, force=False, max_tokens=32000,
                   log=print):
    """Translate every (chapter, language) pair not yet on disk.

    `systems` maps each target language to its system prompt. Returns
    (written, failed) counts. Stops early after a long run of consecutive
    failures: that means the endpoint or key is down, not the chapters."""
    units = [(ch, lang) for ch in chapters for lang in targets
             if force or not chapter_path(out_dir, lang, ch["number"]).exists()]
    if not units:
        log("Nothing to translate: every chapter is already on disk.")
        return 0, 0
    log(f"Translating {len(units)} chapter-language unit(s) with {client.model}")
    abort_after = max(30, opts.concurrency * 2 + 3)
    written = failed = streak = 0
    lock = threading.Lock()

    def work(ch, lang):
        mismatch = []
        result = translate_chapter(
            client, systems[lang], ch, lang, series=series, glossary=glossary,
            source_lang=source_lang, opts=opts, out_dir=out_dir,
            mismatch=mismatch, max_tokens=max_tokens)
        if result is None:
            return False
        title, paras = result
        data = {
            "number": ch["number"],
            "title": title,
            "paragraphs": paras,
            "word_count": count_words(paras),
            "translated_from": source_lang,
            "translation_model": client.model,
            "quality_score": None,
        }
        if mismatch:
            data["count_mismatch"] = True
        write_json_atomic(chapter_path(out_dir, lang, ch["number"]), data)
        return True

    with ThreadPoolExecutor(max_workers=max(1, opts.concurrency)) as pool:
        futures = {pool.submit(work, ch, lang): (ch["number"], lang)
                   for ch, lang in units}
        for fut in as_completed(futures):
            n, lang = futures[fut]
            try:
                ok, err = fut.result(), None
            except (LLMError, ChapterBudgetExceeded) as exc:
                ok, err = False, exc
            with lock:
                if ok:
                    written, streak = written + 1, 0
                    log(f"  ch.{n} [{lang}] done")
                else:
                    failed, streak = failed + 1, streak + 1
                    log(f"  ch.{n} [{lang}] FAILED: {err or 'no valid reply'}")
                if streak >= abort_after:
                    log(f"Stopping: {streak} failures in a row.")
                    for f in futures:
                        f.cancel()
                    break
    return written, failed
