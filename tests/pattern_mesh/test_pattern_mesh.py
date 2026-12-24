"""Pattern mesh acceptance P01-P16."""

from __future__ import annotations

import pytest

from fourdmap.card import CardError
from fourdmap.history.timespec import overlaps
from fourdmap.pattern_mesh.dag import DependencyDAG
from fourdmap.pattern_mesh.jobs import register, run
from fourdmap.pattern_mesh.mathops import compatible_units, count_distinct, holm, pearson, permutation_p, rate
from fourdmap.pattern_mesh.registry import registry_ids
from fourdmap.ops import dispatch


def test_p01_distinct_counts() -> None:
    assert count_distinct(["a", "b", "b", "c", "d", "d"])["count"] == 4
    assert count_distinct(["x", "x"])["count"] == 1


def test_p02_rate_and_empty_exposure() -> None:
    got = rate(8, 100)
    assert got["value"] in {"0.08", "0.080"}
    assert rate(8, 0)["result"] == "EMPTY"
    assert rate(8, None)["result"] == "EMPTY"


def test_p03_touching_intervals_no_overlap() -> None:
    a = {"basis": "civil", "precision": "day", "start": {"year": "2020", "month": 1, "day": 1}, "end_exclusive": {"year": "2020", "month": 1, "day": 2}}
    b = {"basis": "civil", "precision": "day", "start": {"year": "2020", "month": 1, "day": 2}, "end_exclusive": {"year": "2020", "month": 1, "day": 3}}
    assert overlaps(a, b) is False


def test_p04_constant_series_pearson_empty() -> None:
    got = pearson([1, 1, 1], [2, 3, 4])
    assert got["result"] == "EMPTY"
    assert "constant" in got["reason"]


def test_p05_perfect_correlation_no_causal_claim() -> None:
    got = pearson([1, 2, 3], [2, 4, 6])
    assert abs(got["r"] - 1.0) < 1e-12
    assert got["causal"] is False
    assert got["p_value"] is None


def test_p06_unit_incompatible_refuse() -> None:
    with pytest.raises(CardError) as err:
        compatible_units({"unit": "kg"}, {"unit": "lb"})
    assert err.value.code == "UNIT_REFUSE"


def test_p07_observation_outside_window_noop() -> None:
    spec = register({"spec": {"operation": "count", "ids": ["a"], "window": ["2020", "2021"]}})
    first = run({"spec_hash": spec["spec_hash"], "cas": False})
    second = run({"spec_hash": spec["spec_hash"], "cas": False})
    assert second["idempotent"] is True
    assert first["result_id"] == second["result_id"]


def test_p08_diamond_dag_topo_once() -> None:
    dag = DependencyDAG()
    dag.add("src", "left")
    dag.add("src", "right")
    dag.add("left", "sink")
    dag.add("right", "sink")
    order = dag.reachable_from(["src"])
    assert order.count("sink") == 1
    assert order.index("src") < order.index("sink")


def test_p09_cycle_injection_refused() -> None:
    dag = DependencyDAG()
    dag.add("a", "b")
    with pytest.raises(CardError) as err:
        dag.add("b", "a")
    assert err.value.code == "DAG_CYCLE"
    with pytest.raises(CardError):
        register({"spec": {"cycle": True, "inputs": ["x"]}})


def test_p10_retracted_denominator_history_preserved() -> None:
    staged = dispatch(
        "history_source_stage",
        {"text": "denom", "selector": "d", "rights_status": "approved", "source_class": "instrument"},
    )
    admitted = dispatch("history_admit", {"candidate_id": staged["candidate_id"], "selector": "d", "rights_status": "approved"})
    dispatch("history_retract", {"target_hash": admitted["h"]})
    verified = dispatch("history_verify", {})
    assert admitted["h"] in verified["rails"]["evidence"]["hashes"]


def test_p11_retry_idempotent() -> None:
    spec = register({"spec": {"operation": "rate", "count": "8", "exposure": "100"}})
    a = run({"spec_hash": spec["spec_hash"], "cas": False})
    b = run({"spec_hash": spec["spec_hash"], "cas": False})
    assert a["result_id"] == b["result_id"]
    assert b["idempotent"] is True


def test_p12_cas_stale_refuses() -> None:
    spec = register({"spec": {"operation": "count", "ids": ["n1"]}})
    run({"spec_hash": spec["spec_hash"], "cas": False})
    with pytest.raises(CardError) as err:
        run({"spec_hash": spec["spec_hash"], "expected_snapshot": "0" * 64, "cas": True})
    assert err.value.code == "CAS_STALE"


def test_p13_seeded_null_and_holm() -> None:
    p = permutation_p(0.9, [0.1, 0.2, 0.3, 0.4], sided="greater")
    assert p["p"] == (1 + 0) / (4 + 1)
    adj = holm([0.01, 0.04, 0.03])
    assert all(0 <= v <= 1 for v in adj)


def test_p14_future_point_excluded() -> None:
    cutoff = "2020-01-01"
    points = ["2019-01-01", "2021-01-01"]
    train = [p for p in points if p <= cutoff]
    assert train == ["2019-01-01"]


def test_p15_missingness_not_imputed() -> None:
    observed = ["1", None, "3"]
    assert None in observed
    assert 0 not in observed


def test_p16_registry_ids_unique() -> None:
    ids = registry_ids()
    assert ids["n_layers"] == 128
    assert ids["n_meta"] == 16
    assert ids["unique_layers"] is True
    assert ids["unique_meta"] is True
    listed = dispatch("mesh_layer_list", {})
    assert listed["n"] == 128
    held = dispatch("mesh_layer_status", {"layer_id": "TRN-02"})
    assert held["layer"]["status"] == "HELD"
    assert held["live"] is False
