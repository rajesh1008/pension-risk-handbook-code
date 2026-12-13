#!/usr/bin/env python3
"""Build fixture CH27-1.0.0 (Chapter 27, Comparing jurisdictions). Deterministic; no randomness.

Consumes live: CH10-1.0.0 (Plan A cash flows, curves, crosswalk; data digest), CH16-1.0.0 (Aurelia AUK/ACE IAS 19 closings,
EUR/GBP rates, ACE local year end), CH26-1.0.0 (Northbridge DC unit-price valuation). Everything else is SYNTHETIC.
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch10_measurement_bases import basis_crosswalk as bc  # noqa: E402

OUT = ROOT / "code/ch27_jurisdictions/fixture_ch27.json"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]


def main():
    ctx = bc.load()
    digest = bc.data_digest(bc.plan_members(ctx, "PLAN_A"))
    f16 = json.loads((ROOT / "code/ch16_accounting_presentation/fixture_ch16.json").read_text(encoding="utf-8"))
    au = f16["aurelia"]
    fx = {
        "fixture_id": "CH27-1.0.0",
        "created": "2026-12-13",
        "description": "SYNTHETIC multi-jurisdiction comparison inputs for Chapter 27: Plan A (UK) measures from the live CH10 crosswalk, a hypothetical US twin with the same members and benefits (ERISA/IRC 430, PBGC, ASC 715, ASOP 4 LDROM, ASOP 51), Aurelia AUK (GBP, 31 Mar 2026) and ACE (EUR, 31 Dec 2025; IAS 19 and a home-state IORP II technical provisions figure), Northbridge DC, a legal-actor register, a procedure register and 26 acceptance claims",
        "synthetic_label": "SYNTHETIC (teaching values; no plan, regulator, insurer, index, rate or market figure is reproduced)",
        "not_legal_advice": "Nothing in this fixture or the lab is legal, actuarial, tax or accounting advice; statutory references identify where a rule is found, not how it applies to any real plan.",
        "consumes": {
            "CH10-1.0.0": {"path": "code/ch10_measurement_bases/fixture_ch10.json", "sha16": sha(ROOT / "code/ch10_measurement_bases/fixture_ch10.json"), "plan_a_data_digest": digest},
            "CH16-1.0.0": {"path": "code/ch16_accounting_presentation/fixture_ch16.json", "sha16": sha(ROOT / "code/ch16_accounting_presentation/fixture_ch16.json")},
            "CH26-1.0.0": {"path": "code/ch26_small_plan/fixture_ch26.json", "sha16": sha(ROOT / "code/ch26_small_plan/fixture_ch26.json")},
        },
        "reference_instant": "2026-03-31/close",
        "instant_equivalences": [
            {"instants": ["2026-03-31/close", "2026-04-01/open"], "basis": "the close of the UK reporting day and the opening of a plan year that begins on 1 April are the same instant; declared, not assumed (US twin plan year 1 April to 31 March)"}
        ],
        "design_scale": {"value": "1.25", "unit": "USD of twin benefit per GBP of Plan A benefit", "nature": "a design constant used to write the twin's benefits in dollars, not a market exchange rate; every ratio is invariant to it"},
        "cash_flow_sets": {
            "BE": {"source": "CH10 ACCOUNTING_IAS19 cash flows (best-estimate mortality, full scheme benefits)", "ch10_basis": "ACCOUNTING_IAS19"},
            "PRUDENT": {"source": "CH10 TECHNICAL_PROVISIONS cash flows (one-year setback, full scheme benefits)", "ch10_basis": "TECHNICAL_PROVISIONS"},
        },
        "timing": "ANNUITY_DUE: the year-y cash flow is paid at time y-1 (CH9/CH10 convention); segment of a payment is set by its payment time (0-4 first, 5-19 second, 20+ third)",
        "us_rates": {
            "segment_24m_average": ["0.0470", "0.0530", "0.0560"],
            "segment_25y_average": ["0.0490", "0.0560", "0.0620"],
            "floor_25y_average": "0.05",
            "corridor_2026": ["0.95", "1.05"],
            "pbgc_monthly_segment": ["0.0485", "0.0540", "0.0570"],
            "usd_aa_bands": ["0.0480", "0.0540", "0.0565"],
            "ldrom_treasury_bands": ["0.0410", "0.0445", "0.0475"],
            "note": "SYNTHETIC rates; the corridor percentages (95%/105% for 2020-2030) and the 5% floor on the 25-year average are from 26 USC 430(h)(2)(C)(iv) as captured; no IRS-published rate is used",
        },
        "us_twin": {
            "name": "Mercia US Staff Retirement Plan (hypothetical twin of Plan A)",
            "sponsor": "Mercia Clearing Bank plc, New York branch (SYNTHETIC)",
            "plan_type": "DB", "currency": "USD", "plan_year": "1 April to 31 March",
            "valuation_instant": "2026-04-01/open",
            "fmv_assets": "5812500.00",
            "ava_assets": "5698000.00",
            "prefunding_balance": "150000.00",
            "carryover_balance": "0.00",
            "target_normal_cost": "118750.00",
            "expected_contributions_year": "118750.00",
            "vested_share": "0.985",
            "lump_sum_option": True,
            "note": "the twin has Plan A's members and benefit design including its LPI increases, which a US private plan would rarely offer; declared so that every difference in the comparison is a difference of regime, not of design",
        },
        "uk_plan_a": {
            "name": "Mercia Staff Plan A", "sponsor": "Mercia Clearing Bank plc", "plan_type": "DB", "currency": "GBP",
            "valuation_instant": "2026-03-31/close", "assets": "4650000",
            "recovery_plan_agreed": {"instalments": ["70000.00", "70000.00"], "dates": ["2026-12-15", "2027-12-15"], "status": "SYNTHETIC: agreed by the trustees with the employer under s226 and s229 after the 31 March 2026 valuation"},
        },
        "aurelia": {
            "AUK": {"name": "Aurelia UK Bank Ltd pension plan (AUK)", "plan_type": "DB", "currency": "GBP", "instant": "2026-03-31/close",
                     "ias19_assets": au["AUK"]["assets_closing"], "ias19_dbo": au["AUK"]["dbo_closing"]},
            "ACE": {"name": "Aurelia Continental SA pension plan (ACE)", "plan_type": "DB", "currency": "EUR", "instant": "2025-12-31/close",
                     "ias19_assets": au["ACE_EUR"]["assets_closing"], "ias19_dbo": au["ACE_EUR"]["dbo_closing"],
                     "iorp_tp": "66520000.00", "iorp_assets": au["ACE_EUR"]["assets_closing"],
                     "iorp_note": "SYNTHETIC home-state technical provisions under rules transposing IORP II Art. 13 (prudent rate, certified by the actuarial function); labelled synthetic local rule; owner confirmation needed"},
            "eur_per_gbp": {"2025-12-31": "1.1600", "2026-03-31": "1.1500"},
            "group_reporting_instant": "2026-03-31/close",
            "ifrs10_b92_b93": "subsidiary statements at a different date (not more than three months) may be used, adjusted for significant transactions; translated at the group's closing rate (IAS 21 para 39(a)); the measurement instant of the underlying obligation remains 31 Dec 2025",
        },
        "northbridge": {"name": "Northbridge Retail Bank DC plan", "plan_type": "DC", "currency": "GBP", "instant": "2026-10-14/close",
                        "account_value": "125614037.08", "source": "CH26 Northbridge unit-price valuation, 14 Oct 2026"},
        "shocks": {"rates_bp": -100, "assets_pct": "-0.15"},
        "thresholds": {"apparent_discrepancy_pp": "1.00", "naive_tolerance_pp": "2.00", "irc436_partial": "0.80", "irc436_prohibit": "0.60"},
    }
    fx["legal_actors"] = json.loads((ROOT / "planning/_ch27_actors.json").read_text(encoding="utf-8"))
    fx["measures"] = json.loads((ROOT / "planning/_ch27_measures.json").read_text(encoding="utf-8"))
    fx["procedures"] = json.loads((ROOT / "planning/_ch27_procedures.json").read_text(encoding="utf-8"))
    fx["claims"] = json.loads((ROOT / "planning/_ch27_claims.json").read_text(encoding="utf-8"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(fx, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("fixture", fx["fixture_id"], "measures", len(fx["measures"]), "claims", len(fx["claims"]), "sha16", sha(OUT))


if __name__ == "__main__":
    main()
