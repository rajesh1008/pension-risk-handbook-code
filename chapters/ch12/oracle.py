#!/usr/bin/env python3
"""Independent first-principles oracle for the Chapter 12 obligation bridge (fixture CH12-1.0.0).

Shares no code with obligation_bridge.py. Dates: own civil-day arithmetic (no datetime). Fractional powers:
Decimal(60) exp/ln. Drift study: exact rational arithmetic (fractions.Fraction) on the stored integer-time cash
flows. Benefit outflows are re-read from the raw CH11 ledger. The four revaluation levels are taken from the
fixture (they come from the CH10 pipeline, verified in Chapter 10); everything else is recomputed here.
"""
from __future__ import annotations

import json
from decimal import Decimal, Context, localcontext, ROUND_HALF_UP
from fractions import Fraction as Q
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
C60 = Context(prec=60)


def days_from_civil(s: str) -> int:
    y, m, d = (int(x) for x in s.split("-"))
    y -= m <= 2
    era = (y if y >= 0 else y - 399) // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe


def pence(x) -> Decimal:
    if isinstance(x, Q):
        with localcontext(C60):
            x = Decimal(x.numerator) / Decimal(x.denominator)
    return Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def acc(r: Decimal, t: Q) -> Decimal:
    """(1 + r)^t - 1 via exp(t ln(1 + r)) at 60 digits."""
    with localcontext(C60):
        tt = Decimal(t.numerator) / Decimal(t.denominator)
        return ((Decimal(1) + r).ln() * tt).exp() - 1


def _fx():
    fx = json.loads((HERE / "fixture_ch12.json").read_text(encoding="utf-8"))
    fx11 = json.loads((ROOT / fx["consumes"]["ch11"]["path"]).read_text(encoding="utf-8"))
    return fx, fx11


def _t(fx, d):
    return Q(days_from_civil(fx["period"]["end"]) - days_from_civil(d), 365)


def _db_bridge(fx, spec, pays, closing, convention="EXACT"):
    o, r, sc = Decimal(spec["opening_dbo"]), Decimal(spec["discount_rate_opening"]), Decimal(spec["service_cost"])
    with localcontext(C60):
        tf = (lambda d: Q(1, 2)) if convention == "MID_YEAR" else (lambda d: _t(fx, d))
        parts = {"on_opening": r * o, "on_service_cost": r * sc,
                 "forgone_on_pensions": -sum((a * acc(r, tf(d)) for d, a, c in pays if c == "PENSION"), Decimal(0)),
                 "forgone_on_lump_sums": -sum((a * acc(r, tf(d)) for d, a, c in pays if c == "LUMPSUM"), Decimal(0)),
                 "forgone_on_settlement_reserve": Decimal(0), "on_past_service_cost": Decimal(0)}
        st = spec.get("settlement")
        if st:
            parts["forgone_on_settlement_reserve"] = -Decimal(st["reserve_released"]) * acc(r, tf(st["date"]))
        for q in spec["past_service_cost"]:
            parts["on_past_service_cost"] += Decimal(q["amount"]) * acc(r, tf(q["date"]))
        if convention == "OPENING_ONLY":
            parts = {k: (v if k == "on_opening" else Decimal(0)) for k, v in parts.items()}
        ic = pence(sum(parts.values(), Decimal(0)))
    lv = spec["revaluation"]
    L = [Decimal(lv[k]) for k in ("L0_closing_data_opening_assumptions", "L1_after_demographic", "L2_after_discount", "L3_closing")]
    lines = {"SERVICE_COST": sc, "INTEREST_COST": ic, "BENEFITS_PAID": -sum((a for _, a, _ in pays), Decimal(0)),
             "SETTLEMENT_PAYMENT": -Decimal(st["cash"]) if st else Decimal(0),
             "SETTLEMENT_GAIN_LOSS": (Decimal(st["cash"]) - Decimal(st["reserve_released"])) if st else Decimal(0),
             "PAST_SERVICE_COST": sum((Decimal(q["amount"]) for q in spec["past_service_cost"]), Decimal(0)),
             "EXPERIENCE": sum((Decimal(i["amount"]) for i in spec["experience_items"]), Decimal(0)),
             "DEMOGRAPHIC_ASSUMPTION": L[1] - L[0], "FINANCIAL_ASSUMPTION_DISCOUNT": L[2] - L[1], "FINANCIAL_ASSUMPTION_INFLATION": L[3] - L[2]}
    closing = Decimal(closing)
    resid = closing - o - sum(lines.values(), Decimal(0))
    expected = o + sum((v for k, v in lines.items() if k in ("SERVICE_COST", "INTEREST_COST", "BENEFITS_PAID", "SETTLEMENT_PAYMENT", "SETTLEMENT_GAIN_LOSS", "PAST_SERVICE_COST")), Decimal(0))
    return {"opening": o, "lines": lines, "closing": closing, "residual": resid, "interest_parts": {k: pence(v) for k, v in parts.items()},
            "expected_closing": expected, "L0_minus_expected": L[0] - expected}


def _plan_a_pays(fx11):
    rows = [x for x in fx11["plan_a"]["ledger"] if x["code"] in ("PENSION", "LUMPSUM", "TRANSFER_OUT")]
    pays = [(x["date"], -Decimal(x["amount"]), x["code"]) for x in rows if x["code"] != "TRANSFER_OUT"]
    total = -sum((Decimal(x["amount"]) for x in rows), Decimal(0))
    return pays, total, rows


def _drift(fx):
    ds = fx["drift_study"]
    cf = sorted((int(k), Q(v)) for k, v in ds["cash_flows"].items())
    r, dl = Q(ds["flat_rate"]), Q(ds["demographic_drift_per_year"])

    def pv(rate, k=0):
        return sum((a / (1 + rate) ** (t - k) for t, a in cf if t >= k), Q(0))

    def dc(rate, k=0):
        p = pv(rate, k)
        d = sum(((t - k) * a / (1 + rate) ** (t - k + 1) for t, a in cf if t >= k), Q(0)) / p
        c = sum(((t - k) * (t - k + 1) * a / (1 + rate) ** (t - k + 2) for t, a in cf if t >= k), Q(0)) / p
        return d, c

    L0 = pv(r)
    D0, C0 = dc(r)
    rows = {}
    for k in ds["years"]:
        exp_k = pv(r, k)  # expected value at k with no rate move: what remains, discounted at the unchanged rate
        roll = L0 * (1 + r) ** k - sum((a * (1 + r) ** (k - t) for t, a in cf if t < k), Q(0))
        Dk, Ck = dc(r, k)
        for bp in ds["rate_moves_bp"]:
            d = Q(bp, 10000)
            er = pv(r + d, k)
            ex = er * (1 + dl) ** k
            rows[(k, bp)] = {"expected": exp_k, "roll_identity": roll - exp_k, "exact_rate_only": er, "exact": ex,
                             "linear_stale": exp_k * (1 - D0 * d), "dc_stale": exp_k * (1 - D0 * d + C0 * d * d / 2),
                             "dc_refreshed": exp_k * (1 - Dk * d + Ck * d * d / 2)}
    return {"L0": L0, "D0": D0, "C0": C0, "rows": rows}


def _aurelia(fx):
    a = fx["aurelia"]
    out = {}
    for code in ("AUK", "ACE"):
        s = a[code]
        pays = [(f["date"], Decimal(f["amount"]), "PENSION") for f in s["benefit_flows"]]
        spec = {"opening_dbo": s["opening_dbo"], "discount_rate_opening": s["discount_rate_opening"], "service_cost": s["service_cost"],
                "settlement": None, "past_service_cost": [], "experience_items": s["experience_items"],
                "revaluation": {"L0_closing_data_opening_assumptions": "0", "L1_after_demographic": s["demographic"],
                                "L2_after_discount": str(Decimal(s["demographic"]) + Decimal(s["financial"])),
                                "L3_closing": str(Decimal(s["demographic"]) + Decimal(s["financial"]))}}
        b = _db_bridge(fx, spec, pays, s["closing_dbo"])
        b["lines"].pop("SETTLEMENT_PAYMENT"); b["lines"].pop("SETTLEMENT_GAIN_LOSS"); b["lines"].pop("FINANCIAL_ASSUMPTION_INFLATION")
        b["residual"] = b["closing"] - b["opening"] - sum(b["lines"].values(), Decimal(0))
        out[code] = b
    rates = {k: Q(v) for k, v in a["fx"]["rates"].items()}
    avg = Q(a["fx"]["average_rate"])
    ace = out["ACE"]
    g = {}
    for k, v in ace["lines"].items():
        if k == "BENEFITS_PAID":
            g[k] = pence(sum((-Q(f["amount"]) / rates[f["date"]] for f in a["ACE"]["benefit_flows"]), Q(0)))
        elif k in ("SERVICE_COST", "INTEREST_COST"):
            g[k] = pence(Q(v) / avg)
        else:
            g[k] = pence(Q(v) / rates[fx["period"]["end"]])
    op = pence(Q(ace["opening"]) / rates[fx["period"]["start"]])
    cl = pence(Q(ace["closing"]) / rates[fx["period"]["end"]])
    g["FX_TRANSLATION"] = cl - op - sum(g.values(), Decimal(0))
    out["ACE_GBP"] = {"opening": op, "closing": cl, "lines": g}
    out["GROUP"] = {"opening": out["AUK"]["opening"] + op, "closing": out["AUK"]["closing"] + cl}
    return out


EXPECTED_ACCEPTANCE = {"S01": "PASS", "S02": "PASS", "S03": "UnreconciledBenefitOutflowError", "S04": "MisclassifiedBridgeItemError",
                       "S05": "MisclassifiedBridgeItemError", "S06": "MisclassifiedBridgeItemError", "S07": "MisclassifiedBridgeItemError",
                       "S08": "MisclassifiedBridgeItemError", "S09": "MisclassifiedBridgeItemError", "S10": "UnreconciledBenefitOutflowError"}
EXPECTED_NAIVE_PASS = {"S01", "S02", "S04", "S05", "S06", "S07", "S08", "S09"}


def expected() -> dict:
    fx, fx11 = _fx()
    pays, total, rows = _plan_a_pays(fx11)
    out = {"benefit_total": total, "benefit_rows": len(rows), "pensions": sum((a for _, a, c in pays if c == "PENSION"), Decimal(0)),
           "lump_sum": sum((a for _, a, c in pays if c == "LUMPSUM"), Decimal(0)),
           "transfer": -sum((Decimal(x["amount"]) for x in rows if x["code"] == "TRANSFER_OUT"), Decimal(0))}
    cl = fx["consumes"]["ch10"]["closing"]
    for basis in ("ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS"):
        sp = fx["plan_a"]["bases"][basis]
        out[("PLAN_A", basis)] = _db_bridge(fx, sp, pays, cl["PLAN_A"][basis])
        for conv in ("MID_YEAR", "OPENING_ONLY"):
            out[("PLAN_A", basis, conv)] = _db_bridge(fx, sp, pays, cl["PLAN_A"][basis], conv)["lines"]["INTEREST_COST"]
        # approximate roll-forward from opening-assumption sensitivities
        lv = sp["revaluation"]
        b = out[("PLAN_A", basis)]
        nom_bp = -Q(fx["opening_assumptions"]["nominal_shift"]) * 10000
        inf_bp = -Q(fx["opening_assumptions"]["inflation_shift"]) * 10000
        lin = -Q(lv["pv01_opening_assumptions"]) * nom_bp + Q(lv["ie01_opening_assumptions"]) * inf_bp
        gam = Q(lv["convexity_bump_up"]) + Q(lv["convexity_bump_dn"]) - 2 * Q(lv["centre"])
        out[("APPROX", basis)] = {"linear_financial": pence(lin), "convexity_term": pence(gam * nom_bp * nom_bp / 2),
                                  "approx_linear": pence(Q(b["expected_closing"]) + Q(pence(lin))),
                                  "approx_with_convexity": pence(Q(b["expected_closing"]) + Q(pence(lin)) + Q(pence(gam * nom_bp * nom_bp / 2)))}
    mpays = [(f["date"], Decimal(f["amount"]), "PENSION") for f in fx["mldb"]["benefit_flows"]]
    for basis in ("ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS"):
        out[("MLDB", basis)] = _db_bridge(fx, fx["mldb"]["bases"][basis], mpays, cl["MLDB"][basis])
    out["drift"] = _drift(fx)
    out["aurelia"] = _aurelia(fx)
    a = out[("PLAN_A", "ACCOUNTING_IAS19")]
    out["bug_a_delta"] = out[("PLAN_A", "ACCOUNTING_IAS19", "OPENING_ONLY")] - a["lines"]["INTEREST_COST"]
    out["bug_b_reported_discount"] = a["lines"]["FINANCIAL_ASSUMPTION_DISCOUNT"] - total
    r3 = out["drift"]["rows"][(3, 100)]
    out["bug_c_error"] = r3["linear_stale"] - r3["exact"]
    out["acceptance"] = EXPECTED_ACCEPTANCE
    out["naive_pass"] = EXPECTED_NAIVE_PASS
    return out


if __name__ == "__main__":
    e = expected()
    for k in (("PLAN_A", "ACCOUNTING_IAS19"), ("PLAN_A", "TECHNICAL_PROVISIONS"), ("MLDB", "ACCOUNTING_IAS19"), ("MLDB", "TECHNICAL_PROVISIONS")):
        print(k, e[k]["opening"], {kk: str(v) for kk, v in e[k]["lines"].items()}, "resid", e[k]["residual"], "L0-exp", e[k]["L0_minus_expected"])
    print("benefits", e["benefit_total"], e["pensions"], e["lump_sum"], e["transfer"])
    print("bug a", e["bug_a_delta"], "bug b", e["bug_b_reported_discount"], "bug c", pence(e["bug_c_error"]))
    print("aurelia", e["aurelia"]["ACE_GBP"]["lines"]["FX_TRANSLATION"], e["aurelia"]["GROUP"])
