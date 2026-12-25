"""Q7 — RFC 6962 Merkle Vault service (/merkle)."""

from __future__ import annotations

import hashlib

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

try:
    from .attest import compute_attest_proof
    from .db import immediate_tx, read_conn
except ImportError:
    from attest import compute_attest_proof
    from db import immediate_tx, read_conn

EMPTY_ROOT_BYTES = hashlib.sha256(b"").digest()


def hash_leaf(data: str) -> bytes:
    """RFC 6962 §2.1: MTH({d(0)}) = SHA-256(0x00 || d(0))."""
    return hashlib.sha256(b"\x00" + data.encode("utf-8")).digest()


def hash_node(left: bytes, right: bytes) -> bytes:
    """RFC 6962 §2.1: SHA-256(0x01 || left || right) over raw 32-byte digests."""
    return hashlib.sha256(b"\x01" + left + right).digest()


def split_point(n: int) -> int:
    """Largest power of 2 strictly less than n (for n > 1)."""
    return 1 << ((n - 1).bit_length() - 1)


def merkle_root(leaves: list[bytes]) -> bytes:
    """Iterative RFC 6962 §2.1 Merkle Tree Hash over raw 32-byte leaf hashes."""
    n = len(leaves)
    if n == 0:
        return EMPTY_ROOT_BYTES
    if n == 1:
        return leaves[0]

    # Stack of (subtree_size, root_hash) collapsing adjacent equal power-of-2 blocks.
    stack: list[tuple[int, bytes]] = []
    for leaf in leaves:
        size = 1
        cur = leaf
        while stack and stack[-1][0] == size:
            _, left = stack.pop()
            cur = hash_node(left, cur)
            size <<= 1
        stack.append((size, cur))

    # Right-fold remaining maximal power-of-2 blocks: matches split_point(n) exactly.
    _, root = stack.pop()
    while stack:
        _, left = stack.pop()
        root = hash_node(left, root)
    return root


def inclusion_path(leaves: list[bytes], m: int) -> list[bytes]:
    """RFC 6962 §2.1.1 PATH(m, D[0:n]) returning raw 32-byte sibling digests bottom-up."""
    n = len(leaves)
    if n <= 1:
        return []
    k = split_point(n)
    if m < k:
        path = inclusion_path(leaves[:k], m)
        path.append(merkle_root(leaves[k:]))
        return path
    path = inclusion_path(leaves[k:], m - k)
    path.append(merkle_root(leaves[:k]))
    return path


class ResetRequest(BaseModel):
    run_id: str = Field(..., min_length=1)


class AppendRequest(BaseModel):
    run_id: str = Field(..., min_length=1)
    data: str


router = APIRouter(prefix="/merkle", tags=["merkle"])


@router.get("/attest")
def attest(request: Request, nonce: str = Query(...)) -> dict[str, str]:
    proof = compute_attest_proof(request.app.state.settings.attest_key_merkle, nonce)
    return {"proof": proof}


@router.post("/reset")
def reset_log(request: Request, payload: ResetRequest) -> dict[str, bool]:
    db_path: str = request.app.state.sqlite_path
    with immediate_tx(db_path) as conn:
        conn.execute("DELETE FROM merkle_leaves WHERE run_id = ?", (payload.run_id,))
    return {"ok": True}


@router.post("/append")
def append_leaf(request: Request, payload: AppendRequest) -> dict[str, object]:
    db_path: str = request.app.state.sqlite_path
    leaf = hash_leaf(payload.data)
    with immediate_tx(db_path) as conn:
        row = conn.execute(
            "SELECT COALESCE(MAX(idx), -1) + 1 FROM merkle_leaves WHERE run_id = ?",
            (payload.run_id,),
        ).fetchone()
        next_idx = int(row[0])
        conn.execute(
            "INSERT INTO merkle_leaves (run_id, idx, data, leaf_hash) VALUES (?, ?, ?, ?)",
            (payload.run_id, next_idx, payload.data, leaf),
        )
        rows = conn.execute(
            "SELECT leaf_hash FROM merkle_leaves WHERE run_id = ? ORDER BY idx ASC",
            (payload.run_id,),
        ).fetchall()
    leaves = [bytes(r[0]) for r in rows]
    root = merkle_root(leaves)
    return {
        "index": next_idx,
        "leaf_hash": leaf.hex(),
        "root": root.hex(),
    }


@router.get("/proof")
def get_proof(
    request: Request,
    run_id: str = Query(..., min_length=1),
    index: int = Query(...),
) -> dict[str, object]:
    db_path: str = request.app.state.sqlite_path
    with read_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT leaf_hash FROM merkle_leaves WHERE run_id = ? ORDER BY idx ASC",
            (run_id,),
        ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail=f"No Merkle log found for run_id={run_id!r}")
    if index < 0 or index >= len(rows):
        raise HTTPException(
            status_code=400,
            detail=f"Index {index} out of range for log size {len(rows)}",
        )
    leaves = [bytes(r[0]) for r in rows]
    root = merkle_root(leaves)
    audit_path = inclusion_path(leaves, index)
    return {
        "leaf_hash": leaves[index].hex(),
        "root": root.hex(),
        "audit_path": [h.hex() for h in audit_path],
    }
