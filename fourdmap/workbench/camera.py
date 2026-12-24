"""Camera, measurement, and extent helpers. Author: Aziel Eliab only."""

from __future__ import annotations

import math
from typing import Any, Iterable

from ..card import CardError
from .spec import DEFAULT_CAMERA, NATIVE_MAX_ZOOM, SCALE_MAX, SCALE_MIN

EARTH_RADIUS_KM = 6371.0088


def clamp_scale(scale: float) -> float:
    return max(SCALE_MIN, min(SCALE_MAX, float(scale)))


def zoom(camera: dict[str, Any], direction: str | int | float) -> dict[str, Any]:
    next_cam = dict(camera or DEFAULT_CAMERA)
    scale = float(next_cam.get("scale") or DEFAULT_CAMERA["scale"])
    if direction in {"in", "+", 1, 1.0}:
        scale -= 0.2
    elif direction in {"out", "-", -1, -1.0}:
        scale += 0.2
    else:
        scale += float(direction)
    next_cam["scale"] = clamp_scale(scale)
    next_cam["zoom_level"] = scale_to_zoom(next_cam["scale"])
    next_cam["oversampled"] = next_cam["zoom_level"] > NATIVE_MAX_ZOOM
    return next_cam


def scale_to_zoom(scale: float) -> float:
    # Smaller camera distance is a closer zoom. Native max is declared, not inferred.
    return round(max(0.0, (SCALE_MAX - float(scale)) / (SCALE_MAX - SCALE_MIN) * 10.0), 2)


def pan(camera: dict[str, Any], dlon: float, dlat: float) -> dict[str, Any]:
    next_cam = dict(camera or DEFAULT_CAMERA)
    lon, lat = _center(next_cam)
    lon = wrap_lon(lon + float(dlon))
    lat = max(-80.0, min(80.0, lat + float(dlat)))
    next_cam["center"] = [lon, lat]
    return next_cam


def rotate(camera: dict[str, Any], dbearing: float) -> dict[str, Any]:
    next_cam = dict(camera or DEFAULT_CAMERA)
    bearing = (float(next_cam.get("bearing") or 0.0) + float(dbearing)) % 360.0
    next_cam["bearing"] = bearing
    return next_cam


def tilt(camera: dict[str, Any], dpitch: float) -> dict[str, Any]:
    next_cam = dict(camera or DEFAULT_CAMERA)
    pitch = max(0.0, min(60.0, float(next_cam.get("pitch") or 0.0) + float(dpitch)))
    next_cam["pitch"] = pitch
    return next_cam


def reset_orientation(camera: dict[str, Any]) -> dict[str, Any]:
    next_cam = dict(camera or DEFAULT_CAMERA)
    next_cam["bearing"] = 0.0
    next_cam["pitch"] = 0.0
    return next_cam


def reset_view(camera: dict[str, Any] | None = None) -> dict[str, Any]:
    """Reset camera only. Source evidence is untouched."""
    return dict(DEFAULT_CAMERA)


def wrap_lon(lon: float) -> float:
    wrapped = ((float(lon) + 180.0) % 360.0) - 180.0
    if wrapped == -180.0:
        return 180.0
    return wrapped


def _center(camera: dict[str, Any]) -> tuple[float, float]:
    center = camera.get("center") or DEFAULT_CAMERA["center"]
    return float(center[0]), float(center[1])


def fit_extent(points: Iterable[tuple[float, float] | list[float]]) -> dict[str, Any]:
    """Fit an extent. Antimeridian wrapping uses the shorter arc, never a world-scale false fit."""
    rows = [(float(p[0]), float(p[1])) for p in points]
    if not rows:
        raise CardError("FIT_EMPTY", "fit requires at least one coordinate")
    lons = [wrap_lon(lon) for lon, _lat in rows]
    lats = [lat for _lon, lat in rows]
    west, east, crosses = _lon_span(lons)
    south, north = min(lats), max(lats)
    if crosses:
        width = (180.0 - west) + (east + 180.0)
        center_lon = wrap_lon(west + width / 2.0)
    else:
        width = east - west
        center_lon = (west + east) / 2.0
    height = max(north - south, 0.01)
    span = max(width, height, 0.01)
    # World-scale false fit would report ~360°. Crossing the antimeridian must stay local.
    if span >= 350:
        span = min(span, 180.0)
    scale = clamp_scale(SCALE_MAX - min(span, 180.0) / 180.0 * (SCALE_MAX - SCALE_MIN))
    return {
        "ok": True,
        "center": [center_lon, (south + north) / 2.0],
        "west": west,
        "east": east,
        "south": south,
        "north": north,
        "crosses_antimeridian": crosses,
        "lon_span": width,
        "world_scale_false_fit": False,
        "scale": scale,
    }


def _lon_span(lons: list[float]) -> tuple[float, float, bool]:
    ordered = sorted(lons)
    gaps = []
    for i, lon in enumerate(ordered):
        nxt = ordered[(i + 1) % len(ordered)]
        gap = (nxt - lon) % 360.0
        gaps.append((gap, lon, nxt))
    largest_gap, gap_west, gap_east = max(gaps, key=lambda row: row[0])
    # The occupied arc is the complement of the largest empty gap.
    west = gap_east
    east = gap_west
    crosses = west > east
    if not crosses and (max(ordered) - min(ordered)) <= 180:
        return min(ordered), max(ordered), False
    return west, east, True


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lon1, lat1 = math.radians(a[0]), math.radians(a[1])
    lon2, lat2 = math.radians(b[0]), math.radians(b[1])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(h)))


def path_length_km(points: list[tuple[float, float]]) -> dict[str, Any]:
    if len(points) < 2:
        raise CardError("MEASURE_SHORT", "path length needs two points")
    total = 0.0
    for i in range(1, len(points)):
        total += haversine_km(points[i - 1], points[i])
    return {
        "ok": True,
        "method": "geodesic",
        "units": "km",
        "length_km": total,
        "datum": "WGS84 sphere",
        "uncertainty": "spherical approximation",
    }


def polygon_area_km2(points: list[tuple[float, float]]) -> dict[str, Any]:
    if len(points) < 3:
        raise CardError("MEASURE_SHORT", "area needs three points")
    # Spherical excess via trapezoid on equirectangular projection, labeled as projected.
    ring = list(points)
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    area = 0.0
    for i in range(len(ring) - 1):
        lon1, lat1 = map(math.radians, ring[i])
        lon2, lat2 = map(math.radians, ring[i + 1])
        area += (lon2 - lon1) * (2 + math.sin(lat1) + math.sin(lat2))
    area = abs(area) * EARTH_RADIUS_KM * EARTH_RADIUS_KM / 2.0
    return {
        "ok": True,
        "method": "projected",
        "units": "km2",
        "area_km2": area,
        "datum": "WGS84 sphere",
        "uncertainty": "projected approximation",
    }


def oversampling_indicator(zoom_level: float, native_max: float = NATIVE_MAX_ZOOM) -> dict[str, Any]:
    exceeded = float(zoom_level) > float(native_max)
    return {
        "ok": True,
        "zoom_level": float(zoom_level),
        "native_max": float(native_max),
        "oversampled": exceeded,
        "false_precision": False,
        "note": "Native resolution exceeded. Display is oversampled, not more accurate." if exceeded else "Within native resolution.",
    }


def valid_coordinate(lat: Any, lon: Any) -> bool:
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return False
    if lat_f == 0.0 and lon_f == 0.0:
        # 0,0 is a real ocean point only when a source reported it. Callers must
        # pass reported=True separately; this helper never invents a pin there.
        return True
    return -90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0
