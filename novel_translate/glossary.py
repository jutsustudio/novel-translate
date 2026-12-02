"""Glossary file: one "source = translation (note)" entry per line."""

import re

from .config import resolve

# "src = …" is the documented format; "src → …" is accepted for glossaries
# exported by older pipelines.
_SRC = re.compile(r"^\s*(\S.*?)\s*(?:=|→)")


def load_glossary(path):
    """Glossary file -> list of entry lines, without blanks and # comments."""
    if not path:
        return []
    with open(resolve(path), encoding="utf-8") as fh:
        return [ln.strip() for ln in fh.read().splitlines()
                if ln.strip() and not ln.lstrip().startswith("#")]


def filter_for_chapter(lines, source_blocks):
    """Keep only entries whose source term appears in this chapter.

    A full glossary runs to hundreds of lines while a chapter uses a handful;
    the rest wastes tokens and gives the model irrelevant names to anchor on.
    Lines without a recognisable source term are kept so a hand-edited line
    with a broken format is never silently dropped."""
    haystack = "\n".join(source_blocks)
    kept = []
    for line in lines:
        m = _SRC.match(line)
        if m is None or m.group(1).strip() in haystack:
            kept.append(line)
    return kept
