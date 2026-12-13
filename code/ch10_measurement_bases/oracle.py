#!/usr/bin/env python3
"""Independent oracle for the Chapter 10 basis crosswalk (fixture CH10-1.0.0, consuming CH9-1.0.0).

Never imports the lab, curve_grid or any earlier chapter's code. Reads only fixture_ch10.json and the CH9 fixture it
names. Uses different arithmetic on purpose:
  - Decimal at 60 significant digits, ROUND_HALF_EVEN (the lab inherits 50 digits, ROUND_HALF_UP);
  - spot rates as sums of triangular ("hat") basis functions; margins and shifts added to z(t) at each payment time;
  - discount factors by a direct negative power; CPI forwards from cumulative RPI index levels;
  - member index ratios by forward running products (no division);
  - the PPF-style wind-up expense by closed-form band arithmetic (min/max), not a loop over bands;
  - every bridge step valued from scratch as a full hybrid valuation, then summed;
  - the single equivalent rate by bisection;
  - the comparison policy (acceptance challenge) restated as a pure rule on metadata.
"""
from __future__ import annotations

import json
from decimal import Decimal as D, Context, ROUND_HALF_EVEN, localcontext
from fractions import Fraction as Q
from pathlib import Path

HERE = Path(__file__).resolve().parent
FX = json.loads((HERE / "fixture_ch10.json").read_text(encoding="utf-8"))
F9 = json.loads((HERE.parents[1] / FX["consumes"]["path"]).read_text(encoding="utf-8"))
C = Context(prec=60, rounding=ROUND_HALF_EVEN)
BP = D("0.0001")
TEN = F9["tenors"]
ORDER = FX["order"]
COMP = ("curve", "mortality", "benefits", "expenses")


def d(s) -> D:
    with localcontext(C):
        if isinstance(s, Q):
            return D(s.numerator) / D(s.denominator)
        if isinstance(s, str) and "/" in s:
            return d(Q(s))
        return D(s)


def hat(i: int, t: int) -> D:
    a = TEN[i]
    with localcontext(C):
        if i == 0 and t <= a:
            return D(1)
        if i == len(TEN) - 1 and t >= a:
            return D(1)
        if i > 0 and TEN[i - 1] <= t <= a:
            return D(t - TEN[i - 1]) / D(a - TEN[i - 1])
        if i < len(TEN) - 1 and a <= t <= TEN[i + 1]:
            return D(TEN[i + 1] - t) / D(TEN[i + 1] - a)
        return D(0)


def nodes(name: str) -> list[D]:
    return [d(F9["curves"][name]["spot"][str(t)]) for t in TEN]


def basis_nodes(basis: str) -> list[D]:
    b = FX["bases"][basis]
    out = [D(0)] * len(TEN)
    with localcontext(C):
        for c in b["curve"]:
            out = [x + y for x, y in zip(out, nodes(c))]
        return [x + d(b["margin"]) for x in out]


def df(ns: list[D], t: int, shift: D = D(0)) -> D:
    if t == 0:
        return D(1)
    with localcontext(C):
        z = sum((ns[i] * hat(i, t) for i in range(len(TEN))), D(0)) + shift
        return (1 + z) ** (-t)


def cpi_forwards(horizon: int, shift: D = D(0)) -> dict[int, D]:
    be = nodes("GBP_RPI_BREAKEVEN")
    w = F9["wedge"]
    with localcontext(C):
        lvl = {0: D(1)}
        for k in range(1, horizon + 1):
            z = sum((be[i] * hat(i, k) for i in range(len(TEN))), D(0)) + shift
            lvl[k] = (1 + z) ** k
        out = {}
        for k in range(1, horizon + 1):
            wk = d(w["pre_2030"]) if k <= w["last_pre_reform_forward_year"] else d(w["post_2030"])
            out[k] = (lvl[k] / lvl[k - 1]) / (1 + wk) - 1
        return out


def lpi(f: D, cap: D, floor: D) -> D:
    return min(max(f, floor), cap)


def members(plan: str) -> list[dict]:
    if plan == "PLAN_A":
        ms = json.loads(json.dumps(F9["plan_a"]))
        for m in ms:
            m["weights"]["SB2"] = FX["weights_extra"]["plan_a"]["SB2"][m["member_token"]]
        return ms
    if plan == "MLDB":
        ms = json.loads(json.dumps(F9["mldb"]))
        for m in ms:
            m["weights"].update(FX["weights_extra"]["mldb"][m["member_token"]])
        return ms
    raise ValueError(plan)


def flows(ms: list[dict], mort: str, ben_basis: str, inf_shift: D = D(0)) -> dict[int, D]:
    ben = FX["bases"][ben_basis]["benefits"]
    level = d(ben["non_pensioner_level"])
    caps = {s: dict(v) for s, v in F9["caps"].items()}
    for s, v in ben["caps_override"].items():
        caps[s].update(v)
    hz = max(int(y) for m in ms for y in m["weights"][mort])
    fwd = cpi_forwards(hz, inf_shift)
    first = d(F9["first_increase_rate"])
    out = {y: D(0) for y in range(1, hz + 1)}
    with localcontext(C):
        for m in ms:
            f0 = int(m["first_plan_year"])
            ws = {int(y): d(w) for y, w in m["weights"][mort].items()}
            lv = D(1) if m["status"] == "RETIRED" else level
            for s, v in m["segments"].items():
                cap, floor = d(caps[s]["cap"]), d(caps[s]["floor"])
                ratio = d(v) * lv
                if m["status"] == "RETIRED":
                    ratio *= 1 + lpi(first, cap, floor) * D(int(m["first_increase_months"])) / 12
                for y in range(f0, hz + 1):
                    if y > f0:
                        ratio *= 1 + lpi(fwd[y - 1], cap, floor)
                    if y in ws:
                        out[y] += ratio * ws[y]
    return out


def pv(fl: dict[int, D], ns: list[D], shift: D = D(0)) -> D:
    with localcontext(C):
        return sum((a * df(ns, y - 1, shift) for y, a in fl.items()), D(0))


def wind_up(L: D) -> D:
    with localcontext(C):
        w = (D("0.05") * min(L, D(4000000)) + D("0.015") * max(D(0), min(L, D(20000000)) - D(4000000))
             + D("0.008") * max(D(0), min(L, D(340000000)) - D(20000000)))
        return min(w, D(3000000))


def install(ms: list[dict]) -> D:
    tot = D(0)
    for m in ms:
        if m["status"] != "RETIRED":
            tot += 750
        else:
            a = int(m["age_at_valuation"])
            tot += 650 if a < 60 else 550 if a < 70 else 500 if a < 80 else 400
    return D(tot)


def expense(basis: str, pvb: D, ms: list[dict]) -> D:
    e = FX["bases"][basis]["expenses"]
    with localcontext(C):
        if e["kind"] == "NONE":
            return D(0)
        if e["kind"] == "PROPORTIONAL":
            return pvb * d(e["rate"])
        return wind_up(pvb) + install(ms)


def L(plan: str, spec: dict, rate_shift: D = D(0), inf_shift: D = D(0)) -> D:
    ms = members(plan)
    fl = flows(ms, FX["bases"][spec["mortality"]]["mortality"], spec["benefits"], inf_shift)
    pvb = pv(fl, basis_nodes(spec["curve"]), rate_shift)
    with localcontext(C):
        return pvb + expense(spec["expenses"], pvb, ms)


def flat(fl, r: D) -> D:
    with localcontext(C):
        return sum((a * (1 + r) ** (-(y - 1)) for y, a in fl.items()), D(0))


def sedr(fl, target: D) -> D:
    lo, hi = D("-0.5"), D("0.5")
    with localcontext(C):
        for _ in range(170):
            mid = (lo + hi) / 2
            if flat(fl, mid) > target:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2


def full(basis: str) -> dict:
    return {c: basis for c in COMP}


def row(plan: str, basis: str) -> dict:
    s = full(basis)
    ms = members(plan)
    fl = flows(ms, FX["bases"][basis]["mortality"], basis)
    pvb = pv(fl, basis_nodes(basis))
    with localcontext(C):
        tot = pvb + expense(basis, pvb, ms)
        A = d(FX["assets"][plan]["value"])
        p01 = (L(plan, s, -BP) - L(plan, s, BP)) / 2
        i01 = (L(plan, s, inf_shift=BP) - L(plan, s, inf_shift=-BP)) / 2
        return {"liability": tot, "pv_benefits": pvb, "expenses": tot - pvb, "assets": A, "surplus": A - tot,
                "funding_ratio": A / tot * 100, "pv01": p01, "ie01": i01, "duration": p01 / (tot * BP), "sedr": sedr(fl, pvb)}


def bridge(plan: str, a: str, b: str, order=None) -> dict:
    order = order or FX["bridge_order"]
    spec, prev = full(a), L(plan, full(a))
    start, steps = prev, {}
    for c in order:
        spec = dict(spec)
        spec[c] = b
        v = L(plan, spec)
        with localcontext(C):
            steps[c] = v - prev
        prev = v
    end = L(plan, full(b))
    with localcontext(C):
        return {"start": start, "end": end, "steps": steps, "residual": end - start - sum(steps.values(), D(0))}


def comparison_allowed(a: dict, b: dict, decl: dict | None) -> tuple[bool, str]:
    """Policy restated: purposes labelled; a different basis needs a declaration naming both bases, both purposes,
    a declarer and a reason; same date; same data; same plan."""
    if not a.get("purpose_label") or not b.get("purpose_label"):
        return False, "UnlabelledBasisComparisonError"
    if a["basis"] != b["basis"] and decl is None:
        return False, "UnlabelledBasisComparisonError"
    if decl is not None:
        if not str(decl.get("declared_by", "")).strip() or not str(decl.get("reason", "")).strip():
            return False, "UnlabelledBasisComparisonError"
        if (decl["from_basis"], decl["to_basis"]) != (a["basis"], b["basis"]) or (decl["from_purpose"], decl["to_purpose"]) != (a["purpose_label"], b["purpose_label"]):
            return False, "DeclarationMismatchError"
    if a["valuation_date"] != b["valuation_date"]:
        return False, "ValuationDateMismatchError"
    if a["data_digest"] != b["data_digest"] or a["plan"] != b["plan"]:
        return False, "CashFlowReconciliationError"
    return True, "COMPARED"


def scalar_bug() -> dict:
    pa = L("PLAN_A", full("ACCOUNTING_IAS19"))
    pb = L("PLAN_A", full("BUYOUT_SYN"))
    with localcontext(C):
        k = pb / pa
        mi, mb = L("MLDB", full("ACCOUNTING_IAS19")), L("MLDB", full("BUYOUT_SYN"))
        return {"k": k, "mldb_error": k * mi - mb, "mldb_true_k": mb / mi}


def expected() -> dict:
    rows = {b: row("PLAN_A", b) for b in ORDER}
    mrows = {b: row("MLDB", b) for b in ORDER}
    brs = {(a, b): bridge("PLAN_A", a, b) for a in ORDER for b in ORDER if a != b}
    a, t = rows["ACCOUNTING_IAS19"], rows["TECHNICAL_PROVISIONS"]
    with localcontext(C):
        bugs = {"a_displayed": a["assets"] / a["liability"] * 100, "a_error_points": a["assets"] / a["liability"] * 100 - t["funding_ratio"],
                "a_netted": a["surplus"] + t["surplus"], "b_misattributed": t["surplus"] - a["surplus"], "c": scalar_bug()}
    return {"rows": rows, "mldb": mrows, "bridges": brs, "bugs": bugs,
            "reverse_bridge": bridge("PLAN_A", "ACCOUNTING_IAS19", "BUYOUT_SYN", list(reversed(FX["bridge_order"])))}


def spread_move(bp: int) -> D:
    """Accounting liability after the AA-bearing curve moves by bp (gilt-only bases do not move)."""
    with localcontext(C):
        return L("PLAN_A", full("ACCOUNTING_IAS19"), BP * bp) - L("PLAN_A", full("ACCOUNTING_IAS19"))


def averaged(a: str, b: str) -> dict:
    """Shapley-style average over all orders, from the 16 subset valuations: weight |S|!(n-|S|-1)!/n!."""
    from itertools import combinations
    from math import factorial
    n = len(COMP)
    val = {}
    for k in range(n + 1):
        for S in combinations(COMP, k):
            spec = {c: (b if c in S else a) for c in COMP}
            val[frozenset(S)] = L("PLAN_A", spec)
    out = {}
    with localcontext(C):
        for c in COMP:
            others = [x for x in COMP if x != c]
            tot = D(0)
            for k in range(n):
                for S in combinations(others, k):
                    w = D(factorial(k) * factorial(n - k - 1)) / D(factorial(n))
                    tot += w * (val[frozenset(S) | {c}] - val[frozenset(S)])
            out[c] = tot
    return out


def member_value(token: str, basis: str = "ACCOUNTING_IAS19") -> D:
    ms = [m for m in members("PLAN_A") if m["member_token"] == token]
    fl = flows(ms, FX["bases"][basis]["mortality"], basis)
    return pv(fl, basis_nodes(basis))


if __name__ == "__main__":
    ex = expected()
    for b, r in ex["rows"].items():
        print(b, r["liability"].quantize(D("0.01")), round(r["funding_ratio"], 4))
    print("max |bridge residual|", max(abs(v["residual"]) for v in ex["bridges"].values()))
