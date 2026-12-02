from types import SimpleNamespace

from conftest import FakeClient, reply

from novel_translate.book import (
    chapter_path,
    export_markdown,
    load_book,
    read_json,
    write_json_atomic,
)
from novel_translate.critic import parse_batch_critic_json, review_book


def test_batch_parse_salvages_chapters_from_broken_json():
    raw = ('{"chapters": {"1": {"scores": {"en": 5}, "issues": {"en": ""}}, '
           '"2": {"scores": {"en": 2}, "issues": {"en": ["para 3 wrong"]}}, "3": {broken')
    out = parse_batch_critic_json(raw, [1, 2, 3], ["en"])
    assert out == {1: ({"en": 5}, {"en": ""}), 2: ({"en": 2}, {"en": "para 3 wrong"})}


def test_load_book_reads_txt_and_json(tmp_path):
    (tmp_path / "chapter-2.txt").write_text("# Two\n\nfirst\n\nsecond\n", encoding="utf-8")
    (tmp_path / "x.json").write_text('{"number": 1, "title": "One", "paragraphs": ["p"]}',
                                     encoding="utf-8")
    book = load_book(tmp_path)
    assert [(c["number"], c["title"], c["paragraphs"]) for c in book] == [
        (1, "One", ["p"]), (2, "Two", ["first", "second"])]


def test_review_keeps_correction_only_when_it_scores_higher(tmp_path):
    ch = {"number": 1, "title": "第一章", "paragraphs": ["他笑了。"]}
    write_json_atomic(chapter_path(tmp_path, "en", 1),
                      {"number": 1, "title": "Ch 1", "paragraphs": ["He smiles."]})
    critic = FakeClient([
        '{"chapters": {"1": {"scores": {"en": 2}, "issues": {"en": "wrong tense"}}}}',
        '{"chapters": {"1": {"scores": {"en": 5}, "issues": {"en": ""}}}}',
    ])
    translator = FakeClient([reply("en", ["Chapter 1", "He smiled."])])
    opts = SimpleNamespace(batch=5, min_score=4, max_tokens=1000)
    fixed = review_book(critic, translator, [ch], ["en"], {"en": "sys"}, series={},
                        glossary=[], source_lang="zh", opts=opts, out_dir=tmp_path,
                        log=lambda *_: None)
    data = read_json(chapter_path(tmp_path, "en", 1))
    assert fixed == 1 and data["paragraphs"] == ["He smiled."]
    assert data["quality_score"] == 5 and data["critiqued"] is True
    assert "[CORRECTION]" in translator.calls[0] and "wrong tense" in translator.calls[0]
    dest, n = export_markdown(tmp_path, "en")
    assert n == 1 and dest.read_text(encoding="utf-8").startswith("## Chapter 1")
