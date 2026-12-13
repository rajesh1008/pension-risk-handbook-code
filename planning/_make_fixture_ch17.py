#!/usr/bin/env python3
"""Build code/ch17_liquidity_contributions/fixture_ch17.json (CH17-1.0.0).

Pins the Chapter 14 collateral policy and waterfall, the Chapter 11 private-markets NAV, the Chapter 13/16 Plan A and
MLDB cash flows, and adds the SYNTHETIC Chapter 17 liquidity, settlement and contribution-schedule inputs.
Deterministic: re-running it reproduces the file byte for byte."""
import json
import sys
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch14_hedge_effectiveness import hedge_effectiveness as he  # noqa: E402

OUT = ROOT / "code/ch17_liquidity_contributions/fixture_ch17.json"
c14 = he.load()
F14 = json.loads((ROOT / "code/ch14_hedge_effectiveness/fixture_ch14.json").read_text(encoding="utf-8"))
F16 = json.loads((ROOT / "code/ch16_accounting_presentation/fixture_ch16.json").read_text(encoding="utf-8"))


def s(x) -> str:
    return format(D(x), "f")


def q2(x) -> str:
    return s(D(x).quantize(D("0.01")))


pa14 = F14["plan_a"]
calls = {str(bp): q2(he.recap_call(c14, bp)["call"]) for bp in (100, 250)}
wf250 = he.waterfall(c14, 250)

fixture = {
    "fixture_id": "CH17-1.0.0",
    "created": "2026-12-12",
    "description": "SYNTHETIC liquidity-ladder and contribution-schedule inputs for Chapter 17: Plan A's settlement-aware cash ladder for FY2026/27 and a collateral stress week reusing the Chapter 14 LDI fund, recapitalisation call and waterfall; the Mercia Legacy DB Plan recovery plan under a covenant stress; Aurelia's cross-border contribution sweep across two holiday calendars; and Northbridge's DC remittance deadlines",
    "evidence_label": "SYNTHETIC teaching fixture; statutory references verified 12 December 2026 (scope register section 26)",
    "synthetic_label": "SYNTHETIC: every amount, date, rate, time, policy and calendar in this fixture is invented for teaching",
    "consumes": ["CH11-1.0.0", "CH13-1.0.0", "CH14-1.0.0", "CH16-1.0.0"],
    "conventions": {
        "currency": "GBP",
        "money_rounding": "ROUND_HALF_UP to 0.01 at presentation only",
        "sale_rounding": "sales are sized in whole thousands of pounds, rounded up",
        "settlement_days": {"CASH": 0, "MMF": 0, "GILT": 1, "CREDIT": 2, "EQUITY": 2, "FX_SPOT": 2},
        "decision_lag_days": {"CASH": 0, "MMF": 0, "GILT": 0, "CREDIT": 0, "EQUITY": 1},
        "settlement_note": "UK gilts T+1, UK equities T+2 until the UK move to T+1 on 11 October 2027, money-market instruments T+0 (Clearstream UK market profile; FCA T+1 page). Credit set to T+2 and the equity decision lag of one day reproduce the Chapter 14 waterfall day counts (1, 2, 3). SYNTHETIC lab convention",
        "settlement_time": "10:00",
        "fx_spot_rule": "each counted day must be a business day in both currencies' calendars (SYNTHETIC simplification of market practice)",
        "calendar_note": "Holiday lists are fixture inputs assumed for teaching; they were not verified against a primary source in this checkpoint",
    },
    "calendars": {
        "GB": ["2026-01-01", "2026-04-03", "2026-04-06", "2026-05-04", "2026-05-25", "2026-08-31", "2026-12-25", "2026-12-28",
               "2027-01-01", "2027-03-26", "2027-03-29", "2027-05-03", "2027-05-31"],
        "TARGET": ["2026-01-01", "2026-04-03", "2026-04-06", "2026-05-01", "2026-12-25", "2026-12-26",
                   "2027-01-01", "2027-03-26", "2027-03-29", "2027-05-01"],
    },
    "plan_a": {
        "name": "Mercia Staff Plan A",
        "sponsor": "Mercia Clearing Bank plc",
        "pinned": {"ias19_assets": "4650000.00", "ias19_dbo": "4309847.59", "ias19_surplus": "340152.41",
                   "tp_liability": "4784238.86", "tp_deficit": "134238.86", "private_final_nav": "529700.00",
                   "private_rolled_nav": "542000.00", "ch14_call_100bp": calls["100"], "ch14_call_250bp": calls["250"],
                   "ch14_available_250bp_5d": q2(wf250["available"])},
        "fy2025_26_cash": {"employer_regular": "96000", "employer_deficit": "350000", "members": "30000",
                           "pensions": "171300", "transfer_out": "45000", "admin": "18000",
                           "source": "CH16-1.0.0 / CH13-1.0.0 Plan A IAS 19 bridge (benefits paid 216,300 = 171,300 pensions + 45,000 transfer out)"},
        "tiers": {
            "T1": {"label": "same-day cash (custody cash and trustee bank); value T+0", "items": [
                {"id": "C-CUSTODY", "amount": "85000", "label": "custody cash (CH11 C-CASH)"},
                {"id": "O-BANK", "amount": "42000", "label": "trustee bank account (CH11 O-BANK)"}]},
            "T2": {"label": "unencumbered gilts; trade T, value T+1", "ids": ["G-10", "G-20", "ILG-30"], "kind": "GILT", "haircut": "0"},
            "T3": {"label": "liquid credit (T+2, 2% stressed dealing cost) and listed equities (decision 1 day + T+2)",
                   "parts": [{"ids": ["C-10", "C-20"], "kind": "CREDIT", "haircut": "0.02"},
                             {"ids": ["EQ"], "kind": "EQUITY", "haircut": "0.01"}]},
            "T4": {"label": "private markets fund; quarterly redemption, 90 days' notice, manager may gate", "ids": ["PM"],
                   "value": "529700.00", "notice_days": 90, "dealing": "quarterly", "gated": True},
            "encumbered": {"label": "gilts held inside the leveraged LDI fund and financed by repo; not available to the trustees",
                           "ids": ["L-15", "L-25"]},
        },
        "schedule": {
            "employer_regular_monthly": "8000", "members_monthly": "2500",
            "due_rule": "contributions for a month are due by the 19th of the following month (schedule of contributions, SYNTHETIC); member deductions by the 22nd under reg. 16 if paid electronically",
            "sponsor_pays_on_day": 15,
            "march_2026_payable": {"employer": "8000", "members": "2500", "paid": "2026-04-15"},
        },
        "recovery_plan": {
            "status": "PENDING",
            "note": "SYNTHETIC revised recovery plan under negotiation after the 31 March 2026 valuation; reg. 8(1) requires it within 15 months of the effective date, i.e. by 30 June 2027",
            "valuation_date": "2026-03-31", "deficit": "134238.86", "discount_rate": "0.0480",
            "instalments": [{"date": "2026-10-31", "amount": "48500"}, {"date": "2027-10-31", "amount": "48500"},
                            {"date": "2028-10-31", "amount": "48500"}],
        },
        "payroll": {"monthly": "14275.00", "day": 28, "cutoff": "16:00", "label": "monthly pension payroll; 12 x 14,275.00 = 171,300.00"},
        "admin": {"monthly": "1500.00", "day": 15},
        "income": [
            {"id": "G-10", "amount": "6400.00", "dates": ["2026-06-07", "2026-12-07"], "label": "4.00% semi-annual on 320,000"},
            {"id": "G-20", "amount": "6375.00", "dates": ["2026-07-22", "2027-01-22"], "label": "4.25% semi-annual on 300,000"},
            {"id": "ILG-30", "amount": "1250.00", "dates": ["2026-09-22", "2027-03-22"], "label": "0.625% real semi-annual on 400,000, indexation ignored"},
            {"id": "C-10", "amount": "12500.00", "dates": ["2026-05-15", "2026-11-15"], "label": "5.00% semi-annual on 500,000"},
            {"id": "C-20", "amount": "11697.00", "dates": ["2026-06-30", "2026-12-31"], "label": "5.25% semi-annual on 445,600"},
            {"id": "EQ", "amount": "9000.00", "dates": ["2026-06-30", "2026-09-30", "2026-12-31", "2027-03-31"], "label": "3.0% a year on 1,200,000, quarterly"},
        ],
        "private_capital_call": {"date": "2027-01-15", "amount": "25000.00", "undrawn_commitment": "60000.00"},
        "fy": {"start": "2026-04-01", "end": "2027-03-31"},
        "opening_tier1": "127000.00",
        "stress_week": {
            "label": "SYNTHETIC stress week: gilt yields rise 100 bp on Monday, a further 75 bp on Tuesday and 75 bp on Thursday",
            "window": ["2026-10-26", "2026-10-30"],
            "opening_tier1": "127000.00",
            "path": [{"date": "2026-10-26", "cum_bp": 100}, {"date": "2026-10-27", "cum_bp": 175}, {"date": "2026-10-29", "cum_bp": 250}],
            "call_issue_time": "09:00", "call_cutoff": "14:00", "normal_terms_days": pa14["call_deadline_days"],
            "decision_time": "09:30",
            "sponsor": {"id": "RP-2026-EARLY", "amount": "48500.00", "promised_date": "2026-10-26", "promised_time": "12:00",
                        "actual_date": "2026-10-27", "actual_time": "10:30",
                        "label": "Plan A recovery-plan instalment due 31 October 2026 (value 30 October), brought forward at the trustees' request; promised for Monday noon, credited Tuesday 10:30"},
            "payroll": {"date": "2026-10-28", "amount": "14275.00", "cutoff": "16:00"},
            "bridge_facility": {"label": "committed sponsor liquidity facility, same-day, SYNTHETIC", "limit": "100000.00"},
        },
    },
    "mldb": {
        "name": "Mercia Legacy DB Plan",
        "sponsor": "Mercia Clearing Bank plc",
        "pinned": {"assets": "820000.00", "ias19_dbo": "846647.12", "tp_liability": "911833.76", "tp_deficit": "91833.76",
                   "benefits_fy2025_26": "28500.00", "pv_recovery_plan": "88175.38"},
        "instruments": [{"id": "M-10", "value": "197300", "kind": "GILT", "coupon": "4192.63", "dates": ["2026-06-07", "2026-12-07"]},
                        {"id": "M-15", "value": "622700", "kind": "GILT", "coupon": "14010.75", "dates": ["2026-07-22", "2027-01-22"]}],
        "opening_cash": "0.00",
        "payroll": {"monthly": "2375.00", "day": 28, "cutoff": "16:00"},
        "recovery_plan": F16["mldb"]["recovery_plan"],
        "covenant": {
            "label": "SYNTHETIC: Mercia Treasury's annual cash allocation for pension contributions under the bank's capital plan",
            "budget_base": "600000.00", "budget_stress": "150000.00", "threshold": "1.00",
            "stress_proposal": {"defer": "2026-09-30", "to": "2027-06-30",
                                "label": "under the capital-stress plan the bank asks to move the MLDB 30 September 2026 instalment to 30 June 2027"},
        },
    },
    "aurelia": {
        "name": "Aurelia Holdings",
        "plan": "AUK (GBP plan)",
        "annual_contributions_gbp": "1500000.00",
        "monthly_gbp": "125000.00",
        "eur_per_gbp": "1.1500",
        "due_date": "2026-05-05",
        "trade_date": "2026-04-30",
        "label": "group treasury holds euros; it buys pounds spot on Thursday 30 April 2026 to pay AUK's May contribution due Tuesday 5 May",
    },
    "northbridge": {
        "name": "Northbridge Retail Bank",
        "plan": "NB-DC",
        "kind": "DC",
        "monthly_total": "107000.00",
        "member_share": "0.40",
        "electronic": True,
        "march_2026": {"amount": "107000.00", "paid": "2026-04-15"},
        "remit_day": 15,
        "incident": {"month": "2026-10", "paid": "2026-11-23", "label": "payroll bureau change: October 2026 remittance sent on Monday 23 November"},
    },
    "advanced_case": {"label": "Part-plan advanced case 'A better funded plan still misses a cash call' (toc ledger)",
                      "assets": ["95", "92"], "liabilities": ["100", "94"], "cash": "2", "call": "5", "sale": "4"},
}

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(fixture, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("wrote", OUT)
