#!/usr/bin/env python3
"""Build code/ch08_mortality/fixture_ch08.json (CH8-1.0.0) from the live Chapter 7 pipeline.

Synthetic teaching mortality tables are generated once from a Gompertz-Makeham formula, rounded to
6 decimal places and stored explicitly, so that the lab and the oracle read the same published numbers.
They are NOT S4, ONS or any other real table.
"""
import json
import math
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch07_benefit_schedule import benefit_schedule as bs  # noqa: E402

LO, OMEGA = 16, 120
PARAMS = {"SYN-M26": (0.0003, 0.0000075, 1.115), "SYN-F26": (0.00025, 0.0000045, 1.115)}


def gm(a, b, c):
    out = {}
    for x in range(LO, OMEGA - 1):
        q = round(1 - math.exp(-(a + b * c ** x)), 6)
        out[x] = min(q, 0.999999)
    out[OMEGA - 1] = 1.0
    return out


def fmt(q):
    return "1" if q == 1.0 else f"{q:.6f}"


def frac(x):
    return f"{x.numerator}/{x.denominator}"


tabs = {k: gm(*v) for k, v in PARAMS.items()}
uni = {x: (1.0 if x == OMEGA - 1 else round((tabs["SYN-M26"][x] + tabs["SYN-F26"][x]) / 2, 6)) for x in range(LO, OMEGA)}
eu = {x: (1.0 if x == OMEGA - 1 else min(round(uni[x] * 1.10, 6), 0.999999)) for x in range(LO, OMEGA)}

fx7 = bs.load_fixture()


def handoff(members, plan_id):
    s = bs.build_schedule(fx7, "EARNED", members=members, plan_id=plan_id, reconcile=(plan_id == "MSPA"))
    vd = bs._d(fx7["valuation_date"])
    rows = []
    for m in sorted(members, key=lambda z: z["member_token"]):
        c = s["commencement"][m["member_token"]]
        months = bs.first_increase_months(c["in_payment_since"], vd) if c["status"] == "RETIRED" else None
        rows.append({"member_token": m["member_token"], "status": m["status"], "birth_year": m["birth_year"],
                     "age_at_valuation": vd.year - m["birth_year"], "first_plan_year": c["first_plan_year"],
                     "first_age": c["first_age"], "segments": {k: frac(v) for k, v in c["segments"].items()},
                     "first_increase_months": months, "dependant_data": m.get("dependant_data")})
    rec = s["reconciliation"]
    return rows, {"members": rec["members"], "counts": rec["counts"],
                  "undiscounted_to_age_89": {k: frac(v) for k, v in rec["cohort_totals"].items()},
                  "grand_total_to_age_89": frac(rec["grand_total"]), "horizon_plan_years": s["horizon"]}


mspa, mspa_rec = handoff(fx7["census_snapshot"], "MSPA")
mldb, mldb_rec = handoff(fx7["mldb_snapshot"], "MLDB")

fx = {
    "fixture_id": "CH8-1.0.0",
    "created": "2026-12-12",
    "description": ("Synthetic mortality tables, improvement scale, longevity shocks and dependant assumptions for the Chapter 8 "
                    "survival-weighted cash flow. Consumes the CH7-1.0.0 EARNED-basis benefit schedule (itself built on the CH6-1.0.0 "
                    "accepted census of 23 members) as a frozen handoff that the lab reconciles to the live Chapter 7 pipeline. "
                    "No real person, scheme or published table is represented."),
    "evidence_label": "derived under stated assumptions",
    "consumes": {"fixture": "CH7-1.0.0", "basis": "EARNED", "valuation_date": "2026-03-31",
                 "mspa": mspa_rec, "mldb": mldb_rec},
    "valuation_date": "2026-03-31",
    "conventions": {
        "age": "age at the valuation date = 2026 - birth year (birthday treated as 31 March, as in CH7); a member aged x at the valuation date is aged x + t at the start of plan year t + 1",
        "timing": "ANNUITY_DUE: each plan year's annual amount from CH7 is treated as paid in one instalment on the first day of the plan year (time t = plan year - 1), if the payee is alive on that day; Chapter 9 refines timing within the year",
        "omega": "limiting age 120: q at age 119 is 1, so nobody is alive at 120; the CH7 age-89 teaching truncation is removed and payments run to age 119",
        "base_year": "base rates apply to plan year 1 (1 April 2026 to 31 March 2027); they are treated as already projected to the valuation date (the disclosure ASOP No. 27 section 3.13(1) asks for)",
        "generational": "q(x, plan year k + 1) = q_base(x) * (1 - i(x)) ** k; static period basis uses q_base(x) in every year",
        "life_expectancy": "curtate e_x = sum over t >= 1 of tpx; complete expectation approximated as curtate + 1/2",
        "death_benefits": "no lump sum or pension on death before commencement is modelled (synthetic simplification; owner confirmation needed); spouse's reversion of one half on death after commencement",
        "unisex": "the dashboard census holds no sex (CH6 data minimisation); the dashboard basis uses the unisex teaching table and reports an all-male / all-female bracket",
    },
    "tables": {
        "label": "SYNTHETIC teaching tables generated from Gompertz-Makeham mu_x = A + B c^x, q_x = 1 - exp(-mu_x), rounded to 6 dp; not S4, not ONS, not any published table",
        "omega": OMEGA,
        "SYN-M26": {"sex": "M", "generator": {"A": "0.0003", "B": "0.0000075", "c": "1.115"}, "q": {str(x): fmt(v) for x, v in tabs["SYN-M26"].items()}},
        "SYN-F26": {"sex": "F", "generator": {"A": "0.00025", "B": "0.0000045", "c": "1.115"}, "q": {str(x): fmt(v) for x, v in tabs["SYN-F26"].items()}},
        "SYN-U26": {"sex": "U", "generator": "mean of SYN-M26 and SYN-F26, rounded to 6 dp", "q": {str(x): fmt(v) for x, v in uni.items()}},
        "SYN-EU26": {"sex": "U", "generator": "SYN-U26 x 1.10, rounded to 6 dp (synthetic continental table for the Aurelia EUR plan)", "q": {str(x): fmt(v) for x, v in eu.items()}},
    },
    "improvements": {
        "label": "SYNTHETIC improvement scale; 1.5% a year echoes the illustrative long-term rate in the CMI_2025 FAQ, which the CMI does not recommend",
        "scales": {
            "LTR15": {"rate": "3/200", "full_to_age": 85, "zero_from_age": 110, "taper": "linear between full_to_age and zero_from_age"},
            "LTR20": {"rate": "1/50", "full_to_age": 85, "zero_from_age": 110, "taper": "linear between full_to_age and zero_from_age"},
            "LTR10": {"rate": "1/100", "full_to_age": 85, "zero_from_age": 110, "taper": "linear between full_to_age and zero_from_age"},
            "NONE": {"rate": "0", "full_to_age": 85, "zero_from_age": 110, "taper": "none"},
        },
    },
    "bases": {
        "DASHBOARD": {"table": "SYN-U26", "scale": "LTR15", "generational": True, "spouse_table": "SYN-U26", "label": "teaching dashboard basis; not the Scheme Actuary's basis"},
        "AUK": {"table": "SYN-U26", "scale": "LTR15", "generational": True, "currency": "GBP"},
        "ACE": {"table": "SYN-EU26", "scale": "LTR10", "generational": True, "currency": "EUR", "label": "synthetic continental basis; owner confirmation needed"},
    },
    "financial": {"label": "teaching placeholders; Chapter 9 replaces the flat rate with curves", "discount_rate": "1/20", "alt_discount_rate": "3/100", "cpi": "3/100"},
    "increase_caps": {"S1": "0", "S2": "1/20", "S3": "1/40", "S4": "1/40"},
    "dependants": {"label": "SYNTHETIC assumption, not data (ASOP No. 23 distinction, CH6)", "proportion_married": "4/5",
                   "spouse_age_difference": 3, "spouse_age_difference_note": "spouse 3 years younger than the member", "reversion": "1/2"},
    "shocks": [
        {"id": "Q90", "kind": "multiplier", "value": "9/10", "label": "base q x 0.90 at all ages below 119"},
        {"id": "Q80", "kind": "multiplier", "value": "4/5", "label": "base q x 0.80 at all ages below 119"},
        {"id": "SB1", "kind": "setback", "value": 1, "label": "one-year age setback: q_base(x - 1)"},
        {"id": "SB2", "kind": "setback", "value": 2, "label": "two-year age setback: q_base(x - 2)"},
        {"id": "LTR20", "kind": "scale", "value": "LTR20", "label": "long-term improvement 2.0% instead of 1.5%"},
        {"id": "STATIC", "kind": "scale", "value": "NONE", "label": "no improvement after the valuation date (period basis)"},
    ],
    "acceptance_panel": {"note": "synthetic pensioner aged 65 at the valuation date, 10,000 a year flat, used to isolate the one-year vs cumulative distinction",
                         "member_token": "P-8001", "age": 65, "pension_pa": 10000, "horizon_years": [1, 5, 10, 20, 30, 40, 50]},
    "priya": {"note": "CH1 Table 1.3: synthetic conditional survival 0.990, 0.988, 0.986, 12,000 a year paid at each year end; Priya is 65 and treated as female",
              "pension_pa": 12000, "conditional": ["0.990", "0.988", "0.986"], "age": 65, "table": "SYN-F26", "years": 30},
    "early_retirement": {"plan_reduction_per_year": "1/25", "earliest_age": 55, "npa": 65, "test_member": "M-1017", "test_age": 60},
    "mldb_handoff": mldb,
    "aurelia": {"auk_test_age": 34, "ace_member_token": "M-4101", "ace_age": 34, "ace_valuation_date": "2025-12-31",
                "rule": "each plan is valued on its own basis; the group view cites both and never applies one table to both"},
    "northbridge": {"plan_id": "NBDC", "member_illustration_age": 65, "illustration_ages": [85, 90, 95]},
    "handoff": mspa,
}
out = ROOT / "code" / "ch08_mortality" / "fixture_ch08.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(fx, indent=1) + "\n", encoding="utf-8")
print("wrote", out, len(mspa), "members;", len(mldb), "MLDB")
