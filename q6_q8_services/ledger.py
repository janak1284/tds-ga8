"""Q6 — Durable Idempotent Ledger service (/ledger)."""

from __future__ import annotations

import math
import time
from decimal import Decimal
from typing import Union

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field, field_validator

try:
    from .attest import compute_attest_proof
    from .db import immediate_tx, read_conn
except ImportError:
    from attest import compute_attest_proof
    from db import immediate_tx, read_conn


class LedgerOp(BaseModel):
    account: str = Field(..., min_length=1)
    delta: Union[int, float]

    @field_validator("delta", mode="before")
    @classmethod
    def reject_bool_and_nonfinite(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("delta must be a number, not a boolean")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("delta must be a finite number")
        return value


class ApplyRequest(BaseModel):
    run_id: str = Field(..., min_length=1)
    key: str = Field(..., min_length=1)
    op: LedgerOp


def _to_number(value: Decimal) -> int | float:
    if value == value.to_integral_value():
        return int(value)
    return float(value)


def _to_decimal(value: int | float | str) -> Decimal:
    return Decimal(str(value))


router = APIRouter(prefix="/ledger", tags=["ledger"])


@router.get("/attest")
def attest(request: Request, nonce: str = Query(...)) -> dict[str, str]:
    proof = compute_attest_proof(request.app.state.settings.attest_key_ledger, nonce)
    return {"proof": proof}


@router.post("/apply")
def apply_op(request: Request, payload: ApplyRequest) -> dict[str, object]:
    db_path: str = request.app.state.sqlite_path
    delta_dec = _to_decimal(payload.op.delta)
    now = time.time()

    with immediate_tx(db_path) as conn:
        existing = conn.execute(
            "SELECT account FROM ledger_ops WHERE run_id = ? AND key = ?",
            (payload.run_id, payload.key),
        ).fetchone()

        if existing is not None:
            orig_account = existing[0]
            bal_row = conn.execute(
                "SELECT balance FROM ledger_balances WHERE run_id = ? AND account = ?",
                (payload.run_id, orig_account),
            ).fetchone()
            orig_balance = _to_decimal(bal_row[0]) if bal_row is not None else Decimal(0)
            return {"balance": _to_number(orig_balance), "applied": False}

        conn.execute(
            "INSERT INTO ledger_ops (run_id, key, account, delta, created_at) VALUES (?, ?, ?, ?, ?)",
            (payload.run_id, payload.key, payload.op.account, str(delta_dec), now),
        )
        bal_row = conn.execute(
            "SELECT balance FROM ledger_balances WHERE run_id = ? AND account = ?",
            (payload.run_id, payload.op.account),
        ).fetchone()
        current_balance = _to_decimal(bal_row[0]) if bal_row is not None else Decimal(0)
        new_balance = current_balance + delta_dec
        conn.execute(
            """
            INSERT INTO ledger_balances (run_id, account, balance)
            VALUES (?, ?, ?)
            ON CONFLICT(run_id, account) DO UPDATE SET balance = excluded.balance
            """,
            (payload.run_id, payload.op.account, str(new_balance)),
        )
        return {"balance": _to_number(new_balance), "applied": True}


@router.get("/state")
def get_state(request: Request, run_id: str = Query(..., min_length=1)) -> dict[str, dict[str, int | float]]:
    db_path: str = request.app.state.sqlite_path
    with read_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT account, balance FROM ledger_balances WHERE run_id = ? ORDER BY account",
            (run_id,),
        ).fetchall()
    balances = {account: _to_number(_to_decimal(balance)) for account, balance in rows}
    return {"balances": balances}
