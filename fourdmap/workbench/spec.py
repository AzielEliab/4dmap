"""Workbench 2.0 constants and documented defaults. Author: Aziel Eliab only."""

from __future__ import annotations

SPEC = "4DM-WORKBENCH-2.0"
WORKSPACE_SCHEMA = "4dm.workspace.v2"
REGISTRY_VERSION = "4DM-LAYER-CONTRACT-2.0"
AUTHOR = "Aziel Eliab"

THEMES = {
    "aziel_dark": {"id": "aziel_dark", "label": "Dark", "bg": "#101925", "ink": "#F4EFE6", "accent": "#C9A227"},
    "aziel_light": {"id": "aziel_light", "label": "Light", "bg": "#E9EEF0", "ink": "#1C1914", "accent": "#8A6A10"},
    "monochrome": {"id": "monochrome", "label": "Monochrome", "bg": "#2A2E32", "ink": "#E8EAEC", "accent": "#7F8991"},
    "red_black": {"id": "red_black", "label": "Red/Black", "bg": "#0A0A0A", "ink": "#F2F2F2", "accent": "#CB4444"},
    "oceanic": {"id": "oceanic", "label": "Oceanic", "bg": "#0C1C2A", "ink": "#E6F1F6", "accent": "#246486"},
    "parchment": {"id": "parchment", "label": "Historical parchment", "bg": "#C8AE82", "ink": "#2A2114", "accent": "#6B4A22"},
    "custom": {"id": "custom", "label": "Custom", "bg": "#101925", "ink": "#F4EFE6", "accent": "#C9A227"},
}

MODES = ("standard", "research", "audit")
TIME_BASES = ("civil", "lookback", "modern", "model")
COVERAGE_STATES = ("verified", "partial", "unavailable", "modeled", "quarantined")
AVAILABILITY = ("HELD", "ABSENT", "QUARANTINED", "OUTSIDE TIME", "AVAILABLE", "PARTIAL")

# Cartographic overlay IDs are UI-only. They are not analytical registry IDs.
CARTOGRAPHIC_OVERLAYS = (
    {"id": "carto.land", "label": "Blank earth", "kind": "cartographic"},
    {"id": "carto.borders", "label": "Estimated country borders", "kind": "cartographic"},
    {"id": "carto.satellite", "label": "Satellite", "kind": "cartographic"},
    {"id": "carto.topo", "label": "Topography", "kind": "cartographic"},
    {"id": "carto.bathy", "label": "Bathymetry", "kind": "cartographic"},
    {"id": "carto.features", "label": "Major geo features", "kind": "cartographic"},
    {"id": "carto.anomaly", "label": "Anomaly boundaries", "kind": "cartographic"},
    {"id": "carto.subsurface", "label": "Subsurface", "kind": "cartographic"},
    {"id": "carto.shadow", "label": "Softwares · Shadow", "kind": "cartographic"},
)

DEFAULT_CAMERA = {
    "projection": "globe",
    "center": [10.0, 18.0],
    "scale": 4.6,
    "bearing": 0.0,
    "pitch": 0.0,
}

SCALE_MIN = 1.55
SCALE_MAX = 14.0
NATIVE_MAX_ZOOM = 8
TOUCH_TARGET_PX = 44
MOBILE_WIDTH_PX = 360
TABLET_WIDTH_PX = 820
DESKTOP_WIDTH_PX = 1280
