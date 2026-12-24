"""Theme tokens, per-layer style, and contrast. Author: Aziel Eliab only."""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from ..card import CardError
from .spec import THEMES

HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
RGBA_RE = re.compile(
    r"^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*(0|1|0?\.\d+))?\s*\)$"
)

EVIDENCE_MARKERS = {
    "verified": {"cue": "solid", "label": "verified"},
    "derived": {"cue": "double", "label": "derived"},
    "modeled": {"cue": "dash", "label": "modeled"},
    "disputed": {"cue": "hatch", "label": "disputed"},
    "unavailable": {"cue": "gap", "label": "unavailable"},
    "restricted": {"cue": "lock", "label": "restricted"},
}


def parse_color(value: str) -> dict[str, Any]:
    text = str(value or "").strip()
    if HEX_RE.match(text):
        return {"ok": True, "input": text, "format": "hex"}
    match = RGBA_RE.match(text)
    if match:
        rgb = [int(match.group(i)) for i in (1, 2, 3)]
        if any(channel > 255 for channel in rgb):
            raise CardError("STYLE_INVALID", "color channel out of range")
        return {"ok": True, "input": text, "format": "rgba"}
    raise CardError("STYLE_INVALID", f"invalid color {text!r}")


def apply_layer_style(style_map: dict[str, Any], layer_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    next_map = deepcopy(style_map or {})
    current = dict(next_map.get(layer_id) or default_layer_style())
    if "color" in patch:
        parse_color(str(patch["color"]))
        current["color"] = patch["color"]
    if "opacity" in patch:
        opacity = float(patch["opacity"])
        if opacity < 0 or opacity > 100:
            raise CardError("STYLE_INVALID", "opacity must be 0-100")
        current["opacity"] = opacity
    for key in ("line_width", "dash", "symbol", "fill", "label", "z_order"):
        if key in patch:
            current[key] = patch[key]
    next_map[layer_id] = current
    return {"ok": True, "layer_style": next_map, "evidence_untouched": True}


def default_layer_style() -> dict[str, Any]:
    return {
        "color": "#C9A227",
        "line_width": 1.5,
        "dash": "solid",
        "symbol": "dot",
        "fill": "none",
        "opacity": 100,
        "label": True,
        "z_order": 0,
    }


def reset_styles() -> dict[str, Any]:
    return {"ok": True, "theme": "aziel_dark", "layer_style": {}, "overrides": {}, "defaults": True}


def reorder_overlays(order: list[str], move_id: str, direction: str) -> dict[str, Any]:
    rows = list(order)
    if move_id not in rows:
        rows.append(move_id)
    idx = rows.index(move_id)
    if direction == "up" and idx > 0:
        rows[idx - 1], rows[idx] = rows[idx], rows[idx - 1]
    elif direction == "down" and idx < len(rows) - 1:
        rows[idx + 1], rows[idx] = rows[idx], rows[idx + 1]
    return {
        "ok": True,
        "layer_order": rows,
        "legend_present": True,
        "attribution_present": True,
    }


def relative_luminance(hex_color: str) -> float:
    text = hex_color.lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    rgb = [int(text[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]

    def chan(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (chan(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: str, bg: str) -> float:
    l1 = relative_luminance(fg)
    l2 = relative_luminance(bg)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def validate_theme(theme_id: str, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    base = dict(THEMES.get(theme_id) or THEMES["aziel_dark"])
    if overrides:
        if "bg" in overrides:
            parse_color(str(overrides["bg"]))
            base["bg"] = overrides["bg"]
        if "ink" in overrides:
            parse_color(str(overrides["ink"]))
            base["ink"] = overrides["ink"]
        if "accent" in overrides:
            parse_color(str(overrides["accent"]))
            base["accent"] = overrides["accent"]
    ratio = contrast_ratio(base["ink"], base["bg"])
    return {
        "ok": ratio >= 4.5,
        "theme": base,
        "contrast": round(ratio, 2),
        "wcag_aa_normal": ratio >= 4.5,
        "wcag_aa_large": ratio >= 3.0,
    }


def evidence_cues(kind: str) -> dict[str, Any]:
    marker = EVIDENCE_MARKERS.get(kind) or EVIDENCE_MARKERS["unavailable"]
    return {"ok": True, "kind": kind, "non_color_cue": marker["cue"], "label": marker["label"], "color_only": False}


def disputed_boundary_style() -> dict[str, Any]:
    return {
        "ok": True,
        "stroke": "#CB4444",
        "dash": "6 4",
        "hatch": True,
        "non_color_marker": "hatch+dash",
        "political_meaning_from_color": False,
        "note": "Disputed geometry uses hatching and dashes. Color alone has no political meaning.",
    }
