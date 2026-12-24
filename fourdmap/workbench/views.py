"""Projection and base-view registry V01–V12. Author: Aziel Eliab only."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from ..card import CardError
from ..earth import satellite_slice, topo_slice
from .spec import DEFAULT_CAMERA

VIEWS: tuple[dict[str, Any], ...] = (
    {
        "id": "V01",
        "label": "Globe",
        "kind": "projection",
        "projection": "globe",
        "base_style": "globe",
        "layers": ["carto.land", "carto.borders"],
        "availability": "AVAILABLE",
        "note": "Native globe adapter. Orbit, pan, and tilt stay on the local workbench.",
    },
    {
        "id": "V02",
        "label": "Flat 2D",
        "kind": "projection",
        "projection": "flat",
        "base_style": "flat",
        "layers": ["carto.land", "carto.borders"],
        "availability": "AVAILABLE",
        "note": "Explicit Web Mercator world/regional map. Polar coverage is limited.",
        "polar_caveat": "Web Mercator compresses polar regions; polar coverage is incomplete.",
    },
    {
        "id": "V03",
        "label": "Satellite",
        "kind": "preset",
        "projection": None,
        "base_style": "satellite",
        "layers": ["carto.satellite"],
        "availability": "PARTIAL",
        "note": "Real capture date, product, QA, and attribution. Historic imagery is never invented.",
    },
    {
        "id": "V04",
        "label": "Red/Black boundaries",
        "kind": "preset",
        "projection": None,
        "base_style": "red_black",
        "layers": ["carto.land", "carto.borders"],
        "availability": "AVAILABLE",
        "note": "Black land/water with red boundary outlines. Color alone carries no political meaning.",
        "line_types": ["verified", "disputed", "historical"],
    },
    {
        "id": "V05",
        "label": "Topography",
        "kind": "preset",
        "projection": None,
        "base_style": "topography",
        "layers": ["carto.topo"],
        "availability": "PARTIAL",
        "note": "Relief, contours, and elevation from a real dataset. Vertical exaggeration is labeled.",
        "vertical_exaggeration": 1.0,
        "datum": "SRTM / EGM96",
        "units": "m",
    },
    {
        "id": "V06",
        "label": "Bathymetry",
        "kind": "preset",
        "projection": None,
        "base_style": "bathymetry",
        "layers": ["carto.bathy"],
        "availability": "PARTIAL",
        "note": "Underwater contours and depth shading. Seafloor datum, resolution, uncertainty, and source stay visible.",
        "datum": "GEBCO sea-level",
        "units": "m",
    },
    {
        "id": "V07",
        "label": "Historical atlas",
        "kind": "preset",
        "projection": None,
        "base_style": "historical_atlas",
        "layers": ["carto.borders"],
        "availability": "PARTIAL",
        "note": "Edition, depicted time, and survey time stay separate. Unregistered scans stay in a native viewer.",
    },
    {
        "id": "V08",
        "label": "Subsurface",
        "kind": "preset",
        "projection": None,
        "base_style": "subsurface",
        "layers": ["carto.subsurface"],
        "availability": "PARTIAL",
        "note": "Modeled versus measured depth. Conditional depth is not a detected object.",
    },
    {
        "id": "V09",
        "label": "Atmospheric",
        "kind": "preset",
        "projection": None,
        "base_style": "atmospheric",
        "layers": ["ENV-02", "PHY-04"],
        "availability": "ABSENT",
        "note": "Wind, pressure, and weather fields. Measured, reanalysis, and forecast stay distinct. Unlicensed feeds stay ABSENT.",
    },
    {
        "id": "V10",
        "label": "Network",
        "kind": "preset",
        "projection": None,
        "base_style": "network",
        "layers": ["TRN-01", "TRN-03", "TRN-04", "TRN-05"],
        "availability": "ABSENT",
        "note": "Time-appropriate transport and trade edges. No active private tracking.",
    },
    {
        "id": "V11",
        "label": "Pattern",
        "kind": "preset",
        "projection": None,
        "base_style": "pattern",
        "layers": ["CIV-01", "ECO-01"],
        "availability": "ABSENT",
        "note": "Source-backed observations stay visibly distinct from derived or hypothesis connections.",
    },
    {
        "id": "V12",
        "label": "Custom canvas",
        "kind": "preset",
        "projection": None,
        "base_style": "custom",
        "layers": [],
        "availability": "AVAILABLE",
        "note": "User-controlled visual stack. Theme and compatible overlays never change evidence records.",
    },
)

VIEW_BY_ID = {row["id"]: row for row in VIEWS}


def list_views() -> dict[str, Any]:
    return {
        "ok": True,
        "op": "ui.views",
        "n": len(VIEWS),
        "views": [dict(row) for row in VIEWS],
        "note": "V01/V02 specify camera projection. V03–V12 are presets of base style and layers.",
    }


def resolve_view(view_id: str, *, year: int | None = None, webgl: bool = True) -> dict[str, Any]:
    row = VIEW_BY_ID.get(str(view_id or "").upper())
    if not row:
        raise CardError("VIEW_UNKNOWN", f"unknown view {view_id}")
    out = dict(row)
    out["ok"] = True
    out["held_renderers"] = []
    if row["id"] == "V01" and not webgl:
        out["availability"] = "HELD"
        out["fallback"] = "flat"
        out["note"] = "WebGL is unavailable. Globe is held; flat map remains available."
        out["held_renderers"] = ["globe"]
    if row["id"] == "V03":
        sat = satellite_availability(year if year is not None else 1914)
        out.update(sat)
    if row["id"] == "V05":
        topo = topo_slice(year if year is not None else 1914)
        out["source"] = topo["source"]
        out["topo_note"] = topo["note"]
        out["vertical_exaggeration"] = row["vertical_exaggeration"]
        out["datum"] = row["datum"]
        out["exaggeration_visible"] = True
    if row["id"] == "V07":
        out["georeferenced"] = False
        out["native_viewer"] = True
        out["fabricated_placement"] = False
        out["note"] = (
            "Historical atlas scan has no georeference in this package. "
            "Native viewer only. No fabricated placement and no 0,0 coordinates."
        )
    if row["id"] == "V08":
        out["water_depth"] = "bathymetry"
        out["sediment_burial"] = "subsurface"
        out["distinguished"] = True
        out["conditional_depth_is_detected_object"] = False
    return out


def satellite_availability(year: int, day: str | None = None) -> dict[str, Any]:
    """Workbench satellite: unsupported historic dates stay missing. Never pass modern as ancient."""
    slice_ = satellite_slice(year, day)
    if year < 2000 or not slice_.get("exact"):
        return {
            "availability": "unavailable",
            "status": "unavailable",
            "image": False,
            "modern_passed_as_ancient": False,
            "capture_date": None,
            "product": slice_.get("source"),
            "attribution": slice_.get("source"),
            "qa": "missing",
            "note": (
                f"Satellite imagery for {year} is unavailable. "
                "A modern frame is not shown as ancient imagery."
            ),
            "nearest_public_frame": slice_.get("frame_date"),
            "nearest_note": slice_.get("note"),
        }
    return {
        "availability": "AVAILABLE",
        "status": "verified",
        "image": True,
        "modern_passed_as_ancient": False,
        "capture_date": slice_.get("frame_date"),
        "product": slice_.get("source"),
        "attribution": slice_.get("source"),
        "qa": "public-gibs",
        "note": slice_.get("note"),
    }


def switch_projection(workspace: dict[str, Any], projection: str) -> dict[str, Any]:
    """Switch globe/flat while preserving center, time, layers, selection, and zoom-equivalent scale."""
    if projection not in {"globe", "flat"}:
        raise CardError("PROJECTION_UNKNOWN", f"unknown projection {projection}")
    next_ws = deepcopy(workspace)
    camera = dict(next_ws.get("camera") or DEFAULT_CAMERA)
    camera["projection"] = projection
    next_ws["camera"] = camera
    style = dict(next_ws.get("style") or {})
    style["base"] = "V01" if projection == "globe" else "V02"
    next_ws["style"] = style
    next_ws["preserved"] = {
        "center": list(camera.get("center") or DEFAULT_CAMERA["center"]),
        "time": deepcopy(next_ws.get("time")),
        "requested_layers": list(next_ws.get("requested_layers") or []),
        "selected_feature_ids": list(next_ws.get("selected_feature_ids") or []),
        "scale": camera.get("scale"),
    }
    next_ws["evidence_mutated"] = False
    return next_ws


def apply_view_preset(workspace: dict[str, Any], view_id: str, *, year: int | None = None, webgl: bool = True) -> dict[str, Any]:
    resolved = resolve_view(view_id, year=year, webgl=webgl)
    next_ws = deepcopy(workspace)
    style = dict(next_ws.get("style") or {})
    style["base"] = resolved["id"]
    next_ws["style"] = style
    if resolved.get("projection"):
        camera = dict(next_ws.get("camera") or DEFAULT_CAMERA)
        camera["projection"] = resolved["projection"]
        next_ws["camera"] = camera
    requested = list(next_ws.get("requested_layers") or [])
    for lid in resolved.get("layers") or []:
        if lid not in requested:
            requested.append(lid)
    next_ws["requested_layers"] = requested
    next_ws["view"] = resolved
    next_ws["evidence_mutated"] = False
    if resolved.get("held_renderers"):
        next_ws["held_renderers"] = list(resolved["held_renderers"])
    return next_ws
