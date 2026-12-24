"""UI catalog, query, save/load/export. Presentation only. Author: Aziel Eliab only."""

from __future__ import annotations

import os
from typing import Any

from ..card import CardError
from ..pattern_mesh.registry import layer_list
from .camera import fit_extent, oversampling_indicator, path_length_km, polygon_area_km2, reset_view, zoom
from .layers import build_tree, cartographic_ids, registry_ids
from .spec import AUTHOR, MODES, REGISTRY_VERSION, SPEC, THEMES, WORKSPACE_SCHEMA
from .style import validate_theme
from .timeline import TimelineClock, coverage_bar
from .views import list_views, resolve_view
from .workspace import (
    MODE_CONTROLS,
    PRESETS,
    default_workspace,
    export_manifest,
    inspect_feature,
    list_workspaces,
    load_workspace,
    migrate_workspace,
    save_workspace,
)

_CLOCK = TimelineClock()


def _hosted() -> bool:
    return os.environ.get("FOURDMAP_HOSTED", "").strip() in {"1", "true", "yes"}


def ui_registry(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    catalog = layer_list()
    return {
        "ok": True,
        "op": "ui.registry",
        "spec": SPEC,
        "author": AUTHOR,
        "schema": WORKSPACE_SCHEMA,
        "registry_version": REGISTRY_VERSION,
        "views": list_views()["views"],
        "themes": list(THEMES),
        "modes": list(MODES),
        "mode_controls": {mode: list(MODE_CONTROLS[mode]) for mode in MODES},
        "presets": [dict(row) for row in PRESETS.values()],
        "n_analytical": catalog["n"],
        "analytical_ids": registry_ids(),
        "cartographic_ids": cartographic_ids(),
        "hosted_stateless": True,
        "writes": False,
        "door": False,
        "fraggate_only_execution": True,
        "note": "Presentation catalog. Not a Softwares door. FragGate remains the execution boundary.",
    }


def ui_catalog(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    year = payload.get("year")
    tree = build_tree(payload.get("requested_layers") or ["carto.land", "carto.borders"], query=str(payload.get("q") or ""), year=year)
    theme = validate_theme(str(payload.get("theme") or "aziel_dark"))
    return {
        "ok": True,
        "op": "ui.catalog",
        "registry": ui_registry(payload),
        "tree": tree,
        "theme": theme,
        "coverage": coverage_bar(),
        "offline": bool(payload.get("offline")),
        "live": False,
        "permissions": {"save_local": not _hosted(), "hosted_write": False, "audit_read_only": True},
    }


def _query_generation(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise CardError("UI_GENERATION_INVALID", "generation must be an int")
    return value


def _query_year(value: Any) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CardError("UI_YEAR_INVALID", "year must be an int, float, or omitted")
    return value


def _query_layers(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise CardError("UI_LAYERS_INVALID", "requested_layers must be a list of strings")
    return value


def ui_query(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    year = _query_year(payload.get("year"))
    layers = _query_layers(payload.get("requested_layers"))
    generation_info = None
    if payload.get("t") is not None or payload.get("interval") is not None:
        generation_info = _CLOCK.on_time_change(payload)
        generation = _query_generation(payload.get("generation"))
        if generation is not None and payload.get("snapshot_root"):
            accepted = _CLOCK.accept_response(generation, str(payload["snapshot_root"]), payload)
            if not accepted["accepted"] and payload.get("late"):
                return {"ok": False, "stale": True, "op": "ui.query", **accepted}
    elif payload.get("generation") is not None:
        _query_generation(payload.get("generation"))
    view = None
    if payload.get("view"):
        view = resolve_view(str(payload["view"]), year=None if year is None else int(year), webgl=payload.get("webgl", True) is not False)
    tree = build_tree(layers, query=str(payload.get("q") or ""), year=None if year is None else int(year))
    # Never query all 128 layers indiscriminately.
    visible = [lid for lid in layers if lid]
    return {
        "ok": True,
        "op": "ui.query",
        "generation": None if generation_info is None else generation_info["generation"],
        "snapshot_root": None if generation_info is None else generation_info["snapshot_root"],
        "view": view,
        "tree": tree,
        "queried_layers": visible,
        "queried_all_128": False,
        "receipts_rewritten": False,
        "live": False,
        "partial": True,
    }


def ui_save(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    if _hosted() or payload.get("hosted"):
        raise CardError("REMOTE_WRITE_OFF", "hosted /v1 workspace save is disabled")
    workspace = payload.get("workspace") or payload
    return save_workspace(workspace, hosted=False)


def ui_load(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    if payload.get("workspace"):
        return {"ok": True, "op": "ui.load", "workspace": migrate_workspace(payload["workspace"]), "local_only": True}
    workspace_id = payload.get("workspace_id")
    if workspace_id in {None, ""}:
        return {"ok": True, "op": "ui.load", "workspace": default_workspace(mode=str(payload.get("mode") or "standard"))}
    from .workspace import validate_workspace_id

    return load_workspace(validate_workspace_id(workspace_id), hosted=_hosted())


def ui_export(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    workspace = payload.get("workspace") or default_workspace()
    return export_manifest(
        workspace,
        authorized=bool(payload.get("authorized")),
        restricted=list(payload.get("restricted") or []),
    )


def ui_inspect(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return inspect_feature(payload or {})


def dispatch_ui(op: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    table = {
        "ui.registry": ui_registry,
        "ui_registry": ui_registry,
        "ui.catalog": ui_catalog,
        "ui_catalog": ui_catalog,
        "ui.query": ui_query,
        "ui_query": ui_query,
        "ui.save": ui_save,
        "ui_save": ui_save,
        "ui.load": ui_load,
        "ui_load": ui_load,
        "ui.export": ui_export,
        "ui_export": ui_export,
        "ui.inspect": ui_inspect,
        "ui_inspect": ui_inspect,
        "ui.workspaces": lambda _p: list_workspaces(),
    }
    fn = table.get(op)
    if fn is None:
        raise CardError("UNKNOWN_OP", f"unknown ui op {op}")
    return fn(payload or {})


UI_READ_OPS = frozenset({"ui.registry", "ui_registry", "ui.catalog", "ui_catalog", "ui.query", "ui_query", "ui.load", "ui_load", "ui.export", "ui_export", "ui.inspect", "ui_inspect", "ui.workspaces"})
UI_WRITE_OPS = frozenset({"ui.save", "ui_save"})
UI_OPS = UI_READ_OPS | UI_WRITE_OPS
