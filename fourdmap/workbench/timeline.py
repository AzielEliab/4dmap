"""Timeline, playback, compare, and generation-counter cancellation.

Forward-only chain order stays separate from historical time scrubbing.
The timeline never rewrites receipts.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from ..card import CardError
from .spec import COVERAGE_STATES, TIME_BASES

YEAR_RE = re.compile(r"^(?P<sign>-?)(?P<year>\d{1,6})(?:-(?P<month>\d{2})(?:-(?P<day>\d{2}))?)?$")
BCE_RE = re.compile(r"^(?P<year>\d{1,6})\s*BCE$", re.I)
CE_RE = re.compile(r"^(?P<year>\d{1,6})\s*CE$", re.I)


def astronomical_from_civil(label: str) -> dict[str, Any]:
    """Declared conversion: 1 BCE = astronomical year 0; 1 CE = astronomical year 1."""
    text = str(label or "").strip()
    bce = BCE_RE.match(text)
    if bce:
        year = int(bce.group("year"))
        astro = 1 - year  # 1 BCE -> 0, 2 BCE -> -1
        return {
            "ok": True,
            "label": f"{year} BCE",
            "basis": "civil",
            "astronomical_year": astro,
            "conversion": "1 BCE = astronomical year 0",
        }
    ce = CE_RE.match(text)
    if ce:
        year = int(ce.group("year"))
        return {
            "ok": True,
            "label": f"{year} CE",
            "basis": "civil",
            "astronomical_year": year,
            "conversion": "1 CE = astronomical year 1",
        }
    parsed = parse_partial_date(text)
    astro = parsed["year"]
    label_out = civil_label(astro)
    return {**parsed, "label": label_out, "astronomical_year": astro, "conversion": "signed ISO year"}


def civil_label(astronomical_year: int) -> str:
    if astronomical_year <= 0:
        return f"{1 - astronomical_year} BCE"
    return f"{astronomical_year} CE"


def parse_partial_date(value: Any) -> dict[str, Any]:
    if isinstance(value, int):
        return {"ok": True, "year": value, "month": None, "day": None, "precision": "year", "invented_midnight": False}
    text = str(value or "").strip()
    match = YEAR_RE.match(text)
    if not match:
        raise CardError("TIME_INVALID", f"invalid time {text!r}")
    year = int(match.group("year"))
    if match.group("sign") == "-":
        year = -year
    month = int(match.group("month")) if match.group("month") else None
    day = int(match.group("day")) if match.group("day") else None
    if month is not None and not (1 <= month <= 12):
        raise CardError("TIME_INVALID", "month out of range")
    if day is not None and not (1 <= day <= 31):
        raise CardError("TIME_INVALID", "day out of range")
    precision = "day" if day else "month" if month else "year"
    return {
        "ok": True,
        "year": year,
        "month": month,
        "day": day,
        "precision": precision,
        "invented_midnight": False,
        "interval": _interval_for(year, month, day),
    }


def _interval_for(year: int, month: int | None, day: int | None) -> dict[str, Any]:
    if day:
        stamp = f"{year:04d}-{month:02d}-{day:02d}" if year >= 0 else f"{year}-{month:02d}-{day:02d}"
        return {"start": stamp, "end": stamp, "precision": "day"}
    if month:
        return {"start": f"{year}-{month:02d}", "end": f"{year}-{month:02d}", "precision": "month"}
    return {"start": str(year), "end": str(year), "precision": "year"}


def lookback_age(value: Any, *, reference_epoch: str = "1950 CE") -> dict[str, Any]:
    text = str(value or "").strip().lower().replace(",", "")
    match = re.match(r"^(\d+(?:\.\d+)?)\s*(a|ka|ma|ga|yr|years?)?(?:\s*bp)?$", text)
    if not match:
        raise CardError("TIME_INVALID", "lookback age required")
    amount = float(match.group(1))
    unit = (match.group(2) or "a").lower()
    factor = {"a": 1, "yr": 1, "year": 1, "years": 1, "ka": 1_000, "ma": 1_000_000, "ga": 1_000_000_000}[unit]
    years = amount * factor
    return {
        "ok": True,
        "basis": "lookback",
        "lookback_years": years,
        "reference_epoch": reference_epoch,
        "precision": "age",
        "gregorian_forced": False,
        "invented_date": False,
    }


def validate_time_basis_and_interval(payload: dict[str, Any]) -> dict[str, Any]:
    basis = str(payload.get("basis") or "civil")
    if basis not in TIME_BASES:
        raise CardError("TIME_INVALID", f"unknown time basis {basis}")
    if basis == "lookback":
        parsed = lookback_age(payload.get("interval") or payload.get("t") or payload.get("age"))
    elif basis == "model":
        parsed = {
            "ok": True,
            "basis": "model",
            "scenario": payload.get("scenario") or "unnamed",
            "baseline_history": False,
            "note": "Model chronologies stay on a separate rail and are never baseline history.",
        }
    else:
        parsed = astronomical_from_civil(str(payload.get("interval") or payload.get("t") or payload.get("label") or "1914"))
        parsed["basis"] = basis
    parsed["basis"] = basis
    parsed["root"] = payload.get("root") or payload.get("snapshot_root")
    return parsed


def join_time_bases(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    if left.get("basis") != right.get("basis"):
        return {
            "ok": False,
            "held": True,
            "code": "TIME_BASIS_HELD",
            "note": "Lookback and civil time stay on separate bases. Incompatible join is held.",
        }
    return {"ok": True, "held": False, "basis": left.get("basis")}


class TimelineClock:
    """Generation-counter query cancellation for onTimeChange(t)."""

    def __init__(self, snapshot_root: str = "genesis") -> None:
        self.generation = 0
        self.snapshot_root = snapshot_root
        self.current: dict[str, Any] | None = None
        self.receipts_rewritten = False
        self.chain_order_mutated = False

    def on_time_change(self, payload: dict[str, Any]) -> dict[str, Any]:
        parsed = validate_time_basis_and_interval(payload)
        self.generation += 1
        root = payload.get("snapshot_root") or payload.get("root") or self.snapshot_root
        self.snapshot_root = root
        self.current = parsed
        return {
            "ok": True,
            "generation": self.generation,
            "snapshot_root": root,
            "time": parsed,
            "cancelled_obsolete": True,
            "receipts_rewritten": False,
            "chain_order_mutated": False,
            "presentation_only": True,
        }

    def accept_response(self, generation: int, snapshot_root: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        current = generation == self.generation and snapshot_root == self.snapshot_root
        return {
            "ok": current,
            "accepted": current,
            "stale": not current,
            "generation": generation,
            "current_generation": self.generation,
            "snapshot_root": snapshot_root,
            "body": body if current else None,
        }


def coverage_bar(segments: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    rows = list(segments or [])
    if not rows:
        rows = [
            {"from": "ancient", "to": "1800", "state": "unavailable"},
            {"from": "1800", "to": "1945", "state": "partial"},
            {"from": "1945", "to": "2000", "state": "modeled"},
            {"from": "2000", "to": "present", "state": "verified"},
        ]
    for row in rows:
        if row.get("state") not in COVERAGE_STATES:
            raise CardError("COVERAGE_INVALID", f"unknown coverage {row.get('state')}")
    return {
        "ok": True,
        "states": list(COVERAGE_STATES),
        "segments": rows,
        "substituted_newest": False,
        "note": "Coverage never silently substitutes the newest source.",
    }


def playback_frames(start: int, end: int, available: set[int] | None = None) -> dict[str, Any]:
    available = set(available or [])
    frames = []
    year = start
    step = 1 if end >= start else -1
    while True:
        if year in available:
            frames.append({"year": year, "available": True, "gap": False, "invented": False})
        else:
            frames.append({"year": year, "available": False, "gap": True, "invented": False, "label": "gap"})
        if year == end:
            break
        year += step
    return {
        "ok": True,
        "frames": frames,
        "gaps": [frame["year"] for frame in frames if frame["gap"]],
        "invented_frames": False,
    }


def compare_epochs(
    left: dict[str, Any],
    right: dict[str, Any],
    *,
    shared_camera: bool = True,
    same_layer_lock: bool = True,
    mode: str = "split",
) -> dict[str, Any]:
    return {
        "ok": True,
        "mode": mode,
        "left": deepcopy(left),
        "right": deepcopy(right),
        "shared_camera": shared_camera,
        "same_layer_lock": same_layer_lock,
        "independent_locks": not (shared_camera and same_layer_lock),
        "date_labels": [left.get("label") or left.get("interval"), right.get("label") or right.get("interval")],
        "sources_distinct": left.get("source") != right.get("source") or left.get("interval") != right.get("interval"),
        "receipts_rewritten": False,
    }


def uncertainty_band(snapshot_valid_for: str | None, selected: str) -> dict[str, Any]:
    if not snapshot_valid_for:
        return {
            "ok": True,
            "status": "missing",
            "band": True,
            "extended_falsely": False,
            "note": "No historical border snapshot is valid for the selected date.",
        }
    if str(snapshot_valid_for) != str(selected):
        return {
            "ok": True,
            "status": "partial",
            "band": True,
            "snapshot": snapshot_valid_for,
            "selected": selected,
            "extended_falsely": False,
            "note": f"Snapshot {snapshot_valid_for} is not valid for {selected}. Uncertainty band shown.",
        }
    return {"ok": True, "status": "verified", "band": False, "extended_falsely": False}
