"""System prompts: the universal base, plus per-language and genre rules."""

import os

from .config import PKG_DIR

PROMPTS_DIR = os.path.join(PKG_DIR, "prompts")

LANG_NAMES = {
    "en": "English", "ru": "Russian", "zh": "Chinese", "ja": "Japanese",
    "ko": "Korean", "es": "Spanish", "pt": "Portuguese", "id": "Indonesian",
    "vi": "Vietnamese", "fr": "French", "de": "German", "uk": "Ukrainian",
}


def lang_name(code):
    return LANG_NAMES.get(code) or code


def _read(*parts):
    with open(os.path.join(PROMPTS_DIR, *parts), encoding="utf-8") as fh:
        return fh.read().strip()


def genres():
    return sorted(f[:-3] for f in os.listdir(os.path.join(PROMPTS_DIR, "genre"))
                  if f.endswith(".md"))


def critic_prompt():
    return _read("critic.md")


def translation_prompt(source_lang, target_lang, genre=None, rules_path=None):
    """System prompt for translating `source_lang` into `target_lang`."""
    parts = [_read("base.md").replace("{source_lang}", lang_name(source_lang))]
    if os.path.exists(os.path.join(PROMPTS_DIR, "lang", f"{target_lang}.md")):
        parts.append(f"## {lang_name(target_lang)} — extra rules\n\n"
                     + _read("lang", f"{target_lang}.md"))
    if genre:
        if genre not in genres():
            raise ValueError(f"unknown genre {genre!r}; available: {', '.join(genres())}")
        parts.append(f"## Genre: {genre}\n\n" + _read("genre", f"{genre}.md"))
    if source_lang == "en":
        parts.append(
            "## Source-language override\n\n"
            "The source is already English. Translate from the English text; "
            "the source-script rules about Han, kana and Hangul do not apply "
            "to it, but all other rules do."
        )
    if rules_path:
        with open(rules_path, encoding="utf-8") as fh:
            parts.append("## Series rules (these OVERRIDE the rules above)\n\n"
                         + fh.read().strip())
    return "\n\n".join(parts) + "\n"
