"""AZConsequence pattern-chain ingest for 4DMap.

Incoming schema: 4dm.pattern_chain.azconsequence.v1
Hash domain: 4DM-PATTERN-AZCONSEQUENCE-V1
Cross-lattice domain: 4DM-CROSS-LATTICE-V1

Scenario links stay on Plane C. They are never promoted to Plane A
baseline evidence. This chain is append-only and separate from legacy
4DM-CARD bytes, ids, and hashes.

Standalone 4DMap (Python / CLI / JSON export-import) and aziel-runtime
share the same canonical bytes and hashes. No public write endpoint.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import fcntl
import hashlib
import ipaddress
import json
import math
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .card import CardError, scan_identity, scan_intent, verify_card
from .scope import AUTHOR, GENESIS_PREV

SCHEMA = "4dm.pattern_chain.azconsequence.v1"
CHAIN = "azconsequence"
LINK_KIND = "scenario_link_only"
PATTERN_DOMAIN = "4DM-PATTERN-AZCONSEQUENCE-V1"
CROSS_DOMAIN = "4DM-CROSS-LATTICE-V1"
CROSS_SCHEMA = "4dm.cross_lattice.v1"
CHAIN_FORMAT = "4dmap-azconsequence-chain-1"
PLANE_C = "C"
ENV_PATH = "FOURDMAP_AZCONSEQUENCE"

REQUIRED_FIELDS = (
    "schema",
    "chain",
    "link_kind",
    "baseline_promotion",
    "personal",
    "public_info",
    "case_id",
    "receipt_hash",
    "prev",
    "seq",
    "recorded_at",
    "temporal_window",
    "spatial_region",
    "top_scenarios",
    "rank_unstable",
    "evidence_gaps",
)
OPTIONAL_FIELDS = frozenset({"source_refs", "h"})
ANNOTATION_FIELDS = frozenset({"plane", "baseline", "promoted_to_plane_a"})
ALLOWED_FIELDS = frozenset(REQUIRED_FIELDS) | OPTIONAL_FIELDS | ANNOTATION_FIELDS

_HASH_RE = re.compile(r"^[a-f0-9]{64}$")
_SEQ_RE = re.compile(r"^(0|[1-9][0-9]*)$")
_RFC3339_UTC = re.compile(
    r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(\.\d+)?(Z|\+00:00)$"
)
_WINDOW_KEYS = frozenset({"start", "end", "basis"})
_SCENARIO_REQUIRED = frozenset({"id", "label", "posterior"})
_SCENARIO_OPTIONAL = frozenset({"range", "feasible"})
_LAT_KEYS = ("lat", "latitude")
_LON_KEYS = ("lon", "lng", "longitude")

MAX_DEPTH = 32
MAX_CASE_ID = 128
MAX_SCENARIOS = 64
MAX_GAPS = 64
MAX_GAP_LEN = 512
MAX_SOURCE_REFS = 256
MAX_LABEL = 240
MAX_JSON_BYTES = 65536
MAX_CHAIN_FILE_BYTES = 64 * 1024 * 1024
WRITE_OPS = frozenset({"azconsequence_ingest", "azconsequence_import"})
CROSS_REQUIRED = (
    "schema",
    "pattern_schema",
    "chain",
    "pattern_h",
    "pattern_prev",
    "pattern_seq",
    "case_id",
    "receipt_hash",
    "link_kind",
    "baseline_promotion",
    "personal",
    "public_info",
    "plane",
    "lattice_tip",
    "h",
)
CROSS_ALLOWED = frozenset(CROSS_REQUIRED) | {"author"}

_EMAIL_RE = re.compile(r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}", re.I)
_PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d\-\s().]{8,}\d)(?!\w)")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_IPV6_TOKEN_RE = re.compile(r"[0-9A-Fa-f:.%]+")

_CHAIN: list[dict[str, Any]] = []


def reset_azconsequence_chain() -> None:
    """Clear the in-process pattern chain. Tests use this. Legacy cards stay."""
    _CHAIN.clear()


def chain_path() -> Path:
    override = os.environ.get(ENV_PATH)
    if override:
        return Path(override).expanduser()
    return Path.home() / ".4dmap" / "azconsequence-chain.json"


def lock_path() -> Path:
    target = chain_path()
    return target.with_name(target.name + ".lock")


@contextmanager
def chain_file_lock(*, exclusive: bool = True) -> Iterator[None]:
    path = lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        yield
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def _cap_depth(depth: int) -> None:
    if depth > MAX_DEPTH:
        _refuse("AZC-DEPTH", f"nesting deeper than {MAX_DEPTH} is refused")


def _looks_like_ip(token: str) -> bool:
    try:
        ipaddress.ip_address(token)
        return True
    except ValueError:
        return False


def _scan_pii_text(text: str, label: str) -> None:
    if _EMAIL_RE.search(text):
        _refuse("AZC-PII", f"{label} contains an email address")
    for match in _PHONE_RE.findall(text):
        token = match.strip()
        digits = re.sub(r"\D", "", token)
        if len(digits) >= 10 and not _DATE_RE.match(token):
            _refuse("AZC-PII", f"{label} contains a phone number")
    for match in _IPV4_RE.findall(text):
        if _looks_like_ip(match):
            _refuse("AZC-PII", f"{label} contains an IP address")
    for match in _IPV6_TOKEN_RE.findall(text):
        candidate = match.strip(".")
        if ":" not in candidate:
            continue
        if _looks_like_ip(candidate):
            _refuse("AZC-PII", f"{label} contains an IP address")


def _scan_pii(value: Any, label: str, depth: int = 0) -> None:
    _cap_depth(depth)
    if isinstance(value, dict):
        if "personal" in value and value.get("personal") not in (False, None):
            _refuse("AZC-PII", f"{label} contains a nested personal flag")
        for key, inner in value.items():
            _scan_pii_text(str(key), label)
            _scan_pii(inner, label, depth + 1)
        return
    if isinstance(value, list):
        for inner in value:
            _scan_pii(inner, label, depth + 1)
        return
    if isinstance(value, str):
        _scan_pii_text(value, label)


def _refuse(code: str, message: str) -> None:
    raise CardError(code, message)


def _literal_bool(payload: dict[str, Any], key: str, expected: bool) -> bool:
    if key not in payload:
        _refuse("AZC-BOOL", f"{key} is required and must be the boolean {str(expected).lower()}")
    value = payload[key]
    if type(value) is not bool:
        _refuse("AZC-BOOL", f"{key} must be a JSON boolean, not {type(value).__name__}")
    if value is not expected:
        _refuse("AZC-BOOL", f"{key} must be {str(expected).lower()}")
    return value


def _require_str(payload: dict[str, Any], key: str) -> str:
    if key not in payload:
        _refuse("AZC-FIELD", f"{key} is required")
    value = payload[key]
    if not isinstance(value, str) or not value.strip():
        _refuse("AZC-FIELD", f"{key} must be a non-empty string")
    return value


def _hex64(value: Any, key: str) -> str:
    if not isinstance(value, str) or not _HASH_RE.match(value):
        _refuse("AZC-HASH", f"{key} must be 64 lowercase hex characters")
    return value


def _finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _refuse("AZC-NAN", f"{label} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        _refuse("AZC-NAN", f"{label} must be a finite number; NaN and Infinity are refused")
    return number


def _rfc3339_utc(value: Any, label: str, *, allow_null: bool = False) -> str | None:
    if value is None:
        if allow_null:
            return None
        _refuse("AZC-TIME", f"{label} must be an RFC3339 UTC timestamp")
    if not isinstance(value, str) or not _RFC3339_UTC.match(value):
        _refuse("AZC-TIME", f"{label} must be an RFC3339 UTC timestamp")
    stamp = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(stamp)
    except ValueError:
        _refuse("AZC-TIME", f"{label} is not a valid RFC3339 UTC timestamp")
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        _refuse("AZC-TIME", f"{label} must be UTC")
    return value


def _utf16_key(text: str) -> bytes:
    return text.encode("utf-16-be")


def _es6_number(value: int | float) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _refuse("AZC-JCS", "JCS number must be an int or float")
    if isinstance(value, int):
        as_float = float(value)
        if not math.isfinite(as_float) or int(as_float) != value:
            _refuse("AZC-JCS", "JSON number is not expressible as IEEE 754")
        value = as_float
    if not math.isfinite(value):
        _refuse("AZC-NAN", "NaN and Infinity are refused before hashing")
    if value == 0.0:
        return "0"
    sign = "-" if math.copysign(1.0, value) < 0.0 else ""
    magnitude = abs(value)
    digits = None
    exp = None
    for width in range(1, 18):
        text = format(magnitude, f".{width - 1}e")
        if float(text) == magnitude:
            mantissa, exp_text = text.split("e")
            digits = mantissa.replace(".", "")
            exp = int(exp_text)
            break
    if digits is None or exp is None:
        _refuse("AZC-JCS", "could not serialize a finite JSON number")
    digits = digits.rstrip("0") or "0"
    width = len(digits)
    order = exp + 1
    if width <= order <= 21:
        body = digits + ("0" * (order - width))
    elif 0 < order <= 21:
        body = digits[:order] + "." + digits[order:]
    elif -6 < order <= 0:
        body = "0." + ("0" * (-order)) + digits
    else:
        coeff = digits if width == 1 else digits[0] + "." + digits[1:]
        sci_exp = order - 1
        body = coeff + "e" + ("+" if sci_exp >= 0 else "") + str(sci_exp)
    return sign + body


def _jcs_string(value: str) -> str:
    out = ['"']
    for char in value:
        code = ord(char)
        if 0xD800 <= code <= 0xDFFF:
            _refuse("AZC-JCS", "lone surrogate refused")
        if char == '"':
            out.append('\\"')
        elif char == "\\":
            out.append("\\\\")
        elif char == "\b":
            out.append("\\b")
        elif char == "\t":
            out.append("\\t")
        elif char == "\n":
            out.append("\\n")
        elif char == "\f":
            out.append("\\f")
        elif char == "\r":
            out.append("\\r")
        elif code < 0x20:
            out.append(f"\\u{code:04x}")
        else:
            out.append(char)
    out.append('"')
    return "".join(out)


def jcs_canonicalize(value: Any, _depth: int = 0) -> str:
    """RFC 8785 JCS. Rejects NaN, Infinity, duplicate keys, and unsupported types."""
    _cap_depth(_depth)
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return _jcs_string(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return _es6_number(value)
    if isinstance(value, list):
        return "[" + ",".join(jcs_canonicalize(item, _depth + 1) for item in value) + "]"
    if isinstance(value, dict):
        keys = list(value)
        if any(not isinstance(key, str) for key in keys):
            _refuse("AZC-JCS", "JCS object keys must be strings")
        if len(keys) != len(set(keys)):
            _refuse("AZC-DUP-KEY", "duplicate JSON keys are refused")
        parts = []
        for key in sorted(keys, key=_utf16_key):
            parts.append(_jcs_string(key) + ":" + jcs_canonicalize(value[key], _depth + 1))
        return "{" + ",".join(parts) + "}"
    _refuse("AZC-JCS", f"unsupported JCS type {type(value).__name__}")
    raise AssertionError("unreachable")


def _pairs_no_duplicates(pairs: list[tuple[Any, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            _refuse("AZC-DUP-KEY", f"duplicate JSON key {key!r} is refused")
        out[key] = value
    return out


def _reject_constant(name: str) -> None:
    _refuse("AZC-NAN", f"{name} is refused; NaN and Infinity are not valid JSON numbers")


def parse_json(text: str, *, max_bytes: int = MAX_JSON_BYTES) -> Any:
    raw = text if isinstance(text, str) else ""
    if len(raw.encode("utf-8")) > max_bytes:
        _refuse("AZC-SIZE", f"pattern-chain JSON exceeds {max_bytes} bytes")
    try:
        return json.loads(
            raw,
            object_pairs_hook=_pairs_no_duplicates,
            parse_constant=_reject_constant,
        )
    except CardError:
        raise
    except json.JSONDecodeError as exc:
        raise CardError("AZC-JSON", "pattern-chain JSON is not valid") from exc


def _assert_entry_bytes(value: Any) -> None:
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_JSON_BYTES:
        _refuse("AZC-SIZE", f"pattern-chain entry exceeds {MAX_JSON_BYTES} bytes")


def _assert_depth(value: Any, depth: int = 0) -> None:
    _cap_depth(depth)
    if isinstance(value, dict):
        for inner in value.values():
            _assert_depth(inner, depth + 1)
        return
    if isinstance(value, list):
        for inner in value:
            _assert_depth(inner, depth + 1)


def domain_hash(domain: str, core: dict[str, Any]) -> str:
    canonical = jcs_canonicalize(core).encode("utf-8")
    digest = hashlib.sha256(domain.encode("utf-8") + b"\x00" + canonical).hexdigest()
    return digest


def pattern_core(entry: dict[str, Any]) -> dict[str, Any]:
    core = {key: entry[key] for key in REQUIRED_FIELDS}
    core["source_refs"] = list(entry.get("source_refs") or [])
    return core


def pattern_hash(entry: dict[str, Any]) -> str:
    return domain_hash(PATTERN_DOMAIN, pattern_core(entry))


def _coord_pair(region: dict[str, Any]) -> tuple[float, float] | None:
    lat = lon = None
    for key in _LAT_KEYS:
        if key in region and region[key] is not None:
            lat = _finite_number(region[key], key)
            break
    for key in _LON_KEYS:
        if key in region and region[key] is not None:
            lon = _finite_number(region[key], key)
            break
    if (lat is None) ^ (lon is None):
        _refuse("AZC-SPATIAL", "latitude and longitude must be supplied together")
    if lat is None:
        return None
    if lat < -90.0 or lat > 90.0 or lon < -180.0 or lon > 180.0:
        _refuse("AZC-SPATIAL", "latitude/longitude are out of range")
    return lat, lon


def _walk_coords(value: Any, depth: int = 0) -> None:
    _cap_depth(depth)
    if isinstance(value, dict):
        pair = _coord_pair(value)
        if pair is not None and pair[0] == 0.0 and pair[1] == 0.0:
            _refuse("AZC-SPATIAL", "fabricated 0,0 coordinates are refused; unknown stays null")
        for inner in value.values():
            _walk_coords(inner, depth + 1)
        return
    if isinstance(value, list):
        if (
            len(value) >= 2
            and all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in value[:2])
        ):
            first = _finite_number(value[0], "coord")
            second = _finite_number(value[1], "coord")
            if first == 0.0 and second == 0.0:
                _refuse("AZC-SPATIAL", "fabricated 0,0 coordinates are refused; unknown stays null")
        for inner in value:
            if isinstance(inner, (dict, list)):
                _walk_coords(inner, depth + 1)
            elif isinstance(inner, float) and not math.isfinite(inner):
                _refuse("AZC-NAN", "spatial coordinate is not finite")


def _spatial_region(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        _refuse("AZC-SPATIAL", "spatial_region must be an object or null")
    _assert_depth(value)
    scan_identity(value)
    scan_intent(value)
    _scan_pii(value, "spatial_region")
    _walk_coords(value)
    jcs_canonicalize(value)
    return value


def _window(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        _refuse("AZC-WINDOW", "temporal_window must be an object")
    extra = set(value) - _WINDOW_KEYS
    missing = _WINDOW_KEYS - set(value)
    if extra:
        _refuse("AZC-WINDOW", "temporal_window has unsupported keys")
    if missing:
        _refuse("AZC-WINDOW", "temporal_window needs start, end, and basis")
    start = _rfc3339_utc(value["start"], "temporal_window.start", allow_null=True)
    end = _rfc3339_utc(value["end"], "temporal_window.end", allow_null=True)
    basis = value["basis"]
    if basis is not None and not isinstance(basis, str):
        _refuse("AZC-WINDOW", "temporal_window.basis must be a string or null")
    if start is not None and end is not None:
        start_dt = datetime.fromisoformat(start[:-1] + "+00:00" if start.endswith("Z") else start)
        end_dt = datetime.fromisoformat(end[:-1] + "+00:00" if end.endswith("Z") else end)
        if not start_dt < end_dt:
            _refuse("AZC-WINDOW", "temporal_window is half-open [start, end); start must be before end")
    return {"start": start, "end": end, "basis": basis}


def _range_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, list) and len(value) == 2:
        low = _finite_number(value[0], "range")
        high = _finite_number(value[1], "range")
        if low > high:
            _refuse("AZC-SCENARIO", "scenario range low must be <= high")
        return [low, high]
    if isinstance(value, dict):
        keys = set(value)
        if keys <= {"min", "max"} and "min" in value and "max" in value:
            low = _finite_number(value["min"], "range.min")
            high = _finite_number(value["max"], "range.max")
        elif keys <= {"low", "high"} and "low" in value and "high" in value:
            low = _finite_number(value["low"], "range.low")
            high = _finite_number(value["high"], "range.high")
        else:
            _refuse("AZC-SCENARIO", "scenario range must be [low, high] or {min,max}")
        if low > high:
            _refuse("AZC-SCENARIO", "scenario range low must be <= high")
        return value
    _refuse("AZC-SCENARIO", "scenario range must be a pair or object")
    raise AssertionError("unreachable")


def _scenarios(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        _refuse("AZC-SCENARIO", "top_scenarios must be a list")
    if len(value) > MAX_SCENARIOS:
        _refuse("AZC-SIZE", f"top_scenarios exceeds {MAX_SCENARIOS} entries")
    out = []
    for index, row in enumerate(value):
        if not isinstance(row, dict):
            _refuse("AZC-SCENARIO", f"top_scenarios[{index}] must be an object")
        extra = set(row) - _SCENARIO_REQUIRED - _SCENARIO_OPTIONAL
        missing = _SCENARIO_REQUIRED - set(row)
        if extra:
            _refuse("AZC-SCENARIO", f"top_scenarios[{index}] has unsupported keys")
        if missing:
            _refuse("AZC-SCENARIO", f"top_scenarios[{index}] needs id, label, and posterior")
        ident = row["id"]
        label = row["label"]
        if not isinstance(ident, str) or not ident.strip():
            _refuse("AZC-SCENARIO", "scenario id must be a non-empty string")
        if not isinstance(label, str) or not label.strip():
            _refuse("AZC-SCENARIO", "scenario label must be a non-empty string")
        if len(ident) > MAX_LABEL or len(label) > MAX_LABEL:
            _refuse("AZC-SIZE", "scenario id and label must stay within length caps")
        posterior = _finite_number(row["posterior"], "posterior")
        if posterior < 0.0 or posterior > 1.0:
            _refuse("AZC-SCENARIO", "posterior must be inside [0, 1]")
        item: dict[str, Any] = {"id": ident, "label": label, "posterior": row["posterior"]}
        if "range" in row:
            item["range"] = _range_value(row["range"])
        if "feasible" in row:
            if type(row["feasible"]) is not bool:
                _refuse("AZC-SCENARIO", "feasible must be a JSON boolean")
            item["feasible"] = row["feasible"]
        scan_identity(item)
        scan_intent(item)
        out.append(item)
    return out


def _string_list(value: Any, label: str) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        _refuse("AZC-FIELD", f"{label} must be a list of strings")
    if len(value) > MAX_GAPS:
        _refuse("AZC-SIZE", f"{label} exceeds {MAX_GAPS} entries")
    for item in value:
        if len(item) > MAX_GAP_LEN:
            _refuse("AZC-SIZE", f"{label} entries must stay within {MAX_GAP_LEN} characters")
    return list(value)


def _source_refs(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        _refuse("AZC-REFS", "source_refs must be a list of 64-hex hashes")
    if len(value) > MAX_SOURCE_REFS:
        _refuse("AZC-SIZE", f"source_refs exceeds {MAX_SOURCE_REFS} entries")
    refs = []
    for item in value:
        refs.append(_hex64(item, "source_refs"))
    return refs


def validate_envelope(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        _refuse("AZC-FIELD", "pattern-chain envelope must be an object")
    _assert_depth(payload)
    _assert_entry_bytes(payload)
    extra = set(payload) - ALLOWED_FIELDS
    if extra:
        _refuse("AZC-FIELD", f"unsupported envelope keys: {sorted(extra)}")
    missing = [key for key in REQUIRED_FIELDS if key not in payload]
    if missing:
        _refuse("AZC-FIELD", f"missing envelope fields: {missing}")
    if payload.get("plane") not in (None, "", PLANE_C, "plane C", "Plane C"):
        _refuse("AZC-PROMOTE", "azconsequence scenario links stay on Plane C")
    if "baseline" in payload and payload.get("baseline") is not False:
        _refuse("AZC-PROMOTE", "azconsequence scenario links are never promoted to Plane A")
    if "promoted_to_plane_a" in payload and payload.get("promoted_to_plane_a") is not False:
        _refuse("AZC-PROMOTE", "azconsequence scenario links are never promoted to Plane A")
    if payload.get("schema") != SCHEMA:
        _refuse("AZC-SCHEMA", f"schema must be {SCHEMA}")
    if payload.get("chain") != CHAIN:
        _refuse("AZC-CHAIN", f"chain must be {CHAIN}")
    if payload.get("link_kind") != LINK_KIND:
        _refuse("AZC-LINK-KIND", "link_kind must be scenario_link_only")
    _literal_bool(payload, "baseline_promotion", False)
    _literal_bool(payload, "personal", False)
    _literal_bool(payload, "public_info", True)
    case_id = _require_str(payload, "case_id")
    if len(case_id) > MAX_CASE_ID:
        _refuse("AZC-SIZE", f"case_id must stay within {MAX_CASE_ID} characters")
    scan_identity(case_id)
    scan_intent(case_id)
    _scan_pii(case_id, "case_id")
    receipt_hash = _hex64(payload.get("receipt_hash"), "receipt_hash")
    prev = _hex64(payload.get("prev"), "prev")
    seq = payload.get("seq")
    if not isinstance(seq, str) or not _SEQ_RE.match(seq):
        _refuse("AZC-SEQ", 'seq must be a string integer such as "0" or "1"')
    recorded_at = _rfc3339_utc(payload.get("recorded_at"), "recorded_at")
    window = _window(payload.get("temporal_window"))
    region = _spatial_region(payload.get("spatial_region"))
    scenarios = _scenarios(payload.get("top_scenarios"))
    if type(payload.get("rank_unstable")) is not bool:
        _refuse("AZC-BOOL", "rank_unstable must be a JSON boolean")
    gaps = _string_list(payload.get("evidence_gaps"), "evidence_gaps")
    for gap in gaps:
        scan_identity(gap)
        scan_intent(gap)
        _scan_pii(gap, "evidence_gaps")
    refs = _source_refs(payload.get("source_refs") if "source_refs" in payload else [])
    core = {
        "schema": SCHEMA,
        "chain": CHAIN,
        "link_kind": LINK_KIND,
        "baseline_promotion": False,
        "personal": False,
        "public_info": True,
        "case_id": case_id,
        "receipt_hash": receipt_hash,
        "prev": prev,
        "seq": seq,
        "recorded_at": recorded_at,
        "temporal_window": window,
        "spatial_region": region,
        "top_scenarios": scenarios,
        "rank_unstable": payload["rank_unstable"],
        "evidence_gaps": gaps,
        "source_refs": refs,
    }
    digest = pattern_hash(core)
    supplied = payload.get("h")
    if supplied not in (None, ""):
        if not isinstance(supplied, str) or supplied != digest:
            _refuse("HASH_FAIL", "fail-closed: supplied pattern-chain h does not match")
    entry = dict(core)
    entry["h"] = digest
    return entry


def _snapshot_cards(cards: list[dict[str, Any]] | None) -> list[tuple[Any, Any, str]]:
    snap = []
    for card in cards or []:
        if not isinstance(card, dict):
            continue
        raw = json.dumps(card, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        snap.append((card.get("id"), card.get("h"), raw))
        if card.get("h"):
            verify_card(card)
    return snap


def _assert_cards_unchanged(cards: list[dict[str, Any]] | None, snap: list[tuple[Any, Any, str]]) -> None:
    now = _snapshot_cards(cards)
    if now != snap:
        _refuse("AZC-CARD-MUTATE", "legacy 4DM-CARD bytes, ids, or hashes must stay unchanged")


def _chain_from(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]:
    if "entries" in payload:
        raw = payload.get("entries")
        if not isinstance(raw, list):
            _refuse("AZC-CHAIN", "entries must be a list of pattern-chain records")
        loaded = []
        for row in raw:
            if not isinstance(row, dict):
                _refuse("AZC-CHAIN", "each pattern-chain record must be an object")
            loaded.append(validate_envelope(row))
        return loaded, True
    return _CHAIN, False


def _expect_link(chain: list[dict[str, Any]], entry: dict[str, Any]) -> None:
    if not chain:
        if entry["seq"] != "0" or entry["prev"] != GENESIS_PREV:
            _refuse("AZC-SEQ", 'genesis seq must be "0" and prev must be 64 zeros')
        return
    tip = chain[-1]
    expected_seq = str(int(tip["seq"]) + 1)
    if entry["prev"] != tip["h"]:
        _refuse("AZC-PREV", "prev does not match the current azconsequence tip hash")
    if entry["seq"] != expected_seq:
        _refuse("AZC-SEQ", f"seq must be {expected_seq} after the current tip")


def verify_pattern_chain(entries: list[dict[str, Any]]) -> dict[str, Any]:
    hashes = []
    prev = GENESIS_PREV
    for index, row in enumerate(entries):
        entry = validate_envelope(row)
        if entry["seq"] != str(index):
            _refuse("AZC-SEQ", "pattern-chain seq is not monotonic from genesis")
        if entry["prev"] != prev:
            _refuse("AZC-PREV", "pattern-chain prev hash is broken")
        hashes.append(entry["h"])
        prev = entry["h"]
    return {
        "ok": True,
        "verified": len(hashes),
        "n": len(hashes),
        "hashes": hashes,
        "tip": hashes[-1] if hashes else GENESIS_PREV,
        "genesis": GENESIS_PREV,
        "rewrite": False,
        "plane": PLANE_C,
        "baseline_promotion": False,
    }


def emit_cross_lattice(
    entry: dict[str, Any],
    *,
    lattice_tip: str | None = None,
) -> dict[str, Any]:
    checked = validate_envelope(entry)
    tip = GENESIS_PREV if lattice_tip in (None, "") else _hex64(lattice_tip, "lattice_tip")
    core = {
        "schema": CROSS_SCHEMA,
        "pattern_schema": SCHEMA,
        "chain": CHAIN,
        "pattern_h": checked["h"],
        "pattern_prev": checked["prev"],
        "pattern_seq": checked["seq"],
        "case_id": checked["case_id"],
        "receipt_hash": checked["receipt_hash"],
        "link_kind": LINK_KIND,
        "baseline_promotion": False,
        "personal": False,
        "public_info": True,
        "plane": PLANE_C,
        "lattice_tip": tip,
    }
    point = dict(core)
    point["h"] = domain_hash(CROSS_DOMAIN, core)
    point["author"] = AUTHOR
    return point


def verify_cross_lattice(
    point: dict[str, Any],
    chain: list[dict[str, Any]] | None = None,
    *,
    require_membership: bool = True,
) -> dict[str, Any]:
    if not isinstance(point, dict):
        _refuse("AZC-CROSS", "cross-lattice point must be an object")
    extra = set(point) - CROSS_ALLOWED
    if extra:
        _refuse("AZC-CROSS", f"cross-lattice point has unsupported keys: {sorted(extra)}")
    required = CROSS_REQUIRED
    missing = [key for key in required if key not in point]
    if missing:
        _refuse("AZC-CROSS", f"cross-lattice point missing {missing}")
    if point.get("schema") != CROSS_SCHEMA:
        _refuse("AZC-CROSS", f"schema must be {CROSS_SCHEMA}")
    if point.get("pattern_schema") != SCHEMA or point.get("chain") != CHAIN:
        _refuse("AZC-CROSS", "cross-lattice point is not an azconsequence bridge")
    if point.get("link_kind") != LINK_KIND:
        _refuse("AZC-LINK-KIND", "link_kind must be scenario_link_only")
    _literal_bool(point, "baseline_promotion", False)
    _literal_bool(point, "personal", False)
    _literal_bool(point, "public_info", True)
    if point.get("plane") != PLANE_C:
        _refuse("AZC-PROMOTE", "cross-lattice point must stay on Plane C")
    core = {key: point[key] for key in required if key != "h"}
    digest = domain_hash(CROSS_DOMAIN, core)
    if point.get("h") != digest:
        _refuse("HASH_FAIL", "fail-closed: cross-lattice hash mismatch")
    if require_membership:
        rows = _CHAIN if chain is None else chain
        wanted = _hex64(point.get("pattern_h"), "pattern_h")
        if not any(isinstance(row, dict) and row.get("h") == wanted for row in rows):
            _refuse("AZC-CROSS", "pattern_h is not a member of the azconsequence chain")
    return {"ok": True, "h": digest, "plane": PLANE_C, "baseline_promotion": False}


def _export_chain(chain: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "format": CHAIN_FORMAT,
        "schema": SCHEMA,
        "chain": CHAIN,
        "plane": PLANE_C,
        "baseline_promotion": False,
        "personal": False,
        "public_info": True,
        "entries": [
            {key: row[key] for key in list(REQUIRED_FIELDS) + ["source_refs", "h"]}
            for row in chain
        ],
        "n": len(chain),
        "tip": chain[-1]["h"] if chain else GENESIS_PREV,
        "author": AUTHOR,
    }


def load_chain_file(path: Path | None = None) -> list[dict[str, Any]]:
    target = path or chain_path()
    if not target.is_file():
        return []
    data = parse_json(target.read_text(encoding="utf-8"), max_bytes=MAX_CHAIN_FILE_BYTES)
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict) and isinstance(data.get("entries"), list):
        entries = data["entries"]
    else:
        _refuse("AZC-JSON", "pattern-chain file is not an entry list")
    loaded = [validate_envelope(row) for row in entries]
    verify_pattern_chain(loaded)
    return loaded


def save_chain_file(chain: list[dict[str, Any]], path: Path | None = None) -> Path:
    target = path or chain_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(_export_chain(chain), indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".azconsequence-", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
        dir_fd = os.open(str(target.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return target


def _flags() -> dict[str, Any]:
    return {
        "standalone": True,
        "runtime_cross_verify": False,
        "public_write_endpoint": False,
        "second_door": False,
        "door": "fraggate",
        "plane": PLANE_C,
        "baseline_promotion": False,
        "promoted_to_plane_a": False,
        "personal": False,
        "public_info": True,
        "legacy_card_rewrite": False,
        "author": AUTHOR,
    }


def ingest_entry(
    payload: dict[str, Any],
    cards: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    snap = _snapshot_cards(cards)
    if "entries" in payload:
        _refuse("AZC-FIELD", "azconsequence_ingest does not accept entries; ingest one envelope onto the stored chain")
    envelope = payload.get("envelope") if isinstance(payload.get("envelope"), dict) else payload
    if payload.get("baseline_promotion") is True or envelope.get("baseline_promotion") is True:
        _refuse("AZC-PROMOTE", "azconsequence scenario links are never promoted to Plane A")
    plane = str(payload.get("plane") or envelope.get("plane") or PLANE_C).upper()
    if plane in {"A", "PLANE A", "PLANE_A"}:
        _refuse("AZC-PROMOTE", "azconsequence scenario links stay on Plane C")
    chain, explicit = _chain_from(payload)
    entry = validate_envelope(envelope)
    _expect_link(chain, entry)
    if any(row["h"] == entry["h"] for row in chain):
        _refuse("AZC-DUP", "this pattern-chain hash is already stored")
    chain.append(entry)
    _assert_cards_unchanged(cards, snap)
    result = {
        "ok": True,
        "op": "azconsequence_ingest",
        "entry": {key: entry[key] for key in list(REQUIRED_FIELDS) + ["source_refs", "h"]},
        "h": entry["h"],
        "prev": entry["prev"],
        "seq": entry["seq"],
        "n": len(chain),
        "entries": _export_chain(chain)["entries"],
        "plane": PLANE_C,
        "source_refs_plane": PLANE_C,
        "note": (
            "AZConsequence scenario link stored on Plane C. "
            "Not Plane A baseline evidence. Legacy 4DM-CARD bytes unchanged."
        ),
        **_flags(),
    }
    if explicit:
        result["explicit_chain"] = True
    return result


def verify_chain_op(payload: dict[str, Any], cards: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    snap = _snapshot_cards(cards)
    chain, _explicit = _chain_from(payload)
    checked = verify_pattern_chain(chain)
    _assert_cards_unchanged(cards, snap)
    return {"ok": True, "op": "azconsequence_verify", **checked, **_flags()}


def export_chain_op(payload: dict[str, Any], cards: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    snap = _snapshot_cards(cards)
    chain, _explicit = _chain_from(payload)
    verify_pattern_chain(chain)
    _assert_cards_unchanged(cards, snap)
    body = _export_chain(chain)
    body.update({"ok": True, "op": "azconsequence_export", **_flags()})
    return body


def import_chain_op(payload: dict[str, Any], cards: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    snap = _snapshot_cards(cards)
    bundle = payload.get("bundle") if payload.get("bundle") is not None else payload
    if isinstance(bundle, str):
        bundle = parse_json(bundle, max_bytes=MAX_CHAIN_FILE_BYTES)
    if isinstance(bundle, dict) and isinstance(bundle.get("entries"), list):
        entries = bundle["entries"]
    elif isinstance(bundle, list):
        entries = bundle
    else:
        _refuse("AZC-JSON", "import needs a pattern-chain bundle")
    loaded = [validate_envelope(row) for row in entries]
    verify_pattern_chain(loaded)
    existing = list(_CHAIN)
    if len(existing) > len(loaded) or any(existing[i]["h"] != loaded[i]["h"] for i in range(len(existing))):
        _refuse(
            "AZC-IMPORT-ROLLBACK",
            "import refused: stored Plane C entries must be an exact prefix of the imported chain",
        )
    _CHAIN.clear()
    _CHAIN.extend(loaded)
    _assert_cards_unchanged(cards, snap)
    body = _export_chain(_CHAIN)
    body.update({"ok": True, "op": "azconsequence_import", **_flags()})
    return body


def status_op(payload: dict[str, Any], cards: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    snap = _snapshot_cards(cards)
    chain, _explicit = _chain_from(payload)
    _assert_cards_unchanged(cards, snap)
    return {
        "ok": True,
        "op": "azconsequence_status",
        "n": len(chain),
        "tip": chain[-1]["h"] if chain else GENESIS_PREV,
        "schema": SCHEMA,
        "hash_domain": PATTERN_DOMAIN,
        "cross_domain": CROSS_DOMAIN,
        **_flags(),
    }


def cross_op(payload: dict[str, Any], cards: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    snap = _snapshot_cards(cards)
    if isinstance(payload.get("point"), dict):
        chain, _explicit = _chain_from(payload)
        checked = verify_cross_lattice(payload["point"], chain)
        _assert_cards_unchanged(cards, snap)
        return {"ok": True, "op": "azconsequence_cross", "verified": True, **checked, **_flags()}
    chain, _explicit = _chain_from(payload)
    entry = payload.get("entry") if isinstance(payload.get("entry"), dict) else None
    if entry is None and payload.get("h"):
        wanted = str(payload["h"])
        entry = next((row for row in chain if row.get("h") == wanted), None)
    if entry is None and chain:
        entry = chain[-1]
    if entry is None:
        _refuse("AZC-CROSS", "cross-lattice emit needs a stored or supplied pattern-chain entry")
    lattice_tip = payload.get("lattice_tip")
    if lattice_tip in (None, "") and cards:
        lattice_tip = cards[-1].get("h")
    point = emit_cross_lattice(entry, lattice_tip=lattice_tip)
    verify_cross_lattice(point, chain)
    _assert_cards_unchanged(cards, snap)
    return {"ok": True, "op": "azconsequence_cross", "point": point, "h": point["h"], **_flags()}


def run_azconsequence(
    op: str,
    payload: dict[str, Any] | None = None,
    cards: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        _refuse("AZC-FIELD", "pattern-chain payload must be an object")
    if op == "azconsequence_ingest":
        return ingest_entry(payload, cards)
    if op == "azconsequence_verify":
        return verify_chain_op(payload, cards)
    if op == "azconsequence_export":
        return export_chain_op(payload, cards)
    if op == "azconsequence_import":
        return import_chain_op(payload, cards)
    if op == "azconsequence_status":
        return status_op(payload, cards)
    if op == "azconsequence_cross":
        return cross_op(payload, cards)
    raise CardError("UNKNOWN_OP", f"unknown op {op}")


def hydrate_stored_chain() -> list[dict[str, Any]]:
    stored = load_chain_file()
    reset_azconsequence_chain()
    _CHAIN.extend(stored)
    return list(_CHAIN)


def durable_run(
    op: str,
    payload: dict[str, Any] | None = None,
    cards: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    write = op in WRITE_OPS
    with chain_file_lock(exclusive=write):
        hydrate_stored_chain()
        result = run_azconsequence(op, payload, cards)
        if write:
            save_chain_file(list(_CHAIN))
            result["chain_file"] = str(chain_path())
        return result
