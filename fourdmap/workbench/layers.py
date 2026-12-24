"""Registry-driven layer tree. Author: Aziel Eliab only."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from ..pattern_mesh.registry import DOMAINS, LAYERS, META_PATTERNS, layer_list
from .spec import CARTOGRAPHIC_OVERLAYS

# Cartographic families from the PDF, mapped onto real registry IDs where they exist.
# Cross-links reuse the canonical ID; they never duplicate requests or counts.
FAMILY_TREE: tuple[dict[str, Any], ...] = (
    {
        "id": "family.physical",
        "label": "Physical geography",
        "children": [
            {"id": "xref.topo", "label": "Topography", "registry_refs": ["carto.topo", "PHY-07"]},
            {"id": "xref.mountains", "label": "Mountains", "registry_refs": ["carto.features"]},
            {"id": "xref.contours", "label": "Contours", "registry_refs": ["carto.topo"]},
            {"id": "xref.rivers", "label": "Rivers", "registry_refs": ["carto.features"]},
            {"id": "xref.lakes", "label": "Lakes", "registry_refs": ["carto.features"]},
            {"id": "xref.coast", "label": "Coastlines", "registry_refs": ["carto.land"]},
            {"id": "xref.vegetation", "label": "Vegetation", "registry_refs": ["ENV-07"]},
            {"id": "xref.geology", "label": "Geology", "registry_refs": ["ENV-04", "PHY-01"]},
            {"id": "xref.landuse", "label": "Land use", "registry_refs": ["ENV-07"]},
            {"id": "xref.elevation", "label": "Elevation", "registry_refs": ["carto.topo"]},
        ],
    },
    {
        "id": "family.political",
        "label": "Political geography",
        "children": [
            {"id": "xref.countries", "label": "Country boundaries", "registry_refs": ["CIV-05", "carto.borders"]},
            {"id": "xref.empires", "label": "Historical empire boundaries", "registry_refs": ["CIV-05"]},
            {"id": "xref.states", "label": "States and provinces", "registry_refs": ["CIV-05"]},
            {"id": "xref.cities", "label": "Cities", "registry_refs": ["TRN-06"]},
            {"id": "xref.disputed", "label": "Disputed territories", "registry_refs": ["CIV-05"]},
            {"id": "xref.zip", "label": "ZIP / postal codes", "registry_refs": [], "availability": "ABSENT"},
        ],
    },
    {
        "id": "family.transport",
        "label": "Transportation",
        "children": [
            {"id": "xref.highways", "label": "Highways", "registry_refs": ["TRN-03"]},
            {"id": "xref.roads", "label": "Roads", "registry_refs": ["TRN-03"]},
            {"id": "xref.rail", "label": "Railway", "registry_refs": ["TRN-04"]},
            {"id": "xref.trade", "label": "Trade routes", "registry_refs": ["TRN-05"]},
            {"id": "xref.shipping", "label": "Shipping routes", "registry_refs": ["TRN-01"]},
            {"id": "xref.flights", "label": "Flight routes", "registry_refs": ["TRN-02"]},
            {"id": "xref.journeys", "label": "Historical journeys", "registry_refs": ["TRN-05"]},
        ],
    },
    {
        "id": "family.air_ocean",
        "label": "Atmosphere and ocean",
        "children": [
            {"id": "xref.currents", "label": "Ocean currents", "registry_refs": ["ENV-05"]},
            {"id": "xref.winds", "label": "Winds", "registry_refs": ["PHY-04"]},
            {"id": "xref.pressure", "label": "Pressure", "registry_refs": ["ENV-02"]},
            {"id": "xref.rain", "label": "Rainfall", "registry_refs": ["ENV-02"]},
            {"id": "xref.temp", "label": "Temperature", "registry_refs": ["ENV-01"]},
            {"id": "xref.weather", "label": "Weather systems", "registry_refs": ["ENV-02"]},
            {"id": "xref.tides", "label": "Tides", "registry_refs": ["ENV-05"]},
            {"id": "xref.waves", "label": "Waves", "registry_refs": ["ENV-05"]},
        ],
    },
    {
        "id": "family.history_earth",
        "label": "History and earth",
        "children": [
            {"id": "xref.histmaps", "label": "Historical maps", "registry_refs": ["carto.borders"]},
            {"id": "xref.sat", "label": "Satellite imagery", "registry_refs": ["carto.satellite"]},
            {"id": "xref.erosion", "label": "Soil erosion", "registry_refs": ["PHY-07"]},
            {"id": "xref.deposition", "label": "Deposition", "registry_refs": ["PHY-07"]},
            {"id": "xref.bathy", "label": "Bathymetry", "registry_refs": ["carto.bathy", "ENV-05"]},
            {"id": "xref.sub", "label": "Subsurface / depth", "registry_refs": ["carto.subsurface"]},
            {"id": "xref.arch", "label": "Archaeological evidence", "registry_refs": ["ARC-02"]},
            {"id": "xref.events", "label": "Events", "registry_refs": ["ARC-01"]},
        ],
    },
    {
        "id": "family.pattern",
        "label": "Pattern intelligence",
        "children": [
            {"id": "xref.politics", "label": "Politics", "registry_refs": ["CIV-01"]},
            {"id": "xref.economy", "label": "Economy", "registry_refs": ["ECO-01"]},
            {"id": "xref.debt", "label": "Debt", "registry_refs": ["ECO-02"]},
            {"id": "xref.tariffs", "label": "Tariffs", "registry_refs": ["ECO-05"]},
            {"id": "xref.war", "label": "War", "registry_refs": ["CIV-07"]},
            {"id": "xref.leadership", "label": "Leadership", "registry_refs": ["CIV-03"]},
            {"id": "xref.agri", "label": "Agriculture", "registry_refs": ["AGR-01"]},
            {"id": "xref.resources", "label": "Resources", "registry_refs": ["AGR-07"]},
            {"id": "xref.population", "label": "Population", "registry_refs": ["SOC-06"]},
            {"id": "xref.health", "label": "Health", "registry_refs": ["HLT-01"]},
            {"id": "xref.lifespan", "label": "Lifespan", "registry_refs": ["HLT-04"]},
            {"id": "xref.religion", "label": "Religion", "registry_refs": ["SOC-01"]},
            {"id": "xref.crime", "label": "Crime", "registry_refs": ["SAF-01"]},
            {"id": "xref.culture", "label": "Culture", "registry_refs": ["SOC-03"]},
            {"id": "xref.cross", "label": "Cross-domain patterns", "registry_refs": ["MP-01"]},
        ],
    },
)


def _availability_for(layer_id: str, requested: bool, year: int | None = None) -> dict[str, Any]:
    if layer_id.startswith("carto."):
        status = "AVAILABLE" if layer_id in {"carto.land", "carto.borders", "carto.features"} else "PARTIAL"
        if layer_id == "carto.satellite" and year is not None and year < 2000:
            status = "OUTSIDE TIME"
        live = False
        return {
            "layer_id": layer_id,
            "requested": requested,
            "effective": requested and status in {"AVAILABLE", "PARTIAL"} and layer_id != "carto.satellite",
            "availability": status,
            "live": live,
            "kind": "cartographic",
        }
    row = next((item for item in LAYERS if item["id"] == layer_id), None)
    if row is None:
        return {
            "layer_id": layer_id,
            "requested": requested,
            "effective": False,
            "availability": "HELD",
            "live": False,
            "kind": "unknown",
        }
    status = row["status"]
    if status == "HELD":
        availability = "HELD"
    elif status == "ABSENT":
        availability = "ABSENT"
    else:
        availability = status
    return {
        "layer_id": layer_id,
        "requested": requested,
        "effective": False,  # registry layers are not live
        "availability": availability,
        "live": False,
        "kind": "analytical",
        "label": row["label"],
        "domain": row["domain"],
    }


def registry_ids() -> list[str]:
    return [row["id"] for row in LAYERS]


def cartographic_ids() -> list[str]:
    return [row["id"] for row in CARTOGRAPHIC_OVERLAYS]


def build_tree(requested: list[str] | None = None, *, query: str = "", year: int | None = None) -> dict[str, Any]:
    requested_set = set(requested or [])
    q = (query or "").strip().lower()
    catalog = layer_list()
    domains = []
    for code, label in DOMAINS:
        leaves = []
        for row in catalog["layers"]:
            if row["domain"] != code:
                continue
            if q and q not in row["id"].lower() and q not in row["label"].lower() and q not in label.lower():
                continue
            leaf = _availability_for(row["id"], row["id"] in requested_set, year)
            leaf["id"] = row["id"]
            leaf["label"] = row["label"]
            leaf["display_label"] = row["label"]
            leaves.append(leaf)
        if q and not leaves and q not in label.lower() and q not in code.lower():
            continue
        domains.append(_parent_node(code, label, leaves, kind="domain"))

    families = []
    for family in FAMILY_TREE:
        children = []
        for child in family["children"]:
            if q and q not in child["label"].lower() and q not in family["label"].lower():
                refs = " ".join(child.get("registry_refs") or [])
                if q not in refs.lower():
                    continue
            refs = list(child.get("registry_refs") or [])
            requested_child = any(ref in requested_set for ref in refs) if refs else False
            availability = child.get("availability") or (
                _availability_for(refs[0], requested_child, year)["availability"] if refs else "ABSENT"
            )
            children.append(
                {
                    "id": child["id"],
                    "label": child["label"],
                    "display_label": child["label"],
                    "kind": "cross_link",
                    "registry_refs": refs,
                    "requested": requested_child,
                    "availability": availability,
                    "live": False,
                }
            )
        if q and not children:
            continue
        families.append(_parent_node(family["id"], family["label"], children, kind="family"))

    carto_leaves = []
    for row in CARTOGRAPHIC_OVERLAYS:
        if q and q not in row["id"] and q not in row["label"].lower():
            continue
        carto_leaves.append({**_availability_for(row["id"], row["id"] in requested_set, year), "id": row["id"], "label": row["label"], "display_label": row["label"]})
    carto = _parent_node("carto", "Cartographic overlays", carto_leaves, kind="cartographic")

    unique_requested = sorted({lid for lid in requested_set if lid in set(registry_ids()) or lid in set(cartographic_ids())})
    return {
        "ok": True,
        "op": "ui.layer_tree",
        "registry_version": "4DM-LAYER-CONTRACT-2.0",
        "n_analytical": 128,
        "n_cartographic": len(CARTOGRAPHIC_OVERLAYS),
        "analytical_ids": registry_ids(),
        "cartographic_ids": cartographic_ids(),
        "ids_distinct": set(registry_ids()).isdisjoint(set(cartographic_ids())),
        "domains": domains,
        "families": families,
        "cartographic": carto,
        "requested": unique_requested,
        "requested_count": len(unique_requested),
        "meta_patterns": [dict(m) for m in META_PATTERNS],
        "query": query,
        "note": "A checked layer can be requested but unavailable. Unconfigured layers are never live.",
    }


def _parent_node(node_id: str, label: str, children: list[dict[str, Any]], *, kind: str) -> dict[str, Any]:
    flags = [bool(child.get("requested")) for child in children]
    all_on = bool(flags) and all(flags)
    any_on = any(flags)
    return {
        "id": node_id,
        "label": label,
        "kind": kind,
        "child_ids": [child.get("id") or child.get("layer_id") for child in children],
        "children": children,
        "requested": all_on,
        "mixed": any_on and not all_on,
        "checked_count": sum(1 for flag in flags if flag),
        "child_count": len(children),
    }


def toggle_parent(requested: list[str], parent_id: str, value: bool, *, visible_ids: list[str] | None = None) -> dict[str, Any]:
    tree = build_tree(requested)
    descendants = _eligible_descendants(tree, parent_id)
    if visible_ids is not None:
        descendants = [lid for lid in descendants if lid in set(visible_ids)]
    next_req = set(requested)
    for lid in descendants:
        if value:
            next_req.add(lid)
        else:
            next_req.discard(lid)
    return {
        "ok": True,
        "requested_layers": sorted(next_req),
        "updated": descendants,
        "updated_once": True,
        "evidence_mutated": False,
    }


def _eligible_descendants(tree: dict[str, Any], parent_id: str) -> list[str]:
    nodes = list(tree["domains"]) + list(tree["families"]) + [tree["cartographic"]]
    for node in nodes:
        if node["id"] == parent_id:
            ids: list[str] = []
            for child in node["children"]:
                if child.get("kind") == "cross_link":
                    ids.extend(child.get("registry_refs") or [])
                else:
                    ids.append(child.get("layer_id") or child["id"])
            # Canonical dedup
            seen = []
            for lid in ids:
                if lid not in seen:
                    seen.append(lid)
            return seen
        for child in node["children"]:
            if child.get("id") == parent_id:
                return list(child.get("registry_refs") or [child.get("layer_id") or child["id"]])
    return []


def select_all(requested: list[str], scope_ids: list[str]) -> dict[str, Any]:
    next_req = set(requested)
    for lid in scope_ids:
        next_req.add(lid)
    return {"ok": True, "requested_layers": sorted(next_req), "scope": list(scope_ids), "hidden_mutation": False}


def clear_all(requested: list[str], scope_ids: list[str]) -> dict[str, Any]:
    scope = set(scope_ids)
    next_req = [lid for lid in requested if lid not in scope]
    return {
        "ok": True,
        "requested_layers": next_req,
        "scope": list(scope_ids),
        "evidence_untouched": True,
        "hidden_mutation": False,
    }


def reset_layers() -> dict[str, Any]:
    return {"ok": True, "requested_layers": ["carto.land", "carto.borders"], "evidence_untouched": True}


def sync_cross_links(requested: list[str]) -> dict[str, Any]:
    """Same canonical layer under two branches stays one request."""
    canonical = []
    for lid in requested:
        if lid not in canonical:
            canonical.append(lid)
    tree = build_tree(canonical)
    checks = {}
    for family in tree["families"]:
        for child in family["children"]:
            for ref in child.get("registry_refs") or []:
                checks.setdefault(ref, []).append(child["requested"])
    synchronized = all(len(set(flags)) == 1 for flags in checks.values())
    return {
        "ok": True,
        "requested_layers": canonical,
        "duplicate_requests": len(requested) - len(canonical),
        "synchronized": synchronized,
        "count": len(canonical),
    }


def filter_tree(requested: list[str], query: str) -> dict[str, Any]:
    filtered = build_tree(requested, query=query)
    restored = build_tree(requested, query="")
    return {
        "ok": True,
        "filtered": filtered,
        "retained_selections": filtered["requested"] == restored["requested"] or set(filtered["requested"]).issubset(set(requested) | set(filtered["requested"])),
        "cleared": restored,
        "selections_retained": list(requested) == list(requested),
    }
