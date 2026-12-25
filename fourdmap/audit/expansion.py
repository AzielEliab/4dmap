"""4DM-EXPANSION-1.0: bounded, synthetic-only historical research calculators.

Author: Aziel Eliab only. No network, persistence, real-data promotion or new door.
All arithmetic uses decimal strings and a local fixed precision context.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, localcontext
from collections import defaultdict, deque
from typing import Any

from ..card import CardError
from ..receipt import payload_hash

SPEC = "4DM-EXPANSION-1.0"
MAX_ROWS = 256
TOKEN = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
NUM = re.compile(r"^-?(?:0|[1-9][0-9]{0,15})(?:\.[0-9]{1,12})?$")
METRICS = {
    "ECO-01": ("purchasing_power", "inflation", "wages", "cost_of_living", "property_values", "wealth_distribution", "unemployment", "trade_prices"),
    "ECO-03": ("currency_transition", "devaluation"),
    "ECO-06": ("tax_rates", "tax_regime"),
    "ECO-08": ("banking_history", "corporate_history", "bankruptcy"),
    "INS-07": ("commodity_scarcity", "production_distribution_consumption"),
    "PHY-07": ("soil_fertility", "sediment_balance"),
    "PHY-03": ("aquifers", "water_table"),
    "PHY-05": ("glacial_extent",),
    "PHY-06": ("sea_level",),
    "PHY-02": ("magnetic_pole_movement",),
    "ENV-01": ("drought", "desertification"),
    "ENV-04": ("volcanic_ash", "earthquake_history", "uplift_subsidence"),
    "ENV-05": ("ocean_salinity", "water_temperature"),
    "AST-01": ("solar_radiation",),
    "AST-04": ("eclipse_observation", "celestial_navigation"),
    "AST-07": ("radioactive_background",),
    "AGR-07": ("mineral_deposits", "resource_scarcity"),
    "AGR-08": ("energy_transition", "power_generation"),
    "SOC-04": ("language_attestation", "language_diffusion"),
    "SOC-05": ("literacy", "educational_access"),
    "SOC-06": ("family_demographics", "household_statistics"),
    "SOC-07": ("population_movement",),
    "SOC-03": ("cultural_exchange", "food_consumption"),
    "SAF-06": ("civil_rights",),
    "TRN-06": ("urbanization", "settlement_growth"),
    "TRN-07": ("communications_aggregate", "submarine_cables_aggregate"),
    "TRN-08": ("technology_adoption",),
    "INF-01": ("claim_first_attested", "information_diffusion", "documented_censorship"),
    "INF-02": ("media_history",),
    "INF-04": ("scientific_correction", "measurement_units"),
    "INF-05": ("translation_history", "religious_text_distribution"),
    "INF-06": ("archive_formation", "document_loss"),
    "INF-07": ("internet_adoption",),
    "ARC-05": ("architecture_development",),
    "ARC-03": ("settlement_lifecycle",),
    "CIV-04": ("calendar_changes",),
    "CIV-05": ("historical_place_names",),
    "INS-06": ("education_institutions_aggregate",),
    "HLT-01": ("healthcare_infrastructure_aggregate",),
    "IND-01": ("manufacturing_capacity",),
    "IND-04": ("waste_management",),
    "IND-06": ("dams_reservoirs", "bridges_tunnels", "infrastructure_aggregate"),
    "AGR-06": ("water_distribution_aggregate",),
    "TRN-01": ("ports_aggregate",),
    "TRN-02": ("airports_aggregate",),
    "IND-08": ("grid_pipeline_aggregate",),
}
NAMES = {
    "HA-14": "ValueTrace", "HA-15": "KnowledgeTrace", "HA-16": "LanguageTrace",
    "HA-17": "ResourceFlow", "HA-18": "Civilization Lifecycle",
    "HA-19": "Environmental Reconstruction", "HA-20": "Counterfactual",
    "HA-21": "Data Gap Intelligence", "HA-22": "ScaleShift", "HA-23": "Consequence Bridge",
}


def fail(msg):
    raise CardError("EXPANSION_REFUSE", msg)


def token(v):
    if not isinstance(v, str) or not TOKEN.fullmatch(v): fail("invalid fixture identifier")
    return v


def number(v, nonnegative=False):
    if isinstance(v, bool) or not isinstance(v, (int, str)) or not NUM.fullmatch(str(v)):
        fail("expected bounded decimal string or integer")
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        fail("invalid decimal")
    if nonnegative and d < 0: fail("expected nonnegative value")
    return d


def rows(v, minimum=1):
    if not isinstance(v, list) or not minimum <= len(v) <= MAX_ROWS or any(not isinstance(x, dict) for x in v):
        fail("invalid or oversized fixture row list")
    return v


def exact(obj, required, optional=()):
    if not isinstance(obj, dict) or not set(required).issubset(obj) or set(obj) - set(required) - set(optional):
        fail("fixture fields do not match engine contract")


def unique(seq):
    vals = list(seq)
    if len(set(vals)) != len(vals): fail("duplicate fixture identifier")
    return vals


def output(v):
    if isinstance(v, Decimal):
        return format(v.normalize(), "f") if v else "0"
    if isinstance(v, dict): return {k: output(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)): return [output(x) for x in v]
    return v


def catalog():
    return [{"id": f"{parent}.{name}", "parent": parent, "label": name.replace("_", " "),
             "status": "ABSENT", "live": False, "coverage": None}
            for parent, names in sorted(METRICS.items()) for name in names]


def value(p):
    exact(p, ("items", "currency", "base_period", "target_period"), ("base_wage", "target_wage"))
    currency = token(p["currency"]); base=token(p["base_period"]); target=token(p["target_period"])
    if base == target: fail("distinct periods required")
    items = rows(p["items"]); ids=[]
    a=b=Decimal(0)
    for r in items:
        exact(r, ("id", "quantity", "base_price", "target_price"))
        ids.append(token(r["id"]))
        q=number(r["quantity"], True)
        if q <= 0: fail("positive fixed basket quantity required")
        a += q*number(r["base_price"], True); b += q*number(r["target_price"], True)
    unique(ids)
    if a <= 0 or b <= 0: fail("positive basket costs required")
    out={"currency":currency,"base_period":base,"target_period":target,"base_cost":a,
         "target_cost":b,"fixed_basket_index":100*b/a,"purchasing_power_ratio":a/b,
         "cross_currency":False}
    if ("base_wage" in p) != ("target_wage" in p): fail("both wages required")
    if "base_wage" in p:
        out.update(base_baskets=number(p["base_wage"],True)/a,target_baskets=number(p["target_wage"],True)/b)
    return out


def knowledge(p):
    exact(p, ("nodes","links"))
    nodes=rows(p["nodes"]); times={}
    for r in nodes:
        exact(r,("id","year")); k=token(r["id"])
        if k in times: fail("duplicate node")
        times[k]=number(r["year"])
    edges=[]; seen=set(); adj=defaultdict(list); degree={k:0 for k in times}
    for r in rows(p["links"],0):
        exact(r,("from","to")); a,b=token(r["from"]),token(r["to"])
        if a not in times or b not in times or a==b or (a,b) in seen: fail("invalid link")
        if times[b]<times[a]: fail("link reverses chronology")
        seen.add((a,b));adj[a].append(b);degree[b]+=1
        edges.append({"from":a,"to":b,"lag_years":times[b]-times[a]})
    queue=deque(k for k in sorted(degree) if degree[k]==0);n=0
    while queue:
        a=queue.popleft();n+=1
        for b in adj[a]:
            degree[b]-=1
            if not degree[b]:queue.append(b)
    if n!=len(times): fail("cyclic lineage")
    return {"first_attested_fixture_year":min(times.values()),"links":edges,"origin_proven":False}


def language(p):
    exact(p,("attestations",))
    observed=defaultdict(set);ids=[]
    for r in rows(p["attestations"]):
        exact(r,("id","language","region","period"))
        ids.append(token(r["id"])); observed[(token(r["language"]),token(r["period"]))].add(token(r["region"]))
    unique(ids)
    return {"observed_regions":[{"language":a,"period":b,"regions":sorted(v)} for (a,b),v in sorted(observed.items())],
            "migration_inferred":False,"absence_inferred":False}


def resource(p):
    exact(p,("unit","period","opening","production","imports","consumption","exports","loss","closing"))
    vals={k:number(p[k],True) for k in ("opening","production","imports","consumption","exports","loss","closing")}
    predicted=vals["opening"]+vals["production"]+vals["imports"]-vals["consumption"]-vals["exports"]-vals["loss"]
    return {"unit":token(p["unit"]),"period":token(p["period"]),"predicted_closing":predicted,
            "balance_residual":vals["closing"]-predicted,"balanced":vals["closing"]==predicted and predicted>=0,
            "cause_inferred":False}


def lifecycle(p):
    exact(p,("observations",))
    data=[]
    for r in rows(p["observations"]):
        exact(r,("year","count","covered")); y=number(r["year"])
        if not isinstance(r["covered"],bool): fail("coverage must be boolean")
        if not r["covered"] and r["count"] is not None: fail("uncovered count must be null")
        n=number(r["count"],True) if r["covered"] else None
        data.append((y,n))
    unique(y for y,n in data);data.sort()
    visible=[(y,n) for y,n in data if n is not None and n>0]
    return {"first_positive_observation":visible[0][0] if visible else None,
            "last_positive_observation":visible[-1][0] if visible else None,
            "uncovered_periods":[y for y,n in data if n is None],
            "formation_proven":False,"collapse_proven":False}


def environment(p):
    exact(p,("segments",))
    lo=hi=Decimal(0);ids=[]
    for r in rows(p["segments"]):
        exact(r,("id","years","rate_lo_m_per_year","rate_hi_m_per_year"))
        ids.append(token(r["id"]));t=number(r["years"],True)
        a,b=number(r["rate_lo_m_per_year"]),number(r["rate_hi_m_per_year"])
        if t<=0 or a>b: fail("invalid scenario bounds")
        lo+=t*a;hi+=t*b
    unique(ids)
    return {"net_change_m":[lo,hi],"probability_interval":False,"scenario_only":True,
            "age_inferred":False,"segments_assumed_nonoverlapping":True}


def counterfactual(p):
    exact(p,("unit","baseline","alternative","assumption_id"))
    a,b=number(p["baseline"]),number(p["alternative"])
    return {"unit":token(p["unit"]),"assumption_id":token(p["assumption_id"]),
            "scenario_delta":b-a,"causal_effect_proven":False}


def gap(p):
    exact(p,("candidates",))
    out=[];ids=[]
    for r in rows(p["candidates"]):
        exact(r,("id","current_width","conditional_width","cost"))
        k=token(r["id"]);ids.append(k)
        a,b,c=number(r["current_width"],True),number(r["conditional_width"],True),number(r["cost"],True)
        if a<=0 or b>a or c<=0: fail("invalid hypothetical gap bounds/cost")
        out.append({"id":k,"conditional_reduction":a-b,"reduction_per_cost":(a-b)/c})
    unique(ids);out.sort(key=lambda r:(-r["reduction_per_cost"],r["id"]))
    return {"ranked":out,"priorities_conditional":True,"expected_information_gain":None}


def scale(p):
    exact(p,("cells","unit","period","measure","denominator_definition"))
    seen=[]; n=d=Decimal(0)
    for r in rows(p["cells"]):
        exact(r,("id","numerator","denominator"));seen.append(token(r["id"]))
        a,b=number(r["numerator"],True),number(r["denominator"],True)
        if b<=0: fail("positive denominator required")
        n+=a;d+=b
    unique(seen)
    return {"unit":token(p["unit"]),"period":token(p["period"]),
            "measure":token(p["measure"]),"denominator_definition":token(p["denominator_definition"]),
            "numerator":n,"denominator":d,"aggregate_ratio":n/d,
            "disjoint_cells_assumed":True,"spatial_overlap_not_verified":True,"individual_inference":False}


def bridge(p):
    exact(p,("chain",))
    chain=rows(p["chain"],0)
    if not chain:
        return {"verified":0,"tip":None,"status":"UNRESOLVED","cause_proven":False}
    from ..azconsequence import verify_pattern_chain
    checked=verify_pattern_chain(chain)
    return {"verified":checked["verified"],"tip":checked["tip"],"status":"SCENARIO_CITE_ONLY",
            "cause_proven":False,"baseline_promotion":False}


CALCULATORS=dict(zip(NAMES,(value,knowledge,language,resource,lifecycle,environment,counterfactual,gap,scale,bridge)))


def run_expansion(engine: str, payload: dict[str,Any]) -> dict[str,Any]:
    if engine not in CALCULATORS: fail("unknown expansion engine")
    if not isinstance(payload,dict): fail("payload must be object")
    if payload.get("action")=="catalog":
        exact(payload,("engine","action"),("surface",))
        if payload["engine"]!=engine: fail("engine mismatch")
        if "surface" in payload and payload["surface"]!="MOCK":
            fail("only explicit synthetic MOCK fixture calculations supported")
        body={"schema":SPEC,"engine":engine,"status":"HELD_REAL_DATA","metrics":catalog(),
              "engine_catalog":NAMES,"live":False,"plane":"B","auto_promotion":False}
    else:
        exact(payload,("engine","surface","fixture"),("action",))
        if payload["surface"]!="MOCK" or payload.get("action","calculate")!="calculate":
            fail("only explicit synthetic MOCK fixture calculations supported")
        if payload["engine"]!=engine: fail("engine mismatch")
        # Bounded input length; unsupported arbitrary structures fail schema validation below.
        import json
        try:
            if len(json.dumps(payload["fixture"],allow_nan=False))>100000: fail("fixture exceeds resource cap")
        except (ValueError,TypeError,RecursionError):
            fail("invalid fixture JSON")
        with localcontext() as ctx:
            ctx.prec=40
            result=output(CALCULATORS[engine](payload["fixture"]))
        if engine=="HA-23":
            chain=payload["fixture"]["chain"]
            if chain:
                from ..azconsequence import verify_pattern_chain
                hashes=list(verify_pattern_chain(chain)["hashes"])
                summary={"engine":"HA-23","chain_hashes":hashes,"count":len(hashes),"tip":hashes[-1]}
            else:
                summary={"engine":"HA-23","chain_hashes":[],"count":0,"tip":None}
            input_hash=payload_hash(summary)
        else:
            input_hash=payload_hash(payload["fixture"])
        body={"schema":SPEC,"engine":engine,"status":"SYNTHETIC_ONLY","surface":"MOCK",
              "plane":"C" if engine in {"HA-19","HA-20","HA-21","HA-23"} else "B",
              "auto_promotion":False,"live":False,"input_hash":input_hash,
              "result":result}
    body["id"]=payload_hash(body)
    return {"ok":True,"op":"audit_"+engine.lower().replace("-","_"),"engine":engine,
            "truth":False,"finding":body}
