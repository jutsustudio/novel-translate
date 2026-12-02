<p align="center">
  <a href="https://github.com/jutsustudio/mangaki">Mangaki</a> ·
  <a href="https://github.com/jutsustudio/tanaki">tanaki</a> ·
  <a href="https://github.com/jutsustudio/manga-translate">manga-translate</a> ·
  <b>novel-translate</b> ·
  <a href="https://github.com/jutsustudio/chapter-tracker">chapter-tracker</a> ·
  <a href="https://mangaki.app/blog/">Blog</a>
</p>

<p align="center">
  <img src="docs/hero.png" alt="novel-translate: translate web novels chapter by chapter with any chat model" width="100%">
</p>

<p align="center">
  <a href="https://github.com/jutsustudio/novel-translate/actions/workflows/test.yml"><img src="https://github.com/jutsustudio/novel-translate/actions/workflows/test.yml/badge.svg" alt="Tests"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-141414?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/API-any%20OpenAI--compatible-141414" alt="Any OpenAI-compatible API">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-E0402B" alt="MIT"></a>
</p>

<p align="center">
  <a href="https://mangaki.app/novel-translate/">Website</a> ·
  <a href="#install">Install</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#how-it-works">How it works</a>
</p>

---

novel-translate is a command-line tool that translates web novels you already have,
chapter by chapter. Give it a folder of Chinese, Japanese, Korean or English chapters;
it cleans out site watermarks and author's notes, translates each chapter with a chat
model of your choice, checks every reply and writes one JSON file per chapter and
language.

It works with any OpenAI-compatible API: OpenAI, OpenRouter, a local Ollama or
LM Studio, or your own server. With a local model nothing leaves your computer.

## Contents

- [Features](#features)
- [Install](#install)
- [Quick start](#quick-start)
- [Choosing an API](#choosing-an-api)
- [Commands and options](#commands-and-options)
- [Glossary](#glossary)
- [Prompts: languages, genres, series rules](#prompts-languages-genres-series-rules)
- [Configuration file](#configuration-file)
- [Output](#output)
- [How it works](#how-it-works)
- [Contributing](#contributing)
- [License](#license)

## Features

**Keeps the story intact**

- Every chunk must come back with exactly as many paragraphs as it was sent, so the
  model cannot silently merge, split or drop paragraphs. Long chapters go in chunks
  of 20 paragraphs.
- Rejects broken replies before they are written: leftover Chinese or Japanese
  characters, Cyrillic words glued to Latin ones, a chapter that came back in the
  wrong language.
- Strips mirror-site watermarks and the author's "please vote" preambles from the
  source, so they are not translated.

**Stays consistent across hundreds of chapters**

- A glossary pins names, places and cultivation ranks. Each chapter gets only the
  entries that occur in it.
- The closing paragraphs of the previous chapters go along as context, so voice,
  pronouns and running scenes carry over.
- Genre presets for xianxia and murim, language rules for English, Russian, Spanish,
  Portuguese, Indonesian and Vietnamese, and your own series rules on top.

**Checks its own work**

- An optional critic model scores each translation 1–5 in batches and lists concrete
  problems.
- Anything below the bar is re-translated with those notes and kept only if the new
  version scores higher.

**Runs unattended**

- Translates chapters in parallel, skips what is already on disk and picks up where it
  stopped.
- Waits out rate limits and retries network errors; a per-chapter time budget stops a
  stuck chapter from blocking the run.

## Install

You need Python 3.10 or later.

```bash
pipx install git+https://github.com/jutsustudio/novel-translate.git
```

`uv tool install git+https://github.com/jutsustudio/novel-translate.git` works too.

## Quick start

Point it at an API (copy [.env.example](.env.example) to `.env` and fill it in, or
export the variables):

```bash
export OPENAI_API_KEY=sk-...
export OPENAI_MODEL=gpt-6.2-sol
```

Put the chapters in a folder, one file each. A `.txt` or `.md` file has the title on
its first line and paragraphs separated by blank lines; a `.json` file has `title`,
`paragraphs` and optionally `number`. Chapter numbers come from the file names
(`0001.txt`, `chapter-12.md`).

```text
raws/
├── 0001.txt
├── 0002.txt
└── 0003.txt
```

Translate:

```bash
novel-translate run raws/ --from zh --to en,ru --genre xianxia --glossary glossary.txt
```

Translations land in `out/en/0001.json`, `out/ru/0001.json` and so on. To see exactly
what the model receives without spending a request:

```bash
novel-translate run raws/ --from zh --to en --dry-run
```

Score and fix the translations, then join them into one Markdown file per language:

```bash
novel-translate review raws/ --from zh --to en,ru
novel-translate export --to en,ru
```

## Choosing an API

novel-translate talks to any server that speaks the OpenAI chat completions API.
Set these in the environment or in a `.env` file in the folder you run it from:

| Variable | Meaning |
|---|---|
| `OPENAI_BASE_URL` | API root. Empty means `https://api.openai.com/v1`. |
| `OPENAI_API_KEY` | API key. Not needed for a local server. |
| `OPENAI_MODEL` | Model name, unless `--model` or the config file sets one. |
| `LLM_PROXY` | Optional HTTP proxy for API traffic. |

Some working setups:

| Provider | `OPENAI_BASE_URL` | `OPENAI_MODEL` (example) |
|---|---|---|
| OpenAI | *(empty)* | `gpt-6.2-sol` |
| OpenRouter | `https://openrouter.ai/api/v1` | `deepseek/deepseek-v4-pro` |
| Ollama | `http://localhost:11434/v1` | `qwen3.8:27b` |
| LM Studio | `http://localhost:1234/v1` | the model you loaded |

Translation quality depends almost entirely on the model. Small local models handle
plain prose but tend to lose track of names and break the paragraph count; use the
glossary and the critic with them, and try `--dry-run` first to check the prompt.

## Commands and options

| Command | What it does |
|---|---|
| `novel-translate run <raws>` | Translate every chapter not yet in the output folder. |
| `novel-translate review <raws>` | Score translations with the critic and redo the weak ones. |
| `novel-translate export` | Join translated chapters into `out/<lang>.md`. |

Options for `run` and `review`:

| Option | Meaning |
|---|---|
| `--from LANG` | Source language: `zh`, `ja`, `ko`, `en`, … |
| `--to LANGS` | Target languages, comma-separated: `en,ru`. |
| `--chapters A-B` | Only chapters A to B (`--chapters 12` for one). |
| `--title TEXT` | Series title, given to the model as context. |
| `--genre NAME` | Prompt preset: `xianxia` or `murim`. |
| `--glossary FILE` | Glossary file, see [Glossary](#glossary). |
| `--rules FILE` | Your own series rules, appended to the prompt. |
| `--model NAME` | Model name; overrides `OPENAI_MODEL`. |
| `--concurrency N` | Chapters translated in parallel (default 4). |
| `--force` | Redo chapters that already have output. |
| `-o, --out DIR` | Output folder (default `out`). |
| `-c, --config FILE` | YAML config, see [Configuration file](#configuration-file). |

Only for `run`:

| Option | Meaning |
|---|---|
| `--critic` | Run the review step right after translating. |
| `--dry-run` | Print the full prompt for the first chapter and stop. |

`export` takes `--to`, `--out` and `--config`.

## Glossary

One entry per line: source term, `=`, translation, optional note in parentheses.
Lines starting with `#` are comments.

```text
林雪 = Lin Xue (female, the sect's youngest elder)
玉灯宗 = Jade Lantern Sect
筑基 = Foundation Establishment
```

Only the entries whose source term occurs in a chapter are sent with it, so a
glossary of a few thousand lines costs nothing extra per request. The critic sees
the same lines and treats any deviation from them as an error.
See [glossary.example.txt](glossary.example.txt).

## Prompts: languages, genres, series rules

The system prompt is assembled from layers, each later one able to override the
earlier ones:

1. **Base rules** — faithful translation, paragraph structure, output markers.
2. **Target-language rules** — [`prompts/lang/`](novel_translate/prompts/lang)
   (`en`, `ru`, `es`, `pt`, `id`, `vi`): typography, dialogue punctuation,
   forms of address, how to render names. Other target languages work with the
   base rules alone.
3. **Genre preset** — [`prompts/genre/`](novel_translate/prompts/genre)
   (`xianxia`, `murim`): cultivation ranks, martial-arts titles, forms of address.
4. **Series rules** — your `--rules` file, for anything specific to one novel.

Run with `--dry-run` to read the assembled prompt. New languages and genres are
plain Markdown files; see [CONTRIBUTING.md](CONTRIBUTING.md).

## Configuration file

For a long-running series, keep the settings in a YAML file and pass it with
`--config`. Every key is optional, and command-line options win over the file.
The full list with comments is in [config.example.yaml](config.example.yaml).

```yaml
source:
  lang: zh
  title: The Jade Lantern Sect
  description: A failed disciple finds a lantern that remembers every death.

targets: [en, ru]
genre: xianxia

translate:
  glossary: glossary.txt
  concurrency: 4
  chapter_budget_s: 900

critic:
  enabled: true
  model: gpt-6.2-astra   # can differ from the translator
  min_score: 4
```

## Output

One JSON file per chapter and language, `out/<lang>/<number>.json`:

```json
{
  "number": 1,
  "title": "Chapter 1: The Lantern",
  "paragraphs": ["…", "…"],
  "word_count": 2140,
  "translated_from": "zh",
  "translation_model": "gpt-6.2-sol",
  "quality_score": 5,
  "critiqued": true
}
```

`quality_score` is the critic's score, or `null` before review. `count_mismatch: true`
marks a chapter where a chunk came back one or two paragraphs off after all retries
and was accepted anyway; worth a look. `novel-translate export` joins the chapters
into `out/<lang>.md`.

## How it works

1. **Clean.** Site junk and the author's preamble are removed from the source.
2. **Prompt.** The system prompt is the base rules plus the target-language rules,
   the genre preset and your series rules.
3. **Translate.** Each chapter and language is one unit. The model gets the glossary
   lines that occur in the chapter, the end of the previous chapters and the source,
   and answers between `[[[lang:xx]]]` and `[[[end]]]` markers.
4. **Validate.** The paragraph count and the text are checked; a bad reply is retried.
5. **Review** (optional). A critic model scores batches of chapters; weak translations
   are redone with its notes.

## Contributing

Bug reports, prompt improvements and new language or genre presets are welcome.
See [CONTRIBUTING.md](CONTRIBUTING.md) for setup and the pull request checklist.

Please translate only works you have the right to translate, and do not open issues
or pull requests that include copyrighted chapters.

## Related

- [manga-translate](https://github.com/jutsustudio/manga-translate): translates manga and manhwa
  pages on your own machine with any OpenAI-compatible API.
- [Mangaki](https://mangaki.app/): a calm reader for manga, manhwa and webtoons on iPhone and
  iPad ([source](https://github.com/jutsustudio/mangaki)).
- [tanaki](https://github.com/jutsustudio/tanaki): a tiny Komga-compatible server for a folder
  of CBZ files.
- [chapter-tracker](https://github.com/jutsustudio/chapter-tracker): your own reading list for
  manga, manhwa, manhua and novels on Cloudflare's free plan.

## License

MIT. See [LICENSE](LICENSE).
