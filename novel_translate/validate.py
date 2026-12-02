"""Reject corrupt model output before it is written, so the chunk is retried
instead of a broken chapter reaching readers."""

import re

_CJK = re.compile(r"[㐀-䶿一-鿿]")
_HIRA_KATA = re.compile(r"[぀-ヿ]")
_HANGUL = re.compile(r"[가-힯]")
_CYR = re.compile(r"[а-яёА-ЯЁіїєґІЇЄҐўЎ]")
# One token mixing Cyrillic and Latin letters ("гордыйSect"). A spaced
# parenthetical like «Не Ли (Ni Li)» is two tokens and does not match.
_MIXED_TOKEN = re.compile(
    r"\b\w*[а-яёА-ЯЁ]\w*[a-zA-Z]\w*\b|\b\w*[a-zA-Z]\w*[а-яёА-ЯЁ]\w*\b"
)

CJK_LANGS = {"zh", "ja", "ko"}
CYRILLIC_LANGS = {"ru", "uk", "be", "bg", "sr", "mk", "kk"}


def _latin_paragraph_ratio(paras):
    """Share of paragraphs with no Cyrillic and at least 40 Latin letters."""
    if not paras:
        return 0.0
    latin = sum(1 for p in paras
                if not _CYR.search(p)
                and sum(c.isascii() and c.isalpha() for c in p) >= 40)
    return latin / len(paras)


def validate_output(lang, paras, source_lang=None):
    """A short reason string if `paras` look corrupt, else None.

    From a Chinese source no Han glyph may survive. Japanese and Korean
    sources get a small budget (10 glyphs or 0.05% of the text): names in
    kana or the 々 mark sometimes survive legitimately."""
    if lang not in CJK_LANGS:
        text = "\n".join(paras)
        budget = max(10, len(text) // 2000) if source_lang in ("ja", "ko") else 0
        cjk = len(_CJK.findall(text)) + len(_HIRA_KATA.findall(text))
        if cjk > budget or len(_HANGUL.findall(text)) > budget:
            return "source_script_leak"
    if lang in CYRILLIC_LANGS:
        if any(_MIXED_TOKEN.search(p) for p in paras):
            return "mixed_cyr_latin_token"
        if len(paras) > 5 and _latin_paragraph_ratio(paras) >= 0.20:
            return "wrong_language"
    return None
