"""novel-translate command line."""

import argparse
import sys

from dotenv import load_dotenv

from . import __version__
from .book import export_markdown, load_book
from .clean import clean_source
from .config import load_config
from .critic import review_book
from .glossary import filter_for_chapter, load_glossary
from .llm import LLMClient
from .prompts import translation_prompt
from .translate import build_user_message, translate_book


def _chapter_range(spec):
    lo, _, hi = spec.partition("-")
    return int(lo), int(hi or lo)


def _apply_args(cfg, args):
    if args.source_lang:
        cfg.source.lang = args.source_lang
    if args.to:
        cfg.targets = [t.strip() for t in args.to.split(",") if t.strip()]
    if args.title:
        cfg.source.title = args.title
    if args.genre:
        cfg.genre = args.genre
    if args.glossary:
        cfg.translate.glossary = args.glossary
    if args.rules:
        cfg.translate.rules = args.rules
    if args.model:
        cfg.llm.model = args.model
    if args.out:
        cfg.paths.output = args.out
    if args.concurrency:
        cfg.translate.concurrency = args.concurrency
    if args.critic:
        cfg.critic.enabled = True


def _client(cfg, model=None):
    return LLMClient(model or cfg.llm.model, cfg.llm.api_base,
                     timeout=cfg.llm.timeout, retries=cfg.llm.retries,
                     reasoning_effort=cfg.llm.reasoning_effort)


def _load(cfg, args):
    chapters = load_book(args.input)
    if args.chapters:
        lo, hi = _chapter_range(args.chapters)
        chapters = [c for c in chapters if lo <= c["number"] <= hi]
    if not chapters:
        sys.exit(f"No chapters found in {args.input}")
    glossary = load_glossary(cfg.translate.glossary) if cfg.translate.glossary else []
    systems = {lang: translation_prompt(cfg.source.lang, lang, cfg.genre,
                                        cfg.translate.rules)
               for lang in cfg.targets}
    series = {"title": cfg.source.title, "description": cfg.source.description}
    return chapters, glossary, systems, series


def _review(cfg, chapters, glossary, systems, series, translator, force):
    critic = _client(cfg, cfg.critic.model) if cfg.critic.model else translator
    fixed = review_book(critic, translator, chapters, cfg.targets, systems,
                        series=series, glossary=glossary,
                        source_lang=cfg.source.lang, opts=cfg.critic,
                        out_dir=cfg.paths.output, force=force)
    print(f"Review done: {fixed} translation(s) corrected.")


def cmd_run(cfg, args):
    chapters, glossary, systems, series = _load(cfg, args)
    if args.dry_run:
        lang = cfg.targets[0]
        title, paras = clean_source(chapters[0], cfg.source.lang)
        blocks = ([title] if title else []) + paras
        print(systems[lang])
        print("=" * 72)
        print(build_user_message(blocks, series, filter_for_chapter(glossary, blocks),
                                 cfg.source.lang, [lang]))
        return
    client = _client(cfg)
    written, failed = translate_book(
        client, chapters, cfg.targets, systems, series=series, glossary=glossary,
        source_lang=cfg.source.lang, opts=cfg.translate, out_dir=cfg.paths.output,
        force=args.force, max_tokens=cfg.llm.max_tokens)
    print(f"Translated {written}, failed {failed}. Output: {cfg.paths.output}")
    if cfg.critic.enabled:
        _review(cfg, chapters, glossary, systems, series, client, False)
    if failed:
        sys.exit(1)


def cmd_review(cfg, args):
    chapters, glossary, systems, series = _load(cfg, args)
    _review(cfg, chapters, glossary, systems, series, _client(cfg), args.force)


def cmd_export(cfg, _args):
    for lang in cfg.targets:
        dest, n = export_markdown(cfg.paths.output, lang)
        print(f"{lang}: {n} chapter(s) -> {dest}")


def _common(p, with_input=True):
    if with_input:
        p.add_argument("input", help="folder of source chapters (.txt, .md or .json)")
        p.add_argument("--chapters", metavar="A-B", help="only chapters A to B")
        p.add_argument("--from", dest="source_lang", help="source language (zh, ja, ko, en, ...)")
        p.add_argument("--title", help="series title, given to the model as context")
        p.add_argument("--genre", help="prompt preset, e.g. xianxia or murim")
        p.add_argument("--glossary", help="glossary file (see glossary.example.txt)")
        p.add_argument("--rules", help="extra series rules appended to the prompt")
        p.add_argument("--model", help="model name (default $OPENAI_MODEL)")
        p.add_argument("--concurrency", type=int, help="chapters in parallel")
        p.add_argument("--force", action="store_true", help="redo existing output")
    else:
        for name in ("source_lang", "title", "genre", "glossary", "rules", "model",
                     "concurrency", "force"):
            p.set_defaults(**{name: None})
    p.add_argument("--to", help="target languages, comma-separated (en,ru)")
    p.add_argument("-o", "--out", help="output folder (default out)")
    p.add_argument("-c", "--config", help="YAML config (see config.example.yaml)")


def main(argv=None):
    load_dotenv(".env")
    parser = argparse.ArgumentParser(
        prog="novel-translate",
        description="Translate web novels chapter by chapter with any "
                    "OpenAI-compatible chat model.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="translate chapters")
    _common(run)
    run.add_argument("--critic", action="store_true", help="review and fix after translating")
    run.add_argument("--dry-run", action="store_true",
                     help="print the prompt for the first chapter and stop")
    run.set_defaults(func=cmd_run)

    review = sub.add_parser("review", help="score translations and fix weak ones")
    _common(review)
    review.set_defaults(func=cmd_review, critic=False)

    export = sub.add_parser("export", help="join translated chapters into <lang>.md")
    _common(export, with_input=False)
    export.set_defaults(func=cmd_export, critic=False)

    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    _apply_args(cfg, args)
    try:
        args.func(cfg, args)
    except (RuntimeError, ValueError, OSError) as exc:
        sys.exit(f"error: {exc}")


if __name__ == "__main__":
    main()
