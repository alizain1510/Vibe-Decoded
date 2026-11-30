"""tree-sitter grammars from tree-sitter-language-pack, loaded without surprise downloads.

tree-sitter-language-pack 1.x does not bundle grammars: `get_parser()` downloads a missing
grammar on first use. Analysis must never reach the network mid-request, so this module only
loads grammars that are already installed, and `download()` (used by the setup command) is the
only place that fetches them.

Set TREE_SITTER_GRAMMAR_DIR to choose where grammars live (the Docker image uses a fixed path);
otherwise the pack's per-user cache is used.
"""

from __future__ import annotations

import os
import threading
from typing import Any

GRAMMAR_DIR_ENV = "TREE_SITTER_GRAMMAR_DIR"
DOCKER_GRAMMAR_DIR = "/opt/grammars"  # where the Dockerfile installs them

_lock = threading.Lock()
_configured = False
_languages: dict[str, Any] = {}


class GrammarMissing(Exception):
    pass


def _pack() -> Any | None:
    """The language pack module, configured once; None if tree-sitter is not installed."""
    global _configured
    try:
        import tree_sitter_language_pack as tslp
    except Exception:
        return None
    with _lock:
        if not _configured:
            # A blank setting (common when a host copies .env.example) must not hide the grammars
            # the Docker image installed, so fall back to the image's folder when it exists.
            cache_dir = (os.getenv(GRAMMAR_DIR_ENV) or "").strip()
            if not cache_dir and os.path.isdir(DOCKER_GRAMMAR_DIR):
                cache_dir = DOCKER_GRAMMAR_DIR
            if cache_dir:
                from tree_sitter_language_pack.options import PackConfig

                tslp.configure(PackConfig(cache_dir=cache_dir))
            _configured = True
    return tslp


def installed() -> set[str]:
    pack = _pack()
    if pack is None:
        return set()
    try:
        return set(pack.downloaded_languages())
    except Exception:
        return set()


def load(grammar: str) -> Any:
    """A tree_sitter.Language for an installed grammar. Never downloads."""
    if grammar in _languages:
        return _languages[grammar]
    pack = _pack()
    if pack is None or grammar not in installed():
        raise GrammarMissing(grammar)
    language = pack.get_language(grammar)
    _languages[grammar] = language
    return language


def new_parser(grammar: str) -> Any:
    """A fresh parser per call: tree_sitter.Parser objects are not shared across threads."""
    from tree_sitter import Parser

    return Parser(load(grammar))


def download(grammars: list[str]) -> list[str]:
    """Fetch grammars into the cache (setup only). Returns the grammars now installed."""
    pack = _pack()
    if pack is None:
        raise RuntimeError("tree-sitter-language-pack is not installed. Run: pip install -r requirements.txt")
    pack.download(sorted(set(grammars)))
    return sorted(installed() & set(grammars))
