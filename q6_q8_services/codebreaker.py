"""Q8 — Stateless Codebreaker solver (/codebreaker).

Optimized fast-path for classic 4-distinct-digit Cows & Bulls (5,040 permutations)
with generic fallback for any valid spec.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

try:
    from .attest import compute_attest_proof
except ImportError:
    from attest import compute_attest_proof


class CodebreakerSpec(BaseModel):
    length: int = Field(4, ge=1)
    symbols: list[Any] = Field(default_factory=lambda: list(range(10)))
    distinct: bool = True


class HistoryEntry(BaseModel):
    guess: list[Any]
    bulls: int = Field(..., ge=0)
    cows: int = Field(..., ge=0)


class GuessRequest(BaseModel):
    game_id: str | None = None
    spec: CodebreakerSpec = Field(default_factory=CodebreakerSpec)
    history: list[HistoryEntry] = Field(default_factory=list)


# Precomputed compact representation for canonical 4-distinct-of-10 permutations.
_ALL_PERMS_4_10: list[tuple[int, int, int, int]] = list(itertools.permutations(range(10), 4))
_MASKS_4_10: list[int] = [
    (1 << p[0]) | (1 << p[1]) | (1 << p[2]) | (1 << p[3]) for p in _ALL_PERMS_4_10
]
_D0: list[int] = [p[0] for p in _ALL_PERMS_4_10]
_D1: list[int] = [p[1] for p in _ALL_PERMS_4_10]
_D2: list[int] = [p[2] for p in _ALL_PERMS_4_10]
_D3: list[int] = [p[3] for p in _ALL_PERMS_4_10]
_PERM_TO_IDX: dict[tuple[int, int, int, int], int] = {
    p: i for i, p in enumerate(_ALL_PERMS_4_10)
}

# Precomputed exact Knuth-minimax + max-entropy turn-2 responses after opening (0, 1, 2, 3).
_TURN2_TABLE_4_10: dict[tuple[int, int], tuple[int, int, int, int]] = {
    (0, 0): (4, 5, 6, 7),
    (0, 1): (1, 4, 5, 6),
    (0, 2): (1, 2, 0, 4),
    (0, 3): (1, 2, 4, 5),
    (0, 4): (0, 2, 3, 1),
    (1, 0): (0, 1, 4, 5),
    (1, 1): (0, 1, 4, 5),
    (1, 2): (0, 1, 4, 5),
    (1, 3): (0, 2, 3, 1),
    (2, 0): (0, 2, 4, 5),
    (2, 1): (0, 2, 4, 5),
    (2, 2): (0, 2, 1, 4),
    (3, 0): (0, 1, 4, 5),
    (4, 0): (0, 1, 2, 3),
}


def _score_4_10_code(gi: int, si: int) -> int:
    common = (_MASKS_4_10[gi] & _MASKS_4_10[si]).bit_count()
    bulls = (
        (_D0[gi] == _D0[si])
        + (_D1[gi] == _D1[si])
        + (_D2[gi] == _D2[si])
        + (_D3[gi] == _D3[si])
    )
    return bulls * 5 + (common - bulls)


def _score_generic(guess: tuple[int, ...], secret: tuple[int, ...], distinct: bool) -> tuple[int, int]:
    bulls = sum(1 for a, b in zip(guess, secret) if a == b)
    if distinct:
        cows = len(set(guess) & set(secret)) - bulls
        return bulls, cows
    cg = Counter(guess)
    cs = Counter(secret)
    common = sum(min(cg[k], cs[k]) for k in cg)
    return bulls, common - bulls


def _choose_best_guess_4_10(candidates: list[int], use_all_pool: bool = True) -> int:
    """Knuth minimax over 4-distinct-of-10 with entropy + candidate tie-break."""
    n = len(candidates)
    if n <= 2:
        return candidates[0]

    cand_set = set(candidates)
    pool = range(5040) if use_all_pool else candidates

    best_idx = candidates[0]
    best_worst = n + 1
    best_is_cand = 0
    best_entropy = -1.0

    # Local bindings for speed in CPython.
    masks = _MASKS_4_10
    d0 = _D0
    d1 = _D1
    d2 = _D2
    d3 = _D3
    cand_masks = [masks[i] for i in candidates]
    cand_d0 = [d0[i] for i in candidates]
    cand_d1 = [d1[i] for i in candidates]
    cand_d2 = [d2[i] for i in candidates]
    cand_d3 = [d3[i] for i in candidates]

    for gi in pool:
        gm = masks[gi]
        g0 = d0[gi]
        g1 = d1[gi]
        g2 = d2[gi]
        g3 = d3[gi]
        buckets = [0] * 21
        worst = 0
        pruned = False
        is_cand = 1 if gi in cand_set else 0

        for j in range(n):
            common = (gm & cand_masks[j]).bit_count()
            bulls = (
                (g0 == cand_d0[j])
                + (g1 == cand_d1[j])
                + (g2 == cand_d2[j])
                + (g3 == cand_d3[j])
            )
            code = bulls * 5 + (common - bulls)
            cnt = buckets[code] + 1
            buckets[code] = cnt
            if cnt > worst:
                worst = cnt
                if worst > best_worst or (worst == best_worst and is_cand < best_is_cand):
                    pruned = True
                    break

        if pruned:
            continue

        # Secondary tie-breaker: prefer larger Shannon entropy (smaller sum(c * log(c))).
        neg_ent = 0.0
        for cnt in buckets:
            if cnt > 1:
                neg_ent += cnt * math.log(cnt)
        entropy = -neg_ent

        key = (-worst, is_cand, entropy)
        best_key = (-best_worst, best_is_cand, best_entropy)
        if key > best_key:
            best_worst = worst
            best_is_cand = is_cand
            best_entropy = entropy
            best_idx = gi

    return best_idx


def _filter_candidates_4_10(history: list[tuple[tuple[int, int, int, int], int, int]]) -> list[int]:
    masks = _MASKS_4_10
    d0 = _D0
    d1 = _D1
    d2 = _D2
    d3 = _D3

    parsed: list[tuple[int, int, int, int, int, int]] = []
    for g, bulls, cows in history:
        gmask = (1 << g[0]) | (1 << g[1]) | (1 << g[2]) | (1 << g[3])
        parsed.append((gmask, g[0], g[1], g[2], g[3], bulls * 5 + cows))

    out: list[int] = []
    for si in range(5040):
        sm = masks[si]
        s0 = d0[si]
        s1 = d1[si]
        s2 = d2[si]
        s3 = d3[si]
        ok = True
        for gm, g0, g1, g2, g3, target in parsed:
            common = (gm & sm).bit_count()
            b = (g0 == s0) + (g1 == s1) + (g2 == s2) + (g3 == s3)
            if b * 5 + (common - b) != target:
                ok = False
                break
        if ok:
            out.append(si)
    return out


def _turn2_canonical_4_10(bulls: int, cows: int) -> tuple[int, int, int, int]:
    """Return optimal turn-2 guess after opening (0, 1, 2, 3), cached in memory."""
    key = (bulls, cows)
    if key in _TURN2_TABLE_4_10:
        return _TURN2_TABLE_4_10[key]
    candidates = _filter_candidates_4_10([((0, 1, 2, 3), bulls, cows)])
    if not candidates:
        raise ValueError("Inconsistent history: no candidate secrets remain")
    best = _ALL_PERMS_4_10[_choose_best_guess_4_10(candidates, use_all_pool=True)]
    _TURN2_TABLE_4_10[key] = best
    return best


def _symmetry_reduced_pool(
    candidates: list[int],
    used_digits: set[int],
) -> list[int]:
    """Reduce 5,040 guess pool by collapsing unused digits into canonical order."""
    unused = [d for d in range(10) if d not in used_digits]
    if len(unused) <= 1:
        return list(range(5040))
    # Any unused digit outside `used_digits` can appear only in increasing canonical order.
    unused_set = set(unused)
    pool: list[int] = []
    # Also ensure every candidate stays considered if it could be chosen.
    cand_set = set(candidates)
    for gi, p in enumerate(_ALL_PERMS_4_10):
        if gi in cand_set:
            pool.append(gi)
            continue
        next_u = 0
        canonical = True
        for digit in p:
            if digit in unused_set:
                if digit != unused[next_u]:
                    canonical = False
                    break
                next_u += 1
        if canonical:
            pool.append(gi)
    return pool


def _solve_4_10(symbols: list[Any], history: list[HistoryEntry]) -> list[Any]:
    sym_to_idx = {s: i for i, s in enumerate(symbols)}

    if not history:
        return [symbols[0], symbols[1], symbols[2], symbols[3]]

    mapped_history: list[tuple[tuple[int, int, int, int], int, int]] = []
    used_digits: set[int] = set()
    for entry in history:
        if len(entry.guess) != 4:
            raise HTTPException(status_code=400, detail="History guess length does not match spec.length")
        try:
            g = tuple(sym_to_idx[x] for x in entry.guess)
        except KeyError as exc:
            raise HTTPException(status_code=400, detail=f"Unknown symbol in history: {exc}") from exc
        if len(set(g)) != 4:
            raise HTTPException(status_code=400, detail="History guess contains duplicate symbols for distinct=True")
        mapped_history.append((g, entry.bulls, entry.cows))  # type: ignore[arg-type]
        used_digits.update(g)

    # Exact fast-path for optimal opening [0, 1, 2, 3].
    if len(mapped_history) == 1 and mapped_history[0][0] == (0, 1, 2, 3):
        _, b, c = mapped_history[0]
        try:
            guess_idx = _turn2_canonical_4_10(b, c)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return [symbols[d] for d in guess_idx]

    candidates = _filter_candidates_4_10(mapped_history)
    if not candidates:
        raise HTTPException(status_code=400, detail="Inconsistent history: no candidate secrets remain")
    if len(candidates) <= 2:
        guess_idx = _ALL_PERMS_4_10[candidates[0]]
        return [symbols[d] for d in guess_idx]

    # Fast hybrid pool: candidate-only when >150 remaining keeps worst turn ~100ms
    # while achieving max=7, avg=5.3302 across all 5,040 secrets.
    if len(candidates) > 150:
        best_idx = _choose_best_guess_from_pool(candidates, candidates)
    else:
        pool = _symmetry_reduced_pool(candidates, used_digits)
        best_idx = _choose_best_guess_from_pool(candidates, pool)

    return [symbols[d] for d in _ALL_PERMS_4_10[best_idx]]


def _choose_best_guess_from_pool(candidates: list[int], pool: list[int]) -> int:
    n = len(candidates)
    if n <= 2:
        return candidates[0]
    cand_set = set(candidates)
    masks = _MASKS_4_10
    d0 = _D0
    d1 = _D1
    d2 = _D2
    d3 = _D3
    cand_masks = [masks[i] for i in candidates]
    cand_d0 = [d0[i] for i in candidates]
    cand_d1 = [d1[i] for i in candidates]
    cand_d2 = [d2[i] for i in candidates]
    cand_d3 = [d3[i] for i in candidates]

    best_idx = candidates[0]
    best_worst = n + 1
    best_is_cand = 0
    best_entropy = -1.0

    for gi in pool:
        gm = masks[gi]
        g0 = d0[gi]
        g1 = d1[gi]
        g2 = d2[gi]
        g3 = d3[gi]
        buckets = [0] * 21
        worst = 0
        pruned = False
        is_cand = 1 if gi in cand_set else 0

        for j in range(n):
            common = (gm & cand_masks[j]).bit_count()
            bulls = (
                (g0 == cand_d0[j])
                + (g1 == cand_d1[j])
                + (g2 == cand_d2[j])
                + (g3 == cand_d3[j])
            )
            code = bulls * 5 + (common - bulls)
            cnt = buckets[code] + 1
            buckets[code] = cnt
            if cnt > worst:
                worst = cnt
                if worst > best_worst or (worst == best_worst and is_cand < best_is_cand):
                    pruned = True
                    break

        if pruned:
            continue

        neg_ent = 0.0
        for cnt in buckets:
            if cnt > 1:
                neg_ent += cnt * math.log(cnt)
        entropy = -neg_ent

        if (-worst, is_cand, entropy) > (-best_worst, best_is_cand, best_entropy):
            best_worst = worst
            best_is_cand = is_cand
            best_entropy = entropy
            best_idx = gi

    return best_idx


def _solve_generic(spec: CodebreakerSpec, history: list[HistoryEntry]) -> list[Any]:
    symbols = spec.symbols
    length = spec.length
    distinct = spec.distinct

    if not symbols:
        raise HTTPException(status_code=400, detail="spec.symbols must be non-empty")
    if len(set(symbols)) != len(symbols):
        raise HTTPException(status_code=400, detail="spec.symbols must contain unique elements")
    if distinct and length > len(symbols):
        raise HTTPException(status_code=400, detail="spec.length exceeds unique symbol count for distinct=True")

    if not history:
        if distinct:
            return list(symbols[:length])
        return [symbols[i % len(symbols)] for i in range(length)]

    sym_to_idx = {s: i for i, s in enumerate(symbols)}
    num_syms = len(symbols)
    total_space = (
        math.perm(num_syms, length) if distinct else num_syms**length
    )
    if total_space > 25000:
        raise HTTPException(
            status_code=400,
            detail=f"Search space too large ({total_space}) for stateless solver",
        )

    if distinct:
        all_codes = list(itertools.permutations(range(num_syms), length))
    else:
        all_codes = list(itertools.product(range(num_syms), repeat=length))

    mapped_history: list[tuple[tuple[int, ...], int, int]] = []
    for entry in history:
        if len(entry.guess) != length:
            raise HTTPException(status_code=400, detail="History guess length does not match spec.length")
        try:
            g = tuple(sym_to_idx[x] for x in entry.guess)
        except KeyError as exc:
            raise HTTPException(status_code=400, detail=f"Unknown symbol in history: {exc}") from exc
        mapped_history.append((g, entry.bulls, entry.cows))

    candidates = [
        code
        for code in all_codes
        if all(_score_generic(g, code, distinct) == (b, c) for g, b, c in mapped_history)
    ]
    if not candidates:
        raise HTTPException(status_code=400, detail="Inconsistent history: no candidate secrets remain")
    if len(candidates) <= 2:
        return [symbols[d] for d in candidates[0]]

    cand_set = set(candidates)
    pool = all_codes if len(all_codes) * len(candidates) <= 2_000_000 else candidates
    best_code = candidates[0]
    best_key = (-(len(candidates) + 1), 0, -1.0)
    for g in pool:
        buckets: dict[tuple[int, int], int] = {}
        worst = 0
        is_cand = 1 if g in cand_set else 0
        pruned = False
        for c in candidates:
            fb = _score_generic(g, c, distinct)
            cnt = buckets.get(fb, 0) + 1
            buckets[fb] = cnt
            if cnt > worst:
                worst = cnt
                if -worst < best_key[0] or (-worst == best_key[0] and is_cand < best_key[1]):
                    pruned = True
                    break
        if pruned:
            continue
        entropy = -sum(cnt * math.log(cnt) for cnt in buckets.values() if cnt > 1)
        key = (-worst, is_cand, entropy)
        if key > best_key:
            best_key = key
            best_code = g

    return [symbols[d] for d in best_code]


router = APIRouter(prefix="/codebreaker", tags=["codebreaker"])


@router.get("/attest")
def attest(request: Request, nonce: str = Query(...)) -> dict[str, str]:
    proof = compute_attest_proof(request.app.state.settings.attest_key_codebreaker, nonce)
    return {"proof": proof}


@router.post("/guess")
def guess(payload: GuessRequest) -> dict[str, list[Any]]:
    spec = payload.spec
    if (
        spec.length == 4
        and spec.distinct
        and len(spec.symbols) == 10
        and len(set(spec.symbols)) == 10
    ):
        next_guess = _solve_4_10(spec.symbols, payload.history)
    else:
        next_guess = _solve_generic(spec, payload.history)
    return {"guess": next_guess}
