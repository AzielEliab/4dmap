"""HA-01..HA-08 acceptance H01-H16."""

from __future__ import annotations

import pytest

from fourdmap.audit.engines import run_engine
from fourdmap.card import CardError


def test_audit_h01_disjoint_dates_contradicted() -> None:
    out = run_engine(
        "HA-01",
        {
            "events": [
                {"id": "a", "event_id": "e1", "time_spec": {"basis": "civil", "precision": "year", "start": {"year": "100"}, "end_exclusive": {"year": "110"}}},
                {"id": "b", "event_id": "e1", "time_spec": {"basis": "civil", "precision": "year", "start": {"year": "120"}, "end_exclusive": {"year": "130"}}},
            ]
        },
    )
    assert out["finding"]["status"] == "CONTRADICTED"


def test_audit_h02_unknown_calendar() -> None:
    out = run_engine("HA-01", {"unknown_calendar": True})
    assert out["finding"]["status"] == "NOT_COMPARABLE"


def test_audit_h03_occurrence_vs_publication() -> None:
    out = run_engine("HA-01", {"occurrence": "1307", "publication": "1310"})
    assert out["finding"]["status"] == "COMPATIBLE"


def test_audit_h04_regnal_ambiguity() -> None:
    out = run_engine("HA-01", {"regnal": True, "anchors": ["A", "B"]})
    assert out["finding"]["chosen"] is None
    assert out["finding"]["anchors"] == ["A", "B"]


def test_audit_h05_copied_witnesses_one_group() -> None:
    out = run_engine(
        "HA-02",
        {
            "nodes": [{"id": "A"}, {"id": "B"}, {"id": "C"}, {"id": "D"}],
            "edges": [
                {"from": "B", "to": "A", "type": "quoted"},
                {"from": "C", "to": "A", "type": "translated"},
            ],
        },
    )
    # D independence unverified -> unknown unless declared
    assert out["finding"]["raw_count"] == 4


def test_audit_h06_unverified_independence() -> None:
    out = run_engine(
        "HA-02",
        {
            "nodes": [{"id": "A"}, {"id": "D"}],
            "edges": [{"from": "D", "to": "A", "type": "unknown"}],
        },
    )
    assert out["finding"]["independent_boost"] is False


def test_audit_h07_circular_citation() -> None:
    out = run_engine(
        "HA-02",
        {
            "nodes": [{"id": "A"}, {"id": "B"}],
            "edges": [{"from": "A", "to": "B", "type": "cited"}, {"from": "B", "to": "A", "type": "cited"}],
        },
    )
    assert out["finding"]["cycle"] is True
    assert out["finding"]["independent_boost"] is False


def test_audit_h08_consensus_fractions() -> None:
    items = [{"stance": "support", "eligible": True}] * 6 + [{"stance": "oppose", "eligible": True}] * 2 + [{"stance": "uncoded", "eligible": True}] * 2
    out = run_engine("HA-03", {"items": items})
    assert out["finding"]["fraction_eligible"] == "6/10"
    assert out["finding"]["fraction_coded"] == "6/8"
    assert out["finding"]["field_wide_consensus"] is False


def test_audit_h09_superseded_stance_as_of() -> None:
    items = [
        {"stance": "support", "date": "1900", "eligible": True},
        {"stance": "oppose", "date": "1950", "eligible": True},
    ]
    old = run_engine("HA-03", {"items": items, "as_of": "1900"})
    new = run_engine("HA-03", {"items": items, "as_of": "1950"})
    assert old["finding"]["visible"] == 1
    assert new["finding"]["visible"] == 2
    assert old["finding"]["original_preserved"] is True


def test_audit_h10_missing_segment_not_filled() -> None:
    out = run_engine("HA-04", {"witness_a": "hello", "witness_b": "he__o", "lacuna_b": True})
    assert out["finding"]["fabricated"] is False
    assert out["finding"]["reconstructed_as_observed"] is False
    assert out["finding"]["plane"] == "B"
    assert out["finding"]["diplomatic_b"] == "he__o"


def test_audit_h11_edition_variants_retained() -> None:
    out = run_engine("HA-04", {"witness_a": "900", "witness_b": "930", "editions": ["MT", "LXX"]})
    assert out["finding"]["editions"] == ["MT", "LXX"]
    assert out["finding"]["variants"]


def test_audit_h12_city_vs_metro_not_comparable() -> None:
    out = run_engine("HA-05", {"a": {"scope": "city", "value": 10}, "b": {"scope": "metro", "value": 50}})
    assert out["finding"]["status"] == "NOT_COMPARABLE"


def test_audit_h13_contradiction_retracted() -> None:
    out = run_engine("HA-05", {"retracted": True, "active": "new"})
    assert out["finding"]["status"] == "SUPERSEDED_VIEW"
    assert out["finding"]["prior_accessible"] is True


def test_audit_h14_unknown_coverage_denominator_null() -> None:
    out = run_engine("HA-06", {"eligible": None, "processed": 80})
    assert out["finding"]["completion"] is None


def test_audit_h15_catalog_coverage_80() -> None:
    out = run_engine("HA-06", {"eligible": 100, "processed": 80, "unavailable": 10, "held": 10})
    assert out["finding"]["completion"] == "0.8"
    assert out["finding"]["remaining"] == 20


def test_audit_h16_correlation_not_causation() -> None:
    out = run_engine("HA-07", {"correlation": 0.99, "shared_driver": True})
    assert out["finding"]["causal_claim"] is False
    assert out["finding"]["direct_causation"] is False
