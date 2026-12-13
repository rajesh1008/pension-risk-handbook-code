#!/usr/bin/env python3
"""Build code/ch09_curves/fixture_ch09.json (CH9-1.0.0).

The synthetic teaching curves are typed in here once and stored explicitly. They are NOT Bank of England,
DMO, index-provider or any market data: they are shaped to look like a plausible sterling term structure so
that the arithmetic is realistic, and every consumer must label them SYNTHETIC.

The Chapter 8 handoff is produced from the live CH8-1.0.0 pipeline: for each member, the survival weight
W(y) applied to a unit of scheduled pension in plan year y (member's own survival plus the spouse's
reversion weight), under the dashboard basis and under the one-year setback shock SB1.
"""
import json
import sys
from decimal import Decimal as D, localcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch08_mortality import mortality_engine as me  # noqa: E402

fx8 = me.load_fixture()
CTX = me.CTX
TENORS = [1, 2, 3, 5, 7, 10, 15, 20, 25, 30, 40, 50]


def pct(xs):
    return {str(t): str(D(x) / 100) for t, x in zip(TENORS, xs)}


def unit_weights(h, b):
    u = dict(h)
    u["segments"] = {"S1": "1"}
    cf = me.member_cash_flows(u, fx8, b, b, "CUMULATIVE", True)
    with localcontext(CTX):
        return {str(py): str(+(r["member"] + r["spouse"])) for py, r in sorted(cf["rows"].items())}


def stream(h, bases):
    out = {k: h[k] for k in ("member_token", "status", "age_at_valuation", "first_plan_year", "segments", "first_increase_months")}
    out["weights"] = {name: unit_weights(h, b) for name, b in bases.items()}
    return out


b0 = me.basis(fx8)
sb1 = me.shocked_basis(fx8, "SB1")
plan_a = [stream(h, {"DASHBOARD": b0, "SB1": sb1}) for h in sorted(fx8["handoff"], key=lambda z: z["member_token"])]
mldb = [stream(h, {"DASHBOARD": b0}) for h in sorted(fx8["mldb_handoff"], key=lambda z: z["member_token"])]
ref = me.survival_weighted_schedule(fx8)
ref_sb1 = me.survival_weighted_schedule(fx8, b=sb1, spouse_b=sb1)
ref_mldb = me.survival_weighted_schedule(fx8, members=fx8["mldb_handoff"])


def surv_from(b, age_now, start_age):
    s = me.survival_curve(b, age_now)
    return {str(t): str(s[t]) for t in range(start_age - age_now, len(s) - 1)}


fx = {
    "fixture_id": "CH9-1.0.0",
    "created": "2026-12-12",
    "description": "Synthetic teaching term structures (nominal gilt, AA corporate spread, RPI breakeven, RPI-CPI wedge, EUR AA and HICP breakeven) and the CH8-1.0.0 survival-weighted handoff for the Chapter 9 curve grid.",
    "evidence_label": "derived under stated assumptions",
    "curve_label": "SYNTHETIC teaching curves as at 31 March 2026; not Bank of England, DMO or any market data; no real yield is reproduced",
    "consumes": {"fixture": "CH8-1.0.0", "basis": "DASHBOARD (SYN-U26, LTR15, generational, spouse 1/2 x 80%)", "valuation_date": "2026-03-31",
                 "reference": {"plan_a_pv_flat_5pc": str(ref["pv_total"]), "plan_a_pv_flat_5pc_sb1": str(ref_sb1["pv_total"]),
                               "plan_a_duration_flat_5pc": str(ref["duration"]), "plan_a_undiscounted": str(ref["undiscounted_total"]),
                               "mldb_pv_flat_5pc": str(ref_mldb["pv_total"]), "cpi_flat": fx8["financial"]["cpi"], "rate_flat": fx8["financial"]["discount_rate"]}},
    "valuation_date": "2026-03-31",
    "conventions": {
        "compounding": "annual compounding; spot (zero-coupon) rate z(t); discount factor DF(t) = (1 + z(t)) ** -t; DF(0) = 1",
        "interpolation": "linear in spot rate between node tenors; flat extrapolation before the 1-year node and beyond the 50-year node (stated, owner confirmation needed)",
        "timing": "ANNUITY_DUE as in CH8: plan year y paid at t = y - 1; optional MONTHLY refinement pays 1/12 at t = y - 1 + m/12, m = 0..11, with survival held at the start-of-year weight",
        "forward": "one-year forward f(k) over (k - 1, k]: DF(k - 1) / DF(k) - 1",
        "fisher": "exact Fisher: (1 + nominal) = (1 + real) * (1 + breakeven); additive approximation refused",
        "inflation_index": "RPI breakeven spot curve gives RPI forwards; CPI forward = (1 + RPI forward) / (1 + wedge) - 1; wedge 1.00% for forward years 1-4 (before the February 2030 RPI reform) and 0.10% from year 5",
        "increases": "an increase granted at the start of plan year j (j >= 2) uses the CPI forward for year j - 1; LPI: min(max(CPI forward, 0), cap); the first pro-rata increase of a pension already in payment (plan year 1) is based on published inflation and held at the CH7 3%",
        "deferment": "pre-commencement revaluation of deferred and active members' segments is frozen at the CH7 3% inside the handoff; curve indexation applies from commencement (synthetic simplification; owner confirmation needed)",
        "shifts": "shifts move spot-rate nodes; a key-rate shift moves one node by 1bp (a triangular shift after interpolation); short end = nodes 1-10y, long end = nodes 20-50y and the extrapolated tail",
        "bp": "1bp = 0.0001",
    },
    "tenors": TENORS,
    "curves": {
        "GBP_GILT_NOMINAL": {"label": "SYNTHETIC nominal gilt spot curve", "currency": "GBP",
                              "spot": pct(["3.80", "3.70", "3.70", "3.85", "4.05", "4.35", "4.75", "4.95", "5.00", "4.95", "4.75", "4.55"])},
        "GBP_AA_SPREAD": {"label": "SYNTHETIC AA corporate credit spread over gilts (spot)", "currency": "GBP",
                          "spot": pct(["0.55", "0.65", "0.75", "0.90", "1.00", "1.10", "1.15", "1.20", "1.20", "1.20", "1.20", "1.20"])},
        "GBP_RPI_BREAKEVEN": {"label": "SYNTHETIC RPI breakeven (implied inflation) spot curve; includes any inflation risk premium", "currency": "GBP",
                              "spot": pct(["3.60", "3.45", "3.35", "3.25", "3.20", "3.25", "3.30", "3.30", "3.25", "3.20", "3.10", "3.00"])},
        "EUR_AA": {"label": "SYNTHETIC EUR AA corporate spot curve (eurozone-level market)", "currency": "EUR",
                   "spot": pct(["2.40", "2.35", "2.40", "2.60", "2.80", "3.05", "3.30", "3.40", "3.40", "3.35", "3.25", "3.15"])},
        "EUR_HICP_BREAKEVEN": {"label": "SYNTHETIC euro-area HICP breakeven spot curve", "currency": "EUR",
                               "spot": pct(["2.10", "2.05", "2.00", "2.00", "2.05", "2.10", "2.20", "2.25", "2.25", "2.25", "2.20", "2.20"])},
    },
    "wedge": {"label": "SYNTHETIC RPI-CPI wedge, multiplicative", "pre_2030": "1/100", "post_2030": "1/1000", "last_pre_reform_forward_year": 4,
              "note": "UKSA/HMT response of 25 November 2020: RPI methods to be aligned with CPIH from February 2030; CPIH-CPI gap after 2030 set at 0.10% (synthetic)"},
    "caps": {"S1": {"cap": "0", "floor": "0", "label": "FIXED (no increases)"}, "S2": {"cap": "1/20", "floor": "0", "label": "LPI 5%"},
             "S3": {"cap": "1/40", "floor": "0", "label": "LPI 2.5%"}, "S4": {"cap": "1/40", "floor": "0", "label": "LPI 2.5%"}},
    "first_increase_rate": "3/100",
    "bases": {"ACCOUNTING_AA": {"curve": ["GBP_GILT_NOMINAL", "GBP_AA_SPREAD"], "label": "teaching IAS 19-style basis: gilts plus AA spread"},
              "GILT": {"curve": ["GBP_GILT_NOMINAL"], "label": "teaching gilt basis (risk-free; a low-dependency-style starting point before any margin)"},
              "GILTS_PLUS_50": {"curve": ["GBP_GILT_NOMINAL"], "margin": "1/200", "label": "teaching gilts + 0.50% basis (margin synthetic)"}},
    "headline_basis": "ACCOUNTING_AA",
    "parallel_shifts_bp": [-100, -50, -25, 25, 50, 100],
    "regional_shift_bp": 50,
    "hedge": {"tenor": 10, "label": "synthetic 10-year zero-coupon gilt hedge sized to the liability's total gilt PV01"},
    "plan_a": plan_a,
    "mldb": mldb,
    "aurelia": {
        "AUK": {"currency": "GBP", "age": 34, "start_age": 65, "pension": "1000", "cap": "1/40", "curve": ["GBP_GILT_NOMINAL", "GBP_AA_SPREAD"], "inflation": "GBP_CPI",
                "survival": surv_from(me.basis(fx8, "AUK"), 34, 65)},
        "ACE": {"currency": "EUR", "age": 34, "start_age": 65, "pension": "1000", "cap": "1/50", "curve": ["EUR_AA"], "inflation": "EUR_HICP_BREAKEVEN",
                "survival": surv_from(me.basis(fx8, "ACE"), 34, 65)},
        "rule": "each plan is discounted on a curve in the currency of its own cash flows; the group view reports both and never discounts EUR cash flows on a GBP curve",
    },
    "northbridge": {"plan_id": "NBDC", "age": 65, "survival": surv_from(b0, 65, 65),
                    "note": "DC plan: no liability; member-level illustration of the cost of 1 a year of level annuity at 65"},
}
out = ROOT / "code" / "ch09_curves" / "fixture_ch09.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(fx, indent=1) + "\n", encoding="utf-8")
print("wrote", out, out.stat().st_size, "plan_a", len(plan_a), "mldb", len(mldb), "ref", fx["consumes"]["reference"]["plan_a_pv_flat_5pc"][:20])
