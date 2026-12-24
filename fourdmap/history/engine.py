"""History Lock engine: stage, admit, refuse, retract, list, verify, checkpoint.

Four append-only rails. Three evidence planes. No auto-promotion to A.
Legacy 4DM-CARD bytes stay on the existing lattice.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any

from ..card import CardError, scan_identity, scan_intent, verify_card
from ..cross_lattice import cite_legacy_card, cite_receipt
from ..jcs import parse_strict
from ..receipt import make_receipt, verify_receipt
from ..scope import GENESIS_PREV, __version__
from .admission import admission_decision, legal_lifecycle, refuse_ssrf
from .checkpoint import sign_manifest, verify_manifest
from .geo import overlapping_boundaries, parse_geo
from .sqlite_store import HistoryStore
from .timespec import parse_timespec

POLICY = "4DM-HISTORY-LOCK-1.0"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class HistoryEngine:
    def __init__(self, store: HistoryStore | None = None, db_path: str | None = None) -> None:
        self.store = store or HistoryStore(db_path)

    def _append(
        self,
        *,
        rail: str,
        kind: str,
        payload: dict[str, Any],
        actor_ref: str = "operator",
        recorded_at: str | None = None,
        parents: list[str] | None = None,
        prev: str | None = None,
        rec_id: str | None = None,
    ) -> dict[str, Any]:
        tips = self.store.tips(rail)
        use_prev = prev or (tips[-1] if tips else GENESIS_PREV)
        seq = self.store.next_seq(rail, use_prev)
        receipt = make_receipt(
            payload=payload,
            rail=rail,
            kind=kind,
            id=rec_id or _id(kind.lower()),
            seq=seq,
            recorded_at=recorded_at or utc_now(),
            actor_ref=actor_ref,
            policy_version=POLICY,
            prev=use_prev,
            parents=parents or [],
        )
        self.store.append_receipt(receipt)
        return receipt

    def stage(self, payload: dict[str, Any]) -> dict[str, Any]:
        scan_identity(payload)
        scan_intent(payload)
        raw = payload.get("raw_bytes")
        if isinstance(raw, str):
            raw_b = raw.encode("utf-8")
        elif isinstance(raw, bytes):
            raw_b = raw
        elif payload.get("text") is not None:
            raw_b = str(payload.get("text")).encode("utf-8")
        else:
            raise CardError("STAGE_REFUSE", "stage needs raw bytes or text")
        if len(raw_b) > 8 * 1024 * 1024:
            raise CardError("STAGE_REFUSE", "source exceeds size cap")
        digest = hashlib.sha256(raw_b).hexdigest()
        expected = payload.get("bytes_hash")
        if expected and expected != digest:
            raise CardError("HASH_FAIL", "fail-closed: raw artifact hash mismatch; no admitted observation")
        refuse_ssrf(payload.get("uri") or payload.get("URI"))
        obj = self.store.put_object(digest, raw_b, payload.get("mime") or "application/octet-stream")
        cid = payload.get("id") or _id("cand")
        manifest = {
            "source_id": payload.get("source_id") or cid,
            "provider_id": payload.get("provider_id") or "local",
            "uri": payload.get("uri") or payload.get("URI"),
            "release": payload.get("release"),
            "acquired_at": payload.get("acquired_at") or utc_now(),
            "bytes_hash": digest,
            "mime": obj["mime"],
            "size": obj["size"],
            "license": payload.get("license"),
            "rights_status": payload.get("rights_status") or payload.get("rights") or "pending",
            "source_class": payload.get("source_class") or "first_hand",
            "lineage_group": payload.get("lineage_group") or digest,
            "parent_source_refs": payload.get("parent_source_refs") or [],
            "access_class": payload.get("access_class") or "public",
            "selector": payload.get("selector"),
            "plane": payload.get("plane") or "A",
            "surface": payload.get("surface"),
            "published_estimate": payload.get("published_estimate"),
            "directness": payload.get("directness", True),
            "lifecycle": payload.get("lifecycle"),
        }
        decision = admission_decision({**manifest, "selector": payload.get("selector")})
        candidate = {
            "id": cid,
            "manifest": manifest,
            "decision": decision,
            "time_spec": parse_timespec(
                payload.get("time_spec")
                or (
                    {"literal": payload.get("literal")}
                    if isinstance(payload.get("literal"), str) and str(payload.get("literal")).isdigit()
                    else None
                )
            ),
            "geo_spec": parse_geo(payload.get("geo_spec") or payload.get("geo")),
            "literal": payload.get("literal") or payload.get("text"),
            "layer_ids": payload.get("layer_ids") or [],
            "epistemic": "OBSERVED" if decision["admit_a"] else ("MODELED" if manifest["source_class"] == "modeled" else "ABSENT"),
        }
        self.store.put_candidate(cid, decision["state"], candidate, create=True)
        receipt = self._append(
            rail="evidence",
            kind="SOURCE",
            payload={"candidate_id": cid, "bytes_hash": digest, "deduped": obj["deduped"], "state": decision["state"]},
            actor_ref=str(payload.get("actor_ref") or "operator"),
            recorded_at=payload.get("recorded_at"),
        )
        return {
            "ok": True,
            "op": "history_source_stage",
            "candidate_id": cid,
            "bytes_hash": digest,
            "deduped": obj["deduped"],
            "state": decision["state"],
            "decision": decision,
            "receipt": receipt,
            "h": receipt["h"],
        }

    def approve_rights(self, payload: dict[str, Any]) -> dict[str, Any]:
        cid = str(payload.get("candidate_id") or payload.get("id") or "")
        cand = self.store.get_candidate(cid)
        if cand.get("state") == "refused":
            raise CardError("ADMIT_REFUSE", "refused candidate cannot receive rights approval")
        if cand.get("state") == "admitted":
            raise CardError("ADMIT_REFUSE", "admitted candidate rights stay frozen")
        manifest = dict(cand["manifest"])
        manifest["rights_status"] = "approved"
        decision = admission_decision({**manifest, "selector": manifest.get("selector") or payload.get("selector")})
        rec = self._append(
            rail="control",
            kind="RIGHTS_APPROVE",
            payload={"candidate_id": cid, "rights_status": "approved", "reviewer": payload.get("reviewer") or "reviewer"},
            actor_ref=str(payload.get("reviewer") or "reviewer"),
        )
        next_state = decision["state"] if decision["state"] != "admitted" else "staged"
        self.store.put_candidate(cid, next_state, {**cand, "manifest": manifest, "decision": decision})
        return {"ok": True, "op": "history_rights_approve", "candidate_id": cid, "rights_status": "approved", "receipt": rec, "h": rec["h"]}

    def admit(self, payload: dict[str, Any]) -> dict[str, Any]:
        cid = str(payload.get("candidate_id") or payload.get("id") or "")
        cand = self.store.get_candidate(cid)
        if cand.get("state") == "refused":
            raise CardError("ADMIT_REFUSE", "refused candidate cannot be admitted")
        if cand.get("state") == "admitted" and cand.get("obs_id"):
            existing = self.store.observation_by_id(str(cand["obs_id"]))
            return {
                "ok": True,
                "op": "history_admit",
                "obs_id": cand["obs_id"],
                "plane": "A",
                "observation": existing,
                "idempotent": True,
                "h": None,
            }
        if payload.get("rights_status") and payload.get("rights_status") != cand["manifest"].get("rights_status"):
            raise CardError("RIGHTS_REFUSE", "admit cannot overwrite rights_status; use history_rights_approve")
        manifest = dict(cand["manifest"])
        if payload.get("selector") and not manifest.get("selector"):
            manifest["selector"] = payload["selector"]
        elif payload.get("selector") and payload.get("selector") != manifest.get("selector"):
            raise CardError("ADMIT_REFUSE", "admit cannot rewrite the staged selector")
        decision = admission_decision(manifest)
        if not decision["admit_a"]:
            rec = self._append(
                rail="control",
                kind="REFUSE",
                payload={"candidate_id": cid, "reasons": decision["reasons"], "state": decision["state"]},
                actor_ref=str(payload.get("reviewer") or payload.get("actor_ref") or "reviewer"),
            )
            self.store.put_candidate(cid, decision["state"], {**cand, "manifest": manifest, "decision": decision})
            return {
                "ok": False,
                "op": "history_admit",
                "refused": True,
                "candidate_id": cid,
                "decision": decision,
                "receipt": rec,
                "h": rec["h"],
                "error_code": "ADMIT_REFUSE",
            }
        obs_id = payload.get("obs_id") or _id("obs")
        observation = {
            "obs_id": obs_id,
            "plane": "A",
            "attestation_refs": [cid],
            "predicate": payload.get("predicate") or "attested",
            "entity_refs": payload.get("entity_refs") or [],
            "time_spec": cand.get("time_spec"),
            "geo_spec": cand.get("geo_spec"),
            "epistemic": "OBSERVED",
            "layer_ids": cand.get("layer_ids") or [],
            "lineage_group": manifest.get("lineage_group"),
            "literal": cand.get("literal"),
            "coverage_status": "admitted",
        }
        self.store.put_observation(obs_id, "A", observation.get("lineage_group"), observation)
        self.store.put_candidate(cid, "admitted", {**cand, "manifest": manifest, "decision": decision, "obs_id": obs_id})
        rec = self._append(
            rail="evidence",
            kind="OBSERVATION",
            payload=observation,
            actor_ref=str(payload.get("reviewer") or "reviewer"),
            recorded_at=payload.get("recorded_at"),
        )
        return {"ok": True, "op": "history_admit", "obs_id": obs_id, "plane": "A", "observation": observation, "receipt": rec, "h": rec["h"], "idempotent": False}

    def refuse(self, payload: dict[str, Any]) -> dict[str, Any]:
        cid = str(payload.get("candidate_id") or payload.get("id") or "")
        cand = self.store.get_candidate(cid)
        self.store.put_candidate(cid, "refused", cand)
        rec = self._append(
            rail="control",
            kind="REFUSE",
            payload={"candidate_id": cid, "reason": payload.get("reason") or "operator refuse"},
            actor_ref=str(payload.get("reviewer") or "reviewer"),
        )
        return {"ok": True, "op": "history_refuse", "candidate_id": cid, "receipt": rec, "h": rec["h"]}

    def event_list(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        rows = self.store.observations()
        query = str(payload.get("query") or "").lower()
        cards = []
        for row in rows:
            blob = str(row).lower()
            if query and query not in blob:
                continue
            geo = row.get("geo_spec") or {}
            cards.append(
                {
                    "obs_id": row.get("obs_id"),
                    "plane": row.get("plane"),
                    "time_spec": row.get("time_spec"),
                    "geo_spec": geo,
                    "placed": geo.get("kind") != "unplaced" and geo.get("lat") is not None,
                    "literal": row.get("literal"),
                    "epistemic": row.get("epistemic"),
                }
            )
        unplaced = [c for c in cards if not c["placed"]]
        return {
            "ok": True,
            "op": "history_event_list",
            "cards": cards,
            "n": len(cards),
            "unplaced": len(unplaced),
            "coverage": {"admitted": len(self.store.observations("A"))},
        }

    def retract(self, payload: dict[str, Any]) -> dict[str, Any]:
        target = str(payload.get("target_hash") or payload.get("h") or "")
        original = self.store.receipt_by_hash(target)
        rec = self._append(
            rail="evidence",
            kind="RETRACTION",
            payload={"target_hash": target, "reason": payload.get("reason") or "retract", "tombstone": True},
            parents=[target],
        )
        inv = self._append(
            rail="control",
            kind="INVALIDATE",
            payload={"change_hash": rec["h"], "target_hash": target},
            parents=[rec["h"], target],
        )
        return {
            "ok": True,
            "op": "history_retract",
            "original": original["h"],
            "receipt": rec,
            "invalidate": inv,
            "h": rec["h"],
            "history_preserved": True,
        }

    def correct(self, payload: dict[str, Any]) -> dict[str, Any]:
        retracted = self.retract(payload)
        replacement = payload.get("replacement")
        admitted = None
        if isinstance(replacement, dict):
            staged = self.stage(replacement)
            if replacement.get("admit"):
                admitted = self.admit({"candidate_id": staged["candidate_id"], "selector": replacement.get("selector")})
        return {"ok": True, "op": "history_correct", "retract": retracted, "replacement": admitted}

    def _verify_rail(self, rail: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
        hashes: list[str] = []
        by_hash: dict[str, dict[str, Any]] = {}
        seqs: list[int] = []
        children: dict[str, list[str]] = {}
        for rec in rows:
            verify_receipt(rec)
            h = str(rec["h"])
            if h in by_hash:
                raise CardError("CHAIN_FAIL", f"duplicate receipt hash on rail {rail}")
            by_hash[h] = rec
            hashes.append(h)
            try:
                seqs.append(int(str(rec.get("seq"))))
            except (TypeError, ValueError) as exc:
                raise CardError("CHAIN_FAIL", f"non-integer seq on rail {rail}") from exc
            children.setdefault(str(rec.get("prev") or ""), []).append(h)
        if rows:
            if sorted(seqs) != list(range(1, len(rows) + 1)):
                raise CardError("CHAIN_FAIL", f"rail {rail} seq is not contiguous from genesis")
            genesis = [rec for rec in rows if rec.get("prev") == GENESIS_PREV]
            if not genesis:
                raise CardError("CHAIN_FAIL", f"rail {rail} missing genesis prev")
            for rec in rows:
                prev = str(rec.get("prev") or "")
                if prev != GENESIS_PREV and prev not in by_hash:
                    raise CardError("CHAIN_FAIL", f"rail {rail} broken prev link")
            reachable: set[str] = set()
            stack = [rec["h"] for rec in genesis]
            while stack:
                node = stack.pop()
                if node in reachable:
                    continue
                reachable.add(node)
                stack.extend(children.get(node, []))
            if reachable != set(by_hash):
                raise CardError("CHAIN_FAIL", f"rail {rail} has unreachable or truncated receipts")
        forks = []
        for prev, kids in children.items():
            if len(kids) > 1:
                forks.append({"rail": rail, "prev": prev, "child_hashes": kids, "kept": True, "winner": None})
        prevs = {str(rec.get("prev") or "") for rec in rows}
        tips = [rec["h"] for rec in rows if rec["h"] not in prevs]
        return {"n": len(rows), "tips": tips, "hashes": hashes, "forks": forks}

    def verify(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        rails = {}
        forks = []
        for rail in ("evidence", "derivation", "control", "legacy"):
            checked = self._verify_rail(rail, self.store.receipts(rail))
            forks.extend(checked.pop("forks"))
            rails[rail] = checked
        return {"ok": True, "op": "history_verify", "rails": rails, "forks": forks, "rewrite": False}

    def checkpoint(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        verified = self.verify()
        manifest = {
            "schema": "4dm.checkpoint.v1",
            "software": __version__,
            "registry": "4DM-LAYER-CONTRACT-2.0",
            "rail_tips": {rail: info["tips"] for rail, info in verified["rails"].items()},
            "rail_counts": {rail: info["n"] for rail, info in verified["rails"].items()},
            "cross_count": len(self.store.cross_points()),
            "cross_tip": (self.store.cross_points()[-1]["h"] if self.store.cross_points() else GENESIS_PREV),
            "branches": verified["forks"],
            "object_manifest_root": payload.get("object_manifest_root"),
            "recorded_at": payload.get("recorded_at") or utc_now(),
        }
        cid = payload.get("id") or _id("ckpt")
        manifest["id"] = cid
        signed = sign_manifest(manifest)
        self.store.put_checkpoint(cid, signed)
        rec = self._append(rail="control", kind="CHECKPOINT", payload={"checkpoint_id": cid, "key_id": signed["key_id"]})
        return {"ok": True, "op": "mesh_checkpoint", "checkpoint": signed, "id": cid, "receipt": rec, "h": rec["h"]}

    def verify_checkpoint(self, payload: dict[str, Any]) -> dict[str, Any]:
        ckpt = payload.get("checkpoint")
        if ckpt is None and payload.get("id"):
            ckpt = self.store.get_checkpoint(str(payload["id"]))
        verified = self.verify()
        current_tips = {rail: info["tips"] for rail, info in verified["rails"].items()}
        current_counts = {rail: info["n"] for rail, info in verified["rails"].items()}
        checked = verify_manifest(
            ckpt,
            None,
            payload.get("expected_tip"),
            current_tips=current_tips,
            current_counts=current_counts,
        )
        stored_hashes = {rec["h"] for rec in self.store.receipts()}
        for tips in (ckpt.get("rail_tips") or {}).values():
            for tip in tips or []:
                if tip not in stored_hashes:
                    raise CardError("CHECKPOINT_FAIL", "checkpoint tip is missing from stored rails")
        points = self.store.cross_points()
        if points:
            from ..cross_lattice import verify_cross_chain

            verify_cross_chain(points)
        ckpt_cross_count = int(ckpt.get("cross_count") or 0)
        if len(points) < ckpt_cross_count:
            raise CardError("CHECKPOINT_FAIL", "checkpoint cross_points count shows truncation or deletion")
        ckpt_cross_tip = ckpt.get("cross_tip")
        stored_cross = {p["h"] for p in points}
        if ckpt_cross_tip and ckpt_cross_tip != GENESIS_PREV and ckpt_cross_tip not in stored_cross:
            raise CardError("CHECKPOINT_FAIL", "checkpoint cross_points tip is missing")
        if len(points) == ckpt_cross_count:
            current_tip = points[-1]["h"] if points else GENESIS_PREV
            if ckpt_cross_tip and ckpt_cross_tip != current_tip:
                raise CardError("CHECKPOINT_FAIL", "checkpoint cross_points tip does not match stored chain")
        return {"ok": True, "op": "mesh_verify", **checked}

    def bridge_legacy(self, card: dict[str, Any], recorded_at: str | None = None) -> dict[str, Any]:
        verify_card(card)
        rec = self._append(
            rail="legacy",
            kind="BRIDGE",
            payload={"card_h": card["h"], "schema": "4DM-CARD", "rewrite": False, "id": card.get("id")},
            recorded_at=recorded_at,
        )
        point = cite_legacy_card(card, recorded_at=recorded_at or rec["recorded_at"], seq=rec["seq"])
        self.store.append_cross(point)
        return {"ok": True, "receipt": rec, "cross": point, "card_h": card["h"], "rewritten": False}

    def derived(self, payload: dict[str, Any], plane: str = "B") -> dict[str, Any]:
        if plane not in {"B", "C"}:
            raise CardError("PLANE_REFUSE", "derived records stay in B or C")
        if payload.get("promote_to_a"):
            raise CardError("PLANE_REFUSE", "no automatic promotion to plane A")
        obs_id = payload.get("obs_id") or _id("der")
        body = {**payload, "obs_id": obs_id, "plane": plane, "auto_promotion": False}
        self.store.put_observation(obs_id, plane, payload.get("lineage_group"), body)
        rec = self._append(rail="derivation", kind="RESULT", payload=body)
        return {"ok": True, "obs_id": obs_id, "plane": plane, "receipt": rec, "h": rec["h"]}

    def export_bundle(self) -> dict[str, Any]:
        return {
            "ok": True,
            "op": "mesh_export",
            "format": "4DM-HISTORY-JSON",
            "receipts": self.store.receipts(),
            "observations": self.store.observations(),
            "candidates": self.store.list_candidates(),
            "cross_points": self.store.cross_points(),
            "legacy_card_mutated": False,
        }

    def import_bundle(self, bundle: dict[str, Any]) -> dict[str, Any]:
        incoming = list(bundle.get("receipts") or [])
        existing = {rec["h"]: rec for rec in self.store.receipts()}
        combined = dict(existing)
        for rec in incoming:
            verify_receipt(rec)
            combined[rec["h"]] = rec
        by_rail: dict[str, list[dict[str, Any]]] = {rail: [] for rail in ("evidence", "derivation", "control", "legacy")}
        for rec in combined.values():
            by_rail.setdefault(str(rec.get("rail")), []).append(rec)
        for rail, rows in by_rail.items():
            self._verify_rail(rail, rows)
        imported = 0
        for rec in incoming:
            if rec["h"] not in existing:
                self.store.append_receipt(rec)
                imported += 1
        self.verify()
        return {"ok": True, "op": "mesh_import", "imported": imported}

    def scripture_attestation(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Literal attestation may be admitted; event time stays unknown; no invented map point."""
        staged = self.stage(
            {
                **payload,
                "source_class": "manuscript",
                "rights_status": payload.get("rights_status") or "approved",
                "selector": payload.get("selector") or "verse",
                "time_spec": payload.get("time_spec") or {"unknown": True, "literal": None},
                "geo": {"kind": "unplaced", "place_words": payload.get("place_words"), "reason": "event place unresolved"},
            }
        )
        admitted = self.admit({"candidate_id": staged["candidate_id"], "selector": payload.get("selector") or "verse"})
        return {
            "ok": True,
            "attestation": admitted,
            "event_time_unknown": True,
            "map_point": None,
            "literal": payload.get("text") or payload.get("literal"),
        }

    def law_record(self, payload: dict[str, Any]) -> dict[str, Any]:
        life = legal_lifecycle(payload)
        return {"ok": True, **life}

    def modeled_demographic(self, payload: dict[str, Any]) -> dict[str, Any]:
        staged = self.stage({**payload, "source_class": "modeled", "published_estimate": True, "plane": "B"})
        derived = self.derived({"from": staged["candidate_id"], "value": payload.get("value"), "epistemic": "MODELED"}, plane="B")
        return {"ok": True, "plane": "B", "admitted_as_A": False, "stage": staged, "derived": derived}

    def fork_receipt(self, payload: dict[str, Any]) -> dict[str, Any]:
        prev = str(payload.get("prev") or "")
        a = self._append(rail=str(payload.get("rail") or "evidence"), kind="FORK", payload={"branch": "a", **payload}, prev=prev)
        b = self._append(rail=str(payload.get("rail") or "evidence"), kind="FORK", payload={"branch": "b", **payload}, prev=prev)
        return {"ok": True, "forks_kept": True, "winner": None, "children": [a, b]}
