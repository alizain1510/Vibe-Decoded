"""Application settings, read once from environment variables.

A local `.env` file (see `.env.example` at the repo root) is loaded if present.
Every cloud-facing value lives here so swapping a service is a config change.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"

load_dotenv(REPO_ROOT / ".env")


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer, got {raw!r}") from exc


def _path(name: str, default: Path) -> Path:
    raw = os.getenv(name)
    return Path(raw).expanduser().resolve() if raw else default


@dataclass(frozen=True)
class Settings:
    # Storage adapter: "local" (default) or "s3".
    storage_backend: str
    data_dir: Path
    s3_bucket: str
    s3_prefix: str

    # AWS / Bedrock. The model ID and region are the single source of truth for the LLM.
    aws_region: str
    bedrock_model_id: str
    # Which LLM adapter to use: "bedrock" (default) or "gemini".
    llm_provider: str
    gemini_api_key: str
    gemini_api_keys: tuple[str, ...]  # GEMINI_API_KEY first, then GEMINI_API_KEYS (comma-separated backups)
    gemini_model: str
    llm_max_tokens: int
    llm_temperature: float

    # Upload limits.
    max_upload_bytes: int
    max_files: int
    max_file_bytes: int

    # Dev server.
    cors_origins: tuple[str, ...]


def load_settings() -> Settings:
    return Settings(
        storage_backend=os.getenv("STORAGE_BACKEND", "local").strip().lower(),
        # On Vercel only /tmp is writable (and it is per instance; use STORAGE_BACKEND=s3 to share projects).
        data_dir=_path("DATA_DIR", Path("/tmp/vibe-decoded") if os.getenv("VERCEL") else BACKEND_ROOT / "data"),
        s3_bucket=os.getenv("S3_BUCKET", ""),
        s3_prefix=os.getenv("S3_PREFIX", "vibe-decoded/"),
        aws_region=os.getenv("AWS_REGION", "us-east-1"),
        bedrock_model_id=os.getenv("BEDROCK_MODEL_ID", "amazon.nova-lite-v1:0"),
        llm_provider=os.getenv("LLM_PROVIDER", "bedrock").strip().lower() or "bedrock",
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_api_keys=tuple(dict.fromkeys(k.strip() for k in [os.getenv("GEMINI_API_KEY", ""), *os.getenv("GEMINI_API_KEYS", "").split(",")] if k.strip())),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
        llm_max_tokens=_int("LLM_MAX_TOKENS", 1200),
        llm_temperature=float(os.getenv("LLM_TEMPERATURE", "0.2")),
        max_upload_bytes=_int("MAX_UPLOAD_MB", 5) * 1024 * 1024,
        max_files=_int("MAX_FILES", 150),
        max_file_bytes=_int("MAX_FILE_KB", 512) * 1024,
        cors_origins=tuple(
            o.strip()
            for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
            if o.strip()
        ),
    )


settings = load_settings()
