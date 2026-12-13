#!/usr/bin/env python3
"""Build code/ch13_funding_bridge/fixture_ch13.json (CH13-1.0.0). Regenerates identically (tested)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch11_asset_data import asset_performance as ap  # noqa: E402
from ch12_roll_forward import obligation_bridge as ob  # noqa: E402


def build() -> dict:
    c11, c12 = ap.load(), ob.load()
    hashes = {}
    for plan in ("PLAN_A", "MLDB"):
        for b in ("ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS"):
            hashes[f"{plan}/{b}"] = ob.bridge_hash(ob.build_bridge(c12, plan, b))
    au = ob.aurelia(c12)
    hashes["AURELIA_AUK/ACCOUNTING_IAS19"] = ob.bridge_hash(au["AUK"])
    hashes["AURELIA_ACE/ACCOUNTING_IAS19"] = ob.bridge_hash(au["ACE_EUR"])
    ab = ap.asset_bridge(c11)
    return {
        "fixture_id": "CH13-1.0.0",
        "created": "2026-12-12",
        "description": "SYNTHETIC funding bridge inputs for Chapter 13: consumes the CH11-1.0.0 asset bridges and the CH12-1.0.0 obligation bridges; adds only the line map, ratio-display policy, asset-ceiling scenarios, recovery-plan record, equal-cash grid and acceptance scenarios",
        "evidence_label": "derived under stated assumptions",
        "synthetic_label": "SYNTHETIC (teaching values; no actuarial report, accounts, member, market or regulator figure)",
        "consumes": {
            "ch11": {"fixture": "CH11-1.0.0", "path": "code/ch11_asset_data/fixture_ch11.json",
                     "plan_a_assets": {"opening": str(ab["v0"]), "closing": str(ab["v1"]), "dealings": str(ab["dealings"]), "net_return": str(ab["net_return"])}},
            "ch12": {"fixture": "CH12-1.0.0", "path": "code/ch12_roll_forward/fixture_ch12.json", "bridge_hashes": hashes},
            "ch04": {"module": "code/ch04_funding_card/funding_card.py", "function": "pay_benefit", "use": "cross-check of the equal-cash ratio effect"},
        },
        "period": {"start": "2025-03-31", "end": "2026-03-31", "day_count": "ACT/365F",
                   "interest_convention": "CH12 convention on both sides: simple full year on opening balances, (1+r)^tau - 1 on each dated flow to 31 March 2026"},
        "asset_line_map": {"EMPLOYER_CONTRIBUTION": "CONTRIBUTIONS", "MEMBER_CONTRIBUTION": "CONTRIBUTIONS", "BENEFIT": "BENEFITS_PAID",
                           "TRANSFER_OUT": "SETTLEMENT_PAYMENT", "ADMIN_EXPENSE": "ADMIN_EXPENSES"},
        "line_order": ["NET_INTEREST", "SERVICE_COST", "CONTRIBUTIONS", "ADMIN_EXPENSES", "BENEFITS_PAID", "SETTLEMENT_PAYMENT",
                       "SETTLEMENT_GAIN_LOSS", "PAST_SERVICE_COST", "RETURN_ON_ASSETS_EXCESS", "EXPERIENCE", "DEMOGRAPHIC_ASSUMPTION",
                       "FINANCIAL_ASSUMPTION_DISCOUNT", "FINANCIAL_ASSUMPTION_INFLATION", "FX_TRANSLATION"],
        "basis_rule": "interest income on assets is computed at the discount rate of the obligation basis being bridged (IAS 19 para 125 for IAS 19; the same rule is adopted for technical provisions as a dashboard convention)",
        "ratio_policy": {"unit": "percentage points", "display_dp": 3, "display_rounding": "largest remainder on the exact Fractions (disclosed)",
                         "methods": ["SEQUENTIAL (declared order)", "SHAPLEY", "OPENING_RATIO"], "default": "SHAPLEY"},
        "asset_ceiling": {
            "PLAN_A": {"opening_effect": "0", "opening_note": "deficit at 31 March 2025: no asset ceiling effect at the start of the year (IAS 19 para 126 interest on the effect is nil)",
                       "scenarios": {
                           "BASE_UNCONDITIONAL_REFUND": {"refund_right": "UNCONDITIONAL", "basis": "IFRIC 14 para 11(b): SYNTHETIC trust deed gives the employer a right to any surplus remaining after the gradual settlement of all liabilities",
                                                         "outstanding_past_service_mfr": []},
                           "SENSITIVITY_NO_REFUND": {"refund_right": "NONE", "basis": "SYNTHETIC sensitivity: trustees hold a unilateral power over surplus, so no unconditional right (IFRIC 14 para 12); only reductions in future contributions (para 20)",
                                                     "entity_future_service_cost": "61900", "entity_future_service_cost_note": "SYNTHETIC closing-basis current service cost 91,900.00 less member contributions 30,000.00 (IFRIC 14 para 16: amounts borne by employees excluded); stable workforce (para 17)",
                                                     "mfr_future_service_contribution": "96000", "mfr_note": "employer regular contributions under the schedule of contributions (CH11 ledger A-001a..A-012a, 8,000.00 a month)",
                                                     "horizon_years": 10, "discount": "CH12 closing IAS 19 single equivalent rate (drift_study.flat_rate)",
                                                     "outstanding_past_service_mfr": []}}},
            "AURELIA_ACE": {"opening_effect": "0", "opening_note": "SYNTHETIC: refund available on gradual settlement under the continental plan rules (not verified; Aurelia continental rule is synthetic)",
                            "scenarios": {"BASE_UNCONDITIONAL_REFUND": {"refund_right": "UNCONDITIONAL", "basis": "SYNTHETIC", "outstanding_past_service_mfr": []}}},
        },
        "recovery_plan": {"PLAN_A": {"label": "SYNTHETIC recovery plan following the 31 March 2023 valuation",
                                     "instalments": [{"date": "2023-12-15", "amount": "350000"}, {"date": "2024-12-15", "amount": "350000"}, {"date": "2025-12-15", "amount": "350000", "ledger_ref": "A-DC01"}],
                                     "status_at_2026_03_31": "final instalment paid 15 December 2025; no past-service contributions outstanding at 31 March 2026",
                                     "valuation_2026": "triennial valuation effective 31 March 2026 (CH10): technical provisions deficit, so Pensions Act 2004 s.226(1)(b) requires the existing recovery plan to be reviewed and if necessary revised"}},
        "equal_cash_grid": {"obligation": "1000000", "payment": "100000", "ratios": ["0.80", "0.90", "1.00", "1.10", "1.20"]},
        "chapter1_example": {"assets": "93", "obligation": "106", "payment": "5", "source": "Chapter 1, Session 1.3 (in millions)"},
        "aurelia_fx_policy_assets": {"OPENING": "opening rate", "NET_INTEREST": "average rate", "CONTRIBUTIONS": "rate on payment date",
                                     "BENEFITS_PAID": "rate on payment date", "RETURN_ON_ASSETS_EXCESS": "closing rate", "CLOSING": "closing rate",
                                     "note": "mirrors the CH12 obligation policy so that benefit cash translated on its payment date cancels in GBP surplus"},
        "acceptance_scenarios": {
            "S01": "IAS 19 funding bridge, Shapley ratio attribution: ACCEPT", "S02": "technical provisions, declared sequential order: ACCEPT",
            "S03": "IAS 19, opening-ratio identity, recognised asset after base ceiling test: ACCEPT",
            "S04": "benefits ratio-neutral, residual in OTHER: HiddenPlugError", "S05": "benefits ratio-neutral, residual spread pro rata over remeasurements: RatioNeutralityError",
            "S06": "IAS 19 obligation with TP expected return: BasisMismatchError", "S07": "standalone deltas, gap as market movements: HiddenPlugError",
            "S08": "benefits from assets only, release in experience: BenefitCashAsymmetryError", "S09": "sequential with no declared order: UndeclaredOrderError",
            "S10": "full surplus recognised with no refund right: AssetCeilingError"},
        "planted_bugs": {
            "a": "benefits paid assumed to have no effect on the funding ratio (true in money, false in the ratio whenever the ratio is not 100 per cent); the ratio residual is reported as OTHER",
            "b": "IAS 19 obligation bridged with the technical-provisions expected return on assets (5.13 per cent instead of 5.55 per cent); net interest and excess return are misstated by equal and opposite amounts, so the money bridge still foots",
            "c": "standalone one-at-a-time ratio deltas from the opening position summed; the interaction is reported as market movements"},
        "northbridge": {"rule": "NB-DC is defined contribution: no promise, no obligation, no surplus or deficit and no funding ratio; the funding bridge is INAPPLICABLE_DC_PLAN (Chapters 2, 4, 11, 12)"},
    }


def main():
    out = ROOT / "code/ch13_funding_bridge/fixture_ch13.json"
    out.write_text(json.dumps(build(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()
