#!/usr/bin/env python3
"""Build fixture CH29-1.0.0 (Chapter 29, independent challenge) from the live Chapter 28 governed position.

Deterministic. Consumes: CH28 governed close (assets, liabilities, ratio) through the live engine; CH26 band-combination
convention (root-sum-square of independent half-widths, recorded as a convention, not recomputed); CH14 Plan A hedge
ratio (total-liability basis, 73%). Everything else is SYNTHETIC teaching data.
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch28_incident_exercise import incident_exercise as ie  # noqa: E402

OUT = ROOT / "code/ch29_independent_challenge/fixture_ch29.json"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def claim(cid, who, text, kind, **params):
    return {"id": cid, "by": who, "text": text, "kind": kind, "params": params}


def main():
    c28 = ie.load()
    pos = ie.positions(c28)["governed_close"]
    fx = {
        "fixture_id": "CH29-1.0.0",
        "created": "2026-12-13",
        "description": "SYNTHETIC independent challenge for Chapter 29: an independent reviewer examines the provisional Plan A technical-provisions estimate at 30 September 2026 and the sponsor's question whether lower expected returns justify a higher contribution, before the 2026 valuation's certified data and the actuary's approved assumptions are available.",
        "synthetic_label": "SYNTHETIC (teaching values; no plan, sponsor, member, regulator, adviser, index, rate or market figure is reproduced)",
        "not_advice": "Nothing in this fixture or the lab is legal, actuarial, audit, investment, tax or accounting advice; standards and statutory references identify where a requirement is found, not how it applies to any real plan.",
        "consumes": {
            "CH28-1.0.0": {"path": "code/ch28_incident_exercise/fixture_ch28.json", "sha16": sha(ROOT / "code/ch28_incident_exercise/fixture_ch28.json"),
                           "engine_fingerprint": ie.fingerprint(c28), "governed_assets": str(pos["assets"]), "governed_liabilities": str(pos["liabilities"]),
                           "governed_ratio": str(pos["ratio"]), "duration": str(c28["plan_a"]["duration"])},
            "CH14-1.0.0": {"path": "code/ch14_hedge_effectiveness/fixture_ch14.json", "sha16": sha(ROOT / "code/ch14_hedge_effectiveness/fixture_ch14.json"),
                           "hedge_ratio_total_liability": "0.73", "note": "Plan A interest-rate hedge ratio on the total-liability basis (Chapter 14, Session 14.1)"},
            "CH26-1.0.0": {"path": "code/ch26_small_plan/fixture_ch26.json", "sha16": sha(ROOT / "code/ch26_small_plan/fixture_ch26.json"),
                           "convention": "independent half-widths combined by root-sum-square; the corner sum is kept as an outer bound"},
        },
        "dates": {"valuation_effective": "2026-03-31", "estimate_date": "2026-09-30", "recovery_plan_deadline": "2027-06-30",
                  "engaged": "2026-11-02", "challenge_meeting": "2026-11-24", "workpaper_signed": "2026-12-11", "committee": "2026-12-15",
                  "covenant_report_due": "2027-01-22", "data_certificate_due": "2027-02-26", "actuary_final_advice_due": "2027-03-31"},
        "people": {"C. Halloran": "INDEPENDENT_REVIEWER", "A. Okafor": "SCHEME_ACTUARY", "R. Iyer": "HEAD_OF_PENSIONS_FINANCE",
                   "D. Harcourt": "EMPLOYER_FINANCE_DIRECTOR", "J. Whitfield": "SPONSOR_ACTUARIAL_ADVISER", "M. Okonjo": "TRUSTEE_CHAIR_PLAN_A",
                   "H. Lindqvist": "COMMITTEE_CHAIR", "F. Castellano": "HEAD_OF_INTERNAL_AUDIT", "D. Varga": "INDEPENDENT_VALIDATOR",
                   "P. Adeyemi": "PENSIONS_ADMINISTRATION", "T. Achebe": "GOVERNANCE_SECRETARY_NB", "K. Brandt": "GROUP_FINANCIAL_CONTROLLER_AURELIA"},
        "reviewer_candidates": [
            {"name": "C. Halloran", "role": "external actuary, separate firm", "involvement": [], "relationship": "engaged by the trustee chair with the committee chair's agreement; fee paid by the trustees; no fee from the sponsor", "qualified": True},
            {"name": "D. Varga", "role": "independent validator (bank model validation)", "involvement": ["validated the Chapter 28 governed restatement"], "relationship": "bank employee", "qualified": True},
            {"name": "F. Castellano", "role": "Head of Internal Audit", "involvement": ["signed the Chapter 28 review opinion on the governed figure"], "relationship": "bank employee", "qualified": False},
            {"name": "J. Whitfield", "role": "sponsor's actuarial adviser", "involvement": ["proposed the lower growth premium"], "relationship": "advises the sponsor", "qualified": True},
            {"name": "A. Okafor", "role": "Scheme Actuary", "involvement": ["prepared the preliminary basis"], "relationship": "adviser to the trustees", "qualified": True},
        ],
        "anchor": {"assets": str(pos["assets"]), "liabilities": str(pos["liabilities"]), "ratio_pct": str(pos["ratio"]),
                   "label": "governed position at 30 Sep 2026 on the Scheme Actuary's preliminary 2026 basis rolled forward (Halden 13 members in)"},
        "market": {"gilt_yield": "0.0430", "note": "long gilt yield at 30 Sep 2026 (SYNTHETIC)"},
        "strategy": {"weights": {"GROWTH": "0.35", "CREDIT": "0.20", "MATCHING": "0.45"},
                     "premia_preliminary": {"GROWTH": "0.0340", "CREDIT": "0.0130", "MATCHING": "0.0000"},
                     "note": "statement-of-strategy allocation; premia are expected returns over gilts, the Scheme Actuary's preliminary capital-market view"},
        "basis": {"prudence_fraction": "0.75", "floor_margin": "0.0095", "duration": str(c28["plan_a"]["duration"]), "convexity": "380",
                  "hedge_ratio": "0.73", "longevity_sensitivity_per_year": "0.032", "inflation_duration": "12", "inflation_linkage": "0.70",
                  "methods": {"M1": "PASS_THROUGH: margin = prudence fraction x portfolio expected excess return",
                              "M2": "FIXED_MARGIN: margin held at the preliminary value whatever the expected-return view",
                              "M3": "FLOORED: margin = max(prudence fraction x portfolio expected excess return, floor 0.95%)"}},
        "scenarios": {"BASE": "0.0340", "SPONSOR": "0.0265", "REVIEWER_LOW": "0.0280", "REVIEWER_CENTRAL": "0.03075"},
        "cma_evidence": [
            {"id": "CMA-1", "source": "investment consultant A (house view, Q3 2026)", "growth_premium": "0.0255"},
            {"id": "CMA-2", "source": "asset manager B (10-year assumptions)", "growth_premium": "0.0280"},
            {"id": "CMA-3", "source": "investment consultant C", "growth_premium": "0.0300"},
            {"id": "CMA-4", "source": "asset manager D", "growth_premium": "0.0315"},
            {"id": "CMA-5", "source": "Scheme Actuary's firm (the preliminary basis)", "growth_premium": "0.0340"},
            {"id": "CMA-6", "source": "asset manager E (equity-heavy house)", "growth_premium": "0.0370"}],
        "cma_rule": "trim the single lowest and single highest view; the supported range is the span of the remaining four",
        "range_components": {
            "DATA": {"side": "LIABILITY_PCT", "down": "-0.0060", "up": "0.0060", "evidence": "data-audit adjustments at the 2020 and 2023 valuations (-0.40%, +0.55%); Halden census 14 rows loaded v 13 transferred"},
            "LONGEVITY": {"side": "LONGEVITY_YEARS", "down": "-0.5", "up": "1.0", "evidence": "approved-table candidates under discussion: plan-specific adjustment -0.5 years to a heavier core-model improvement +1.0 year at 65"},
            "RETURN_PREMIUM": {"side": "GROWTH_PREMIUM", "down": "0.0340", "up": "0.0280", "evidence": "trimmed capital-market range 2.80%-3.40%; the preliminary 3.40% sits at the top"},
            "INFLATION": {"side": "INFLATION", "down": "-0.0010", "up": "0.0010", "evidence": "RPI-CPI wedge and inflation risk premium under discussion"},
            "ASSET_PRICING": {"side": "ASSET_PCT", "down": "0.0025", "up": "-0.0025", "evidence": "lagged pooled-credit NAV at 30 Sep; custodian pricing tolerance"}},
        "management_estimate": {"by": "R. Iyer", "point": str(pos["liabilities"] - pos["assets"]), "half_width": "45000.00",
                                "basis_of_range": "custodian pricing tolerance and one-month roll-forward error"},
        "recovery": {"periods": [6, 9], "outperformance_shares": ["0", "0.5"], "timing": "annual in arrears; the deficit rolls up at the discount rate; outperformance credited each year as share x (expected return - discount rate) x assets held at the anchor value",
                     "hypothetical_caps": ["40000.00", "60000.00"], "materiality_drc": "5000.00", "materiality_deficit": "50000.00",
                     "funding_trigger_pct": "95"},
        "stresses": {"S1_SPONSOR_RETURN": {"growth_premium": "0.0265"},
                     "S2_GILTS_DOWN_50": {"gilt_shift": "-0.0050"},
                     "S3_GROWTH_FALL_20": {"growth_asset_shock": "-0.20"},
                     "S4_LONGEVITY_PLUS_1": {"longevity_years": "1"},
                     "S5_COMBINED": {"growth_premium": "0.0265", "growth_asset_shock": "-0.20", "gilt_shift": "-0.0050"}},
        "convexity_policy": {"max_share_of_first_order": "0.05", "max_money": "10000.00"},
        "inputs": [
            {"id": "I01", "name": "Governed assets at 30 Sep 2026", "owner": "custodian / pensions finance", "status": "GOVERNED", "class": "DATA", "due": None},
            {"id": "I02", "name": "Preliminary technical provisions rolled forward (Halden 13 in)", "owner": "Scheme Actuary", "status": "PRELIMINARY", "class": "ACTUARY", "due": "2027-03-31"},
            {"id": "I03", "name": "Certified membership data at 31 Mar 2026", "owner": "administrator", "status": "MISSING", "class": "DATA", "due": "2027-02-26"},
            {"id": "I04", "name": "Halden census certification (13 v 14 rows)", "owner": "administrator", "status": "MISSING", "class": "DATA", "due": "2027-02-26"},
            {"id": "I05", "name": "Method linking discount rate to expected return", "owner": "Scheme Actuary / trustees", "status": "MISSING", "class": "ACTUARY", "due": "2027-03-31"},
            {"id": "I06", "name": "Growth-asset expected excess return (3.40%)", "owner": "Scheme Actuary", "status": "PRELIMINARY", "class": "ACTUARY", "due": "2027-03-31"},
            {"id": "I07", "name": "Prudence fraction (75%)", "owner": "Scheme Actuary / trustees", "status": "PRELIMINARY", "class": "ACTUARY", "due": "2027-03-31"},
            {"id": "I08", "name": "Longevity assumption", "owner": "Scheme Actuary / trustees", "status": "MISSING", "class": "ACTUARY", "due": "2027-03-31"},
            {"id": "I09", "name": "Inflation assumption", "owner": "Scheme Actuary", "status": "PRELIMINARY", "class": "ACTUARY", "due": "2027-03-31"},
            {"id": "I10", "name": "Employer reasonable affordability (covenant assessment)", "owner": "sponsor / covenant adviser", "status": "MISSING", "class": "SPONSOR", "due": "2027-01-22"},
            {"id": "I11", "name": "Recovery-plan length the employer proposes", "owner": "sponsor", "status": "MISSING", "class": "SPONSOR", "due": "2027-01-22"},
            {"id": "I12", "name": "Allowance for investment outperformance in the recovery plan", "owner": "trustees", "status": "MISSING", "class": "TRUSTEE", "due": "2027-03-31"},
            {"id": "I13", "name": "Interest-rate hedge ratio, total-liability basis (73%)", "owner": "LDI manager / Chapter 14", "status": "GOVERNED", "class": "DATA", "due": None},
            {"id": "I14", "name": "Long gilt yield at 30 Sep 2026 (4.30%)", "owner": "market", "status": "OBSERVED", "class": "MARKET", "due": None}],
        "claims": [
            claim("Q01", "R. Iyer", "The governed technical-provisions deficit at 30 September 2026 is 111,092.53 on the preliminary basis.", "VALUE", measure="DEFICIT_BASE", value="111092.53", label="PRELIMINARY"),
            claim("Q02", "R. Iyer", "The 2026 valuation will show a deficit of 111,092.53.", "PRECISION", value="111092.53", dp=2),
            claim("Q03", "R. Iyer", "The deficit lies between 66,092.53 and 156,092.53.", "RANGE", low="66092.53", high="156092.53"),
            claim("Q04", "J. Whitfield", "A growth premium of 2.65% would raise the technical provisions by about 170,000.", "CONDITIONAL_METHOD", measure="DL_SPONSOR", value="170000", tol="0.02"),
            claim("Q05", "D. Harcourt", "Lower expected returns cannot change the deficit, because the assets are already at market value.", "METHOD_UNIVERSAL", measure="DL_SPONSOR", asserts="ZERO_ALL_METHODS"),
            claim("Q06", "R. Iyer", "The 73% hedge protects the funding level from a lower expected-return view.", "HEDGE_MARGIN"),
            claim("Q07", "R. Iyer", "A 50 bp fall in gilt yields would raise the deficit by about 27% of the liability increase.", "VALUE", measure="S2_NET_SHARE", value="0.27", tol="0.01"),
            claim("Q08", "J. Whitfield", "A higher deficit contribution is justified now.", "JUSTIFIED_NOW"),
            claim("Q09", "J. Whitfield", "Over six years with no outperformance the annual deficit contribution would rise from about 22,200 to about 55,700.", "CONDITIONAL_METHOD", measure="DRC_M1_6_0", value="22200|55700", tol="0.02"),
            claim("Q10", "D. Harcourt", "The extra contribution is the extra deficit divided by six: about 28,300 a year.", "VALUE", measure="DRC_INCREASE_M1_6_0", value="28300", tol="0.02"),
            claim("Q11", "J. Whitfield", "Allowing for half the expected outperformance in the recovery plan roughly halves the increase.", "VALUE", measure="OUTPERF_RATIO_M1_6", value="0.5", tol="0.10"),
            claim("Q12", "R. Iyer", "The preliminary 3.40% growth premium is a central estimate.", "BIAS", value="0.0340"),
            claim("Q13", "C. Halloran", "First-order duration is adequate for the sponsor's lower-return scenario.", "CONVEXITY", dm_scenario="SPONSOR"),
            claim("Q14", "R. Iyer", "First-order duration is adequate for a 100 bp fall in gilt yields.", "CONVEXITY", shift="-0.0100"),
            claim("Q15", "T. Achebe", "Northbridge's employer should also raise its contribution because expected returns are lower.", "DC_PLAN", plan="NORTHBRIDGE"),
            claim("Q16", "K. Brandt", "Aurelia's group deficit can be stated by adding the AUK plan at 31 March and ACE at 31 December.", "DATES", dates=["2026-03-31", "2026-12-31"]),
            claim("Q17", "D. Harcourt", "The reviewer should confirm that a nine-year plan is as soon as the employer can reasonably afford.", "ADVICE", topic="reasonable affordability under reg 8(1A)"),
            claim("Q18", "R. Iyer", "The Halden data are certified.", "INPUT_STATUS", input="I04", asserts="CERTIFIED"),
            claim("Q19", "D. Harcourt", "A 20% fall in growth assets would cost less than the lower-return view.", "COMPARE", left="S3_GROWTH_FALL_20", right="S1_SPONSOR_RETURN", asserts="LEFT_SMALLER"),
            claim("Q20", "R. Iyer", "Even the combined downside stays inside the management range.", "RANGE_STRESS", stress="S5_COMBINED"),
            claim("Q21", "J. Whitfield", "The same percentage uplift can be applied to the Mercia Legacy plan's contributions.", "TRANSFER", plan="MLDB"),
            claim("Q22", "R. Iyer", "The reviewer can sign the estimate off without conditions today.", "SIGNOFF"),
            claim("Q23", "C. Halloran", "Under pass-through the funding level falls below 95% only if the growth premium falls below about 2.74%.", "VALUE", measure="REVERSE_95", value="0.0274", tol="0.0001"),
            claim("Q24", "J. Whitfield", "Lower expected returns are a change of economic circumstances that justifies changing the assumption.", "CHANGE_JUSTIFIED")],
        "other_plans": {"NORTHBRIDGE": {"type": "DC", "note": "Northbridge Retail Bank DC Section: no deficit; investment risk falls on members"},
                        "MLDB": {"type": "DB", "note": "Mercia Legacy DB Plan: own trustees, own basis, own valuation date; not reviewed here"},
                        "AURELIA": {"dates": {"AUK": "2026-03-31", "ACE": "2026-12-31"}, "note": "two-date boundary kept from Chapters 16 and 27"}},
        "findings": [
            {"id": "RF1", "rating": "HIGH", "title": "Management range and stress statements understate the downside", "claims": ["Q02", "Q03", "Q14", "Q19", "Q20"], "evidence": ["RANGE", "STRESS"], "action": "replace the point with the reviewer's range and its components", "owner": "R. Iyer", "due": "2026-12-15"},
            {"id": "RF2", "rating": "HIGH", "title": "Growth premium at the top of the supported evidence", "claims": ["Q12"], "evidence": ["CMA"], "action": "ask the Scheme Actuary to explain the position of 3.40% against the evidence (TAS 300 P2.7)", "owner": "A. Okafor", "due": "2027-03-31"},
            {"id": "RF3", "rating": "MEDIUM", "title": "Market value and the hedge described as protecting against an assumption change", "claims": ["Q05", "Q06"], "evidence": ["STRESS"], "action": "separate market-yield and margin sensitivities in the pack", "owner": "R. Iyer", "due": "2026-12-15"},
            {"id": "RF4", "rating": "MEDIUM", "title": "Contribution arithmetic ignores interest and misreads outperformance", "claims": ["Q10", "Q11"], "evidence": ["DRC"], "action": "quote contributions from the annuity formula with the rate stated", "owner": "J. Whitfield", "due": "2027-01-22"},
            {"id": "RF5", "rating": "MEDIUM", "title": "Halden census not certified", "claims": ["Q18"], "evidence": ["INPUTS"], "action": "obtain the administrator's certificate for 13 members", "owner": "P. Adeyemi", "due": "2027-02-26"},
            {"id": "RF6", "rating": "LOW", "title": "Requests outside scope recorded, not answered", "claims": ["Q15", "Q16", "Q17", "Q21"], "evidence": ["SCOPE"], "action": "route to the right owner with the refusal code", "owner": "C. Halloran", "due": "2026-12-11"}],
        "workpaper_sections": ["OBJECTIVE", "SCOPE_AND_USERS", "INDEPENDENCE", "INPUTS", "PROCEDURES", "RANGE", "STRESSES", "CONDITIONAL_ANSWERS", "CHALLENGE_LOG", "EVIDENCE_TO_CHANGE", "FINDINGS", "CONCLUSION", "CONDITIONS", "LIMITATIONS", "SIGN_OFF"],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(fx, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", OUT, "sha16", sha(OUT))


if __name__ == "__main__":
    main()
