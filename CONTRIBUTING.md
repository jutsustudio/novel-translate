# Contributing

Thanks for helping. Bug reports, prompt improvements and new language or genre
presets are all welcome.

## Set up

```bash
git clone https://github.com/jutsustudio/novel-translate.git
cd novel-translate
python -m venv .venv && source .venv/bin/activate
pip install -e . pytest ruff
pytest -q && ruff check .
```

The tests use a fake chat client and never call an API.

## Adding a language

Target-language rules live in `novel_translate/prompts/lang/<code>.md` and are
appended to the base prompt for that language. Write them as short, concrete
rules a translator can follow: how to romanize names, which honorifics to keep,
typography (quotes, dashes, dialogue punctuation). Add the language's display
name to `LANG_NAMES` in `novel_translate/prompts.py`.

If the language uses Cyrillic, add its code to `CYRILLIC_LANGS` in
`novel_translate/validate.py` so mixed-script output is caught.

## Adding a genre preset

Add `novel_translate/prompts/genre/<name>.md`. It becomes available as
`--genre <name>`. Keep it about terminology and register (cultivation ranks,
martial-arts titles, forms of address), not about a single series. Series-specific
rules belong in the user's own `--rules` file.

## Pull requests

- One change per pull request, with a test when it changes behaviour.
- `pytest -q` and `ruff check .` must pass.
- Do not commit raws, translations or glossaries of real copyrighted works.
  Use invented examples like the ones in `glossary.example.txt`.
