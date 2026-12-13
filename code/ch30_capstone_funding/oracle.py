"""Independent oracle for the Chapter 30 capstone lab (SYNTHETIC).

Recomputes every quoted figure with exact rational arithmetic (fractions.Fraction) from the fixture alone, using its own
encoding of which assumption families reach which measures (written separately from the engine's dependency graph),
and compares the engine's outputs, with or without planted bugs, against it. Python 3.13 standard library only.
"""
from __future__ import annotations

import sys
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ch30_capstone_funding import capstone as cf  # noqa: E402

# the oracle's own propagation rule: which families of assumption reach which measures
FAMILY_REACH = {
    "TP_DISCOUNT": {"TP.L", "TP.DISCOUNT_RATE", "TP.FL", "TP.DEFICIT", "TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL", "COMMITTEE.HEADLINE"},
    "TP_DEMOGRAPHIC": {"TP.L", "TP.FL", "TP.DEFICIT", "TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL", "COMMITTEE.HEADLINE"},
    "IAS19": {"IAS19.L", "IAS19.SURPLUS", "IAS19.FL"},
    "BUYOUT": {"BUYOUT.L", "BUYOUT.FL"},
    "S179": {"S179.L", "S179.FL"},
    "RECOVERY": {"TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL"},
    "DATA": {"TP.L", "TP.FL", "TP.DEFICIT", "TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL", "COMMITTEE.HEADLINE",
             "IAS19.L", "IAS19.SURPLUS", "IAS19.FL", "S179.L", "S179.FL", "BUYOUT.L", "BUYOUT.FL"},
    "ASSETS": {"ASSETS", "TP.FL", "TP.DEFICIT", "TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL", "COMMITTEE.HEADLINE",
               "IAS19.SURPLUS", "IAS19.FL", "S179.FL", "BUYOUT.FL"},
}
KEY_FAMILY = {"TP.GROWTH_PREMIUM": "TP_DISCOUNT", "TP.METHOD": "TP_DISCOUNT", "TP.LONGEVITY_YEARS": "TP_DEMOGRAPHIC", "IAS19.DISCOUNT": "IAS19",
              "IAS19.LONGEVITY_YEARS": "IAS19", "IAS19.BASIS_STATUS": "IAS19", "BUYOUT.PRICING_PCT": "BUYOUT", "S179.FACTOR_PCT": "S179", "RECOVERY.PHI": "RECOVERY",
              "RECOVERY.N": "RECOVERY", "COMMON.DATA_PCT": "DATA", "COMMON.ASSET_ADJ": "ASSETS"}


def r2(x: F) -> F:
    """Round half up to 2 dp, exactly."""
    s = 1 if x >= 0 else -1
    y = abs(x) * 100
    n = y.numerator // y.denominator
    if (y - n) * 2 >= 1:
        n += 1
    return F(s * n, 100)


def r4(x: F) -> F:
    s = 1 if x >= 0 else -1
    y = abs(x) * 10000
    n = y.numerator // y.denominator
    if (y - n) * 2 >= 1:
        n += 1
    return F(s * n, 10000)


def Fd(x) -> F:
    return F(str(x))


def ann(deficit: F, n: int, i: F) -> F:
    if deficit <= 0:
        return F(0)
    return deficit * i / (1 - 1 / (1 + i) ** n)


def oracle_values(plan: dict, a: dict) -> dict:
    tp, ia = plan["tp"], plan["ias19"]
    w = {k: Fd(v) for k, v in tp["weights"].items()}
    e0 = {k: Fd(v) for k, v in tp["premia"].items()}

    def prem(g):
        e = dict(e0)
        e["GROWTH"] = Fd(g)
        return sum(w[k] * e[k] for k in w)

    def marg(meth, g):
        f = Fd(tp["prudence"])
        if meth == "M1":
            return f * prem(g)
        if meth == "M2":
            return f * prem(tp["growth"])
        return max(f * prem(g), Fd(tp["floor"]))
    data = Fd(a["COMMON.DATA_PCT"])
    A = Fd(plan["assets"]["value"]) + Fd(a["COMMON.ASSET_ADJ"])
    L0 = Fd(tp["L0"])
    m0, m = marg(tp["method"], tp["growth"]), marg(a["TP.METHOD"], a["TP.GROWTH_PREMIUM"])
    TL = L0 * (1 + data) - Fd(tp["duration"]) * (m - m0) * L0 + L0 * Fd(tp["longevity_sens"]) * Fd(a["TP.LONGEVITY_YEARS"])
    i = Fd(tp["gilt"]) + m
    deficit = TL - A
    credit = Fd(a["RECOVERY.PHI"]) * max(prem(a["TP.GROWTH_PREMIUM"]) - m, F(0)) * A
    pay = max(ann(deficit, int(a["RECOVERY.N"]), i) - credit, F(0))
    IL = Fd(ia["L0"]) * (1 + data) - Fd(ia["duration"]) * (Fd(a["IAS19.DISCOUNT"]) - Fd(ia["discount"])) * Fd(ia["L0"]) + Fd(ia["L0"]) * Fd(ia["longevity_sens"]) * Fd(a["IAS19.LONGEVITY_YEARS"])
    SL = Fd(plan["s179"]["L0"]) * (1 + data + Fd(a["S179.FACTOR_PCT"]))
    BL = Fd(plan["buyout"]["L0"]) * (1 + data + Fd(a["BUYOUT.PRICING_PCT"]))
    fl = A / TL * 100
    head = F(round(fl * 10), 10) if abs(fl * 10 - round(fl * 10)) != F(1, 2) else F(int(fl * 10) + 1, 10)
    return {"ASSETS": A, "TP.L": TL, "TP.DISCOUNT_RATE": i, "TP.FL": fl, "TP.DEFICIT": deficit, "TP.PAYMENT": pay, "TREASURY.CASH_12M": pay,
            "TREASURY.SCHEDULE_TOTAL": pay * int(a["RECOVERY.N"]), "COMMITTEE.HEADLINE": head, "IAS19.L": IL, "IAS19.SURPLUS": A - IL,
            "IAS19.FL": A / IL * 100, "S179.L": SL, "S179.FL": A / SL * 100, "BUYOUT.L": BL, "BUYOUT.FL": A / BL * 100, "_credit": credit, "_margin": m}


def same(engine_vals: dict, ov: dict, mids=None) -> bool:
    mids = mids or [m for m in ov if not m.startswith("_")]
    return all(r4(Fd(engine_vals[m])) == r4(ov[m]) for m in mids)


def checks(bugs=()) -> list[dict]:
    ctx = cf.load()
    p = ctx["plan_a"]
    a1 = cf.initial_assumptions(p)
    vs = cf.versions(ctx, bugs)
    out = []

    def add(name, ok):
        out.append({"check": name, "ok": bool(ok)})

    # own assumption states for each version
    a2 = {**a1, "COMMON.DATA_PCT": "0.0025"}
    a3 = {**a2, "TP.GROWTH_PREMIUM": ctx["trail"][3]["changes"][0]["value"], "TP.BASIS_STATUS": "APPROVED_BASIS"}
    aE = {**a3, "TP.LONGEVITY_YEARS": "0.5"}
    o1, o2, o3, oE = (oracle_values(p, x) for x in (a1, a2, a3, aE))
    c29 = ctx["consumes"]["CH29-1.0.0"]
    add("O01 V1 equals the Chapter 29 anchor", r2(o1["TP.DEFICIT"]) == F("111092.53") and r4(o1["TP.FL"]) == F("97.8112") and same(vs["V1"]["values"], o1))
    add("O02 V1 contribution equals the Chapter 29 base row", r2(o1["TP.PAYMENT"]) == Fd(c29["conditional_schedule_6y"]["BASE"]) and r2(Fd(vs["V1"]["values"]["TP.PAYMENT"])) == r2(o1["TP.PAYMENT"]))
    add("O03 margins before and after approval", o1["_margin"] == F("0.010875") and o3["_margin"] == F("0.010021875"))
    add("O04 V2 data certificate on all four bases", all(r2(Fd(vs["V2"]["values"][m])) == r2(o2[m]) for m in cf.LIABILITY) and same(vs["V2"]["values"], o2))
    add("O05 V3 technical provisions exact", r2(Fd(vs["V3"]["values"]["TP.L"])) == r2(Fd(p["tp"]["L0"]) * F("1.0025") + 17 * F("0.000853125") * Fd(p["tp"]["L0"])))
    add("O06 V3 funding level and deficit", same(vs["V3"]["values"], o3, ["TP.FL", "TP.DEFICIT"]))
    add("O07 V3 contribution (exact annuity)", r2(Fd(vs["V3"]["values"]["TP.PAYMENT"])) == r2(o3["TP.PAYMENT"]))
    add("O08 V3 treasury cash and schedule total", same(vs["V3"]["values"], o3, ["TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL"]))
    add("O09 V3 committee headline", Fd(vs["V3"]["values"]["COMMITTEE.HEADLINE"]) == o3["COMMITTEE.HEADLINE"])
    add("O10 basis approval leaves IAS 19, s179, buy-out and assets unchanged",
        all(Fd(vs["V3"]["values"][m]) == Fd(vs["V2"]["values"][m]) for m in ("ASSETS", "IAS19.L", "IAS19.SURPLUS", "IAS19.FL", "S179.L", "S179.FL", "BUYOUT.L", "BUYOUT.FL"))
        and same(vs["V3"]["values"], o3, ["IAS19.L", "IAS19.SURPLUS", "S179.FL", "BUYOUT.FL"]))
    r = ctx["consumes"]["CH28-1.0.0"]["reported_close"]
    A0, Lp = Fd(r["assets"]), Fd(r["liabilities"])
    br = cf.tp_bridge(ctx, bugs)
    steps = [Fd(s["dDeficit"]) for s in br["steps"]]
    add("O11 proxy-to-approved bridge has zero residual", (o3["TP.DEFICIT"] - (Lp - A0)) - sum(steps, F(0)) == 0 and Fd(br["residual"]) == 0)
    add("O12 V0 proxy ratio", r4(A0 / Lp * 100) == F("101.4857"))
    a3n = {**a1, "TP.GROWTH_PREMIUM": "0.03075"}
    add("O13 Chapter 29 central row reproduced without data", r2(oracle_values(p, a3n)["TP.PAYMENT"]) == Fd(c29["conditional_schedule_6y"]["REVIEWER_CENTRAL"]))
    add("O14 examiner sensitivity E1", same(vs["E1"]["values"], oE) and r2(oE["TP.L"] - o3["TP.L"]) == r2(Fd(p["tp"]["L0"]) * F("0.032") * F("0.5")))
    acc = cf.acceptance(ctx, bugs)
    ok_sets, ok_vals = True, True
    for e, row in zip(ctx["acceptance_changes"], acc):
        fam = set().union(*(FAMILY_REACH[KEY_FAMILY[c["key"]]] for c in e["changes"]))
        ae = dict(a3)
        for c in e["changes"]:
            ae[c["key"]] = c["value"]
        oe = oracle_values(p, ae)
        num_moved = {m for m in cf.MEASURES if r4(oe[m]) != r4(o3[m]) or m in fam and m in ("COMMITTEE.HEADLINE",) and oe[m] != o3[m]}
        ok_sets &= set(row["moved"]) <= fam and num_moved <= set(row["moved"])
        ok_vals &= same(row["after"]["values"], oe)
    add("O15 acceptance: moved sets within the basis reach", ok_sets)
    add("O16 acceptance: incremental values equal exact recomputation", ok_vals)
    vw = cf.views(ctx, "V3", bugs)
    con = cf.consistency(vw)
    sup = [c for c in vw["TRUSTEES"]["cells"] if c["cell"] == "COUNT.HALDEN_PENSIONERS"][0]
    add("O17 views agree on shared cells; small cell suppressed", not con["mismatches"] and sup["state"] == "SUPPRESSED" and ctx["plan_a"]["counts"]["HALDEN_PENSIONERS"] < ctx["disclosure"]["k"])
    com = cf.commentary(ctx)
    add("O18 commentary second marker", [r["codes"] for r in com["TREASURY"]["draft"]][2] == ["FOREIGN_MEASURE"] and "IAS19.SURPLUS" not in ctx["views"]["TREASURY"]["cells"]
        and com["TRUSTEES"]["draft"][1]["codes"] == ["WRONG_BASIS"] and com["FINANCE"]["draft"][1]["codes"] == ["FIGURE_MISMATCH"]
        and r2(o1["IAS19.L"]) != r2(o3["IAS19.L"]))
    cl = cf.challenge_log(ctx, bugs)
    rows = {x["id"]: x for x in cl["rows"]}
    truth = {"C04": r4(o3["IAS19.L"]) == r4(o2["IAS19.L"]), "C05": r4(o3["BUYOUT.FL"]) == r4(o2["BUYOUT.FL"]), "C24": r4(oE["IAS19.L"]) == r4(o3["IAS19.L"]),
             "C22": r4(o2["IAS19.L"]) != r4(o1["IAS19.L"]), "C08": r2(o3["TP.PAYMENT"]) != r2(o1["TP.PAYMENT"])}
    add("O19 claim truths and refusal count", all(rows[k]["verdict"] == "REFUSED" for k, v in truth.items() if v) and all(truth.values()) and cl["refused"] == 16 and cl["supported"] == 8)
    so = cf.signoff(ctx)
    add("O20 sign-offs valid by role and date, in order", so["status"] == "SIGNED" and all(x["valid"] for x in so["rows"]) and not so["order_breaks"])
    ex = cf.exception_summary(ctx)
    add("O21 exception queue: no open HIGH; disclosed", not ex["open_high"] and not ex["undisclosed_open"] and ex["pack_status"] == "ISSUED_WITH_DISCLOSED_EXCEPTIONS")
    cap = Fd(p["recovery"]["cap"])
    add("O22 Chapter 29 conditions met", F("0.028") <= F("0.03075") <= F("0.034") and o3["TP.PAYMENT"] <= cap and all(c["satisfied"] for c in cf.ch29_conditions(ctx)))
    gp = cf.group_panel(ctx)
    ml = ctx["other_plans"]["MLDB"]
    add("O23 group panel lists, never sums", all(not g["summed"] for g in gp) and gp[1]["display"] == f"{float(r4(Fd(ml['assets']) / Fd(ml['tp']) * 100)):.4f}%")
    add("O24 Northbridge refused", rows["C16"]["code"] == "INAPPLICABLE_DC_PLAN" and "INAPPLICABLE_DC_PLAN" in gp[4]["refusals"][0])
    # Applied Examination 6
    xp = ctx["exam6"]["plan"]
    xa0 = cf.initial_assumptions(xp)
    xa1 = {**xa0, "TP.GROWTH_PREMIUM": "0.0290", "TP.BASIS_STATUS": "APPROVED_BASIS"}
    xa2 = {**xa1, "RECOVERY.PHI": "0"}
    xr = {**xa0, "IAS19.DISCOUNT": "0.0510", "IAS19.BASIS_STATUS": "ESTIMATE"}
    ox0, ox1, ox2, oxr = (oracle_values(xp, x) for x in (xa0, xa1, xa2, xr))
    E6 = cf.exam_cases(ctx, bugs)
    add("O25 Exam 6 main (basis approval)", same(E6["main"]["values"], ox1) and r2(ox1["TP.L"]) == F("43002570") and set(E6["main"]["moved"]) <= FAMILY_REACH["TP_DISCOUNT"])
    add("O26 Exam 6 Z2 (outperformance removed)", same(E6["z2"]["values"], ox2) and set(E6["z2"]["moved"]) == FAMILY_REACH["RECOVERY"] and r2(ox1["_credit"]) == r2(Fd(E6["credit"])))
    add("O27 Exam 6 reassessment (IAS 19 only)", same(E6["reassess"]["values"], oxr) and E6["reassess"]["status"]["IAS19.SURPLUS"] == "ESTIMATE" and set(E6["reassess"]["moved"]) == FAMILY_REACH["IAS19"])
    ace = ctx["exam6"]["change_z1"]["ace"]
    add("O28 Exam 6 Z1 (jurisdiction switch)", Fd(E6["z1"]["ace_iorp_surplus_eur"]) == Fd(ace["assets"]) - Fd(ace["iorp"]) and E6["z1"]["transfer"] == "NOT_TRANSFERABLE"
        and E6["z1"]["combined_funding"] == "MEASUREMENT_DATE_MISMATCH")
    rank = ["PROXY", "SENSITIVITY", "INDICATIVE", "ESTIMATE", "PRELIMINARY", "APPROVED_BASIS", "CERTIFIED", "FINAL"]
    st = vs["V3"]["status"]
    add("O29 derived status is the worst input status", st["TP.FL"] == "APPROVED_BASIS" and st["BUYOUT.FL"] == "INDICATIVE" and st["IAS19.SURPLUS"] == "ESTIMATE"
        and all(rank.index(st[m]) <= min(rank.index(st[d]) for d in cf.GRAPH[m][2] if d in cf.GRAPH) for m in cf.MEASURES if any(d in cf.GRAPH for d in cf.GRAPH[m][2])))
    add("O30 no approved-basis figure is labelled certified", all(st[m] != "CERTIFIED" for m in cf.MEASURES) and vs["E1"]["status"]["TP.FL"] == "SENSITIVITY")
    return out


def run(bugs=()) -> dict:
    cs = checks(bugs)
    return {"passed": sum(c["ok"] for c in cs), "total": len(cs), "failed": [c["check"] for c in cs if not c["ok"]]}


def bug_catch() -> dict:
    return {b: run((b,))["failed"] for b in ("a", "b", "c")}


if __name__ == "__main__":
    r = run()
    print(f"oracle {r['passed']}/{r['total']}", r["failed"])
    for b, f in bug_catch().items():
        print("bug", b, len(f), f)
