"""History Lock, Pattern Mesh, audit, and cross-lattice ops.

Hosted / remote writes stay disabled unless authorized and confirmed.
Standalone local CLI/UI may append to SQLite.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import os
from typing import Any

from .audit.engines import HA_IDS, run_engine
from .card import CardError
from .cross_lattice import (
    append_cross_point,
    export_bundle,
    fraggate_sync_preview,
    golden_cross_point,
    import_bundle,
    verify_cross_chain,
    verify_cross_point,
)
from .history.engine import HistoryEngine
from .history.sqlite_store import HistoryStore
from .pattern_mesh.jobs import dag_view, inspect, job_status, register, run
from .pattern_mesh.registry import layer_list, layer_status
from .receipt import golden_receipt, verify_receipt

WRITE_OPS = frozenset(
    {
        "history_source_stage",
        "history_admit",
        "history_rights_approve",
        "history_refuse",
        "history_retract",
        "history_correct",
        "mesh_pattern_register",
        "mesh_pattern_run",
        "mesh_checkpoint",
        "mesh_import",
        "cross_lattice_append",
        "cross_lattice_import",
        "cross_lattice_sync",
        "audit_run",
    }
)

READ_OPS = frozenset(
    {
        "history_event_list",
        "history_verify",
        "mesh_layer_list",
        "mesh_layer_status",
        "mesh_pattern_inspect",
        "mesh_job_status",
        "mesh_verify",
        "mesh_export",
        "receipt_verify",
        "receipt_golden",
        "cross_lattice_verify",
        "cross_lattice_export",
        "cross_lattice_golden",
        "audit_engine",
    }
)

EXT_OPS = WRITE_OPS | READ_OPS

_ENGINE: HistoryEngine | None = None


def history_engine() -> HistoryEngine:
    global _ENGINE
    path = os.environ.get("FOURDMAP_HISTORY_DB")
    if _ENGINE is None or (path and str(_ENGINE.store.path) != path):
        _ENGINE = HistoryEngine(HistoryStore(path) if path else None)
    return _ENGINE


def reset_engine() -> None:
    global _ENGINE
    if _ENGINE is not None:
        try:
            _ENGINE.store.close()
        except Exception:
            pass
    _ENGINE = None


def _hosted() -> bool:
    return os.environ.get("FOURDMAP_HOSTED") == "1"


def _guard_write(op: str, payload: dict[str, Any]) -> None:
    if op not in WRITE_OPS:
        return
    remote = bool(payload.get("remote") or _hosted() or payload.get("surface") == "worker")
    if not remote:
        return
    authorized = bool(payload.get("authorized") or payload.get("authorization"))
    confirm = bool(payload.get("confirm"))
    if not (authorized and confirm):
        raise CardError(
            "REMOTE_WRITE_OFF",
            "hosted/remote writes are disabled unless authorized=true and confirm=true",
        )


def dispatch_ext(op: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    _guard_write(op, payload)
    eng = history_engine()
    if op == "history_source_stage":
        return eng.stage(payload)
    if op == "history_admit":
        return eng.admit(payload)
    if op == "history_rights_approve":
        return eng.approve_rights(payload)
    if op == "history_refuse":
        return eng.refuse(payload)
    if op == "history_event_list":
        return eng.event_list(payload)
    if op == "history_retract":
        return eng.retract(payload)
    if op == "history_correct":
        return eng.correct(payload)
    if op == "history_verify":
        return eng.verify(payload)
    if op == "mesh_layer_list":
        return layer_list(payload)
    if op == "mesh_layer_status":
        return layer_status(payload)
    if op == "mesh_pattern_register":
        return register(payload)
    if op == "mesh_pattern_run":
        return run(payload)
    if op == "mesh_job_status":
        return job_status(payload)
    if op == "mesh_pattern_inspect":
        return inspect(payload)
    if op == "mesh_checkpoint":
        return eng.checkpoint(payload)
    if op == "mesh_verify":
        return eng.verify_checkpoint(payload)
    if op == "mesh_export":
        return eng.export_bundle()
    if op == "mesh_import":
        return eng.import_bundle(payload.get("bundle") or payload)
    if op == "receipt_verify":
        rec = payload.get("receipt") or payload
        return {"ok": True, "op": "receipt_verify", **verify_receipt(rec, payload.get("payload"))}
    if op == "receipt_golden":
        rec = golden_receipt()
        return {"ok": True, "op": "receipt_golden", "payload_hash": rec["payload_hash"], "h": rec["h"], "receipt": rec}
    if op == "cross_lattice_append":
        chain = list(payload.get("chain") or eng.store.cross_points())
        point = append_cross_point(chain, payload.get("point") or payload)
        if not _hosted():
            eng.store.append_cross(point)
        return {"ok": True, "op": "cross_lattice_append", "point": point, "h": point["h"], "stored": not _hosted()}
    if op == "cross_lattice_verify":
        if payload.get("points") or payload.get("chain"):
            return {"ok": True, "op": "cross_lattice_verify", **verify_cross_chain(list(payload.get("points") or payload.get("chain")))}
        if payload.get("point"):
            return {"ok": True, "op": "cross_lattice_verify", **verify_cross_point(payload["point"])}
        if payload.get("h") and payload.get("schema") == "4dm.cross_lattice.v1":
            return {"ok": True, "op": "cross_lattice_verify", **verify_cross_point(payload)}
        stored = eng.store.cross_points()
        return {"ok": True, "op": "cross_lattice_verify", **verify_cross_chain(stored)}
    if op == "cross_lattice_export":
        points = list(payload.get("points") or eng.store.cross_points())
        fmt = str(payload.get("format") or "json")
        bundle = export_bundle(points, fmt=fmt)
        return {"ok": True, "op": "cross_lattice_export", "bundle": bundle, "format": fmt}
    if op == "cross_lattice_import":
        points = import_bundle(payload.get("bundle") or payload)
        stored = eng.store.cross_points()
        verify_cross_chain(points, stored=stored or None)
        if not _hosted():
            existing = {p["h"] for p in stored}
            for point in points:
                if point["h"] not in existing:
                    eng.store.append_cross(point)
        return {"ok": True, "op": "cross_lattice_import", "n": len(points), "points": points, "stored": not _hosted()}
    if op == "cross_lattice_golden":
        point = golden_cross_point()
        return {"ok": True, "op": "cross_lattice_golden", "h": point["h"], "point": point}
    if op == "cross_lattice_sync":
        points = list(payload.get("points") or eng.store.cross_points())
        return fraggate_sync_preview(
            points,
            authorized=bool(payload.get("authorized")),
            confirm=bool(payload.get("confirm")),
            dry_run=payload.get("dry_run", True) is not False,
            endpoint=str(payload.get("endpoint") or "https://aziel-runtime.vibelock.workers.dev/v1/fraggate/call"),
        )
    if op == "audit_engine":
        engine = str(payload.get("engine") or "")
        return run_engine(engine, payload)
    if op == "audit_run":
        engine = str(payload.get("engine") or "")
        return run_engine(engine, payload)
    raise CardError("UNKNOWN_OP", f"unknown extension op {op}")


def list_ext_ops() -> dict[str, Any]:
    return {"write": sorted(WRITE_OPS), "read": sorted(READ_OPS), "audit_engines": list(HA_IDS), "dag": dag_view()}
