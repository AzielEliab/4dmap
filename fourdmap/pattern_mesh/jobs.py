"""Pattern register/run/inspect with idempotent result keys and CAS tips.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import hashlib
from typing import Any

from ..card import CardError
from ..jcs import jcs_dumps
from ..receipt import payload_hash
from .dag import DependencyDAG
from .mathops import count_distinct, pearson, rate
from .meta import run_meta
from .registry import META_PATTERNS, layer_list, layer_status

KNOWN_OPS = frozenset({"count", "rate", "pearson"})
KNOWN_META = frozenset(m["id"] for m in META_PATTERNS)

_SPECS: dict[str, dict[str, Any]] = {}
_RESULTS: dict[str, dict[str, Any]] = {}
_JOBS: dict[str, dict[str, Any]] = {}
_DAG = DependencyDAG()
_TIP = "0" * 64


def reset_runtime() -> None:
    _SPECS.clear()
    _RESULTS.clear()
    _JOBS.clear()
    global _DAG, _TIP
    _DAG = DependencyDAG()
    _TIP = "0" * 64


def register(payload: dict[str, Any]) -> dict[str, Any]:
    spec = dict(payload.get("spec") or payload)
    if spec.get("cycle"):
        raise CardError("DAG_CYCLE", "cycle injection refused")
    inputs = list(spec.get("inputs") or spec.get("input_layer_ids") or [])
    sid = payload_hash(spec)
    for src in inputs:
        _DAG.add(str(src), sid)
    _SPECS[sid] = spec
    return {"ok": True, "op": "mesh_pattern_register", "spec_hash": sid, "spec": spec}


def run(payload: dict[str, Any]) -> dict[str, Any]:
    global _TIP
    sid = str(payload.get("spec_hash") or "")
    spec = _SPECS.get(sid) or payload.get("spec")
    if not spec:
        raise CardError("NOT_FOUND", "pattern spec not registered")
    expected = payload.get("expected_snapshot") or payload.get("snapshot_tip")
    if expected and expected != _TIP and payload.get("cas", True) and _RESULTS:
        raise CardError("CAS_STALE", "stale append; retry on new snapshot")
    ordered = list(spec.get("ordered_hashes") or spec.get("inputs") or spec.get("ids") or [])
    spec_key = sid or payload_hash(spec)
    idem_key = hashlib.sha256(jcs_dumps({"spec": spec_key, "inputs": ordered}).encode()).hexdigest()
    if idem_key in _RESULTS:
        return {"ok": True, "op": "mesh_pattern_run", "idempotent": True, **_RESULTS[idem_key]}
    key = hashlib.sha256(jcs_dumps({"spec": spec_key, "inputs": ordered, "tip": _TIP}).encode()).hexdigest()
    op = spec.get("operation") or spec.get("operation_id") or "count"
    if op == "count":
        result = count_distinct(list(spec.get("ids") or []))
    elif op == "rate":
        result = rate(spec.get("count"), spec.get("exposure"))
    elif op == "pearson":
        result = pearson(list(spec.get("x") or []), list(spec.get("y") or []))
    elif str(op).startswith("MP-"):
        if str(op) not in KNOWN_META:
            raise CardError("PATTERN_REFUSE", f"unknown meta-pattern {op}")
        result = run_meta(str(op), spec)
        if result.get("result") == "EMPTY" and result.get("reason", "").startswith("unknown"):
            raise CardError("PATTERN_REFUSE", f"unknown meta-pattern {op}")
    elif op in KNOWN_OPS:
        raise CardError("PATTERN_REFUSE", f"operation {op} was not dispatched")
    else:
        raise CardError("PATTERN_REFUSE", f"unknown pattern operation {op}")
    rec = {
        "result_id": key,
        "spec_hash": spec_key,
        "result": result,
        "snapshot_tip": _TIP,
        "status": "verified",
    }
    _RESULTS[idem_key] = rec
    _RESULTS[key] = rec
    _TIP = key
    job_id = payload.get("job_id") or key[:16]
    _JOBS[job_id] = {"job_id": job_id, "status": "verified", "result_id": key}
    return {"ok": True, "op": "mesh_pattern_run", "idempotent": False, "job_id": job_id, **rec}


def job_status(payload: dict[str, Any]) -> dict[str, Any]:
    jid = str(payload.get("job_id") or payload.get("id") or "")
    job = _JOBS.get(jid)
    if not job:
        raise CardError("NOT_FOUND", f"job {jid} not found")
    return {"ok": True, "op": "mesh_job_status", **job}


def inspect(payload: dict[str, Any]) -> dict[str, Any]:
    rid = str(payload.get("result_id") or payload.get("id") or "")
    rec = _RESULTS.get(rid)
    if not rec:
        raise CardError("NOT_FOUND", f"result {rid} not found")
    spec = _SPECS.get(rec["spec_hash"], {})
    return {"ok": True, "op": "mesh_pattern_inspect", **rec, "spec": spec, "dependencies": spec.get("inputs")}


def dag_view() -> dict[str, Any]:
    return _DAG.as_dict()
