"""4DM-LAYER-CONTRACT-1.0: Phase 0 data-layer contract and Phase 1 MVP catalog.

Maps open geospatial & temporal datasets onto the 4DMap four-axis frame
(T time, Δ change, Γ class, Π path/walk) without inventing marks, backdating
classes, infilling empty eras, or claiming live fabric / installed engines.

Hard invariants:
- installed: False, engine_installed: False, live: False (always)
- No truth_score, no lumen_panel
- invent_mark -> 4DM-INVENT-REFUSE
- backdate_class (or Γ declared_at earlier than card genesis) -> 4DM-BACKDATE-REFUSE
  (Historic epochs ride on T; Γ class is stamped at ingest time.)
- Fail-closed provenance: no 64-hex sha256 content hash -> 4DM-HASH-REQUIRED
- Missing eras go through gap / absence (Π-EMPTY), never infilled
- Flight tracks (paths.flights) stay HELD (ABSENT / Π-EMPTY)
- Non-commercial sources excluded by default unless explicitly opted in

Author: Aziel Eliab only.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from .card import CardError, scan_identity, scan_intent
from .scope import AUTHOR, PI_EMPTY, SCHEMA

LAYER_CONTRACT_SPEC = "4DM-LAYER-CONTRACT-1.0"

EPISTEMIC_LADDER: tuple[str, ...] = (
    "OBSERVED",
    "RECONSTRUCTED",
    "MODELED",
    "PROJECTED",
    "POSSIBILITY",
    "ABSENT",
)

FRAG_OPS_MAP: dict[str, Any] = {
    "door": "POST /v1/fraggate/call",
    "slug": "4dmap",
    "new_door": False,
    "ops": {
        "open_card": "card_new",
        "pin_epoch_and_source": "card_pin",
        "span_change": "card_span",
        "walk_path": "card_walk",
        "record_gap": "gap",
        "absence_lens": "absence",
        "cite_neighbor": "neighbor_cite",
        "plot_pins": "plot",
        "verify_chain": "verify_chain",
        "export_bundle": "card_export",
    },
}

REFUSAL_CODES: dict[str, str] = {
    "invent_mark": "4DM-INVENT-REFUSE",
    "backdate_class": "4DM-BACKDATE-REFUSE",
    "truth_score": "4DM-TRUTH-REFUSE",
    "lumen_panel": "4DM-LUMEN-REFUSE",
    "hash_required": "4DM-HASH-REQUIRED",
    "epistemic_invalid": "4DM-EPISTEMIC-INVALID",
    "honesty_refuse": "4DM-HONESTY-REFUSE",
    "noncommercial_refuse": "4DM-NONCOMMERCIAL-REFUSE",
    "time_invalid": "4DM-TIME-INVALID",
    "held_layer": "4DM-HELD-LAYER",
    "card_hash_mismatch": "4DM-HASH-MISMATCH",
}

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
# Signed ISO year: optional leading '-', 1 to 6 digits, optional -MM or -MM-DD (and optional time)
_SIGNED_ISO_RE = re.compile(
    r"^(?P<year>-?\d{1,6})(?:-(?P<month>\d{2})(?:-(?P<day>\d{2}))?)?(?:[T ].*)?$"
)
_FORBIDDEN_OUTPUT_KEYS = frozenset({"truth_score", "lumen_panel"})


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_signed_iso_epoch(value: Any) -> tuple[int, int, int]:
    """Parse an ISO date or signed BCE year (e.g. '-9999', '-009999-01-01', '1854-01-01').

    Returns a comparable (year, month, day) integer tuple.
    Raises CardError('4DM-TIME-INVALID', ...) on malformed input.
    """
    if isinstance(value, bool):
        raise CardError("4DM-TIME-INVALID", "epoch cannot be a boolean")
    if isinstance(value, int):
        return (value, 1, 1)
    if not isinstance(value, str) or not value.strip():
        raise CardError("4DM-TIME-INVALID", "epoch must be a non-empty ISO date or signed year")
    text = value.strip()
    m = _SIGNED_ISO_RE.match(text)
    if not m:
        raise CardError("4DM-TIME-INVALID", f"invalid signed ISO epoch: {text!r}")
    year = int(m.group("year"))
    month = int(m.group("month")) if m.group("month") else 1
    day = int(m.group("day")) if m.group("day") else 1
    if not (1 <= month <= 12) or not (1 <= day <= 31):
        raise CardError("4DM-TIME-INVALID", f"month/day out of range in epoch: {text!r}")
    return (year, month, day)


def format_signed_iso_year(year: int) -> str:
    """Format an integer year as signed ISO string (e.g. -9999 -> '-9999', 1854 -> '1854')."""
    if year < 0:
        return f"-{abs(year):04d}"
    return f"{year:04d}"


def _parse_utc_timestamp(text: str) -> datetime:
    if not isinstance(text, str) or not text.strip():
        raise CardError("4DM-TIME-INVALID", "timestamp must be a non-empty ISO-8601 UTC string")
    raw = text.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as err:
        raise CardError("4DM-TIME-INVALID", f"invalid ISO-8601 timestamp: {text!r}") from err
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _scan_forbidden_contract_keys(value: Any, path: str = "") -> None:
    if isinstance(value, dict):
        for key, inner in value.items():
            low = str(key).lower().strip()
            if low == "truth_score":
                raise CardError(
                    "4DM-TRUTH-REFUSE",
                    f"forbidden field {path}{key}: 4DMap never emits truth_score",
                )
            if low == "lumen_panel":
                raise CardError(
                    "4DM-LUMEN-REFUSE",
                    f"forbidden field {path}{key}: 4DMap never emits lumen_panel",
                )
            if low == "invent_mark" and inner:
                raise CardError(
                    "4DM-INVENT-REFUSE",
                    "invent_mark is refused: pin only what the cited source declares",
                )
            if low == "backdate_class" and inner:
                raise CardError(
                    "4DM-BACKDATE-REFUSE",
                    "backdate_class is refused: stamp Γ at ingest time and carry historic epoch on T",
                )
            _scan_forbidden_contract_keys(inner, f"{path}{key}.")
    elif isinstance(value, (list, tuple)):
        for i, inner in enumerate(value):
            _scan_forbidden_contract_keys(inner, f"{path}{i}.")


def _canonical_layer_card_payload(card: dict[str, Any]) -> dict[str, Any]:
    return {k: card[k] for k in sorted(card) if k != "card_hash"}


def layer_card_digest(card: dict[str, Any]) -> str:
    payload = _canonical_layer_card_payload(card)
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def validate_honesty_flags(obj: dict[str, Any]) -> None:
    for flag in ("installed", "engine_installed", "live"):
        if flag in obj and obj[flag] is not False:
            raise CardError(
                "4DM-HONESTY-REFUSE",
                f"{flag} must remain False; 4DMap does not claim live fabric or installed engines",
            )


def build_layer_card(
    *,
    layer: str,
    epistemic: str,
    source: dict[str, Any],
    t_axis: dict[str, Any],
    delta_axis: dict[str, Any] | None = None,
    gamma_axis: dict[str, Any] | None = None,
    pi_axis: dict[str, Any] | None = None,
    declared_at: str | None = None,
    fixture: bool = False,
    allow_non_commercial: bool = False,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build and fail-closed-verify a 4DM-CARD data-layer card."""
    if not isinstance(layer, str) or not layer.strip():
        raise CardError("4DM-LAYER-INVALID", "layer id must be a non-empty string")

    if epistemic not in EPISTEMIC_LADDER:
        raise CardError(
            "4DM-EPISTEMIC-INVALID",
            f"epistemic must be one of {EPISTEMIC_LADDER}, got {epistemic!r}",
        )

    if extra:
        _scan_forbidden_contract_keys(extra)
        validate_honesty_flags(extra)

    _scan_forbidden_contract_keys(source)
    _scan_forbidden_contract_keys(t_axis)
    if delta_axis is not None:
        _scan_forbidden_contract_keys(delta_axis)
    if gamma_axis is not None:
        _scan_forbidden_contract_keys(gamma_axis)
    if pi_axis is not None:
        _scan_forbidden_contract_keys(pi_axis)

    # Validate source block (fail-closed sha256 + commercial_ok filter)
    if not isinstance(source, dict):
        raise CardError("4DM-HASH-REQUIRED", "source block must be a dict with a 64-hex sha256")
    sha = str(source.get("sha256") or "").strip().lower()
    if not _SHA256_RE.match(sha):
        raise CardError(
            "4DM-HASH-REQUIRED",
            "no valid 64-hex sha256 content hash: no hash, no card",
        )
    if not source.get("name"):
        raise CardError("4DM-SOURCE-INVALID", "source.name is required")
    if not (source.get("url") or source.get("doi")):
        raise CardError("4DM-SOURCE-INVALID", "source.url or source.doi is required")
    if not source.get("license"):
        raise CardError("4DM-SOURCE-INVALID", "source.license is required")
    if "commercial_ok" not in source or not isinstance(source.get("commercial_ok"), bool):
        raise CardError("4DM-SOURCE-INVALID", "source.commercial_ok must be an explicit boolean")
    if source["commercial_ok"] is False and not allow_non_commercial:
        raise CardError(
            "4DM-NONCOMMERCIAL-REFUSE",
            "non-commercial-only dataset excluded by default (pass allow_non_commercial=True to opt in)",
        )

    # Validate T axis (supports signed ISO years for BCE like -9999 / -009999)
    if not isinstance(t_axis, dict):
        raise CardError("4DM-TIME-INVALID", "T axis must be a dict")
    precision = str(t_axis.get("precision") or "").strip()
    if not precision:
        raise CardError("4DM-TIME-INVALID", "T.precision is required")
    vf = t_axis.get("valid_from")
    vt = t_axis.get("valid_to")
    if vf is not None:
        vf_tuple = parse_signed_iso_epoch(vf)
    else:
        vf_tuple = None
    if vt is not None:
        vt_tuple = parse_signed_iso_epoch(vt)
    else:
        vt_tuple = None
    if vf_tuple is not None and vt_tuple is not None and vf_tuple > vt_tuple:
        raise CardError("4DM-TIME-INVALID", f"T.valid_from ({vf}) is after T.valid_to ({vt})")

    genesis_iso = declared_at or _utc_now_iso()
    genesis_dt = _parse_utc_timestamp(genesis_iso)

    # Validate Γ backdate rule: Γ class is stamped at ingest time (>= genesis);
    # historical epoch rides on T.
    norm_gamma: dict[str, Any] | None = None
    if gamma_axis is not None:
        if not isinstance(gamma_axis, dict):
            raise CardError("4DM-GAMMA-INVALID", "Γ axis must be a dict or None")
        norm_gamma = dict(gamma_axis)
        gamma_ts = norm_gamma.get("declared_at") or genesis_iso
        gamma_dt = _parse_utc_timestamp(str(gamma_ts))
        if gamma_dt < genesis_dt:
            raise CardError(
                "4DM-BACKDATE-REFUSE",
                "Γ.declared_at cannot precede card genesis; stamp Γ at ingest time and carry historic epoch on T",
            )
        norm_gamma["declared_at"] = str(gamma_ts)

    norm_source = {
        "name": str(source["name"]),
        "url": source.get("url"),
        "doi": source.get("doi"),
        "version": str(source.get("version") or "unversioned"),
        "license": str(source["license"]),
        "commercial_ok": bool(source["commercial_ok"]),
        "file": str(source.get("file") or ""),
        "sha256": sha,
    }

    card: dict[str, Any] = {
        "card": SCHEMA,
        "contract": LAYER_CONTRACT_SPEC,
        "author": AUTHOR,
        "layer": layer.strip(),
        "axes": {
            "T": {
                "valid_from": vf,
                "valid_to": vt,
                "precision": precision,
            },
            "Δ": delta_axis,
            "Γ": norm_gamma,
            "Π": pi_axis,
        },
        "epistemic": epistemic,
        "source": norm_source,
        "declared_at": genesis_iso,
        "fixture": bool(fixture),
        "installed": False,
        "engine_installed": False,
        "live": False,
    }

    scan_identity(card)
    scan_intent(card)
    card["card_hash"] = layer_card_digest(card)
    return card


def verify_layer_card(card: dict[str, Any], *, allow_non_commercial: bool = False) -> dict[str, Any]:
    """Fail-closed verification of a 4DM-CARD data-layer card."""
    if not isinstance(card, dict):
        raise CardError("4DM-CARD-INVALID", "card must be a dict")
    _scan_forbidden_contract_keys(card)
    validate_honesty_flags(card)
    scan_identity(card)
    scan_intent(card)

    if card.get("card") != SCHEMA:
        raise CardError("4DM-CARD-INVALID", f"card must be {SCHEMA}")
    if card.get("contract") != LAYER_CONTRACT_SPEC:
        raise CardError("4DM-CARD-INVALID", f"contract must be {LAYER_CONTRACT_SPEC}")

    axes = card.get("axes")
    if not isinstance(axes, dict) or "T" not in axes:
        raise CardError("4DM-CARD-INVALID", "axes.T is required")

    rebuilt = build_layer_card(
        layer=str(card.get("layer") or ""),
        epistemic=str(card.get("epistemic") or ""),
        source=card.get("source") if isinstance(card.get("source"), dict) else {},
        t_axis=axes.get("T") if isinstance(axes.get("T"), dict) else {},
        delta_axis=axes.get("Δ"),
        gamma_axis=axes.get("Γ"),
        pi_axis=axes.get("Π"),
        declared_at=str(card.get("declared_at") or ""),
        fixture=bool(card.get("fixture", False)),
        allow_non_commercial=allow_non_commercial,
    )
    expected = layer_card_digest(card)
    given = str(card.get("card_hash") or "")
    if not given or given != expected or given != rebuilt["card_hash"]:
        raise CardError("4DM-HASH-MISMATCH", "card_hash does not match canonical payload")
    return {
        "ok": True,
        "verified": True,
        "card_hash": expected,
        "layer": card["layer"],
        "epistemic": card["epistemic"],
        "fixture": bool(card.get("fixture", False)),
        "installed": False,
        "engine_installed": False,
        "live": False,
    }


def build_layer_span(
    card_from: dict[str, Any],
    card_to: dict[str, Any],
    *,
    kind: str = "epoch_diff",
    basis: str = "declared_pins",
    allow_non_commercial: bool = False,
) -> dict[str, Any]:
    """Create a declared Δ span linking two already-verified epoch cards."""
    v1 = verify_layer_card(card_from, allow_non_commercial=allow_non_commercial)
    v2 = verify_layer_card(card_to, allow_non_commercial=allow_non_commercial)
    if card_from["layer"] != card_to["layer"]:
        raise CardError("4DM-SPAN-MISMATCH", "span cards must belong to the same layer")
    t1 = card_from["axes"]["T"].get("valid_from")
    t2 = card_to["axes"]["T"].get("valid_from")
    if t1 is not None and t2 is not None:
        if parse_signed_iso_epoch(t1) > parse_signed_iso_epoch(t2):
            raise CardError("4DM-TIME-INVALID", "span card_from epoch is after card_to epoch")
    span = {
        "kind": "4DM-LAYER-SPAN",
        "contract": LAYER_CONTRACT_SPEC,
        "op": FRAG_OPS_MAP["ops"]["span_change"],
        "layer": card_from["layer"],
        "from_hash": v1["card_hash"],
        "to_hash": v2["card_hash"],
        "axes": {
            "T": {"from": t1, "to": t2},
            "Δ": {"kind": kind, "basis": basis},
        },
        "infilled": False,
        "installed": False,
        "engine_installed": False,
        "live": False,
    }
    span["span_hash"] = hashlib.sha256(
        json.dumps(span, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return span


def build_layer_gap(
    layer: str,
    query_epoch: str | int,
    *,
    reason: str | None = None,
    valid_from: str | None = None,
    valid_to: str | None = None,
    held: bool = False,
) -> dict[str, Any]:
    """Record an explicit ABSENT / Π-EMPTY gap; 4DMap never infills empty eras."""
    parsed = parse_signed_iso_epoch(query_epoch)
    iso_year = format_signed_iso_year(parsed[0])
    default_reason = (
        f"Layer {layer} is held (redistribution barred); no public data pinned."
        if held
        else f"No source record covers {layer} at epoch {query_epoch}; drawn as empty (Π-EMPTY), never infilled."
    )
    return {
        "kind": "4DM-LAYER-GAP",
        "contract": LAYER_CONTRACT_SPEC,
        "op": FRAG_OPS_MAP["ops"]["record_gap"],
        "absence_op": FRAG_OPS_MAP["ops"]["absence_lens"],
        "layer": layer,
        "query_epoch": str(query_epoch),
        "query_year": parsed[0],
        "query_iso_year": iso_year,
        "valid_from": valid_from,
        "valid_to": valid_to,
        "epistemic": "ABSENT",
        "pi": PI_EMPTY,
        "held": bool(held),
        "infilled": False,
        "reason": reason or default_reason,
        "installed": False,
        "engine_installed": False,
        "live": False,
    }


# ---------------------------------------------------------------------------
# Phase 1 MVP Layers (STAC-style catalog, zero spend, keyless)
# ---------------------------------------------------------------------------

PHASE1_LAYERS: tuple[dict[str, Any], ...] = (
    {
        "id": "base.natural_earth",
        "title": "Natural Earth Base",
        "phase": 1,
        "status": "AVAILABLE",
        "held": False,
        "snapshot": True,
        "epistemic": "OBSERVED",
        "epistemic_note": "Modern reference snapshot of coastlines, land, and borders.",
        "axes": {
            "T": {"valid_from": None, "valid_to": None, "precision": "snapshot"},
            "Δ": None,
            "Γ": {"scheme": "natural_earth_feature_class", "classes": ["coastline", "land", "border"]},
            "Π": None,
        },
        "source": {
            "name": "Natural Earth",
            "url": "https://www.naturalearthdata.com/",
            "doi": None,
            "version": "1:10m / 1:50m / 1:110m",
            "license": "Public domain",
            "commercial_ok": True,
            "access": "Shapefiles / GeoJSON / PMTiles",
        },
        "coverage": {
            "spatial": "global",
            "resolution": "1:10m, 1:50m, 1:110m",
            "cadence": "Occasional releases (snapshot)",
        },
    },
    {
        "id": "relief.gebco_2026",
        "title": "GEBCO Depth & Height (Bathymetry / Elevation)",
        "phase": 1,
        "status": "AVAILABLE",
        "held": False,
        "snapshot": True,
        "epistemic": "OBSERVED",
        "epistemic_note": "Modern bathymetry/elevation grid series (2019-2026); yearly grids reflect improved mapping, not historical terrain change.",
        "axes": {
            "T": {"valid_from": "2019-01-01", "valid_to": "2026-12-31", "precision": "year"},
            "Δ": {"kind": "release_revision", "basis": "GEBCO annual grid release diff"},
            "Γ": {"scheme": "GEBCO_TID", "description": "Source type from the GEBCO Type Identifier (TID) grid"},
            "Π": None,
        },
        "source": {
            "name": "GEBCO_2026 Grid + TID Grid",
            "url": "https://www.gebco.net/data-products/gridded-bathymetry-data",
            "wms_url": "https://wms.gebco.net/mapserv",
            "doi": None,
            "version": "GEBCO_2026 (2019-2026 series)",
            "license": "Free; GEBCO terms of use (attribution required)",
            "commercial_ok": True,
            "access": "netCDF, GeoTIFF, WMS, OPeNDAP",
        },
        "coverage": {
            "spatial": "global",
            "resolution": "15 arc-second",
            "cadence": "Annual grid release",
        },
    },
    {
        "id": "ocean.sst.ersst5",
        "title": "NOAA ERSST v5 Sea Surface Temperature",
        "phase": 1,
        "status": "AVAILABLE",
        "held": False,
        "snapshot": False,
        "epistemic": "RECONSTRUCTED",
        "epistemic_note": "Observations plus statistical infill from Jan 1854; earlier eras stay ABSENT (Π-EMPTY).",
        "axes": {
            "T": {"valid_from": "1854-01-01", "valid_to": "2026-12-31", "precision": "month"},
            "Δ": {"kind": "anomaly", "basis": "climatology stated by NOAA ERSST v5"},
            "Γ": {"scheme": "surface_state", "classes": ["open_water", "sea_ice"]},
            "Π": None,
        },
        "source": {
            "name": "NOAA ERSST v5",
            "url": "https://www.ncei.noaa.gov/products/extended-reconstructed-sst",
            "doi": "10.7289/V5T72FNM",
            "version": "v5",
            "license": "NOAA free open data",
            "commercial_ok": True,
            "access": "Monthly netCDF, ERDDAP",
        },
        "coverage": {
            "spatial": "global ocean",
            "resolution": "2 degree grid",
            "cadence": "Monthly from 1854-01",
        },
    },
    {
        "id": "population.hyde33",
        "title": "HYDE 3.3 Population & Land Use (10,000 BCE - Present)",
        "phase": 1,
        "status": "AVAILABLE",
        "held": False,
        "snapshot": False,
        "epistemic": "MODELED",
        "epistemic_note": "Estimated from proxies and historical models at 5 arc-min; never shown as observed counts.",
        "axes": {
            "T": {"valid_from": "-9999-01-01", "valid_to": "2025-12-31", "precision": "millennium_to_year"},
            "Δ": {"kind": "epoch_growth", "basis": "between-epoch modeled population and land-use change"},
            "Γ": {"scheme": "hyde_land_use", "classes": ["urban", "rural", "cropland", "pasture", "built_up"]},
            "Π": None,
        },
        "source": {
            "name": "HYDE 3.3",
            "url": "https://doi.org/10.24416/uu01-aezzit",
            "doi": "10.24416/uu01-aezzit",
            "version": "3.3",
            "license": "CC BY 4.0",
            "commercial_ok": True,
            "access": "Yoda DOI download, ASCII grids",
        },
        "coverage": {
            "spatial": "global land",
            "resolution": "5 arc-min",
            "cadence": "Millennial early, centennial/decadal mid, annual recent",
        },
    },
    {
        "id": "paths.flights",
        "title": "Flight Tracks (Held)",
        "phase": 1,
        "status": "HELD",
        "held": True,
        "snapshot": False,
        "epistemic": "ABSENT",
        "epistemic_note": "Held: OpenSky Network restricts archive access to approved non-profit researchers and bars redistribution. Drawn as Π-EMPTY.",
        "axes": {
            "T": {"valid_from": "2013-01-01", "valid_to": None, "precision": "second"},
            "Δ": {"kind": "altitude_heading_change", "basis": "state vector delta (held)"},
            "Γ": {"scheme": "aircraft_class", "description": "held"},
            "Π": {"kind": "flight_walk", "status": PI_EMPTY},
        },
        "source": {
            "name": "OpenSky Network",
            "url": "https://opensky-network.org/about/terms-of-use",
            "doi": None,
            "version": "held",
            "license": "Non-profit research only; no redistribution",
            "commercial_ok": False,
            "access": "HELD (redistribution barred)",
        },
        "coverage": {
            "spatial": "global (held)",
            "resolution": "per state vector (held)",
            "cadence": "HELD",
        },
    },
)


def list_phase1_catalog(
    *,
    include_held: bool = True,
    include_non_commercial: bool = False,
) -> dict[str, Any]:
    """Return a deterministic STAC-style Phase 1 data-layer catalog."""
    layers: list[dict[str, Any]] = []
    for entry in PHASE1_LAYERS:
        if entry["held"] and not include_held:
            continue
        # Held entries are always surfaced as HELD/ABSENT when include_held=True;
        # non-held non-commercial datasets are filtered out unless opted in.
        if not entry["held"] and not entry["source"]["commercial_ok"] and not include_non_commercial:
            continue
        layers.append(json.loads(json.dumps(entry)))
    return {
        "ok": True,
        "type": "Catalog",
        "stac_version": "1.0.0",
        "contract": LAYER_CONTRACT_SPEC,
        "author": AUTHOR,
        "epistemic_ladder": list(EPISTEMIC_LADDER),
        "fraggate": FRAG_OPS_MAP,
        "zero_spend": True,
        "commercial_filter_default": True,
        "installed": False,
        "engine_installed": False,
        "live": False,
        "layers": layers,
    }


def evaluate_layers_at_epoch(
    epoch: str | int,
    *,
    layer_ids: list[str] | tuple[str, ...] | None = None,
    include_held: bool = True,
    include_non_commercial: bool = False,
) -> dict[str, Any]:
    """Evaluate Phase 1 layers at a given epoch T (including signed BCE years).

    Layers before their start epoch (or HELD layers) never infill — they return
    active=False, epistemic='ABSENT', pi='Π-EMPTY', and a structured gap record.
    """
    query_tuple = parse_signed_iso_epoch(epoch)
    catalog = list_phase1_catalog(
        include_held=include_held,
        include_non_commercial=include_non_commercial,
    )
    wanted = set(layer_ids) if layer_ids is not None else None

    results: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    for layer in catalog["layers"]:
        lid = layer["id"]
        if wanted is not None and lid not in wanted:
            continue
        t_cfg = layer["axes"]["T"]
        vf = t_cfg.get("valid_from")
        vt = t_cfg.get("valid_to")

        if layer["held"]:
            gap = build_layer_gap(lid, epoch, valid_from=vf, valid_to=vt, held=True)
            gaps.append(gap)
            results.append(
                {
                    "id": lid,
                    "title": layer["title"],
                    "active": False,
                    "held": True,
                    "epistemic": "ABSENT",
                    "pi": PI_EMPTY,
                    "infilled": False,
                    "gap": gap,
                }
            )
            continue

        out_of_range = False
        if vf is not None and query_tuple < parse_signed_iso_epoch(vf):
            out_of_range = True
        if vt is not None and query_tuple > parse_signed_iso_epoch(vt):
            out_of_range = True

        if out_of_range:
            gap = build_layer_gap(lid, epoch, valid_from=vf, valid_to=vt, held=False)
            gaps.append(gap)
            results.append(
                {
                    "id": lid,
                    "title": layer["title"],
                    "active": False,
                    "held": False,
                    "epistemic": "ABSENT",
                    "pi": PI_EMPTY,
                    "infilled": False,
                    "gap": gap,
                }
            )
        else:
            results.append(
                {
                    "id": lid,
                    "title": layer["title"],
                    "active": True,
                    "held": False,
                    "snapshot": bool(layer.get("snapshot", False)),
                    "epistemic": layer["epistemic"],
                    "epistemic_note": layer["epistemic_note"],
                    "axes": layer["axes"],
                    "source": layer["source"],
                    "infilled": False,
                    "gap": None,
                }
            )

    return {
        "ok": True,
        "contract": LAYER_CONTRACT_SPEC,
        "epoch": str(epoch),
        "epoch_year": query_tuple[0],
        "epoch_iso_year": format_signed_iso_year(query_tuple[0]),
        "layers": results,
        "gaps": gaps,
        "infilled": False,
        "installed": False,
        "engine_installed": False,
        "live": False,
    }


def _fixture_sha256(tag: str) -> str:
    return hashlib.sha256(f"4DM-FIXTURE:{LAYER_CONTRACT_SPEC}:{tag}".encode("utf-8")).hexdigest()


def phase1_fixture_cards(declared_at: str = "2026-12-18T00:00:00Z") -> list[dict[str, Any]]:
    """Return deterministic offline test fixture cards for the 4 Phase 1 MVP layers.

    Every card is explicitly marked fixture=True; hashes are deterministic fixture
    digests and never claim to be live upstream download hashes.
    """
    return [
        build_layer_card(
            layer="base.natural_earth",
            epistemic="OBSERVED",
            t_axis={"valid_from": None, "valid_to": None, "precision": "snapshot"},
            gamma_axis={"class": "coastline_land_borders", "scheme": "natural_earth_feature_class", "declared_at": declared_at},
            source={
                "name": "Natural Earth",
                "url": "https://www.naturalearthdata.com/",
                "version": "1:110m-fixture",
                "license": "Public domain",
                "commercial_ok": True,
                "file": "ne_110m_land.fixture.geojson",
                "sha256": _fixture_sha256("base.natural_earth"),
            },
            declared_at=declared_at,
            fixture=True,
        ),
        build_layer_card(
            layer="relief.gebco_2026",
            epistemic="OBSERVED",
            t_axis={"valid_from": "2026-01-01", "valid_to": "2026-12-31", "precision": "year"},
            delta_axis={"kind": "release_revision", "basis": "GEBCO annual grid release"},
            gamma_axis={"class": "tid_source_type", "scheme": "GEBCO_TID", "declared_at": declared_at},
            source={
                "name": "GEBCO_2026 Grid + TID Grid",
                "url": "https://www.gebco.net/data-products/gridded-bathymetry-data",
                "version": "GEBCO_2026-fixture",
                "license": "Free; GEBCO terms of use",
                "commercial_ok": True,
                "file": "GEBCO_2026_sub_ice_topo.fixture.nc",
                "sha256": _fixture_sha256("relief.gebco_2026"),
            },
            declared_at=declared_at,
            fixture=True,
        ),
        build_layer_card(
            layer="ocean.sst.ersst5",
            epistemic="RECONSTRUCTED",
            t_axis={"valid_from": "1854-01-01", "valid_to": "1854-01-31", "precision": "month"},
            delta_axis={"kind": "anomaly", "basis": "climatology stated by NOAA ERSST v5"},
            gamma_axis={"class": "open_water", "scheme": "surface_state", "declared_at": declared_at},
            source={
                "name": "NOAA ERSST v5",
                "url": "https://www.ncei.noaa.gov/products/extended-reconstructed-sst",
                "doi": "10.7289/V5T72FNM",
                "version": "v5-fixture",
                "license": "NOAA free open data",
                "commercial_ok": True,
                "file": "ersst.v5.185401.fixture.nc",
                "sha256": _fixture_sha256("ocean.sst.ersst5.185401"),
            },
            declared_at=declared_at,
            fixture=True,
        ),
        build_layer_card(
            layer="population.hyde33",
            epistemic="MODELED",
            t_axis={"valid_from": "-9999-01-01", "valid_to": "-9999-12-31", "precision": "millennium"},
            delta_axis={"kind": "epoch_growth", "basis": "HYDE 3.3 modeled epoch baseline"},
            gamma_axis={"class": "rural_cropland_pasture", "scheme": "hyde_land_use", "declared_at": declared_at},
            source={
                "name": "HYDE 3.3",
                "url": "https://doi.org/10.24416/uu01-aezzit",
                "doi": "10.24416/uu01-aezzit",
                "version": "3.3-fixture",
                "license": "CC BY 4.0",
                "commercial_ok": True,
                "file": "popc_10000BC.fixture.asc",
                "sha256": _fixture_sha256("population.hyde33.-9999"),
            },
            declared_at=declared_at,
            fixture=True,
        ),
    ]
