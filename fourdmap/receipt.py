"""4DM-RECEIPT-V1: domain-separated JCS SHA-256 receipts.

h = hex(SHA256(UTF8("4DM-RECEIPT-V1") || 0x00 || JCS(core)))

Legacy 4DM-CARD hashes are never rewritten.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import hashlib
from typing import Any

from .card import CardError, scan_identity, scan_intent
from .jcs import jcs_bytes, parse_strict
from .rfc3339 import validate_recorded_at
from .scope import GENESIS_PREV

RECEIPT_SCHEMA = "4dm.receipt.v1"
RECEIPT_DOMAIN = b"4DM-RECEIPT-V1"
RAILS = ("evidence", "derivation", "control", "legacy")
CORE_FIELDS = (
    "actor_ref",
    "id",
    "kind",
    "parents",
    "payload_hash",
    "policy_version",
    "prev",
    "rail",
    "recorded_at",
    "schema",
    "seq",
)

GOLDEN_PAYLOAD = {"event": "SYNTHETIC", "unit": "count", "value": "42"}
GOLDEN_PAYLOAD_HASH = "c31b7f289ccd67c4831f9dd01fe7389a6e52fe755512cdd36fb8832858346d6f"
GOLDEN_CORE = {
    "actor_ref": "fixture",
    "id": "fixture-1",
    "kind": "fixture",
    "parents": [],
    "payload_hash": GOLDEN_PAYLOAD_HASH,
    "policy_version": "1",
    "prev": GENESIS_PREV,
    "rail": "evidence",
    "recorded_at": "2026-12-23T00:00:00Z",
    "schema": RECEIPT_SCHEMA,
    "seq": "1",
}
GOLDEN_RECEIPT_H = "8046c30595941e10c93f398273e6b82876a5106629e30215caaa3c3117d7befb"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def payload_hash(payload: Any) -> str:
    return sha256_hex(jcs_bytes(payload))


def _hex64(value: Any, name: str) -> str:
    text = str(value or "").strip().lower()
    if len(text) != 64 or any(ch not in "0123456789abcdef" for ch in text):
        raise CardError("RECEIPT_REFUSE", f"{name} must be 64 lowercase hex characters")
    return text


def _parents(raw: Any) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise CardError("RECEIPT_REFUSE", "parents must be a list of hashes")
    out = sorted({_hex64(item, "parent") for item in raw})
    return out


def receipt_core(fields: dict[str, Any]) -> dict[str, Any]:
    rail = str(fields.get("rail") or "")
    if rail not in RAILS:
        raise CardError("RECEIPT_REFUSE", f"rail must be one of {RAILS}")
    seq = str(fields.get("seq") or "")
    if not seq.isdigit() or seq.startswith("0") and seq != "0":
        if not (seq.isdigit() and int(seq) >= 1):
            raise CardError("RECEIPT_REFUSE", "seq must be a string integer >= 1")
    recorded = validate_recorded_at(fields.get("recorded_at"), code="RECEIPT_REFUSE")
    core = {
        "actor_ref": str(fields.get("actor_ref") or ""),
        "id": str(fields.get("id") or ""),
        "kind": str(fields.get("kind") or ""),
        "parents": _parents(fields.get("parents")),
        "payload_hash": _hex64(fields.get("payload_hash"), "payload_hash"),
        "policy_version": str(fields.get("policy_version") or ""),
        "prev": _hex64(fields.get("prev") or GENESIS_PREV, "prev"),
        "rail": rail,
        "recorded_at": recorded,
        "schema": str(fields.get("schema") or RECEIPT_SCHEMA),
        "seq": str(int(seq)),
    }
    if core["schema"] != RECEIPT_SCHEMA:
        raise CardError("RECEIPT_REFUSE", "schema must be 4dm.receipt.v1")
    if not core["id"] or not core["kind"] or not core["actor_ref"] or not core["policy_version"]:
        raise CardError("RECEIPT_REFUSE", "receipt core is missing a required field")
    scan_identity(core)
    scan_intent(core)
    return core


def receipt_digest(core: dict[str, Any]) -> str:
    body = receipt_core(core)
    material = RECEIPT_DOMAIN + b"\x00" + jcs_bytes(body)
    return sha256_hex(material)


def make_receipt(
    *,
    payload: Any,
    rail: str,
    kind: str,
    id: str,
    seq: str | int,
    recorded_at: str,
    actor_ref: str = "operator",
    policy_version: str = "1",
    prev: str | None = None,
    parents: list[str] | None = None,
) -> dict[str, Any]:
    if isinstance(payload, (str, bytes)):
        payload = parse_strict(payload)
    scan_identity(payload)
    scan_intent(payload)
    ph = payload_hash(payload)
    core = receipt_core(
        {
            "schema": RECEIPT_SCHEMA,
            "rail": rail,
            "kind": kind,
            "id": id,
            "prev": prev or GENESIS_PREV,
            "parents": parents or [],
            "seq": str(seq),
            "recorded_at": recorded_at,
            "payload_hash": ph,
            "actor_ref": actor_ref,
            "policy_version": policy_version,
        }
    )
    digest = receipt_digest(core)
    return {**core, "h": digest, "payload": payload}


def verify_receipt(receipt: dict[str, Any], payload: Any | None = None) -> dict[str, Any]:
    if not isinstance(receipt, dict):
        raise CardError("HASH_FAIL", "fail-closed: receipt is not an object")
    body = payload if payload is not None else receipt.get("payload")
    if body is None:
        raise CardError("HASH_FAIL", "fail-closed: receipt payload missing")
    if isinstance(body, (str, bytes)):
        body = parse_strict(body)
    expected_payload = payload_hash(body)
    if str(receipt.get("payload_hash") or "") != expected_payload:
        raise CardError("HASH_FAIL", "fail-closed: payload hash mismatch")
    expected = receipt_digest(receipt)
    got = str(receipt.get("h") or "")
    if not got:
        raise CardError("HASH_FAIL", "fail-closed: receipt hash missing")
    if got != expected:
        raise CardError("HASH_FAIL", "fail-closed: receipt hash mismatch")
    return {"ok": True, "h": expected, "payload_hash": expected_payload, "rail": receipt.get("rail")}


def golden_receipt() -> dict[str, Any]:
    rec = make_receipt(
        payload=GOLDEN_PAYLOAD,
        rail="evidence",
        kind="fixture",
        id="fixture-1",
        seq="1",
        recorded_at="2026-12-23T00:00:00Z",
        actor_ref="fixture",
        policy_version="1",
        prev=GENESIS_PREV,
        parents=[],
    )
    if rec["payload_hash"] != GOLDEN_PAYLOAD_HASH or rec["h"] != GOLDEN_RECEIPT_H:
        raise CardError("HASH_FAIL", "golden 4DM-RECEIPT-V1 vector drifted")
    return rec
