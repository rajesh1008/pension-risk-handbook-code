#!/usr/bin/env python3
"""Independent oracle for Chapter 13 (funding bridge).

Reads the three fixtures (CH11-1.0.0, CH12-1.0.0, CH13-1.0.0) as raw JSON and recomputes every funding-bridge
figure from first principles. It imports nothing from code/ch11_asset_data, code/ch12_roll_forward or
code/ch13_funding_bridge/funding_bridge.py. Growth factors use Decimal exp/ln at 60 digits (the module uses
Decimal ** at 50 digits); ratio attributions use exact Fractions with a bitmask Shapley enumeration (the module
uses itertools.combinations).
"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal as D, localcontext, ROUND_HALF_UP
from fractions import Fraction as F
from math import factorial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
J = lambda p: json.loads((ROOT / p).read_text(encoding="utf-8"))  # noqa: E731
F11, F12 = J("code/ch11_asset_data/fixture_ch11.json"), J("code/ch12_roll_forward/fixture_ch12.json")
F13 = J("code/ch13_funding_bridge/fixture_ch13.json")
START, END = date(2025, 3, 31), date(2026, 3, 31)
ORDER = F13["line_order"]
CODE_LINE = {"CONTRIB_ER": "CONTRIBUTIONS", "CONTRIB_ER_ACCRUED": "CONTRIBUTIONS", "CONTRIB_EE": "CONTRIBUTIONS",
             "CONTRIB_EE_ACCRUED": "CONTRIBUTIONS", "CONTRIB_DEFICIT": "CONTRIBUTIONS", "PENSION": "BENEFITS_PAID",
             "LUMPSUM": "BENEFITS_PAID", "TRANSFER_OUT": "SETTLEMENT_PAYMENT", "ADMIN_EXP": "ADMIN_EXPENSES",
             "ADMIN_EXP_ACCRUED": "ADMIN_EXPENSES"}


def q2(x) -> D:
    return D(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def grow(r, d: str) -> D:
    """(1 + r)^tau - 1, tau = ACT/365F years from d to 31 March 2026, via exp(tau * ln(1 + r))."""
    t = D((END - date.fromisoformat(d)).days) / D(365)
    with localcontext() as c:
        c.prec = 60
        return (t * (D(1) + D(r)).ln()).exp() - 1 if t != 0 else D(0)


# ------------------------------------------------------------------ assets
def plan_a_flows() -> list:
    out = []
    for e in F11["plan_a"]["ledger"]:
        d = date.fromisoformat(e["date"])
        if e["code"] in CODE_LINE and START < d <= END:
            out.append((e["date"], CODE_LINE[e["code"]], D(e["amount"])))
    return out


def series_flows(block: dict) -> list:
    m = {"SPONSOR_CONTRIBUTION": "CONTRIBUTIONS", "BENEFIT": "BENEFITS_PAID"}
    return [(f["date"], m[f["category"]], D(f["amount"])) for f in block["flows"]]


def asset_side(plan: str) -> dict:
    if plan == "PLAN_A":
        v = F11["plan_a"]["valuations"]; flows = plan_a_flows()
    else:
        blk = {"MLDB": F11["mldb"], "AURELIA_AUK": F11["aurelia"]["AUK"], "AURELIA_ACE": F11["aurelia"]["ACE"]}[plan]
        v = blk["valuations"]; flows = series_flows(blk)
    A0, A1 = D(v[0]["value"]), D(v[-1]["value"])
    net = sum((f[2] for f in flows), D(0))
    return {"A0": A0, "A1": A1, "flows": flows, "return": A1 - A0 - net}


def interest_income(A0: D, r: D, flows: list) -> D:
    with localcontext() as c:
        c.prec = 60
        return q2(D(r) * A0 + sum((a * grow(r, d) for d, _, a in flows), D(0)))


# ------------------------------------------------------------------ obligations
def ledger_benefits() -> list:
    return [(e["date"], e["code"], -D(e["amount"])) for e in F11["plan_a"]["ledger"] if e["code"] in ("PENSION", "LUMPSUM")]


def obligation_side(plan: str, basis: str) -> dict:
    if plan.startswith("AURELIA"):
        a = F12["aurelia"][plan.split("_")[1]]
        o, r, sc = D(a["opening_dbo"]), D(a["discount_rate_opening"]), D(a["service_cost"])
        pays = [(f["date"], D(f["amount"])) for f in a["benefit_flows"]]
        with localcontext() as c:
            c.prec = 60
            ic = q2(r * o + r * sc - sum((p * grow(r, d) for d, p in pays), D(0)))
        lines = {"SERVICE_COST": sc, "INTEREST_COST": ic, "BENEFITS_PAID": -sum((p for _, p in pays), D(0)),
                 "EXPERIENCE": sum((D(i["amount"]) for i in a["experience_items"]), D(0)),
                 "DEMOGRAPHIC_ASSUMPTION": D(a["demographic"]), "FINANCIAL_ASSUMPTION_DISCOUNT": D(a["financial"])}
        return {"L0": o, "L1": D(a["closing_dbo"]), "rate": r, "lines": lines, "pays": pays}
    blk = F12["plan_a" if plan == "PLAN_A" else "mldb"]
    s = blk["bases"][basis]
    o, r, sc = D(s["opening_dbo"]), D(s["discount_rate_opening"]), D(s["service_cost"])
    if plan == "PLAN_A":
        pays = [(d, p) for d, _, p in ledger_benefits()]
    else:
        pays = [(f["date"], D(f["amount"])) for f in blk["benefit_flows"]]
    st = s.get("settlement")
    psc = [(q["date"], D(q["amount"])) for q in s["past_service_cost"]]
    with localcontext() as c:
        c.prec = 60
        ic = r * o + r * sc - sum((p * grow(r, d) for d, p in pays), D(0))
        if st:
            ic -= D(st["reserve_released"]) * grow(r, st["date"])
        ic += sum((a * grow(r, d) for d, a in psc), D(0))
    lv = s["revaluation"]
    L = [D(lv[k]) for k in ("L0_closing_data_opening_assumptions", "L1_after_demographic", "L2_after_discount", "L3_closing")]
    lines = {"SERVICE_COST": sc, "INTEREST_COST": q2(ic), "BENEFITS_PAID": -sum((p for _, p in pays), D(0)),
             "PAST_SERVICE_COST": sum((a for _, a in psc), D(0)),
             "EXPERIENCE": sum((D(i["amount"]) for i in s["experience_items"]), D(0)),
             "DEMOGRAPHIC_ASSUMPTION": L[1] - L[0], "FINANCIAL_ASSUMPTION_DISCOUNT": L[2] - L[1], "FINANCIAL_ASSUMPTION_INFLATION": L[3] - L[2]}
    if st:
        lines["SETTLEMENT_PAYMENT"] = -D(st["cash"])
        lines["SETTLEMENT_GAIN_LOSS"] = D(st["cash"]) - D(st["reserve_released"])
    closing = D(F12["consumes"]["ch10"]["closing"][plan][basis])
    return {"L0": o, "L1": closing, "rate": r, "lines": lines, "pays": pays, "L3": L[3]}


# ------------------------------------------------------------------ funding bridge
def bridge(plan: str = "PLAN_A", basis: str = "ACCOUNTING_IAS19", asset_rate=None) -> dict:
    a, o = asset_side(plan), obligation_side(plan, basis)
    r = o["rate"] if asset_rate is None else D(asset_rate)
    ii = interest_income(a["A0"], r, a["flows"])
    tot = lambda ln: sum((x for _, l_, x in a["flows"] if l_ == ln), D(0))  # noqa: E731
    lo = o["lines"].get
    items = {c: (D(0), D(0)) for c in ORDER}
    items.update({"NET_INTEREST": (ii, lo("INTEREST_COST")), "SERVICE_COST": (D(0), lo("SERVICE_COST")),
                  "CONTRIBUTIONS": (tot("CONTRIBUTIONS"), D(0)), "ADMIN_EXPENSES": (tot("ADMIN_EXPENSES"), D(0)),
                  "BENEFITS_PAID": (tot("BENEFITS_PAID"), lo("BENEFITS_PAID")),
                  "SETTLEMENT_PAYMENT": (tot("SETTLEMENT_PAYMENT"), lo("SETTLEMENT_PAYMENT", D(0))),
                  "SETTLEMENT_GAIN_LOSS": (D(0), lo("SETTLEMENT_GAIN_LOSS", D(0))), "PAST_SERVICE_COST": (D(0), lo("PAST_SERVICE_COST", D(0))),
                  "RETURN_ON_ASSETS_EXCESS": (a["return"] - ii, D(0)), "EXPERIENCE": (D(0), lo("EXPERIENCE")),
                  "DEMOGRAPHIC_ASSUMPTION": (D(0), lo("DEMOGRAPHIC_ASSUMPTION")),
                  "FINANCIAL_ASSUMPTION_DISCOUNT": (D(0), lo("FINANCIAL_ASSUMPTION_DISCOUNT")),
                  "FINANCIAL_ASSUMPTION_INFLATION": (D(0), lo("FINANCIAL_ASSUMPTION_INFLATION", D(0)))})
    out = {"A0": a["A0"], "A1": a["A1"], "L0": o["L0"], "L1": o["L1"], "items": items, "rate": r, "return": a["return"]}
    out["money_residual"] = (out["A1"] - out["L1"]) - (out["A0"] - out["L0"]) - sum((x - y for x, y in items.values()), D(0))
    out["liability_residual"] = out["L1"] - out["L0"] - sum((y for _, y in items.values()), D(0))
    return out


def translate_ace(b: dict) -> dict:
    """ACE in GBP: openings at 1.1950, closings at 1.1500, interest at the average 1.1710, dated cash at its date's rate,
    other lines at the closing rate; FX_TRANSLATION on each side is what remains."""
    fx = F12["aurelia"]["fx"]; rates = {k: F(D(v)) for k, v in fx["rates"].items()}; avg = F(D(fx["average_rate"]))
    o_r, c_r = rates["2025-03-31"], rates["2026-03-31"]
    flows = asset_side("AURELIA_ACE")["flows"]; pays = obligation_side("AURELIA_ACE", "ACCOUNTING_IAS19")["pays"]
    qf = lambda x: q2(D(x.numerator) / D(x.denominator)) if isinstance(x, F) else q2(x)  # noqa: E731
    items = {}
    for c, (a, l) in b["items"].items():
        if c == "FX_TRANSLATION":
            continue
        if c == "NET_INTEREST":
            items[c] = (qf(F(a) / avg), qf(F(l) / avg))
        elif c == "SERVICE_COST":
            items[c] = (D(0), qf(F(l) / avg))
        elif c in ("CONTRIBUTIONS", "BENEFITS_PAID"):
            aa = qf(sum((F(x) / rates[d] for d, l_, x in flows if l_ == c), F(0)))
            ll = qf(-sum((F(p) / rates[d] for d, p in pays), F(0))) if c == "BENEFITS_PAID" else D(0)
            items[c] = (aa, ll)
        else:
            items[c] = (qf(F(a) / c_r), qf(F(l) / c_r))
    A0, A1, L0, L1 = qf(F(b["A0"]) / o_r), qf(F(b["A1"]) / c_r), qf(F(b["L0"]) / o_r), qf(F(b["L1"]) / c_r)
    fa = A1 - A0 - sum((x for x, _ in items.values()), D(0))
    fl = L1 - L0 - sum((y for _, y in items.values()), D(0))
    items["FX_TRANSLATION"] = (fa, fl)
    return {"A0": A0, "A1": A1, "L0": L0, "L1": L1, "items": {c: items[c] for c in ORDER}, "fx_assets": fa, "fx_obligation": fl}


# ------------------------------------------------------------------ ratio attribution
def _f(b):
    return F(b["A0"]), F(b["L0"]), F(b["A1"]), F(b["L1"])


def ratio_sequential(b: dict, order=ORDER) -> dict:
    A, L, _, _ = _f(b)
    prev, out = A / L, {}
    for c in order:
        x, y = b["items"][c]
        A, L = A + F(x), L + F(y)
        out[c] = A / L - prev
        prev = A / L
    return out


def ratio_opening(b: dict) -> dict:
    A0, L0, A1, L1 = _f(b)
    R0 = A0 / L0
    return {c: (F(x) - R0 * F(y)) / L1 for c, (x, y) in b["items"].items()}


def ratio_shapley(b: dict) -> dict:
    A0, L0, _, _ = _f(b)
    act = [c for c in ORDER if b["items"][c] != (D(0), D(0))]
    n = len(act)
    av = [F(b["items"][c][0]) for c in act]; lv = [F(b["items"][c][1]) for c in act]
    v = []
    for mask in range(1 << n):
        sa, sl = A0, L0
        for i in range(n):
            if mask >> i & 1:
                sa += av[i]; sl += lv[i]
        v.append(sa / sl)
    pc = [bin(m).count("1") for m in range(1 << n)]
    w = [F(factorial(k) * factorial(n - k - 1), factorial(n)) for k in range(n)]
    phi = {c: F(0) for c in ORDER}
    for i, c in enumerate(act):
        bit = 1 << i
        phi[c] = sum((w[pc[m]] * (v[m | bit] - v[m]) for m in range(1 << n) if not m & bit), F(0))
    return phi


def residual(b: dict, eff: dict) -> F:
    A0, L0, A1, L1 = _f(b)
    return A1 / L1 - A0 / L0 - sum(eff.values(), F(0))


# ------------------------------------------------------------------ checks used by the tests
def equal_cash(A, L, B) -> dict:
    A, L, B = F(D(A)), F(D(L)), F(D(B))
    return {"money_change": ((A - B) - (L - B)) - (A - L), "ratio_change": (A - B) / (L - B) - A / L,
            "closed_form": B * (A - L) / (L * (L - B))}


def asset_ceiling(scenario: str) -> dict:
    b = bridge("PLAN_A", "ACCOUNTING_IAS19")
    surplus = b["A1"] - b["L1"]
    sc = F13["asset_ceiling"]["PLAN_A"]["scenarios"][scenario]
    if sc["refund_right"] == "UNCONDITIONAL":
        ceiling = surplus
    else:
        rate = D(F12["drift_study"]["flat_rate"])
        gap = max(D(sc["entity_future_service_cost"]) - D(sc["mfr_future_service_contribution"]), D(0))
        with localcontext() as c:
            c.prec = 60
            ceiling = q2(sum((gap * ((-(D(t) + D("0.5"))) * (1 + rate).ln()).exp() for t in range(int(sc["horizon_years"]))), D(0)))
    return {"surplus": surplus, "ceiling": ceiling, "effect": max(surplus - ceiling, D(0)), "recognised": min(surplus, ceiling)}


def bug_b_delta() -> D:
    tp_rate = D(F12["plan_a"]["bases"]["TECHNICAL_PROVISIONS"]["discount_rate_opening"])
    good, bad = bridge(), bridge("PLAN_A", "ACCOUNTING_IAS19", tp_rate)
    return bad["items"]["NET_INTEREST"][0] - good["items"]["NET_INTEREST"][0]


def bug_c_gap(basis: str = "ACCOUNTING_IAS19") -> F:
    b = bridge("PLAN_A", basis)
    A0, L0, A1, L1 = _f(b)
    raw = sum(((A0 + F(x)) / (L0 + F(y)) - A0 / L0 for x, y in b["items"].values()), F(0))
    return A1 / L1 - A0 / L0 - raw


def report() -> dict:
    out = {}
    for basis in ("ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS"):
        b = bridge("PLAN_A", basis)
        sh = ratio_shapley(b)
        out[basis] = {"S0": b["A0"] - b["L0"], "S1": b["A1"] - b["L1"], "money_residual": b["money_residual"],
                      "items": b["items"], "shapley": sh, "shapley_residual": residual(b, sh),
                      "sequential_residual": residual(b, ratio_sequential(b)), "opening_residual": residual(b, ratio_opening(b))}
    return out


if __name__ == "__main__":
    for k, v in report().items():
        print(k, v["S0"], "->", v["S1"], "money residual", v["money_residual"], "ratio residuals", v["shapley_residual"], v["sequential_residual"], v["opening_residual"])
