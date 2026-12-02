from novel_translate.clean import clean_source, strip_author_preamble
from novel_translate.glossary import filter_for_chapter
from novel_translate.llm import _parse_reset_seconds, extract_json
from novel_translate.translate import parse_lang_blocks, parse_paragraphs
from novel_translate.validate import validate_output


def test_parse_lang_blocks_splits_languages_and_stops_at_end():
    raw = "[[[lang:EN]]]\nHello\n\n[[[lang:ru]]]\nПривет\n[[[end]]]\ntrailing junk"
    assert parse_lang_blocks(raw) == {"en": "Hello", "ru": "Привет"}


def test_parse_paragraphs_falls_back_when_marker_missing():
    assert parse_paragraphs("Title\n\nBody one\n\nBody two", "en") == [
        "Title", "Body one", "Body two"]
    assert parse_paragraphs("single line, no paragraphs", "en") is None


def test_parse_paragraphs_splits_title_glued_to_first_paragraph():
    assert parse_paragraphs("[[[lang:en]]]\nTitle\nFirst\n\nSecond\n[[[end]]]", "en") == [
        "Title", "First", "Second"]


def test_validate_catches_leaks_and_mixed_tokens():
    assert validate_output("en", ["He met 林雪."], "zh") == "source_script_leak"
    assert validate_output("ru", ["гордыйSect поднялся"], "zh") == "mixed_cyr_latin_token"
    assert validate_output("ru", ["Не Ли (Ni Li) кивнула."], "zh") is None
    assert validate_output("zh", ["林雪"], "en") is None


def test_validate_flags_english_in_a_russian_chapter():
    english = "The disciple walked up the mountain path in complete silence today."
    assert validate_output("ru", ["Глава"] + [english] * 6, "zh") == "wrong_language"


def test_author_preamble_with_divider_is_dropped():
    paras = ["今天是中秋节，祝大家节日快乐", "———", "林雪推开了门。"]
    assert strip_author_preamble(paras) == ["林雪推开了门。"]
    assert strip_author_preamble(["林雪今天推开了门。"]) == ["林雪今天推开了门。"]


def test_clean_source_drops_site_junk_and_duplicate_title():
    ch = {"title": "第一章 雪", "paragraphs": ["第一章 雪", "请记住本站域名", "正文。"]}
    assert clean_source(ch, "zh") == ("第一章 雪", ["正文。"])


def test_glossary_filtered_to_terms_in_chapter():
    lines = ["林雪 = Lin Xue", "陆沉 → Lu Chen", "free-form note"]
    assert filter_for_chapter(lines, ["林雪笑了"]) == ["林雪 = Lin Xue", "free-form note"]


def test_extract_json_tolerates_fences_and_prose():
    assert extract_json('Sure:\n```json\n{"a": 1}\n```') == {"a": 1}


def test_parse_reset_seconds():
    assert _parse_reset_seconds("Usage limit reached. Resets in 1 hr 30 min") == 5400
    assert _parse_reset_seconds("server error") is None
