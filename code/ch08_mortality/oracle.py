#!/usr/bin/env python3
"""Independent oracle for the Chapter 8 mortality lab (fixture CH8-1.0.0).

Never imports the lab or Chapter 7. Reads only fixture_ch08.json. Uses different arithmetic on purpose:
  - Decimal at 40 significant digits (the lab uses 50);
  - cohort life tables with a radix of 100,000 lives, tpx = l(x+t) / l(x), instead of a running product of p;
  - payments from the closed form segment * (1 + r * m / 12) * (1 + r) ** k, computed per year by exponentiation;
  - discount factors (1 + i) ** -t by direct power, not a running product;
  - life expectancy as T(x) / l(x) with T the sum of survivors;
  - the PV distribution mean as sum over k of P(K = k) * S(k), checked against the expected-cash-flow sum.
"""
from __future__ import annotations

import json
from decimal import Decimal as D, localcontext, Context, ROUND_HALF_EVEN
from fractions import Fraction as Q
from pathlib import Path

FX = json.loads(Path(__file__).with_name("fixture_ch08.json").read_text(encoding="utf-8"))
C = Context(prec=40, rounding=ROUND_HALF_EVEN)
OM = FX["tables"]["omega"]
RADIX = D(100000)


def d(s) -> D:
    with localcontext(C):
        if isinstance(s, str) and "/" in s:
            f = Q(s)
            return D(f.numerator) / D(f.denominator)
        return D(s)


def improvement(scale: str, age: int) -> D:
    sc = FX["improvements"]["scales"][scale]
    r = d(sc["rate"])
    lo, hi = sc["full_to_age"], sc["zero_from_age"]
    with localcontext(C):
        if age >= hi:
            return D(0)
        if age <= lo:
            return r
        return r * (hi - age) / D(hi - lo)


def qx(table: str, age: int, k: int, scale: str = "LTR15", gen: bool = True, mult=None, setback: int = 0, offset: int = 0) -> D:
    a = age + offset
    if a >= OM - 1:
        return D(1)
    tab = FX["tables"][table]["q"]
    lo = min(int(z) for z in tab)
    base = d(tab[str(max(a - setback, lo))])
    with localcontext(C):
        if mult is not None:
            base = base * d(mult)
        if gen and k:
            base = base * (1 - improvement(scale, age)) ** k
        return base


def l_table(x: int, **kw) -> list[D]:
    """Survivors l(x+t) out of RADIX lives aged x at the valuation date, t = 0 .. OM - x."""
    out = [RADIX]
    with localcontext(C):
        for t in range(OM - x):
            out.append(out[-1] - out[-1] * qx(kw.get("table", "SYN-U26"), x + t, t, kw.get("scale", "LTR15"), kw.get("gen", True),
                                              kw.get("mult"), kw.get("setback", 0), kw.get("offset", 0)))
    return out


def tpx(x: int, **kw) -> list[D]:
    l = l_table(x, **kw)
    with localcontext(C):
        return [v / l[0] for v in l]


def e_complete(x: int, **kw) -> D:
    l = l_table(x, **kw)
    with localcontext(C):
        return sum(l[1:]) / l[0] + D("0.5")


def pay(h: dict, py: int) -> D:
    k = py - h["first_plan_year"]
    if k < 0:
        return D(0)
    cpi = d(FX["financial"]["cpi"])
    with localcontext(C):
        tot = D(0)
        for s, v in h["segments"].items():
            r = min(cpi, d(FX["increase_caps"][s]))
            f = (1 + r * h["first_increase_months"] / D(12)) if h["status"] == "RETIRED" else D(1)
            tot += d(v) * f * (1 + r) ** k
        return tot


def member(h: dict, rate: D, weights: str = "CUMULATIVE", spouse: bool = True, **kw) -> dict:
    x = h["age_at_valuation"]
    s = tpx(x, **kw)
    if weights == "ONE_YEAR":
        w = [D(1)] + [1 - qx(kw.get("table", "SYN-U26"), x + t, t, kw.get("scale", "LTR15"), kw.get("gen", True), kw.get("mult"),
                                kw.get("setback", 0), kw.get("offset", 0)) for t in range(OM - x)]
    else:
        w = s
    dep = FX["dependants"]
    sp = tpx(x - dep["spouse_age_difference"], **kw)
    c = h["first_plan_year"] - 1
    m, rv = d(dep["proportion_married"]), d(dep["reversion"])
    mem = spo = pvm = pvs = sched = D(0)
    with localcontext(C):
        for t in range(OM - x):
            b = pay(h, t + 1)
            if b == 0:
                continue
            disc = (1 + rate) ** (-t)
            sched += b
            mem += b * w[t]
            pvm += b * w[t] * disc
            if spouse and t > c:
                e = m * rv * b * sp[t] * (s[c] - s[t])
                spo += e
                pvs += e * disc
    return {"member": mem, "spouse": spo, "pv_member": pvm, "pv_spouse": pvs, "scheduled": sched}


def plan(members: list[dict], rate: D | None = None, weights: str = "CUMULATIVE", spouse: bool = True, **kw) -> dict:
    rate = d(FX["financial"]["discount_rate"]) if rate is None else rate
    out = {"ACTIVE": D(0), "DEFERRED": D(0), "RETIRED": D(0), "SPOUSE": D(0)}
    und = dict(out)
    with localcontext(C):
        for h in members:
            r = member(h, rate, weights, spouse, **kw)
            out[h["status"]] += r["pv_member"]
            out["SPOUSE"] += r["pv_spouse"]
            und[h["status"]] += r["member"]
            und["SPOUSE"] += r["spouse"]
        return {"pv": out, "pv_total": sum(out.values()), "undiscounted": und, "undiscounted_total": sum(und.values())}


def pv_distribution(h: dict, rate: D, **kw) -> dict:
    x = h["age_at_valuation"]
    l = l_table(x, **kw)
    with localcontext(C):
        mean = sq = D(0)
        for k in range(OM - x):
            pk = (l[k] - l[k + 1]) / l[0]
            sk = sum((pay(h, t + 1) * (1 + rate) ** (-t) for t in range(k + 1)), D(0))
            mean += pk * sk
            sq += pk * sk * sk
        direct = sum((pay(h, t + 1) * (1 + rate) ** (-t) * l[t] / l[0] for t in range(OM - x)), D(0))
        return {"mean": mean, "var": sq - mean * mean, "mean_direct": direct}


def priya() -> dict:
    p = FX["priya"]
    amt = d(p["pension_pa"])
    with localcontext(C):
        c1, c2, c3 = (d(z) for z in p["conditional"])
        t13 = [amt * c1, amt * c1 * c2, amt * c1 * c2 * c3]
        s = tpx(p["age"], table=p["table"])
        correct = sum((amt * s[t] for t in range(1, p["years"] + 1)), D(0))
        flat = amt * s[1] * p["years"]
    return {"table_1_3": t13, "correct_30": correct, "flat_30": flat}


def acceptance() -> dict:
    a = FX["acceptance_panel"]
    x, amt = a["age"], d(a["pension_pa"])
    s = tpx(x)
    one = [D(1)] + [1 - qx("SYN-U26", x + t, t) for t in range(OM - x)]
    rate = d(FX["financial"]["discount_rate"])
    with localcontext(C):
        pv_c = sum((amt * s[t] * (1 + rate) ** (-t) for t in range(OM - x)), D(0))
        pv_o = sum((amt * one[t] * (1 + rate) ** (-t) for t in range(OM - x)), D(0))
    return {"tpx": {t: s[t] for t in a["horizon_years"]}, "one": {t: one[t] for t in a["horizon_years"]}, "pv_correct": pv_c, "pv_one_year": pv_o}


def expected() -> dict:
    hs = FX["handoff"]
    base = plan(hs)
    shocks = {}
    for sh in FX["shocks"]:
        kw = {}
        if sh["kind"] == "multiplier":
            kw["mult"] = sh["value"]
        elif sh["kind"] == "setback":
            kw["setback"] = sh["value"]
        else:
            kw["scale"] = sh["value"]
            kw["gen"] = sh["value"] != "NONE"
        shocks[sh["id"]] = {"pv_total": plan(hs, **kw)["pv_total"], "e65": e_complete(65, **kw)}
    return {
        "base": base,
        "no_spouse": plan(hs, spouse=False),
        "bug_one_year": plan(hs, weights="ONE_YEAR"),
        "bug_static": plan(hs, gen=False),
        "bug_offby1": plan(hs, offset=1),
        "shocks": shocks,
        "e65": {t: {"period": e_complete(65, table=t, gen=False), "cohort": e_complete(65, table=t)} for t in ("SYN-M26", "SYN-F26", "SYN-U26")},
        "priya": priya(),
        "acceptance": acceptance(),
        "mldb": plan(FX["mldb_handoff"]),
    }


if __name__ == "__main__":
    e = expected()
    print("pv_total", e["base"]["pv_total"].quantize(D("0.01")), "undisc", e["base"]["undiscounted_total"].quantize(D("0.01")))
