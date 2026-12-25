"""Environment and configuration loader.

Never hardcodes attestation keys. Loads from process environment first, and
optionally fills missing variables from a local .env file during development.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

_SERVICE_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _SERVICE_DIR.parent


def load_env_defaults() -> None:
    """Load missing variables from .env without overriding process env."""
    env_file = os.environ.get("ENV_FILE")
    candidates = [Path(env_file)] if env_file else [
        _REPO_ROOT / ".env",
        _SERVICE_DIR / ".env",
        Path.cwd() / ".env",
    ]
    for path in candidates:
        if path.is_file():
            load_dotenv(dotenv_path=path, override=False)
            break


def default_sqlite_path() -> str:
    env_path = os.environ.get("SQLITE_PATH")
    if env_path:
        return env_path
    data_dir = Path("/data")
    if data_dir.is_dir() and os.access(data_dir, os.W_OK):
        return str(data_dir / "app.db")
    return str(_SERVICE_DIR / "data" / "app.db")


@dataclass(frozen=True)
class Settings:
    sqlite_path: str
    attest_key_ledger: str | None
    attest_key_merkle: str | None
    attest_key_codebreaker: str | None


def get_settings() -> Settings:
    load_env_defaults()
    return Settings(
        sqlite_path=default_sqlite_path(),
        attest_key_ledger=os.environ.get("ATTEST_KEY_LEDGER") or None,
        attest_key_merkle=os.environ.get("ATTEST_KEY_MERKLE") or None,
        attest_key_codebreaker=os.environ.get("ATTEST_KEY_CODEBREAKER") or None,
    )
