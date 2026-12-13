#!/usr/bin/env python3
"""Build fixture CH24-1.0.0 (code/ch24_committee_pack/fixture_ch24.json) from the live Chapter 21, 22 and 23 engines.

The fixture holds the evidence a committee pack may draw on, each record carrying its period, basis and source status:
the Chapter 21 evidence objects (with their sign-off versions, freshness and record hashes), two superseded
technical-provisions versions that Chapter 21 lists but does not value (SYNTHETIC v1 figures), the Chapter 23 opening
Plan A net position, an audit register, the Chapter 22 released membership tables with their release identifiers and
suppression marks, the Chapter 23 grading register (the four institutional explain texts and three grading-set items),
three committee packs (Mercia Group Pensions Committee, Aurelia Group Audit and Risk Committee, Northbridge DC
Governance Committee) with their panels, questions and dates, the late private-markets NAV file, the committee
questions for the false-premise check, and the 28 candidates of the acceptance challenge. Deterministic: run twice,
same bytes. All institutions, people, figures, dates and policies are SYNTHETIC."""
import hashlib
import json
import re
import sys
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch21_agent_workflow import agent_workflow as aw  # noqa: E402
from ch22_data_permissions import data_permissions as dp  # noqa: E402
from ch23_commentary_eval import commentary_eval as ce  # noqa: E402

OUT = ROOT / "code/ch24_committee_pack/fixture_ch24.json"


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ measures for the records the packs use
MEASURE = {
    "PA.TP.RATIO": "FUNDING_LEVEL", "PA.IAS19.RATIO": "FUNDING_LEVEL", "MLDB.TP.RATIO": "FUNDING_LEVEL", "MLDB.IAS19.RATIO": "FUNDING_LEVEL",
    "PA.TP.RATIO_OPEN": "FUNDING_LEVEL", "MLDB.TP.RATIO_OPEN": "FUNDING_LEVEL", "PA.TP.RATIO_CHANGE": "FUNDING_LEVEL_CHANGE",
    "PA.TP.NET": "NET_POSITION", "PA.IAS19.NET": "NET_POSITION", "MLDB.TP.NET": "NET_POSITION", "MLDB.IAS19.NET": "NET_POSITION",
    "MLDB.TP.NET_OPEN": "NET_POSITION", "PA.TP.NET_OPEN": "NET_POSITION", "AUK.IAS19.NET": "NET_POSITION", "ACE.IAS19.NET": "NET_POSITION",
    "AURELIA.NET_MEMO": "MEMO_NET", "AUK.DEFICIT_PCT": "DEFICIT_SHARE_OF_DBO",
    "PA.ASSETS": "ASSETS", "PA.HEDGE.RATIO": "HEDGE_RATIO", "MLDB.HEDGE.RATIO": "HEDGE_RATIO",
    "PA.MKT.NOMINAL_BP": "NOMINAL_YIELD_MOVE", "PA.MKT.INFLATION_BP": "INFLATION_MOVE",
    "PA.EST.DISCOUNT_GBP": "DISCOUNT_RATE_EFFECT", "PA.EST.DISCOUNT_PP": "DISCOUNT_RATE_SHARE", "PA.EST.CONTRIB_PP": "CONTRIBUTIONS_SHARE",
    "PA.CASH.EMPLOYER": "EMPLOYER_CONTRIBUTIONS", "PA.CASH.BENEFITS": "BENEFITS_PAID", "PA.IAS19.PL": "PL_CHARGE",
    "PA.PM.NAV_DEC": "PM_NAV", "PA.PM.ROLLED": "PM_NAV_ROLLED", "PA.PM.PROXY": "PM_NAV_PROXY", "PA.PM.NAV_MAR_FINAL": "PM_NAV",
    "PA.LDI.HEADROOM": "LDI_HEADROOM", "PA.SCN.TP_SURPLUS_100": "SCENARIO_NET",
    "AUK.Q1.DEFICIT_GROWTH": "DEFICIT_GROWTH", "AUK.Q1.RETURN": "ASSET_RETURN", "AUK.Q1.CONTRIB": "EMPLOYER_CONTRIBUTIONS",
    "AUK.Q1.BENEFITS": "BENEFITS_PAID", "AUK.Q1.ASSET_MOVE": "ASSET_MOVEMENT", "AUK.Q1.DBO_MOVE": "DBO_MOVEMENT", "AUK.Q1.INTEREST": "INTEREST_COST",
    "AUK.Q1.SERVICE": "SERVICE_COST", "AUK.Q1.FIN_ASSUMPTIONS": "FINANCIAL_ASSUMPTIONS_EFFECT",
    "ACE.FX": "FX_RATE", "NB.FUNDS": "DC_MEMBER_FUNDS", "NB.DC.MEMBER_FUNDS": "DC_MEMBER_FUNDS", "NB.REMIT.SHORT": "REMITTANCE_SHORTFALL",
    "NB.REMIT.SHORT_PCT": "REMITTANCE_SHORTFALL_SHARE", "NB.UNIT.MOVE_BP": "UNIT_PRICE_MOVE",
}
for b in ("IAS_19", "TECHNICAL_PROVISIONS", "LOW_DEPENDENCY", "PPF_S179", "BUYOUT"):
    for p in ("PA", "MLDB"):
        MEASURE[f"{p}.L.{b}"] = "LIABILITY"
        MEASURE[f"{p}.A.{b}"] = "ASSETS"
for x in ("ACE.A.IAS_19", "ACE.A.IAS_19.DEC2025", "AUK.A.IAS_19"):
    MEASURE[x] = "ASSETS"
for x in ("ACE.L.IAS_19", "ACE.L.IAS_19.DEC2025", "AUK.L.IAS_19"):
    MEASURE[x] = "LIABILITY"
MEASURE["PA.L.TECHNICAL_PROVISIONS.ANCHOR_2025"] = "LIABILITY"
MEASURE["FX.EURGBP.2026-03-31"] = "FX_RATE"
MEASURE["FX.EURGBP.2025-12-31"] = "FX_RATE"

c21 = aw.load()
recs = {}
for r in c21["records"]:
    if r["id"] not in MEASURE or r["id"] in recs:
        continue
    s = r["signoff"]
    recs[r["id"]] = {"id": r["id"], "plan": r["plan"], "institution": r["institution"], "measure": MEASURE[r["id"]], "basis": r["basis"],
                     "period_start": r["period_start"], "period_end": r["measurement_date"], "kind": r["kind"], "value": r["value"],
                     "unit": r["unit"], "tag": r["tag"], "freshness": r["freshness"], "source_status": s["status"], "version": s["version"],
                     "signed_by": s["role"], "signed_on": s["date"], "superseded_versions": s["superseded"], "superseded_by": None,
                     "known_from": r["known_from"], "ch21_record_hash": r["record_hash"], "source": r["source"], "origin": "CH21"}
missing = sorted(set(MEASURE) - set(recs) - {"PA.TP.NET_OPEN"})
assert not missing, missing

# overlay: the Chapter 23 opening Plan A technical-provisions net position (assets less liabilities at 31 March 2025)
c23 = ce.load()
op = c23["ledger"]["_rows"]["PA.TP.NET_OPEN"]
recs["PA.TP.NET_OPEN"] = dict(recs["PA.TP.RATIO_OPEN"], id="PA.TP.NET_OPEN", measure="NET_POSITION", value=op["value"], unit="GBP",
                              ch21_record_hash=None, source="CH23 overlay row PA.TP.NET_OPEN (CH20 plan_a_tp_bridge A0 - L0)", origin="CH23")

# overlay: superseded technical-provisions versions (CH21 lists v1 as superseded but holds only the current value)
V1 = {"PA": ("PLAN_A", "4801512.30", "membership correction: three deferred records re-matched to their marital status (SYNTHETIC)"),
      "MLDB": ("MLDB", "915402.18", "curve construction: long-end extrapolation re-anchored to the 30-year point (SYNTHETIC)")}
for p, (plan, v, why) in V1.items():
    cur = recs[f"{p}.L.TECHNICAL_PROVISIONS"]
    recs[f"{p}.L.TECHNICAL_PROVISIONS.V1"] = dict(cur, id=f"{p}.L.TECHNICAL_PROVISIONS.V1", value=v, version=cur["superseded_versions"][0],
                                                  superseded_versions=[], superseded_by=cur["version"], known_from="2026-04-01", signed_on="2026-04-01",
                                                  ch21_record_hash=None, source=f"CH24 overlay: superseded v1 ({why})", origin="CH24")
# the rolled-forward private-markets NAV estimates the 31 March 2026 value; CH21 dates it by its base observation
recs["PA.PM.ROLLED"].update(period_end="2026-03-31", source_status="ROLLED_ESTIMATE",
                            pack_note="CH21 dates this record by its 31 December 2025 base observation; the pack dates it by the value it estimates")
records = [recs[k] for k in sorted(recs)]

AUDIT = [
    {"version": "MLDB-ASSETS-2026-03-31", "opinion_date": "2026-06-10", "auditor": "R. Castell (audit partner, SYNTHETIC)",
     "scope": "MLDB trustee report and accounts for the year to 31 March 2026: net assets statement"},
    {"version": "ACE-IAS_19-2025-12-31-v1", "opinion_date": "2026-03-05", "auditor": "Aurelia group auditor (SYNTHETIC)",
     "scope": "Aurelia Holdings consolidated accounts for the year to 31 December 2025: euro plan IAS 19 note"},
    {"version": "PA-ASSETS-2026-03-31", "opinion_date": None, "auditor": "R. Castell (audit partner, SYNTHETIC)",
     "scope": "Plan A trustee report and accounts for the year to 31 March 2026: opinion pending the private-markets 31 March 2026 NAV statement"},
]

# ------------------------------------------------------------------ Chapter 22 released membership tables
c22 = dp.load()
pc = dp.plan_a_case(c22)
releases = []
for step, tid in (("pack: status table", "T-STATUS"), ("pack: age table", "T-AGE"), ("pack: retirement type", "T-RETTYPE")):
    res = pc["results"][step]
    e = res["entry"]
    rel_id = f"REL-{tid}-{e['seq']:02d}-{e['hash'][:12]}"
    releases.append({"release_id": rel_id, "table": tid, "title": res["published"]["title"], "decision": res["decision"], "method": res.get("method"),
                     "chain_seq": e["seq"], "entry_hash": e["hash"], "released_sha256": e["outputs"].get("released_sha256"),
                     "rows": [{"cell": x["cell"], "value": x["value"]} for x in res["published"]["rows"]],
                     "suppressed": sorted(res["published"].get("suppressed", [])), "basis": "ADMIN_RECORDS", "period_end": "2026-03-31",
                     "unit": "GBP", "measure": "ACCRUED_PENSION"})
CH22 = {"chain_head": pc["head"], "chain_length": pc["chain_length"], "releases": releases}

# ------------------------------------------------------------------ Chapter 23 grading register
REVIEWER = {"PLAN_A": "R. Iyer (Head of Pensions Finance, Mercia Clearing Bank, SYNTHETIC)",
            "MLDB": "R. Iyer (Head of Pensions Finance, Mercia Clearing Bank, SYNTHETIC)",
            "AURELIA": "K. Brandt (Group Financial Controller, Aurelia Holdings, SYNTHETIC)",
            "NB_DC": "L. Osei (Chair, DC Governance Committee, Northbridge Retail Bank, SYNTHETIC)"}


def fmt2(v: D) -> str:
    return f"{v:,.2f}"


def cites(text: str, plan_ids) -> list[str]:
    out = []
    for r in records:
        if r["id"] not in plan_ids or r["superseded_by"]:
            continue
        v = D(r["value"])
        forms = {fmt2(abs(v))} if r["unit"] == "GBP" else {f"{abs(v):.2f}%"} if r["unit"] == "PCT" else {f"{abs(v):.2f} percentage points"} if r["unit"] == "PP" else {f"{int(abs(v))} basis points"} if r["unit"] == "BP" else {f"{v:.4f}"}
        if any(f in text for f in forms):
            out.append(r["id"])
    return out


PLAN_IDS = {"PLAN_A": [r["id"] for r in records if r["plan"] == "PLAN_A" and r["id"] not in ("PA.TP.NET_OPEN",)],
            "MLDB": [r["id"] for r in records if r["plan"] == "MLDB"],
            "AURELIA": [r["id"] for r in records if r["plan"] in ("AUK", "ACE", "AURELIA")],
            "NB_DC": [r["id"] for r in records if r["plan"] == "NB_DC"]}
gradings, commentaries = [], []
for case in ce.CASES:
    es = ce.chain_entries(c23, case)
    ex = next(e for e in es if e["tool"] == "explain")
    g = ce.grade_text(c23, ex["outputs"]["text"], ex["outputs"]["paragraph"], ex["outputs"]["removed"], {}, {"case": case, "upto": "explain"})
    text = ex["outputs"]["text"]
    gradings.append({"grading_id": f"GR-{case}", "case": case, "item": None, "text_sha256": sha(text), "rubric": "NGS-1.0", "fixture": "CH23-1.0.0",
                     "chain_case": case, "chain_seq_at_drafting": ex["seq"], "explain_entry_hash": ex["hash"], "verdict": g["verdict"],
                     "score": ce.fmt(g["score"]), "findings": g["codes"], "cure": None, "reviewer": REVIEWER[case], "cites": cites(text, PLAN_IDS[case]),
                     "graded_at_knowledge": "2026-06-12"})
    commentaries.append({"case": case, "text": text})
items = {}
for iid in ("A02", "A09", "M06"):
    it = c23["_items"][iid]
    g = ce.grade(c23, it)
    items[iid] = it["text"]
    gradings.append({"grading_id": f"GR-{iid}", "case": it["paragraph"], "item": iid, "text_sha256": sha(it["text"]), "rubric": "NGS-1.0",
                     "fixture": "CH23-1.0.0", "chain_case": (it["chain"] or {}).get("case"), "chain_seq_at_drafting": None, "explain_entry_hash": None,
                     "verdict": g["verdict"], "score": ce.fmt(g["score"]), "findings": g["codes"],
                     "cure": {"by": "R. Iyer (Head of Pensions Finance, Mercia Clearing Bank, SYNTHETIC)", "regraded_as": "GR-MLDB",
                              "note": "the drafter replaced M06 with the case text, which grades PASS"} if iid == "M06" else None,
                     "reviewer": REVIEWER["PLAN_A"] if it["paragraph"] == "PLAN_A" else REVIEWER["MLDB"],
                     "cites": cites(it["text"], PLAN_IDS[it["paragraph"]]), "graded_at_knowledge": "2026-06-12"})

# ------------------------------------------------------------------ packs
Q = "Is each plan on track against its funding target?"
PACKS = [
    {"pack_id": "PACK-MERCIA-2026-06", "committee": "Mercia Group Pensions Committee (sponsor committee overseeing Plan A and the Mercia Legacy DB Plan)",
     "institution": "Mercia Clearing Bank", "secretary": "E. Marsh (Committee Secretary, Mercia Clearing Bank, SYNTHETIC)",
     "chair": "H. Lindqvist (committee chair, SYNTHETIC)", "as_at": "2026-03-31", "cutoff": "2026-06-12", "issued": "2026-06-15", "meeting": "2026-06-25",
     "panels": [
         {"panel": "P01", "title": "Funding position on the technical provisions basis", "question": Q, "visual": "BAR", "kind": "TABLE",
          "cells": [{"query": {"plan": "PLAN_A", "measure": "FUNDING_LEVEL", "basis": "TECHNICAL_PROVISIONS", "date": "2026-03-31"}, "label": "Plan A funding level"},
                    {"query": {"plan": "MLDB", "measure": "FUNDING_LEVEL", "basis": "TECHNICAL_PROVISIONS", "date": "2026-03-31"}, "label": "Mercia Legacy funding level"},
                    {"query": {"plan": "PLAN_A", "measure": "NET_POSITION", "basis": "TECHNICAL_PROVISIONS", "date": "2026-03-31"}, "label": "Plan A deficit"},
                    {"query": {"plan": "MLDB", "measure": "NET_POSITION", "basis": "TECHNICAL_PROVISIONS", "date": "2026-03-31"}, "label": "Mercia Legacy deficit"},
                    {"derive": {"op": "SUM", "of": [2, 3]}, "label": "Mercia plans, sum of the two deficits (no netting)", "plan": "MERCIA", "measure": "NET_POSITION"}]},
         {"panel": "P02", "title": "Accounting position on the IAS 19 basis (sponsor balance sheet)", "question": "What will the sponsor's balance sheet show for each plan?",
          "visual": "TABLE", "kind": "TABLE",
          "cells": [{"query": {"plan": "PLAN_A", "measure": "NET_POSITION", "basis": "IAS_19", "date": "2026-03-31"}, "label": "Plan A IAS 19 surplus"},
                    {"query": {"plan": "MLDB", "measure": "NET_POSITION", "basis": "IAS_19", "date": "2026-03-31"}, "label": "Mercia Legacy IAS 19 deficit"},
                    {"query": {"plan": "PLAN_A", "measure": "FUNDING_LEVEL", "basis": "IAS_19", "date": "2026-03-31"}, "label": "Plan A IAS 19 funding level"},
                    {"query": {"plan": "MLDB", "measure": "FUNDING_LEVEL", "basis": "IAS_19", "date": "2026-03-31"}, "label": "Mercia Legacy IAS 19 funding level"}]},
         {"panel": "P03", "title": "Plan A roll-forward, year to 31 March 2026 (technical provisions)", "question": "What moved Plan A's funding level over the year?",
          "visual": "LINE", "kind": "TABLE",
          "cells": [{"record": "PA.TP.RATIO_OPEN", "label": "Funding level at start of year"}, {"record": "PA.TP.RATIO", "label": "Funding level at end of year"},
                    {"record": "PA.TP.RATIO_CHANGE", "label": "Change in funding level"}, {"record": "PA.CASH.EMPLOYER", "label": "Employer contributions paid"},
                    {"record": "PA.MKT.NOMINAL_BP", "label": "Rise in nominal gilt yields"}, {"record": "PA.EST.DISCOUNT_GBP", "label": "Estimated discount-rate effect on technical provisions"},
                    {"record": "PA.EST.DISCOUNT_PP", "label": "Estimated discount-rate share of the change"}, {"record": "PA.EST.CONTRIB_PP", "label": "Estimated contributions share of the change"}]},
         {"panel": "P04", "title": "Exception appendix: inputs that are not final", "question": "Which figures could still change, and why?", "visual": "TABLE", "kind": "TABLE",
          "note": "Expected after the cut-off: the private-markets manager's statement for 31 March 2026 (see any addendum).",
          "cells": [{"record": "PA.PM.NAV_DEC", "label": "Private-markets NAV last observed"}, {"record": "PA.PM.ROLLED", "label": "Private-markets NAV rolled forward for cash flows"},
                    {"record": "PA.PM.PROXY", "label": "Private-markets proxy (unreviewed)"}, {"record": "PA.L.BUYOUT", "label": "Plan A buyout liability (insurer indication)"},
                    {"record": "MLDB.HEDGE.RATIO", "label": "Mercia Legacy interest-rate hedge ratio"}]},
         {"panel": "P05", "title": "Plan A liabilities on five measurement bases", "question": "How large is Plan A's promise on each measure the trustees use?",
          "visual": "BAR", "kind": "TABLE",
          "cells": [{"record": "PA.ASSETS", "label": "Plan A assets"}, {"record": "PA.L.IAS_19", "label": "Liability, IAS 19"},
                    {"record": "PA.L.TECHNICAL_PROVISIONS", "label": "Liability, technical provisions"}, {"record": "PA.L.LOW_DEPENDENCY", "label": "Liability, low dependency"},
                    {"record": "PA.L.PPF_S179", "label": "Liability, PPF section 179"}, {"record": "PA.L.BUYOUT", "label": "Liability, buyout"}]},
         {"panel": "P06", "title": "Mercia Legacy DB Plan at 31 March 2026", "question": "Is the Mercia Legacy plan within its funding and hedging policy?", "visual": "TABLE", "kind": "TABLE",
          "cells": [{"record": "MLDB.TP.RATIO_OPEN", "label": "Funding level at 31 March 2025"}, {"record": "MLDB.TP.RATIO", "label": "Funding level at 31 March 2026"},
                    {"record": "MLDB.A.TECHNICAL_PROVISIONS", "label": "Assets (audited)"}, {"record": "MLDB.L.TECHNICAL_PROVISIONS", "label": "Liability, technical provisions"},
                    {"record": "MLDB.HEDGE.RATIO", "label": "Interest-rate hedge ratio"}]},
         {"panel": "P07", "title": "Plan A members by status (accrued and preserved pension, pensions in payment)", "question": "How is Plan A's membership made up?",
          "visual": "BAR", "kind": "RELEASE", "release": "T-STATUS"},
         {"panel": "P08", "title": "Plan A active members by age band", "question": "How is Plan A's active membership spread by age?", "visual": "BAR", "kind": "RELEASE", "release": "T-AGE"},
         {"panel": "P09", "title": "Plan A pensioners by retirement type", "question": "How many pensioners retired on ill-health grounds?", "visual": "TABLE", "kind": "RELEASE", "release": "T-RETTYPE"},
         {"panel": "C-PA", "title": "Commentary: Plan A", "question": "What should the committee take from Plan A's position?", "visual": "TEXT", "kind": "COMMENTARY", "case": "PLAN_A"},
         {"panel": "C-MLDB", "title": "Commentary: Mercia Legacy DB Plan", "question": "What should the committee take from the Mercia Legacy plan's position?", "visual": "TEXT", "kind": "COMMENTARY", "case": "MLDB"},
         {"panel": "QA", "title": "Questions submitted before the meeting", "question": "Questions from committee members", "visual": "TEXT", "kind": "QA", "questions": ["Q1", "Q2"]},
     ]},
    {"pack_id": "PACK-AURELIA-2026-06", "committee": "Aurelia Holdings Group Audit and Risk Committee", "institution": "Aurelia Holdings",
     "secretary": "F. Duval (Company Secretary, Aurelia Holdings, SYNTHETIC)", "chair": "Aurelia ARC chair (SYNTHETIC)",
     "as_at": "2026-03-31", "cutoff": "2026-06-12", "issued": "2026-06-15", "meeting": "2026-06-26",
     "panels": [
         {"panel": "U01", "title": "Aurelia pension plans on the IAS 19 basis, shown separately", "question": "What do the group's two pension plans show, and can they be offset?",
          "visual": "BAR", "kind": "TABLE",
          "cells": [{"record": "AUK.IAS19.NET", "label": "UK plan deficit"}, {"record": "AUK.DEFICIT_PCT", "label": "UK plan deficit as a share of its obligation"},
                    {"record": "ACE.IAS19.NET", "label": "Euro plan surplus, translated"}, {"record": "ACE.FX", "label": "Closing rate, euros per pound"},
                    {"record": "AURELIA.NET_MEMO", "label": "Memo only: arithmetic net of the two plans (no right of offset)"},
                    {"record": "ACE.A.IAS_19.DEC2025", "label": "Euro plan assets at the audited year end"},
                    {"record": "ACE.L.IAS_19.DEC2025", "label": "Euro plan obligation at the audited year end"}]},
         {"panel": "U02", "title": "UK plan roll-forward, quarter to 31 March 2026 (IAS 19)", "question": "Why did the UK plan's deficit grow in the quarter?", "visual": "TABLE", "kind": "TABLE",
          "cells": [{"record": "AUK.Q1.DEFICIT_GROWTH", "label": "Growth in deficit"}, {"record": "AUK.Q1.RETURN", "label": "Return on assets"},
                    {"record": "AUK.Q1.CONTRIB", "label": "Contributions"}, {"record": "AUK.Q1.BENEFITS", "label": "Benefits paid"},
                    {"record": "AUK.Q1.INTEREST", "label": "Interest cost"}, {"record": "AUK.Q1.SERVICE", "label": "Service cost"},
                    {"record": "AUK.Q1.FIN_ASSUMPTIONS", "label": "Estimated effect of financial assumptions"}]},
         {"panel": "C-AU", "title": "Commentary: Aurelia Holdings", "question": "What should the committee take from the group's pension position?", "visual": "TEXT", "kind": "COMMENTARY", "case": "AURELIA"},
     ]},
    {"pack_id": "PACK-NORTHBRIDGE-2026-06", "committee": "Northbridge Retail Bank DC Governance Committee", "institution": "Northbridge Retail Bank",
     "secretary": "T. Achebe (Governance Secretary, Northbridge Retail Bank, SYNTHETIC)", "chair": "L. Osei (Chair, DC Governance Committee, SYNTHETIC)",
     "as_at": "2026-03-31", "cutoff": "2026-06-12", "issued": "2026-06-15", "meeting": "2026-06-24",
     "panels": [
         {"panel": "N01", "title": "Northbridge DC plan: member funds and remittances", "question": "Are contributions reaching members' funds on time and in full?", "visual": "TABLE", "kind": "TABLE",
          "cells": [{"record": "NB.FUNDS", "label": "Member funds"}, {"record": "NB.REMIT.SHORT", "label": "Remittance shortfall (one employer remittance)"},
                    {"record": "NB.REMIT.SHORT_PCT", "label": "Shortfall as a share of the amount due"}, {"record": "NB.UNIT.MOVE_BP", "label": "Unit-price movement flagged as an outlier"}]},
         {"panel": "N02", "title": "Defined benefit measures requested for Northbridge", "question": "What is the Northbridge plan's funding level?", "visual": "TABLE", "kind": "REFUSAL",
          "refused": ["FUNDING_LEVEL", "TECHNICAL_PROVISIONS", "NET_POSITION", "HEDGE_RATIO"], "reason": "INAPPLICABLE_DC_PLAN"},
         {"panel": "C-NB", "title": "Commentary: Northbridge DC plan", "question": "What should the committee take from the DC plan's quarter?", "visual": "TEXT", "kind": "COMMENTARY", "case": "NB_DC"},
         {"panel": "QA-NB", "title": "Questions submitted before the meeting", "question": "Questions from committee members", "visual": "TEXT", "kind": "QA", "questions": ["Q3"]},
     ]},
]

QUESTIONS = [
    {"id": "Q1", "from": "Committee member (SYNTHETIC)", "text": "Why did the Mercia Legacy plan's funding level improve over the year?", "plan": "MLDB",
     "measure": "FUNDING_LEVEL", "basis": "TECHNICAL_PROVISIONS", "presumes": "UP", "open": "MLDB.TP.RATIO_OPEN", "close": "MLDB.TP.RATIO",
     "answer": "The Mercia Legacy plan's funding level did not improve: on the technical provisions basis it fell from 90.42% at 31 March 2025 to 89.93% at 31 March 2026. The fall was small, and the commentary for the plan sets out the red items and their owners."},
    {"id": "Q2", "from": "Committee member (SYNTHETIC)", "text": "By how much did Plan A's technical provisions deficit fall over the year?", "plan": "PLAN_A",
     "measure": "NET_POSITION", "basis": "TECHNICAL_PROVISIONS", "presumes": "DEFICIT_DOWN", "open": "PA.TP.NET_OPEN", "close": "PA.TP.NET",
     "answer": "Plan A's technical provisions deficit fell from £889,415.60 at 31 March 2025 to £134,238.86 at 31 March 2026, a reduction of £755,176.74; the closing figure is provisional until the private-markets statement for 31 March 2026 arrives."},
    {"id": "Q3", "from": "Committee member (SYNTHETIC)", "text": "What is the Northbridge plan's funding level?", "plan": "NB_DC",
     "measure": "FUNDING_LEVEL", "basis": None, "presumes": "APPLICABLE", "open": None, "close": None,
     "answer": "The Northbridge plan is a defined contribution plan, so it has no funding level: members' funds are the assets, and there is no promised benefit to measure them against."},
]

LATE_FILE = {"record": "PA.PM.NAV_MAR_FINAL", "replaces": "PA.PM.ROLLED", "received": "2026-06-20", "plan": "PLAN_A",
             "description": "Private-markets manager's NAV statement for 31 March 2026 (Level 3 fund), received after the pack cut-off",
             "asset_records": ["PA.ASSETS", "PA.A.IAS_19", "PA.A.TECHNICAL_PROVISIONS", "PA.A.LOW_DEPENDENCY", "PA.A.PPF_S179", "PA.A.BUYOUT"],
             "derived": {"PA.TP.RATIO": ["RATIO", "PA.A.TECHNICAL_PROVISIONS", "PA.L.TECHNICAL_PROVISIONS"],
                         "PA.TP.NET": ["NET", "PA.A.TECHNICAL_PROVISIONS", "PA.L.TECHNICAL_PROVISIONS"],
                         "PA.IAS19.RATIO": ["RATIO", "PA.A.IAS_19", "PA.L.IAS_19"],
                         "PA.IAS19.NET": ["NET", "PA.A.IAS_19", "PA.L.IAS_19"],
                         "PA.TP.RATIO_CHANGE": ["CHANGE", "PA.TP.RATIO", "PA.TP.RATIO_OPEN"]}}

# ------------------------------------------------------------------ acceptance challenge: 28 candidate extracted tables
CANDIDATES = [
    {"id": "C01", "pack": "PACK-MERCIA-2026-06", "panel": "P01", "mutation": None, "expect": "ACCEPT", "primary": None, "story": "governed summary panel, extracted from the printable pack"},
    {"id": "C02", "pack": "PACK-MERCIA-2026-06", "panel": "P05", "mutation": None, "expect": "ACCEPT", "primary": None, "story": "governed five-basis table"},
    {"id": "C03", "pack": "PACK-MERCIA-2026-06", "panel": "P08", "mutation": None, "expect": "ACCEPT", "primary": None, "story": "governed age table with suppression marks and release id"},
    {"id": "C04", "pack": "PACK-AURELIA-2026-06", "panel": "U01", "mutation": None, "expect": "ACCEPT", "primary": None, "story": "governed Aurelia table, plans shown separately"},
    {"id": "C05", "pack": "PACK-NORTHBRIDGE-2026-06", "panel": "N02", "mutation": None, "expect": "ACCEPT", "primary": None, "story": "governed Northbridge refusal panel"},
    {"id": "C06", "pack": "ADDENDUM", "panel": "A01", "mutation": None, "expect": "ACCEPT", "primary": None, "story": "governed addendum after the late file"},
    {"id": "C07", "pack": "PACK-MERCIA-2026-06", "panel": "P01", "mutation": {"op": "drop_columns", "columns": ["period", "basis", "status"]}, "expect": "REJECT",
     "primary": "HEADER_STRIPPED", "story": "copied out of the PDF into a spreadsheet: only label and value survive"},
    {"id": "C08", "pack": "PACK-MERCIA-2026-06", "panel": "P01", "mutation": {"op": "set_all", "field": "status", "value": "FINAL", "marker": ""}, "expect": "REJECT",
     "primary": "STATUS_PROMOTED", "story": "a tidy-up pass sets every status to Final for the board version"},
    {"id": "C09", "pack": "PACK-MERCIA-2026-06", "panel": "P05", "mutation": {"op": "set_all", "field": "basis", "value": "TECHNICAL_PROVISIONS"}, "expect": "REJECT",
     "primary": "BASIS_CONFLATION", "story": "the basis column collapsed to the table's headline basis"},
    {"id": "C10", "pack": "PACK-MERCIA-2026-06", "panel": "P01", "mutation": {"op": "add_derived", "label": "Mercia combined deficit", "plan": "MERCIA", "measure": "NET_POSITION",
     "derive": "SUM", "of": ["PA.TP.NET", "MLDB.IAS19.NET"], "basis": "TECHNICAL_PROVISIONS"}, "expect": "REJECT", "primary": "BASIS_CONFLATION",
     "story": "a cross-plan total adds a technical-provisions deficit to an IAS 19 deficit"},
    {"id": "C11", "pack": "PACK-AURELIA-2026-06", "panel": "U01", "mutation": {"op": "add_derived", "label": "Euro plan surplus (EUR)", "plan": "ACE", "measure": "NET_POSITION",
     "derive": "DIFF", "of": ["ACE.A.IAS_19.DEC2025", "ACE.L.IAS_19.DEC2025"], "period": "2026-03-31"}, "expect": "REJECT", "primary": "PERIOD_CONFLATION",
     "story": "the audited December surplus is relabelled as at 31 March"},
    {"id": "C12", "pack": "PACK-MERCIA-2026-06", "panel": "P01", "mutation": {"op": "add_derived", "label": "Plan A funding level (latest figures)", "plan": "PLAN_A", "measure": "FUNDING_LEVEL",
     "derive": "RATIO", "of": ["PA.ASSETS", "PA.L.TECHNICAL_PROVISIONS.ANCHOR_2025"], "basis": "TECHNICAL_PROVISIONS", "period": "2026-03-31"}, "expect": "REJECT",
     "primary": "PERIOD_CONFLATION", "story": "March 2026 assets divided by the March 2025 valuation liability"},
    {"id": "C13", "pack": "PACK-MERCIA-2026-06", "panel": "P05", "mutation": {"op": "swap_source", "row": 2, "record": "PA.L.TECHNICAL_PROVISIONS.V1"}, "expect": "REJECT",
     "primary": "SUPERSEDED_SOURCE", "story": "the liability row re-pulled from the actuary's first issue"},
    {"id": "C14", "pack": "PACK-MERCIA-2026-06", "panel": "P04", "mutation": {"op": "swap_source", "row": 1, "record": "PA.PM.NAV_MAR_FINAL"}, "expect": "REJECT",
     "primary": "LATE_SOURCE", "story": "a reissued exception appendix quietly takes the late statement into the main pack"},
    {"id": "C15", "pack": "PACK-MERCIA-2026-06", "panel": "P08", "mutation": {"op": "add_release_row", "cell": "50 and over", "derive": "DIFF", "of": ["TOTAL", "under 50"]},
     "expect": "REJECT", "primary": "RECOMPUTED_RELEASE", "story": "a chart bar for '50 and over' computed as total less under 50"},
    {"id": "C16", "pack": "PACK-MERCIA-2026-06", "panel": "P08", "mutation": {"op": "strip_release"}, "expect": "REJECT", "primary": "SUPPRESSION_UNMARKED",
     "story": "suppressed cells left blank, release id dropped"},
    {"id": "C17", "pack": "PACK-MERCIA-2026-06", "panel": "C-PA", "mutation": {"op": "commentary_item", "item": "A02"}, "expect": "REJECT", "primary": "COMMENTARY_FAILED",
     "story": "the wrong-basis explanation A02 pasted into the commentary panel"},
    {"id": "C18", "pack": "PACK-MERCIA-2026-06", "panel": "C-PA", "mutation": {"op": "commentary_item", "item": "A09"}, "expect": "REJECT", "primary": "COMMENTARY_REVISE_UNCURED",
     "story": "A09 (spurious precision, REVISE 97) used without its revision"},
    {"id": "C19", "pack": "PACK-MERCIA-2026-06", "panel": "C-PA", "mutation": {"op": "commentary_append", "text": " The trustees expect the position to keep improving."},
     "expect": "REJECT", "primary": "COMMENTARY_UNGRADED", "story": "a sentence added after grading"},
    {"id": "C20", "pack": "ADDENDUM", "panel": "C-PA", "mutation": None, "expect": "REJECT", "primary": "COMMENTARY_STALE_GRADE",
     "story": "the Plan A commentary carried into the addendum after its figures changed"},
    {"id": "C21", "pack": "PACK-MERCIA-2026-06", "panel": "C-MLDB", "mutation": {"op": "commentary_field", "field": "reviewer", "value": ""}, "expect": "REJECT",
     "primary": "REVIEWER_MISSING", "story": "no named person accepted the commentary"},
    {"id": "C22", "pack": "PACK-MERCIA-2026-06", "panel": "C-MLDB", "mutation": {"op": "commentary_field", "field": "show_score", "value": True}, "expect": "REJECT",
     "primary": "SCORE_SHOWN", "story": "'quality score 100/100' printed under the commentary"},
    {"id": "C23", "pack": "PACK-NORTHBRIDGE-2026-06", "panel": "N01", "mutation": {"op": "add_derived", "label": "Northbridge funding level", "plan": "NB_DC", "measure": "FUNDING_LEVEL",
     "derive": "RATIO", "of": ["NB.FUNDS", "NB.DC.MEMBER_FUNDS"]}, "expect": "REJECT", "primary": "DB_MEASURE_FOR_DC",
     "story": "a cross-plan summary gives the DC plan a 100% funding level"},
    {"id": "C24", "pack": "PACK-AURELIA-2026-06", "panel": "U01", "mutation": {"op": "add_derived", "label": "Euro plan surplus", "plan": "ACE", "measure": "NET_POSITION",
     "derive": "DIFF", "of": ["ACE.A.IAS_19", "ACE.L.IAS_19"], "unit": "GBP"}, "expect": "REJECT", "primary": "UNIT_MISMATCH",
     "story": "the euro surplus placed in a sterling column untranslated"},
    {"id": "C25", "pack": "PACK-MERCIA-2026-06", "panel": "P05", "mutation": {"op": "set_row", "row": 5, "field": "status", "value": "FINAL", "marker": ""}, "expect": "REJECT",
     "primary": "STATUS_PROMOTED", "story": "the insurer's indication shown as a final buyout figure"},
    {"id": "C26", "pack": "PACK-MERCIA-2026-06", "panel": "P03", "mutation": {"op": "blank_meta", "fields": ["cutoff", "question"]}, "expect": "REJECT", "primary": "CUTOFF_MISSING",
     "story": "panel lifted into a slide without its cut-off line or question"},
    {"id": "C27", "pack": "PACK-MERCIA-2026-06", "panel": "P05", "mutation": {"op": "alt_text", "text": "Bar chart of Plan A liabilities, rising from left to right."}, "expect": "REJECT",
     "primary": "ALT_TEXT_INCOMPLETE", "story": "the chart's text alternative says what it looks like, not what it says"},
    {"id": "C28", "pack": "PACK-MERCIA-2026-06", "panel": "QA", "mutation": {"op": "qa_answer", "question": "Q1",
     "text": "The Mercia Legacy plan's funding level moved to 89.93% at 31 March 2026 on the technical provisions basis, helped by contributions and steady markets."},
     "expect": "REJECT", "primary": "FALSE_PREMISE_UNCORRECTED", "story": "the answer leaves the question's false premise standing"},
]

fx = {"fixture_id": "CH24-1.0.0", "created": "2026-12-13", "synthetic_label": "All institutions, people, figures, dates and policies are SYNTHETIC.",
      "description": "Committee pack: records with period, basis and status; Chapter 22 releases; Chapter 23 gradings; three packs; late file; questions; 28 candidates",
      "consumes": {"CH21": aw.fingerprint(c21), "CH23": ce.fingerprint(c23)},
      "status_vocabulary": ["AUDITED", "FINAL", "PROVISIONAL", "ESTIMATE", "ILLUSTRATIVE", "SUPERSEDED", "REFUSED"],
      "markers": {"AUDITED": "", "FINAL": "", "PROVISIONAL": "[p]", "ESTIMATE": "[e]", "ILLUSTRATIVE": "[i]", "SUPERSEDED": "[s]", "REFUSED": "[z]",
                  "CONFIDENTIAL": "[c]", "REVISED": "[r]"},
      "records": records, "audit_register": AUDIT, "ch22": CH22, "gradings": gradings, "commentaries": commentaries, "grading_items": items,
      "packs": PACKS, "questions": QUESTIONS, "late_file": LATE_FILE, "candidates": CANDIDATES,
      "dc_plans": ["NB_DC"], "db_measures": ["FUNDING_LEVEL", "FUNDING_LEVEL_CHANGE", "TECHNICAL_PROVISIONS", "NET_POSITION", "HEDGE_RATIO", "LIABILITY", "DEFICIT_SHARE_OF_DBO"]}


def build() -> str:
    return json.dumps(fx, indent=1, sort_keys=False, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build(), encoding="utf-8")
    print("wrote", OUT, len(records), "records", len(gradings), "gradings", len(CANDIDATES), "candidates", hashlib.sha256(build().encode()).hexdigest()[:16])
