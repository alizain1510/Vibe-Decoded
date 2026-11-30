"""Mask secret values in text while keeping every line (so line numbers still match).

Used for the stored copy of .env and key files (the viewer can show them without exposing
values) and for any source sent to the AI, which must never receive a full secret.
"""

from __future__ import annotations

import re

from app.analyzer.security import env_files, secrets
from app.analyzer.security.base import mask, split_lines


def is_sensitive_file(path: str) -> bool:
    """Files whose values are stored masked: .env files, key files, and credential files."""
    name = path.rsplit("/", 1)[-1]
    return bool(env_files.ENV_NAME.match(name) or env_files.KEY_FILE.match(name) or name in env_files.CREDENTIAL_FILE)


def redact_line(line: str) -> str:
    """Mask provider tokens, connection-string passwords, and values assigned to secret-like names."""
    for _, pattern in secrets.TOKEN_FORMATS:
        line = pattern.sub(lambda m: mask(m.group(0)), line)
    line = secrets.CONNECTION_STRING.sub(lambda m: m.group(0).replace(m.group(1), mask(m.group(1))), line)
    for m in list(secrets.ASSIGNMENT.finditer(line)):
        value = m.group("value")
        if not secrets.NOT_A_SECRET_NAME.search(m.group("name")) and secrets._value_looks_real(value):
            line = line.replace(value, mask(value))
    return line


def redact_text(path: str, text: str) -> str:
    """The text with secrets masked, line for line. Env and key files mask every value."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = split_lines(text)
    name = path.rsplit("/", 1)[-1]
    out = []
    in_key = False
    for line in lines:
        if env_files.KEY_FILE.match(name) or secrets.PRIVATE_KEY.search(line) or in_key:
            if secrets.PRIVATE_KEY.search(line):
                in_key = True
                out.append(line)
                continue
            if secrets.PRIVATE_KEY_END.search(line) or line.startswith("-----"):
                in_key = False
                out.append(line)
                continue
            out.append(mask(line.strip()) if line.strip() else line)
            continue
        m = env_files.ENV_LINE.match(line) if is_sensitive_file(path) and not line.lstrip().startswith("#") else None
        if m and m.group("value").strip():
            value = m.group("value").strip()
            out.append(line[: line.rfind(value)] + mask(value.strip("'\"")))
            continue
        out.append(redact_line(line))
    return newline.join(out) + (newline if text.endswith(("\n", "\r")) else "")


def redact_lines(path: str, lines: list[str]) -> list[str]:
    return split_lines(redact_text(path, "\n".join(lines) + "\n"))


__all__ = ["is_sensitive_file", "redact_line", "redact_text", "redact_lines", "re"]
