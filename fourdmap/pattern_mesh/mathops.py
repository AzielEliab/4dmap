"""Deterministic mathematical baseline. EMPTY on unknown/zero exposure.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import math
from decimal import Decimal, InvalidOperation
from typing import Any

from ..card import CardError
from ..history.timespec import overlaps
from ..scope import PI_EMPTY

EMPTY = {"result": "EMPTY", "pi": PI_EMPTY, "value": None}


def _dec(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise CardError("MATH_REFUSE", f"value {value!r} is not a decimal") from exc


def count_distinct(ids: list[str], *, disjoint: bool = True) -> dict[str, Any]:
    unique = list(dict.fromkeys(ids))
    return {"ok": True, "count": len(unique) if not disjoint else len(unique), "n": len(unique), "ids": unique}


def rate(count: Any, exposure: Any) -> dict[str, Any]:
    c = _dec(count)
    e = _dec(exposure)
    if c is None or e is None or e == 0:
        return {**EMPTY, "reason": "unknown or zero exposure"}
    if e < 0 or (c is not None and c < 0):
        raise CardError("MATH_REFUSE", "negative count or exposure is refused")
    value = c / e
    return {"ok": True, "value": str(value), "count": str(c), "exposure": str(e)}


def interval_overlap(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    ov = overlaps(a, b)
    if ov is None:
        return {**EMPTY, "reason": "unknown or incompatible interval"}
    return {"ok": True, "overlap": ov, "half_open": True}


def compatible_units(a: dict[str, Any], b: dict[str, Any]) -> None:
    ua, ub = a.get("unit"), b.get("unit")
    if ua and ub and ua != ub:
        raise CardError("UNIT_REFUSE", "unit-incompatible observations; no implicit normalization")


def pearson(xs: list[Any], ys: list[Any]) -> dict[str, Any]:
    if len(xs) != len(ys) or len(xs) < 2:
        return {**EMPTY, "reason": "insufficient aligned sample"}
    x = [float(v) for v in xs]
    y = [float(v) for v in ys]
    n = len(x)
    mx = sum(x) / n
    my = sum(y) / n
    num = sum((a - mx) * (b - my) for a, b in zip(x, y))
    dx = math.sqrt(sum((a - mx) ** 2 for a in x))
    dy = math.sqrt(sum((b - my) ** 2 for b in y))
    if dx == 0 or dy == 0:
        return {**EMPTY, "reason": "constant series", "n": n}
    r = num / (dx * dy)
    return {"ok": True, "r": r, "n": n, "causal": False, "p_value": None}


def growth(current: Any, prior: Any) -> dict[str, Any]:
    c, p = _dec(current), _dec(prior)
    if c is None or p is None:
        return {**EMPTY, "reason": "missing value"}
    delta = c - p
    frac = None if p == 0 else delta / p
    return {"ok": True, "delta": str(delta), "fractional": None if frac is None else str(frac)}


def permutation_p(observed: float, nulls: list[float], *, sided: str = "greater") -> dict[str, Any]:
    b = len(nulls)
    if sided == "greater":
        extreme = sum(1 for v in nulls if v >= observed)
    elif sided == "less":
        extreme = sum(1 for v in nulls if v <= observed)
    else:
        extreme = sum(1 for v in nulls if abs(v) >= abs(observed))
    p = (1 + extreme) / (b + 1)
    return {"ok": True, "p": p, "B": b, "sided": sided, "formula": "(1+extreme)/(B+1)"}


def holm(pvalues: list[float]) -> list[float]:
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adj = [0.0] * m
    running = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, (m - rank) * pvalues[idx])
        running = max(running, val)
        adj[idx] = running
    return adj
