"""Thread- and process-safe SQLite helper using WAL mode and BEGIN IMMEDIATE."""

from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ledger_ops (
    run_id TEXT NOT NULL,
    key TEXT NOT NULL,
    account TEXT NOT NULL,
    delta TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (run_id, key)
);

CREATE TABLE IF NOT EXISTS ledger_balances (
    run_id TEXT NOT NULL,
    account TEXT NOT NULL,
    balance TEXT NOT NULL,
    PRIMARY KEY (run_id, account)
);

CREATE TABLE IF NOT EXISTS merkle_leaves (
    run_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    data TEXT NOT NULL,
    leaf_hash BLOB NOT NULL,
    PRIMARY KEY (run_id, idx)
);
"""


def ensure_parent_dir(db_path: str) -> None:
    if db_path == ":memory:":
        return
    Path(db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)


def connect_sqlite(db_path: str, set_wal: bool = False) -> sqlite3.Connection:
    ensure_parent_dir(db_path)
    conn = sqlite3.connect(
        db_path,
        timeout=30.0,
        isolation_level=None,  # explicit transaction control (BEGIN IMMEDIATE)
        check_same_thread=False,
    )
    conn.execute("PRAGMA busy_timeout = 30000;")
    if set_wal:
        conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = FULL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str) -> None:
    conn = connect_sqlite(db_path, set_wal=True)
    try:
        conn.executescript(SCHEMA_SQL)
    finally:
        conn.close()


@contextmanager
def immediate_tx(db_path: str, retries: int = 8) -> Iterator[sqlite3.Connection]:
    """Yield a connection inside an active BEGIN IMMEDIATE transaction."""
    conn = connect_sqlite(db_path)
    try:
        last_err: sqlite3.OperationalError | None = None
        for attempt in range(retries):
            try:
                conn.execute("BEGIN IMMEDIATE;")
                last_err = None
                break
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                    raise
                last_err = exc
                time.sleep(0.01 * (2**attempt))
        if last_err is not None:
            raise last_err
        try:
            yield conn
            conn.execute("COMMIT;")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
    finally:
        conn.close()


@contextmanager
def read_conn(db_path: str) -> Iterator[sqlite3.Connection]:
    """Yield a read connection using WAL snapshot consistency."""
    conn = connect_sqlite(db_path)
    try:
        yield conn
    finally:
        conn.close()
