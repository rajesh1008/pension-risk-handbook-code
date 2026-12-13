#!/usr/bin/env python3
"""Build fixture CH12-1.0.0 (Chapter 12, liability roll-forward) from the live CH10/CH11 pipeline.

Every opening (31 March 2025) obligation in the fixture is SOLVED backwards: the closing obligation at
31 March 2026 is the CH10-1.0.0 figure; the assumption-change steps are exact revaluations of the closing data
on the opening and closing assumptions (CH10 pipeline); service cost, settlement reserves, past service cost and
experience items are SYNTHETIC inputs; and the opening is the unique penny amount for which the bridge foots
with a zero residual. Run twice: identical output (tested).
"""
from __future__ import annotations

import json
import sys
from datetime import date
from decimal import Decimal as D, localcontext, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch10_measurement_bases import basis_crosswalk as bx  # noqa: E402
from ch09_curves import curve_grid as cg  # noqa: E402

OUT = ROOT / "code" / "ch12_roll_forward" / "fixture_ch12.json"
CTX = cg.CTX
P = D("0.01")
START, END = "2025-03-31", "2026-03-31"
NOM_SHIFT, INF_SHIFT = D("-0.0040"), D("0.0010")  # opening minus closing (SYNTHETIC market history)


def r2(x: D) -> D:
    return x.quantize(P, rounding=ROUND_HALF_UP)


def tau(d: str) -> D:
    return D((date.fromisoformat(END) - date.fromisoformat(d)).days) / D(365)


def grow(r: D, t: D) -> D:
    with localcontext(CTX):
        return (1 + r) ** t - 1


def interest(o, r, sc, pays, settles, pscs) -> D:
    with localcontext(CTX):
        x = r * o + r * sc
        for d, a in pays:
            x -= a * grow(r, tau(d))
        for d, a in settles:
            x -= a * grow(r, tau(d))
        for d, a in pscs:
            x += a * grow(r, tau(d))
        return r2(x)


def solve_opening(target_expected: D, r, sc, pays, settles, pscs, fixed: D) -> D:
    """Find the penny O with O + interest(O) + fixed == target_expected (fixed = SC - B - R_s + PSC)."""
    with localcontext(CTX):
        o = r2((target_expected - fixed - (r * sc - sum((a * grow(r, tau(d)) for d, a in pays), D(0))
                                         - sum((a * grow(r, tau(d)) for d, a in settles), D(0))
                                         + sum((a * grow(r, tau(d)) for d, a in pscs), D(0)))) / (1 + r))
    for k in range(0, 400):
        for cand in (o + P * k, o - P * k):
            if cand + interest(cand, r, sc, pays, settles, pscs) + fixed == target_expected:
                return cand
    raise SystemExit("no penny solution")


ctx = bx.load()
fx11 = json.loads((ROOT / "code/ch11_asset_data/fixture_ch11.json").read_text(encoding="utf-8"))
ledger = fx11["plan_a"]["ledger"]
benefit_rows = [x for x in ledger if x["code"] in ("PENSION", "LUMPSUM", "TRANSFER_OUT")]
pays_a = [(x["date"], -D(x["amount"])) for x in benefit_rows if x["code"] in ("PENSION", "LUMPSUM")]
to_row = next(x for x in benefit_rows if x["code"] == "TRANSFER_OUT")
ls_row = next(x for x in benefit_rows if x["code"] == "LUMPSUM")


def spec(basis, mortality=None):
    s = bx.spec_of(ctx, basis)
    if mortality:
        s["mortality"] = mortality
    return s


def levels(plan, basis, open_mort):
    """Sequential revaluation of the CLOSING data: opening assumptions -> new mortality -> new discount -> new inflation."""
    nom, inf = cg.parallel(NOM_SHIFT), cg.parallel(INF_SHIFT)
    L0 = bx.liability(ctx, plan, spec(basis, open_mort), nominal_shift=nom, inflation_shift=inf)
    L1 = bx.liability(ctx, plan, spec(basis), nominal_shift=nom, inflation_shift=inf)
    L2 = bx.liability(ctx, plan, spec(basis), inflation_shift=inf)
    L3 = bx.liability(ctx, plan, spec(basis))
    # opening-assumption sensitivities for the approximate roll-forward (closing data, opening assumptions)
    bp = cg.BP
    s0 = spec(basis, open_mort)
    dn = bx.liability(ctx, plan, s0, nominal_shift=cg.parallel(NOM_SHIFT - bp), inflation_shift=inf)["total"]
    up = bx.liability(ctx, plan, s0, nominal_shift=cg.parallel(NOM_SHIFT + bp), inflation_shift=inf)["total"]
    iu = bx.liability(ctx, plan, s0, nominal_shift=nom, inflation_shift=cg.parallel(INF_SHIFT + bp))["total"]
    idn = bx.liability(ctx, plan, s0, nominal_shift=nom, inflation_shift=cg.parallel(INF_SHIFT - bp))["total"]
    with localcontext(CTX):
        r0 = cg.sedr(L0["cf"], L0["pv_benefits"])
        out = {"L0_closing_data_opening_assumptions": str(r2(L0["total"])),
               "L1_after_demographic": str(r2(L1["total"])),
               "L2_after_discount": str(r2(L2["total"])),
               "L3_closing": str(r2(L3["total"])),
               "opening_assumption_sedr_exact": str(r0),
               "pv01_opening_assumptions": str(r2((dn - up) / 2)),
               "ie01_opening_assumptions": str(r2((iu - idn) / 2)),
               "convexity_bump_up": str(r2(up)), "convexity_bump_dn": str(r2(dn)), "centre": str(r2(L0["total"]))}
    return out, r0


def group_value(plan, basis, status):
    ms = [m for m in bx.plan_members(ctx, plan) if m["status"] == status]
    return bx.liability(ctx, plan, spec(basis), members=ms)["total"]


def build_db(plan, basis, open_mort, sc, settlement, pscs, exp_items, pays, label):
    lv, r_exact = levels(plan, basis, open_mort)
    r = D(str(round(float(r_exact), 4)))
    settles = [(settlement["date"], D(settlement["reserve_released"]))] if settlement else []
    psc_list = [(p["date"], D(p["amount"])) for p in pscs]
    B = sum((a for _, a in pays), D(0))
    Rs = sum((a for _, a in settles), D(0))
    PSC = sum((a for _, a in psc_list), D(0))
    E = sum((D(i["amount"]) for i in exp_items), D(0))
    L0 = D(lv["L0_closing_data_opening_assumptions"])
    expected = L0 - E
    fixed = D(sc) - B - Rs + PSC
    o = solve_opening(expected, r, D(sc), pays, settles, psc_list, fixed)
    return {"label": label, "opening_dbo": str(o), "opening_label": "SOLVED so that the bridge foots exactly to the CH10 closing figure; read as the SYNTHETIC 31 March 2025 figure from the prior formal valuation / prior-year report",
            "discount_rate_opening": str(r), "discount_rate_note": "single equivalent rate of the closing cash flows on the opening assumptions, rounded to 4 dp (SYNTHETIC opening assumption)",
            "service_cost": str(sc), "past_service_cost": pscs, "settlement": settlement, "experience_items": exp_items,
            "revaluation": lv}


fx = {
    "fixture_id": "CH12-1.0.0",
    "created": "2026-12-12",
    "description": "SYNTHETIC liability roll-forward from 31 March 2025 to 31 March 2026 for Plan A (IAS 19 and technical provisions), MLDB, Aurelia AUK/ACE and the Northbridge DC refusal; consumes CH10-1.0.0 closing liabilities and the CH11-1.0.0 benefit ledger.",
    "evidence_label": "derived under stated assumptions",
    "synthetic_label": "SYNTHETIC (teaching values; no actuarial report, member, market or regulator figure)",
    "consumes": {"ch10": {"fixture": "CH10-1.0.0", "path": "code/ch10_measurement_bases/fixture_ch10.json",
                          "closing": {"PLAN_A": {"ACCOUNTING_IAS19": "4309847.59", "TECHNICAL_PROVISIONS": "4784238.86"},
                                      "MLDB": {"ACCOUNTING_IAS19": "846647.12", "TECHNICAL_PROVISIONS": "911833.76"}}},
                 "ch11": {"fixture": "CH11-1.0.0", "path": "code/ch11_asset_data/fixture_ch11.json",
                          "benefit_codes": {"PENSION": "BENEFITS_PAID", "LUMPSUM": "BENEFITS_PAID", "TRANSFER_OUT": "SETTLEMENT_PAYMENT"},
                          "control_total": "216300"}},
    "period": {"start": START, "end": END, "day_count": "ACT/365F",
               "interest_convention": "compound at the opening single equivalent rate: full year on the opening DBO and on the service cost (measured at the start of the year); each payment, settlement reserve and past service cost from its own date to 31 March 2026"},
    "opening_assumptions": {"nominal_shift": str(NOM_SHIFT), "inflation_shift": str(INF_SHIFT),
                            "note": "opening (31 March 2025) curves = closing curves + shifts: nominal gilt curve 40 bp lower and CPI curve 10 bp higher (SYNTHETIC market history); credit spread and TP margin unchanged",
                            "mortality": {"ACCOUNTING_IAS19": "TECHNICAL_PROVISIONS", "TECHNICAL_PROVISIONS": None},
                            "mortality_note": "IAS 19: the 2025 best estimate carried a one-year age setback (SB1) from the plan's own experience study; the 2026 study removed it (DASHBOARD). TP: one-year setback retained (no change)."},
    "line_order": ["OPENING", "SERVICE_COST", "INTEREST_COST", "BENEFITS_PAID", "SETTLEMENT_PAYMENT", "SETTLEMENT_GAIN_LOSS",
                   "PAST_SERVICE_COST", "EXPERIENCE", "DEMOGRAPHIC_ASSUMPTION", "FINANCIAL_ASSUMPTION_DISCOUNT",
                   "FINANCIAL_ASSUMPTION_INFLATION", "FX_TRANSLATION", "CLOSING"],
}

# ---------------------------------------------------------------- Plan A
act_ias = group_value("PLAN_A", "ACCOUNTING_IAS19", "ACTIVE")
act_tp = group_value("PLAN_A", "TECHNICAL_PROVISIONS", "ACTIVE")
SAL_A, SAL_E = D("0.025"), D("0.036")


def sal_item(v):
    with localcontext(CTX):
        return str(r2(v * (1 - (1 + SAL_E) / (1 + SAL_A))))


def commute_item(reserve, r):
    with localcontext(CTX):
        return str(r2((D(60000) - D(reserve)) * (1 + grow(r, tau(ls_row["date"])))))


plan_a = {"label": "Mercia Staff Plan A (MSPA)", "currency": "GBP", "status": "closed to new entrants; open to accrual (9 actives)",
          "benefit_ledger_refs": [x["id"] for x in benefit_rows], "bases": {}}
for basis, sc, ls_res, to_res, mort_rel, omort in (("ACCOUNTING_IAS19", "104860", "57820", "52360", "6140", "TECHNICAL_PROVISIONS"),
                                                   ("TECHNICAL_PROVISIONS", "121390", "63950", "58910", "5210", None)):
    lv, r_exact = levels("PLAN_A", basis, omort)
    r = D(str(round(float(r_exact), 4)))
    actv = act_ias if basis == "ACCOUNTING_IAS19" else act_tp
    items = [
        {"code": "EXP_SALARY", "kind": "OBSERVED_DATA", "amount": sal_item(actv),
         "label": "pay review 1 July 2025: actual pensionable salary growth 2.50% against 3.60% assumed (gain)",
         "formula": "closing active liability x (1 - 1.036/1.025)", "basis_value": str(r2(actv))},
        {"code": "EXP_MORTALITY", "kind": "OBSERVED_DATA", "amount": mort_rel,
         "label": "no member died in the year: the expected mortality release did not occur (loss)"},
        {"code": "EXP_COMMUTATION", "kind": "OBSERVED_DATA", "amount": commute_item(ls_res, r),
         "label": f"lump sum 60,000.00 paid 30 June 2025 against a reserve of {int(ls_res):,}.00 on this basis, rolled to 31 March 2026",
         "formula": "(cash - reserve at payment) x (1 + r)^tau", "reserve_at_payment": ls_res},
    ]
    settlement = {"ledger_ref": to_row["id"], "date": to_row["date"], "cash": "45000", "reserve_released": to_res,
                  "treatment": "settlement (IAS 19 para 111: transfer exercise not anticipated in the actuarial assumptions)" if basis == "ACCOUNTING_IAS19" else "transfer-out release (analysis of surplus: membership movement)"}
    plan_a["bases"][basis] = build_db("PLAN_A", basis, omort, sc, settlement, [], items, pays_a,
                                      "IAS 19 DBO" if basis == "ACCOUNTING_IAS19" else "Technical provisions")
fx["plan_a"] = plan_a

# ---------------------------------------------------------------- MLDB
mflows = fx11["mldb"]["flows"]
pays_m = [(f["date"], -D(f["amount"])) for f in mflows if f["category"] == "BENEFIT"]
mldb = {"label": "Mercia Legacy DB Plan (MLDB) five-member extract", "currency": "GBP", "status": "closed to accrual: service cost must be nil",
        "benefit_flows": [{"ref": f"MLDB-B{i+1}", "date": d, "amount": str(a)} for i, (d, a) in enumerate(pays_m)], "bases": {}}
for basis, psc, mort_rel, omort in (("ACCOUNTING_IAS19", "3200", "1280", "TECHNICAL_PROVISIONS"), ("TECHNICAL_PROVISIONS", "3450", "1090", None)):
    items = [{"code": "EXP_MORTALITY", "kind": "OBSERVED_DATA", "amount": mort_rel, "label": "no death among the five members (loss of the expected release)"}]
    pscs = [{"date": "2025-10-01", "amount": psc, "label": "SYNTHETIC guaranteed minimum pension equalisation uplift (plan amendment recognised 1 October 2025)"}]
    mldb["bases"][basis] = build_db("MLDB", basis, omort, "0", None, pscs, items, pays_m, basis)
fx["mldb"] = mldb

# ---------------------------------------------------------------- Aurelia (no member data: SYNTHETIC remeasurements)
au = fx11["aurelia"]


def build_aur(code, cur, close, r, sc, exp, demo, fin):
    pays = [(f["date"], -D(f["amount"])) for f in au[code]["flows"] if f["category"] == "BENEFIT"]
    L0 = D(close) - D(demo) - D(fin)
    o = solve_opening(L0 - D(exp), D(r), D(sc), pays, [], [], D(sc) - sum((a for _, a in pays), D(0)))
    return {"currency": cur, "opening_dbo": str(o), "closing_dbo": close, "discount_rate_opening": r, "service_cost": sc,
            "benefit_flows": [{"ref": f"{code}-B{i+1}", "date": d, "amount": str(a)} for i, (d, a) in enumerate(pays)],
            "experience_items": [{"code": "EXP_AGGREGATE", "kind": "OBSERVED_DATA", "amount": exp, "label": "SYNTHETIC aggregate membership experience"}],
            "demographic": demo, "financial": fin, "past_service_cost": [], "settlement": None}


fx["aurelia"] = {"label": "Aurelia Holdings: AUK (GBP, UK trust) and ACE (EUR); SYNTHETIC IAS 19 obligations (no member data)",
                 "AUK": build_aur("AUK", "GBP", "41350000.00", "0.0540", "620000", "85000", "-310000", "-1240000"),
                 "ACE": build_aur("ACE", "EUR", "68900000.00", "0.0360", "1150000", "-120000", "0", "960000"),
                 "fx": {"pair": "EUR per GBP", "rates": au["fx"]["rates"], "average_rate": "1.1710",
                        "average_note": "arithmetic mean of the five quarter-end rates (SYNTHETIC policy)",
                        "policy": {"OPENING": "opening rate", "SERVICE_COST": "average rate", "INTEREST_COST": "average rate",
                                   "BENEFITS_PAID": "rate on payment date", "EXPERIENCE": "closing rate", "DEMOGRAPHIC_ASSUMPTION": "closing rate",
                                   "FINANCIAL_ASSUMPTION": "closing rate", "CLOSING": "closing rate"}}}
fx["northbridge"] = {"rule": "NB-DC is defined contribution: there is no defined benefit obligation to roll forward; the bridge is refused with INAPPLICABLE_DC_PLAN"}

# ---------------------------------------------------------------- drift study (flat-rate, Plan A IAS 19 closing cash flows)
Lc = bx.liability(ctx, "PLAN_A", spec("ACCOUNTING_IAS19"))
cf = {str(k - 1): str(v) for k, v in Lc["cf"]["total"].items()}  # annuity-due: CH9 year y is paid at time y - 1
with localcontext(CTX):
    rf = cg.sedr(Lc["cf"], Lc["pv_benefits"])
fx["drift_study"] = {"plan": "PLAN_A", "basis": "ACCOUNTING_IAS19", "cash_flow_times": "time t in years after 31 March 2026 (CH9 annuity-due year y paid at t = y - 1)",
                     "cash_flows": cf, "flat_rate": str(rf), "flat_rate_note": "single equivalent rate that reproduces the closing IAS 19 PV on the curve",
                     "rate_moves_bp": [100, -100, 50], "years": [1, 2, 3], "demographic_drift_per_year": "0.0030",
                     "demographic_note": "SYNTHETIC: cumulative longevity drift a cash-flow roll-forward cannot see (experience and table updates), 0.30% of the liability a year"}
fx["planted_bugs"] = {"a": "interest cost on the opening DBO alone (no interest on service cost, no deduction for benefit outflows or the settlement)",
                      "b": "benefits paid and the transfer-out booked inside the financial-assumption remeasurement so the bridge still foots",
                      "c": "linear duration roll-forward with a stale duration over a 3-year gap and a 100 bp move; no convexity, no demographic drift"}

OUT.write_text(json.dumps(fx, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print("wrote", OUT)
for b, v in plan_a["bases"].items():
    print(b, v["opening_dbo"], v["discount_rate_opening"], v["revaluation"], [i["amount"] for i in v["experience_items"]])
for b, v in mldb["bases"].items():
    print("MLDB", b, v["opening_dbo"], v["discount_rate_opening"], v["revaluation"]["L0_closing_data_opening_assumptions"], v["revaluation"]["L3_closing"])
print("AUK", fx["aurelia"]["AUK"]["opening_dbo"], "ACE", fx["aurelia"]["ACE"]["opening_dbo"], "flat", rf)
