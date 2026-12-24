"""Canonical TimeSpec with half-open intervals [start, end).

Unknown dates stay null. Year 1307 is a year-scale interval.
1 BCE is astronomical year 0 only when that convention is declared.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import math
import re
from typing import Any

from ..card import CardError

BASES = ("civil", "lookback", "geological", "forecast")
PRECISIONS = ("year", "month", "day", "time", "age", "unknown")
_YEAR = re.compile(r"^-?\d+$")
_MONTH_DAYS = (0, 31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


class TimeSpecError(CardError):
    pass


def _year_int(raw: Any) -> int | None:
    if raw in (None, ""):
        return None
    if isinstance(raw, bool) or isinstance(raw, float):
        if isinstance(raw, float) and not math.isfinite(raw):
            raise TimeSpecError("TIME_REFUSE", "year is not finite")
        raise TimeSpecError("TIME_REFUSE", "year must be an integer")
    text = str(raw).strip()
    if text.upper().endswith("BCE") or text.upper().endswith("BC"):
        digits = text.upper().replace("BCE", "").replace("BC", "").strip()
        if not _YEAR.fullmatch(digits):
            raise TimeSpecError("TIME_REFUSE", "unparseable BCE year")
        year = int(digits)
        if year < 1:
            raise TimeSpecError("TIME_REFUSE", "BCE year must be >= 1")
        return 1 - year
    if not _YEAR.fullmatch(text):
        raise TimeSpecError("TIME_REFUSE", f"unparseable year {raw!r}")
    return int(text)


def _month_day(bound: dict[str, Any]) -> tuple[int, int]:
    try:
        month = int(bound.get("month") if bound.get("month") not in (None, "") else 1)
        day = int(bound.get("day") if bound.get("day") not in (None, "") else 1)
    except (TypeError, ValueError) as exc:
        raise TimeSpecError("TIME_REFUSE", "month/day must be integers") from exc
    if month < 1 or month > 12:
        raise TimeSpecError("TIME_REFUSE", "month must be in 1..12")
    if day < 1 or day > _MONTH_DAYS[month]:
        raise TimeSpecError("TIME_REFUSE", "day is out of range for month")
    return month, day


def parse_timespec(raw: dict[str, Any] | None) -> dict[str, Any]:
    if raw is None:
        return {
            "basis": "civil",
            "calendar": None,
            "literal": None,
            "precision": "unknown",
            "start": None,
            "end_exclusive": None,
            "source_exact": False,
            "conversion_rule": None,
            "unknown": True,
        }
    if not isinstance(raw, dict):
        raise TimeSpecError("TIME_REFUSE", "TimeSpec must be an object")
    basis = str(raw.get("basis") or "civil")
    if basis not in BASES:
        raise TimeSpecError("TIME_REFUSE", f"unsupported time basis {basis}")
    precision = str(raw.get("precision") or "unknown")
    if precision not in PRECISIONS:
        raise TimeSpecError("TIME_REFUSE", f"unsupported precision {precision}")
    literal = raw.get("literal")
    if basis == "lookback":
        return {
            "basis": "lookback",
            "reference_epoch": raw.get("reference_epoch"),
            "units": raw.get("units") or raw.get("unit"),
            "min_age": None if raw.get("min_age") in (None, "") else str(raw.get("min_age")),
            "max_age": None if raw.get("max_age") in (None, "") else str(raw.get("max_age")),
            "literal": literal,
            "precision": precision if precision != "unknown" else "age",
            "unknown": raw.get("min_age") in (None, "") and raw.get("max_age") in (None, ""),
            "source_exact": bool(raw.get("source_exact")),
        }
    start = raw.get("start")
    end = raw.get("end_exclusive")
    if literal in (None, "") and start in (None, "") and raw.get("unknown"):
        return parse_timespec(None)
    if isinstance(literal, str) and literal.isdigit() and precision in {"unknown", "year"} and start is None:
        year = literal
        start = {"year": year, "month": 1, "day": 1}
        end = {"year": str(int(year) + 1), "month": 1, "day": 1}
        precision = "year"
    if start is None and literal in (None, ""):
        if literal not in (None, "") and not (isinstance(literal, str) and literal.isdigit()):
            raise TimeSpecError("TIME_REFUSE", "unparseable literal date")
        return {
            "basis": basis,
            "calendar": raw.get("calendar"),
            "literal": None,
            "precision": "unknown",
            "start": None,
            "end_exclusive": None,
            "source_exact": False,
            "conversion_rule": raw.get("conversion_rule"),
            "unknown": True,
        }
    parsed = {
        "basis": basis,
        "calendar": raw.get("calendar") or "proleptic_gregorian",
        "literal": None if literal in (None, "") else str(literal),
        "precision": precision,
        "start": start,
        "end_exclusive": end,
        "source_exact": bool(raw.get("source_exact", precision in {"year", "month", "day", "time"})),
        "conversion_rule": raw.get("conversion_rule") or "calendar-v1",
        "unknown": False,
        "era_convention": raw.get("era_convention"),
    }
    bounds = interval_of(parsed)
    if bounds is None:
        raise TimeSpecError("TIME_REFUSE", "known TimeSpec needs parseable start and end_exclusive")
    if bounds[0] >= bounds[1]:
        raise TimeSpecError("TIME_REFUSE", "start must be strictly before end_exclusive")
    return parsed


def _bound_tuple(bound: Any) -> tuple[int, int, int] | None:
    if bound in (None, ""):
        return None
    if isinstance(bound, dict):
        year = _year_int(bound.get("year"))
        if year is None:
            return None
        month, day = _month_day(bound)
        return (year, month, day)
    if isinstance(bound, str) and bound.isdigit():
        return (int(bound), 1, 1)
    raise TimeSpecError("TIME_REFUSE", "unparseable interval bound")


def interval_of(spec: dict[str, Any]) -> tuple[tuple[int, int, int], tuple[int, int, int]] | None:
    parsed = spec if "precision" in spec and "basis" in spec and "unknown" in spec else parse_timespec(spec)
    if parsed.get("unknown") or parsed.get("basis") == "lookback":
        return None
    start = _bound_tuple(parsed.get("start"))
    end = _bound_tuple(parsed.get("end_exclusive"))
    if start is None or end is None:
        return None
    return start, end


def overlaps(a: dict[str, Any], b: dict[str, Any]) -> bool | None:
    """Half-open overlap: max(starts) < min(ends). Touching endpoints do not overlap."""
    ia, ib = interval_of(a), interval_of(b)
    if ia is None or ib is None:
        return None
    pa = a if "basis" in a else parse_timespec(a)
    pb = b if "basis" in b else parse_timespec(b)
    if pa.get("basis") != pb.get("basis"):
        return None
    start = max(ia[0], ib[0])
    end = min(ia[1], ib[1])
    return start < end


def compare_intervals(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    pa, pb = parse_timespec(a), parse_timespec(b)
    if pa.get("basis") != pb.get("basis") or (
        pa.get("calendar") and pb.get("calendar") and pa.get("calendar") != pb.get("calendar")
    ):
        return {"comparable": False, "overlap": None, "reason": "NOT_COMPARABLE"}
    ov = overlaps(pa, pb)
    if ov is None:
        return {"comparable": False, "overlap": None, "reason": "unknown interval"}
    return {"comparable": True, "overlap": ov, "half_open": True}


def year_1307() -> dict[str, Any]:
    return parse_timespec(
        {
            "basis": "civil",
            "calendar": "proleptic_gregorian",
            "literal": "1307",
            "precision": "year",
            "start": {"year": "1307", "month": 1, "day": 1},
            "end_exclusive": {"year": "1308", "month": 1, "day": 1},
            "source_exact": True,
            "conversion_rule": "calendar-v1",
        }
    )


def bce_year(year_bce: int, *, astronomical: bool) -> dict[str, Any]:
    if year_bce < 1:
        raise TimeSpecError("TIME_REFUSE", "BCE year must be >= 1")
    astro = 1 - year_bce if astronomical else None
    return {
        "basis": "civil",
        "calendar": "proleptic_gregorian",
        "literal": f"{year_bce} BCE",
        "precision": "year",
        "era_convention": "astronomical_year_0" if astronomical else "civil_bce_ce",
        "astronomical_year": astro,
        "start": {"year": str(astro if astronomical else -year_bce), "month": 1, "day": 1},
        "end_exclusive": {"year": str((astro + 1) if astronomical else (-year_bce + 1)), "month": 1, "day": 1},
        "source_exact": True,
        "conversion_rule": "calendar-v1",
        "unknown": False,
    }
