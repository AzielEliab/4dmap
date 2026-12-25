from contextlib import contextmanager

import json
from copy import deepcopy

from fourdmap.audit.engines import HA_IDS, run_engine
from fourdmap.audit.expansion import catalog
from fourdmap.card import CardError
from fourdmap.cli import main
from fourdmap.ops import dispatch
from fourdmap.pattern_mesh.registry import LAYER_BY_ID
from fourdmap.receipt import golden_receipt, payload_hash
from tests.test_azconsequence import GOLDEN_GENESIS, GOLDEN_HASH

@contextmanager
def raises(kind):
    try:
        yield
    except kind:
        return
    raise AssertionError(f"expected {kind.__name__}")


def run(n, fixture):
    e=f"HA-{n}"
    return run_engine(e, {"engine":e,"surface":"MOCK","fixture":fixture})["finding"]


def test_catalog_is_additive():
    assert len(LAYER_BY_ID)==128
    rows=catalog()
    assert len({r["id"] for r in rows})==len(rows)
    assert all(r["parent"] in LAYER_BY_ID and not r["live"] and r["status"]=="ABSENT" for r in rows)
    assert len(HA_IDS)==23
    found=run_engine("HA-14",{"engine":"HA-14","action":"catalog"})["finding"]
    assert found["status"]=="HELD_REAL_DATA"
    assert len(found["metrics"])==len(rows)


def test_legacy_golden():
    assert golden_receipt()["h"]=="8046c30595941e10c93f398273e6b82876a5106629e30215caaa3c3117d7befb"


BASKET={"currency":"X","base_period":"A","target_period":"B",
        "items":[{"id":"A","quantity":"2","base_price":"3","target_price":"6"}],
        "base_wage":"12","target_wage":"24"}


def test_value():
    f=run(14,BASKET);r=f["result"]
    assert r["fixed_basket_index"]=="200" and r["purchasing_power_ratio"]=="0.5"
    assert r["base_baskets"]==r["target_baskets"]=="2"
    assert f==run(14,BASKET) and f["plane"]=="B" and not f["auto_promotion"]


def test_value_zero_refused():
    with raises(CardError):run(14,{**BASKET,"items":[{"id":"A","quantity":"1","base_price":"0","target_price":"1"}]})


def test_missing_wage_refused():
    p=dict(BASKET);del p["base_wage"]
    with raises(CardError):run(14,p)


def test_knowledge():
    r=run(15,{"nodes":[{"id":"A","year":4},{"id":"B","year":7}],"links":[{"from":"A","to":"B"}]})["result"]
    assert r["first_attested_fixture_year"]=="4" and r["links"][0]["lag_years"]=="3"
    assert not r["origin_proven"]


def test_invalid_knowledge():
    for links in [[{"from":"B","to":"A"}],[{"from":"A","to":"C"}],[{"from":"A","to":"A"}]]:
        with raises(CardError):run(15,{"nodes":[{"id":"A","year":4},{"id":"B","year":7}],"links":links})


def test_equal_date_cycle():
    with raises(CardError):run(15,{"nodes":[{"id":"A","year":4},{"id":"B","year":7}],"links":[{"from":"A","to":"B"},{"from":"B","to":"A"}]})


def test_language():
    r=run(16,{"attestations":[{"id":"A","language":"L","region":"R1","period":"P"},{"id":"B","language":"L","region":"R2","period":"P"}]})["result"]
    assert r["observed_regions"][0]["regions"]==["R1","R2"] and not r["migration_inferred"]


def test_resource():
    r=run(17,{"unit":"kg","period":"P","opening":10,"production":20,"imports":5,"consumption":15,"exports":4,"loss":1,"closing":15})["result"]
    assert r["balanced"] and r["balance_residual"]=="0"


def test_resource_mismatch():
    r=run(17,{"unit":"kg","period":"P","opening":10,"production":20,"imports":5,"consumption":15,"exports":4,"loss":1,"closing":14})["result"]
    assert not r["balanced"] and r["balance_residual"]=="-1" and not r["cause_inferred"]


def test_lifecycle():
    r=run(18,{"observations":[{"year":1,"count":5,"covered":True},{"year":2,"count":None,"covered":False},{"year":3,"count":0,"covered":True}]})["result"]
    assert r["first_positive_observation"]==r["last_positive_observation"]=="1"
    assert r["uncovered_periods"]==["2"] and not r["collapse_proven"]


def test_unknown_is_not_zero():
    with raises(CardError):run(18,{"observations":[{"year":1,"count":0,"covered":False}]})


def test_environment():
    f=run(19,{"segments":[{"id":"A","years":10,"rate_lo_m_per_year":"-0.1","rate_hi_m_per_year":"0.2"}]})
    assert f["result"]["net_change_m"]==["-1","2"] and f["plane"]=="C"
    assert not f["result"]["probability_interval"]


def test_environment_bad_bounds():
    with raises(CardError):run(19,{"segments":[{"id":"A","years":10,"rate_lo_m_per_year":"2","rate_hi_m_per_year":"1"}]})


def test_counterfactual():
    r=run(20,{"unit":"count","baseline":10,"alternative":15,"assumption_id":"fixture-A"})["result"]
    assert r["scenario_delta"]=="5" and not r["causal_effect_proven"]


def test_gap_rank():
    r=run(21,{"candidates":[{"id":"A","current_width":10,"conditional_width":6,"cost":2},{"id":"B","current_width":10,"conditional_width":1,"cost":9}]})["result"]
    assert [x["id"] for x in r["ranked"]]==["A","B"] and r["expected_information_gain"] is None


def test_gap_cost_zero():
    with raises(CardError):run(21,{"candidates":[{"id":"A","current_width":10,"conditional_width":6,"cost":0}]})


def test_scale_weighted():
    r=run(22,{"unit":"count","period":"P","measure":"fixture","denominator_definition":"population","cells":[{"id":"A","numerator":1,"denominator":2},{"id":"B","numerator":3,"denominator":8}]})["result"]
    assert r["aggregate_ratio"]=="0.4" and not r["individual_inference"]


def test_scale_duplicates():
    with raises(CardError):run(22,{"unit":"count","period":"P","measure":"fixture","denominator_definition":"population","cells":[{"id":"A","numerator":1,"denominator":2},{"id":"A","numerator":3,"denominator":8}]})


def test_consequence_empty():
    r=run(23,{"chain":[]})["result"]
    assert r["status"]=="UNRESOLVED" and not r["cause_proven"]


def test_consequence_tampered():
    with raises(CardError):run(23,{"chain":[{"h":"bad"}]})


def test_ha23_golden_chain(capsys):
    fixture={"chain":[deepcopy(GOLDEN_GENESIS)]}
    payload={"engine":"HA-23","surface":"MOCK","fixture":fixture}
    first=run_engine("HA-23",payload)
    second=run_engine("HA-23",payload)
    assert first["ok"] is True
    assert first["finding"]["result"]["tip"]==GOLDEN_HASH
    assert first["finding"]["result"]["verified"]==1
    expected=payload_hash({"engine":"HA-23","chain_hashes":[GOLDEN_HASH],"count":1,"tip":GOLDEN_HASH})
    assert first["finding"]["input_hash"]==expected
    assert first["finding"]["input_hash"]==second["finding"]["input_hash"]
    assert first["finding"]["id"]==second["finding"]["id"]
    dispatched=dispatch("audit_engine",payload)
    assert dispatched["ok"] is True
    assert dispatched["finding"]["result"]["tip"]==GOLDEN_HASH
    assert dispatched["finding"]["input_hash"]==first["finding"]["input_hash"]
    assert dispatched["finding"]["id"]==first["finding"]["id"]
    assert main(["audit","--engine","HA-23","--payload",json.dumps({"surface":"MOCK","fixture":fixture}),"--json"])==0
    cli=json.loads(capsys.readouterr().out)
    assert cli["ok"] is True
    assert cli["finding"]["result"]["tip"]==GOLDEN_HASH
    assert cli["finding"]["input_hash"]==first["finding"]["input_hash"]
    assert cli["finding"]["id"]==first["finding"]["id"]


def test_catalog_surface_real_refused():
    with raises(CardError):
        run_engine("HA-14",{"engine":"HA-14","action":"catalog","surface":"REAL"})
    found=run_engine("HA-14",{"engine":"HA-14","action":"catalog"})["finding"]
    assert found["status"]=="HELD_REAL_DATA"
    mock=run_engine("HA-14",{"engine":"HA-14","action":"catalog","surface":"MOCK"})["finding"]
    assert mock["status"]=="HELD_REAL_DATA"


def test_cli_payload_must_be_object(capsys):
    for raw in ("[]","null",'"text"'):
        assert main(["audit","--engine","HA-14","--payload",raw,"--json"])==2
        err=capsys.readouterr()
        assert "Traceback" not in err.out and "Traceback" not in err.err


def test_real_data_held():
    for surface in ["REAL","",None]:
        with raises(CardError):run_engine("HA-14",{"engine":"HA-14","surface":surface,"fixture":BASKET})


def test_invalid_types_and_fields():
    with raises(CardError):run(20,{"unit":"count","baseline":True,"alternative":2,"assumption_id":"A"})
    with raises(CardError):run(20,{"unit":"count","baseline":"NaN","alternative":2,"assumption_id":"A"})
    with raises(CardError):run(20,{"unit":"count","baseline":1,"alternative":2,"assumption_id":"A","address":"X"})


def test_input_id_mismatch():
    with raises(CardError):run_engine("HA-14",{"engine":"HA-15","action":"catalog"})


def test_hash_difference():
    a=run(20,{"unit":"count","baseline":1,"alternative":2,"assumption_id":"A"})
    b=run(20,{"unit":"count","baseline":2,"alternative":3,"assumption_id":"A"})
    assert a["id"]!=b["id"] and a["input_hash"]!=b["input_hash"]


if __name__ == "__main__":
    import unittest
    suite=unittest.TestSuite(unittest.FunctionTestCase(fn,description=name) for name,fn in sorted(globals().items()) if name.startswith("test_") and callable(fn))
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful(): raise SystemExit(1)
