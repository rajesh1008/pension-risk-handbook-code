#!/usr/bin/env python3
"""Independent oracle for the Chapter 9 curve grid (fixture CH9-1.0.0).

Never imports the lab or any earlier chapter. Reads only fixture_ch09.json. Uses different arithmetic on purpose:
  - Decimal at 60 significant digits, ROUND_HALF_EVEN (the lab uses 50, ROUND_HALF_UP);
  - the spot curve as a sum of triangular ("hat") basis functions, z(t) = sum_i z_i h_i(t), and every shift,
    including key-rate shifts, applied to z(t) at each cash-flow time through the same hats, never by
    rebuilding a curve from shifted nodes;
  - discount factors by a direct negative power (1 + z) ** -t;
  - CPI forwards from cumulative RPI index levels I(k) = (1 + b(k)) ** k, deflated by the wedge;
  - each member's index ratio by a forward running product from its own first plan year (no division);
  - the single equivalent rate by bisection (the lab uses Newton);
  - exact rational (Fraction) arithmetic for the flat-curve reconciliation with Chapter 8 and the Fisher identity.
"""
from __future__ import annotations

import json
from decimal import Decimal as D, Context, ROUND_HALF_EVEN, localcontext
from fractions import Fraction as Q
from pathlib import Path

FX = json.loads(Path(__file__).with_name("fixture_ch09.json").read_text(encoding="utf-8"))
C = Context(prec=60, rounding=ROUND_HALF_EVEN)
BP = D("0.0001")
TEN = FX["tenors"]


def d(s) -> D:
    with localcontext(C):
        if isinstance(s, Q):
            return D(s.numerator) / D(s.denominator)
        if isinstance(s, str) and "/" in s:
            return d(Q(s))
        return D(s)


def hat(i: int, t) -> D:
    """Triangular basis function for node i, with flat ends (weights sum to 1 at every t)."""
    t = d(t)
    a = TEN[i]
    with localcontext(C):
        if i == 0 and t <= a:
            return D(1)
        if i == len(TEN) - 1 and t >= a:
            return D(1)
        if i > 0 and TEN[i - 1] <= t <= a:
            return (t - TEN[i - 1]) / D(a - TEN[i - 1])
        if i < len(TEN) - 1 and a <= t <= TEN[i + 1]:
            return (TEN[i + 1] - t) / D(TEN[i + 1] - a)
        return D(0)


def nodes(name: str) -> list[D]:
    return [d(FX["curves"][name]["spot"][str(t)]) for t in TEN]


def basis_nodes(name: str) -> list[D]:
    b = FX["bases"][name]
    out = [D(0)] * len(TEN)
    with localcontext(C):
        for c in b["curve"]:
            out = [x + y for x, y in zip(out, nodes(c))]
        if "margin" in b:
            out = [x + d(b["margin"]) for x in out]
    return out


def z_at(ns: list[D], t, shift=None) -> D:
    """shift: dict node index -> bump (applied through the hats)."""
    with localcontext(C):
        z = sum((ns[i] * hat(i, t) for i in range(len(TEN))), D(0))
        if shift:
            z += sum((b * hat(i, t) for i, b in shift.items()), D(0))
        return z


def df(ns, t, shift=None) -> D:
    with localcontext(C):
        return (1 + z_at(ns, t, shift)) ** (-int(t)) if t else D(1)


def cpi_forwards(horizon: int, shift=None) -> dict[int, D]:
    be = nodes("GBP_RPI_BREAKEVEN")
    w = FX["wedge"]
    with localcontext(C):
        lvl = {0: D(1)}
        for k in range(1, horizon + 1):
            lvl[k] = (1 + z_at(be, k, shift)) ** k
        out = {}
        for k in range(1, horizon + 1):
            wk = d(w["pre_2030"]) if k <= w["last_pre_reform_forward_year"] else d(w["post_2030"])
            out[k] = (lvl[k] / lvl[k - 1]) / (1 + wk) - 1
        return out


def lpi(f: D, cap: D, floor: D) -> D:
    if f < floor:
        f = floor
    return cap if f > cap else f


def flows(members=None, weights="DASHBOARD", fwd=None, uncapped=False) -> dict[int, D]:
    ms = members if members is not None else FX["plan_a"]
    hz = max(int(y) for m in ms for y in m["weights"][weights])
    fwd = fwd or cpi_forwards(hz)
    first = d(FX["first_increase_rate"])
    out = {y: D(0) for y in range(1, hz + 1)}
    with localcontext(C):
        for m in ms:
            f0 = m["first_plan_year"]
            ws = {int(y): d(w) for y, w in m["weights"][weights].items()}
            for s, v in m["segments"].items():
                cap, floor = d(FX["caps"][s]["cap"]), d(FX["caps"][s]["floor"])
                if uncapped and s != "S1":
                    cap = D(10)
                ratio = d(v)
                if m["status"] == "RETIRED":
                    ratio *= 1 + lpi(first, cap, floor) * D(m["first_increase_months"]) / 12
                for y in range(f0, hz + 1):
                    if y > f0:
                        ratio *= 1 + lpi(fwd[y - 1], cap, floor)
                    if y in ws:
                        out[y] += ratio * ws[y]
    return out


def pv(fl: dict[int, D], ns, shift=None) -> D:
    with localcontext(C):
        return sum((a * df(ns, y - 1, shift) for y, a in fl.items()), D(0))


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


def all_nodes(b):
    return {i: b for i in range(len(TEN))}


def region(lo: int, hi: int, b):
    return {i: b for i, t in enumerate(TEN) if lo <= t <= hi}


def expected(members=None, basis=None) -> dict:
    basis = basis or FX["headline_basis"]
    ns = basis_nodes(basis)
    fl = flows(members)
    hz = max(fl)
    p0 = pv(fl, ns)
    with localcontext(C):
        p01 = (pv(fl, ns, all_nodes(-BP)) - pv(fl, ns, all_nodes(BP))) / 2
        kr = {TEN[i]: (pv(fl, ns, {i: -BP}) - pv(fl, ns, {i: BP})) / 2 for i in range(len(TEN))}
        up, dn = flows(members, fwd=cpi_forwards(hz, all_nodes(BP))), flows(members, fwd=cpi_forwards(hz, all_nodes(-BP)))
        ie01 = (pv(up, ns) - pv(dn, ns)) / 2
        ie = {}
        for i in range(len(TEN)):
            u = flows(members, fwd=cpi_forwards(hz, {i: BP}))
            v = flows(members, fwd=cpi_forwards(hz, {i: -BP}))
            ie[TEN[i]] = (pv(u, ns) - pv(v, ns)) / 2
        conv = (pv(fl, ns, all_nodes(BP)) + pv(fl, ns, all_nodes(-BP)) - 2 * p0) / (p0 * BP * BP)
        s = BP * FX["regional_shift_bp"]
        shifts = {"short_end+": region(0, 10, s), "long_end+": region(20, 999, s), "belly+": region(11, 19, s), "parallel+": all_nodes(s),
                  "short_end-": region(0, 10, -s), "long_end-": region(20, 999, -s),
                  "steepener+": {**region(0, 10, -s), **region(20, 999, s)}}
        sc = {k: pv(fl, ns, v) - p0 for k, v in shifts.items()}
        par = {bp: pv(fl, ns, all_nodes(BP * bp)) - p0 for bp in FX["parallel_shifts_bp"]}
    return {"pv": p0, "flows": fl, "sedr": sedr(fl, p0), "pv01": p01, "kr_pv01": kr, "ie01": ie01, "kr_ie01": ie,
            "convexity": conv, "scenarios": sc, "parallel": par, "undiscounted": sum(fl.values(), D(0))}


# ------------------------------------------------------------------ exact rational checks
def exact_flat_reconciliation(weights="DASHBOARD", members=None) -> Q:
    """Exact Fraction PV at a flat 5% with flat 3% CPI (caps applied), from the fixture's own strings."""
    ms = members if members is not None else FX["plan_a"]
    r = Q(FX["consumes"]["reference"]["rate_flat"])
    cpi = Q(FX["consumes"]["reference"]["cpi_flat"])
    v = 1 / (1 + r)
    tot = Q(0)
    for m in ms:
        f0 = m["first_plan_year"]
        ws = {int(y): Q(w) for y, w in m["weights"][weights].items()}
        for s, seg in m["segments"].items():
            inc = min(max(cpi, Q(FX["caps"][s]["floor"])), Q(FX["caps"][s]["cap"]))
            base = Q(seg)
            if m["status"] == "RETIRED":
                base *= 1 + inc * Q(m["first_increase_months"]) / 12
            for y, w in ws.items():
                tot += base * (1 + inc) ** (y - f0) * w * v ** (y - 1)
    return tot


def exact_fisher(horizon: int = 50) -> tuple[Q, Q]:
    """Uncapped RPI unit stream: sum of I(t) DF_n(t) versus sum of DF_real(t), exactly, on the gilt curve."""
    g = [Q(FX["curves"]["GBP_GILT_NOMINAL"]["spot"][str(t)]) for t in TEN]
    b = [Q(FX["curves"]["GBP_RPI_BREAKEVEN"]["spot"][str(t)]) for t in TEN]

    def zq(ns, t):
        if t <= TEN[0]:
            return ns[0]
        if t >= TEN[-1]:
            return ns[-1]
        for i in range(len(TEN) - 1):
            if TEN[i] <= t <= TEN[i + 1]:
                w = Q(t - TEN[i], TEN[i + 1] - TEN[i])
                return ns[i] + w * (ns[i + 1] - ns[i])

    nom, real = Q(0), Q(0)
    for t in range(0, horizon + 1):
        n, be = zq(g, t), zq(b, t)
        nom += (1 + be) ** t / (1 + n) ** t
        rr = (1 + n) / (1 + be) - 1
        real += 1 / (1 + rr) ** t
    return nom, real


if __name__ == "__main__":
    e = expected()
    print({k: str(v)[:24] for k, v in e.items() if not isinstance(v, dict)})
