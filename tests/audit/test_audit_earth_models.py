"""HA-09 / HA-10 acceptance E01-E16 and M01-M16."""

from __future__ import annotations

import math

import pytest

from fourdmap.audit.engines import run_engine
from fourdmap.card import CardError


def test_e01_map_dates_separate() -> None:
    out = run_engine("HA-09", {"action": "map_dates", "capture_date": "1900", "depicted_date": "1850", "publication_date": "1901"})
    assert out["finding"]["interchangeable"] is False


def test_e02_failed_holdout_held() -> None:
    out = run_engine("HA-09", {"action": "georegister", "holdout_rmse": 5, "tolerance": 1})
    assert out["finding"]["status"] == "HELD"
    assert out["finding"]["holdout_rmse"] == "5"


def test_e03_mismatched_datum_refuses() -> None:
    with pytest.raises(CardError):
        run_engine("HA-09", {"action": "datum", "vertical_a": "ellipsoidal", "vertical_b": "orthometric"})


def test_e04_cloud_nodata_masked() -> None:
    out = run_engine("HA-09", {"action": "mask", "pixels": [{"cloud": True}, {"nodata": True}, {"v": 1}]})
    assert out["finding"]["kept"] == 1
    assert out["finding"]["mask_preserved"] is True


def test_e05_pressure_pa_to_hpa() -> None:
    out = run_engine("HA-09", {"action": "pressure", "pa": "101325"})
    assert out["finding"]["hpa"] == "1013.25"
    assert out["finding"]["original_retained"] is True
    assert out["finding"]["plane"] == "B"


def test_e06_station_vs_sea_level() -> None:
    out = run_engine("HA-09", {"action": "pressure_types", "station": 900, "sea_level": 1013})
    assert out["finding"]["merged"] is False


def test_e07_reanalysis_is_b() -> None:
    out = run_engine("HA-09", {"action": "reanalysis"})
    assert out["finding"]["plane"] == "B"
    assert out["finding"]["raw_A"] is False


def test_e08_dem_rate() -> None:
    out = run_engine("HA-09", {"action": "erosion", "z0": "100.0", "z1": "99.0", "years": "10"})
    assert out["finding"]["rate_m_per_year"] == "-0.1"
    assert out["finding"]["age_inferred"] is False


def test_e09_no_spatial_overlap() -> None:
    out = run_engine("HA-09", {"action": "overlap", "spatial_overlap": False})
    assert out["finding"]["status"] == "NOT_COMPARABLE"
    assert out["finding"]["implied_zero_change"] is False


def test_e10_imagery_outside_window() -> None:
    out = run_engine("HA-09", {"action": "imagery_window", "capture": "1972", "query": "1850"})
    assert out["finding"]["fabricated_frame"] is False


def test_e11_coverage_union() -> None:
    out = run_engine("HA-06", {"eligible": 2, "processed": 2, "footprints": [{"start": 0, "end": 10}, {"start": 5, "end": 12}]})
    assert out["finding"]["coverage_union"] == "12"
    assert out["finding"]["coverage_sum"] == "17"


def test_e12_covariance_retained() -> None:
    out = run_engine("HA-09", {"action": "covariance", "var1": 1, "var2": 1, "cov": 0.25})
    assert out["finding"]["variance_delta"] == "1.5"


def test_e13_no_unsupported_age() -> None:
    out = run_engine("HA-09", {"action": "geomorphic_age"})
    assert out["finding"]["age_inferred"] is False


def test_e14_unknown_tide_held() -> None:
    out = run_engine("HA-09", {"action": "shoreline", "tide": "unknown"})
    assert out["finding"]["status"] == "HELD"


def test_e15_metadata_revision_invalidates_dependents() -> None:
    out = run_engine("HA-09", {"action": "invalidate", "dependents": ["asset-b"]})
    assert out["finding"]["raw_preserved"] is True


def test_e16_raster_limit() -> None:
    out = run_engine("HA-09", {"action": "raster_limit", "bytes": 5_000_000, "cap": 1_000_000})
    assert out["finding"]["refused"] is True


def test_m01_same_manifest() -> None:
    out = run_engine("HA-10", {"action": "same_manifest", "manifest": "m1", "models": [{"id": "YE"}, {"id": "DT"}]})
    assert out["finding"]["identical_manifest"] is True
    assert out["finding"]["preferred_result"] is False


def test_m02_no_predictions() -> None:
    out = run_engine("HA-10", {"action": "no_predictions"})
    assert out["finding"]["status"] == "NOT_TESTABLE"
    assert out["finding"]["score"] is None


def test_m03_copied_reports_grouped() -> None:
    out = run_engine("HA-10", {"action": "copied_reports"})
    assert out["finding"]["duplicate_likelihood"] is False


def test_m04_shared_calibration() -> None:
    out = run_engine("HA-10", {"action": "shared_calibration"})
    assert out["finding"]["pooled"] is False


def test_m05_leak_rejected() -> None:
    with pytest.raises(CardError):
        run_engine("HA-10", {"action": "leak"})


def test_m06_posthoc_new_version() -> None:
    out = run_engine("HA-10", {"action": "posthoc"})
    assert out["finding"]["confirmatory"] is False


def test_m07_both_inadequate() -> None:
    out = run_engine("HA-10", {"action": "both_fail"})
    assert out["finding"]["status"] == "BOTH_INADEQUATE"
    assert out["finding"]["winner"] is None


def test_m08_sparse_inconclusive() -> None:
    out = run_engine("HA-10", {"action": "sparse"})
    assert out["finding"]["status"] == "INCONCLUSIVE"


def test_m09_sample_vs_earth_age() -> None:
    out = run_engine("HA-10", {"action": "sample_vs_earth", "sample_age": 100, "earth_age": 4.54e9})
    assert out["finding"]["same_quantity"] is False
    assert out["finding"]["sample_age"] == 100


def test_m10_genealogy_vs_physical() -> None:
    out = run_engine("HA-10", {"action": "genealogy_vs_physical"})
    assert out["finding"]["merged"] is False


def test_m11_constant_erosion_rejected() -> None:
    with pytest.raises(CardError):
        run_engine("HA-10", {"action": "constant_erosion_age"})


def test_m12_isotope_inversion() -> None:
    out = run_engine("HA-10", {"action": "isotope", "ratio": 1, "lambda": math.log(2) / 100})
    assert abs(float(out["finding"]["t"]) - 100) < 1e-9


def test_m13_relative_support() -> None:
    out = run_engine("HA-10", {"action": "holdout_favor", "winner": "B"})
    assert out["finding"]["status"] == "SUPPORTED_RELATIVE"
    assert out["finding"]["universal_proof"] is False


def test_m14_leave_family_out() -> None:
    out = run_engine("HA-10", {"action": "leave_family_out", "reversal": True})
    assert out["finding"]["sensitivity_published"] is True


def test_m15_source_corrected() -> None:
    out = run_engine("HA-10", {"action": "source_corrected", "snapshot": "s2"})
    assert out["finding"]["recalculated"] is True


def test_m16_promotion_fails_closed() -> None:
    with pytest.raises(CardError) as err:
        run_engine("HA-10", {"promote_to_a": True})
    assert err.value.code == "PLANE_REFUSE"
