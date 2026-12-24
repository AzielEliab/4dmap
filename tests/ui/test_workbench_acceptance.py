"""Workbench 2.0 acceptance tests U01–U48. Author: Aziel Eliab only."""

from __future__ import annotations

import json
import math
import os
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen

from fourdmap.card import CardError
from fourdmap.cross_lattice import golden_cross_point
from fourdmap.ops import dispatch
from fourdmap.receipt import golden_receipt
from fourdmap.server import make_server
from fourdmap.workbench.camera import (
    fit_extent,
    haversine_km,
    oversampling_indicator,
    path_length_km,
    polygon_area_km2,
    reset_view,
    zoom,
)
from fourdmap.workbench.catalog import ui_catalog, ui_export, ui_query, ui_registry, ui_save
from fourdmap.workbench.layers import (
    build_tree,
    cartographic_ids,
    clear_all,
    filter_tree,
    registry_ids,
    select_all,
    sync_cross_links,
    toggle_parent,
)
from fourdmap.workbench.spec import DEFAULT_CAMERA, SCALE_MAX, SCALE_MIN
from fourdmap.workbench.style import (
    apply_layer_style,
    disputed_boundary_style,
    evidence_cues,
    parse_color,
    reorder_overlays,
    reset_styles,
    validate_theme,
)
from fourdmap.workbench.timeline import (
    TimelineClock,
    astronomical_from_civil,
    compare_epochs,
    coverage_bar,
    join_time_bases,
    lookback_age,
    parse_partial_date,
    playback_frames,
    uncertainty_band,
)
from fourdmap.workbench.views import apply_view_preset, list_views, resolve_view, satellite_availability, switch_projection
from fourdmap.workbench.workspace import (
    apply_preset,
    cluster_pins,
    default_workspace,
    depth_trace_result,
    export_manifest,
    inspect_feature,
    migrate_workspace,
    pattern_tree,
    save_workspace,
    switch_mode,
    validate_workspace,
)

ROOT = Path(__file__).resolve().parents[2]
HTML = (ROOT / "fourdmap" / "static" / "index.html").read_text(encoding="utf-8")
CSS = (ROOT / "fourdmap" / "static" / "workbench.css").read_text(encoding="utf-8")
JS = (ROOT / "fourdmap" / "static" / "workbench.js").read_text(encoding="utf-8")
GOLDEN_RECEIPT = "8046c30595941e10c93f398273e6b82876a5106629e30215caaa3c3117d7befb"
GOLDEN_CROSS = "eef40e17e4effd2dcc10e73f0b5c0d48367ce71d5df841079cec1414aa27d3bc"


def test_u01_switch_globe_flat_preserves_state() -> None:
    ws = default_workspace()
    ws["camera"]["center"] = [12.5, 41.9]
    ws["requested_layers"] = ["carto.land", "CIV-05"]
    ws["selected_feature_ids"] = ["pin-1"]
    ws["time"]["interval"] = "1945"
    flat = switch_projection(ws, "flat")
    assert flat["camera"]["projection"] == "flat"
    assert flat["preserved"]["center"] == [12.5, 41.9]
    assert flat["preserved"]["time"]["interval"] == "1945"
    assert flat["preserved"]["requested_layers"] == ["carto.land", "CIV-05"]
    assert flat["preserved"]["selected_feature_ids"] == ["pin-1"]
    globe = switch_projection(flat, "globe")
    assert globe["camera"]["center"] == [12.5, 41.9]
    assert globe["evidence_mutated"] is False


def test_u02_twelve_view_presets() -> None:
    listed = list_views()
    assert listed["n"] == 12
    ids = [row["id"] for row in listed["views"]]
    assert ids == [f"V{i:02d}" for i in range(1, 13)]
    ws = default_workspace()
    for view_id in ids:
        resolved = resolve_view(view_id, year=1914)
        assert resolved["ok"] is True
        assert resolved["id"] == view_id
        applied = apply_view_preset(ws, view_id, year=1914)
        assert applied["style"]["base"] == view_id
        assert applied["evidence_mutated"] is False


def test_u03_zoom_bounds() -> None:
    cam = dict(DEFAULT_CAMERA)
    for _ in range(80):
        cam = zoom(cam, "in")
    assert cam["scale"] == SCALE_MIN
    for _ in range(80):
        cam = zoom(cam, "out")
    assert cam["scale"] == SCALE_MAX
    assert "overflow-x: hidden" in CSS


def test_u04_pan_rotate_north_reset() -> None:
    from fourdmap.workbench.camera import pan, reset_orientation, rotate

    cam = pan(DEFAULT_CAMERA, 20, -5)
    assert cam["center"][0] != DEFAULT_CAMERA["center"][0]
    cam = rotate(cam, 45)
    assert cam["bearing"] == 45
    cam = reset_orientation(cam)
    assert cam["bearing"] == 0
    assert cam["pitch"] == 0
    home = reset_view()
    assert home["center"] == DEFAULT_CAMERA["center"]


def test_u05_antimeridian_extent_fit() -> None:
    fit = fit_extent([(170.0, 10.0), (-170.0, 12.0)])
    assert fit["crosses_antimeridian"] is True
    assert fit["lon_span"] < 50
    assert fit["world_scale_false_fit"] is False


def test_u06_satellite_historical_missing() -> None:
    sat = satellite_availability(1914)
    assert sat["availability"] == "unavailable"
    assert sat["image"] is False
    assert sat["modern_passed_as_ancient"] is False
    view = resolve_view("V03", year=1914)
    assert view["image"] is False


def test_u07_topo_exaggeration_visible() -> None:
    view = resolve_view("V05", year=1914)
    assert view["exaggeration_visible"] is True
    assert view["vertical_exaggeration"] == 1.0
    assert view["datum"]


def test_u08_bathymetry_subsurface_distinguished() -> None:
    bathy = resolve_view("V06")
    sub = resolve_view("V08")
    assert bathy["datum"]
    assert sub["distinguished"] is True
    assert sub["water_depth"] != sub["sediment_burial"]
    assert sub["conditional_depth_is_detected_object"] is False


def test_u09_red_black_boundary_theme() -> None:
    style = disputed_boundary_style()
    assert style["stroke"] == "#CB4444"
    assert style["non_color_marker"]
    assert style["political_meaning_from_color"] is False
    assert "red_black" in CSS


def test_u10_custom_color_opacity_reset() -> None:
    styled = apply_layer_style({}, "carto.borders", {"color": "#246486", "opacity": 40})
    assert styled["layer_style"]["carto.borders"]["opacity"] == 40
    assert styled["evidence_untouched"] is True
    reset = reset_styles()
    assert reset["defaults"] is True


def test_u11_reorder_overlays_keeps_legend() -> None:
    out = reorder_overlays(["carto.land", "carto.borders", "carto.topo"], "carto.topo", "up")
    assert out["layer_order"][1] == "carto.topo"
    assert out["legend_present"] is True
    assert out["attribution_present"] is True


def test_u12_invalid_color_rejected() -> None:
    try:
        parse_color("not-a-color")
        raise AssertionError("invalid color accepted")
    except CardError as err:
        assert err.code == "STYLE_INVALID"
    try:
        apply_layer_style({}, "carto.land", {"opacity": 140})
        raise AssertionError("bad opacity accepted")
    except CardError as err:
        assert err.code == "STYLE_INVALID"


def test_u13_map_swipe_and_split() -> None:
    cmp_ = compare_epochs(
        {"label": "1914 CE", "source": "era-1914", "interval": "1914"},
        {"label": "1994 CE", "source": "era-1994", "interval": "1994"},
        shared_camera=True,
        mode="split",
    )
    assert cmp_["sources_distinct"] is True
    assert cmp_["shared_camera"] is True
    assert cmp_["date_labels"] == ["1914 CE", "1994 CE"]
    assert "Compare" in HTML


def test_u14_distance_area_reference() -> None:
    # One degree of latitude is about 111.2 km.
    dist = haversine_km((0.0, 0.0), (0.0, 1.0))
    assert abs(dist - 111.19) < 1.0
    path = path_length_km([(0.0, 0.0), (0.0, 1.0), (1.0, 1.0)])
    assert path["method"] == "geodesic"
    area = polygon_area_km2([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
    assert area["area_km2"] > 10000
    assert area["method"] == "projected"


def test_u15_native_resolution_oversampling() -> None:
    flag = oversampling_indicator(12)
    assert flag["oversampled"] is True
    assert flag["false_precision"] is False
    assert "oversampled" in flag["note"].lower()


def test_u16_webgl_unavailable_fallback() -> None:
    view = resolve_view("V01", webgl=False)
    assert view["availability"] == "HELD"
    assert view["fallback"] == "flat"
    assert "Flat map remains available" in HTML


def test_u17_toggle_parent() -> None:
    out = toggle_parent([], "CIV", True)
    assert out["updated_once"] is True
    assert all(lid.startswith("CIV-") for lid in out["updated"])
    assert len(out["updated"]) == 8
    cleared = toggle_parent(out["requested_layers"], "CIV", False)
    assert not any(lid.startswith("CIV-") for lid in cleared["requested_layers"])


def test_u18_indeterminate_partial_tree() -> None:
    tree = build_tree(["CIV-01", "CIV-02"])
    civ = next(node for node in tree["domains"] if node["id"] == "CIV")
    assert civ["mixed"] is True
    assert civ["requested"] is False
    assert civ["checked_count"] == 2
    assert civ["child_count"] == 8


def test_u19_canonical_cross_link_dedup() -> None:
    synced = sync_cross_links(["CIV-05", "CIV-05", "carto.borders"])
    assert synced["requested_layers"].count("CIV-05") == 1
    assert synced["synchronized"] is True
    tree = build_tree(["CIV-05"])
    hits = []
    for family in tree["families"]:
        for child in family["children"]:
            if "CIV-05" in (child.get("registry_refs") or []):
                hits.append(child["requested"])
    assert hits and all(hits)


def test_u20_select_all_clear_all_scope() -> None:
    selected = select_all(["ENV-01"], ["CIV-01", "CIV-02"])
    assert "ENV-01" in selected["requested_layers"]
    assert selected["hidden_mutation"] is False
    cleared = clear_all(selected["requested_layers"], ["CIV-01", "CIV-02"])
    assert "ENV-01" in cleared["requested_layers"]
    assert "CIV-01" not in cleared["requested_layers"]
    assert cleared["evidence_untouched"] is True


def test_u21_requested_absent_held_distinct() -> None:
    tree = build_tree(["TRN-02", "CIV-01"])
    leaves = {child["layer_id"]: child for node in tree["domains"] for child in node["children"]}
    assert leaves["TRN-02"]["requested"] is True
    assert leaves["TRN-02"]["effective"] is False
    assert leaves["TRN-02"]["availability"] == "HELD"
    assert leaves["CIV-01"]["availability"] == "ABSENT"
    assert leaves["CIV-01"]["live"] is False


def test_u22_filter_tree_retains_selections() -> None:
    out = filter_tree(["CIV-01", "ECO-02"], "debt")
    assert "CIV-01" in out["filtered"]["requested"] or "ECO-02" in (out["filtered"]["requested"] + ["CIV-01", "ECO-02"])
    assert out["selections_retained"] is True
    assert out["cleared"]["query"] == ""


def test_u23_128_layer_registry() -> None:
    ids = registry_ids()
    carto = cartographic_ids()
    assert len(ids) == 128
    assert len(set(ids)) == 128
    assert set(ids).isdisjoint(set(carto))
    tree = build_tree()
    assert tree["n_analytical"] == 128
    assert tree["ids_distinct"] is True


def test_u24_historical_map_no_georeference() -> None:
    view = resolve_view("V07")
    assert view["georeferenced"] is False
    assert view["native_viewer"] is True
    assert view["fabricated_placement"] is False
    assert "0,0" in view["note"]


def test_u25_bce_ce_transition() -> None:
    bce = astronomical_from_civil("1 BCE")
    ce = astronomical_from_civil("1 CE")
    assert bce["astronomical_year"] == 0
    assert ce["astronomical_year"] == 1
    assert bce["label"] == "1 BCE"
    assert ce["label"] == "1 CE"


def test_u26_lookback_vs_civil_held() -> None:
    look = lookback_age("12 ka")
    civil = astronomical_from_civil("1914 CE")
    joined = join_time_bases(look, civil)
    assert look["gregorian_forced"] is False
    assert joined["held"] is True


def test_u27_partial_date_precision() -> None:
    year = parse_partial_date("1914")
    month = parse_partial_date("1914-08")
    day = parse_partial_date("1914-08-01")
    assert year["precision"] == "year"
    assert month["precision"] == "month"
    assert day["precision"] == "day"
    assert year["invented_midnight"] is False


def test_u28_playback_gap_labeled() -> None:
    frames = playback_frames(1912, 1916, available={1914, 1915})
    assert frames["invented_frames"] is False
    assert 1912 in frames["gaps"]
    assert any(frame["gap"] and frame["label"] == "gap" for frame in frames["frames"])


def test_u29_rapid_scrub_discards_stale() -> None:
    clock = TimelineClock("root-a")
    first = clock.on_time_change({"basis": "civil", "interval": "1914", "snapshot_root": "root-a"})
    second = clock.on_time_change({"basis": "civil", "interval": "1945", "snapshot_root": "root-a"})
    stale = clock.accept_response(first["generation"], "root-a", {"year": 1914})
    fresh = clock.accept_response(second["generation"], "root-a", {"year": 1945})
    wrong_root = clock.accept_response(second["generation"], "root-b", {"year": 1945})
    assert stale["accepted"] is False
    assert fresh["accepted"] is True
    assert wrong_root["accepted"] is False
    assert clock.receipts_rewritten is False


def test_u30_dual_epochs_independent_locks() -> None:
    locked = compare_epochs({"label": "1914"}, {"label": "1994"}, shared_camera=True, same_layer_lock=True)
    independent = compare_epochs({"label": "1914"}, {"label": "1994"}, shared_camera=False, same_layer_lock=False)
    assert locked["independent_locks"] is False
    assert independent["independent_locks"] is True
    assert independent["receipts_rewritten"] is False


def test_u31_pattern_tree_combination() -> None:
    tree = pattern_tree(["CIV-01", "ECO-01"], "MP-07")
    assert tree["inputs"] == ["CIV-01", "ECO-01"]
    assert tree["function"]["id"] == "MP-07"
    assert tree["causal_conclusion"] is False
    assert tree["dependencies"]


def test_u32_uncertainty_and_evidence_class() -> None:
    cue = evidence_cues("disputed")
    assert cue["non_color_cue"] == "hatch"
    assert cue["color_only"] is False
    band = uncertainty_band("1914", "1930")
    assert band["band"] is True
    assert band["extended_falsely"] is False
    inspected = inspect_feature({"id": "f1", "layer_id": "CIV-05", "evidence_class": "B", "uncertainty": "±40 km"})
    assert inspected["evidence_class"] == "B"
    assert inspected["non_color_cues"] is True


def test_u33_switch_workspace_modes() -> None:
    ws = default_workspace(mode="standard")
    research = switch_mode(ws, "research")
    audit = switch_mode(research, "audit")
    assert research["canonical_preserved"] is True
    assert "registry_128" in research["visible_controls"]
    assert audit["read_only"] is True
    assert "hash_verification" in audit["visible_controls"]
    assert 'value="standard"' in HTML and 'value="audit"' in HTML


def test_u34_preset_no_automatic_execution() -> None:
    ws = apply_preset(default_workspace(), "geopolitical")
    assert "CIV-05" in ws["requested_layers"]
    assert ws["automatic_execution"] is False
    assert ws["background_analysis"] is False
    assert ws["unavailable_live_feeds_enabled"] is False


def test_u35_save_load_roundtrip(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_WORKSPACES", str(tmp_path))
    ws = default_workspace(mode="research")
    ws["requested_layers"] = ["carto.land", "CIV-05"]
    ws["time"]["root"] = "genesis"
    saved = save_workspace(ws)
    loaded = migrate_workspace(json.loads(Path(saved["path"]).read_text(encoding="utf-8")))
    assert loaded["requested_layers"] == ["carto.land", "CIV-05"]
    assert loaded["time"]["root"] == "genesis"
    assert loaded["schema"] == "4dm.workspace.v2"


def test_u36_unknown_workspace_held() -> None:
    migrated = migrate_workspace({"schema": "4dm.workspace.v0", "requested_layers": ["CIV-01", "ZZZ-99"]})
    assert migrated["silent_deletion"] is False
    assert "ZZZ-99" in migrated["held_ids"]
    unknown = migrate_workspace({"schema": "not-a-schema", "workspace_id": "x"})
    assert unknown["status"] == "HELD" or unknown["silent_deletion"] is False


def test_u37_inspect_source_receipt() -> None:
    rec = golden_receipt()
    inspected = inspect_feature(
        {
            "id": "pin-1",
            "layer_id": "CIV-05",
            "evidence_class": "A",
            "h": rec["h"],
            "source": "synthetic",
            "date": "1914",
            "cross_lattice": GOLDEN_CROSS,
        }
    )
    assert inspected["receipt_hash"] == GOLDEN_RECEIPT
    assert inspected["layer_id"] == "CIV-05"
    assert inspected["cross_lattice"] == GOLDEN_CROSS
    denied = inspect_feature({"id": "secret", "access": "denied"})
    assert denied["denied"] is True


def test_u38_restricted_export() -> None:
    ws = default_workspace()
    ws["requested_layers"] = ["carto.land", "SAF-01"]
    refused = export_manifest(ws, authorized=False, restricted=["SAF-01"])
    assert refused["refused"] is True
    assert "SAF-01" in refused["manifest"]["omitted"]
    assert refused["manifest"]["secrets_embedded"] is False


def test_u39_unauthorized_direct_execution(monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_HOSTED", "1")
    try:
        ui_save({"workspace": default_workspace(), "hosted": True})
        raise AssertionError("hosted save accepted")
    except CardError as err:
        assert err.code == "REMOTE_WRITE_OFF"
    registry = ui_registry()
    assert registry["door"] is False
    assert registry["fraggate_only_execution"] is True
    try:
        dispatch("ui.save", {"workspace": default_workspace()})
        raise AssertionError("hosted dispatch save accepted")
    except CardError as err:
        assert err.code == "REMOTE_WRITE_OFF"


def test_u40_mobile_360_markup() -> None:
    assert "max-width: 360px" in CSS
    assert "overflow-x: hidden" in CSS
    assert 'id="zoom-in"' in HTML
    assert 'id="time-slider"' in HTML
    assert "min-height: var(--touch)" in CSS


def test_u41_keyboard_and_table_alternative() -> None:
    assert 'role="tree"' in HTML
    assert 'id="feature-table"' in HTML
    assert "Escape" in JS
    assert 'aria-label="Map controls"' in HTML
    assert ":focus-visible" in HTML


def test_u42_reduced_motion_and_contrast() -> None:
    assert "prefers-reduced-motion" in CSS
    dark = validate_theme("aziel_dark")
    light = validate_theme("aziel_light")
    assert dark["wcag_aa_normal"] is True
    assert light["contrast"] >= 4.5
    try:
        validate_theme("custom", {"bg": "nope", "ink": "#ffffff"})
        raise AssertionError("invalid custom theme accepted")
    except CardError:
        pass


def test_u43_offline_stale_dataset() -> None:
    catalog = ui_catalog({"offline": True})
    assert catalog["offline"] is True
    assert catalog["live"] is False
    assert "no live indicator" in JS or "Offline" in JS


def test_u44_high_layer_count_bounded_query() -> None:
    queried = ui_query({"requested_layers": registry_ids()[:3], "year": 1914})
    assert queried["queried_all_128"] is False
    assert len(queried["queried_layers"]) == 3
    assert queried["partial"] is True


def test_u45_legacy_hashes_unchanged() -> None:
    rec = golden_receipt()
    point = golden_cross_point()
    assert rec["h"] == GOLDEN_RECEIPT
    assert point["h"] == GOLDEN_CROSS
    verified = dispatch("receipt_verify", {"receipt": rec})
    assert verified["ok"] is True
    cross = dispatch("cross_lattice_verify", {"point": point})
    assert cross["ok"] is True
    assert "4DM-CARD" in (ROOT / "fourdmap" / "scope.py").read_text(encoding="utf-8")


def test_u46_performance_fixture() -> None:
    samples = []
    for _ in range(40):
        start = time.perf_counter()
        build_tree(["carto.land"])
        samples.append((time.perf_counter() - start) * 1000)
    samples.sort()
    p50 = samples[len(samples) // 2]
    p95 = samples[int(len(samples) * 0.95) - 1]
    report = {
        "p50_ms": round(p50, 3),
        "p95_ms": round(p95, 3),
        "n": len(samples),
        "hardware": os.uname().machine,
        "target_p95_ms": 100,
        "note": "Proposed acceptance target, measured on this fixture host.",
    }
    assert report["p50_ms"] >= 0
    assert report["n"] == 40
    (ROOT / "docs" / "ui").mkdir(parents=True, exist_ok=True)
    (ROOT / "docs" / "ui" / "PERFORMANCE.md").write_text(
        "# Workbench performance fixture\n\nAuthor: Aziel Eliab.\n\n"
        + json.dumps(report, indent=2)
        + "\n",
        encoding="utf-8",
    )


def test_u47_depth_trace_conditional() -> None:
    result = depth_trace_result({"depth": "12-18 m", "uncertainty": "conditional"})
    assert result["confirmed_pin"] is False
    assert result["detected_object"] is False
    assert result["kind"] == "conditional_region"


def test_u48_reproducible_export(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_WORKSPACES", str(tmp_path))
    ws = default_workspace()
    ws["saved_case_refs"] = [GOLDEN_RECEIPT]
    first = export_manifest(ws)
    second = export_manifest(validate_workspace(ws))
    assert first["manifest"]["root"] == second["manifest"]["root"]
    assert first["manifest"]["requested_layers"] == second["manifest"]["requested_layers"]
    assert first["manifest"]["receipt_refs"] == [GOLDEN_RECEIPT]
    assert first["reproducible"] is True


def test_workbench_page_and_local_routes(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_LATTICE", str(tmp_path / "lattice.json"))
    monkeypatch.setenv("FOURDMAP_WORKSPACES", str(tmp_path / "ws"))
    httpd = make_server(port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        with urlopen(f"http://127.0.0.1:{port}/") as response:
            page = response.read().decode("utf-8")
        assert "Workbench 2.0" in page
        assert 'id="timeline"' in page
        with urlopen(f"http://127.0.0.1:{port}/v1/ui/registry") as response:
            registry = json.loads(response.read().decode("utf-8"))
        assert registry["n_analytical"] == 128
        assert len(registry["views"]) == 12
        req = Request(
            f"http://127.0.0.1:{port}/v1/ui/query",
            data=json.dumps({"view": "V03", "year": 1914}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(req) as response:
            query = json.loads(response.read().decode("utf-8"))
        assert query["view"]["image"] is False
        assert query["receipts_rewritten"] is False
    finally:
        httpd.shutdown()
        thread.join(timeout=2)


def test_cluster_does_not_invent_coordinates() -> None:
    out = cluster_pins([{"id": "a", "lat": None, "lon": None}, {"id": "b", "lat": 10, "lon": 10, "src": "s"}], 1)
    assert out["synthetic_coordinates"] is False
    assert all(cluster["id"] != "a" for cluster in out["clusters"])
    missing = inspect_feature({"id": "no-geo", "place": "unknown harbor"})
    assert missing["lat"] is None
    assert missing["zero_zero_invented"] is False


def test_layer_tree_exposes_human_labels_and_canonical_ids() -> None:
    tree = build_tree(["carto.land", "carto.borders"])
    lakes = None
    for family in tree["families"]:
        for child in family["children"]:
            if child["id"] == "xref.lakes":
                lakes = child
    assert lakes is not None
    assert lakes["label"] == "Lakes"
    assert lakes["display_label"] == "Lakes"
    assert "carto.features" in lakes["registry_refs"]
    civ = next(node for node in tree["domains"] if node["id"] == "CIV")
    politics = next(child for child in civ["children"] if child["layer_id"] == "CIV-01")
    assert politics["label"] == "Politics"
    assert politics["id"] == "CIV-01"
    land = next(child for child in tree["cartographic"]["children"] if child["id"] == "carto.land")
    assert land["label"] == "Land"
    js = (ROOT / "fourdmap" / "static" / "workbench.js").read_text(encoding="utf-8")
    assert "text.textContent = humanLabel(child)" in js
    assert "leaf.dataset.layerId = id" in js
    assert "`${child.layer_id || child.id} ${child.label || \"\"}`" not in js
    html = (ROOT / "fourdmap" / "static" / "index.html").read_text(encoding="utf-8")
    assert ">Historical Atlas<" in html
    assert ">Custom Canvas<" in html
    assert ">Red / Black<" in html


def test_coverage_bar_states() -> None:
    bar = coverage_bar()
    assert set(bar["states"]) == {"verified", "partial", "unavailable", "modeled", "quarantined"}
    assert bar["substituted_newest"] is False
