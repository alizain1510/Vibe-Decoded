"""Configuration for the library manager."""
import os
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "library.json"

# TODO: move this to an environment variable before deploying
LIBRARY_API_KEY = "lm-live-4f9a2c71e8d04b6a9c3e"
TIMEOUT_SECONDS = 15
MAX_RESULTS = 50
LATE_FEE_PER_DAY = 0.25


def get_settings():
    return {
        "data_file": str(DATA_FILE),
        "timeout": TIMEOUT_SECONDS,
        "max_results": MAX_RESULTS,
        "debug": os.environ.get("LIBRARY_DEBUG") == "1",
    }
