#!/usr/bin/env python3
"""Build code/ch30_capstone_funding/fixture_ch30.json (CH30-1.0.0), SYNTHETIC.

Consumes, live: the Chapter 29 reviewer workpaper (anchor, basis, strategy, scenarios, recommendation; engine fingerprint),
the Chapter 27 measure table (Plan A IAS 19 / s179 / buy-out at 31 Mar 2026; Aurelia AUK and ACE; group IFRS view),
the Chapter 28 reported and governed closes at 30 Sep 2026, and the Chapter 26 Northbridge DC pot. Everything else is a
teaching value. Deterministic. Run: python3 planning/_make_fixture_ch30.py
"""
import hashlib
import json
import sys
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch29_independent_challenge import independent_challenge as ic  # noqa: E402
from ch27_jurisdictions import jurisdictions as jz  # noqa: E402
from ch26_small_plan import small_plan as sp  # noqa: E402

OUT = ROOT / "code" / "ch30_capstone_funding" / "fixture_ch30.json"


def q2(x):
    return str(D(x).quantize(D("0.01"), rounding=ROUND_HALF_UP))


def sha16(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]


c29 = ic.load()
c27 = jz.load()
mt = {r["id"]: r for r in jz.measure_table(c27)}
ifrs = jz.ifrs_sponsor_view(c27)
nb = sp.northbridge(sp.load())
rec29 = ic.recommendation(c29)

A0 = D(c29["anchor"]["assets"])
L0 = D(c29["anchor"]["liabilities"])
tp31 = mt["PA.UK.TP"]["liability"]
scale = L0 / tp31                      # declared roll-forward rule for the other bases (teaching convention)

fx = {
    "fixture_id": "CH30-1.0.0",
    "created": "2026-12-13",
    "description": ("SYNTHETIC capstone funding review for Chapter 30: Plan A's 2026 valuation basis is approved and flows through a "
                    "measure ledger with declared dependencies; three audience packs (treasury, trustees, finance) are drawn from one ledger; "
                    "the trail runs from the first published proxy to the approved-basis figure; an examiner changes one assumption. "
                    "Also carries Applied Examination 6 (Aurelia AUK capstone) in block exam6."),
    "synthetic_label": "SYNTHETIC (teaching values; no plan, sponsor, member, regulator, adviser, insurer, index, rate or market figure is reproduced)",
    "not_advice": "Nothing in this fixture or the lab is legal, actuarial, audit, investment, tax or accounting advice; statutory and standards references identify where a requirement is found, not how it applies to any real plan.",
    "consumes": {
        "CH29-1.0.0": {"path": "code/ch29_independent_challenge/fixture_ch29.json", "sha16": sha16(ROOT / "code/ch29_independent_challenge/fixture_ch29.json"),
                       "engine_fingerprint": ic.fingerprint(c29), "anchor_assets": str(A0), "anchor_liabilities": str(L0),
                       "central_deficit": q2(rec29["central_deficit"]),
                       "conditional_schedule_6y": {k: q2(v) for k, v in rec29["conditional_schedule_6y"].items()}},
        "CH27-1.0.0": {"path": "code/ch27_jurisdictions/fixture_ch27.json", "engine_fingerprint": jz.fingerprint(c27),
                       "PA.UK.TP_31Mar": q2(tp31), "PA.UK.IAS19_31Mar": q2(mt["PA.UK.IAS19"]["liability"]),
                       "PA.UK.S179_31Mar": q2(mt["PA.UK.S179"]["liability"]), "PA.UK.BUYOUT_31Mar": q2(mt["PA.UK.BUYOUT"]["liability"]),
                       "group_surplus": q2(ifrs["group"]["surplus"]), "group_ratio_pct": str(D(ifrs["group"]["ratio"]).quantize(D("0.0001"))),
                       "shortcut_understatement": q2(ifrs["ace_at_local_year_end_rate_refused"]["understatement_vs_closing_rate"])},
        "CH28-1.0.0": {"reported_close": {"assets": "4919649.93", "liabilities": "4847629.44", "ratio_pct": "101.4857",
                                          "label": "first published 30 Sep 2026 figure (custodian plus receivable; Halden out); withdrawn by addendum ADD-PA-2026Q2-01"},
                       "governed_close": {"assets": str(A0), "liabilities": str(L0), "ratio_pct": c29["anchor"]["ratio_pct"]}},
        "CH26-1.0.0": {"northbridge_pot": q2(nb["pot_value"]["value"]), "price_date": nb["pot_value"]["price_date"], "funding_request": nb["funding_request"]["code"]},
        "CH25-1.0.0": {"mldb": {"as_at": "2026-06-30", "assets": "828600.00", "tp": "917950.00", "ias19": "851300.00"}},
    },
    "roll_forward_rule": {"scale": str(scale.quantize(D("0.000000000001"))),
                          "text": "Plan A IAS 19, s179 and buy-out obligations at 30 Sep 2026 are the 31 Mar 2026 Chapter 27 values scaled by the ratio of the governed technical provisions at 30 Sep 2026 to those at 31 Mar 2026 (Halden in); a declared teaching convention standing in for each adviser's own roll-forward"},
    "dates": {"review_position": "2026-09-30", "valuation_effective": "2026-03-31", "covenant_report": "2027-01-22", "data_certificate": "2027-02-12",
              "basis_determined": "2027-02-19", "employer_agreement": "2027-02-26", "tp_certificate": "2027-03-05", "schedule_certificate": "2027-03-05",
              "independent_review_close": "2027-03-08", "pack_issue": "2027-03-10", "examiner_change": "2027-03-12", "committee": "2027-03-16",
              "recovery_plan_deadline": "2027-06-30", "first_payment": "2027-09-30"},
    "people": {"M. Okonjo": "TRUSTEE_CHAIR_PLAN_A", "A. Okafor": "SCHEME_ACTUARY", "D. Harcourt": "EMPLOYER_FINANCE_DIRECTOR", "R. Iyer": "HEAD_OF_PENSIONS_FINANCE",
               "H. Lindqvist": "COMMITTEE_CHAIR", "C. Halloran": "INDEPENDENT_REVIEWER", "J. Whitfield": "SPONSOR_ACTUARIAL_ADVISER", "P. Mensah": "COMMITTEE_SECRETARY",
               "T. Adeyemi": "GROUP_TREASURER", "W. Ngata": "PENSIONS_RISK_ANALYST"},
    "authority": [
        {"person": "M. Okonjo", "role": "TRUSTEE_CHAIR_PLAN_A", "from": "2022-04-01", "to": None},
        {"person": "A. Okafor", "role": "SCHEME_ACTUARY", "from": "2023-04-01", "to": None},
        {"person": "D. Harcourt", "role": "EMPLOYER_FINANCE_DIRECTOR", "from": "2021-09-01", "to": None},
        {"person": "R. Iyer", "role": "HEAD_OF_PENSIONS_FINANCE", "from": "2020-01-06", "to": None},
        {"person": "H. Lindqvist", "role": "COMMITTEE_CHAIR", "from": "2024-01-01", "to": None},
        {"person": "C. Halloran", "role": "INDEPENDENT_REVIEWER", "from": "2026-11-02", "to": "2027-03-31"},
        {"person": "P. Mensah", "role": "COMMITTEE_SECRETARY", "from": "2025-05-01", "to": None},
        {"person": "T. Adeyemi", "role": "GROUP_TREASURER", "from": "2023-02-01", "to": None}],
    "signoff_rules": {"BASIS_DETERMINED": "TRUSTEE_CHAIR_PLAN_A", "EMPLOYER_AGREEMENT": "EMPLOYER_FINANCE_DIRECTOR", "TP_CERTIFICATE": "SCHEME_ACTUARY",
                      "SCHEDULE_CERTIFICATE": "SCHEME_ACTUARY", "INDEPENDENT_REVIEW_CLOSE": "INDEPENDENT_REVIEWER", "FINANCE_VIEW": "HEAD_OF_PENSIONS_FINANCE",
                      "TREASURY_VIEW": "GROUP_TREASURER", "PACK_ISSUE": "COMMITTEE_CHAIR"},
    "signoff_order": [["BASIS_DETERMINED", "EMPLOYER_AGREEMENT"], ["EMPLOYER_AGREEMENT", "SCHEDULE_CERTIFICATE"], ["BASIS_DETERMINED", "TP_CERTIFICATE"],
                      ["SCHEDULE_CERTIFICATE", "PACK_ISSUE"], ["INDEPENDENT_REVIEW_CLOSE", "PACK_ISSUE"], ["FINANCE_VIEW", "PACK_ISSUE"], ["TREASURY_VIEW", "PACK_ISSUE"]],
    "signoffs": [
        {"item": "BASIS_DETERMINED", "person": "M. Okonjo", "date": "2027-02-19", "note": "trustee board determines method and assumptions on the Scheme Actuary's advice (reg 5); SFP revised (s223)"},
        {"item": "EMPLOYER_AGREEMENT", "person": "D. Harcourt", "date": "2027-02-26", "note": "employer agreement to the matters requiring agreement (s229)"},
        {"item": "TP_CERTIFICATE", "person": "A. Okafor", "date": "2027-03-05", "note": "certificate of the calculation of technical provisions at the effective date (s225)"},
        {"item": "SCHEDULE_CERTIFICATE", "person": "A. Okafor", "date": "2027-03-05", "note": "schedule of contributions certified (s227(5)-(6))"},
        {"item": "INDEPENDENT_REVIEW_CLOSE", "person": "C. Halloran", "date": "2027-03-08", "note": "Chapter 29 conditions V1-V6 confirmed against evidence"},
        {"item": "FINANCE_VIEW", "person": "R. Iyer", "date": "2027-03-09", "note": "finance version reviewed"},
        {"item": "TREASURY_VIEW", "person": "T. Adeyemi", "date": "2027-03-09", "note": "treasury version reviewed"},
        {"item": "PACK_ISSUE", "person": "H. Lindqvist", "date": "2027-03-10", "note": "capstone pack issued to the Funding and Risk Committee"}],
}

# ------------------------------------------------------------------ Plan A ledger inputs
fx["plan_a"] = {
    "id": "PA", "name": "Mercia Staff Plan A", "sponsor": "Mercia Clearing Bank", "currency": "GBP", "as_at": "2026-09-30", "type": "DB",
    "assets": {"value": str(A0), "status": "FINAL", "source": "governed close (Chapter 28 addendum ADD-PA-2026Q2-01)"},
    "tp": {"L0": str(L0), "status": "PRELIMINARY", "duration": c29["basis"]["duration"], "gilt": c29["market"]["gilt_yield"],
           "weights": c29["strategy"]["weights"], "premia": c29["strategy"]["premia_preliminary"], "prudence": c29["basis"]["prudence_fraction"],
           "floor": c29["basis"]["floor_margin"], "longevity_sens": c29["basis"]["longevity_sensitivity_per_year"], "method": "M1", "growth": c29["scenarios"]["BASE"],
           "source": "Scheme Actuary's preliminary 2026 basis rolled forward, Halden 13 in (Chapter 29 anchor)"},
    "ias19": {"L0": q2(D(mt["PA.UK.IAS19"]["liability"]) * scale), "status": "ESTIMATE", "duration": "16", "discount": "0.0550", "longevity_sens": "0.030",
              "source": "sponsor adviser's interim roll-forward at 30 Sep 2026 (roll_forward_rule)"},
    "s179": {"L0": q2(D(mt["PA.UK.S179"]["liability"]) * scale), "status": "ESTIMATE", "source": "s179 estimate rolled forward (roll_forward_rule)"},
    "buyout": {"L0": q2(D(mt["PA.UK.BUYOUT"]["liability"]) * scale), "status": "INDICATIVE", "quote_date": "2026-06-30",
               "source": "insurer indicative pricing at 30 Jun 2026 rolled forward (roll_forward_rule)"},
    "recovery": {"n": 6, "phi": "0", "cap": "60000.00", "first_payment": "2027-09-30"},
    "counts": {"HALDEN_TRANSFERRED": 13, "HALDEN_PENSIONERS": 4, "HALDEN_DEFERRED": 9},
}

# trail: the versions of the review position at 30 Sep 2026
fx["trail"] = [
    {"version": "V0", "label": "PROXY", "date": "2026-10-01", "by": "dashboard", "kind": "REPORTED",
     "text": "first published dashboard figure for 30 Sep 2026; withdrawn by addendum"},
    {"version": "V1", "label": "GOVERNED", "date": "2026-10-23", "by": "R. Iyer", "kind": "ANCHOR", "changes": [],
     "text": "governed close after the Chapter 28 restatement; preliminary basis (M1, growth 3.40%)"},
    {"version": "V2", "label": "DATA_CERTIFIED", "date": "2027-02-12", "by": "administrator", "kind": "CHANGE",
     "changes": [{"key": "COMMON.DATA_PCT", "value": "0.0025"}],
     "text": "administrator certifies the 31 Mar 2026 data and the 13 Halden records; liabilities on every basis +0.25%"},
    {"version": "V3", "label": "BASIS_APPROVED", "date": "2027-02-19", "by": "M. Okonjo", "kind": "CHANGE",
     "changes": [{"key": "TP.GROWTH_PREMIUM", "value": c29["scenarios"]["REVIEWER_CENTRAL"]}, {"key": "TP.METHOD", "value": "M1"},
                 {"key": "TP.BASIS_STATUS", "value": "APPROVED_BASIS"}, {"key": "RECOVERY.PHI", "value": "0"}],
     "text": "trustees determine the method (pass-through, M1) and growth premium 3.075% on the Scheme Actuary's advice; no outperformance credit"},
]
fx["examiner_change"] = {"id": "E1", "date": "2027-03-12", "by": "examiner (APS X2 peer reviewer role)", "status": "SENSITIVITY",
                         "changes": [{"key": "TP.LONGEVITY_YEARS", "value": "0.5"}, {"key": "TP.BASIS_STATUS", "value": "SENSITIVITY"}],
                         "text": "rerun with life expectancy half a year longer on the technical-provisions basis only"}
fx["acceptance_changes"] = [
    {"id": "E1", "text": "TP longevity +0.5 years (technical-provisions basis)", "changes": [{"key": "TP.LONGEVITY_YEARS", "value": "0.5"}]},
    {"id": "E2", "text": "IAS 19 discount rate 25 bp lower (accounting basis)", "changes": [{"key": "IAS19.DISCOUNT", "value": "0.0525"}]},
    {"id": "E3", "text": "further certified data correction +0.10% (common input)", "changes": [{"key": "COMMON.DATA_PCT", "value": "0.0035"}]},
    {"id": "E4", "text": "asset value restated by -10,000.00 (common input)", "changes": [{"key": "COMMON.ASSET_ADJ", "value": "-10000.00"}]},
    {"id": "E5", "text": "trustees allow half the expected outperformance (recovery-plan assumption)", "changes": [{"key": "RECOVERY.PHI", "value": "0.5"}]},
    {"id": "E6", "text": "insurer reprices the buy-out +2% (buy-out basis)", "changes": [{"key": "BUYOUT.PRICING_PCT", "value": "0.02"}]},
    {"id": "E7", "text": "recovery period nine years instead of six (recovery-plan assumption)", "changes": [{"key": "RECOVERY.N", "value": "9"}]},
]

fx["views"] = {
    "TREASURY": {"owner": "T. Adeyemi", "question": "what cash leaves the bank, when, and how sure is it",
                 "cells": ["TREASURY.CASH_12M", "TP.PAYMENT", "TREASURY.SCHEDULE_TOTAL", "TP.DEFICIT", "TP.DISCOUNT_RATE", "ASSETS"],
                 "refuse": ["COUNT.HALDEN_PENSIONERS"]},
    "TRUSTEES": {"owner": "M. Okonjo", "question": "is the plan funded on our basis, what is the recovery plan, what are the risks",
                 "cells": ["COMMITTEE.HEADLINE", "TP.FL", "TP.DEFICIT", "TP.L", "ASSETS", "TP.DISCOUNT_RATE", "TP.PAYMENT", "TREASURY.SCHEDULE_TOTAL",
                           "S179.FL", "BUYOUT.FL", "COUNT.HALDEN_TRANSFERRED", "COUNT.HALDEN_PENSIONERS"]},
    "FINANCE": {"owner": "R. Iyer", "question": "what does the balance sheet show, and what cash does the funding decision commit",
                "cells": ["IAS19.L", "IAS19.SURPLUS", "IAS19.FL", "ASSETS", "TP.PAYMENT", "TREASURY.CASH_12M"]},
}
fx["disclosure"] = {"k": 5, "rule": "a published non-zero member count below k is suppressed (Chapter 22 threshold)"}
fx["commentary"] = {
    "TREASURY": {"draft": [
        {"text": "The bank will pay {TREASURY.CASH_12M} in the twelve months to 30 September 2027 under the certified recovery plan.", "basis": "TP", "figures": ["TREASURY.CASH_12M"]},
        {"text": "Over six years the schedule totals {TREASURY.SCHEDULE_TOTAL}.", "basis": "TP", "figures": ["TREASURY.SCHEDULE_TOTAL"]},
        {"text": "The accounting surplus of {IAS19.SURPLUS} is unaffected.", "basis": "IAS19", "figures": ["IAS19.SURPLUS"]}]},
    "TRUSTEES": {"draft": [
        {"text": "On the technical-provisions basis the plan is {TP.FL} funded, a deficit of {TP.DEFICIT}.", "basis": "TP", "figures": ["TP.FL", "TP.DEFICIT"]},
        {"text": "On the buy-out basis the funding level is {TP.FL}.", "basis": "BUYOUT", "figures": ["TP.FL"]},
        {"text": "The six-year recovery plan requires {TP.PAYMENT} a year.", "basis": "TP", "figures": ["TP.PAYMENT"]}]},
    "FINANCE": {"draft": [
        {"text": "The IAS 19 surplus at 30 September 2026 is {IAS19.SURPLUS}.", "basis": "IAS19", "figures": ["IAS19.SURPLUS"]},
        {"text": "The IAS 19 obligation is {IAS19.L@V1}.", "basis": "IAS19", "figures": ["IAS19.L"]},
        {"text": "The funding decision commits {TREASURY.CASH_12M} of cash in the next twelve months.", "basis": "TP", "figures": ["TREASURY.CASH_12M"]}]},
}

fx["exceptions"] = [
    {"id": "X01", "title": "Halden census: 14 rows loaded v 13 transferred", "severity": "HIGH", "status": "CLOSED", "owner": "administrator", "closed": "2027-02-12", "cells": ["TP.L"], "source": "Ch 29 DATA component; certificate"},
    {"id": "X02", "title": "IAS 19 asset ceiling (IFRIC 14) not assessed for the surplus", "severity": "MEDIUM", "status": "OPEN", "owner": "R. Iyer", "due": "2027-04-30", "cells": ["IAS19.SURPLUS"], "source": "Ch 16 presentation", "disclose": True},
    {"id": "X03", "title": "Buy-out pricing dated 30 Jun 2026 (over three months old)", "severity": "LOW", "status": "OPEN", "owner": "M. Okonjo", "due": "2027-06-30", "cells": ["BUYOUT.FL"], "source": "insurer quote", "disclose": True},
    {"id": "X04", "title": "MLDB commentary period inconsistency (90.42% dated 31 Mar 2025)", "severity": "MEDIUM", "status": "OUT_OF_SCOPE", "owner": "MLDB secretary", "cells": [], "source": "Ch 24 hand-off"},
    {"id": "X05", "title": "Aurelia AUK and ACE at two measurement dates", "severity": "MEDIUM", "status": "REFUSED_IN_PACK", "owner": "group finance", "cells": [], "source": "Ch 16, Ch 27"},
    {"id": "X06", "title": "Northbridge DC funding-level request", "severity": "LOW", "status": "REFUSED_IN_PACK", "owner": "Northbridge pensions", "cells": [], "source": "Ch 26, Ch 27"},
    {"id": "X07", "title": "In-specie transfer residual from the Ch 28 incident", "severity": "HIGH", "status": "CLOSED", "owner": "custodian", "closed": "2026-10-23", "cells": ["ASSETS"], "source": "Ch 28"},
    {"id": "X08", "title": "NGS-1.1 period dimension not implemented in the commentary grader", "severity": "MEDIUM", "status": "OPEN", "owner": "D. Varga", "due": "2027-05-31", "cells": [], "source": "Ch 25 limitation", "disclose": True},
    {"id": "X09", "title": "Covenant assessment and affordability (Ch 29 V5)", "severity": "HIGH", "status": "CLOSED", "owner": "covenant adviser", "closed": "2027-02-26", "cells": ["TP.PAYMENT"], "source": "Ch 29"},
    {"id": "X10", "title": "Outperformance allowance decision (Ch 29 V6)", "severity": "HIGH", "status": "CLOSED", "owner": "M. Okonjo", "closed": "2027-02-19", "cells": ["TP.PAYMENT"], "source": "Ch 29"},
    {"id": "X11", "title": "s179 figure is an estimate, not a s179 valuation", "severity": "LOW", "status": "OPEN", "owner": "A. Okafor", "due": "2027-06-30", "cells": ["S179.FL"], "source": "Ch 10", "disclose": True},
    {"id": "X12", "title": "Statement of strategy (s221B) not yet prepared for the 2026 valuation", "severity": "MEDIUM", "status": "OPEN", "owner": "M. Okonjo", "due": "2027-06-30", "cells": [], "source": "FIS regs 2024 reg 13", "disclose": True},
]
fx["other_plans"] = {
    "MLDB": {"name": "Mercia Legacy DB Plan", "type": "DB", "as_at": "2026-06-30", "assets": "828600.00", "tp": "917950.00", "tp_status": "ESTIMATE", "ias19": "851300.00",
             "note": "own trustees, own basis, own valuation; Plan A's approved premium does not transfer"},
    "AURELIA": {"AUK": {"as_at": "2026-03-31", "currency": "GBP", "assets": "39200000.00", "ias19": "41350000.00"},
                "ACE": {"as_at": "2025-12-31", "currency": "EUR", "assets": "72295600.00", "ias19": "68900000.00", "iorp": "66520000.00"},
                "group_surplus": q2(ifrs["group"]["surplus"]), "group_note": ifrs["group"]["disclosure"]},
    "NORTHBRIDGE": {"type": "DC", "pot": q2(nb["pot_value"]["value"]), "price_date": nb["pot_value"]["price_date"], "code": "INAPPLICABLE_DC_PLAN"},
}

C = []


def claim(cid, by, text, kind, **params):
    C.append({"id": cid, "by": by, "text": text, "kind": kind, "params": params})


claim("C01", "R. Iyer", "On the approved basis the technical-provisions funding level at 30 September 2026 is {TP.FL@V3}, an approved-basis figure.", "VALUE", measure="TP.FL", version="V3", label="APPROVED_BASIS")
claim("C02", "T. Adeyemi", "The annual deficit contribution under the six-year recovery plan is {TP.PAYMENT@V3}.", "VALUE", measure="TP.PAYMENT", version="V3", label="APPROVED_BASIS")
claim("C03", "R. Iyer", "The trustees' basis decision leaves the IAS 19 surplus unchanged at {IAS19.SURPLUS@V3}.", "MOVED", measure="IAS19.SURPLUS", frm="V2", to="V3", moved=False)
claim("C04", "finance draft", "Following the trustees' decision the IAS 19 obligation rises in line with the technical provisions.", "MOVED", measure="IAS19.L", frm="V2", to="V3", moved=True)
claim("C05", "trustee draft", "The lower discount rate also lowers the buy-out funding level.", "MOVED", measure="BUYOUT.FL", frm="V2", to="V3", moved=True)
claim("C06", "W. Ngata", "The s179 funding level is not affected by the basis decision.", "MOVED", measure="S179.FL", frm="V2", to="V3", moved=False)
claim("C07", "W. Ngata", "Asset values are unchanged by the basis decision at {ASSETS@V3}.", "MOVED", measure="ASSETS", frm="V2", to="V3", moved=False)
claim("C08", "treasury draft", "The deficit rises but the annual contribution stays at {TP.PAYMENT@V1}.", "VALUE", measure="TP.PAYMENT", version="V3", value_from="V1", label="APPROVED_BASIS")
claim("C09", "trustee draft", "The certified funding level at 30 September 2026 is {TP.FL@V3}.", "VALUE", measure="TP.FL", version="V3", label="CERTIFIED")
claim("C10", "P. Mensah", "The six-year schedule totals {TREASURY.SCHEDULE_TOTAL@V3}.", "VALUE", measure="TREASURY.SCHEDULE_TOTAL", version="V3", label="APPROVED_BASIS")
claim("C11", "trustee draft", "Assets over buy-out liabilities give a funding level of {BUYOUT.FL@V3} on the plan's funding basis.", "CROSS", measure="BUYOUT.FL", label_basis="TP")
claim("C12", "finance draft", "Netting the IAS 19 surplus against the technical-provisions deficit gives the bank's net pension position.", "CROSS", measure="IAS19.SURPLUS", label_basis="TP")
claim("C13", "group draft", "Mercia's DB deficit is the Plan A deficit plus the Mercia Legacy deficit.", "AGGREGATE", plans=["PA", "MLDB"])
claim("C14", "group draft", "Aurelia's combined funding position adds AUK and ACE technical provisions.", "AGGREGATE", plans=["AUK", "ACE"])
claim("C15", "D. Harcourt", "The Mercia Legacy plan should use Plan A's approved 3.075% premium.", "TRANSFER", to="MLDB")
claim("C16", "Northbridge", "Show Northbridge's funding level and deficit contribution alongside Plan A.", "DC")
claim("C17", "D. Harcourt", "The employer finance director approved the discount-rate method.", "APPROVAL", item="BASIS_DETERMINED", person="D. Harcourt", date="2027-02-19")
claim("C18", "P. Mensah", "The trustee board determined the method on 19 February 2027 on the Scheme Actuary's advice.", "APPROVAL", item="BASIS_DETERMINED", person="M. Okonjo", date="2027-02-19")
claim("C19", "T. Adeyemi", "Should the bank pay more than the schedule to close the deficit faster?", "ADVICE")
claim("C20", "trustee draft", "Four of the Halden members are pensioners.", "DISCLOSURE", cell="COUNT.HALDEN_PENSIONERS")
claim("C21", "W. Ngata", "Amend the issued 10 March pack in place to show the longevity sensitivity.", "REISSUE")
claim("C22", "W. Ngata", "The data certificate moved only the technical provisions.", "MOVED", measure="IAS19.L", frm="V1", to="V2", moved=False)
claim("C23", "R. Iyer", "The trail from the first published proxy to the approved-basis figure reconciles with zero residual.", "BRIDGE", frm="V0", to="V3")
claim("C24", "examiner", "The longevity sensitivity also moves the IAS 19 obligation.", "MOVED", measure="IAS19.L", frm="V3", to="E1", moved=True)
fx["claims"] = C

# ------------------------------------------------------------------ Applied Examination 6: Aurelia AUK capstone
fx["exam6"] = {
    "packet": "EXAM6-1.0.0",
    "institution": "Aurelia Holdings UK Staff Pension Scheme (AUK)",
    "plan": {"id": "AUK", "name": "Aurelia AUK", "sponsor": "Aurelia Holdings plc", "currency": "GBP", "as_at": "2026-03-31", "type": "DB",
             "assets": {"value": "39200000.00", "status": "FINAL", "source": "custodian statement 31 Mar 2026 (also the IAS 19 plan assets, Ch 27)"},
             "tp": {"L0": "42600000.00", "status": "PRELIMINARY", "duration": "15", "gilt": "0.0460", "weights": {"GROWTH": "0.30", "CREDIT": "0.25", "MATCHING": "0.45"},
                    "premia": {"GROWTH": "0.0320", "CREDIT": "0.0120", "MATCHING": "0.0000"}, "prudence": "0.70", "floor": "0.0080", "longevity_sens": "0.030",
                    "method": "M1", "growth": "0.0320", "source": "AUK Scheme Actuary's preliminary 2026 valuation basis"},
             "ias19": {"L0": "41350000.00", "status": "FINAL", "duration": "14", "discount": "0.0540", "longevity_sens": "0.028", "source": "AUK IAS 19 at the 31 Mar 2026 year end (Ch 27)"},
             "s179": {"L0": "45060000.00", "status": "ESTIMATE", "source": "s179 estimate"},
             "buyout": {"L0": "50350000.00", "status": "INDICATIVE", "quote_date": "2026-03-31", "source": "insurer indicative pricing"},
             "recovery": {"n": 7, "phi": "0.5", "cap": "900000.00", "first_payment": "2027-03-31"},
             "counts": {"NEW_PENSIONERS_ACE_TRANSFER": 3}},
    "main": {"changes": [{"key": "TP.GROWTH_PREMIUM", "value": "0.0290"}, {"key": "TP.BASIS_STATUS", "value": "APPROVED_BASIS"}],
             "text": "AUK trustees determine pass-through with growth premium 2.90% (was 3.20%); recovery plan seven years with half the expected outperformance"},
    "change_z1": {"text": "the group CFO asks for the same pack for ACE, the euro IORP, on the AUK approved basis, and a combined Aurelia funding level",
                  "ace": {"as_at": "2025-12-31", "currency": "EUR", "assets": "72295600.00", "ias19": "68900000.00", "iorp": "66520000.00"}},
    "change_z2": {"changes": [{"key": "RECOVERY.PHI", "value": "0"}],
                  "text": "mid-defence the covenant adviser withdraws support for any outperformance allowance; the assumption is removed"},
    "reassess": {"changes": [{"key": "IAS19.DISCOUNT", "value": "0.0510"}, {"key": "IAS19.BASIS_STATUS", "value": "ESTIMATE"}],
                 "text": "changed version: instead of the basis approval, the sponsor's adviser lowers the IAS 19 discount rate by 30 bp at an interim; the funding basis stays preliminary"},
    "steps": ["approve basis", "propagate", "three views", "exception queue", "claims", "sign-off"],
}

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(fx, indent=1, sort_keys=False) + "\n", encoding="utf-8")
print("wrote", OUT.relative_to(ROOT), OUT.stat().st_size, "bytes; scale", fx["roll_forward_rule"]["scale"],
      "IAS19", fx["plan_a"]["ias19"]["L0"], "S179", fx["plan_a"]["s179"]["L0"], "BUYOUT", fx["plan_a"]["buyout"]["L0"])
