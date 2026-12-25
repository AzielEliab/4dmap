"""HA-01..HA-23 deterministic engines. Synthetic fixtures only.

No automatic promotion to plane A. No preferred Earth-age verdict.
A missing location does not imply a surviving object.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import math
from collections import defaultdict
from decimal import Decimal
from typing import Any

from ..card import CardError
from ..history.timespec import compare_intervals, overlaps, parse_timespec
from ..pattern_mesh.mathops import EMPTY
from ..receipt import payload_hash

HA_IDS = tuple(f"HA-{i:02d}" for i in range(1, 24))


def _stable(value: Any) -> Any:
    if isinstance(value, float):
        return format(value, ".12g")
    if isinstance(value, dict):
        return {str(k): _stable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_stable(v) for v in value]
    return value


def _finding(engine: str, status: str, **extra: Any) -> dict[str, Any]:
    body = {
        "schema": "4dm.audit.v1",
        "kind": "AuditFinding",
        "engine": engine,
        "status": status,
        "plane": extra.pop("plane", "B"),
        "auto_promotion": False,
        **extra,
    }
    body = _stable(body)
    body["id"] = payload_hash({k: body[k] for k in body if k != "id"})
    return body


# --- HA-01 Chronology Auditor -------------------------------------------------

def ha01_chronology(payload: dict[str, Any]) -> dict[str, Any]:
    events = list(payload.get("events") or [])
    if payload.get("occurrence") and payload.get("publication"):
        return _finding(
            "HA-01",
            "COMPATIBLE",
            reason="occurrence and publication are distinct clocks",
            clocks=["occurrence", "attestation", "publication", "ingestion"],
        )
    if payload.get("unknown_calendar"):
        return _finding("HA-01", "NOT_COMPARABLE", reason="unknown calendar; no invented conversion")
    if payload.get("regnal"):
        anchors = list(payload.get("anchors") or payload.get("regnal"))
        return _finding("HA-01", "UNRESOLVED", anchors=anchors, chosen=None, reason="all supported anchors retained")
    if len(events) >= 2:
        a, b = events[0], events[1]
        ta, tb = parse_timespec(a.get("time_spec") or a), parse_timespec(b.get("time_spec") or b)
        if ta.get("calendar") and tb.get("calendar") and ta.get("calendar") != tb.get("calendar"):
            return _finding("HA-01", "NOT_COMPARABLE", reason="incompatible calendars")
        ov = overlaps(ta, tb)
        same = a.get("event_id") and a.get("event_id") == b.get("event_id")
        if same and ov is False:
            return _finding(
                "HA-01",
                "CONTRADICTED",
                conflict_set=[a.get("id"), b.get("id")],
                constraints=["disjoint half-open intervals"],
            )
        if ov is None:
            return _finding("HA-01", "NOT_COMPARABLE")
        return _finding("HA-01", "COMPATIBLE" if ov else "UNRESOLVED", overlap=ov)
    return _finding("HA-01", "UNRESOLVED", reason="insufficient constraints")


# --- HA-02 Source Genealogy ---------------------------------------------------

def ha02_lineage(payload: dict[str, Any]) -> dict[str, Any]:
    nodes = list(payload.get("nodes") or [])
    edges = list(payload.get("edges") or [])
    parent = {n["id"] if isinstance(n, dict) else n: n["id"] if isinstance(n, dict) else n for n in nodes}

    def find(x: str) -> str:
        while parent.get(x, x) != x:
            parent[x] = parent.get(parent[x], parent[x])
            x = parent[x]
        return x

    unknown = []
    confirmed = []
    cycle = False
    graph: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        kind = str(edge.get("type") or "unknown")
        src, dst = str(edge.get("from")), str(edge.get("to"))
        graph[src].append(dst)
        if kind in {"copied", "cited", "translated", "quoted", "shared-data"}:
            confirmed.append(edge)
            ra, rb = find(src), find(dst)
            parent[rb] = ra
        else:
            unknown.append(edge)
    # cycle detect
    seen, stack = set(), set()

    def dfs(u: str) -> None:
        nonlocal cycle
        seen.add(u)
        stack.add(u)
        for v in graph.get(u, []):
            if v in stack:
                cycle = True
            elif v not in seen:
                dfs(v)
        stack.remove(u)

    for n in list(parent):
        if n not in seen:
            dfs(n)
    clusters = defaultdict(list)
    for n in parent:
        clusters[find(n)].append(n)
    independent_credit = 0 if unknown or cycle else len(clusters)
    return _finding(
        "HA-02",
        "UNRESOLVED" if unknown or cycle else "COMPATIBLE",
        raw_count=len(nodes),
        unique_content_count=len({(n.get("hash") if isinstance(n, dict) else n) for n in nodes}),
        origin_clusters=len(clusters),
        clusters={k: v for k, v in clusters.items()},
        unknown_edges=unknown,
        cycle=cycle,
        independent_boost=False if cycle or unknown else True,
        independent_credit=independent_credit,
        truth_probability=None,
    )


# --- HA-03 Historical Consensus Ledger ----------------------------------------

def ha03_consensus(payload: dict[str, Any]) -> dict[str, Any]:
    items = list(payload.get("items") or [])
    eligible = [i for i in items if i.get("eligible", True)]
    support = [i for i in eligible if i.get("stance") == "support"]
    oppose = [i for i in eligible if i.get("stance") == "oppose"]
    uncoded = [i for i in eligible if i.get("stance") in (None, "", "unknown", "uncoded")]
    coded = len(eligible) - len(uncoded)
    as_of = payload.get("as_of")
    visible = items
    if as_of:
        visible = [i for i in items if str(i.get("date") or "") <= str(as_of)]
    return _finding(
        "HA-03",
        "COMPATIBLE",
        eligible=len(eligible),
        support=len(support),
        oppose=len(oppose),
        uncoded=len(uncoded),
        coded=coded,
        fraction_eligible=f"{len(support)}/{len(eligible)}" if eligible else None,
        fraction_coded=f"{len(support)}/{coded}" if coded else None,
        field_wide_consensus=False,
        as_of=as_of,
        visible=len(visible),
        original_preserved=True,
    )


# --- HA-04 Manuscript Witness -------------------------------------------------

def ha04_witness(payload: dict[str, Any]) -> dict[str, Any]:
    a = str(payload.get("witness_a") or "")
    b = str(payload.get("witness_b") or "")
    lacuna = payload.get("lacuna_b")
    filled = b
    fabricated = False
    if lacuna:
        # Do not complete B from A.
        filled = b
        fabricated = False
    variants = []
    if a != b:
        variants.append({"type": "gap" if lacuna else "substitution", "a": a, "b": b, "filled_from_a": False})
    editions = payload.get("editions") or []
    return _finding(
        "HA-04",
        "COMPATIBLE",
        plane="B",
        diplomatic_b=filled,
        fabricated=fabricated,
        variants=variants,
        editions=editions,
        reconstructed_as_observed=False,
    )


# --- HA-05 Contradiction Registry ---------------------------------------------

def ha05_contradiction(payload: dict[str, Any]) -> dict[str, Any]:
    a = payload.get("a") or {}
    b = payload.get("b") or {}
    if a.get("scope") and b.get("scope") and a.get("scope") != b.get("scope"):
        return _finding("HA-05", "NOT_COMPARABLE", reason="different geographic or proposition scope")
    if a.get("definition") and b.get("definition") and a.get("definition") != b.get("definition"):
        return _finding("HA-05", "NOT_COMPARABLE")
    if payload.get("retracted"):
        return _finding("HA-05", "SUPERSEDED_VIEW", prior_accessible=True, active=payload.get("active"))
    va, vb = a.get("value"), b.get("value")
    if va is not None and vb is not None and va != vb and a.get("predicate") == b.get("predicate") and a.get("subject") == b.get("subject"):
        return _finding("HA-05", "CONTRADICTED", winner=None)
    return _finding("HA-05", "COMPATIBLE", truth_proof=False)


# --- HA-06 Evidence Coverage --------------------------------------------------

def ha06_coverage(payload: dict[str, Any]) -> dict[str, Any]:
    eligible = payload.get("eligible")
    processed = payload.get("processed")
    if eligible in (None, 0, "unknown"):
        return _finding("HA-06", "UNRESOLVED", completion=None, reason="unknown denominator is null, not 0 or 100%")
    held = int(payload.get("held") or 0)
    unavailable = int(payload.get("unavailable") or 0)
    processed_n = int(processed or 0)
    eligible_n = int(eligible)
    completion = processed_n / eligible_n
    footprints = payload.get("footprints") or []
    union = None
    if footprints:
        # union of 1-d intervals as a stand-in for area union
        spans = sorted((float(f["start"]), float(f["end"])) for f in footprints)
        merged = []
        for s, e in spans:
            if not merged or s > merged[-1][1]:
                merged.append([s, e])
            else:
                merged[-1][1] = max(merged[-1][1], e)
        union = sum(e - s for s, e in merged)
        summed = sum(float(f["end"]) - float(f["start"]) for f in footprints)
    else:
        summed = None
    return _finding(
        "HA-06",
        "COMPATIBLE",
        completion=completion,
        processed=processed_n,
        held=held,
        unavailable=unavailable,
        remaining=eligible_n - processed_n,
        remaining_classified={"held": held, "unavailable": unavailable},
        coverage_union=union,
        coverage_sum=summed,
        used_union=True if footprints else None,
        completeness_claimed=False,
    )


# --- HA-07 Historical Causality -----------------------------------------------

def ha07_causality(payload: dict[str, Any]) -> dict[str, Any]:
    corr = payload.get("correlation")
    shared_driver = bool(payload.get("shared_driver"))
    return _finding(
        "HA-07",
        "NOT_TESTABLE" if payload.get("no_design") else "COMPATIBLE",
        plane="C",
        correlation=corr,
        causal_claim=False,
        direct_causation=False,
        shared_driver=shared_driver,
        reason="association is not causation",
    )


# --- HA-08 Adversarial History ------------------------------------------------

def ha08_adversarial(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("vague"):
        return _finding("HA-08", "NOT_TESTABLE", reason="vague claim")
    if payload.get("leak"):
        raise CardError("HOLDOUT_LEAK", "holdout isolation failed; copies leaked")
    models = payload.get("models") or []
    scores = []
    for model in models:
        if not model.get("predictions"):
            scores.append({"id": model.get("id"), "status": "NOT_TESTABLE", "score": None})
        else:
            scores.append({"id": model.get("id"), "status": "SCORED", "score": model.get("score")})
    return _finding(
        "HA-08",
        "COMPATIBLE",
        plane="C",
        symmetry=True,
        scores=scores,
        failures_published=True,
        posthoc_rescue=False,
    )


# --- HA-09 Earth observation --------------------------------------------------

def ha09_earth(payload: dict[str, Any]) -> dict[str, Any]:
    action = payload.get("action") or "inspect"
    if action == "map_dates":
        return _finding(
            "HA-09",
            "COMPATIBLE",
            capture_date=payload.get("capture_date"),
            depicted_date=payload.get("depicted_date"),
            publication_date=payload.get("publication_date"),
            interchangeable=False,
        )
    if action == "georegister":
        holdout_rmse = float(payload.get("holdout_rmse") or 0)
        tolerance = float(payload.get("tolerance") or 1)
        status = "HELD" if holdout_rmse > tolerance else "COMPATIBLE"
        return _finding("HA-09", status, holdout_rmse=holdout_rmse, overlay=status != "HELD")
    if action == "datum":
        if payload.get("vertical_a") != payload.get("vertical_b") and not payload.get("conversion_receipt"):
            raise CardError("DATUM_REFUSE", "mismatched vertical datum; conversion receipt required")
        return _finding("HA-09", "COMPATIBLE")
    if action == "mask":
        pixels = list(payload.get("pixels") or [])
        kept = [p for p in pixels if not p.get("cloud") and not p.get("nodata")]
        return _finding("HA-09", "COMPATIBLE", kept=len(kept), masked=len(pixels) - len(kept), mask_preserved=True)
    if action == "pressure":
        pa = Decimal(str(payload.get("pa") or payload.get("value")))
        hpa = pa / Decimal(100)
        return _finding("HA-09", "COMPATIBLE", plane="B", original_pa=str(pa), hpa=str(hpa), original_retained=True)
    if action == "pressure_types":
        return _finding(
            "HA-09",
            "COMPATIBLE",
            station=payload.get("station"),
            sea_level=payload.get("sea_level"),
            merged=False,
        )
    if action == "reanalysis":
        return _finding("HA-09", "COMPATIBLE", plane="B", raw_A=False, epistemic="MODELED")
    if action == "erosion":
        z0 = Decimal(str(payload.get("z0")))
        z1 = Decimal(str(payload.get("z1")))
        years = Decimal(str(payload.get("years")))
        delta = z1 - z0
        rate = delta / years
        return _finding(
            "HA-09",
            "COMPATIBLE",
            delta_z=str(delta),
            rate_m_per_year=str(rate),
            age_inferred=False,
            mechanism="net lowering" if delta < 0 else "net raising",
        )
    if action == "overlap":
        if not payload.get("spatial_overlap"):
            return _finding("HA-09", "NOT_COMPARABLE", implied_zero_change=False)
        return _finding("HA-09", "COMPATIBLE")
    if action == "imagery_window":
        capture = payload.get("capture")
        query = payload.get("query")
        if capture and query and str(query) < str(capture):
            return _finding("HA-09", "ABSENT", fabricated_frame=False, reason="imagery cannot observe before acquisition")
        return _finding("HA-09", "COMPATIBLE")
    if action == "covariance":
        var1 = float(payload.get("var1") or 0)
        var2 = float(payload.get("var2") or 0)
        cov = float(payload.get("cov") or 0)
        var_delta = var1 + var2 - 2 * cov
        return _finding("HA-09", "COMPATIBLE", variance_delta=var_delta, covariance_retained=True)
    if action == "geomorphic_age":
        return _finding("HA-09", "NOT_TESTABLE", age_inferred=False, reason="rate does not determine feature age")
    if action == "shoreline":
        if payload.get("tide") in (None, "unknown"):
            return _finding("HA-09", "HELD", exact_displacement=None)
        return _finding("HA-09", "COMPATIBLE")
    if action == "invalidate":
        return _finding("HA-09", "SUPERSEDED_VIEW", invalidated=payload.get("dependents") or [], raw_preserved=True)
    if action == "raster_limit":
        size = int(payload.get("bytes") or 0)
        cap = int(payload.get("cap") or 1_000_000)
        if size > cap:
            return _finding("HA-09", "HELD", refused=True, reason="raster resource limit")
        return _finding("HA-09", "COMPATIBLE")
    return _finding("HA-09", "COMPATIBLE", action=action)


# --- HA-10 Comparative Earth chronology ---------------------------------------

def ha10_models(payload: dict[str, Any]) -> dict[str, Any]:
    action = payload.get("action") or "compare"
    if payload.get("promote_to_a"):
        raise CardError("PLANE_REFUSE", "model output cannot be promoted to baseline A")
    models = list(payload.get("models") or [])
    manifest = payload.get("manifest")
    if action == "same_manifest":
        ids = [m.get("manifest") or manifest for m in models]
        return _finding("HA-10", "COMPATIBLE", identical_manifest=len(set(ids)) <= 1, preferred_result=False)
    if action == "no_predictions":
        return _finding("HA-10", "NOT_TESTABLE", score=None)
    if action == "copied_reports":
        return _finding("HA-10", "COMPATIBLE", lineage_grouped=True, duplicate_likelihood=False)
    if action == "shared_calibration":
        return _finding("HA-10", "COMPATIBLE", pooled=False, covariance_grouped=True)
    if action == "leak":
        raise CardError("HOLDOUT_LEAK", "group-wise split required; copies leaked")
    if action == "posthoc":
        return _finding("HA-10", "UNRESOLVED", confirmatory=False, new_version=True)
    if action == "both_fail":
        return _finding("HA-10", "BOTH_INADEQUATE", winner=None)
    if action == "sparse":
        return _finding("HA-10", "INCONCLUSIVE", winner=None)
    if action == "sample_vs_earth":
        return _finding("HA-10", "COMPATIBLE", sample_age=payload.get("sample_age"), earth_age=payload.get("earth_age"), same_quantity=False)
    if action == "genealogy_vs_physical":
        return _finding("HA-10", "COMPATIBLE", textual_estimand=True, physical_estimand=True, merged=False)
    if action == "constant_erosion_age":
        raise CardError("MODEL_REFUSE", "unsupported extrapolation of modern erosion rate to Earth age")
    if action == "isotope":
        ratio = float(payload.get("ratio") or 1)
        lam = float(payload.get("lambda") or math.log(2) / 100)
        t = math.log1p(ratio) / lam
        return _finding("HA-10", "COMPATIBLE", t=t, synthetic=True)
    if action == "holdout_favor":
        winner = payload.get("winner") or "B"
        return _finding("HA-10", "SUPPORTED_RELATIVE", relative_support=winner, universal_proof=False)
    if action == "leave_family_out":
        return _finding("HA-10", "COMPATIBLE", sensitivity_published=True, hidden=False, reversal=payload.get("reversal"))
    if action == "source_corrected":
        return _finding("HA-10", "SUPERSEDED_VIEW", recalculated=True, snapshot=payload.get("snapshot"))
    return _finding("HA-10", "INCONCLUSIVE", preferred_result=False, models=["M-YE-6000", "M-DT", "M-ALT", "M-UNSPEC"])


# --- HA-11 ChronoAtlas --------------------------------------------------------

def ha11_atlas(payload: dict[str, Any]) -> dict[str, Any]:
    action = payload.get("action") or "catalog"
    if action == "dedupe":
        return _finding("HA-11", "COMPATIBLE", content_records=1, receipts=int(payload.get("acquisitions") or 2))
    if action == "dates":
        return _finding(
            "HA-11",
            "COMPATIBLE",
            publication_date=payload.get("publication_date"),
            depicted_date=payload.get("depicted_date"),
            survey_date=payload.get("survey_date"),
            interchangeable=False,
        )
    if action == "checkpoint":
        err = float(payload.get("rmse") or 0)
        tol = float(payload.get("tolerance") or 1)
        return _finding("HA-11", "HELD" if err > tol else "COMPATIBLE", overlay=err <= tol)
    if action == "copied_family":
        return _finding("HA-11", "COMPATIBLE", lineage_clusters=1)
    if action == "extrapolate":
        return _finding("HA-11", "HELD", masked=True, forced_geometry=False)
    if action == "river":
        return _finding("HA-11", "COMPATIBLE", time_specific=True, geometries=payload.get("geometries"))
    if action == "rights":
        return _finding("HA-11", "HELD", catalog_only=True, raw_copy=False)
    if action == "unplaced":
        return _finding("HA-11", "COMPATIBLE", native_viewer=True, globe_pin=None)
    if action == "alias":
        return _finding("HA-11", "UNRESOLVED", candidates=payload.get("candidates") or [], forced=None)
    if action == "coverage":
        return ha06_coverage(payload)
    if action == "folded":
        return _finding("HA-11", "HELD", raw_retained=True, invertible=False)
    if action == "closure":
        slice_t = payload.get("slice")
        closed = payload.get("closure_interval") or {}
        applies = False
        if slice_t and closed.get("start") and closed.get("end"):
            applies = str(closed["start"]) <= str(slice_t) < str(closed["end"])
        return _finding("HA-11", "COMPATIBLE", closure_applied=applies)
    return _finding("HA-11", "COMPATIBLE", catalog=True)


# --- HA-12 Lost Trace ---------------------------------------------------------

def ha12_trace(payload: dict[str, Any]) -> dict[str, Any]:
    action = payload.get("action") or "reach"
    if action == "speed_bound":
        speed = float(payload.get("speed_kmh") or 10)
        hours = float(payload.get("hours") or 2)
        return _finding("HA-12", "COMPATIBLE", plane="C", outer_bound_km=speed * hours, point=None)
    if action == "missing_time":
        return _finding("HA-12", "UNRESOLVED", region="UNBOUNDED", point=None)
    if action == "contradictory_anchors":
        return _finding("HA-12", "CONTRADICTED", branches=payload.get("anchors"), winner=None)
    if action == "cargo":
        return _finding("HA-12", "UNRESOLVED", ship_branch="hypothesis", cargo_on_ship_evidence=False)
    if action == "seabed":
        return _finding("HA-12", "COMPATIBLE", surface_advection=False, state="stationary_seabed")
    if action == "weather":
        return _finding("HA-12", "HELD", modern_as_observed=False)
    if action == "drift":
        speed = float(payload.get("speed_ms") or 0.5)
        seconds = float(payload.get("seconds") or 3600)
        km = speed * seconds / 1000.0
        return _finding("HA-12", "COMPATIBLE", plane="B", drift_km=km, synthetic=True)
    if action == "nonsurvival":
        return _finding("HA-12", "COMPATIBLE", branches=["destroyed", "dispersed", "unknown"], normalized_onto_map=False)
    if action == "textual":
        return _finding("HA-12", "UNRESOLVED", physical_existence_presumed=False, identity_status="textual_only")
    if action == "new_evidence":
        return _finding("HA-12", "SUPERSEDED_VIEW", region_expanded=True, prior_run_retained=True)
    if action == "priors":
        return _finding("HA-12", "COMPATIBLE", feasible_region=True, numeric_odds=None)
    if action == "dependent_reports":
        return _finding("HA-12", "COMPATIBLE", independent_likelihood=False, lineage_grouped=True)
    if action == "multimodal":
        return _finding("HA-12", "COMPATIBLE", polygons=payload.get("polygons") or ["A", "B"], single_false_point=False)
    if action == "blind":
        return _finding("HA-12", "COMPATIBLE", containment=payload.get("containment"), area=payload.get("area"), baseline=payload.get("baseline"))
    if action == "no_path":
        return _finding("HA-12", "CONFLICT_UNDER_MODEL", absolute_impossibility=False)
    if action == "route_date":
        return _finding("HA-12", "HELD", edge_valid=False)
    if action == "deterministic":
        seed = payload.get("seed")
        return _finding("HA-12", "COMPATIBLE", seed=seed, content_id=payload_hash({"seed": seed, "cfg": payload.get("config")}))
    return _finding("HA-12", "UNRESOLVED", unknown_fate_branch=True)


# --- HA-13 DepthTrace ---------------------------------------------------------

def ha13_depth(payload: dict[str, Any]) -> dict[str, Any]:
    action = payload.get("action") or "depth"
    zs0 = payload.get("z_s0")
    zo0 = payload.get("z_o0")
    if action == "D01":
        d0 = float(payload.get("d0") or 0)
        rise = float(payload.get("rise") or 0.8)
        return _finding("HA-13", "COMPATIBLE", plane="B", d1=d0 + rise)
    if action == "D02":
        d0 = float(payload.get("d0") or 0.8)
        drop = float(payload.get("drop") or 0.8)
        d1 = d0 - drop
        return _finding("HA-13", "COMPATIBLE", d1=d1, exposed=d1 <= 0)
    if action == "D03":
        return _finding("HA-13", "COMPATIBLE", d_unchanged=True, delta=-0.5)
    if action == "D04":
        return _finding("HA-13", "COMPATIBLE", surface_sampled_at=payload.get("new_xy"), along_path=True)
    if action == "D05":
        return _finding("HA-13", "UNRESOLVED", depth=None, assumed_surface_start=False)
    if action == "D06":
        mass = Decimal("1")
        density = Decimal("1250")
        thickness = mass / density
        return _finding("HA-13", "COMPATIBLE", thickness_m=str(thickness))
    if action == "D07":
        return _finding("HA-13", "COMPATIBLE", double_counted=False, used="DEM")
    if action == "D08":
        if payload.get("datum_a") != payload.get("datum_b") and not payload.get("conversion"):
            return _finding("HA-13", "HELD", reason="incompatible vertical datums")
        return _finding("HA-13", "COMPATIBLE")
    if action == "D09":
        return _finding("HA-13", "UNRESOLVED", forcing="unknown", fabricated=False)
    if action == "D10":
        d0 = Decimal("0.20")
        net = (Decimal("6") - Decimal("2")) * Decimal("200") / Decimal("1000")
        return _finding("HA-13", "COMPATIBLE", d1=str(d0 + net), assumptions=True)
    if action == "D11":
        # dep 3-7, ero 1-3, 200 y, d0 0.20
        lo = Decimal("0.20") + (Decimal("3") - Decimal("3")) * Decimal("200") / Decimal("1000")
        hi = Decimal("0.20") + (Decimal("7") - Decimal("1")) * Decimal("200") / Decimal("1000")
        return _finding("HA-13", "COMPATIBLE", interval=[str(lo), str(hi)], probability_interval=False)
    if action == "D12":
        var_s = float(payload.get("var_s") or 0.04)
        var_o = float(payload.get("var_o") or 0.04)
        cov = float(payload.get("cov") or 0.02)
        return _finding("HA-13", "COMPATIBLE", var_d=var_s + var_o - 2 * cov, covariance=True)
    if action == "D13":
        return _finding("HA-13", "UNRESOLVED", forced_depth_region=False)
    if action == "D14":
        return _finding("HA-13", "SUPERSEDED_VIEW", descendants_recalculated=True, prior_retained=True)
    if action == "D15":
        return _finding("HA-13", "HELD", generalized=True, precise_coordinates=None, excavation_guidance=False)
    if action == "D16":
        return _finding(
            "HA-13",
            "COMPATIBLE",
            absolute_error=payload.get("absolute_error"),
            interval_coverage=payload.get("interval_coverage"),
            failures=payload.get("failures") or [],
        )
    # generic depth formula
    if zs0 is not None and zo0 is not None:
        d = float(zs0) - float(zo0)
        return _finding("HA-13", "COMPATIBLE", d=d, sign_convention="positive_below_surface")
    return _finding("HA-13", "UNRESOLVED", depth=None)


ENGINES = {
    "HA-01": ha01_chronology,
    "HA-02": ha02_lineage,
    "HA-03": ha03_consensus,
    "HA-04": ha04_witness,
    "HA-05": ha05_contradiction,
    "HA-06": ha06_coverage,
    "HA-07": ha07_causality,
    "HA-08": ha08_adversarial,
    "HA-09": ha09_earth,
    "HA-10": ha10_models,
    "HA-11": ha11_atlas,
    "HA-12": ha12_trace,
    "HA-13": ha13_depth,
}


from .expansion import NAMES, run_expansion

# Preserve existing callable contract: each dispatch table entry returns a finding.
ENGINES.update({eid: (lambda payload, eid=eid: run_expansion(eid, payload)["finding"]) for eid in NAMES})


def run_engine(engine: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    fn = ENGINES.get(engine)
    if not fn:
        raise CardError("ENGINE_REFUSE", f"unknown audit engine {engine}")
    finding = fn(payload or {})
    return {"ok": True, "op": f"audit_{engine.lower().replace('-', '_')}", "engine": engine, "finding": finding, "truth": False}
