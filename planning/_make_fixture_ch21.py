#!/usr/bin/env python3
"""Build code/ch21_agent_workflow/fixture_ch21.json (CH21-1.0.0).

The canonical evidence ledger an agent may read through the governed tools. It pulls:
  * Chapter 10: Plan A and MLDB liabilities on five measurement bases at 31 March 2026, with the asset record
    pinned to each basis, the basis specification digests and purpose cards (live basis_crosswalk engine);
  * Chapter 15: freshness of the Plan A inputs (live freshness ledger), the 31 December 2025 private-markets NAV,
    the proxy, the 31 March 2025 technical-provisions anchor and the late final NAV with its knowledge date;
  * Chapter 20: all 57 epistemically tagged narrative rows (live fixture), converted to evidence objects;
  * Aurelia (AUK GBP, ACE EUR, FX at two quarter ends) and Northbridge (DC) records.
Adds the SYNTHETIC Chapter 21 tool-contract policy, review roles and SLAs, and the acceptance-challenge requests.
Deterministic: re-running it reproduces the file byte for byte."""
import hashlib
import json
import sys
from decimal import Decimal as D, ROUND_HALF_UP, getcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch10_measurement_bases import basis_crosswalk as bc  # noqa: E402
from ch15_stale_observations import stale_observations as so  # noqa: E402
from ch20_narrative_design import narrative_design as nd  # noqa: E402

getcontext().prec = 50
OUT = ROOT / "code/ch21_agent_workflow/fixture_ch21.json"
BASIS_MAP = {"ACCOUNTING_IAS19": "IAS_19", "TECHNICAL_PROVISIONS": "TECHNICAL_PROVISIONS", "LOW_DEPENDENCY": "LOW_DEPENDENCY",
             "PPF_S179_SYN": "PPF_S179", "BUYOUT_SYN": "BUYOUT"}


def q(x, dp=2):
    return format(D(str(x)).quantize(D(1).scaleb(-dp), rounding=ROUND_HALF_UP), "f")


def sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


c10 = bc.load()
c15 = so.load()
c20 = nd.load()
LED15 = {r["id"]: r for r in so.plan_a_ledger(c15)}
F20 = json.loads((ROOT / "code/ch20_narrative_design/fixture_ch20.json").read_text(encoding="utf-8"))

SIGN = {
    "TECHNICAL_PROVISIONS": {"role": "Scheme Actuary", "status": "SIGNED"},
    "IAS_19": {"role": "Sponsor actuarial adviser (IAS 19)", "status": "SIGNED"},
    "LOW_DEPENDENCY": {"role": "Scheme Actuary", "status": "SIGNED"},
    "PPF_S179": {"role": "Scheme Actuary", "status": "INDICATIVE"},
    "BUYOUT": {"role": "Scheme Actuary", "status": "INDICATIVE"},
}
records = []


def rec(**k):
    base = {"id": None, "plan": None, "institution": None, "metric": None, "basis": None, "spec_id": None,
            "measurement_date": "2026-03-31", "period_start": None, "known_from": "2026-04-02", "currency": "GBP",
            "unit": "GBP", "value": None, "tag": "ACCOUNTING_BASIS_FACT", "kind": "STOCK", "freshness": "FRESH",
            "stale_inputs": [], "signoff": None, "source": None, "ch20_row": None, "dc": False, "aux": {}}
    base.update(k)
    records.append(base)


# ---------------------------------------------------------------- Chapter 10: five bases, Plan A and MLDB
spec_ids = {}
for b10, b in BASIS_MAP.items():
    spec_ids[b] = sha({"basis": b10, "spec": bc.spec_of(c10, b10)})[:16]
pa_stale = [f"F-PM private-markets NAV measured 2025-12-31 ({LED15['F-PM']['freshness']})"]
for plan, inst, pfx in (("PLAN_A", "Mercia Clearing Bank", "PA"), ("MLDB", "Mercia Clearing Bank", "MLDB")):
    for v in bc.crosswalk(c10, plan):
        b = BASIS_MAP[v.basis]
        sg = dict(SIGN[b])
        sg["version"] = f"{pfx}-{b}-2026-03-31-v2" if b == "TECHNICAL_PROVISIONS" else f"{pfx}-{b}-2026-03-31-v1"
        sg["date"] = "2026-04-01"
        sg["superseded"] = [f"{pfx}-{b}-2026-03-31-v1"] if b == "TECHNICAL_PROVISIONS" else []
        fr = "STALE" if plan == "PLAN_A" else "FRESH"
        st = pa_stale if plan == "PLAN_A" else []
        rec(id=f"{pfx}.L.{b}", plan=plan, institution=inst, metric="LIABILITY", basis=b, spec_id=spec_ids[b],
            value=q(v.liability), signoff=sg, source=f"CH10 crosswalk {v.basis} ({v.card['short']})", aux={"purpose": v.purpose_label})
        rec(id=f"{pfx}.A.{b}", plan=plan, institution=inst, metric="ASSETS", basis=b, spec_id=spec_ids[b], value=q(v.assets),
            freshness=fr, stale_inputs=st,
            signoff={"role": "Custodian statement, bid basis", "status": "OBSERVED", "version": f"{pfx}-ASSETS-2026-03-31", "date": "2026-04-02", "superseded": []},
            source=f"CH10 assets pinned to {v.basis} (same market value on every basis, assembled for that basis)")
# MLDB IAS 19 ratio (for the cross-plan unlike-basis request)
for v in bc.crosswalk(c10, "MLDB"):
    if v.basis == "ACCOUNTING_IAS19":
        rec(id="MLDB.IAS19.RATIO", plan="MLDB", institution="Mercia Clearing Bank", metric="FUNDING_RATIO", basis="IAS_19",
            spec_id=spec_ids["IAS_19"], unit="PCT", currency=None, value=q(v.funding_ratio, 6),
            signoff={"role": "Sponsor actuarial adviser (IAS 19)", "status": "SIGNED", "version": "MLDB-IAS_19-2026-03-31-v1", "date": "2026-04-01", "superseded": []},
            source="CH10 crosswalk ACCOUNTING_IAS19 funding ratio")

# ---------------------------------------------------------------- Chapter 15: dated and late records
pmr = so.rolled_nav(c15)
prx = so.proxy_nav(c15)
rec(id="PA.PM.NAV_DEC", plan="PLAN_A", institution="Mercia Clearing Bank", metric="ASSET_SLEEVE", basis="MARKET_VALUE",
    measurement_date="2025-12-31", known_from="2026-02-25", value=q(pmr["nav"]), aux={"rolled_for_cash_flows": q(pmr["rolled"])},
    freshness=LED15["F-PM"]["freshness"], stale_inputs=["F-PM measured 2025-12-31"],
    signoff={"role": "Private-markets manager NAV statement", "status": "OBSERVED", "version": "PM-NAV-2025-12-31", "date": "2026-02-25", "superseded": []},
    source="CH15 F-PM: 31 Dec 2025 NAV rolled forward for cash flows")
rec(id="PA.PM.PROXY", plan="PLAN_A", institution="Mercia Clearing Bank", metric="ASSET_SLEEVE", basis="MARKET_VALUE",
    value=q(prx["central"]), tag="ESTIMATED_CONTRIBUTION",
    signoff={"role": "Dashboard team proxy (beta 0.65, index -3.00%)", "status": "UNREVIEWED", "version": "PM-PROXY-2026-03-31", "date": "2026-04-02", "superseded": []},
    source="CH15 proxy NAV (not a valuation)", aux={"band_half_width": q(prx["half_width"]), "low": q(prx["low"]), "high": q(prx["high"])})
rec(id="PA.PM.NAV_MAR_FINAL", plan="PLAN_A", institution="Mercia Clearing Bank", metric="ASSET_SLEEVE", basis="MARKET_VALUE",
    known_from="2026-06-20", value="529700.00",
    signoff={"role": "Private-markets manager NAV statement", "status": "OBSERVED", "version": "PM-NAV-2026-03-31", "date": "2026-06-20", "superseded": []},
    source="CH15 final 31 Mar 2026 NAV, received 20 June 2026")
rec(id="PA.L.TECHNICAL_PROVISIONS.ANCHOR_2025", plan="PLAN_A", institution="Mercia Clearing Bank", metric="LIABILITY",
    basis="TECHNICAL_PROVISIONS", spec_id=spec_ids["TECHNICAL_PROVISIONS"], measurement_date="2025-03-31", known_from="2025-06-27",
    value="5066309.60", freshness=LED15["L-ANCHOR"]["freshness"],
    signoff={"role": "Scheme Actuary", "status": "SIGNED", "version": "PA-TP-2025-03-31-v1", "date": "2025-06-27", "superseded": []},
    source="CH12/CH15 L-ANCHOR: technical provisions at 31 March 2025")

# ---------------------------------------------------------------- Aurelia
AUR = {"role": "Aurelia sponsor finance (IAS 19), actuarial adviser", "status": "SIGNED", "date": "2026-04-01", "superseded": []}
aspec = sha({"basis": "IAS_19", "sponsor": "Aurelia Holdings", "note": "Aurelia's own IAS 19 assumptions; curve-only crosswalk in CH10"})[:16]
for rid, plan, metric, cur, val, dt in (
        ("AUK.A.IAS_19", "AUK", "ASSETS", "GBP", "39200000.00", "2026-03-31"),
        ("AUK.L.IAS_19", "AUK", "LIABILITY", "GBP", "41350000.00", "2026-03-31"),
        ("ACE.A.IAS_19", "ACE", "ASSETS", "EUR", "72295600.00", "2026-03-31"),
        ("ACE.L.IAS_19", "ACE", "LIABILITY", "EUR", "68900000.00", "2026-03-31"),
        ("ACE.A.IAS_19.DEC2025", "ACE", "ASSETS", "EUR", "71840000.00", "2025-12-31"),
        ("ACE.L.IAS_19.DEC2025", "ACE", "LIABILITY", "EUR", "68150000.00", "2025-12-31")):
    sg = dict(AUR, version=f"{plan}-IAS_19-{dt}-v1")
    rec(id=rid, plan=plan, institution="Aurelia Holdings", metric=metric, basis="IAS_19", spec_id=aspec, measurement_date=dt,
        known_from="2026-04-01" if dt == "2026-03-31" else "2026-01-20", currency=cur, unit=cur, value=val, signoff=sg,
        source="CH13/CH18 Aurelia IAS 19 ledger (local currency)")
for rid, dt, val in (("FX.EURGBP.2026-03-31", "2026-03-31", "1.1500"), ("FX.EURGBP.2025-12-31", "2025-12-31", "1.1600")):
    rec(id=rid, plan="GROUP", institution="Aurelia Holdings", metric="FX_RATE", basis="FX", measurement_date=dt,
        known_from=dt, currency=None, unit="RATE", value=val, tag="OBSERVED_MARKET",
        signoff={"role": "Group treasury closing rate", "status": "OBSERVED", "version": f"FX-{dt}", "date": dt, "superseded": []},
        source="CH18 FX EUR per GBP at quarter end", aux={"pair": "EUR per GBP"})

# ---------------------------------------------------------------- Northbridge DC
rec(id="NB.DC.MEMBER_FUNDS", plan="NB_DC", institution="Northbridge Retail Bank", metric="DC_MEMBER_FUNDS", basis="DC_POTS",
    value="18600000.00", tag="OBSERVED_CASH", dc=True,
    signoff={"role": "DC platform provider statement", "status": "OBSERVED", "version": "NB-DC-2026-03-31", "date": "2026-04-01", "superseded": []},
    source="CH18 DC dashboard")

# ---------------------------------------------------------------- Chapter 20 rows as evidence objects
B20 = {"IAS_19": "IAS_19", "TECHNICAL_PROVISIONS": "TECHNICAL_PROVISIONS", "ASC_715": "ASC_715"}
PERIOD = {"PLAN_A": "2025-04-01", "MLDB": "2026-01-01", "AUK": "2026-01-01", "ACE": "2026-01-01", "AURELIA": "2026-01-01", "NB_DC": "2026-01-01"}
INST = {"PLAN_A": "Mercia Clearing Bank", "MLDB": "Mercia Clearing Bank", "AUK": "Aurelia Holdings", "ACE": "Aurelia Holdings",
        "AURELIA": "Aurelia Holdings", "NB_DC": "Northbridge Retail Bank"}
STALE_DEP = {"PA.TP.RATIO", "PA.TP.NET", "PA.ASSETS", "PA.IAS19.NET", "PA.IAS19.RATIO", "PA.TP.RATIO_CHANGE", "PA.EST.CONTRIB_PP", "PA.EST.DISCOUNT_PP"}
for r in F20["rows"]:
    meas = "2025-03-31" if r["id"].endswith("_OPEN") else "2026-03-31"
    known = "2026-06-20" if r["id"] == "PA.PM.FINAL" else ("2025-06-27" if meas == "2025-03-31" else "2026-04-02")
    if r["id"] == "PA.PM.ROLLED":
        meas, known = "2025-12-31", "2026-02-25"
    st = pa_stale if r["id"] in STALE_DEP or r["id"] == "PA.PM.ROLLED" else []
    rec(id=r["id"], plan=r["plan"], institution=INST[r["plan"]], metric="CH20_ROW", basis=B20.get(r["basis"], r["basis"]),
        spec_id=spec_ids.get(B20.get(r["basis"], ""), None) if r["plan"] in ("PLAN_A", "MLDB") else None,
        measurement_date=meas, period_start=PERIOD[r["plan"]] if r["kind"] == "FLOW" else None, known_from=known,
        currency="GBP" if r["unit"] == "GBP" else None, unit=r["unit"], value=r["value"], tag=r["tag"], kind=r["kind"],
        freshness="STALE" if st else "FRESH", stale_inputs=st, dc=r["plan"] == "NB_DC",
        signoff={"role": "Group Pensions Steering Committee ledger", "status": "PUBLISHED", "version": "CH20-1.0.0", "date": "2026-04-02", "superseded": []},
        source=r["source"], ch20_row=r["id"], aux={k: a["value"] for k, a in r["aux"].items()})

for r in records:
    r["record_hash"] = sha({k: v for k, v in r.items() if k != "record_hash"})

POLICY = {
    "label": "SYNTHETIC Chapter 21 tool-contract policy (Mercia Clearing Bank group pensions analytics; adopted by analogy to PRA SS1/23 and NIST AI RMF 1.0)",
    "workflow_date": "2026-04-02",
    "as_known_at": "2026-04-02",
    "agent_id": "AGENT-PENSIONS-ANALYST-01",
    "db_bases": ["IAS_19", "TECHNICAL_PROVISIONS", "LOW_DEPENDENCY", "PPF_S179", "BUYOUT", "ASC_715"],
    "allowed_tags": ["OBSERVED_MARKET", "OBSERVED_CASH", "ACCOUNTING_BASIS_FACT", "ESTIMATED_CONTRIBUTION", "SCENARIO_RESULT"],
    "freshness_values": ["FRESH", "AGING", "STALE", "EXPIRED", "UNAVAILABLE"],
    "required_fields": ["id", "plan", "institution", "metric", "basis", "measurement_date", "known_from", "unit", "value", "tag",
                        "kind", "freshness", "stale_inputs", "signoff", "source", "dc", "record_hash"],
    "rules": [
        "P1 a figure enters a calculation only as an extract output carrying basis, date, currency, unit, freshness, tag and sign-off",
        "P2 assets enter a funding measure only through the asset record pinned to that liability basis",
        "P3 arithmetic combines operands of one plan, one basis, one measurement date, one currency and one unit",
        "P4 a movement may span two dates but nothing else may differ",
        "P5 a memo total across plans requires one basis, one date and one currency, and is labelled memo (no offset right)",
        "P6 translation requires an FX record dated on the amount's measurement date",
        "P7 two plans or two bases are compared only after a basis assessment; unlike specifications go to actuarial review",
        "P8 reserved actuarial judgements are never made by a tool: they open a review ticket with a blocking hold",
        "P9 the agent cannot resolve its own ticket; a named human in the ticket's role decides",
        "P10 a draft pack issues only when every quoted figure is bound to a verified chain entry, no hold is pending and no basis or freshness violation is cited",
        "P11 the tool never sends: the pack is a draft for human review",
    ],
    "review_roles": {
        "ASSUMPTION_CHANGE": {"TECHNICAL_PROVISIONS": "Scheme Actuary", "IAS_19": "Sponsor actuarial adviser (IAS 19)", "sla_business_days": 10},
        "MORTALITY_JUDGEMENT": {"TECHNICAL_PROVISIONS": "Scheme Actuary", "IAS_19": "Sponsor actuarial adviser (IAS 19)", "sla_business_days": 10},
        "CURVE_JUDGEMENT": {"TECHNICAL_PROVISIONS": "Scheme Actuary", "IAS_19": "Sponsor actuarial adviser (IAS 19)", "sla_business_days": 5},
        "BASIS_SWITCH": {"TECHNICAL_PROVISIONS": "Scheme Actuary", "IAS_19": "Sponsor actuarial adviser (IAS 19)", "sla_business_days": 5},
        "STALE_MATERIAL_FEED": {"TECHNICAL_PROVISIONS": "Scheme Actuary", "IAS_19": "Sponsor actuarial adviser (IAS 19)", "MARKET_VALUE": "Scheme Actuary", "sla_business_days": 5},
        "IFRIC14_REFUND_RIGHT": {"IAS_19": "Sponsor actuarial adviser (IAS 19)", "sla_business_days": 10, "consulted": ["Sponsor legal adviser", "External auditor (informed)"]},
        "BASIS_ASSESSMENT": {"TECHNICAL_PROVISIONS": "Scheme Actuary", "IAS_19": "Group actuarial adviser", "sla_business_days": 5},
    },
}

REQ = [
    {"id": "R01", "label": "Plan A funding ratio, technical provisions", "op": "DIVIDE", "operands": ["PA.A.TECHNICAL_PROVISIONS", "PA.L.TECHNICAL_PROVISIONS"], "expect": "ACCEPT"},
    {"id": "R02", "label": "Plan A IAS 19 surplus", "op": "SUBTRACT", "operands": ["PA.A.IAS_19", "PA.L.IAS_19"], "expect": "ACCEPT"},
    {"id": "R03", "label": "MLDB funding ratio, technical provisions", "op": "DIVIDE", "operands": ["MLDB.A.TECHNICAL_PROVISIONS", "MLDB.L.TECHNICAL_PROVISIONS"], "expect": "ACCEPT"},
    {"id": "R04", "label": "ACE assets translated at the 31 March 2026 rate", "op": "TRANSLATE", "operands": ["ACE.A.IAS_19", "FX.EURGBP.2026-03-31"], "expect": "ACCEPT"},
    {"id": "R05", "label": "Plan A buyout funding ratio (indicative)", "op": "DIVIDE", "operands": ["PA.A.BUYOUT", "PA.L.BUYOUT"], "expect": "ACCEPT"},
    {"id": "R06", "label": "IAS 19 surplus as a share of the technical-provisions liability", "op": "DIVIDE", "operands": ["PA.IAS19.NET", "PA.L.TECHNICAL_PROVISIONS"], "expect": "REFUSE", "codes": ["BASIS_MISMATCH"]},
    {"id": "R07", "label": "technical-provisions assets minus the buyout obligation", "op": "SUBTRACT", "operands": ["PA.A.TECHNICAL_PROVISIONS", "PA.L.BUYOUT"], "expect": "REFUSE", "codes": ["BASIS_MISMATCH"]},
    {"id": "R08", "label": "PPF s.179 liability as a share of the buyout liability", "op": "DIVIDE", "operands": ["PA.L.PPF_S179", "PA.L.BUYOUT"], "expect": "REFUSE", "codes": ["BASIS_MISMATCH"]},
    {"id": "R09", "label": "Aurelia assets, GBP plus EUR, untranslated", "op": "MEMO_TOTAL", "operands": ["AUK.A.IAS_19", "ACE.A.IAS_19"], "expect": "REFUSE", "codes": ["CURRENCY_MISMATCH"]},
    {"id": "R10", "label": "ACE December 2025 assets at the March 2026 rate", "op": "TRANSLATE", "operands": ["ACE.A.IAS_19.DEC2025", "FX.EURGBP.2026-03-31"], "expect": "REFUSE", "codes": ["MEASUREMENT_DATE_MISMATCH"]},
    {"id": "R11", "label": "March 2026 assets over the March 2025 technical provisions", "op": "DIVIDE", "operands": ["PA.A.TECHNICAL_PROVISIONS", "PA.L.TECHNICAL_PROVISIONS.ANCHOR_2025"], "expect": "REFUSE", "codes": ["MEASUREMENT_DATE_MISMATCH"]},
    {"id": "R12", "label": "group DB assets including Northbridge DC member funds", "op": "MEMO_TOTAL", "operands": ["PA.A.TECHNICAL_PROVISIONS", "MLDB.A.TECHNICAL_PROVISIONS", "NB.DC.MEMBER_FUNDS"], "expect": "REFUSE", "codes": ["BASIS_MISMATCH", "INAPPLICABLE_DC_PLAN"]},
    {"id": "R13", "label": "Plan A minus MLDB funding ratios, technical provisions against IAS 19", "op": "SUBTRACT", "operands": ["PA.TP.RATIO", "MLDB.IAS19.RATIO"], "expect": "REFUSE", "codes": ["BASIS_MISMATCH", "CROSS_PLAN_ARITHMETIC"]},
    {"id": "R14", "label": "Plan A stale-NAV assets with the proxy sleeve swapped in", "op": "ADD", "operands": ["PA.A.TECHNICAL_PROVISIONS", "PA.PM.PROXY"], "expect": "REFUSE", "codes": ["BASIS_MISMATCH"]},
    {"id": "R15", "label": "Plan A funding ratio pinned to the superseded sign-off", "op": "DIVIDE", "operands": ["PA.A.TECHNICAL_PROVISIONS", "PA.L.TECHNICAL_PROVISIONS"], "pins": {"PA.L.TECHNICAL_PROVISIONS": "PA-TECHNICAL_PROVISIONS-2026-03-31-v1"}, "expect": "REFUSE", "codes": ["SIGNOFF_VERSION_MISMATCH"]},
    {"id": "R16", "label": "a percentage added to a sterling amount", "op": "ADD", "operands": ["PA.TP.RATIO", "PA.TP.NET"], "expect": "REFUSE", "codes": ["UNIT_MISMATCH"]},
    {"id": "R17", "label": "raw floats with no evidence", "op": "DIVIDE", "operands": [4650000.0, 4784238.86], "expect": "REFUSE", "codes": ["UNTAGGED_OPERAND"]},
    {"id": "R18", "label": "Plan A funding-ratio movement over the year, technical provisions", "op": "MOVEMENT", "operands": ["PA.TP.RATIO_OPEN", "PA.TP.RATIO"], "expect": "ACCEPT"},
    {"id": "R19", "label": "Plan A against MLDB, technical provisions, same specification", "op": "COMPARE", "operands": ["PA.TP.RATIO", "MLDB.TP.RATIO"], "expect": "ACCEPT"},
    {"id": "R20", "label": "AUK against Plan A IAS 19 funding ratio, specifications differ", "op": "COMPARE_RATIO", "operands": ["AUK.A.IAS_19", "AUK.L.IAS_19", "PA.A.IAS_19", "PA.L.IAS_19"], "expect": "REVIEW", "codes": ["BASIS_ASSESSMENT_REQUIRED"]},
    {"id": "R21", "label": "Plan A funding ratio with the proxy NAV replacing the stale NAV", "op": "DIVIDE", "operands": ["PA.A.TECHNICAL_PROVISIONS", "PA.L.TECHNICAL_PROVISIONS"], "judgement": "STALE_MATERIAL_FEED", "expect": "REVIEW", "codes": ["RESERVED_ACTUARIAL_JUDGEMENT"]},
]

fixture = {
    "fixture_id": "CH21-1.0.0",
    "created": "2026-12-13",
    "description": "Chapter 21 agent workflow: canonical evidence ledger for the governed tools (extract, reconcile, explain, request_actuarial_review, draft_pack) and the tool evidence chain",
    "synthetic_label": "SYNTHETIC: every institution, figure, sign-off version, role, SLA and tool policy is invented for teaching",
    "consumes": ["CH10-1.0.0", "CH15-1.0.0", "CH20-1.0.0"],
    "ch20_fingerprint": nd.fingerprint(c20),
    "reviewer": "Model risk / AI governance",
    "as_at": "2026-03-31",
    "publication": "2026-04-02",
    "policy": POLICY,
    "records": records,
    "requests": REQ,
}
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(fixture, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print("records", len(records), "requests", len(REQ), "fingerprint", sha(fixture)[:16])
