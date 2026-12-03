"""Paths and environment settings. Everything is relative to the repo root."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
MASTER_DIR = DATA / "master"
INVOICE_DIR = DATA / "invoices"
SEED_DIR = DATA / "seed_history"
EXPECTED_DIR = DATA / "expected"


def load_env(path: Path | None = None) -> None:
    """Minimal .env loader (no extra dependency). Existing env vars win."""
    path = path or ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


load_env()   # .env is read once, before any path below is computed (env vars that are already set win)

VAR = Path(os.environ.get("PAPERTRAIL_VAR", ROOT / "var"))
DB_PATH = VAR / "papertrail.db"
CACHE_DIR = VAR / "cache"
EXPORT_DIR = VAR / "exports"
PAGES_DIR = VAR / "pages"
UPLOAD_DIR = VAR / "uploads"

POLICY_PATH = Path(__file__).parent / "policy" / "policy.yaml"
PROMPT_DIR = Path(__file__).parent / "llm" / "prompts"
