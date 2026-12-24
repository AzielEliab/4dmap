"""RFC 8785 JSON Canonicalization Scheme (JCS) helpers.

Used only by new 4DM-RECEIPT-V1 and 4DM-CROSS-LATTICE-V1 contracts.
Legacy 4DM-CARD serialization is unchanged.

Rejects duplicate keys, NaN, Infinity, and non-finite numbers.
Decimal and large-integer quantities in hashed cores are strings.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import json
import math
from typing import Any

from .card import CardError

SAFE_INT_MAX = 2**53 - 1


def _reject_constant(name: str) -> None:
    raise CardError("JCS_REFUSE", f"non-finite JSON value {name} is refused")


def parse_strict(text: str | bytes) -> Any:
    """Parse JSON and refuse duplicate keys and non-finite numbers."""
    if isinstance(text, bytes):
        text = text.decode("utf-8")

    def pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, value in pairs:
            if key in out:
                raise CardError("JCS_REFUSE", f"duplicate JSON key {key!r}")
            out[key] = value
        return out

    try:
        return json.loads(text, object_pairs_hook=pairs_hook, parse_constant=_reject_constant)
    except CardError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CardError("JCS_REFUSE", "JSON parse failed") from exc


def _utf16_key(text: str) -> bytes:
    return text.encode("utf-16-be")


def _reject_lone_surrogates(text: str, path: str) -> None:
    i = 0
    while i < len(text):
        code = ord(text[i])
        if 0xD800 <= code <= 0xDBFF:
            if i + 1 >= len(text) or not (0xDC00 <= ord(text[i + 1]) <= 0xDFFF):
                raise CardError("JCS_REFUSE", f"lone surrogate at {path}")
            i += 2
            continue
        if 0xDC00 <= code <= 0xDFFF:
            raise CardError("JCS_REFUSE", f"lone surrogate at {path}")
        i += 1


def _check_value(value: Any, path: str = "$") -> None:
    if value is None or isinstance(value, bool):
        return
    if isinstance(value, str):
        _reject_lone_surrogates(value, path)
        return
    if isinstance(value, int) and not isinstance(value, bool):
        if abs(value) > SAFE_INT_MAX:
            raise CardError("JCS_REFUSE", f"integer at {path} exceeds safe range; use a string")
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CardError("JCS_REFUSE", f"non-finite number at {path}")
        raise CardError("JCS_REFUSE", f"floating-point number at {path} is refused; use a decimal string")
    if isinstance(value, list):
        for i, item in enumerate(value):
            _check_value(item, f"{path}[{i}]")
        return
    if isinstance(value, dict):
        seen: set[str] = set()
        for key, item in value.items():
            if not isinstance(key, str):
                raise CardError("JCS_REFUSE", f"non-string key at {path}")
            _reject_lone_surrogates(key, f"{path}.<key>")
            if key in seen:
                raise CardError("JCS_REFUSE", f"duplicate JSON key {key!r}")
            seen.add(key)
            _check_value(item, f"{path}.{key}")
        return
    raise CardError("JCS_REFUSE", f"unsupported JSON type at {path}")


def canonicalize(value: Any) -> Any:
    """Return a JCS-ready structure with sorted object keys."""
    _check_value(value)
    if isinstance(value, dict):
        return {key: canonicalize(value[key]) for key in sorted(value, key=_utf16_key)}
    if isinstance(value, list):
        return [canonicalize(item) for item in value]
    return value


def jcs_dumps(value: Any) -> str:
    """Serialize ``value`` as RFC 8785 JCS (UTF-8 text, no extra whitespace)."""
    ready = canonicalize(value)
    return json.dumps(ready, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def jcs_bytes(value: Any) -> bytes:
    return jcs_dumps(value).encode("utf-8")
