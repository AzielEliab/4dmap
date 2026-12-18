"""Phase 0 (4DM-LAYER-CONTRACT-1.0), Phase 1 MVP layers, and dual globe viewer tests.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

from fourdmap.card import CardError
from fourdmap.data_layers import (
    EPISTEMIC_LADDER,
    FRAG_OPS_MAP,
    LAYER_CONTRACT_SPEC,
    build_layer_card,
    build_layer_gap,
    build_layer_span,
    evaluate_layers_at_epoch,
    list_phase1_catalog,
    parse_signed_iso_epoch,
    phase1_fixture_cards,
    verify_layer_card,
)
from fourdmap.scope import PI_EMPTY
from fourdmap.server import make_server
from fourdmap.viewer import (
    VIEWER_ENGINES,
    VIEWER_MODES,
    detect_default_engine,
    resolve_viewer_engine,
    switch_viewer_state,
    viewer_config,
)

ROOT = Path(__file__).resolve().parents[1]
VALID_SHA = "a" * 64
GENESIS = "2026-12-18T00:00:00Z"


def _sample_source(**overrides):
    src = {
        "name": "NOAA ERSST v5",
        "url": "https://www.ncei.noaa.gov/products/extended-reconstructed-sst",
        "doi": "10.7289/V5T72FNM",
        "version": "v5",
        "license": "NOAA free open data",
        "commercial_ok": True,
        "file": "ersst.v5.185401.nc",
        "sha256": VALID_SHA,
    }
    src.update(overrides)
    return src


# ---------------------------------------------------------------------------
# Phase 0: 4DM-LAYER-CONTRACT-1.0
# ---------------------------------------------------------------------------


def test_epistemic_ladder_and_fraggate_ops_map() -> None:
    assert LAYER_CONTRACT_SPEC == "4DM-LAYER-CONTRACT-1.0"
    assert EPISTEMIC_LADDER == (
        "OBSERVED",
        "RECONSTRUCTED",
        "MODELED",
        "PROJECTED",
        "POSSIBILITY",
        "ABSENT",
    )
    assert FRAG_OPS_MAP["new_door"] is False
    assert FRAG_OPS_MAP["slug"] == "4dmap"
    for op in (
        "card_new",
        "card_pin",
        "card_span",
        "card_walk",
        "gap",
        "absence",
        "neighbor_cite",
        "plot",
        "verify_chain",
        "card_export",
    ):
        assert op in FRAG_OPS_MAP["ops"].values()


@pytest.mark.parametrize("tag", EPISTEMIC_LADDER)
def test_all_six_epistemic_tags_validate(tag: str) -> None:
    card = build_layer_card(
        layer="ocean.sst.ersst5",
        epistemic=tag,
        source=_sample_source(),
        t_axis={"valid_from": "1854-01-01", "valid_to": "1854-01-31", "precision": "month"},
        declared_at=GENESIS,
        fixture=True,
    )
    assert card["epistemic"] == tag
    assert card["installed"] is False
    assert card["engine_installed"] is False
    assert card["live"] is False
    assert verify_layer_card(card)["verified"] is True


def test_invalid_epistemic_tag_refused() -> None:
    with pytest.raises(CardError) as exc:
        build_layer_card(
            layer="ocean.sst.ersst5",
            epistemic="VERIFIED_TRUTH",
            source=_sample_source(),
            t_axis={"valid_from": "1854-01-01", "valid_to": "1854-01-31", "precision": "month"},
            declared_at=GENESIS,
        )
    assert exc.value.code == "4DM-EPISTEMIC-INVALID"


def test_signed_iso_bce_years_parse_and_order() -> None:
    assert parse_signed_iso_epoch("-9999") == (-9999, 1, 1)
    assert parse_signed_iso_epoch("-009999-01-01") == (-9999, 1, 1)
    assert parse_signed_iso_epoch("-5000") < parse_signed_iso_epoch("0000-01-01") < parse_signed_iso_epoch("1854-01-01")
    with pytest.raises(CardError) as exc:
        build_layer_card(
            layer="population.hyde33",
            epistemic="MODELED",
            source=_sample_source(),
            t_axis={"valid_from": "2000-01-01", "valid_to": "-9999-01-01", "precision": "year"},
            declared_at=GENESIS,
        )
    assert exc.value.code == "4DM-TIME-INVALID"


def test_backdate_refusal_on_gamma_while_historic_t_is_allowed() -> None:
    # Historic T (-9999 BCE) with ingest-time Γ succeeds
    ok_card = build_layer_card(
        layer="population.hyde33",
        epistemic="MODELED",
        source=_sample_source(name="HYDE 3.3", doi="10.24416/uu01-aezzit", license="CC BY 4.0"),
        t_axis={"valid_from": "-9999-01-01", "valid_to": "-9999-12-31", "precision": "millennium"},
        gamma_axis={"class": "cropland", "declared_at": GENESIS},
        declared_at=GENESIS,
        fixture=True,
    )
    assert verify_layer_card(ok_card)["verified"] is True

    # Γ declared_at earlier than card genesis -> 4DM-BACKDATE-REFUSE
    with pytest.raises(CardError) as exc:
        build_layer_card(
            layer="population.hyde33",
            epistemic="MODELED",
            source=_sample_source(),
            t_axis={"valid_from": "1992-01-01", "valid_to": "1992-12-31", "precision": "year"},
            gamma_axis={"class": "forest", "declared_at": "1992-01-01T00:00:00Z"},
            declared_at=GENESIS,
        )
    assert exc.value.code == "4DM-BACKDATE-REFUSE"

    # Explicit backdate_class flag -> 4DM-BACKDATE-REFUSE
    with pytest.raises(CardError) as exc2:
        build_layer_card(
            layer="population.hyde33",
            epistemic="MODELED",
            source=_sample_source(),
            t_axis={"valid_from": "1992-01-01", "valid_to": "1992-12-31", "precision": "year"},
            declared_at=GENESIS,
            extra={"backdate_class": True},
        )
    assert exc2.value.code == "4DM-BACKDATE-REFUSE"


def test_refusals_for_invent_truth_lumen_hash_honesty_and_noncommercial() -> None:
    with pytest.raises(CardError) as e_inv:
        build_layer_card(
            layer="ocean.sst.ersst5",
            epistemic="RECONSTRUCTED",
            source=_sample_source(),
            t_axis={"valid_from": "1854-01-01", "valid_to": "1854-01-31", "precision": "month"},
            declared_at=GENESIS,
            extra={"invent_mark": True},
        )
    assert e_inv.value.code == "4DM-INVENT-REFUSE"

    with pytest.raises(CardError) as e_truth:
        build_layer_card(
            layer="ocean.sst.ersst5",
            epistemic="RECONSTRUCTED",
            source=_sample_source(),
            t_axis={"valid_from": "1854-01-01", "valid_to": "1854-01-31", "precision": "month"},
            declared_at=GENESIS,
            extra={"truth_score": 0.99},
        )
    assert e_truth.value.code == "4DM-TRUTH-REFUSE"

    with pytest.raises(CardError) as e_lumen:
        build_layer_card(
            layer="ocean.sst.ersst5",
            epistemic="RECONSTRUCTED",
            source=_sample_source(),
            t_axis={"valid_from": "1854-01-01", "valid_to": "1854-01-31", "precision": "month"},
            declared_at=GENESIS,
            extra={"lumen_panel": True},
        )
    assert e_lumen.value.code == "4DM-LUMEN-REFUSE"

    with pytest.raises(CardError) as e_sha:
        build_layer_card(
            layer="ocean.sst.ersst5",
            epistemic="RECONSTRUCTED",
            source=_sample_source(sha256=""),
            t_axis={"valid_from": "1854-01-01", "valid_to": "1854-01-31", "precision": "month"},
            declared_at=GENESIS,
        )
    assert e_sha.value.code == "4DM-HASH-REQUIRED"

    for flag in ("installed", "engine_installed", "live"):
        with pytest.raises(CardError) as e_hon:
            build_layer_card(
                layer="ocean.sst.ersst5",
                epistemic="RECONSTRUCTED",
                source=_sample_source(),
                t_axis={"valid_from": "1854-01-01", "valid_to": "1854-01-31", "precision": "month"},
                declared_at=GENESIS,
                extra={flag: True},
            )
        assert e_hon.value.code == "4DM-HONESTY-REFUSE"

    # Non-commercial refused by default, allowed with explicit opt-in
    with pytest.raises(CardError) as e_nc:
        build_layer_card(
            layer="ocean.sst.hadisst1",
            epistemic="RECONSTRUCTED",
            source=_sample_source(commercial_ok=False, license="Private study and research only"),
            t_axis={"valid_from": "1870-01-01", "valid_to": "1870-01-31", "precision": "month"},
            declared_at=GENESIS,
        )
    assert e_nc.value.code == "4DM-NONCOMMERCIAL-REFUSE"

    opted_in = build_layer_card(
        layer="ocean.sst.hadisst1",
        epistemic="RECONSTRUCTED",
        source=_sample_source(commercial_ok=False, license="Private study and research only"),
        t_axis={"valid_from": "1870-01-01", "valid_to": "1870-01-31", "precision": "month"},
        declared_at=GENESIS,
        fixture=True,
        allow_non_commercial=True,
    )
    assert verify_layer_card(opted_in, allow_non_commercial=True)["verified"] is True


def test_tampered_card_hash_refused() -> None:
    card = phase1_fixture_cards()[0]
    tampered = dict(card)
    tampered["epistemic"] = "MODELED"
    with pytest.raises(CardError) as exc:
        verify_layer_card(tampered)
    assert exc.value.code == "4DM-HASH-MISMATCH"


# ---------------------------------------------------------------------------
# Phase 1: MVP Layers, Catalog, Spans & Empty-Era Gaps
# ---------------------------------------------------------------------------


def test_phase1_catalog_and_fixture_cards() -> None:
    cat = list_phase1_catalog()
    assert cat["installed"] is False
    assert cat["engine_installed"] is False
    assert cat["live"] is False
    assert cat["zero_spend"] is True
    by_id = {row["id"]: row for row in cat["layers"]}
    assert set(by_id) == {
        "base.natural_earth",
        "relief.gebco_2026",
        "ocean.sst.ersst5",
        "population.hyde33",
        "paths.flights",
    }
    assert by_id["ocean.sst.ersst5"]["source"]["doi"] == "10.7289/V5T72FNM"
    assert by_id["population.hyde33"]["source"]["doi"] == "10.24416/uu01-aezzit"
    assert by_id["population.hyde33"]["axes"]["T"]["valid_from"] == "-9999-01-01"
    assert by_id["paths.flights"]["held"] is True
    assert by_id["paths.flights"]["epistemic"] == "ABSENT"

    cards = phase1_fixture_cards()
    assert len(cards) == 4
    for c in cards:
        assert c["fixture"] is True
        assert c["installed"] is False
        assert c["live"] is False
        assert verify_layer_card(c)["verified"] is True


def test_phase1_epoch_evaluation_and_empty_era_gaps() -> None:
    # Deep time: 10,000 BCE (-9999)
    bce = evaluate_layers_at_epoch("-9999")
    assert bce["infilled"] is False
    bce_map = {r["id"]: r for r in bce["layers"]}
    assert bce_map["base.natural_earth"]["active"] is True
    assert bce_map["base.natural_earth"]["epistemic"] == "OBSERVED"
    assert bce_map["population.hyde33"]["active"] is True
    assert bce_map["population.hyde33"]["epistemic"] == "MODELED"
    assert bce_map["ocean.sst.ersst5"]["active"] is False
    assert bce_map["ocean.sst.ersst5"]["epistemic"] == "ABSENT"
    assert bce_map["ocean.sst.ersst5"]["pi"] == PI_EMPTY
    assert bce_map["relief.gebco_2026"]["active"] is False
    assert bce_map["paths.flights"]["held"] is True
    assert bce_map["paths.flights"]["pi"] == PI_EMPTY

    # 1854: ERSST v5 comes online as RECONSTRUCTED
    y1854 = evaluate_layers_at_epoch("1854-01-15")
    m1854 = {r["id"]: r for r in y1854["layers"]}
    assert m1854["ocean.sst.ersst5"]["active"] is True
    assert m1854["ocean.sst.ersst5"]["epistemic"] == "RECONSTRUCTED"
    assert m1854["relief.gebco_2026"]["active"] is False
    assert m1854["paths.flights"]["active"] is False

    # 2024: All 4 MVP layers active; flights still HELD / ABSENT
    y2024 = evaluate_layers_at_epoch("2024-06-01")
    m2024 = {r["id"]: r for r in y2024["layers"]}
    assert m2024["relief.gebco_2026"]["active"] is True
    assert m2024["paths.flights"]["held"] is True
    assert m2024["paths.flights"]["epistemic"] == "ABSENT"


def test_phase1_span_and_gap_builders() -> None:
    c1 = build_layer_card(
        layer="ocean.sst.ersst5",
        epistemic="RECONSTRUCTED",
        source=_sample_source(file="ersst.v5.185401.nc"),
        t_axis={"valid_from": "1854-01-01", "valid_to": "1854-01-31", "precision": "month"},
        declared_at=GENESIS,
        fixture=True,
    )
    c2 = build_layer_card(
        layer="ocean.sst.ersst5",
        epistemic="RECONSTRUCTED",
        source=_sample_source(file="ersst.v5.195401.nc", sha256="b" * 64),
        t_axis={"valid_from": "1954-01-01", "valid_to": "1954-01-31", "precision": "month"},
        declared_at=GENESIS,
        fixture=True,
    )
    span = build_layer_span(c1, c2, kind="century_anomaly_diff", basis="NOAA ERSST v5")
    assert span["op"] == "card_span"
    assert span["from_hash"] == c1["card_hash"]
    assert span["to_hash"] == c2["card_hash"]
    assert span["infilled"] is False
    assert span["live"] is False

    gap = build_layer_gap("ocean.sst.ersst5", "1800", valid_from="1854-01-01")
    assert gap["epistemic"] == "ABSENT"
    assert gap["pi"] == PI_EMPTY
    assert gap["infilled"] is False


# ---------------------------------------------------------------------------
# Dual Globe Viewer: Device Default + User Override + State Preservation
# ---------------------------------------------------------------------------


def test_device_default_resolver_mobile_vs_desktop() -> None:
    assert VIEWER_ENGINES == ("maplibre", "cesium")
    assert VIEWER_MODES == ("auto", "maplibre", "cesium")

    # Mobile UAs -> maplibre
    assert detect_default_engine(user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Mobile/15E148") == "maplibre"
    assert detect_default_engine(user_agent="Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Mobile") == "maplibre"

    # Narrow touch viewport without mobile UA -> maplibre
    assert detect_default_engine(user_agent="Mozilla/5.0", viewport_width=390, coarse_pointer=True) == "maplibre"
    assert detect_default_engine(user_agent="Mozilla/5.0", viewport_width=768, max_touch_points=5) == "maplibre"

    # Desktop / PC -> cesium
    assert detect_default_engine(user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/130.0", viewport_width=1440) == "cesium"
    assert detect_default_engine(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)", viewport_width=1920, coarse_pointer=False, max_touch_points=0) == "cesium"


def test_viewer_override_wins_and_clearing_returns_to_device_default() -> None:
    desktop_ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36"
    phone_ua = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Mobile/15E148"

    # Desktop default is cesium; explicit maplibre override wins
    r_desk_default = resolve_viewer_engine("auto", user_agent=desktop_ua, viewport_width=1440)
    assert r_desk_default["engine"] == "cesium"
    assert r_desk_default["overridden"] is False

    r_desk_override = resolve_viewer_engine("maplibre", user_agent=desktop_ua, viewport_width=1440)
    assert r_desk_override["engine"] == "maplibre"
    assert r_desk_override["overridden"] is True
    assert r_desk_override["device_default"] == "cesium"

    # Clearing override returns to desktop default (cesium)
    r_desk_cleared = resolve_viewer_engine(None, user_agent=desktop_ua, viewport_width=1440)
    assert r_desk_cleared["engine"] == "cesium"
    assert r_desk_cleared["overridden"] is False

    # Phone default is maplibre; explicit cesium override wins; clearing returns to maplibre
    r_phone_override = resolve_viewer_engine("cesium", user_agent=phone_ua, viewport_width=390, coarse_pointer=True)
    assert r_phone_override["engine"] == "cesium"
    assert r_phone_override["overridden"] is True
    assert r_phone_override["device_default"] == "maplibre"

    r_phone_cleared = resolve_viewer_engine("auto", user_agent=phone_ua, viewport_width=390, coarse_pointer=True)
    assert r_phone_cleared["engine"] == "maplibre"
    assert r_phone_cleared["overridden"] is False


def test_switch_viewer_state_preserves_epoch_layers_and_keyless_invariants() -> None:
    initial = {
        "epoch": "-9999",
        "active_layers": ["base.natural_earth", "population.hyde33", "ocean.sst.ersst5"],
    }
    s_maplibre = switch_viewer_state(initial, "maplibre", viewport_width=1440)
    s_cesium = switch_viewer_state(s_maplibre, "cesium", viewport_width=1440)

    assert s_maplibre["engine"] == "maplibre"
    assert s_cesium["engine"] == "cesium"
    assert s_cesium["epoch"] == "-9999"
    assert s_cesium["epoch_year"] == -9999
    assert s_cesium["active_layers"] == initial["active_layers"]
    assert s_cesium["keyless"] is True
    assert s_cesium["cesium_ion_token"] is None
    assert s_cesium["installed"] is False
    assert s_cesium["live"] is False
    # ERSST v5 is out of range at -9999 so its gap is preserved identically across both engines
    assert [g["layer"] for g in s_maplibre["gaps"]] == [g["layer"] for g in s_cesium["gaps"]]
    assert any(g["layer"] == "ocean.sst.ersst5" and g["pi"] == PI_EMPTY for g in s_cesium["gaps"])

    cfg = viewer_config("auto", viewport_width=1440)
    assert cfg["keyless"] is True
    assert cfg["cesium_ion_token"] is None
    assert cfg["zero_spend"] is True
    assert cfg["installed"] is False
    assert cfg["live"] is False


def test_server_exposes_phase1_and_dual_viewer_endpoints() -> None:
    server = make_server("127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        cat = json.loads(urlopen(f"{base}/v1/layers/catalog").read().decode("utf-8"))
        assert cat["contract"] == LAYER_CONTRACT_SPEC
        assert len(cat["layers"]) == 5

        ep = json.loads(urlopen(f"{base}/v1/layers/epoch?epoch=-9999").read().decode("utf-8"))
        assert ep["epoch_year"] == -9999
        assert ep["infilled"] is False

        req_phone = Request(f"{base}/v1/viewer/config", headers={"User-Agent": "Mozilla/5.0 (iPhone) Mobile"})
        cfg_phone = json.loads(urlopen(req_phone).read().decode("utf-8"))
        assert cfg_phone["resolved"]["engine"] == "maplibre"
        assert cfg_phone["cesium_ion_token"] is None

        req_pc = Request(f"{base}/v1/viewer/config", headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
        cfg_pc = json.loads(urlopen(req_pc).read().decode("utf-8"))
        assert cfg_pc["resolved"]["engine"] == "cesium"
        assert cfg_pc["cesium_ion_token"] is None

        js = urlopen(f"{base}/static/viewer_engine.js").read().decode("utf-8")
        assert "detectDefaultEngine" in js
        assert "cesiumIonToken: null" in js
    finally:
        server.shutdown()
        server.server_close()


def test_viewer_engine_js_module_behavior_via_node() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    js_path = (ROOT / "fourdmap" / "static" / "viewer_engine.js").resolve().as_uri()
    script = f"""
import assert from "node:assert/strict";
import {{
  STORAGE_KEY,
  detectDefaultEngine,
  resolveViewerEngine,
  loadViewerPreference,
  saveViewerPreference,
  clearViewerPreference,
  createViewerState,
  switchViewerEngine,
}} from {json.dumps(js_path)};

const mem = new Map();
const storage = {{
  getItem: (k) => (mem.has(k) ? mem.get(k) : null),
  setItem: (k, v) => mem.set(k, String(v)),
  removeItem: (k) => mem.delete(k),
}};

const phoneEnv = {{ userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0) Mobile", viewportWidth: 390, coarsePointer: true, maxTouchPoints: 5 }};
const touchNarrowEnv = {{ userAgent: "Mozilla/5.0", viewportWidth: 768, coarsePointer: true, maxTouchPoints: 2 }};
const desktopEnv = {{ userAgent: "Mozilla/5.0 (X11; Linux x86_64) Chrome/130.0", viewportWidth: 1440, coarsePointer: false, maxTouchPoints: 0 }};

assert.equal(detectDefaultEngine(phoneEnv), "maplibre");
assert.equal(detectDefaultEngine(touchNarrowEnv), "maplibre");
assert.equal(detectDefaultEngine(desktopEnv), "cesium");

assert.equal(loadViewerPreference(storage), "auto");
saveViewerPreference("maplibre", storage);
assert.equal(mem.get(STORAGE_KEY), "maplibre");
assert.equal(resolveViewerEngine(loadViewerPreference(storage), desktopEnv).engine, "maplibre");
assert.equal(resolveViewerEngine(loadViewerPreference(storage), desktopEnv).overridden, true);

clearViewerPreference(storage);
assert.equal(loadViewerPreference(storage), "auto");
assert.equal(resolveViewerEngine(loadViewerPreference(storage), desktopEnv).engine, "cesium");
assert.equal(resolveViewerEngine(loadViewerPreference(storage), desktopEnv).overridden, false);

const catalog = [
  {{ id: "base.natural_earth", title: "Natural Earth", held: false, epistemic: "OBSERVED", axes: {{ T: {{ valid_from: null, valid_to: null }} }} }},
  {{ id: "ocean.sst.ersst5", title: "NOAA ERSST v5", held: false, epistemic: "RECONSTRUCTED", axes: {{ T: {{ valid_from: "1854-01-01", valid_to: "2026-12-31" }} }} }},
  {{ id: "population.hyde33", title: "HYDE 3.3", held: false, epistemic: "MODELED", axes: {{ T: {{ valid_from: "-9999-01-01", valid_to: "2025-12-31" }} }} }},
  {{ id: "paths.flights", title: "Flight Tracks", held: true, epistemic: "ABSENT", axes: {{ T: {{ valid_from: "2013-01-01", valid_to: null }} }} }},
];

let st = createViewerState({{ preference: "auto", epoch: "-9999", activeLayers: ["base.natural_earth", "population.hyde33", "ocean.sst.ersst5"], catalogLayers: catalog, env: desktopEnv }});
assert.equal(st.engine, "cesium");
assert.equal(st.cesiumIonToken, null);
assert.equal(st.keyless, true);
assert.equal(st.evaluation.gaps.some((g) => g.layer === "ocean.sst.ersst5" && g.pi === "Π-EMPTY"), true);

st = switchViewerEngine(st, "maplibre", desktopEnv, storage);
assert.equal(st.engine, "maplibre");
assert.equal(st.epoch, "-9999");
assert.deepEqual(st.activeLayers, ["base.natural_earth", "population.hyde33", "ocean.sst.ersst5"]);
assert.equal(st.evaluation.gaps.some((g) => g.layer === "ocean.sst.ersst5" && g.pi === "Π-EMPTY"), true);

st = switchViewerEngine(st, "auto", desktopEnv, storage);
assert.equal(st.engine, "cesium");
assert.equal(st.overridden, false);
console.log("JS_VIEWER_ENGINE_OK");
"""
    proc = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"node failed: {proc.stderr}"
    assert "JS_VIEWER_ENGINE_OK" in proc.stdout
