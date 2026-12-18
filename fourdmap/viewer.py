"""Dual globe viewer engine contract & device-default resolver.

Supports user-selectable globe rendering between:
- MapLibre GL JS + deck.gl (auto-default on phones / mobile devices)
- CesiumJS keyless (auto-default on desktops / PCs; zero Cesium ion token)

Both engines share the same epoch T, active Phase 1 layers, epistemic badges,
and Π-EMPTY gap state so switching engines preserves everything.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import re
from typing import Any

from .data_layers import LAYER_CONTRACT_SPEC, evaluate_layers_at_epoch
from .scope import AUTHOR

VIEWER_ENGINES: tuple[str, ...] = ("maplibre", "cesium")
VIEWER_MODES: tuple[str, ...] = ("auto", "maplibre", "cesium")
MOBILE_VIEWPORT_MAX_PX = 820

_MOBILE_UA_RE = re.compile(
    r"(?:Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini|Mobile|Phone)",
    re.I,
)

ENGINE_SPECS: dict[str, dict[str, Any]] = {
    "maplibre": {
        "id": "maplibre",
        "label": "MapLibre GL JS + deck.gl",
        "license": "BSD-3-Clause / MIT",
        "keyless": True,
        "api_key_required": False,
        "cesium_ion_token": None,
        "pmtiles_ready": True,
        "deck_trips_ready": True,
        "default_for": "mobile",
        "note": "Lightweight vector/PMTiles globe with deck.gl TripsLayer support for Π walks.",
    },
    "cesium": {
        "id": "cesium",
        "label": "CesiumJS (keyless)",
        "license": "Apache-2.0",
        "keyless": True,
        "api_key_required": False,
        "cesium_ion_token": None,
        "terrain_3d_ready": True,
        "default_for": "desktop",
        "note": "Keyless 3D earth-and-space globe for elevation/bathymetry relief; zero Cesium ion token.",
    },
}


def detect_default_engine(
    *,
    user_agent: str = "",
    viewport_width: int | None = None,
    coarse_pointer: bool = False,
    max_touch_points: int = 0,
) -> str:
    """Auto-select MapLibre on phones/mobile devices and CesiumJS on desktops/PCs."""
    if user_agent and _MOBILE_UA_RE.search(user_agent):
        return "maplibre"
    is_touch = bool(coarse_pointer) or (isinstance(max_touch_points, int) and max_touch_points > 0)
    if viewport_width is not None and viewport_width <= MOBILE_VIEWPORT_MAX_PX and is_touch:
        return "maplibre"
    return "cesium"


def resolve_viewer_engine(
    preference: str | None = "auto",
    *,
    user_agent: str = "",
    viewport_width: int | None = None,
    coarse_pointer: bool = False,
    max_touch_points: int = 0,
) -> dict[str, Any]:
    """Resolve active globe engine from user override or device default."""
    device_default = detect_default_engine(
        user_agent=user_agent,
        viewport_width=viewport_width,
        coarse_pointer=coarse_pointer,
        max_touch_points=max_touch_points,
    )
    pref = (preference or "auto").strip().lower()
    if pref in VIEWER_ENGINES:
        return {
            "mode": pref,
            "engine": pref,
            "device_default": device_default,
            "overridden": True,
            "spec": dict(ENGINE_SPECS[pref]),
        }
    return {
        "mode": "auto",
        "engine": device_default,
        "device_default": device_default,
        "overridden": False,
        "spec": dict(ENGINE_SPECS[device_default]),
    }


def viewer_config(
    preference: str | None = "auto",
    *,
    user_agent: str = "",
    viewport_width: int | None = None,
    coarse_pointer: bool = False,
    max_touch_points: int = 0,
) -> dict[str, Any]:
    """Return full dual-viewer configuration (keyless, zero spend, honest flags)."""
    resolved = resolve_viewer_engine(
        preference,
        user_agent=user_agent,
        viewport_width=viewport_width,
        coarse_pointer=coarse_pointer,
        max_touch_points=max_touch_points,
    )
    return {
        "ok": True,
        "contract": LAYER_CONTRACT_SPEC,
        "author": AUTHOR,
        "modes": list(VIEWER_MODES),
        "engines": {k: dict(v) for k, v in ENGINE_SPECS.items()},
        "resolved": resolved,
        "keyless": True,
        "cesium_ion_token": None,
        "zero_spend": True,
        "installed": False,
        "engine_installed": False,
        "live": False,
    }


def switch_viewer_state(
    state: dict[str, Any],
    target_mode: str | None,
    *,
    user_agent: str = "",
    viewport_width: int | None = None,
    coarse_pointer: bool = False,
    max_touch_points: int = 0,
) -> dict[str, Any]:
    """Switch viewer engine mode while preserving epoch T, active layers, badges, and Π-EMPTY gaps."""
    epoch = state.get("epoch", "1914")
    active_layers = list(state.get("active_layers") or [])
    resolved = resolve_viewer_engine(
        target_mode,
        user_agent=user_agent,
        viewport_width=viewport_width,
        coarse_pointer=coarse_pointer,
        max_touch_points=max_touch_points,
    )
    eval_res = evaluate_layers_at_epoch(epoch, layer_ids=active_layers if active_layers else None)
    return {
        "mode": resolved["mode"],
        "engine": resolved["engine"],
        "device_default": resolved["device_default"],
        "overridden": resolved["overridden"],
        "epoch": str(epoch),
        "epoch_year": eval_res["epoch_year"],
        "active_layers": active_layers,
        "layer_states": eval_res["layers"],
        "gaps": eval_res["gaps"],
        "keyless": True,
        "cesium_ion_token": None,
        "installed": False,
        "engine_installed": False,
        "live": False,
    }
