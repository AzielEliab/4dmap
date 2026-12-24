"""4DM-CROSS-LATTICE-V1: additive cross-hash-chain lattice points.

Keeps standalone 4dmap and aziel-runtime cryptographically linked without
mutating legacy 4DM-CARD hashes or AZRT-DUAL-LATTICE-1.0 hashes.

h = hex(SHA256(UTF8("4DM-CROSS-LATTICE-V1") || 0x00 || JCS(core)))

Remote writes stay disabled unless explicitly authorized and confirmed.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

from .card import CardError, scan_identity, verify_card
from .jcs import jcs_bytes, parse_strict
from .receipt import verify_receipt
from .rfc3339 import validate_recorded_at
from .scope import GENESIS_PREV

CROSS_SCHEMA = "4dm.cross_lattice.v1"
CROSS_DOMAIN = b"4DM-CROSS-LATTICE-V1"
SURFACES = ("standalone", "worker", "runtime")
CHAINS = ("4dm-card-legacy", "4dm-receipt-v1", "azrt-dual-lattice-1.0")
CORE_FIELDS = (
    "card_h",
    "document_hash",
    "prev_cross",
    "receipt_h",
    "recorded_at",
    "runtime_primary",
    "runtime_secondary",
    "schema",
    "source_chain",
    "source_seq",
    "source_surface",
)

# Deterministic fixture used for Python/JS parity. Not a live runtime hash.
GOLDEN_CORE = {
    "card_h": None,
    "document_hash": None,
    "prev_cross": GENESIS_PREV,
    "receipt_h": "8046c30595941e10c93f398273e6b82876a5106629e30215caaa3c3117d7befb",
    "recorded_at": "2026-12-23T00:00:00Z",
    "runtime_primary": None,
    "runtime_secondary": None,
    "schema": CROSS_SCHEMA,
    "source_chain": "4dm-receipt-v1",
    "source_seq": "1",
    "source_surface": "standalone",
}
GOLDEN_CROSS_H = "eef40e17e4effd2dcc10e73f0b5c0d48367ce71d5df841079cec1414aa27d3bc"


def _hex_or_null(value: Any, name: str) -> str | None:
    if value in (None, ""):
        return None
    text = str(value).strip().lower()
    if len(text) != 64 or any(ch not in "0123456789abcdef" for ch in text):
        raise CardError("CROSS_REFUSE", f"{name} must be 64 lowercase hex or null")
    return text


def cross_core(fields: dict[str, Any]) -> dict[str, Any]:
    surface = str(fields.get("source_surface") or "")
    chain = str(fields.get("source_chain") or "")
    if surface not in SURFACES:
        raise CardError("CROSS_REFUSE", f"source_surface must be one of {SURFACES}")
    if chain not in CHAINS:
        raise CardError("CROSS_REFUSE", f"source_chain must be one of {CHAINS}")
    seq = str(fields.get("source_seq") or "")
    if not seq.isdigit() or int(seq) < 1:
        raise CardError("CROSS_REFUSE", "source_seq must be a string integer >= 1")
    recorded = validate_recorded_at(fields.get("recorded_at"), code="CROSS_REFUSE")
    schema = str(fields.get("schema") or CROSS_SCHEMA)
    if schema != CROSS_SCHEMA:
        raise CardError("CROSS_REFUSE", "schema must be 4dm.cross_lattice.v1")
    core = {
        "card_h": _hex_or_null(fields.get("card_h"), "card_h"),
        "document_hash": _hex_or_null(fields.get("document_hash"), "document_hash"),
        "prev_cross": _hex_or_null(fields.get("prev_cross") or GENESIS_PREV, "prev_cross") or GENESIS_PREV,
        "receipt_h": _hex_or_null(fields.get("receipt_h"), "receipt_h"),
        "recorded_at": recorded,
        "runtime_primary": _hex_or_null(fields.get("runtime_primary"), "runtime_primary"),
        "runtime_secondary": _hex_or_null(fields.get("runtime_secondary"), "runtime_secondary"),
        "schema": schema,
        "source_chain": chain,
        "source_seq": str(int(seq)),
        "source_surface": surface,
    }
    if chain == "4dm-card-legacy" and not core["card_h"]:
        raise CardError("CROSS_REFUSE", "legacy card bridge requires card_h")
    if chain == "4dm-receipt-v1" and not core["receipt_h"]:
        raise CardError("CROSS_REFUSE", "receipt bridge requires receipt_h")
    if chain == "azrt-dual-lattice-1.0" and not (core["runtime_primary"] and core["runtime_secondary"]):
        raise CardError("CROSS_REFUSE", "runtime bridge requires runtime_primary and runtime_secondary")
    scan_identity(core)
    return core


def cross_digest(core: dict[str, Any]) -> str:
    body = cross_core(core)
    material = CROSS_DOMAIN + b"\x00" + jcs_bytes(body)
    return __import__("hashlib").sha256(material).hexdigest()


def make_cross_point(fields: dict[str, Any]) -> dict[str, Any]:
    core = cross_core(fields)
    digest = cross_digest(core)
    return {**core, "h": digest}


ALLOWED_POINT_KEYS = frozenset({*CORE_FIELDS, "h"})


def verify_cross_point(point: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(point, dict):
        raise CardError("HASH_FAIL", "fail-closed: cross-lattice point is not an object")
    extra = sorted(set(point) - ALLOWED_POINT_KEYS)
    if extra:
        raise CardError("CROSS_REFUSE", f"extra unhashed fields refused: {extra}")
    expected = cross_digest(point)
    got = str(point.get("h") or "")
    if not got:
        raise CardError("HASH_FAIL", "fail-closed: cross-lattice hash missing")
    if got != expected:
        raise CardError("HASH_FAIL", "fail-closed: cross-lattice hash mismatch")
    return {"ok": True, "h": expected, "schema": CROSS_SCHEMA}


def golden_cross_point() -> dict[str, Any]:
    point = make_cross_point(GOLDEN_CORE)
    if point["h"] != GOLDEN_CROSS_H:
        raise CardError("HASH_FAIL", "golden 4DM-CROSS-LATTICE-V1 vector drifted")
    return point


def append_cross_point(
    chain: list[dict[str, Any]],
    fields: dict[str, Any],
) -> dict[str, Any]:
    prev = GENESIS_PREV
    seq = 1
    if chain:
        last = chain[-1]
        verify_cross_point(last)
        prev = str(last["h"])
        seq = int(str(last.get("source_seq") or "0")) + 1
        # source_seq on the new point is the cross-lattice sequence, not the source chain seq,
        # unless the caller supplies source_seq explicitly.
    payload = dict(fields)
    payload.setdefault("schema", CROSS_SCHEMA)
    payload.setdefault("prev_cross", prev)
    payload.setdefault("source_seq", str(seq if not chain else int(str(chain[-1].get("source_seq") or "0")) + 1))
    if chain:
        payload["prev_cross"] = prev
    point = make_cross_point(payload)
    if chain and point["prev_cross"] != chain[-1]["h"]:
        raise CardError("CROSS_REFUSE", "prev_cross must cite the current tip")
    return point


def verify_cross_chain(points: list[dict[str, Any]], *, stored: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if stored:
        verify_cross_chain(stored)
        if len(points) < len(stored):
            raise CardError("CROSS_REFUSE", "import would truncate or roll back the stored cross-lattice chain")
        for i, prior in enumerate(stored):
            if points[i].get("h") != prior.get("h"):
                raise CardError("CROSS_REFUSE", "import is not an exact prefix match of the stored chain")
    hashes: list[str] = []
    seen: set[str] = set()
    prev = GENESIS_PREV
    last_seq = 0
    for i, point in enumerate(points):
        checked = verify_cross_point(point)
        h = checked["h"]
        if h in seen:
            raise CardError("CROSS_REFUSE", "duplicate cross-lattice hash")
        seen.add(h)
        parent = str(point.get("prev_cross") or "")
        if i == 0:
            if parent != GENESIS_PREV:
                raise CardError("CROSS_REFUSE", "full chain must start at genesis prev_cross")
        elif parent != prev:
            raise CardError("CROSS_REFUSE", "prev_cross does not cite the previous point hash")
        seq = int(str(point.get("source_seq") or "0"))
        if seq <= last_seq:
            raise CardError("CROSS_REFUSE", "source_seq must be strictly monotonic")
        last_seq = seq
        hashes.append(h)
        prev = h
    return {
        "ok": True,
        "n": len(points),
        "hashes": hashes,
        "tip": hashes[-1] if hashes else GENESIS_PREV,
        "forks": [],
        "rewrite": False,
    }


def export_bundle(points: list[dict[str, Any]], fmt: str = "json") -> dict[str, Any] | str:
    for point in points:
        verify_cross_point(point)
    bundle = {
        "format": "4DM-CROSS-LATTICE-JSONL" if fmt == "jsonl" else "4DM-CROSS-LATTICE-JSON",
        "schema": CROSS_SCHEMA,
        "domain": "4DM-CROSS-LATTICE-V1",
        "n": len(points),
        "points": points,
        "legacy_card_mutated": False,
        "runtime_dual_lattice_mutated": False,
    }
    if fmt == "jsonl":
        lines = [json.dumps({"format": bundle["format"], "schema": CROSS_SCHEMA}, separators=(",", ":"))]
        lines.extend(json.dumps(p, separators=(",", ":"), ensure_ascii=False) for p in points)
        return "\n".join(lines) + "\n"
    return bundle


def import_bundle(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, (bytes, str)):
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        stripped = text.strip()
        if stripped.startswith("{") and "\n" in stripped and '"points"' not in stripped.split("\n", 1)[0]:
            points = []
            for i, line in enumerate(stripped.splitlines()):
                if not line.strip():
                    continue
                obj = parse_strict(line)
                if i == 0 and obj.get("format") and "h" not in obj:
                    continue
                verify_cross_point(obj)
                points.append(obj)
            verify_cross_chain(points)
            return points
        raw = parse_strict(stripped)
    if isinstance(raw, list):
        points = raw
    elif isinstance(raw, dict) and isinstance(raw.get("points"), list):
        points = raw["points"]
    elif isinstance(raw, dict) and raw.get("h"):
        points = [raw]
    else:
        raise CardError("IMPORT_REFUSE", "cross-lattice import expects JSON or JSONL points")
    verify_cross_chain(points)
    return list(points)


def cite_legacy_card(card: dict[str, Any], *, recorded_at: str, seq: str, prev_cross: str | None = None) -> dict[str, Any]:
    """Bridge a legacy 4DM-CARD by citing its existing hash. Does not rehash the card."""
    verify_card(card)
    return make_cross_point(
        {
            "schema": CROSS_SCHEMA,
            "source_surface": "standalone",
            "source_chain": "4dm-card-legacy",
            "source_seq": seq,
            "card_h": card["h"],
            "receipt_h": None,
            "document_hash": None,
            "runtime_primary": None,
            "runtime_secondary": None,
            "prev_cross": prev_cross or GENESIS_PREV,
            "recorded_at": recorded_at,
        }
    )


def cite_receipt(receipt: dict[str, Any], *, recorded_at: str, seq: str, surface: str = "standalone", prev_cross: str | None = None) -> dict[str, Any]:
    verify_receipt(receipt)
    return make_cross_point(
        {
            "schema": CROSS_SCHEMA,
            "source_surface": surface,
            "source_chain": "4dm-receipt-v1",
            "source_seq": seq,
            "card_h": None,
            "receipt_h": receipt["h"],
            "document_hash": receipt.get("payload_hash"),
            "runtime_primary": None,
            "runtime_secondary": None,
            "prev_cross": prev_cross or GENESIS_PREV,
            "recorded_at": recorded_at,
        }
    )


def cite_runtime(
    *,
    runtime_primary: str,
    runtime_secondary: str,
    recorded_at: str,
    seq: str,
    document_hash: str | None = None,
    prev_cross: str | None = None,
    surface: str = "runtime",
) -> dict[str, Any]:
    """Cite AZRT-DUAL-LATTICE-1.0 hashes. Does not recompute or rewrite them."""
    return make_cross_point(
        {
            "schema": CROSS_SCHEMA,
            "source_surface": surface,
            "source_chain": "azrt-dual-lattice-1.0",
            "source_seq": seq,
            "card_h": None,
            "receipt_h": None,
            "document_hash": document_hash,
            "runtime_primary": runtime_primary,
            "runtime_secondary": runtime_secondary,
            "prev_cross": prev_cross or GENESIS_PREV,
            "recorded_at": recorded_at,
        }
    )


def fraggate_sync_preview(
    points: list[dict[str, Any]],
    *,
    authorized: bool = False,
    confirm: bool = False,
    dry_run: bool = True,
    endpoint: str = "https://aziel-runtime.vibelock.workers.dev/v1/fraggate/call",
) -> dict[str, Any]:
    """Opt-in FragGate sync helper. Remote writes stay off unless authorized and confirmed."""
    for point in points:
        verify_cross_point(point)
    parsed = urlparse(endpoint)
    if parsed.scheme != "https" or parsed.hostname not in {
        "aziel-runtime.vibelock.workers.dev",
        "4dmap-download-tracker.vibelock.workers.dev",
    }:
        raise CardError("SYNC_REFUSE", "FragGate sync endpoint is not on the allowlist")
    remote_write = bool(authorized and confirm and not dry_run)
    return {
        "ok": True,
        "op": "cross_lattice_sync",
        "n": len(points),
        "endpoint": endpoint,
        "dry_run": not remote_write,
        "remote_write": remote_write,
        "remote_writes_default": False,
        "authorized": bool(authorized),
        "confirm": bool(confirm),
        "hashes": [p["h"] for p in points],
        "note": (
            "Remote writes are disabled by default. Pass authorized=true, confirm=true, "
            "and dry_run=false to request a write. FragGate opt-in sync is preview-only "
            "by default. This helper never mutates legacy 4DM-CARD hashes or "
            "AZRT-DUAL-LATTICE-1.0 hashes."
        ),
    }
