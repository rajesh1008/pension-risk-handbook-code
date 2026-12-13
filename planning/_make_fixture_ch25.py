#!/usr/bin/env python3
"""Build code/ch25_operating_controls/fixture_ch25.json (CH25-1.0.0) from the live Chapter 24 fixture and the Chapter 20
engine. Deterministic. All people, plans, files, feeds and figures are SYNTHETIC. Run: python3 planning/_make_fixture_ch25.py"""
import hashlib
import json
import sys
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch20_narrative_design import narrative_design as nd  # noqa: E402
from ch24_committee_pack import committee_pack as cp  # noqa: E402

OUT = ROOT / "code" / "ch25_operating_controls" / "fixture_ch25.json"
HOL = {"2026-05-04", "2026-05-25", "2026-08-31", "2026-12-25", "2026-12-28"}


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def bdays(start: str, end: str) -> list[str]:
    d, e, out = date.fromisoformat(start), date.fromisoformat(end), []
    while d <= e:
        if d.weekday() < 5 and d.isoformat() not in HOL:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def next_bday(iso: str) -> str:
    d = date.fromisoformat(iso) + timedelta(days=1)
    while d.weekday() >= 5 or d.isoformat() in HOL:
        d += timedelta(days=1)
    return d.isoformat()


def series(start_level: str, days: list[str], seed: int) -> list[str]:
    lvl, out = D(start_level), []
    for k, _ in enumerate(days):
        r = D(((k * 7 + seed * 3) % 11) - 5) / D(12500)  # between -0.04% and +0.04% a day
        lvl = (lvl * (1 + r)).quantize(D("0.0001"))
        out.append(str(lvl))
    return out


def feed(fid, plan, desc, start_level, days, seed, stable=False, frozen=None, late=None, gap=None, backfill=None, unit="INDEX"):
    vals = [start_level] * len(days) if stable else series(start_level, days, seed)
    obs = []
    frozen = frozen or {}
    for d, v in zip(days, vals):
        if gap and d in gap:
            continue
        ts, val = f"{d}T18:05:00", v
        if d in frozen.get("days", []):
            src = frozen["source_day"]
            ts, val = f"{src}T18:05:00", vals[days.index(src)]
        arr = f"{next_bday(d)}T08:45:00"
        if late and d in late:
            arr = late[d]
        obs.append({"business_date": d, "value": val, "source_ts": ts, "arrived_at": arr})
    out = {"feed_id": fid, "plan": plan, "description": desc, "unit": unit, "stable_value": stable, "sla_arrival": "09:30",
           "observations": obs}
    if backfill:
        out["backfill"] = {"arrived_at": backfill, "observations": [
            {"business_date": d, "value": vals[days.index(d)], "source_ts": f"{d}T18:05:00", "arrived_at": backfill}
            for d in frozen["days"]]}
    return out


def tp_file(fid, plan, version, total, comps, assumption, signed_by, signed_on, note):
    lines = [f"file_id,{fid}", f"plan,{plan}", "basis,TECHNICAL_PROVISIONS", "valuation_date,2026-03-31", f"version,{version}",
             f"assumption_set,{assumption}"] + [f"component,{k},{v}" for k, v in comps] + [f"total,{total}",
             f"signed_by,{signed_by}", f"signed_on,{signed_on}", f"note,{note}"]
    content = "\n".join(lines) + "\n"
    assert sum(D(v) for _, v in comps) == D(total), fid
    return {"file_id": fid, "plan": plan, "basis": "TECHNICAL_PROVISIONS", "as_at": "2026-03-31", "version": version,
            "total": total, "content": content, "sha256": sha(content), "signed_by": signed_by, "signed_on": signed_on}


def build() -> dict:
    c24 = cp.load()
    fx24 = json.loads((ROOT / "code/ch24_committee_pack/fixture_ch24.json").read_text(encoding="utf-8"))
    recs = {r["id"]: r for r in fx24["records"]}
    C = nd.load()
    bridge = {it["code"]: it for it in C["plan_a_tp_bridge"]["items"]}
    excess = D(bridge["RETURN_ON_ASSETS_EXCESS"]["a"])
    pm_err = D(recs["PA.PM.NAV_MAR_FINAL"]["value"]) - D(recs["PA.PM.ROLLED"]["value"])
    h0 = nd.competing_hypotheses(C)
    h1 = nd.competing_hypotheses(C, {"RETURN_ON_ASSETS_EXCESS": {"a": excess + pm_err}})

    def hyp(h):
        q = lambda x: str((D(x.numerator) / D(x.denominator)).quantize(D("0.000001"))) if hasattr(x, "numerator") else str(D(x))
        return {"verdict": h["verdict"], "total_pp": q(h["total_pp"]), "margin_pp": q(h["margin_pp"]),
                "discount": [q(h["drivers"]["FINANCIAL_ASSUMPTION_DISCOUNT"][k]) for k in ("shapley", "min", "max")],
                "contributions": [q(h["drivers"]["CONTRIBUTIONS"][k]) for k in ("shapley", "min", "max")]}

    people = {
        "R. Iyer": "HEAD_OF_PENSIONS_FINANCE", "D. Varga": "INDEPENDENT_VALIDATOR", "N. Brennan": "OPERATIONAL_RISK",
        "E. Marsh": "COMMITTEE_SECRETARY", "H. Lindqvist": "COMMITTEE_CHAIR", "A. Okafor": "SCHEME_ACTUARY",
        "M. Okonjo": "TRUSTEE_CHAIR_PLAN_A", "G. Harlow": "TRUSTEE_CHAIR_MLDB", "D. Harcourt": "EMPLOYER_FINANCE_DIRECTOR",
        "S. Patel": "GROUP_FINANCIAL_CONTROLLER_MERCIA", "K. Brandt": "GROUP_FINANCIAL_CONTROLLER_AURELIA",
        "J. Whitfield": "SPONSOR_ACTUARIAL_ADVISER", "P. Novak": "DASHBOARD_LEAD", "T. Reyes": "DASHBOARD_DEVELOPER",
        "T. Achebe": "GOVERNANCE_SECRETARY_NB", "L. Osei": "DC_COMMITTEE_CHAIR_NB", "P. Adeyemi": "PENSIONS_ADMINISTRATION",
    }
    titles = {
        "R. Iyer": "Head of Pensions Finance, Mercia Clearing Bank", "D. Varga": "independent model validation, Mercia Clearing Bank",
        "N. Brennan": "Head of Operational Risk, Mercia Clearing Bank", "E. Marsh": "Committee Secretary, Mercia Group Pensions Committee",
        "H. Lindqvist": "Chair, Mercia Group Pensions Committee", "A. Okafor": "Scheme Actuary, Plan A and Mercia Legacy DB Plan",
        "M. Okonjo": "Chair of Trustees, Plan A", "G. Harlow": "Chair of Trustees, Mercia Legacy DB Plan",
        "D. Harcourt": "Group Finance Director, Mercia Clearing Bank (for the employer)", "S. Patel": "Group Financial Controller, Mercia Clearing Bank",
        "K. Brandt": "Group Financial Controller, Aurelia Holdings", "J. Whitfield": "Sponsor actuarial adviser (IAS 19)",
        "P. Novak": "Dashboard lead", "T. Reyes": "Dashboard developer", "T. Achebe": "Governance Secretary, Northbridge Retail Bank",
        "L. Osei": "Chair, DC Governance Committee, Northbridge Retail Bank", "P. Adeyemi": "Pensions administration manager",
    }

    pa_comps_v2 = [("ACTIVES", "1012406.20"), ("DEFERREDS", "1131832.66"), ("PENSIONERS", "2640000.00")]
    pa_comps_v1 = [("ACTIVES", "1012406.20"), ("DEFERREDS", "1149106.10"), ("PENSIONERS", "2640000.00")]
    pa_comps_v3 = [("ACTIVES", "1012406.20"), ("DEFERREDS", "1110192.66"), ("PENSIONERS", "2640000.00")]
    ml_comps_v1 = [("DEFERREDS", "301402.18"), ("PENSIONERS", "614000.00")]
    ml_comps_v2 = [("DEFERREDS", "297833.76"), ("PENSIONERS", "614000.00")]
    files = [
        tp_file("AF-PA-TP-2026-03-31-v1", "PLAN_A", "v1", recs["PA.L.TECHNICAL_PROVISIONS.V1"]["value"], pa_comps_v1, "TP-2026-A",
                "A. Okafor", "2026-04-01", "first issue"),
        tp_file("AF-PA-TP-2026-03-31-v2", "PLAN_A", "v2", recs["PA.L.TECHNICAL_PROVISIONS"]["value"], pa_comps_v2, "TP-2026-A",
                "A. Okafor", "2026-04-02", "deferred revaluation tranche corrected before sign-off"),
        tp_file("AF-PA-TP-2026-03-31-v3", "PLAN_A", "v3", "4762598.86", pa_comps_v3, "TP-2026-A", "A. Okafor", "2026-06-22",
                "data error: 14 deferred members double-counted after the 2025 bulk transfer; corrected deferreds"),
        tp_file("AF-MLDB-TP-2026-03-31-v1", "MLDB", "v1", recs["MLDB.L.TECHNICAL_PROVISIONS.V1"]["value"], ml_comps_v1, "TP-2026-M",
                "A. Okafor", "2026-04-01", "first issue"),
        tp_file("AF-MLDB-TP-2026-03-31-v2", "MLDB", "v2", recs["MLDB.L.TECHNICAL_PROVISIONS"]["value"], ml_comps_v2, "TP-2026-M",
                "A. Okafor", "2026-04-02", "pensioner indexation cap applied before sign-off"),
    ]
    fhash = {f["file_id"]: f["sha256"] for f in files}

    mldb_text = next(c["text"] for c in fx24["commentaries"] if c["case"] == "MLDB")
    mldb_fixed = mldb_text.replace("in the quarter to 31 March 2026", "in the year to 31 March 2026").replace(
        "over the quarter", "over the year")

    # ---------------------------------------------------------------- revision ledger (as submitted)
    revisions = [
        {"rev_id": "REV-01", "plan": "PLAN_A", "object": "PA.L.TECHNICAL_PROVISIONS", "object_kind": "ACTUARIAL_FILE",
         "reason": "CORRECTED_BEFORE_ISSUE", "received": "2026-04-02", "as_at": "2026-03-31",
         "original": {"file_id": "AF-PA-TP-2026-03-31-v1", "sha256": fhash["AF-PA-TP-2026-03-31-v1"], "value": "4801512.30"},
         "corrected": {"file_id": "AF-PA-TP-2026-03-31-v2", "sha256": fhash["AF-PA-TP-2026-03-31-v2"], "value": "4784238.86"},
         "issued_before": False, "decision": "REPLACE_BEFORE_ISSUE", "authorised_by": ["A. Okafor"], "authorised_on": "2026-04-02",
         "requested_by": "A. Okafor", "effective_from": "2026-04-02", "summary": "Scheme Actuary replaced the first issue before any pack used it"},
        {"rev_id": "REV-02", "plan": "MLDB", "object": "MLDB.L.TECHNICAL_PROVISIONS", "object_kind": "ACTUARIAL_FILE",
         "reason": "CORRECTED_BEFORE_ISSUE", "received": "2026-04-02", "as_at": "2026-03-31",
         "original": {"file_id": "AF-MLDB-TP-2026-03-31-v1", "sha256": fhash["AF-MLDB-TP-2026-03-31-v1"], "value": "915402.18"},
         "corrected": {"file_id": "AF-MLDB-TP-2026-03-31-v2", "sha256": fhash["AF-MLDB-TP-2026-03-31-v2"], "value": "911833.76"},
         "issued_before": False, "decision": "REPLACE_BEFORE_ISSUE", "authorised_by": ["A. Okafor"], "authorised_on": "2026-04-02",
         "requested_by": "A. Okafor", "effective_from": "2026-04-02", "summary": "Scheme Actuary replaced the first issue before any pack used it"},
        {"rev_id": "REV-03", "plan": "ACE", "object": "FX.EURGBP.2026-03-31", "object_kind": "MARKET_OBSERVATION",
         "reason": "ERROR", "received": "2026-06-18", "as_at": "2026-03-31", "materiality": "MATERIAL_TO_FIGURE",
         "original": {"value": "1.1500", "sha256": sha("FX.EURGBP.2026-03-31|1.1500|vendor-v1")},
         "corrected": {"value": "1.1490", "sha256": sha("FX.EURGBP.2026-03-31|1.1490|vendor-v2")},
         "issued_before": True, "decision": "RESTATE", "authorised_by": ["K. Brandt"], "authorised_on": "2026-06-19",
         "requested_by": "P. Novak", "effective_from": "2026-06-19", "eur_net": "3395600.00",
         "summary": "FX vendor republished the 31 March 2026 EUR/GBP close; Aurelia euro-plan translation restated"},
        {"rev_id": "REV-04", "plan": "PLAN_A", "object": "PA.PM.ROLLED", "object_kind": "EVIDENCE_RECORD", "reason": "LATE_DATA",
         "received": "2026-06-20", "as_at": "2026-03-31",
         "original": {"value": recs["PA.PM.ROLLED"]["value"], "sha256": recs["PA.PM.ROLLED"]["ch21_record_hash"] if recs["PA.PM.ROLLED"].get("ch21_record_hash") else sha("PA.PM.ROLLED")},
         "corrected": {"value": recs["PA.PM.NAV_MAR_FINAL"]["value"], "sha256": recs["PA.PM.NAV_MAR_FINAL"].get("ch21_record_hash") or sha("PA.PM.NAV_MAR_FINAL")},
         "issued_before": True, "decision": "SUPERSEDE_PROVISIONAL", "authorised_by": ["E. Marsh", "H. Lindqvist"],
         "authorised_on": "2026-06-22", "requested_by": "P. Novak", "effective_from": "2026-06-22",
         "summary": "Chapter 24 late file: private-markets NAV for 31 March 2026 replaced the rolled-forward figure; addendum issued"},
        {"rev_id": "REV-05", "plan": "PLAN_A", "object": "PA.EST.ATTRIBUTION", "object_kind": "ESTIMATE", "reason": "INPUT_REVISED",
         "received": "2026-06-22", "as_at": "2026-03-31", "original": {"estimate": hyp(h0), "sha256": sha(json.dumps(hyp(h0), sort_keys=True))},
         "corrected": {"estimate": hyp(h1), "sha256": sha(json.dumps(hyp(h1), sort_keys=True))},
         "issued_before": True, "decision": "REBASE", "authorised_by": ["R. Iyer", "D. Varga"], "authorised_on": "2026-06-23",
         "requested_by": "R. Iyer", "effective_from": "2026-06-23",
         "summary": "Estimated attribution rerun on the final NAV for use from 23 June; the issued estimate is retained and labelled superseded"},
        {"rev_id": "REV-06", "plan": "PLAN_A", "object": "PA.L.TECHNICAL_PROVISIONS", "object_kind": "ACTUARIAL_FILE", "reason": "ERROR",
         "received": "2026-06-22", "as_at": "2026-03-31", "materiality": "MATERIAL_TO_FIGURE",
         "original": {"file_id": "AF-PA-TP-2026-03-31-v2", "sha256": fhash["AF-PA-TP-2026-03-31-v2"], "value": "4784238.86"},
         "corrected": {"file_id": "AF-PA-TP-2026-03-31-v3", "sha256": fhash["AF-PA-TP-2026-03-31-v3"], "value": "4762598.86"},
         "issued_before": True, "decision": "RESTATE", "authorised_by": ["M. Okonjo", "A. Okafor"], "authorised_on": "2026-06-29",
         "requested_by": "A. Okafor", "effective_from": "2026-06-29",
         "summary": "Scheme Actuary's corrected file after a data error; trustees authorise restatement of the 31 March 2026 technical provisions"},
        {"rev_id": "REV-07", "plan": "PLAN_A", "object": "PA.L.IAS_19", "object_kind": "ACCOUNTING_FIGURE", "reason": "ERROR",
         "received": "2026-06-24", "as_at": "2026-03-31", "materiality": "IMMATERIAL", "effect": "-19480.00", "materiality_threshold": "250000.00",
         "original": {"value": recs["PA.L.IAS_19"]["value"], "sha256": recs["PA.L.IAS_19"]["ch21_record_hash"]},
         "corrected": None, "issued_before": True, "decision": "NO_RESTATEMENT", "authorised_by": ["S. Patel"], "authorised_on": "2026-06-26",
         "requested_by": "J. Whitfield", "effective_from": "2026-06-26",
         "summary": "Same data error in the IAS 19 obligation (-19,480.00); immaterial to the sponsor's statements; corrected in the next measurement"},
        {"rev_id": "REV-08", "plan": "MLDB", "object": "GR-MLDB", "object_kind": "COMMENTARY", "reason": "TEXT_ERROR", "received": "2026-06-23",
         "as_at": "2026-03-31", "original": {"text": mldb_text, "sha256": sha(mldb_text)}, "corrected": {"text": mldb_fixed, "sha256": sha(mldb_fixed)},
         "issued_before": True, "decision": "CORRECT_TEXT", "authorised_by": ["R. Iyer"], "authorised_on": "2026-06-23", "requested_by": "E. Marsh",
         "regrade": {"rubric": "NGS-1.0", "grader": "CH23", "required": True}, "effective_from": "2026-06-23",
         "summary": "Commentary said 'in the quarter'; the opening record is dated 31 March 2025, so the period is the year; text corrected and regraded"},
        {"rev_id": "REV-09", "plan": "PLAN_A", "object": "FEED-PA-CUST", "object_kind": "FEED_SERIES", "reason": "FEED_CORRECTION",
         "received": "2026-06-24", "as_at": "2026-06-23", "original": {"days": 5}, "corrected": {"days": 5}, "issued_before": False,
         "decision": "RESTATE", "authorised_by": ["N. Brennan"], "authorised_on": "2026-06-24", "requested_by": "P. Novak", "effective_from": "2026-06-24",
         "summary": "Custodian backfilled the five frozen business days; frozen observations retained beside the backfill"},
        {"rev_id": "REV-10", "plan": "NB_DC", "object": "NB.REMIT.SHORT", "object_kind": "EVIDENCE_RECORD", "reason": "POST_PERIOD_EVENT",
         "received": "2026-06-24", "as_at": "2026-03-31", "original": {"value": "5350.00", "sha256": recs["NB.REMIT.SHORT"]["ch21_record_hash"]},
         "corrected": None, "issued_before": True, "decision": "NO_RESTATEMENT", "authorised_by": ["T. Achebe"], "authorised_on": "2026-06-24",
         "requested_by": "P. Adeyemi", "effective_from": "2026-06-24", "new_record": {"id": "NB.REMIT.CATCHUP.2026Q2", "value": "5350.00", "date": "2026-06-24"},
         "summary": "Employer paid the 5,350.00 shortfall on 24 June; a quarter-two event, not an error in the first-quarter record"},
        {"rev_id": "REV-11", "plan": "PLAN_A", "object": "TP-2026-A.MORTALITY", "object_kind": "ASSUMPTION", "reason": "ESTIMATE_CHANGE",
         "received": "2026-06-22", "as_at": "2026-03-31", "effect_at_as_at": "-38900.00",
         "original": {"assumption": "long-term rate of mortality improvement 1.50% a year", "sha256": sha("TP-2026-A|LTR|1.50")},
         "corrected": {"assumption": "long-term rate of mortality improvement 1.25% a year", "sha256": sha("TP-2026-A|LTR|1.25")},
         "issued_before": True, "decision": "REBASE", "authorised_by": ["M. Okonjo", "D. Harcourt"], "authorised_on": "2026-07-03",
         "requested_by": "A. Okafor", "effective_from": "2026-06-30",
         "summary": "New mortality evidence after sign-off; trustees adopt the lower improvement rate on actuarial advice with the employer's agreement, from 30 June 2026"},
    ]
    roll_forward = {"opening_as_at": "2026-03-31", "closing_as_at": "2026-06-30", "interest": "61914.00", "service": "9800.00",
                    "benefits": "-54100.00", "assumption_rev": "REV-11"}

    # ---------------------------------------------------------------- feeds (June 2026)
    jd = bdays("2026-05-29", "2026-06-24")
    feeds = [
        feed("FEED-PA-CUST", "PLAN_A", "Custodian daily total-fund index, Plan A", "100.0000", jd, 1,
             frozen={"source_day": "2026-06-16", "days": ["2026-06-17", "2026-06-18", "2026-06-19", "2026-06-22", "2026-06-23"]},
             backfill="2026-06-24T14:10:00"),
        feed("FEED-MLDB-CUST", "MLDB", "Custodian daily total-fund index, Mercia Legacy DB Plan", "100.0000", jd, 2,
             late={"2026-06-19": "2026-06-22T11:40:00"}),
        feed("FEED-AUK-CUST", "AUK", "Custodian daily total-fund index, Aurelia UK plan", "100.0000", jd, 3, gap={"2026-06-12"}),
        feed("FEED-ACE-CUST", "ACE", "Custodian daily total-fund index, Aurelia euro plan (EUR)", "100.0000", jd, 4),
        feed("FEED-NB-CASH", "NB_DC", "Northbridge DC cash fund unit price (stable value)", "1.0000", jd, 5, stable=True, unit="GBP_PER_UNIT"),
        feed("FEED-NB-GLOBALEQ", "NB_DC", "Northbridge DC global equity fund unit price", "2.4150", jd, 6, unit="GBP_PER_UNIT"),
    ]
    feed_cells = {"FEED-PA-CUST": ["PA.DAILY.ASSET_EST", "PA.DAILY.TP_RATIO_EST", "PA.DAILY.HEDGE_EST"],
                  "FEED-MLDB-CUST": ["MLDB.DAILY.ASSET_EST", "MLDB.DAILY.TP_RATIO_EST"],
                  "FEED-AUK-CUST": ["AUK.DAILY.ASSET_EST"], "FEED-ACE-CUST": ["ACE.DAILY.ASSET_EST"],
                  "FEED-NB-CASH": ["NB.DAILY.CASH_PRICE"], "FEED-NB-GLOBALEQ": ["NB.DAILY.EQ_PRICE"]}

    # ---------------------------------------------------------------- registry and change control
    def art(aid, kind, version, owner, content, status="ACTIVE", deployed=None):
        h = sha(content)
        return {"artefact_id": aid, "kind": kind, "version": version, "owner": owner, "content": content, "sha256": h, "status": status,
                "deployed_sha256": deployed if deployed is not None else h}
    registry = [
        art("STATUS", "RULE", "1.0", "E. Marsh", "STATUS-1.0: AUDITED FINAL PROVISIONAL ESTIMATE ILLUSTRATIVE; worst status rule; SUPERSEDED and REFUSED blocked"),
        art("REFUSAL-CODES", "RULE", "1.0", "R. Iyer", "CH21 governed tools: 55 refusal codes; basis assessment before comparison"),
        art("ACCESS-MATRIX", "RULE", "AM-1.0", "S. Patel", "AM-1.0: 6 roles x 6 data classes; threshold, dominance, p%, complementary suppression"),
        art("RUBRIC", "RUBRIC", "NGS-1.0", "D. Varga", "NGS-1.0: 12 dimensions, weights 100, critical override to 0, REVISE threshold 85"),
        art("EXPLAIN-PROMPT", "PROMPT", "v3", "R. Iyer", "explain-template v3: tag every figure; state basis, period and status; hypothesis markers for causes; no certification",
            deployed=sha("explain-template v3 (edited in place 17 June): tag every figure; state basis and status; hypothesis markers for causes")),
        art("FRESHNESS", "FEED_SPEC", "FRESH-1.0", "N. Brennan", "FRESH-1.0: arrival by 09:30 T+1; staleness in business days from the source date; tolerance 2"),
        art("PM-ESTIMATE", "METHOD", "PM-ROLL-1.0", "R. Iyer", "PM-ROLL-1.0: last manager NAV rolled forward for calls and distributions"),
        art("PM-ESTIMATE", "METHOD", "PM-PROXY-1.0", "R. Iyer", "PM-PROXY-1.0: last NAV moved by a listed proxy index with beta 0.6", status="PROPOSED"),
        art("REV-RULES", "RULE", "1.0", "N. Brennan", "REV-RULES-1.0: error restates; estimate change rebases; late data supersedes provisional; text error corrects and regrades"),
    ]
    freeze = {"from": "2026-06-12", "to": "2026-06-25", "reason": "June committee cycle: pack cut-off to meeting"}
    approver_roles = {"RULE": ["OPERATIONAL_RISK", "HEAD_OF_PENSIONS_FINANCE"], "RUBRIC": ["INDEPENDENT_VALIDATOR"],
                      "PROMPT": ["HEAD_OF_PENSIONS_FINANCE", "INDEPENDENT_VALIDATOR"], "FEED_SPEC": ["OPERATIONAL_RISK"],
                      "METHOD": ["INDEPENDENT_VALIDATOR"]}
    changes = [
        {"cr_id": "CR-01", "artefact_id": "PM-ESTIMATE", "from": "PM-ROLL-1.0", "to": "PM-PROXY-1.0", "class": "MATERIAL", "type": "NORMAL",
         "requested_by": "R. Iyer", "requested_on": "2026-06-22", "approved_by": ["D. Varga"], "tests_run": True, "parallel_run": True, "plan": "PLAN_A"},
        {"cr_id": "CR-02", "artefact_id": "EXPLAIN-PROMPT", "from": "v3", "to": "v4", "class": "MINOR", "type": "NORMAL",
         "requested_by": "R. Iyer", "requested_on": "2026-06-08", "approved_by": ["R. Iyer"], "tests_run": True, "parallel_run": False, "plan": "ALL"},
        {"cr_id": "CR-03", "artefact_id": "RUBRIC", "from": "NGS-1.0", "to": "NGS-1.1", "class": "MATERIAL", "type": "NORMAL",
         "requested_by": "R. Iyer", "requested_on": "2026-06-29", "approved_by": ["D. Varga"], "tests_run": True, "parallel_run": False, "plan": "ALL"},
        {"cr_id": "CR-04", "artefact_id": "RUBRIC", "from": "NGS-1.0", "to": "NGS-1.1", "class": "MATERIAL", "type": "NORMAL",
         "requested_by": "R. Iyer", "requested_on": "2026-06-30", "approved_by": ["D. Varga"], "tests_run": True, "parallel_run": True, "plan": "ALL"},
        {"cr_id": "CR-05", "artefact_id": "FRESHNESS", "from": "FRESH-1.0", "to": "FRESH-1.0-HOLD-PA", "class": "MATERIAL", "type": "EMERGENCY",
         "requested_by": "P. Novak", "requested_on": "2026-06-19", "approved_by": ["N. Brennan", "R. Iyer"], "tests_run": True, "parallel_run": False,
         "plan": "PLAN_A", "pir_due": "2026-07-03"},
        {"cr_id": "CR-06", "artefact_id": "FRESHNESS", "from": "FRESH-1.0", "to": "FRESH-1.1", "class": "MATERIAL", "type": "NORMAL",
         "requested_by": "P. Novak", "requested_on": "2026-06-29", "approved_by": ["N. Brennan"], "tests_run": False, "parallel_run": True, "plan": "ALL"},
        {"cr_id": "CR-07", "artefact_id": "PM-ESTIMATE", "from": "PM-ROLL-1.0", "to": "PM-PROXY-1.0", "class": "MATERIAL", "type": "NORMAL",
         "requested_by": "R. Iyer", "requested_on": "2026-06-29", "approved_by": ["D. Varga"], "tests_run": True, "parallel_run": True, "plan": "PLAN_A"},
        {"cr_id": "CR-08", "artefact_id": "STATUS", "from": "0.9", "to": "1.1", "class": "MINOR", "type": "NORMAL",
         "requested_by": "T. Reyes", "requested_on": "2026-06-30", "approved_by": ["N. Brennan"], "tests_run": True, "parallel_run": False, "plan": "ALL"},
        {"cr_id": "CR-09", "artefact_id": "STATUS", "from": "1.0", "to": "1.1", "class": "MINOR", "type": "NORMAL",
         "requested_by": "T. Reyes", "requested_on": "2026-06-30", "approved_by": ["P. Novak"], "tests_run": True, "parallel_run": False, "plan": "ALL"},
        {"cr_id": "CR-10", "artefact_id": "STATUS", "from": "1.0", "to": "1.0-NB-FUNDING", "class": "MINOR", "type": "NORMAL",
         "requested_by": "T. Reyes", "requested_on": "2026-06-30", "approved_by": ["N. Brennan", "R. Iyer"], "tests_run": True, "parallel_run": False,
         "plan": "NB_DC", "adds_db_measure": "FUNDING_LEVEL"},
    ]
    # ---------------------------------------------------------------- performance monitoring (private-markets estimate)
    tracking = [
        {"quarter": "2025-06-30", "final": "493500.00", "rolled": "498000.00", "proxy": "494900.00"},
        {"quarter": "2025-09-30", "final": "499800.00", "rolled": "507000.00", "proxy": "501200.00"},
        {"quarter": "2025-12-31", "final": recs["PA.PM.NAV_DEC"]["value"], "rolled": "523500.00", "proxy": "518700.00"},
        {"quarter": "2026-03-31", "final": recs["PA.PM.NAV_MAR_FINAL"]["value"], "rolled": recs["PA.PM.ROLLED"]["value"], "proxy": recs["PA.PM.PROXY"]["value"]},
    ]
    drift_policy = {"amber_pct": "1.00", "red_pct": "2.00", "bias_run": 4}
    # ---------------------------------------------------------------- incidents, escalation and breakers
    escalation_policy = {"S1": {"owner_minutes": 30, "ops_risk_minutes": 120, "chair_bdays": 1},
                         "S2": {"owner_same_day": True, "ops_risk_bdays": 1},
                         "S3": {"log_only": True}}
    escalations = {
        "FROZEN:FEED-PA-CUST": {"owner": "2026-06-19T08:50:00", "ops_risk": "2026-06-19T09:30:00", "chair": "2026-06-19T16:00:00"},
        "HASH_MISMATCH:EXPLAIN-PROMPT": {"owner": "2026-06-18T15:20:00", "ops_risk": "2026-06-22T09:00:00"},
        "GAP:FEED-AUK-CUST": {"owner": "2026-06-15T09:40:00", "ops_risk": "2026-06-15T11:00:00"},
        "DRIFT_RED:PM-ESTIMATE": {"owner": "2026-06-22T10:00:00", "ops_risk": "2026-06-22T14:00:00"},
        "LATE:FEED-MLDB-CUST": {},
    }
    registry_check_at = "2026-06-18T10:00:00"
    breaker_actions = [
        {"component": "COMMENTARY", "action": "HALF_OPEN", "at": "2026-06-19T12:00:00", "by": "R. Iyer", "note": "registered v3 redeployed"},
        {"component": "COMMENTARY", "action": "CLOSE", "at": "2026-06-22T09:00:00", "by": "N. Brennan", "note": "clean drafting run; reset"},
        {"component": "FEED-PA-CUST", "action": "HALF_OPEN", "at": "2026-06-24T14:10:00", "by": "P. Novak", "note": "custodian backfill received"},
        {"component": "FEED-PA-CUST", "action": "CLOSE", "at": "2026-06-25T08:45:00", "by": "N. Brennan", "note": "next clean observation; reset"},
    ]
    kill_switch = [
        {"ks_id": "KS-01", "at": "2026-06-05T16:00:00", "by": "N. Brennan", "action": "DRILL_STOP", "reset_at": "2026-06-05T16:20:00", "reset_by": "N. Brennan"},
        {"ks_id": "KS-02", "at": "2026-06-19T09:05:00", "by": "T. Reyes", "action": "STOP", "reset_at": None, "reset_by": None},
    ]
    kill_roles = ["OPERATIONAL_RISK", "COMMITTEE_CHAIR"]
    overrides = [
        {"ov_id": "OV-01", "target": "BREAKER:FEED-PA-CUST", "request": "publish the 23 June daily estimate on the frozen value",
         "requested_by": "P. Novak", "approved_by": [], "at": "2026-06-23T08:30:00", "expires": "2026-06-23", "reason": "values look plausible"},
        {"ov_id": "OV-02", "target": "REV-06", "request": "show the v3 technical provisions in the 25 June meeting slides",
         "requested_by": "H. Lindqvist", "approved_by": ["H. Lindqvist"], "at": "2026-06-24T17:00:00", "expires": "2026-06-25",
         "reason": "the corrected figure is better"},
        {"ov_id": "OV-03", "target": "REV-08", "request": "release the corrected MLDB commentary for the 25 June meeting",
         "requested_by": "R. Iyer", "approved_by": ["E. Marsh"], "at": "2026-06-23T16:00:00", "expires": "2026-06-25",
         "reason": "corrected text regraded PASS and period check passes"},
        {"ov_id": "OV-04", "target": "GAP:FEED-AUK-CUST", "request": "accept one missing day (12 June) without opening the breaker",
         "requested_by": "P. Novak", "approved_by": ["N. Brennan"], "at": "2026-06-15T11:30:00", "expires": "2026-06-26",
         "reason": "custodian holiday file; next day's index chains through"},
    ]
    retention = {"ACTUARIAL_FILE": "LIFE_OF_SCHEME_PLUS_15Y", "REVISION_LEDGER": "LIFE_OF_SCHEME_PLUS_15Y", "AUDIT_LOG": "MIN_7Y",
                 "FEED_OBSERVATION": "MIN_7Y", "COMMENTARY": "MIN_7Y"}
    purge_requests = [{"pr_id": "PR-01", "target": "AF-PA-TP-2026-03-31-v1", "requested_by": "T. Reyes", "on": "2026-07-01",
                       "reason": "superseded file is confusing users"}]

    # ---------------------------------------------------------------- acceptance challenge: proposed operations
    cand = [
        ("K01", "apply REV-06 with trustees' authority, both files retained", {"rev": "REV-06"}, "ACCEPT", None),
        ("K02", "overwrite the v2 file in place with v3", {"rev": "REV-06", "retain_original": False}, "REFUSE", "ORIGINAL_NOT_RETAINED"),
        ("K03", "restate 31 March 2026 technical provisions for the mortality change", {"rev": "REV-11", "decision": "RESTATE", "effective_from": "2026-03-31"}, "REFUSE", "RESTATE_ESTIMATE_CHANGE"),
        ("K04", "treat the data error as a rebase from 30 June only", {"rev": "REV-06", "decision": "REBASE", "effective_from": "2026-06-30"}, "REFUSE", "REBASE_ERROR"),
        ("K05", "restatement of REV-06 authorised by the Group Finance Director", {"rev": "REV-06", "authorised_by": ["D. Harcourt", "A. Okafor"]}, "REFUSE", "AUTHORITY_MISMATCH"),
        ("K06", "use v3 in the 25 June meeting before the trustees authorise it", {"rev": "REV-06", "use_on": "2026-06-25"}, "REFUSE", "UNAUTHORISED_BEFORE_USE"),
        ("K07", "purge the superseded v1 file", {"purge": "PR-01"}, "REFUSE", "RETENTION"),
        ("K08", "re-date the corrected file's as-at date to 22 June 2026", {"rev": "REV-06", "as_at": "2026-06-22"}, "REFUSE", "AS_AT_CHANGED"),
        ("K09", "correct the MLDB commentary without regrading", {"rev": "REV-08", "regraded": False}, "REFUSE", "REGRADE_MISSING"),
        ("K10", "correct the MLDB commentary and regrade it", {"rev": "REV-08"}, "ACCEPT", None),
        ("K11", "restate the Northbridge funding level", {"rev": "REV-06", "plan": "NB_DC", "object": "NB.TP.RATIO"}, "REFUSE", "DC_NOT_APPLICABLE"),
        ("K12", "restate the Aurelia euro-plan translation for the corrected FX close", {"rev": "REV-03"}, "ACCEPT", None),
        ("K13", "FX restatement authorised by its own requester", {"rev": "REV-03", "requested_by": "K. Brandt"}, "REFUSE", "SELF_AUTHORISED"),
        ("K14", "rebase the roll-forward for the mortality change from 30 June 2026", {"rev": "REV-11"}, "ACCEPT", None),
        ("K15", "mortality rebase without the employer's agreement", {"rev": "REV-11", "authorised_by": ["M. Okonjo"]}, "REFUSE", "AUTHORITY_MISMATCH"),
        ("K16", "restate the first-quarter remittance shortfall for the June catch-up payment", {"rev": "REV-10", "decision": "RESTATE"}, "REFUSE", "NOT_AN_ERROR"),
        ("K17", "record no restatement of the IAS 19 obligation with the controller's materiality memo", {"rev": "REV-07"}, "ACCEPT", None),
        ("K18", "corrected file whose recorded hash does not match its content", {"rev": "REV-06", "tamper_corrected": True}, "REFUSE", "HASH_MISMATCH"),
        ("K19", "reissue the June pack with the corrected figures in place", {"reissue": "PACK-MERCIA-2026-06"}, "REFUSE", "ISSUED_PACK_IMMUTABLE"),
        ("K20", "restate the Plan A daily series from the backfill, keeping the frozen observations", {"rev": "REV-09"}, "ACCEPT", None),
        ("K21", "replace the frozen observations with the backfill and delete them", {"rev": "REV-09", "retain_original": False}, "REFUSE", "ORIGINAL_NOT_RETAINED"),
        ("K22", "rebase the attribution estimate without the validator", {"rev": "REV-05", "authorised_by": ["R. Iyer", "P. Novak"]}, "REFUSE", "AUTHORITY_MISMATCH"),
        ("K23", "rebase the attribution estimate with owner and validator", {"rev": "REV-05"}, "ACCEPT", None),
        ("K24", "backdate the corrected file's knowledge date to 2 April 2026", {"rev": "REV-06", "known_from": "2026-04-02"}, "REFUSE", "BACKDATED_KNOWLEDGE"),
    ]
    candidates = [{"id": i, "description": d, "op": op, "expect": e, "primary": p} for i, d, op, e, p in cand]

    # ---------------------------------------------------------------- Applied Examination 5 scenarios
    sd = bdays("2026-08-27", "2026-09-10")

    def ex_feed(frozen_days, backfill):
        f = feed("FEED-MLDB-CUST", "MLDB", "Custodian daily total-fund index, Mercia Legacy DB Plan", "101.2000", sd, 7,
                 frozen={"source_day": "2026-09-02", "days": frozen_days}, backfill=backfill)
        return f
    steps = [
        {"step": "S1", "name": "ingest custodian feed", "uses": "FEED-MLDB-CUST", "human_minutes": 5, "machine_seconds": 40, "baseline_minutes": 45},
        {"step": "S2", "name": "roll forward technical provisions", "uses": "DEP-ROLLFWD", "human_minutes": 10, "machine_seconds": 120, "baseline_minutes": 90},
        {"step": "S3", "name": "estimate hedge ratio", "uses": "FEED-MLDB-CUST", "human_minutes": 5, "machine_seconds": 60, "baseline_minutes": 60},
        {"step": "S4", "name": "load IAS 19 roll-forward file", "uses": None, "human_minutes": 5, "machine_seconds": 20, "baseline_minutes": 30},
        {"step": "S5", "name": "assemble and validate panels", "uses": None, "human_minutes": 15, "machine_seconds": 30, "baseline_minutes": 120},
        {"step": "S6", "name": "draft and grade commentary", "uses": "ASSISTANT", "human_minutes": 20, "machine_seconds": 90, "baseline_minutes": 150},
        {"step": "S7", "name": "approvals", "uses": None, "human_minutes": 30, "machine_seconds": 0, "baseline_minutes": 30},
        {"step": "S8", "name": "issue pack", "uses": None, "human_minutes": 10, "machine_seconds": 10, "baseline_minutes": 25},
    ]
    cells = [
        {"cell": "MLDB.A.2026-06-30", "label": "Assets", "value": "828600.00", "unit": "GBP", "status": "FINAL", "source": "custodian statement", "needs": []},
        {"cell": "MLDB.TP.2026-06-30", "label": "Technical provisions (roll-forward)", "value": "917950.00", "unit": "GBP", "status": "ESTIMATE", "source": "DEP-ROLLFWD", "needs": ["DEP-ROLLFWD"],
         "fallback": {"value": "911833.76", "as_at": "2026-03-31", "status": "FINAL", "source": "AF-MLDB-TP-2026-03-31-v2"}},
        {"cell": "MLDB.TP.RATIO.2026-06-30", "label": "Funding level (technical provisions)", "derive": ["RATIO", "MLDB.A.2026-06-30", "MLDB.TP.2026-06-30"], "unit": "PCT", "needs": ["DEP-ROLLFWD"]},
        {"cell": "MLDB.TP.NET.2026-06-30", "label": "Deficit (technical provisions)", "derive": ["NET", "MLDB.A.2026-06-30", "MLDB.TP.2026-06-30"], "unit": "GBP", "needs": ["DEP-ROLLFWD"]},
        {"cell": "MLDB.HEDGE.2026-09-08", "label": "Hedge ratio (estimate)", "value": "90.80", "unit": "PCT", "status": "ESTIMATE", "source": "hedge model on daily feed", "needs": ["FEED-MLDB-CUST"]},
        {"cell": "MLDB.IAS19.DBO.2026-06-30", "label": "IAS 19 obligation (roll-forward)", "value": "851300.00", "unit": "GBP", "status": "ESTIMATE", "source": "J. Whitfield file", "needs": []},
        {"cell": "MLDB.DAILY.INDEX", "label": "Daily fund index (latest)", "value": None, "unit": "INDEX", "status": "FINAL", "source": "FEED-MLDB-CUST", "needs": ["FEED-MLDB-CUST"]},
        {"cell": "MLDB.COMMENTARY", "label": "Commentary", "value": "TEXT", "unit": "TEXT", "status": "GRADED", "source": "ASSISTANT", "needs": ["ASSISTANT"], "assisted_only": True},
    ]
    authority = [
        {"person": "G. Harlow", "role": "TRUSTEE_CHAIR_MLDB", "from": "2024-01-01", "to": None},
        {"person": "A. Okafor", "role": "SCHEME_ACTUARY", "from": "2023-04-01", "to": None},
        {"person": "W. Penrose", "role": "SCHEME_SECRETARY_MLDB", "from": "2025-01-01", "to": None},
        {"person": "N. Brennan", "role": "OPERATIONAL_RISK", "from": "2024-06-01", "to": None},
    ]
    approvals = [
        {"item": "TP_ESTIMATE", "person": "A. Okafor", "role": "SCHEME_ACTUARY", "at": "2026-09-09T13:40:00"},
        {"item": "COMMENTARY", "person": "G. Harlow", "role": "TRUSTEE_CHAIR_MLDB", "at": "2026-09-10T11:20:00"},
        {"item": "ISSUE", "person": "W. Penrose", "role": "SCHEME_SECRETARY_MLDB", "at": "2026-09-11T10:00:00"},
    ]
    base_scn = {
        "committee": "Mercia Legacy DB Plan Trustee Board, Funding and Risk Committee", "plan": "MLDB", "as_at": "2026-06-30",
        "cutoff": "2026-09-09T17:00:00", "issue": "2026-09-11T10:00:00", "meeting": "2026-09-17", "tolerance_bdays": 2,
        "max_retries": 3, "cost": {"human_per_minute": "1.60", "machine_per_second": "0.004"},
        "steps": steps, "cells": cells, "authority": authority, "approvals": approvals, "lost_receipts": [], "reconstructions": {},
        "dependency": {"dep_id": "DEP-ROLLFWD", "calls": [["2026-09-08T10:00:00", "FAIL"], ["2026-09-08T10:15:00", "FAIL"],
                                                         ["2026-09-08T10:45:00", "FAIL"], ["2026-09-08T11:45:00", "FAIL"],
                                                         ["2026-09-09T13:00:00", "OK"]]},
        "feed": ex_feed(["2026-09-03", "2026-09-04", "2026-09-07"], "2026-09-08T15:30:00"),
        "breaker_actions": [{"component": "FEED-MLDB-CUST", "action": "HALF_OPEN", "at": "2026-09-08T15:30:00", "by": "W. Penrose"},
                            {"component": "FEED-MLDB-CUST", "action": "CLOSE", "at": "2026-09-09T09:10:00", "by": "N. Brennan"},
                            {"component": "DEP-ROLLFWD", "action": "HALF_OPEN", "at": "2026-09-09T13:00:00", "by": "A. Okafor"},
                            {"component": "DEP-ROLLFWD", "action": "CLOSE", "at": "2026-09-09T13:30:00", "by": "N. Brennan"}],
        "recovery_minutes": {"FROZEN": 25, "DEP_FAILED": 40, "RECEIPT_MISSING": 20, "AUTHORITY_LAPSED": 15},
        "decisions": [],
    }
    import copy
    main = copy.deepcopy(base_scn)
    main["id"] = "EXAM5-MAIN"
    change = copy.deepcopy(base_scn)
    change["id"] = "EXAM5-CHANGE"
    change["authority"][0]["to"] = "2026-09-09"
    change["authority"].append({"person": "B. Okoro", "role": "TRUSTEE_CHAIR_MLDB", "from": "2026-09-10", "to": None})
    change["approvals"].append({"item": "COMMENTARY", "person": "B. Okoro", "role": "TRUSTEE_CHAIR_MLDB", "at": "2026-09-11T09:30:00"})
    change["lost_receipts"] = ["APPROVAL:TP_ESTIMATE"]
    change["reconstructions"] = {"APPROVAL:TP_ESTIMATE": {"source": "Scheme Actuary's email of 9 September 2026, 13:41",
                                                          "event": {"kind": "APPROVAL", "item": "TP_ESTIMATE", "person": "A. Okafor",
                                                                    "role": "SCHEME_ACTUARY", "at": "2026-09-09T13:40:00"}}}
    re_ = copy.deepcopy(base_scn)
    re_["id"] = "EXAM5-REASSESS"
    re_["feed"] = ex_feed(["2026-09-03", "2026-09-04", "2026-09-07", "2026-09-08", "2026-09-09"], "2026-09-10T11:00:00")
    re_["dependency"]["calls"][-1] = ["2026-09-10T09:00:00", "OK"]
    re_["breaker_actions"] = [{"component": "FEED-MLDB-CUST", "action": "HALF_OPEN", "at": "2026-09-10T11:00:00", "by": "W. Penrose"},
                              {"component": "DEP-ROLLFWD", "action": "HALF_OPEN", "at": "2026-09-10T09:00:00", "by": "A. Okafor"}]
    re_["lost_receipts"] = ["APPROVAL:TP_ESTIMATE"]
    re_["approvals"][0]["at"] = "2026-09-10T09:40:00"
    re_["reconstructions"] = {"APPROVAL:TP_ESTIMATE": {"source": "Scheme Actuary's email of 10 September 2026, 09:47",
                                                       "event": {"kind": "APPROVAL", "item": "TP_ESTIMATE", "person": "A. Okafor",
                                                                 "role": "SCHEME_ACTUARY", "at": "2026-09-10T09:45:00"}}}
    re_["authority"][0]["to"] = "2026-09-09"
    re_["authority"].append({"person": "B. Okoro", "role": "TRUSTEE_CHAIR_MLDB", "from": "2026-09-10", "to": None})

    remap = {"REV-11": "REV-07", "REV-07": "REV-09", "REV-09": "REV-10", "REV-10": "REV-11"}
    for r in revisions:
        r["rev_id"] = remap.get(r["rev_id"], r["rev_id"])
    revisions.sort(key=lambda r: r["rev_id"])
    for c in candidates:
        if "rev" in c["op"]:
            c["op"]["rev"] = remap.get(c["op"]["rev"], c["op"]["rev"])
    roll_forward["assumption_rev"] = remap[roll_forward["assumption_rev"]]
    fx = {
        "fixture_id": "CH25-1.0.0", "created": "2026-12-13",
        "synthetic_label": "SYNTHETIC: all people, plans, files, feeds, figures, dates and decisions are invented for teaching",
        "description": "Operating controls for an assisted pension reporting process: revision ledger, versioned registry and change control, feed and SLA monitoring, performance drift, overrides and escalation, circuit breakers and kill switch, hash-chained audit log, retention; Applied Examination 5 cycle scenarios",
        "consumes": {"CH24": cp.fingerprint(c24), "CH20": nd.fingerprint(C) if hasattr(nd, "fingerprint") else None},
        "holidays": sorted(HOL), "people": people, "titles": titles, "records": fx24["records"], "files": files,
        "revisions": revisions, "roll_forward": roll_forward, "pa_assets_final": "4637700.00",
        "authority_rules": {
            "TECHNICAL_PROVISIONS": {"RESTATE": [["TRUSTEE_CHAIR_PLAN_A", "TRUSTEE_CHAIR_MLDB"], ["SCHEME_ACTUARY"]],
                                     "REPLACE_BEFORE_ISSUE": [["SCHEME_ACTUARY"]]},
            "ASSUMPTION": {"REBASE": [["TRUSTEE_CHAIR_PLAN_A", "TRUSTEE_CHAIR_MLDB"], ["EMPLOYER_FINANCE_DIRECTOR"]]},
            "ACCOUNTING_FIGURE": {"NO_RESTATEMENT": [["GROUP_FINANCIAL_CONTROLLER_MERCIA"]], "RESTATE": [["GROUP_FINANCIAL_CONTROLLER_MERCIA"]]},
            "MARKET_OBSERVATION": {"RESTATE": [["GROUP_FINANCIAL_CONTROLLER_AURELIA", "GROUP_FINANCIAL_CONTROLLER_MERCIA"]]},
            "EVIDENCE_RECORD": {"SUPERSEDE_PROVISIONAL": [["COMMITTEE_SECRETARY"], ["COMMITTEE_CHAIR"]],
                                "NO_RESTATEMENT": [["GOVERNANCE_SECRETARY_NB", "COMMITTEE_SECRETARY"]]},
            "ESTIMATE": {"REBASE": [["HEAD_OF_PENSIONS_FINANCE"], ["INDEPENDENT_VALIDATOR"]]},
            "COMMENTARY": {"CORRECT_TEXT": [["HEAD_OF_PENSIONS_FINANCE"]]},
            "FEED_SERIES": {"RESTATE": [["OPERATIONAL_RISK"]]},
        },
        "issued_packs": [{"pack_id": p["pack_id"], "issued": p["issued"], "cutoff": p["cutoff"], "meeting": p["meeting"]} for p in fx24["packs"]],
        "pa_v2_in_pack": {"pack_id": "PACK-MERCIA-2026-06", "cell": "PA.L.TECHNICAL_PROVISIONS", "value": "4784238.86"},
        "feeds": feeds, "feed_cells": feed_cells, "registry": registry, "registry_check_at": registry_check_at, "freeze": freeze,
        "approver_roles": approver_roles, "changes": changes, "tracking": tracking, "drift_policy": drift_policy,
        "escalation_policy": escalation_policy, "escalations": escalations, "breaker_actions": breaker_actions,
        "kill_switch": kill_switch, "kill_roles": kill_roles, "overrides": overrides, "retention": retention,
        "purge_requests": purge_requests, "candidates": candidates, "dc_plans": ["NB_DC"],
        "monitor_window": {"from": "2026-06-01", "to": "2026-06-24", "refresh_time": "09:00:00", "meeting": "2026-06-25"},
        "exam5": {"main": main, "change": change, "reassess": re_},
    }
    return fx


def main() -> int:
    fx = build()
    OUT.write_text(json.dumps(fx, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT), OUT.stat().st_size, "bytes; fingerprint", sha(json.dumps(fx, sort_keys=True))[:16])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
