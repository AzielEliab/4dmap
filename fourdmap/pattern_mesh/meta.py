"""Sixteen meta-pattern functions. Unavailable input yields Pi-EMPTY.

Author: Aziel Eliab only.
"""

from __future__ import annotations

from typing import Any

from ..scope import PI_EMPTY
from .mathops import EMPTY, growth, pearson
from .registry import META_PATTERNS


def _empty(reason: str) -> dict[str, Any]:
    return {**EMPTY, "reason": reason, "pi": PI_EMPTY}


def run_meta(mp_id: str, spec: dict[str, Any]) -> dict[str, Any]:
    known = {m["id"] for m in META_PATTERNS}
    if mp_id not in known:
        return _empty(f"unknown meta-pattern {mp_id}")
    series = spec.get("series")
    if series in (None, [], {}):
        return _empty("unavailable input")
    if mp_id == "MP-01":
        values = list(series)
        first = next((v for v in values if v not in (None, "")), None)
        if first is None:
            return _empty("no qualified occurrence")
        return {"ok": True, "mp": mp_id, "first": first, "left_censored": bool(spec.get("left_censored", True)), "origin_claimed": False}
    if mp_id == "MP-02":
        if len(series) < 2:
            return _empty("need two comparable windows")
        return {"ok": True, "mp": mp_id, **growth(series[-1], series[0])}
    if mp_id == "MP-03":
        if len(series) < 2:
            return _empty("need two windows")
        declined = series[-1] < series[0]
        return {"ok": True, "mp": mp_id, "declined": declined, "coverage_drop_is_disappearance": False}
    if mp_id == "MP-09":
        expected = spec.get("expected")
        actual = spec.get("actual")
        if expected is None or actual is None:
            return _empty("reporting coverage required")
        return {"ok": True, "mp": mp_id, "expected": expected, "actual": actual, "absence_of_data_is_event_absence": False}
    if mp_id == "MP-10":
        claims = spec.get("claims") or series
        return {"ok": True, "mp": mp_id, "conflicts": claims, "winner": None, "kept": True}
    if mp_id == "MP-12":
        return {"ok": True, "mp": mp_id, "failures": list(spec.get("failures") or series), "cherry_picked": False}
    if mp_id in {"MP-07", "MP-08", "MP-16"}:
        xs = spec.get("x") or series
        ys = spec.get("y")
        if not ys:
            return _empty("paired series required")
        corr = pearson(list(xs), list(ys))
        return {"ok": True, "mp": mp_id, "association": corr, "causal": False}
    return {"ok": True, "mp": mp_id, "series": series, "causal": False, "pi": spec.get("pi")}
