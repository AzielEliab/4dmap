"""Signed checkpoints. Hash linkage alone cannot detect total-chain replacement.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from pathlib import Path
from typing import Any

from ..card import CardError
from ..jcs import jcs_bytes
from ..receipt import sha256_hex

ENV_KEY = "FOURDMAP_CHECKPOINT_KEY"
ALG = "HMAC-SHA256"


def _key_path() -> Path:
    return Path.home() / ".4dmap" / "checkpoint.key"


def configured_key() -> bytes:
    env = os.environ.get(ENV_KEY)
    if env:
        return env.encode("utf-8")
    path = _key_path()
    if path.is_file():
        return path.read_text(encoding="utf-8").strip().encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    generated = hashlib.sha256(os.urandom(32)).hexdigest()
    path.write_text(generated + "\n", encoding="utf-8")
    os.chmod(path, 0o600)
    return generated.encode("utf-8")


def _key_bytes(key: str | bytes | None = None) -> bytes:
    if key is None:
        return configured_key()
    if isinstance(key, str):
        return key.encode("utf-8")
    return key


def key_id(key: str | bytes | None = None) -> str:
    return sha256_hex(_key_bytes(key))[:16]


def sign_manifest(manifest: dict[str, Any], key: str | bytes | None = None) -> dict[str, Any]:
    body = dict(manifest)
    body.pop("signature", None)
    kid = key_id(key)
    body["alg"] = ALG
    body["key_id"] = kid
    mac = hmac.new(_key_bytes(key), jcs_bytes(body), hashlib.sha256).hexdigest()
    return {**body, "signature": mac}


def verify_manifest(
    checkpoint: dict[str, Any],
    key: str | bytes | None = None,
    expected_tip: str | None = None,
    *,
    current_tips: dict[str, Any] | None = None,
    current_counts: dict[str, int] | None = None,
) -> dict[str, Any]:
    if not isinstance(checkpoint, dict):
        raise CardError("CHECKPOINT_FAIL", "checkpoint is not an object")
    trusted = configured_key() if key is None else _key_bytes(key)
    body = {k: v for k, v in checkpoint.items() if k != "signature"}
    if body.get("alg") != ALG:
        raise CardError("CHECKPOINT_FAIL", "checkpoint alg missing or unsupported")
    expected = hmac.new(trusted, jcs_bytes(body), hashlib.sha256).hexdigest()
    got = str(checkpoint.get("signature") or "")
    if not hmac.compare_digest(expected, got):
        raise CardError("CHECKPOINT_FAIL", "checkpoint signature mismatch; fail closed, no auto-repair")
    if checkpoint.get("key_id") != key_id(trusted):
        raise CardError("CHECKPOINT_FAIL", "checkpoint key id is not the trusted key")
    if expected_tip:
        tips = checkpoint.get("rail_tips") or {}
        flat = []
        if isinstance(tips, dict):
            for value in tips.values():
                if isinstance(value, list):
                    flat.extend(value)
                else:
                    flat.append(value)
        if expected_tip not in flat and expected_tip != checkpoint.get("tip"):
            raise CardError("CHECKPOINT_FAIL", "anchored tip mismatch")
    if current_counts is not None:
        ckpt_counts = checkpoint.get("rail_counts") or {}
        for rail, count in ckpt_counts.items():
            if int(current_counts.get(rail, 0)) < int(count):
                raise CardError("CHECKPOINT_FAIL", "checkpoint rail counts show truncation or deletion")
        if current_tips is not None and all(int(current_counts.get(rail, 0)) == int(ckpt_counts.get(rail, 0)) for rail in ckpt_counts):
            if (checkpoint.get("rail_tips") or {}) != current_tips:
                raise CardError("CHECKPOINT_FAIL", "checkpoint rail tips do not match stored rails")
    if current_tips is not None and current_counts is None:
        if (checkpoint.get("rail_tips") or {}) != current_tips:
            raise CardError("CHECKPOINT_FAIL", "checkpoint rail tips do not match stored rails")
    return {"ok": True, "key_id": checkpoint.get("key_id"), "auto_repair": False}
