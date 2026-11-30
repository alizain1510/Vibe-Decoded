"""Per-language configs for the generic tree-sitter extractor.

Adding a language means adding one config module here and listing it in CONFIGS.
Python is not here: it uses the original ast analyzer through python_adapter.py.
"""

from __future__ import annotations

from app.analyzer.languages.configs import cpp, java, javascript
from app.analyzer.languages.treesitter import LanguageConfig

CONFIGS: list[LanguageConfig] = [javascript.CONFIG, java.CONFIG, cpp.CONFIG]
