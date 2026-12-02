import pytest

from novel_translate.prompts import lang_name, translation_prompt


@pytest.mark.parametrize("code", ["en", "ru", "es", "pt", "id", "vi"])
def test_target_language_rules_are_appended(code):
    assert f"## {lang_name(code)} — extra rules" in translation_prompt("zh", code)
