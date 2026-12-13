#!/usr/bin/env python3
"""Build code/ch15_stale_observations/fixture_ch15.json (CH15-1.0.0). Deterministic: re-running reproduces the file byte for byte."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "code" / "ch15_stale_observations" / "fixture_ch15.json"

UK_HOLIDAYS = ["2024-12-25", "2024-12-26", "2025-01-01", "2025-04-18", "2025-04-21", "2025-05-05", "2025-05-26",
               "2025-08-25", "2025-12-25", "2025-12-26", "2026-01-01", "2026-04-03", "2026-04-06", "2026-05-04",
               "2026-05-25", "2026-08-31", "2026-12-25", "2026-12-28"]
TARGET_HOLIDAYS = ["2024-12-25", "2024-12-26", "2025-01-01", "2025-04-18", "2025-04-21", "2025-05-01", "2025-12-25",
                   "2025-12-26", "2026-01-01", "2026-04-03", "2026-04-06", "2026-05-01", "2026-12-25", "2026-12-26"]

fixture = {
    "fixture_id": "CH15-1.0.0",
    "created": "2026-12-12",
    "description": "Chapter 15 stale observations: mixed-freshness dashboard inputs, freshness ledger, daily proxy and its errors",
    "synthetic_label": "SYNTHETIC: every lag, freshness threshold, proxy beta, index return, uncertainty band, receipt date and signing date in this file is invented for teaching. Statutory deadlines are cited only as context (Pensions Act 2004 s224; SI 2005/3377 reg 7).",
    "consumes": {"CH11-1.0.0": "Plan A closing net assets 4,650,000.00; private-markets NAV history and late NAV 529,700.00",
                 "CH12-1.0.0": "Plan A technical provisions opening 5,066,309.60, expected closing 5,216,999.39, PV01 10,483.29, IE01 1,700.82, convexity 24,384.00 for 40 bp; certified closing 4,784,238.86",
                 "CH13-1.0.0": "Aurelia AUK and ACE closing assets and obligations at 31 March 2026",
                 "CH14-1.0.0": "Plan A technical-provisions sensitivities at 31 March 2026 and full revaluation engine"},
    "calendars": {
        "UK": {"label": "England and Wales bank holidays (GOV.UK) plus weekends", "holidays": UK_HOLIDAYS},
        "TARGET": {"label": "TARGET closing days (ECB) plus weekends", "holidays": TARGET_HOLIDAYS},
    },
    "sla_classes": {
        "DAILY_MARKET": {"unit": "BUSINESS_DAYS", "fresh": 0, "aging": 1, "stale": 5, "note": "end-of-day market prices and curves"},
        "DAILY_NAV": {"unit": "BUSINESS_DAYS", "fresh": 1, "aging": 2, "stale": 5, "note": "daily-dealing pooled-fund NAVs and evaluated bond prices"},
        "CUSTODIAN_CASH": {"unit": "BUSINESS_DAYS", "fresh": 2, "aging": 3, "stale": 5, "note": "custodian cash and settlements, T+2 statement"},
        "QUARTERLY_NAV": {"unit": "CALENDAR_DAYS", "fresh": 31, "aging": 62, "stale": 123, "note": "manager NAV for a quarterly-valued Level 3 fund"},
        "MONTHLY_VALUATION": {"unit": "CALENDAR_DAYS", "fresh": 31, "aging": 45, "stale": 92, "note": "independent monthly property valuation"},
        "UNIT_PRICE": {"unit": "BUSINESS_DAYS", "fresh": 0, "aging": 0, "stale": 1, "note": "member-facing daily unit price"},
        "ACTUARIAL_ANCHOR": {"unit": "CALENDAR_DAYS", "fresh": 92, "aging": 366, "stale": 456, "note": "last actuarial figure used as the anchor of a roll-forward"},
        "CENSUS": {"unit": "CALENDAR_DAYS", "fresh": 92, "aging": 366, "stale": 1096, "note": "membership data extract"},
        "ASSUMPTION_VINTAGE": {"unit": "CALENDAR_DAYS", "fresh": 366, "aging": 731, "stale": 1096, "note": "date the demographic basis was last set (reported as basis vintage, not as an observation)"},
    },
    "policy": {
        "materiality": "0.05",
        "materiality_note": "SYNTHETIC: an input is material to a ratio when it is 5% or more of the numerator or of the denominator",
        "estimate_display_rounding": "1000",
        "estimate_display_note": "SYNTHETIC: an estimated money figure is displayed to the nearest 1,000 with its band; pence imply precision the estimate does not have",
        "publication_lag_business_days": 2,
        "proxy_tolerance_share": "0.0025",
        "proxy_tolerance_note": "SYNTHETIC: a daily proxy is inside its validity range while its error against full revaluation is under 0.25% of the obligation",
        "rebalancing_band": {"asset": "PRIVATE", "low": "0.08", "high": "0.12", "note": "SYNTHETIC strategic range for the private-markets sleeve"},
    },
    "plan_a": {
        "label": "Mercia Staff Plan A (sponsor Mercia Clearing Bank plc) - SYNTHETIC",
        "dashboard": {"as_at": "2026-03-31", "publication": "2026-04-02"},
        "assets": [
            {"id": "F-EQ", "label": "Listed equities (Level 1)", "class": "EQUITIES", "value": "1200000", "sla": "DAILY_MARKET", "calendar": "UK", "measured": "2026-03-31", "received": "2026-03-31", "status": "OBSERVED"},
            {"id": "F-GILT", "label": "Gilts (Level 1)", "class": "GILTS", "value": "1020000", "sla": "DAILY_MARKET", "calendar": "UK", "measured": "2026-03-31", "received": "2026-03-31", "status": "OBSERVED"},
            {"id": "F-LDI", "label": "LDI pooled fund (Level 2, daily NAV)", "class": "LDI", "value": "820000", "sla": "DAILY_NAV", "calendar": "UK", "measured": "2026-03-31", "received": "2026-04-01", "status": "OBSERVED"},
            {"id": "F-CRED", "label": "Investment-grade credit (Level 2, evaluated prices)", "class": "CREDIT", "value": "945600", "sla": "DAILY_NAV", "calendar": "UK", "measured": "2026-03-31", "received": "2026-04-01", "status": "OBSERVED"},
            {"id": "F-PM", "label": "Private markets fund I (Level 3, 31 Dec NAV rolled forward for cash flows)", "class": "PRIVATE", "value": "542000", "sla": "QUARTERLY_NAV", "calendar": "UK", "measured": "2025-12-31", "received": "2026-02-25", "status": "ESTIMATED"},
            {"id": "F-CASH", "label": "Cash, accruals, pending settlements and net current assets", "class": "CASH", "value": "122400", "sla": "CUSTODIAN_CASH", "calendar": "UK", "measured": "2026-03-31", "received": "2026-04-02", "status": "OBSERVED"},
        ],
        "liability_inputs": [
            {"id": "L-CURVE", "label": "Nominal gilt and RPI curves (31 March 2026 close)", "sla": "DAILY_MARKET", "calendar": "UK", "measured": "2026-03-31", "received": "2026-03-31", "status": "OBSERVED", "weight": "1"},
            {"id": "L-ANCHOR", "label": "Technical provisions at 31 March 2025 (actuarial figure; roll-forward anchor)", "sla": "ACTUARIAL_ANCHOR", "calendar": "UK", "measured": "2025-03-31", "received": "2025-06-27", "status": "OBSERVED", "weight": "1", "value": "5066309.60"},
            {"id": "L-CENSUS", "label": "Membership data extract used by the anchor", "sla": "CENSUS", "calendar": "UK", "measured": "2025-03-31", "received": "2025-05-15", "status": "OBSERVED", "weight": "1"},
            {"id": "L-MORT", "label": "Demographic (mortality) basis last set", "sla": "ASSUMPTION_VINTAGE", "calendar": "UK", "measured": "2023-03-31", "received": "2023-06-30", "status": "OBSERVED", "weight": "1", "kind": "ASSUMPTION"},
        ],
        "private_markets": {
            "fund": "PM-FUND-I (SYNTHETIC infrastructure and private credit fund; as CH11-1.0.0)",
            "nav_history": [
                {"nav_date": "2024-12-31", "nav": "481000", "received": "2025-02-26"},
                {"nav_date": "2025-03-31", "nav": "495000", "received": "2025-06-18"},
                {"nav_date": "2025-06-30", "nav": "518000", "received": "2025-08-27"},
                {"nav_date": "2025-09-30", "nav": "510000", "received": "2025-11-26"},
                {"nav_date": "2025-12-31", "nav": "520000", "received": "2026-02-25"},
                {"nav_date": "2026-03-31", "nav": "529700", "received": "2026-06-20"},
            ],
            "cash_flows": [
                {"date": "2025-05-20", "kind": "CAPITAL_CALL", "amount": "20000"},
                {"date": "2025-09-10", "kind": "DISTRIBUTION", "amount": "10000"},
                {"date": "2026-02-15", "kind": "CAPITAL_CALL", "amount": "30000"},
                {"date": "2026-03-12", "kind": "DISTRIBUTION", "amount": "8000"},
            ],
            "proxy": {"index": "SYNTHETIC listed infrastructure and private-credit proxy index", "beta": "0.65",
                      "index_return_q1_2026": "-0.03", "idiosyncratic_sigma_quarter": "0.02", "z": "1.645",
                      "note": "SYNTHETIC public-market proxy: adjustment = beta x index return over the lag; band = z x sigma x rolled NAV (90% two-sided under a normal approximation)"},
        },
        "obligation_proxy": {
            "basis": "TECHNICAL_PROVISIONS",
            "anchor_date": "2025-03-31", "anchor_value": "5066309.60",
            "expected_closing": "5216999.39",
            "expected_note": "CH12-1.0.0 expected closing = opening + service cost 121,390.00 + interest 259,509.79 - benefits 171,300.00 - transfer 45,000.00 - transfer release 13,910.00; accrued straight-line by month (SYNTHETIC simplification)",
            "pv01": "10483.29", "ie01": "1700.82", "convexity_per_bp2": "15.24",
            "band_share_per_year": "0.005",
            "band_note": "SYNTHETIC: half-width = 0.5% of the proxy for each year elapsed since the anchor",
            "month_ends": ["2025-04-30", "2025-05-31", "2025-06-30", "2025-07-31", "2025-08-31", "2025-09-30",
                           "2025-10-31", "2025-11-30", "2025-12-31", "2026-01-31", "2026-02-28", "2026-03-31"],
            "nominal_bp_cumulative": [5, 12, 8, 15, 22, 30, 26, 20, 28, 45, 50, 40],
            "inflation_bp_cumulative": [0, -2, -3, -5, -4, -6, -8, -7, -9, -12, -11, -10],
            "path_note": "SYNTHETIC month-end path of the change in nominal and RPI curve levels since 31 March 2025; end point equals CH12's +40 bp / -10 bp",
        },
        "certified_valuation": {"effective_date": "2026-03-31", "technical_provisions": "4784238.86",
                                "signed": "2026-09-30", "received": "2026-09-30", "signatory": "Scheme Actuary (SYNTHETIC)",
                                "experience_from_ch12": "-21022.50"},
        "asset_month_ends": {"2025-03-31": "4176894", "2025-04-30": "4228241.73", "2025-05-31": "4263292.66", "2025-06-30": "4175051.20",
                             "2025-07-31": "4238901.97", "2025-08-31": "4220560.38", "2025-09-30": "4175650.34", "2025-10-31": "4222807.49",
                             "2025-11-30": "4283151.79", "2025-12-31": "4674861.39", "2026-01-31": "4591938.88", "2026-02-28": "4565612.25",
                             "2026-03-31": "4650000"},
        "stress": {"from": "2025-12-31", "to": "2026-03-31", "index_return": "-0.20", "public_sleeve_return": "-0.10",
                   "recovery_index_return": "0.20", "recovery_public_sleeve_return": "0.10",
                   "note": "SYNTHETIC drawdown and recovery applied to 31 March 2026 holdings; obligation held at the certified figure so that only the asset date differs"},
        "april_2026_daily": {
            "dates": ["2026-04-01", "2026-04-02", "2026-04-07", "2026-04-08", "2026-04-09", "2026-04-10", "2026-04-13", "2026-04-14",
                      "2026-04-15", "2026-04-16", "2026-04-17", "2026-04-20", "2026-04-21", "2026-04-22", "2026-04-23", "2026-04-24",
                      "2026-04-27", "2026-04-28", "2026-04-29", "2026-04-30"],
            "nominal_bp_cumulative": [2, -3, -6, -4, 1, 5, 9, 7, 12, 15, 11, 8, 4, 10, 14, 18, 22, 19, 16, 18],
            "note": "SYNTHETIC daily parallel change in nominal gilt yields since 31 March 2026 (UK business days only)"},
        "boundary_shocks_bp": [-150, -100, -50, -25, 25, 50, 100, 150],
    },
    "volatility_illustration": {
        "label": "SYNTHETIC stylised sleeve for the smoothing illustration (not Plan A's fund)",
        "months": 24, "beta": "0.65", "alpha_monthly": "0.0035", "public_beta": "0.5", "public_alpha_monthly": "0.003",
        "index_monthly_returns": ["0.021", "-0.012", "0.015", "0.008", "-0.031", "0.024", "0.011", "-0.006", "0.019", "-0.044", "-0.038", "0.027",
                                  "0.016", "0.009", "-0.014", "0.022", "0.005", "-0.019", "0.031", "0.012", "-0.008", "-0.020", "-0.025", "0.015"],
        "reporting": "quarter-end NAV reported one quarter late and forward-filled between reports",
    },
    "mldb": {
        "label": "Mercia Legacy DB Plan five-member extract (CH10 exam data) - SYNTHETIC",
        "valuation_date": "2026-03-31", "assets": "820000", "assets_sla": "QUARTERLY_NAV",
        "technical_provisions": "911833.76", "tp_without_M2004": "694498.17",
        "events": [{"member": "M-2004", "event": "DEATH", "event_date": "2026-04-02", "received": "2026-04-20",
                    "dependant_data": "UNAVAILABLE", "note": "spouse's pension entitlement not yet confirmed by the administrator (SYNTHETIC)"}],
        "dashboards": [{"as_at": "2026-03-31", "known_at": "2026-04-15"}, {"as_at": "2026-04-30", "known_at": "2026-05-05"}],
    },
    "aurelia": {
        "label": "Aurelia Holdings group dashboard - SYNTHETIC",
        "dashboard": {"as_at": "2026-05-01"},
        "plans": {
            "AUK": {"currency": "GBP", "calendar": "UK", "assets": {"2026-04-30": "39410000", "2026-05-01": "39560000"},
                    "obligation_estimate": {"2026-04-30": "41380000", "2026-05-01": "41420000"}},
            "ACE": {"currency": "EUR", "calendar": "TARGET", "assets": {"2026-04-30": "72510000", "2026-05-04": "72640000"},
                    "obligation_estimate": {"2026-04-30": "69050000", "2026-05-04": "69120000"}},
        },
        "fx_eur_per_gbp": {"2026-04-30": {"rate": "1.1530", "source": "SYNTHETIC ECB-derived reference (ECB publishes on TARGET working days)"},
                           "2026-05-01": {"rate": "1.1580", "source": "SYNTHETIC London 4pm market rate (no ECB reference rate: TARGET closing day)"},
                           "2026-05-04": {"rate": "1.1565", "source": "SYNTHETIC ECB-derived reference (UK bank holiday)"}},
    },
    "northbridge": {
        "label": "Northbridge Retail Bank DC arrangement - SYNTHETIC property fund",
        "fund": {"id": "NPF", "name": "NB Property Fund", "units_in_issue": "8000000", "price_28feb": "1.8000",
                 "price_31mar_published": "1.8000", "last_property_valuation": "2026-02-28", "valuation_sla": "MONTHLY_VALUATION",
                 "unit_price_sla": "UNIT_PRICE", "proxy_index_march": "-0.06", "beta": "0.70", "sigma_month": "0.015", "z": "1.645",
                 "significant_event_threshold": "0.02",
                 "significant_event_note": "SYNTHETIC: an estimated move of 2% or more since the last property valuation is treated as a significant event (cf. FCA COLL 6.3.6G(1) fair value price)"},
        "switch": {"member": "NB-M03", "date": "2026-03-31", "units_out": "25000", "into": "PRF"},
    },
}

if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(fixture, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", OUT)
