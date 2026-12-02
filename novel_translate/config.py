"""Configuration: built-in defaults, optionally overridden by a YAML file."""

import copy
import os
from types import SimpleNamespace

import yaml

PKG_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULTS = {
    "source": {
        "lang": "zh",
        "title": "",
        "description": "",
    },
    "targets": ["en"],
    "genre": None,
    "llm": {
        "api_base": None,       # empty = $OPENAI_BASE_URL or api.openai.com
        "model": None,          # empty = $OPENAI_MODEL
        "max_tokens": 32000,
        "timeout": 240,
        "retries": 4,
        "reasoning_effort": None,
    },
    "translate": {
        "glossary": None,
        "rules": None,
        "concurrency": 4,
        "context_chapters": 2,
        "chunk_threshold": 30,
        "chunk_size": 20,
        "chunk_retries": 5,
        "chapter_budget_s": 900,
    },
    "critic": {
        "enabled": False,
        "model": None,
        "min_score": 4,
        "batch": 5,
        "max_tokens": 24000,
    },
    "paths": {"output": "out"},
}


def _deep_merge(base, override):
    """Recursively merge `override` into a copy of `base`."""
    out = copy.deepcopy(base)
    for key, val in (override or {}).items():
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], val)
        else:
            out[key] = val
    return out


def _namespace(obj):
    """Recursively turn dicts into attribute-accessible namespaces."""
    if isinstance(obj, dict):
        return SimpleNamespace(**{k: _namespace(v) for k, v in obj.items()})
    return obj


def resolve(path):
    """Resolve a config path: absolute, relative to the working directory,
    or relative to the package (bundled prompts)."""
    path = os.path.expanduser(path)
    if os.path.isabs(path) or os.path.exists(path):
        return path
    bundled = os.path.join(PKG_DIR, path)
    return bundled if os.path.exists(bundled) else path


def load_config(path=None):
    """Built-in defaults, merged with the YAML file at `path` if given."""
    user = {}
    if path:
        with open(path, encoding="utf-8") as fh:
            user = yaml.safe_load(fh) or {}
    return _namespace(_deep_merge(DEFAULTS, user))
