"""Strict RFC3339 UTC timestamps for new receipt and cross-lattice cores.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import re
from datetime import datetime

from .card import CardError

_RFC3339_Z = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z$")


def validate_recorded_at(value: object, *, code: str = "RECEIPT_REFUSE") -> str:
    text = str(value or "")
    match = _RFC3339_Z.fullmatch(text)
    if not match:
        raise CardError(code, "recorded_at must be canonical RFC3339 UTC YYYY-MM-DDTHH:MM:SSZ")
    year, month, day, hour, minute, second = (int(part) for part in match.groups())
    try:
        datetime(year, month, day, hour, minute, second)
    except ValueError as exc:
        raise CardError(code, "recorded_at is not a real UTC timestamp") from exc
    return text
