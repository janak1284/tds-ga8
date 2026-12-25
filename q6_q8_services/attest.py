"""Shared HMAC-SHA256 attestation helper."""

from __future__ import annotations

import hashlib
import hmac

from fastapi import HTTPException


def compute_attest_proof(key: str | None, nonce: str) -> str:
    if not key:
        raise HTTPException(
            status_code=503,
            detail="Attestation key is not configured for this service.",
        )
    return hmac.new(
        key.encode("utf-8"),
        nonce.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
