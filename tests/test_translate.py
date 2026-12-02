from conftest import FakeClient, reply

from novel_translate.book import chapter_path, read_json
from novel_translate.translate import translate_book, translate_chapter


def _chapter(n_paras, number=1):
    return {"number": number, "title": "第一章",
            "paragraphs": [f"段落{i}。" for i in range(n_paras)]}


def _echo(lang):
    """A model that translates every [SOURCE] paragraph one to one."""
    def answer(user):
        source = user.split("[SOURCE]\n", 1)[1].rsplit("\n[END]", 1)[0]
        return reply(lang, [f"P{i}" for i, _ in enumerate(source.split("\n\n"))])
    return answer


def test_long_chapter_is_chunked_and_reassembled(opts):
    client = FakeClient([_echo("en")] * 3)
    title, paras = translate_chapter(client, "sys", _chapter(44), "en", series={},
                                     glossary=[], source_lang="zh", opts=opts)
    assert len(client.calls) == 3                     # 45 blocks -> 20 + 20 + 5
    assert len(paras) == 44 and title == "P0"
    assert "[CHUNK_INFO] This is chunk 2 of 3" in client.calls[1]
    assert "previous part closing" in client.calls[1]


def test_wrong_paragraph_count_is_retried(opts):
    client = FakeClient([reply("en", ["T", "only one"]), reply("en", ["T", "a", "b"])])
    assert translate_chapter(client, "sys", _chapter(2), "en", series={},
                             glossary=[], source_lang="zh", opts=opts) == ("T", ["a", "b"])


def test_near_miss_is_accepted_and_flagged(opts):
    client = FakeClient([reply("en", ["T", "a"])] * 3)
    mismatch = []
    result = translate_chapter(client, "sys", _chapter(2), "en", series={},
                               glossary=[], source_lang="zh", opts=opts, mismatch=mismatch)
    assert result == ("T", ["a"]) and mismatch == [True]


def test_translate_book_writes_and_skips_existing(tmp_path, opts):
    chapters = [_chapter(2, 1), _chapter(2, 2)]
    client = FakeClient([_echo("en")] * 2)
    written, failed = translate_book(client, chapters, ["en"], {"en": "sys"}, series={},
                                     glossary=[], source_lang="zh", opts=opts,
                                     out_dir=tmp_path, log=lambda *_: None)
    assert (written, failed) == (2, 0)
    data = read_json(chapter_path(tmp_path, "en", 1))
    assert data["paragraphs"] == ["P1", "P2"] and data["translated_from"] == "zh"
    assert translate_book(client, chapters, ["en"], {"en": "sys"}, series={},
                          glossary=[], source_lang="zh", opts=opts,
                          out_dir=tmp_path, log=lambda *_: None) == (0, 0)
