"""4DM-LAYER-CONTRACT-2.0: 128 layers across 16 domains, 16 meta-pattern functions.

Defaults: enabled=false; status=ABSENT or HELD until licensed and tested.
A layer is not live merely because a provider or switch is present.

Author: Aziel Eliab only.
"""

from __future__ import annotations

from typing import Any

from ..card import CardError

SPEC = "4DM-LAYER-CONTRACT-2.0"

DOMAINS = (
    ("CIV", "Civilization & governance"),
    ("ECO", "Economics & commerce"),
    ("AGR", "Agriculture & resources"),
    ("HLT", "Human health & biology"),
    ("SOC", "Society & religion"),
    ("SAF", "Crime & public safety"),
    ("TRN", "Transportation & infrastructure"),
    ("ENV", "Earth & environment"),
    ("AST", "Astronomy & space"),
    ("BIO", "Biology & evolution"),
    ("PSY", "Human behavior & psychology"),
    ("INF", "Information & knowledge"),
    ("INS", "Institutions & networks"),
    ("PHY", "Physical Earth systems"),
    ("IND", "Industry & material systems"),
    ("ARC", "Human development & archaeology"),
)

_LABELS = {
    "CIV": [
        "Politics", "Government", "Leadership", "Law and legislation", "Country boundaries",
        "Diplomacy", "Wars and conflicts", "Assassinations",
    ],
    "ECO": [
        "Economics", "Sovereign debt", "Currency", "Trade", "Tariffs", "Taxation",
        "Employment", "Business and industry",
    ],
    "AGR": [
        "Agriculture", "Crop production", "Livestock", "Food distribution",
        "Famine and food security", "Water resources", "Natural resources", "Energy production",
    ],
    "HLT": [
        "Public health", "Disease prevalence", "Epidemics", "Lifespan and life expectancy",
        "Birth rates", "Mortality rates", "Nutrition", "Medical advancement",
    ],
    "SOC": [
        "Religious development", "Religious movements and schisms", "Culture", "Language evolution",
        "Education and literacy", "Demographics", "Migration", "Social movements",
    ],
    "SAF": [
        "Crime trends", "Organized crime prevalence", "Terrorism trends", "Corruption",
        "Civil unrest", "Human rights", "Incarceration", "Law enforcement policy",
    ],
    "TRN": [
        "Shipping routes", "Flight networks", "Highways", "Railways", "Trade corridors",
        "Urban development", "Communication networks", "Technology and invention",
    ],
    "ENV": [
        "Climate", "Weather", "Natural disasters", "Geological activity", "Oceanography",
        "Environmental pollution", "Land use and deforestation", "Biodiversity",
    ],
    "AST": [
        "Solar activity", "Planetary cycles", "Lunar cycles", "Eclipses", "Meteor impacts",
        "Geomagnetic storms", "Cosmic radiation", "Space exploration",
    ],
    "BIO": [
        "Species evolution", "Species extinction", "Animal migration", "Genetic diversity",
        "Invasive species", "Ecosystem succession", "Pollination networks", "Pathogen evolution",
    ],
    "PSY": [
        "Collective behavior", "Public sentiment", "Consumer behavior", "Social trust",
        "Behavioral adaptation", "Psychological health", "Population-level risk perception",
        "Generational value changes",
    ],
    "INF": [
        "Information propagation", "Media coverage", "Misinformation trends", "Scientific discoveries",
        "Historical manuscript transmission", "Knowledge preservation and loss",
        "Internet development", "Communication technology adoption",
    ],
    "INS": [
        "Institutional formation and collapse", "Corporate ownership", "Financial networks",
        "International alliances", "Religious institutions", "Education institutions",
        "Supply chain networks", "Humanitarian organizations",
    ],
    "PHY": [
        "Tectonic plate movement", "Geomagnetic field changes", "Groundwater systems",
        "Atmospheric circulation", "Glacial development", "Sea-level changes",
        "Soil composition and erosion", "Geothermal activity",
    ],
    "IND": [
        "Manufacturing capacity", "Material consumption", "Mining activity", "Waste generation",
        "Recycling infrastructure", "Construction patterns", "Industrial automation",
        "Infrastructure degradation",
    ],
    "ARC": [
        "Ancient settlements", "Archaeological discoveries", "Civilization formation and collapse",
        "Human ancestry and dispersal", "Historical architecture", "Artifact distribution",
        "Writing system development", "Historical population density",
    ],
}

HELD_LAYERS = frozenset({"TRN-02"})  # flights held pending rights


def _build_layers() -> tuple[dict[str, Any], ...]:
    rows = []
    for code, domain in DOMAINS:
        labels = _LABELS[code]
        if len(labels) != 8:
            raise RuntimeError(f"{code} must have 8 layers")
        for i, label in enumerate(labels, start=1):
            lid = f"{code}-{i:02d}"
            held = lid in HELD_LAYERS
            rows.append(
                {
                    "id": lid,
                    "domain": code,
                    "domain_label": domain,
                    "label": label,
                    "enabled": False,
                    "status": "HELD" if held else "ABSENT",
                    "live": False,
                    "epistemic": "ABSENT",
                    "coverage": None,
                }
            )
    return tuple(rows)


LAYERS = _build_layers()
LAYER_BY_ID = {row["id"]: row for row in LAYERS}

META_PATTERNS = (
    {"id": "MP-01", "name": "Genesis", "guard": "Not actual origin if earlier data missing; left-censored."},
    {"id": "MP-02", "name": "Growth", "guard": "Same statistic, units, sample definition; intervals."},
    {"id": "MP-03", "name": "Decay", "guard": "Coverage drop not true disappearance."},
    {"id": "MP-04", "name": "Migration", "guard": "Comparable geometry, no personal tracking."},
    {"id": "MP-05", "name": "Recurrence", "guard": "Search-aware null, minimum cycles and holdout."},
    {"id": "MP-06", "name": "Mutation", "guard": "Feature/version and scale frozen; no semantic claims."},
    {"id": "MP-07", "name": "Convergence", "guard": "Lineage independence and matched windows."},
    {"id": "MP-08", "name": "Divergence", "guard": "Uncertainty/coverage and confounder checks."},
    {"id": "MP-09", "name": "Absence", "guard": "Reporting coverage required; absence of data ≠ event absence."},
    {"id": "MP-10", "name": "Contradiction", "guard": "Retain conflicting records; no winner by popularity."},
    {"id": "MP-11", "name": "Cascade", "guard": "No causal attribution or tactical attack prediction."},
    {"id": "MP-12", "name": "Failure", "guard": "Include all trials; no cherry-picking or reclassification."},
    {"id": "MP-13", "name": "Reversal", "guard": "Uncertainty and threshold predeclared; not noise."},
    {"id": "MP-14", "name": "Persistence", "guard": "Left/right censoring; missing intervals break or flag."},
    {"id": "MP-15", "name": "Scale", "guard": "Ecological fallacy and modifiable area-unit warnings."},
    {"id": "MP-16", "name": "Independence", "guard": "Held-out validation; null family and multiplicity."},
)


def layer_list(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    domain = payload.get("domain")
    rows = [dict(row) for row in LAYERS if not domain or row["domain"] == domain]
    return {
        "ok": True,
        "op": "mesh_layer_list",
        "spec": SPEC,
        "domains": [{"id": d, "label": lab} for d, lab in DOMAINS],
        "layers": rows,
        "n": len(rows),
        "meta_patterns": [dict(m) for m in META_PATTERNS],
        "enabled_default": False,
        "note": "Unknown or unlicensed layers stay ABSENT or HELD. Toggles never fabricate maps.",
    }


def layer_status(payload: dict[str, Any]) -> dict[str, Any]:
    lid = str(payload.get("layer_id") or payload.get("id") or "")
    row = LAYER_BY_ID.get(lid)
    if not row:
        raise CardError("LAYER_REFUSE", f"unknown layer {lid}")
    return {
        "ok": True,
        "op": "mesh_layer_status",
        "layer": dict(row),
        "coverage": row["coverage"],
        "epistemic": row["epistemic"],
        "live": False,
    }


def registry_ids() -> dict[str, Any]:
    ids = [row["id"] for row in LAYERS]
    mids = [m["id"] for m in META_PATTERNS]
    return {
        "layers": ids,
        "meta": mids,
        "unique_layers": len(set(ids)) == 128,
        "unique_meta": len(set(mids)) == 16,
        "n_layers": len(ids),
        "n_meta": len(mids),
    }
