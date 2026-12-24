"""Spatial evidence contract. No 0,0 defaults. Unplaced stays searchable.

Author: Aziel Eliab only.
"""

from __future__ import annotations

from typing import Any

from ..card import CardError, scan_identity, scan_intent

KINDS = ("point", "polygon", "line", "raster", "unplaced")


def parse_geo(raw: dict[str, Any] | None) -> dict[str, Any]:
    if raw is None:
        return {"kind": "unplaced", "lat": None, "lon": None, "place_words": None, "reason": "no geometry supplied"}
    if not isinstance(raw, dict):
        raise CardError("GEO_REFUSE", "geo spec must be an object")
    scan_identity(raw)
    scan_intent(raw)
    kind = str(raw.get("kind") or ("point" if raw.get("lat") is not None else "unplaced"))
    if kind not in KINDS:
        raise CardError("GEO_REFUSE", f"unknown geometry kind {kind}")
    lat = raw.get("lat")
    lon = raw.get("lon")
    if lat == 0 and lon == 0 and not raw.get("allow_null_island"):
        raise CardError("GEO_REFUSE", "0,0 is not a default coordinate")
    if kind == "unplaced" or (lat is None and lon is None and not raw.get("geometry")):
        return {
            "kind": "unplaced",
            "lat": None,
            "lon": None,
            "place_words": raw.get("place_words") or raw.get("place"),
            "candidates": list(raw.get("candidates") or []),
            "reason": raw.get("reason") or "unresolved place",
            "crs": None,
        }
    if kind == "point":
        if lat is None or lon is None:
            raise CardError("GEO_REFUSE", "point geometry needs lat and lon together")
        lat_n, lon_n = float(lat), float(lon)
        if not -90 <= lat_n <= 90 or not -180 <= lon_n <= 180:
            raise CardError("GEO_REFUSE", "lat/lon out of range")
        if not raw.get("crs") and not raw.get("source_geometry_id") and not raw.get("gazetteer_id"):
            raise CardError("GEO_REFUSE", "point needs CRS or source geometry / gazetteer provenance")
        return {
            "kind": "point",
            "lat": lat_n,
            "lon": lon_n,
            "crs": raw.get("crs") or "WGS84",
            "precision": raw.get("precision"),
            "source_geometry_id": raw.get("source_geometry_id") or raw.get("gazetteer_id"),
            "order": "lonlat_geojson",
        }
    return {
        "kind": kind,
        "geometry": raw.get("geometry"),
        "crs": raw.get("crs"),
        "valid_from": raw.get("valid_from"),
        "valid_to": raw.get("valid_to"),
        "claim_context": raw.get("claim_context"),
        "license": raw.get("license"),
        "uncertainty": raw.get("uncertainty"),
        "resolution": raw.get("resolution"),
    }


def overlapping_boundaries(features: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Retain every source-labeled overlapping claim. No silent winner."""
    out = []
    for feat in features:
        item = dict(feat)
        item["winner"] = None
        item["kept"] = True
        out.append(item)
    return out
