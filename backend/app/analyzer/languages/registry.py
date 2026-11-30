"""Maps file extensions to language adapters and walks a project for supported files."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.analyzer.languages.base import LanguageAdapter
from app.analyzer.languages.python_adapter import PythonAdapter
from app.analyzer.languages.treesitter import TreeSitterAdapter, LanguageConfig
from app.analyzer.parser import SKIP_DIRS

MAX_SKIPPED_LISTED = 500
SETUP_COMMAND = "python -m app.analyzer.languages.setup"


class Registry:
    def __init__(self, adapters: list[LanguageAdapter]):
        self.adapters = list(adapters)
        self._by_ext: dict[str, LanguageAdapter] = {}
        for adapter in self.adapters:
            for ext in adapter.extensions:
                self._by_ext.setdefault(ext.lower(), adapter)

    def for_path(self, path: str) -> LanguageAdapter | None:
        return self._by_ext.get(Path(path).suffix.lower())

    def get(self, name: str) -> LanguageAdapter | None:
        return next((a for a in self.adapters if a.name == name), None)

    def extensions(self) -> set[str]:
        return set(self._by_ext)

    def extra_files(self) -> set[str]:
        """Non-source file names some adapter reads (for example package.json)."""
        return {name for a in self.adapters for name in getattr(a, "extra_files", ())}

    def describe(self) -> list[dict[str, Any]]:
        return [
            {"name": a.name, "label": a.label, "extensions": list(a.extensions), "missing_grammars": sorted(a.missing_grammars())}
            for a in self.adapters
        ]


def build_registry(configs: list[LanguageConfig] | None = None) -> Registry:
    if configs is None:
        from app.analyzer.languages.configs import CONFIGS

        configs = CONFIGS
    return Registry([PythonAdapter(), *(TreeSitterAdapter(c) for c in configs)])


_registry: Registry | None = None


def get_registry() -> Registry:
    global _registry
    if _registry is None:
        _registry = build_registry()
    return _registry


def set_registry(registry: Registry | None) -> None:
    """Override the registry (tests)."""
    global _registry
    _registry = registry


@dataclass
class Discovery:
    by_adapter: dict[str, list[str]] = field(default_factory=dict)
    skipped_files: list[dict[str, str]] = field(default_factory=list)
    skipped_count: int = 0
    skipped_dirs: list[str] = field(default_factory=list)


def discover(root: Path, registry: Registry) -> Discovery:
    """Every file under root, routed to an adapter by extension. Unsupported files are listed as
    skipped (capped), never an error. Vendor and cache folders are not entered."""
    found = Discovery()
    extras = registry.extra_files()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        keep = []
        for d in sorted(dirnames):
            full = current / d
            if d in SKIP_DIRS or full.is_symlink() or (full / "pyvenv.cfg").is_file():
                found.skipped_dirs.append(full.relative_to(root).as_posix())
            else:
                keep.append(d)
        dirnames[:] = keep
        for name in sorted(filenames):
            full = current / name
            if full.is_symlink() or not full.is_file():
                continue
            rel = full.relative_to(root).as_posix()
            adapter = registry.for_path(rel)
            if adapter is None:
                if name not in extras:  # read by an adapter, so not "skipped"
                    skip(found, rel, "Not a supported language")
            else:
                found.by_adapter.setdefault(adapter.name, []).append(rel)
    for paths in found.by_adapter.values():
        paths.sort()
    found.skipped_dirs.sort()
    return found


def skip(found: Discovery, path: str, reason: str) -> None:
    found.skipped_count += 1
    if len(found.skipped_files) < MAX_SKIPPED_LISTED:
        found.skipped_files.append({"path": path, "reason": reason})
