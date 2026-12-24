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


def _key_bytes(key: str | bytes | None = None) -> bytes:
    if key is None:
        env = os.environ.get(ENV_KEY)
        if env:
            key = env
        else:
            path = Path.home() / ".4dmap" / "checkpoint.key"
            if path.is_file():
                key = path.read_text(encoding="utf-8").strip()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                generated = hashlib.sha256(os.urandom(32)).hexdigest()
                path.write_text(generated + "\n", encoding="utf-8")
                key = generated
    if isinstance(key, str):
        return key.encode("utf-8")
    return key


def key_id(key: str | bytes | None = None) -> str:
    return sha256_hex(_key_bytes(key))[:16]


def sign_manifest(manifest: dict[str, Any], key: str | bytes | None = None) -> dict[str, Any]:
    body = dict(manifest)
    body.pop("signature", None)
    mac = hmac.new(_key_bytes(key), jcs_bytes(body), hashlib.sha256).hexdigest()
    return {**body, "signature": mac, "key_id": key_id(key), "alg": "HMAC-SHA256"}


def verify_manifest(checkpoint: dict[str, Any], key: str | bytes | None = None, expected_tip: str | None = None) -> dict[str, Any]:
    if not isinstance(checkpoint, dict):
        raise CardError("CHECKPOINT_FAIL", "checkpoint is not an object")
    body = {k: v for k, v in checkpoint.items() if k not in {"signature", "key_id", "alg"}}
    expected = hmac.new(_key_bytes(key), jcs_bytes(body), hashlib.sha256).hexdigest()
    got = str(checkpoint.get("signature") or "")
    if not hmac.compare_digest(expected, got):
        raise CardError("CHECKPOINT_FAIL", "checkpoint signature mismatch; fail closed, no auto-repair")
    if checkpoint.get("key_id") and checkpoint.get("key_id") != key_id(key):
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
    return {"ok": True, "key_id": checkpoint.get("key_id"), "auto_repair": False}
