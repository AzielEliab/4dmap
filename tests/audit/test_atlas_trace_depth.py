"""HA-11, HA-12, HA-13 acceptance tests."""

from __future__ import annotations

from fourdmap.audit.engines import run_engine
from fourdmap.card import make_card, verify_card
from fourdmap.example import EXAMPLE_PIN


def test_a01_same_map_bytes() -> None:
    out = run_engine("HA-11", {"action": "dedupe", "acquisitions": 2})
    assert out["finding"]["content_records"] == 1
    assert out["finding"]["receipts"] == 2


def test_a02_publication_vs_depicted() -> None:
    out = run_engine("HA-11", {"action": "dates", "publication_date": "1900", "depicted_date": "1800", "survey_date": "1790"})
    assert out["finding"]["interchangeable"] is False


def test_a03_poor_checkpoint_hold() -> None:
    out = run_engine("HA-11", {"action": "checkpoint", "rmse": 9, "tolerance": 1})
    assert out["finding"]["status"] == "HELD"


def test_a04_copied_map_family() -> None:
    assert run_engine("HA-11", {"action": "copied_family"})["finding"]["lineage_clusters"] == 1


def test_a05_unsupported_extrapolation() -> None:
    out = run_engine("HA-11", {"action": "extrapolate"})
    assert out["finding"]["forced_geometry"] is False


def test_a06_historic_river() -> None:
    out = run_engine("HA-11", {"action": "river", "geometries": ["t1", "t2"]})
    assert out["finding"]["time_specific"] is True


def test_a07_rights_hold() -> None:
    out = run_engine("HA-11", {"action": "rights"})
    assert out["finding"]["raw_copy"] is False


def test_a08_unplaced_map() -> None:
    out = run_engine("HA-11", {"action": "unplaced"})
    assert out["finding"]["globe_pin"] is None


def test_a09_unknown_alias() -> None:
    out = run_engine("HA-11", {"action": "alias", "candidates": ["A", "B"]})
    assert out["finding"]["forced"] is None


def test_a10_coverage() -> None:
    out = run_engine("HA-11", {"action": "coverage", "eligible": 100, "processed": 80, "held": 10, "unavailable": 10})
    assert out["finding"]["completion"] == "0.8"


def test_a11_folded_transform() -> None:
    out = run_engine("HA-11", {"action": "folded"})
    assert out["finding"]["raw_retained"] is True


def test_a12_closure_outside_slice() -> None:
    out = run_engine("HA-11", {"action": "closure", "slice": "1800", "closure_interval": {"start": "1914", "end": "1918"}})
    assert out["finding"]["closure_applied"] is False


def test_t01_speed_bound() -> None:
    out = run_engine("HA-12", {"action": "speed_bound", "speed_kmh": 10, "hours": 2})
    assert out["finding"]["outer_bound_km"] == "20"
    assert out["finding"]["point"] is None


def test_t02_missing_time_unbounded() -> None:
    out = run_engine("HA-12", {"action": "missing_time"})
    assert out["finding"]["region"] == "UNBOUNDED"


def test_t03_contradictory_anchors() -> None:
    out = run_engine("HA-12", {"action": "contradictory_anchors", "anchors": ["a", "b"]})
    assert out["finding"]["winner"] is None


def test_t04_cargo_hypothesis() -> None:
    out = run_engine("HA-12", {"action": "cargo"})
    assert out["finding"]["ship_branch"] == "hypothesis"


def test_t05_seabed_no_surface_advection() -> None:
    out = run_engine("HA-12", {"action": "seabed"})
    assert out["finding"]["surface_advection"] is False


def test_t06_missing_historical_weather() -> None:
    out = run_engine("HA-12", {"action": "weather"})
    assert out["finding"]["modern_as_observed"] is False


def test_t07_constant_current_drift() -> None:
    out = run_engine("HA-12", {"action": "drift", "speed_ms": 0.5, "seconds": 3600})
    assert out["finding"]["drift_km"] == "1.8"


def test_t08_nonsurvival_retained() -> None:
    out = run_engine("HA-12", {"action": "nonsurvival"})
    assert out["finding"]["normalized_onto_map"] is False


def test_t09_textual_subject() -> None:
    out = run_engine("HA-12", {"action": "textual"})
    assert out["finding"]["physical_existence_presumed"] is False


def test_t10_new_evidence_expands() -> None:
    out = run_engine("HA-12", {"action": "new_evidence"})
    assert out["finding"]["prior_run_retained"] is True


def test_t11_unjustified_priors() -> None:
    out = run_engine("HA-12", {"action": "priors"})
    assert out["finding"]["numeric_odds"] is None


def test_t12_dependent_reports() -> None:
    out = run_engine("HA-12", {"action": "dependent_reports"})
    assert out["finding"]["independent_likelihood"] is False


def test_t13_multimodal() -> None:
    out = run_engine("HA-12", {"action": "multimodal", "polygons": ["p1", "p2"]})
    assert out["finding"]["single_false_point"] is False


def test_t14_blind_metrics() -> None:
    out = run_engine("HA-12", {"action": "blind", "containment": True, "area": 12, "baseline": 40})
    assert out["finding"]["containment"] is True


def test_t15_no_path_conflict_under_model() -> None:
    out = run_engine("HA-12", {"action": "no_path"})
    assert out["finding"]["status"] == "CONFLICT_UNDER_MODEL"
    assert out["finding"]["absolute_impossibility"] is False


def test_t16_route_date_mismatch() -> None:
    out = run_engine("HA-12", {"action": "route_date"})
    assert out["finding"]["status"] == "HELD"


def test_s01_legacy_hash_unchanged() -> None:
    verify_card(EXAMPLE_PIN)
    card = make_card(id="keep", t="2026-09-10T00:00:00Z", src="synthetic", note="n")
    assert card["h"]


def test_s03_identical_frozen_simulation() -> None:
    a = run_engine("HA-12", {"action": "deterministic", "seed": "1", "config": "c"})
    b = run_engine("HA-12", {"action": "deterministic", "seed": "1", "config": "c"})
    assert a["finding"]["content_id"] == b["finding"]["content_id"]


def test_d01_to_d16() -> None:
    assert run_engine("HA-13", {"action": "D01", "d0": 0.2, "rise": 0.8})["finding"]["d1"] == "1"
    d02 = run_engine("HA-13", {"action": "D02", "d0": 0.8, "drop": 0.8})["finding"]
    assert d02["d1"] == "0" and d02["exposed"] is True
    assert run_engine("HA-13", {"action": "D03"})["finding"]["d_unchanged"] is True
    assert run_engine("HA-13", {"action": "D04", "new_xy": [1, 2]})["finding"]["along_path"] is True
    assert run_engine("HA-13", {"action": "D05"})["finding"]["depth"] is None
    assert run_engine("HA-13", {"action": "D06"})["finding"]["thickness_m"] == "0.0008"
    assert run_engine("HA-13", {"action": "D07"})["finding"]["double_counted"] is False
    assert run_engine("HA-13", {"action": "D08", "datum_a": "a", "datum_b": "b"})["finding"]["status"] == "HELD"
    assert run_engine("HA-13", {"action": "D09"})["finding"]["fabricated"] is False
    assert run_engine("HA-13", {"action": "D10"})["finding"]["d1"] == "1.00"
    interval = run_engine("HA-13", {"action": "D11"})["finding"]
    assert interval["interval"] == ["0.20", "1.40"]
    assert interval["probability_interval"] is False
    assert run_engine("HA-13", {"action": "D12"})["finding"]["covariance"] is True
    assert run_engine("HA-13", {"action": "D13"})["finding"]["forced_depth_region"] is False
    assert run_engine("HA-13", {"action": "D14"})["finding"]["prior_retained"] is True
    d15 = run_engine("HA-13", {"action": "D15"})["finding"]
    assert d15["precise_coordinates"] is None
    assert d15["excavation_guidance"] is False
    assert run_engine("HA-13", {"action": "D16", "absolute_error": 0.1, "interval_coverage": True, "failures": []})["finding"]["interval_coverage"] is True
