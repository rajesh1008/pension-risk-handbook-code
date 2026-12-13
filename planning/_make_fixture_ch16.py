#!/usr/bin/env python3
"""Build code/ch16_accounting_presentation/fixture_ch16.json (CH16-1.0.0) from the live CH12/CH13/CH14 engines plus the
SYNTHETIC Chapter 16 presentation choices. Deterministic: re-running it reproduces the file byte for byte."""
import json
import sys
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch13_funding_bridge import funding_bridge as fb  # noqa: E402
from ch14_hedge_effectiveness import hedge_effectiveness as he  # noqa: E402
from ch10_measurement_bases import basis_crosswalk as bc  # noqa: E402

OUT = ROOT / "code/ch16_accounting_presentation/fixture_ch16.json"
c13 = fb.load()
c12fx = c13.c12.fx


def s(x) -> str:
    return format(D(x), "f")


def bridge_block(b) -> dict:
    return {"currency": b.currency, "assets_opening": s(b.A0), "dbo_opening": s(b.L0), "assets_closing": s(b.A1),
            "dbo_closing": s(b.L1), "discount_rate_opening": s(b.liability_rate),
            "items": {i.code: {"assets": s(i.a), "dbo": s(i.l)} for i in b.items}}


pa = fb.build(c13, "PLAN_A", "ACCOUNTING_IAS19")
tp = fb.build(c13, "PLAN_A", "TECHNICAL_PROVISIONS")
ml = fb.build(c13, "MLDB", "ACCOUNTING_IAS19")
au = fb.aurelia(c13)
flows = [{"ref": f["ref"], "date": f["date"], "line": f["line"], "code": f["code"], "amount": s(f["amount"])}
         for f in fb.asset_flows(c13, "PLAN_A")]

hc = he.load()
base = he.liability(hc, "PLAN_A", "ACCOUNTING_IAS19", he.base(hc))
sens = {}
for label, sc in (("DISCOUNT_MINUS_50BP", he.parallel(hc, -50)), ("DISCOUNT_PLUS_50BP", he.parallel(hc, 50)),
                  ("INFLATION_MINUS_50BP", he.parallel(hc, -50, "inflation")), ("INFLATION_PLUS_50BP", he.parallel(hc, 50, "inflation"))):
    sens[label] = s(he.liability(hc, "PLAN_A", "ACCOUNTING_IAS19", sc))
hyb = {"curve": "ACCOUNTING_IAS19", "mortality": "TECHNICAL_PROVISIONS", "benefits": "ACCOUNTING_IAS19", "expenses": "ACCOUNTING_IAS19"}
sens["LONGEVITY_ONE_YEAR_SETBACK"] = s(bc.liability(hc.c10, "PLAN_A", hyb)["total"])

fx = {
    "fixture_id": "CH16-1.0.0",
    "created": "2026-12-12",
    "description": "SYNTHETIC accounting-presentation inputs for Chapter 16: the Plan A, MLDB and Aurelia IAS 19 bridges pinned from CH13-1.0.0 (themselves from CH11/CH12), Plan A closing cash flows and revaluations from CH12/CH14 for the disclosure note, and the Chapter 16 presentation policy, US GAAP comparison inputs, IFRIC 14 scenarios, Northbridge DC figures and acceptance panels",
    "evidence_label": "derived under stated assumptions",
    "synthetic_label": "SYNTHETIC (teaching values; no financial statements, actuarial report, member, market or regulator figure)",
    "consumes": {"CH10-1.0.0": "code/ch10_measurement_bases/fixture_ch10.json", "CH11-1.0.0": "code/ch11_asset_data/fixture_ch11.json",
                 "CH12-1.0.0": "code/ch12_roll_forward/fixture_ch12.json", "CH13-1.0.0": "code/ch13_funding_bridge/fixture_ch13.json",
                 "CH14-1.0.0": "code/ch14_hedge_effectiveness/fixture_ch14.json", "CH15-1.0.0": "code/ch15_stale_observations/fixture_ch15.json"},
    "reporting_period": {"label": "FY2025/26", "start": "2025-04-01", "end": "2026-03-31", "opening_measurement_date": "2025-03-31",
                          "closing_measurement_date": "2026-03-31", "day_count": "ACT/365F",
                          "note": "the sponsor's annual reporting period; opening balances are measured at the close of 31 March 2025 and closing balances at 31 March 2026"},
    "standards_in_force": {"IAS_19": "IAS 19 (2011, as amended); IFRS 18 consequential amendments to para 134 not applied: IFRS 18 is effective for annual periods beginning on or after 1 January 2027 and the SYNTHETIC sponsor has not early-applied it, so IAS 1 governs line-item presentation for FY2025/26",
                           "ASC_715": "FASB ASC 715 as amended by ASU 2017-07 (service cost with other compensation; other components outside income from operations)",
                           "FRS_102_S28": "FRS 102 Section 28 (September 2024 edition)", "IAS_21": "IAS 21 paras 39-41, 48"},
    "bases": {"IAS_19": {"statements": ["BS", "PL", "OCI", "CASH", "CTR"]}, "FRS_102_S28": {"statements": ["BS", "PL", "OCI", "CASH", "CTR"]},
              "ASC_715": {"statements": ["BS", "PL", "OCI", "CASH", "AOCI"]}, "IAS_19_DC": {"statements": ["BS", "PL", "CASH"]},
              "TECHNICAL_PROVISIONS": {"statements": [], "note": "a funding basis: never a basis for a sponsor accounting worksheet"}},
    "plan_a": {
        "entity": "Mercia Clearing Bank plc (sponsor of Mercia Staff Plan A)", "plan_type": "DB", "currency": "GBP",
        "ias19_bridge": bridge_block(pa),
        "tp_closing": {"assets": s(tp.A1), "technical_provisions": s(tp.L1), "deficit": s(tp.S1)},
        "actual_return_net_of_investment_costs": s(pa.meta["actual_return"]),
        "asset_flows": flows,
        "contributions_split": {"employer_regular": "96000", "employer_deficit": "350000", "member": "30000",
                                 "unpaid_at_period_end": {"employer": "8000", "member_withheld": "2500"},
                                 "note": "CH11 ledger: 12 x 8,000.00 employer regular (A-001a..A-012a), 12 x 2,500.00 member (A-001b..A-012b), deficit instalment 350,000.00 (A-DC01); March 2026 employer and member amounts unpaid at 31 March 2026"},
        "presentation_policy": {"member_contributions": "IAS 19 para 93(a) practical expedient: member contributions are a fixed percentage of pay, independent of years of service, so they reduce service cost in the period (SYNTHETIC policy)",
                                "operating_lines": ["CURRENT_SERVICE_COST_NET", "PAST_SERVICE_COST_AND_SETTLEMENT", "ADMINISTRATION_COSTS"],
                                "finance_lines": ["NET_INTEREST"],
                                "admin_costs": "IAS 19 para 130: administration costs other than the costs of managing plan assets are not deducted from the return on plan assets; recognised in profit or loss within operating expenses (SYNTHETIC policy)",
                                "net_interest": "presented within finance costs (SYNTHETIC IAS 1 policy; IAS 19 para 134 leaves the line item to the entity)"},
        "ceiling": {"opening_effect": "0", "scenarios": {"BASE_UNCONDITIONAL_REFUND": {"ceiling": "SURPLUS", "basis": "IFRIC 14 para 11(b) (CH13 synthetic deed clause)"},
                                                         "SENSITIVITY_NO_REFUND": {"ceiling": "0", "basis": "CH13 sensitivity: no unconditional refund right; reduction in future contributions nil because the MFR future-service contribution 96,000.00 exceeds the entity's future service cost 61,900.00 (IFRIC 14 paras 20-21)"}}},
        "next_year_illustration": {"period_start": "2026-04-01", "period_end": "2027-03-31", "opening_measurement_date": "2026-03-31",
                                    "discount_rate": "0.0595", "rate_note": "SYNTHETIC: the CH12 closing IAS 19 single equivalent rate 5.9493% rounded to 4 dp (the CH12 convention for an opening rate)",
                                    "scope": "opening-balance interest only (no cash flows), to show where interest on the effect of the ceiling belongs"},
        "asc715": {"expected_return_rate": "0.0650", "market_related_value": "FAIR_VALUE", "discount_rate": "0.0555",
                   "opening_aoci_net_loss": "612000", "opening_aoci_prior_service_cost": "0", "corridor_percent": "0.10",
                   "average_remaining_service_years": "12", "settlement_accounting": "NOT_TRIGGERED",
                   "settlement_note": "SYNTHETIC policy threshold: settlement accounting only when settlements in the year exceed service cost plus interest cost (45,000.00 < 74,860.00 + 256,813.96); the transfer-out's 7,360.00 gain stays in the net gain or loss",
                   "expected_return_note": "SYNTHETIC long-term rate, net of expected plan administration costs; applied to fair value (market-related value = fair value) with each external flow weighted from its own date by the CH12/CH13 convention",
                   "aoci_note": "SYNTHETIC opening unrecognised net loss carried in AOCI at 31 March 2025 (pre-tax)"},
        "frs102": {"entity": "Mercia Clearing Bank plc individual financial statements (SYNTHETIC: prepared under FRS 102)", "note": "Section 28 measurement of Plan A matches IAS 19 for this year: same discount rate rule (28.17), projected unit credit (28.18), net interest (28.23(b)), remeasurement in OCI (28.23(d)), surplus to the extent recoverable (28.22)"},
        "disclosure": {"closing_dbo_revalued": s(base), "sensitivity_dbo": sens,
                       "sensitivity_methods": "full revaluation through the CH10 engine via CH14 scenarios: nominal gilt curve (and so the IAS 19 curve) shifted in parallel; CPI forwards shifted in parallel with LPI caps and floors re-applied; longevity = CH10 IAS 19 basis with the technical-provisions mortality (one-year age setback, roughly one extra year of life expectancy)",
                       "cash_flows": c12fx["drift_study"]["cash_flows"], "cash_flow_times": c12fx["drift_study"]["cash_flow_times"],
                       "single_equivalent_rate": c12fx["drift_study"]["flat_rate"],
                       "maturity_buckets": [["WITHIN_1_YEAR", 0, 0], ["YEARS_2_TO_5", 1, 4], ["YEARS_6_TO_10", 5, 9], ["YEARS_11_TO_20", 10, 19], ["OVER_20_YEARS", 20, 200]],
                       "expected_employer_contributions_next_year": "96000",
                       "expected_contributions_note": "schedule of contributions in force: 8,000.00 a month; any revised recovery plan following the 31 March 2026 valuation (technical provisions deficit 134,238.86) not yet agreed at the reporting date (SYNTHETIC)"}},
    "mldb": {"entity": "Mercia Clearing Bank plc (Mercia Legacy DB Plan, closed to accrual)", "plan_type": "DB", "currency": "GBP",
             "ias19_bridge": bridge_block(ml),
             "recovery_plan": {"agreed_at": "2026-03-31", "discount_rate": "0.0590",
                               "rate_note": "SYNTHETIC MLDB closing IAS 19 discount rate used only to present-value the committed contributions",
                               "instalments": [{"date": "2026-09-30", "amount": "32000"}, {"date": "2027-09-30", "amount": "32000"}, {"date": "2028-09-30", "amount": "32000"}],
                               "note": "SYNTHETIC: recovery plan agreed with the trustees at the 31 March 2026 valuation (technical provisions deficit 91,833.76)"},
             "scenarios": {"UNCONDITIONAL_REFUND": {"refund_right": "UNCONDITIONAL", "basis": "IFRIC 14 para 11(b) style right on gradual settlement (SYNTHETIC)"},
                           "NO_REFUND": {"refund_right": "NONE", "basis": "trustees hold a unilateral power over surplus (SYNTHETIC); plan closed, so no future service cost and no reduction in contributions (IFRIC 14 para 16 ff.)"}},
             "opening_effect": "0"},
    "aurelia": {"entity": "Aurelia Holdings plc (group; presentation currency GBP)",
                "AUK": bridge_block(au["AUK"]), "ACE_EUR": bridge_block(au["ACE_EUR"]), "ACE_GBP": bridge_block(au["ACE_GBP"]),
                "fx": c12fx["aurelia"]["fx"], "offset_right": False,
                "offset_note": "no legally enforceable right to use the ACE surplus to settle AUK obligations (IAS 19 para 131): present gross",
                "ace_local_year_end": "2025-12-31",
                "ace_local_measurement_31_dec_2025": {"assets_eur": "71840000", "dbo_eur": "68150000",
                                                      "note": "SYNTHETIC ACE statutory year-end figures (31 December); valid for ACE's local accounts, not for the 31 March 2026 group worksheet (IFRS 10 B92-B93)"}},
    "northbridge": {"entity": "Northbridge Retail Bank plc", "plan_type": "DC", "currency": "GBP",
                    "contributions_due_for_service": "1284000", "opening_accrual": "101500", "contributions_paid": "1278500",
                    "note": "SYNTHETIC: employer DC contributions due for service in FY2025/26; March 2025 contributions 101,500.00 (accrued at 31 March 2025) and March 2026 contributions 107,000.00 (paid 15 April 2026) are each paid in the following month",
                    "rule": "IAS 19 paras 50-53: contributions payable for service are expensed, with an accrual for unpaid amounts; there is no obligation, plan asset, net interest or remeasurement, so a DB worksheet is refused with INAPPLICABLE_DC_PLAN"},
    "estimate_panel": {"source": "CH15-1.0.0 obligation estimate (roll-forward proxy, status ESTIMATED)", "amount": "4805043.59",
                       "note": "a dashboard estimate on the technical-provisions measurement path: never a statutory measurement"},
    "planted_bugs": {"a": "technical provisions deficit (-134,238.86) placed on the IAS 19 balance sheet instead of the IAS 19 net surplus (+340,152.41)",
                     "b": "remeasurements (return on plan assets excluding interest and all actuarial gains) routed to profit or loss instead of OCI",
                     "c": "Aurelia ACE translated without a separate translation-reserve line: the 119,356.00 exchange difference folded into remeasurements"},
}
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(fx, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("wrote", OUT, OUT.stat().st_size)
