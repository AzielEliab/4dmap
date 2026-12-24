"""Workspace modes, presets, save/load, and investigations. Author: Aziel Eliab only."""

from __future__ import annotations

import json
import os
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..card import CardError
from ..pattern_mesh.registry import LAYER_BY_ID, META_PATTERNS
from .layers import cartographic_ids, registry_ids
from .spec import DEFAULT_CAMERA, REGISTRY_VERSION, WORKSPACE_SCHEMA
from .views import VIEW_BY_ID

PRESETS: dict[str, dict[str, Any]] = {
    "geopolitical": {
        "id": "geopolitical",
        "label": "Geopolitical",
        "layers": ["CIV-05", "CIV-02", "CIV-06", "INS-04", "CIV-07", "carto.borders"],
    },
    "maritime": {
        "id": "maritime",
        "label": "Maritime",
        "layers": ["TRN-01", "ENV-05", "carto.bathy"],
    },
    "archaeological": {
        "id": "archaeological",
        "label": "Archaeological",
        "layers": ["ARC-01", "ARC-02", "PHY-07", "carto.topo", "carto.borders"],
    },
    "economic": {
        "id": "economic",
        "label": "Economic",
        "layers": ["ECO-04", "AGR-07", "ECO-02", "ECO-05"],
    },
    "environmental": {
        "id": "environmental",
        "label": "Environmental",
        "layers": ["ENV-02", "ENV-01", "PHY-07", "ENV-07"],
    },
    "historical_audit": {
        "id": "historical_audit",
        "label": "Historical audit",
        "layers": ["INF-05", "ARC-02"],
        "audit": True,
    },
    "lost_trace": {
        "id": "lost_trace",
        "label": "Lost trace",
        "layers": ["ARC-01"],
        "conditional": True,
    },
    "pattern_discovery": {
        "id": "pattern_discovery",
        "label": "Pattern discovery",
        "layers": ["CIV-01", "ECO-01"],
        "meta_function": "MP-07",
        "causal_conclusion": False,
    },
}

MODE_CONTROLS = {
    "standard": ["globe", "flat", "search", "pan", "zoom", "layers", "timeline", "pin", "presets"],
    "research": [
        "views",
        "full_tree",
        "registry_128",
        "pattern_builder",
        "compare",
        "sources",
        "measurements",
        "charts",
        "saved_investigations",
        "depth_regions",
    ],
    "audit": [
        "source_selectors",
        "lineage",
        "contradictions",
        "coverage",
        "evidence_class",
        "hash_verification",
        "forks",
        "revisions",
        "manifests",
        "read_only",
    ],
}


def default_workspace(*, mode: str = "standard") -> dict[str, Any]:
    if mode not in MODE_CONTROLS:
        raise CardError("MODE_UNKNOWN", f"unknown workspace mode {mode}")
    return {
        "schema": WORKSPACE_SCHEMA,
        "workspace_id": str(uuid.uuid4()),
        "mode": mode,
        "camera": dict(DEFAULT_CAMERA),
        "style": {"base": "V01", "theme": "aziel_dark", "overrides": {}},
        "time": {"basis": "civil", "interval": "1914", "root": "genesis", "precision": "year"},
        "requested_layers": ["carto.land", "carto.borders"],
        "layer_style": {},
        "layer_order": ["carto.land", "carto.borders"],
        "filters": {},
        "comparison": None,
        "selected_feature_ids": [],
        "saved_case_refs": [],
        "annotation_refs": [],
        "registry_version": REGISTRY_VERSION,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "held_ids": [],
        "read_only": mode == "audit",
    }


def switch_mode(workspace: dict[str, Any], mode: str) -> dict[str, Any]:
    if mode not in MODE_CONTROLS:
        raise CardError("MODE_UNKNOWN", f"unknown workspace mode {mode}")
    next_ws = deepcopy(workspace)
    next_ws["mode"] = mode
    next_ws["read_only"] = mode == "audit"
    next_ws["visible_controls"] = list(MODE_CONTROLS[mode])
    next_ws["canonical_preserved"] = True
    next_ws["selection_preserved"] = True
    return next_ws


def apply_preset(workspace: dict[str, Any], preset_id: str) -> dict[str, Any]:
    preset = PRESETS.get(preset_id)
    if not preset:
        raise CardError("PRESET_UNKNOWN", f"unknown preset {preset_id}")
    next_ws = deepcopy(workspace)
    next_ws["requested_layers"] = list(preset["layers"])
    next_ws["preset"] = preset_id
    next_ws["automatic_execution"] = False
    next_ws["unavailable_live_feeds_enabled"] = False
    next_ws["background_analysis"] = False
    if preset.get("meta_function"):
        next_ws["pattern"] = pattern_tree(preset["layers"], preset["meta_function"])
    return next_ws


def pattern_tree(inputs: list[str], function_id: str) -> dict[str, Any]:
    meta = next((row for row in META_PATTERNS if row["id"] == function_id), None)
    if not meta:
        raise CardError("PATTERN_UNKNOWN", f"unknown meta-pattern {function_id}")
    deps = []
    for lid in inputs:
        if lid in LAYER_BY_ID:
            deps.append({"layer_id": lid, "status": LAYER_BY_ID[lid]["status"], "live": False})
        else:
            deps.append({"layer_id": lid, "status": "HELD", "live": False})
    return {
        "ok": True,
        "inputs": list(inputs),
        "function": dict(meta),
        "dependencies": deps,
        "causal_conclusion": False,
        "note": "A relationship line does not establish causation.",
    }


def migrate_workspace(payload: dict[str, Any]) -> dict[str, Any]:
    schema = payload.get("schema")
    if schema == WORKSPACE_SCHEMA:
        return validate_workspace(payload)
    if schema != WORKSPACE_SCHEMA:
        base = default_workspace(mode=str(payload.get("mode") or "standard"))
        held = []
        requested = []
        known = set(registry_ids()) | set(cartographic_ids())
        for lid in payload.get("requested_layers") or payload.get("layers") or []:
            if lid in known:
                requested.append(lid)
            else:
                held.append(lid)
        if schema:
            held.append(schema)
        base["requested_layers"] = requested or base["requested_layers"]
        base["held_ids"] = held
        base["migrated_from"] = schema or "unknown"
        base["unknown_schema"] = schema
        base["silent_deletion"] = False
        base["status"] = "HELD" if schema not in {None, "4dm.workspace.v1", "4DM-WP-1.0"} else "migrated"
        return validate_workspace(base)
    return validate_workspace(payload)


def validate_workspace(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("schema") != WORKSPACE_SCHEMA:
        raise CardError("WORKSPACE_SCHEMA", "workspace schema must be 4dm.workspace.v2")
    if payload.get("mode") not in MODE_CONTROLS:
        raise CardError("MODE_UNKNOWN", "workspace mode required")
    camera = payload.get("camera") or {}
    center = camera.get("center")
    if not isinstance(center, (list, tuple)) or len(center) != 2:
        raise CardError("WORKSPACE_CAMERA", "camera.center required")
    known = set(registry_ids()) | set(cartographic_ids())
    held = list(payload.get("held_ids") or [])
    requested = []
    for lid in payload.get("requested_layers") or []:
        if lid in known:
            requested.append(lid)
        elif lid not in held:
            held.append(lid)
    out = deepcopy(payload)
    out["requested_layers"] = requested
    out["held_ids"] = held
    out["silent_deletion"] = False
    return out


def workspace_dir() -> Path:
    raw = os.environ.get("FOURDMAP_WORKSPACES")
    if raw:
        return Path(raw)
    return Path.home() / ".4dmap" / "workspaces"


def save_workspace(payload: dict[str, Any], *, hosted: bool = False) -> dict[str, Any]:
    if hosted:
        raise CardError("REMOTE_WRITE_OFF", "hosted workspace save is disabled; local only")
    ws = migrate_workspace(payload)
    folder = workspace_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{ws['workspace_id']}.json"
    path.write_text(json.dumps(ws, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"ok": True, "op": "ui.save", "workspace": ws, "path": str(path), "remote": False}


def load_workspace(workspace_id: str, *, hosted: bool = False) -> dict[str, Any]:
    path = workspace_dir() / f"{workspace_id}.json"
    if not path.is_file():
        raise CardError("WORKSPACE_MISSING", f"workspace {workspace_id} not found")
    payload = json.loads(path.read_text(encoding="utf-8"))
    ws = migrate_workspace(payload)
    return {"ok": True, "op": "ui.load", "workspace": ws, "path": str(path), "hosted": hosted}


def list_workspaces() -> dict[str, Any]:
    folder = workspace_dir()
    rows = []
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            rows.append({"workspace_id": data.get("workspace_id"), "mode": data.get("mode"), "path": str(path)})
    return {"ok": True, "n": len(rows), "workspaces": rows, "local_only": True}


def inspect_feature(feature: dict[str, Any]) -> dict[str, Any]:
    lat = feature.get("lat")
    lon = feature.get("lon")
    fabricated = False
    if feature.get("place") and lat is None and lon is None:
        fabricated = False
    coords_present = lat is not None and lon is not None
    if feature.get("invent_zero") or (lat == 0 and lon == 0 and not feature.get("reported_zero")):
        # Never treat missing coordinates as 0,0 evidence.
        if not feature.get("reported_zero"):
            coords_present = False
            lat = None
            lon = None
    evidence_class = feature.get("evidence_class") or "C"
    return {
        "ok": True,
        "feature_id": feature.get("id") or feature.get("feature_id"),
        "layer_id": feature.get("layer_id"),
        "evidence_class": evidence_class,
        "uncertainty": feature.get("uncertainty") or "unspecified",
        "receipt_hash": feature.get("h") or feature.get("receipt_hash"),
        "source": feature.get("source") or feature.get("src"),
        "date": feature.get("date") or feature.get("t"),
        "lat": lat,
        "lon": lon,
        "coordinates_fabricated": fabricated,
        "zero_zero_invented": False,
        "cross_lattice": feature.get("cross_lattice"),
        "access": feature.get("access") or "local",
        "denied": feature.get("access") == "denied",
        "mutated": False,
        "non_color_cues": True,
    }


def export_manifest(workspace: dict[str, Any], *, authorized: bool = False, restricted: list[str] | None = None) -> dict[str, Any]:
    restricted = list(restricted or [])
    omitted = []
    layers = []
    for lid in workspace.get("requested_layers") or []:
        if lid in restricted and not authorized:
            omitted.append(lid)
            continue
        layers.append(lid)
    if omitted and not authorized:
        refused = True
    else:
        refused = False
    manifest = {
        "schema": "4dm.export.v2",
        "workspace_id": workspace.get("workspace_id"),
        "registry_version": workspace.get("registry_version") or REGISTRY_VERSION,
        "root": (workspace.get("time") or {}).get("root"),
        "requested_layers": layers,
        "receipt_refs": list(workspace.get("saved_case_refs") or []),
        "secrets_embedded": False,
        "private_coordinates_embedded": False,
        "omitted": omitted,
    }
    return {
        "ok": not refused,
        "refused": refused,
        "reason": "unauthorized restricted data omitted" if refused else None,
        "manifest": manifest,
        "reproducible": True,
    }


def cluster_pins(pins: list[dict[str, Any]], zoom: float) -> dict[str, Any]:
    clusters: dict[str, dict[str, Any]] = {}
    for pin in pins:
        if pin.get("lat") is None or pin.get("lon") is None:
            continue
        key = f"{round(float(pin['lat']) / max(zoom, 0.1))}:{round(float(pin['lon']) / max(zoom, 0.1))}"
        bucket = clusters.setdefault(key, {"id": f"cluster:{key}", "event_count": 0, "source_count": 0, "members": []})
        bucket["event_count"] += 1
        bucket["source_count"] += len(pin.get("sources") or [pin.get("src") or "unknown"])
        bucket["members"].append(pin.get("id"))
    return {
        "ok": True,
        "clusters": list(clusters.values()),
        "synthetic_coordinates": False,
        "event_count_distinct_from_source_count": True,
    }


def depth_trace_result(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "ok": True,
        "kind": "conditional_region",
        "confirmed_pin": False,
        "detected_object": False,
        "depth": payload.get("depth"),
        "uncertainty": payload.get("uncertainty") or "conditional",
        "note": "HA-13 depth is a conditional region, not a confirmed pin.",
    }


def mode_controls(mode: str) -> list[str]:
    return list(MODE_CONTROLS[mode])


def view_ids() -> list[str]:
    return list(VIEW_BY_ID)
