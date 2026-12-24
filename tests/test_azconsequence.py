"""AZConsequence pattern-chain ingest: fail-closed Plane C scenario links."""

from __future__ import annotations

import json
import math
from copy import deepcopy
from pathlib import Path

from fourdmap.azconsequence import (
    CROSS_DOMAIN,
    PATTERN_DOMAIN,
    SCHEMA,
    domain_hash,
    emit_cross_lattice,
    jcs_canonicalize,
    parse_json,
    pattern_hash,
    reset_azconsequence_chain,
    verify_cross_lattice,
    verify_pattern_chain,
)
from fourdmap.card import CardError, digest, make_card, verify_card
from fourdmap.cli import main
from fourdmap.ops import dispatch
from fourdmap.scope import GENESIS_PREV, LIVE_OPS

GOLDEN_GENESIS = {
    "schema": SCHEMA,
    "chain": "azconsequence",
    "link_kind": "scenario_link_only",
    "baseline_promotion": False,
    "personal": False,
    "public_info": True,
    "case_id": "synthetic-hvac-training",
    "receipt_hash": "11" * 32,
    "prev": GENESIS_PREV,
    "seq": "0",
    "recorded_at": "2026-12-23T00:00:00Z",
    "temporal_window": {"start": None, "end": None, "basis": None},
    "spatial_region": None,
    "top_scenarios": [
        {"id": "thermal", "label": "thermal", "posterior": 0.5629398, "feasible": True},
        {"id": "electrical", "label": "electrical", "posterior": 0.0750586, "feasible": True},
        {"id": "combined", "label": "combined", "posterior": 0.3502737, "feasible": True},
        {"id": "other", "label": "other", "posterior": 0.0117279, "feasible": True},
    ],
    "rank_unstable": True,
    "evidence_gaps": ["Family C unavailable"],
    "source_refs": [],
}

# Filled after the first canonical hash of GOLDEN_GENESIS. Domain: 4DM-PATTERN-AZCONSEQUENCE-V1.
GOLDEN_HASH = "10c98532100e0593c283953a8f8b957fcc018b40216f811fe4da9c774df92818"


def setup_function() -> None:
    reset_azconsequence_chain()


def teardown_function() -> None:
    reset_azconsequence_chain()


def _next(prev_entry: dict, **overrides) -> dict:
    row = deepcopy(GOLDEN_GENESIS)
    row["seq"] = str(int(prev_entry["seq"]) + 1)
    row["prev"] = prev_entry["h"]
    row["receipt_hash"] = "22" * 32
    row["recorded_at"] = "2026-12-23T00:01:00Z"
    row.update(overrides)
    return row


def _refuses(payload: dict, code: str | None = None) -> CardError:
    try:
        dispatch("azconsequence_ingest", payload)
        raise AssertionError("expected fail-closed refusal")
    except CardError as err:
        if code:
            assert err.code == code
        return err


def test_ops_are_listed() -> None:
    for op in (
        "azconsequence_status",
        "azconsequence_ingest",
        "azconsequence_verify",
        "azconsequence_export",
        "azconsequence_import",
        "azconsequence_cross",
    ):
        assert op in LIVE_OPS


def test_jcs_rfc8785_sample() -> None:
    parsed = parse_json(
        '{"numbers":[333333333.33333329,1E30,4.50,2e-3,1e-27],'
        '"string":"\\u20ac$\\u000F\\u000aA\'\\u0042\\u0022\\u005c\\\\\\"\\/",'
        '"literals":[null,true,false]}'
    )
    assert jcs_canonicalize(parsed) == (
        '{"literals":[null,true,false],'
        '"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27],'
        '"string":"€$\\u000f\\nA\'B\\"\\\\\\\\\\"/"}'
    )


def test_jcs_rejects_nan_inf_duplicates_and_unsupported() -> None:
    try:
        parse_json('{"a":1,"a":2}')
        raise AssertionError("duplicate keys accepted")
    except CardError as err:
        assert err.code == "AZC-DUP-KEY"
    try:
        parse_json('{"n":NaN}')
        raise AssertionError("NaN accepted")
    except CardError as err:
        assert err.code == "AZC-NAN"
    try:
        jcs_canonicalize({"n": math.inf})
        raise AssertionError("Infinity accepted")
    except CardError as err:
        assert err.code == "AZC-NAN"
    try:
        jcs_canonicalize({"n": {1, 2}})
        raise AssertionError("set accepted")
    except CardError as err:
        assert err.code == "AZC-JCS"


def test_golden_genesis_hash() -> None:
    digest_h = pattern_hash(GOLDEN_GENESIS)
    assert digest_h == GOLDEN_HASH
    assert len(digest_h) == 64
    core = dict(GOLDEN_GENESIS)
    assert domain_hash(PATTERN_DOMAIN, core) == digest_h


def test_valid_genesis_and_chained_ingest() -> None:
    first = dispatch("azconsequence_ingest", GOLDEN_GENESIS)
    assert first["ok"] is True
    assert first["seq"] == "0"
    assert first["prev"] == GENESIS_PREV
    assert first["h"] == GOLDEN_HASH
    assert first["plane"] == "C"
    assert first["baseline_promotion"] is False
    assert first["personal"] is False
    assert first["public_info"] is True
    assert first["public_write_endpoint"] is False
    second = dispatch("azconsequence_ingest", _next(first["entry"]))
    assert second["ok"] is True
    assert second["seq"] == "1"
    assert second["prev"] == first["h"]
    verified = dispatch("azconsequence_verify", {})
    assert verified["ok"] is True
    assert verified["n"] == 2
    assert verified["hashes"] == [first["h"], second["h"]]


def test_chain_verification_and_export_import() -> None:
    first = dispatch("azconsequence_ingest", GOLDEN_GENESIS)
    dispatch("azconsequence_ingest", _next(first["entry"]))
    exported = dispatch("azconsequence_export", {})
    reset_azconsequence_chain()
    imported = dispatch("azconsequence_import", {"bundle": exported})
    assert imported["n"] == 2
    checked = verify_pattern_chain(imported["entries"])
    assert checked["verified"] == 2


def test_personal_true_and_missing_personal_refuse() -> None:
    bad = deepcopy(GOLDEN_GENESIS)
    bad["personal"] = True
    _refuses(bad, "AZC-BOOL")
    missing = deepcopy(GOLDEN_GENESIS)
    del missing["personal"]
    _refuses(missing)


def test_public_info_false_and_missing_refuse() -> None:
    bad = deepcopy(GOLDEN_GENESIS)
    bad["public_info"] = False
    _refuses(bad, "AZC-BOOL")
    missing = deepcopy(GOLDEN_GENESIS)
    del missing["public_info"]
    _refuses(missing)


def test_baseline_promotion_true_refuses() -> None:
    bad = deepcopy(GOLDEN_GENESIS)
    bad["baseline_promotion"] = True
    _refuses(bad)


def test_wrong_link_kind_refuses() -> None:
    bad = deepcopy(GOLDEN_GENESIS)
    bad["link_kind"] = "baseline"
    _refuses(bad, "AZC-LINK-KIND")


def test_fabricated_zero_coords_refuse() -> None:
    bad = deepcopy(GOLDEN_GENESIS)
    bad["spatial_region"] = {"lat": 0, "lon": 0}
    _refuses(bad, "AZC-SPATIAL")
    geo = deepcopy(GOLDEN_GENESIS)
    geo["spatial_region"] = {"type": "Point", "coordinates": [0, 0]}
    _refuses(geo, "AZC-SPATIAL")
    unknown = deepcopy(GOLDEN_GENESIS)
    unknown["spatial_region"] = None
    ok = dispatch("azconsequence_ingest", unknown)
    assert ok["ok"] is True
    assert ok["entry"]["spatial_region"] is None


def test_nan_inf_values_refuse() -> None:
    bad = deepcopy(GOLDEN_GENESIS)
    bad["top_scenarios"][0]["posterior"] = math.nan
    _refuses(bad, "AZC-NAN")
    inf = deepcopy(GOLDEN_GENESIS)
    inf["top_scenarios"][0]["posterior"] = math.inf
    _refuses(inf, "AZC-NAN")


def test_broken_prev_and_seq_refuse() -> None:
    first = dispatch("azconsequence_ingest", GOLDEN_GENESIS)
    broken_prev = _next(first["entry"])
    broken_prev["prev"] = "ab" * 32
    _refuses(broken_prev, "AZC-PREV")
    broken_seq = _next(first["entry"])
    broken_seq["seq"] = "9"
    _refuses(broken_seq, "AZC-SEQ")
    genesis_seq = deepcopy(GOLDEN_GENESIS)
    reset_azconsequence_chain()
    genesis_seq["seq"] = "1"
    _refuses(genesis_seq, "AZC-SEQ")


def test_legacy_card_invariance() -> None:
    card = make_card(id="keep-card", t="2026-09-10T00:00:00Z", src="synthetic", note="legacy pin")
    before = json.dumps(card, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    before_h = card["h"]
    before_id = card["id"]
    cards = [card]
    dispatch("azconsequence_ingest", GOLDEN_GENESIS, cards)
    assert cards[0]["id"] == before_id
    assert cards[0]["h"] == before_h
    assert digest(cards[0]) == before_h
    verify_card(cards[0])
    after = json.dumps(cards[0], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert after == before


def test_cross_lattice_point_verification() -> None:
    first = dispatch("azconsequence_ingest", GOLDEN_GENESIS)
    card = make_card(t="2026-09-10T00:00:00Z", src="synthetic", note="tip")
    point = emit_cross_lattice(first["entry"], lattice_tip=card["h"])
    assert point["h"] == domain_hash(
        CROSS_DOMAIN,
        {key: point[key] for key in point if key not in {"h", "author"}},
    )
    checked = verify_cross_lattice(point)
    assert checked["ok"] is True
    via_op = dispatch("azconsequence_cross", {"entry": first["entry"], "lattice_tip": card["h"]})
    assert via_op["point"]["h"] == point["h"]
    broken = dict(point)
    broken["h"] = "00" * 32
    try:
        verify_cross_lattice(broken)
        raise AssertionError("broken cross-lattice hash accepted")
    except CardError as err:
        assert err.code == "HASH_FAIL"


def test_source_refs_stay_plane_c() -> None:
    row = deepcopy(GOLDEN_GENESIS)
    row["source_refs"] = ["aa" * 32]
    stored = dispatch("azconsequence_ingest", row)
    assert stored["entry"]["source_refs"] == ["aa" * 32]
    assert stored["source_refs_plane"] == "C"
    assert stored["promoted_to_plane_a"] is False


def test_non_bool_flags_refuse() -> None:
    for key, value in (("personal", 0), ("public_info", 1), ("baseline_promotion", "false")):
        bad = deepcopy(GOLDEN_GENESIS)
        bad[key] = value
        _refuses(bad, "AZC-BOOL")


def test_cli_ingest_export_import(tmp_path: Path, monkeypatch, capsys) -> None:
    chain_file = tmp_path / "azc-chain.json"
    lattice = tmp_path / "lattice.json"
    monkeypatch.setenv("FOURDMAP_AZCONSEQUENCE", str(chain_file))
    monkeypatch.setenv("FOURDMAP_LATTICE", str(lattice))
    envelope = tmp_path / "envelope.json"
    envelope.write_text(json.dumps(GOLDEN_GENESIS), encoding="utf-8")
    assert main(["azconsequence-ingest", "--json", "--envelope", str(envelope)]) == 0
    ingested = json.loads(capsys.readouterr().out)
    assert ingested["h"] == GOLDEN_HASH
    assert chain_file.is_file()
    assert not lattice.exists()
    exported = tmp_path / "export.json"
    assert main(["azconsequence-export", "--json", "-o", str(exported)]) == 0
    reset_azconsequence_chain()
    chain_file.unlink()
    assert main(["azconsequence-import", "--json", "--bundle", str(exported)]) == 0
    imported = json.loads(capsys.readouterr().out)
    assert imported["n"] == 1
    assert imported["tip"] == GOLDEN_HASH
