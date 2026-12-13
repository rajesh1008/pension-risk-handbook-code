#!/usr/bin/env python3
"""Build code/ch18_composite_dashboard/fixture_ch18.json (CH18-1.0.0).

Pins verified outputs of the live Chapter 13-17 engines (Plan A, MLDB, Aurelia, Northbridge) at the group
reporting date 31 March 2026 and adds the SYNTHETIC Chapter 18 dashboard policy: RAG thresholds, hedge
targets, freshness rows for plans that Chapter 15 did not cover, the Northbridge DC governance inputs and the
audience view contracts. Deterministic: re-running it reproduces the file byte for byte."""
import json
import sys
from datetime import date
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch14_hedge_effectiveness import hedge_effectiveness as he  # noqa: E402
from ch15_stale_observations import stale_observations as st  # noqa: E402
from ch16_accounting_presentation import accounting_worksheet as aw  # noqa: E402
from ch17_liquidity_contributions import liquidity_contributions as lc  # noqa: E402

OUT = ROOT / "code/ch18_composite_dashboard/fixture_ch18.json"


def q2(x) -> str:
    return format(D(x).quantize(D("0.01")), "f")


def q4(x) -> str:
    return format(D(x).quantize(D("0.0001")), "f")


c14, c15, c16, c17 = he.load(), st.load(), aw.load(), lc.load()
F14 = json.loads((ROOT / "code/ch14_hedge_effectiveness/fixture_ch14.json").read_text(encoding="utf-8"))
F16 = json.loads((ROOT / "code/ch16_accounting_presentation/fixture_ch16.json").read_text(encoding="utf-8"))
F17 = json.loads((ROOT / "code/ch17_liquidity_contributions/fixture_ch17.json").read_text(encoding="utf-8"))

# ---------------------------------------------------------------- Plan A
pa_tp = he.hedge_ratios(c14, "PLAN_A", "TECHNICAL_PROVISIONS")
pa_ias = he.hedge_ratios(c14, "PLAN_A", "ACCOUNTING_IAS19")
pa_view = aw.statement_view(aw.ias19_worksheet(c16))
rec250 = lc.ch14_reconciliation(c17, 250)
call100 = he.recap_call(c14, 100)["call"]
rows = st.plan_a_ledger(c15)
badge15 = st.composite_badge(rows)
vintage_ids = {v[0] for v in badge15["vintages"]}
classes = {"EQUITIES": "1200000.00", "GILTS": "1020000.00", "LDI": "820000.00", "CREDIT": "945600.00",
           "PRIVATE": "542000.00", "CASH_ACCRUED": "140050.00", "PENDING": "-20000.00", "OTHER_NET": "2350.00"}
assert sum(D(v) for v in classes.values()) == D("4650000")
t1 = sum(D(i["amount"]) for i in F17["plan_a"]["tiers"]["T1"]["items"])
plan_a = {
    "name": "Mercia Staff Plan A", "group": "MERCIA", "sponsor": "Mercia Clearing Bank plc", "plan_type": "DB",
    "currency": "GBP", "measured": "2026-03-31", "leveraged_ldi": True,
    "bases": {"IAS_19": {"assets": "4650000.00", "liability": "4309847.59"},
              "TECHNICAL_PROVISIONS": {"assets": "4650000.00", "liability": q2(pa_tp["liability"])}},
    "asset_classes": classes,
    "liquidity_view": {"T1_same_day_cash": q2(t1), "T2_gilts": "1020000.00", "T3_credit": "945600.00",
                       "T3_equities": "1200000.00", "T4_private_markets_gated": "542000.00",
                       "LDI_fund_encumbered": "820000.00", "other_non_cash": q2(D("122400.00") - t1),
                       "note": "market values at 31 March 2026 by liquidity tier; other_non_cash = cash, accrued and other Chapter 11 lines (122,400.00) less same-day cash"},
    "hedge": {"basis": "TECHNICAL_PROVISIONS", "hedged_pv01": q4(pa_tp["asset_pv01"]), "liability_pv01": q4(pa_tp["liability_pv01"]),
              "target_pct": "80", "funded_basis_pct": q4(pa_tp["funded"]),
              "ias19_hedged_pv01": q4(pa_ias["asset_pv01"]), "ias19_liability_pv01": q4(pa_ias["liability_pv01"])},
    "ldi": {"headroom_bp": q2(he.headroom(c14)), "minimum_bp": "350", "target_bp": "450"},
    "liquidity_stress": {"same_day_cash": q2(t1), "call_100bp": q2(call100), "call_250bp": q2(rec250["call"]),
                         "usable_5d_250bp": q2(rec250["ch17_available_5d"]), "cut_off": "14:00",
                         "label": "policy stresses from Chapters 14 and 17 on the 31 March 2026 positions: +100 bp overnight (same day, 14:00 cut-off) and +250 bp (same day and five business days)"},
    "ias19_movement": {"opening": q2(pa_view["opening"]), "pl_charge": q2(pa_view["pl_total_charge"]),
                       "oci": q2(pa_view["oci_total"]), "contributions": q2(pa_view["contributions"]), "closing": q2(pa_view["closing"])},
    "freshness": [{"id": r["id"], "label": r["label"], "side": r["side"], "measured": str(r["measured"]),
                   "status": r["freshness"], "material": r["id"] in badge15["material_ids"], "vintage": r["id"] in vintage_ids,
                   "panel": "ASSETS" if r["side"] == "ASSET" else "LIABILITY"}
                  for r in rows],
}
assert D(pa_view["closing"]) == D("4650000.00") - D("4309847.59")

# ---------------------------------------------------------------- MLDB
m14 = he.mldb(c14)
mt = m14["TECHNICAL_PROVISIONS"]
tracker = lc.recovery_tracker(c17, stress=True)
mldb = {
    "name": "Mercia Legacy DB Plan", "group": "MERCIA", "sponsor": "Mercia Clearing Bank plc", "plan_type": "DB",
    "currency": "GBP", "measured": "2026-03-31", "leveraged_ldi": False,
    "bases": {"IAS_19": {"assets": "820000.00", "liability": "846647.12"},
              "TECHNICAL_PROVISIONS": {"assets": "820000.00", "liability": q2(mt["liability"])}},
    "hedge": {"basis": "TECHNICAL_PROVISIONS", "hedged_pv01": q4(mt["asset_pv01"]), "liability_pv01": q4(mt["liability_pv01"]),
              "target_pct": "100", "claimed_pct": "100", "claim_note": "the adviser's '100% hedged' is measured on the funded (assets) basis (Chapter 14)"},
    "covenant": {"status": tracker["status"], "deadline": str(tracker.get("revision_deadline", "2026-09-30")),
                 "label": "Chapter 17 covenant-affordability tracker under the capital-stress budget"},
    "freshness": [
        {"id": "M-ASSETS", "label": "MLDB gilt holdings (custodian)", "side": "ASSET", "measured": "2026-03-31", "status": "FRESH", "material": True, "panel": "ASSETS"},
        {"id": "M-TP", "label": "MLDB technical provisions (31 March 2026 valuation, draft)", "side": "LIABILITY", "measured": "2026-03-31", "status": "FRESH", "material": True, "panel": "LIABILITY"},
        {"id": "M-COV", "label": "Mercia Treasury contribution budget (capital plan)", "side": "COVENANT", "measured": "2026-02-28", "status": "AGING", "material": True, "panel": "COVENANT"},
    ],
}
mldb["covenant"]["detail"] = {k: (q4(v) if isinstance(v, D) else str(v)) for k, v in tracker.items() if not isinstance(v, (list, dict))}

# ---------------------------------------------------------------- Aurelia
au = F16["aurelia"]
a14 = he.aurelia(c14)
fx = au["fx"]
aurelia = {
    "AUK": {"name": "Aurelia UK Pension Plan", "group": "AURELIA", "sponsor": "Aurelia UK Bank Ltd", "plan_type": "DB",
            "currency": "GBP", "measured": "2026-03-31", "leveraged_ldi": False,
            "bases": {"IAS_19": {"assets": "39200000.00", "liability": "41350000.00"}},
            "hedge": {"basis": "IAS_19", "currency": "GBP", "hedged_pv01": q4(a14["AUK"]["asset_pv01"]), "liability_pv01": q4(a14["AUK"]["liability_pv01"]), "target_pct": "80"},
            "freshness": [{"id": "AUK-ASSETS", "label": "AUK custodian valuation", "side": "ASSET", "measured": "2026-03-31", "status": "FRESH", "material": True, "panel": "ASSETS"},
                          {"id": "AUK-DBO", "label": "AUK IAS 19 obligation (roll-forward, actuary)", "side": "LIABILITY", "measured": "2026-03-31", "status": "FRESH", "material": True, "panel": "LIABILITY"}]},
    "ACE": {"name": "Aurelia Continental Pension Plan", "group": "AURELIA", "sponsor": "Aurelia Continental SA", "plan_type": "DB",
            "currency": "EUR", "measured": "2026-03-31", "leveraged_ldi": False,
            "bases": {"IAS_19": {"assets": "72295600.00", "liability": "68900000.00"}},
            "local_31_dec_2025": {"measured": "2025-12-31", "assets": au["ace_local_measurement_31_dec_2025"]["assets_eur"] + ".00",
                                  "liability": au["ace_local_measurement_31_dec_2025"]["dbo_eur"] + ".00"},
            "hedge": {"basis": "IAS_19", "currency": "EUR", "hedged_pv01": q4(a14["ACE"]["asset_pv01"]), "liability_pv01": q4(a14["ACE"]["liability_pv01"]), "target_pct": "70"},
            "opening": {"assets": "70771213.00", "liability": "67088171.89"},
            "returns_eur": {"interest_income": "2530535.19", "excess_return": "-406148.19"},
            "freshness": [{"id": "ACE-ASSETS", "label": "ACE custodian valuation", "side": "ASSET", "measured": "2026-03-31", "status": "FRESH", "material": True, "panel": "ASSETS"},
                          {"id": "ACE-DBO", "label": "ACE IAS 19 obligation (rolled from 31 December 2025)", "side": "LIABILITY", "measured": "2026-03-31", "status": "FRESH", "material": True, "panel": "LIABILITY"},
                          {"id": "FX-EURGBP", "label": "EUR per GBP closing rate", "side": "FX", "measured": "2026-03-31", "status": "FRESH", "material": True, "panel": "FX"}]},
}
summ = aw.aurelia_summary(c16)
aurelia_group = {"opening_net_gbp": q2(summ["group"]["opening"]), "contributions_gbp": q2(summ["group"]["contributions"]),
                 "ctr_gbp": q2(summ["group"]["ctr"]), "closing_net_gbp": q2(summ["group"]["closing"]),
                 "ace_opening_gbp": q2(summ["ACE"]["opening"]), "ace_closing_gbp": q2(summ["ACE"]["closing"])}

# ---------------------------------------------------------------- Northbridge DC
nb = F17["northbridge"]
remit = []
for (y, m, paid) in ((2026, 1, "2026-02-13"), (2026, 2, "2026-03-13"), (2026, 3, None)):
    remit.append({"month": f"{y}-{m:02d}", "amount": nb["monthly_total"], "deadline": str(lc.nb_deadline(c17, y, m)), "paid": paid})
northbridge = {
    "name": "Northbridge DC Plan", "group": "NORTHBRIDGE", "sponsor": "Northbridge Retail Bank plc", "plan_type": "DC",
    "currency": "GBP", "measured": "2026-03-31",
    "contributions_fy": {"due": F16["northbridge"]["contributions_due_for_service"] + ".00", "paid": F16["northbridge"]["contributions_paid"] + ".00",
                         "opening_accrual": F16["northbridge"]["opening_accrual"] + ".00"},
    "remittances": remit,
    "unit_prices": [{"fund": "DEFAULT_LIFESTYLE", "label": "Default lifestyle fund (daily dealing)", "priced": "2026-03-31", "default": True, "members_share": "0.86"},
                    {"fund": "GLOBAL_EQUITY", "label": "Global equity index fund (daily dealing)", "priced": "2026-03-31", "default": False, "members_share": "0.11"},
                    {"fund": "UK_PROPERTY", "label": "UK property fund (daily dealing; valuation deferred)", "priced": "2026-03-25", "default": False, "members_share": "0.03"}],
    "member_funds": "18600000.00",
    "unit_price_policy": {"fresh_max_bd": 0, "aging_max_bd": 1, "label": "SYNTHETIC: daily-dealt fund prices older than one business day are STALE"},
    "default_oversight": {"last_review": "2025-09-30", "policy_months": 12, "charge_pct": "0.42",
                          "label": "SYNTHETIC committee policy: default arrangement reviewed at least every 12 months; charge shown for oversight only"},
}

fixture = {
    "fixture_id": "CH18-1.0.0",
    "created": "2026-12-12",
    "description": "SYNTHETIC composite (group) dashboard inputs for Chapter 18: verified outputs of Chapters 13-17 for Plan A, the Mercia Legacy DB Plan, Aurelia's GBP and EUR plans and Northbridge's DC plan at 31 March 2026, with the dashboard's RAG policy, audience view contracts and freshness rows",
    "evidence_label": "SYNTHETIC teaching fixture; governance references verified 12 December 2026 (scope register section 27)",
    "synthetic_label": "SYNTHETIC: every amount, date, threshold, target and policy in this fixture is invented for teaching",
    "consumes": ["CH4-1.0.0", "CH5-1.0.0", "CH13-1.0.0", "CH14-1.0.0", "CH15-1.0.0", "CH16-1.0.0", "CH17-1.0.0"],
    "dashboard": {"as_at": "2026-03-31", "publication": str(st.publication_date(c15, date(2026, 3, 31))),
                  "presentation_currency": "GBP", "reviewer": "Group Pensions Steering Committee",
                  "offset_right": {"MERCIA": False, "AURELIA": au["offset_right"]},
                  "offset_note": "separate trusts: no legally enforceable right to use one plan's surplus to settle another plan's obligations (IAS 19 para 131); and trust assets cannot be moved between schemes"},
    "fx": {"pair": fx["pair"], "rates": fx["rates"], "average_rate": fx["average_rate"]},
    "rag_policy": {
        "score": {"GREEN": 3, "AMBER": 2, "RED": 1},
        "FUNDING_TP": {"green_min_pct": "100", "amber_min_pct": "90"},
        "ACCOUNTING_IAS19": {"amber_max_deficit_share": "0.05"},
        "HEDGE": {"green_band_pp": "5", "amber_band_pp": "10"},
        "COLLATERAL_HEADROOM": {"green_min_bp": "350", "amber_min_bp": "250"},
        "LIQUIDITY": {"green_min": "1.25", "amber_min": "1.00"},
        "FRESHNESS": {"FRESH": "GREEN", "AGING": "AMBER", "STALE": "AMBER", "EXPIRED": "RED", "UNAVAILABLE": "RED"},
        "COVENANT": {"ON_TRACK": "GREEN", "WATCH": "AMBER", "SCHEDULE_REVISION_REQUIRED": "RED"},
        "label": "SYNTHETIC steering-committee policy; every dimension is rated separately and no overall light is computed",
    },
    "i1": {"label": "Required Investigation I1 (Chapter 4 preview)", "plans": [{"plan": "X", "assets": "90", "liability": "100"}, {"plan": "Y", "assets": "5", "liability": "10"}]},
    "plans": {"PLAN_A": plan_a, "MLDB": mldb, "AUK": aurelia["AUK"], "ACE": aurelia["ACE"], "NB_DC": northbridge},
    "aurelia_group_movement": aurelia_group,
    "groups": {"MERCIA": ["PLAN_A", "MLDB"], "AURELIA": ["AUK", "ACE"], "NORTHBRIDGE": ["NB_DC"]},
}
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(fixture, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("wrote", OUT.relative_to(ROOT), "rows", len(rows), "tracker", tracker.get("status"), "pub", fixture["dashboard"]["publication"])
print(json.dumps({k: v for k, v in tracker.items() if not isinstance(v, (list, dict))}, default=str)[:600])
print(remit)
