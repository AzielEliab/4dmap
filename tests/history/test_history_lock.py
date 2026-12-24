"""History Lock acceptance H05-H16."""

from __future__ import annotations

import pytest

from fourdmap.card import CardError, make_card
from fourdmap.history.admission import legal_lifecycle
from fourdmap.history.engine import HistoryEngine
from fourdmap.history.geo import overlapping_boundaries, parse_geo
from fourdmap.history.timespec import bce_year, overlaps, year_1307
from fourdmap.ops import dispatch


def _stage(**extra):
    payload = {
        "text": extra.pop("text", "synthetic source"),
        "selector": extra.pop("selector", "row-1"),
        "rights_status": extra.pop("rights_status", "approved"),
        "source_class": extra.pop("source_class", "first_hand"),
        "literal": extra.pop("literal", "1307"),
        **extra,
    }
    return dispatch("history_source_stage", payload)


def test_h05_two_children_from_same_prev() -> None:
    eng = HistoryEngine()
    first = eng.stage({"text": "root", "selector": "s", "rights_status": "approved", "source_class": "first_hand"})
    fork = eng.fork_receipt({"prev": first["h"], "rail": "evidence"})
    assert fork["winner"] is None
    assert fork["forks_kept"] is True
    verified = eng.verify()
    assert any(len(f["child_hashes"]) > 1 for f in verified["forks"])


def test_h06_replay_identical_acquisition_dedupes_blob() -> None:
    a = _stage(text="same-bytes")
    b = _stage(text="same-bytes")
    assert a["bytes_hash"] == b["bytes_hash"]
    assert b["deduped"] is True
    assert a["candidate_id"] != b["candidate_id"]


def test_h07_same_event_copies_keep_lineage() -> None:
    a = _stage(text="copy-a", lineage_group="event-1")
    dispatch("history_admit", {"candidate_id": a["candidate_id"], "selector": "row-1", "rights_status": "approved"})
    b = _stage(text="copy-b", lineage_group="event-1")
    dispatch("history_admit", {"candidate_id": b["candidate_id"], "selector": "row-1", "rights_status": "approved"})
    listed = dispatch("history_event_list", {})
    groups = {c.get("obs_id") for c in listed["cards"]}
    assert listed["n"] == 2
    assert len(groups) == 2


def test_h08_scripture_unknown_event_time_no_map_point() -> None:
    eng = HistoryEngine()
    out = eng.scripture_attestation(
        {
            "text": "In the beginning",
            "selector": "Gen.1.1",
            "rights_status": "approved",
            "place_words": "unresolved",
        }
    )
    assert out["event_time_unknown"] is True
    assert out["map_point"] is None
    assert out["literal"] == "In the beginning"


def test_h09_bill_passed_not_enacted() -> None:
    rec = legal_lifecycle({"lifecycle": "passed"})
    assert rec["enacted_law"] is False
    assert rec["passed"] is True
    assert rec["separate_states"] is True


def test_h10_modeled_demographic_stays_b() -> None:
    eng = HistoryEngine()
    out = eng.modeled_demographic({"text": "official modeled population 1", "value": "1", "selector": "t1", "rights_status": "approved"})
    assert out["plane"] == "B"
    assert out["admitted_as_A"] is False


def test_h11_missing_selector_or_license_quarantine() -> None:
    staged = dispatch(
        "history_source_stage",
        {"text": "no selector", "rights_status": "pending", "source_class": "first_hand"},
    )
    assert staged["state"] in {"quarantine", "pending"}
    refused = dispatch("history_admit", {"candidate_id": staged["candidate_id"]})
    assert refused["ok"] is False


def test_h12_year_1307_and_bce() -> None:
    spec = year_1307()
    assert spec["precision"] == "year"
    assert spec["start"]["year"] == "1307"
    assert spec["end_exclusive"]["year"] == "1308"
    bce = bce_year(1, astronomical=True)
    assert bce["astronomical_year"] == 0
    civil = bce_year(1, astronomical=False)
    assert civil["era_convention"] == "civil_bce_ce"


def test_h13_unknown_age_and_unplaced() -> None:
    geo = parse_geo({"kind": "unplaced", "place_words": "somewhere"})
    assert geo["lat"] is None and geo["lon"] is None
    with pytest.raises(CardError):
        parse_geo({"kind": "point", "lat": 0, "lon": 0, "crs": "WGS84"})
    listed = dispatch("history_event_list", {})
    assert "unplaced" in listed


def test_h14_overlapping_boundary_claims_kept() -> None:
    kept = overlapping_boundaries(
        [
            {"id": "a", "claim": "source-a"},
            {"id": "b", "claim": "source-b"},
        ]
    )
    assert all(item["winner"] is None and item["kept"] for item in kept)
    assert len(kept) == 2


def test_h15_retraction_preserves_history() -> None:
    staged = _stage(text="retract-me")
    admitted = dispatch("history_admit", {"candidate_id": staged["candidate_id"], "selector": "row-1", "rights_status": "approved"})
    retracted = dispatch("history_retract", {"target_hash": admitted["h"], "reason": "correction"})
    assert retracted["history_preserved"] is True
    verified = dispatch("history_verify", {})
    hashes = verified["rails"]["evidence"]["hashes"]
    assert admitted["h"] in hashes
    assert retracted["h"] in hashes


def test_h16_checkpoint_wrong_key_fails() -> None:
    ckpt = dispatch("mesh_checkpoint", {"key": "fixture-checkpoint-key"})
    ok = dispatch("mesh_verify", {"checkpoint": ckpt["checkpoint"], "key": "fixture-checkpoint-key"})
    assert ok["ok"] is True
    with pytest.raises(CardError) as err:
        dispatch("mesh_verify", {"checkpoint": ckpt["checkpoint"], "key": "wrong-key"})
    assert err.value.code == "CHECKPOINT_FAIL"


def test_legacy_bridge_does_not_rewrite_card() -> None:
    card = make_card(id="bridge-1", t="2026-09-10T00:00:00Z", src="synthetic", note="bridge")
    before = card["h"]
    eng = HistoryEngine()
    out = eng.bridge_legacy(card, recorded_at="2026-12-23T00:00:00Z")
    assert card["h"] == before
    assert out["card_h"] == before
    assert out["rewritten"] is False


def test_half_open_touching_endpoints_do_not_overlap() -> None:
    a = {"basis": "civil", "precision": "year", "start": {"year": "100", "month": 1, "day": 1}, "end_exclusive": {"year": "110", "month": 1, "day": 1}}
    b = {"basis": "civil", "precision": "year", "start": {"year": "110", "month": 1, "day": 1}, "end_exclusive": {"year": "120", "month": 1, "day": 1}}
    assert overlaps(a, b) is False
