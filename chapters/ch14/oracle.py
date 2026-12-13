#!/usr/bin/env python3
"""Independent oracle for Chapter 14 (hedge effectiveness).

Reads fixture_ch14.json and the CH9 and CH10 fixtures as raw JSON. It imports nothing from the Chapter 9, 10 or 14
labs. For the obligation's expected cash flows it uses the Chapter 10 *oracle* (itself independent of every lab);
it discounts those flows with its own shifted node vectors. Arithmetic differs on purpose: Decimal at 60 digits,
ROUND_HALF_EVEN; zero-coupon prices by exp(-T ln(1 + z)); every instrument priced in closed form at its node;
headroom found by the secant-bisection (Illinois) method rather than plain bisection; the curve-shape rule restated
as a pure function of bucket totals.
"""
from __future__ import annotations

import json
import sys
from decimal import Decimal as D, Context, ROUND_HALF_EVEN, localcontext
from fractions import Fraction as Q
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FX = json.loads((HERE / "fixture_ch14.json").read_text(encoding="utf-8"))
F9 = json.loads((ROOT / FX["consumes"]["ch09"]["path"]).read_text(encoding="utf-8"))
F10 = json.loads((ROOT / FX["consumes"]["ch10"]["path"]).read_text(encoding="utf-8"))
sys.path.insert(0, str(ROOT / "code" / "ch10_measurement_bases"))
import oracle as o10  # noqa: E402  (the Chapter 10 oracle, not the lab)
sys.path.pop(0)
sys.modules.pop("oracle", None)

C = Context(prec=60, rounding=ROUND_HALF_EVEN)
BP = D("0.0001")
TEN = F9["tenors"]
_cache: dict = {}


def d(x) -> D:
    with localcontext(C):
        if isinstance(x, str) and "/" in x:
            q = Q(x)
            return D(q.numerator) / D(q.denominator)
        return D(x)


def bucket(t: int) -> str:
    return "short" if t <= 10 else ("mid" if t < 20 else "long")


def node(name: str) -> dict[int, D]:
    return {t: d(F9["curves"][name]["spot"][str(t)]) for t in TEN}


GILT, AA, BE = node("GBP_GILT_NOMINAL"), node("GBP_AA_SPREAD"), node("GBP_RPI_BREAKEVEN")
SW = {t: d(FX["swap_spread"]["spot"][str(t)]) for t in TEN}


def zcb(z: D, T: int) -> D:
    with localcontext(C):
        return (-(D(T) * (1 + z).ln())).exp()


def vec(shift) -> dict[int, D]:
    """shift: None, a number of bp (parallel) or dict node -> bp."""
    if shift is None:
        return {t: D(0) for t in TEN}
    if isinstance(shift, dict):
        return {t: d(shift.get(t, 0)) * BP for t in TEN}
    return {t: d(shift) * BP for t in TEN}


def price(ins: dict, nom=None, spr=None, swp=None, inf=None) -> D:
    k, T = ins["kind"], int(ins["tenor"])
    n, s, w, i = vec(nom), vec(spr), vec(swp), vec(inf)
    with localcontext(C):
        if k == "NOMINAL_GILT":
            return d(ins["value"]) * zcb(GILT[T] + n[T], T) / zcb(GILT[T], T)
        if k == "CORPORATE":
            return d(ins["value"]) * zcb(GILT[T] + AA[T] + n[T] + s[T], T) / zcb(GILT[T] + AA[T], T)
        if k == "INDEX_LINKED_GILT":
            idx = lambda b: (D(T) * (1 + b).ln()).exp()  # noqa: E731
            return d(ins["value"]) * idx(BE[T] + i[T]) / idx(BE[T]) * zcb(GILT[T] + n[T], T) / zcb(GILT[T], T)
        if k == "RECEIVER_SWAP":
            r0 = GILT[T] + SW[T]
            return d(ins["fixed_leg_pv"]) * (zcb(r0 + n[T] + w[T], T) / zcb(r0, T) - 1)
        return d(ins["value"])


def port(ins: list[dict], **kw) -> D:
    with localcontext(C):
        return sum((price(i, **kw) for i in ins), D(0))


def plan_a(sleeves=None) -> list[dict]:
    sl = FX["plan_a"]["sleeves"]
    return [i for k in (sleeves or sl) for i in sl[k]]


def _flows(plan: str, basis: str, inf_bp=0) -> dict:
    key = ("F", plan, basis, inf_bp)
    if key not in _cache:
        b = F10["bases"][basis]
        _cache[key] = o10.flows(o10.members(plan), b["mortality"], basis, d(inf_bp) * BP)
    return _cache[key]


def L(plan: str, basis: str, nom=None, spr=None, inf_bp=0) -> D:
    b = F10["bases"][basis]
    base_ns = o10.basis_nodes(basis)
    n = vec(nom)
    s = vec(spr) if "GBP_AA_SPREAD" in b["curve"] else vec(None)
    ns = [base_ns[j] + n[t] + s[t] for j, t in enumerate(TEN)]
    fl = _flows(plan, basis, inf_bp)
    with localcontext(C):
        return sum((a * o10.df(ns, y - 1) for y, a in fl.items()), D(0))


def sens_L(plan: str, basis: str) -> dict:
    key = ("SL", plan, basis)
    if key in _cache:
        return _cache[key]
    with localcontext(C):
        out = {"value": L(plan, basis), "pv01": (L(plan, basis, -1) - L(plan, basis, 1)) / 2,
               "kr": {t: (L(plan, basis, {t: -1}) - L(plan, basis, {t: 1})) / 2 for t in TEN},
               "ie01": (L(plan, basis, inf_bp=1) - L(plan, basis, inf_bp=-1)) / 2,
               "cs01": (L(plan, basis, spr=-1) - L(plan, basis, spr=1)) / 2,
               "gamma100": L(plan, basis, 100) + L(plan, basis, -100) - 2 * L(plan, basis)}
        out["b"] = {b: sum((v for t, v in out["kr"].items() if bucket(t) == b), D(0)) for b in ("short", "mid", "long")}
    _cache[key] = out
    return out


def sens_A(ins: list[dict]) -> dict:
    with localcontext(C):
        out = {"value": port(ins), "pv01": (port(ins, nom=-1) - port(ins, nom=1)) / 2,
               "kr": {t: (port(ins, nom={t: -1}) - port(ins, nom={t: 1})) / 2 for t in TEN},
               "ie01": (port(ins, inf=1) - port(ins, inf=-1)) / 2, "cs01": (port(ins, spr=-1) - port(ins, spr=1)) / 2,
               "sw01": (port(ins, swp=-1) - port(ins, swp=1)) / 2,
               "gamma100": port(ins, nom=100) + port(ins, nom=-100) - 2 * port(ins)}
        out["b"] = {b: sum((v for t, v in out["kr"].items() if bucket(t) == b), D(0)) for b in ("short", "mid", "long")}
    return out


def shape_rule(ab: dict, lb: dict, tol=D(10), mat=D(5)) -> dict:
    """Pure rule: flag a bucket with >= mat% of liability PV01 whose ratio differs from headline by > tol pp."""
    with localcontext(C):
        A, Lt = sum(ab.values(), D(0)), sum(lb.values(), D(0))
        h = A / Lt * 100
        rows = {}
        for b in ("short", "mid", "long"):
            r = ab[b] / lb[b] * 100
            rows[b] = {"ratio": r, "gap": r - h, "flag": lb[b] / Lt * 100 >= mat and abs(r - h) > tol}
        return {"headline": h, "rows": rows, "flagged": [b for b in rows if rows[b]["flag"]]}


def ratios(plan: str, basis: str, ins: list[dict], assets: D | None = None) -> dict:
    a, l = sens_A(ins), sens_L(plan, basis)
    A = assets if assets is not None else a["value"]
    with localcontext(C):
        fr = A / l["value"]
        tot = a["pv01"] / l["pv01"] * 100
        return {"total": tot, "funded": tot / fr, "inflation": a["ie01"] / l["ie01"] * 100, "spread": a["cs01"] / l["cs01"] * 100 if l["cs01"] else D(0),
                "a": a, "l": l, "fr": fr * 100, "shape": shape_rule(a["b"], l["b"])}


SHOCKS = {
    "par-50": {"nom": -50}, "par+50": {"nom": 50},
    "steep": {"nom": {t: (-50 if t <= 10 else (50 if t >= 20 else 0)) for t in TEN}},
    "flat": {"nom": {t: (50 if t <= 10 else (-50 if t >= 20 else 0)) for t in TEN}},
    "long-50": {"nom": {t: (-50 if t >= 20 else 0) for t in TEN}}, "long+50": {"nom": {t: (50 if t >= 20 else 0) for t in TEN}},
    "spr+50": {"spr": 50}, "spr-50": {"spr": -50}, "swp-10": {"swp": -10}, "inf+50": {"inf": 50},
}


def pnl(key: str, basis: str, ins: list[dict], plan: str = "PLAN_A") -> dict:
    sh = SHOCKS[key]
    with localcontext(C):
        dA = port(ins, **sh) - port(ins)
        dL = L(plan, basis, nom=sh.get("nom"), spr=sh.get("spr"), inf_bp=sh.get("inf", 0)) - L(plan, basis)
        return {"dA": dA, "dL": dL, "dS": dA - dL}


def unit_pv01(T: int) -> D:
    with localcontext(C):
        return (zcb(GILT[T] - BP, T) - zcb(GILT[T] + BP, T)) / 2 / zcb(GILT[T], T)


def candidate(cid: str, basis: str = "TECHNICAL_PROVISIONS") -> list[dict]:
    c = next(x for x in FX["candidates"] if x["id"] == cid)
    l = sens_L("PLAN_A", basis)
    h = d(c["ratio"]) / 100
    tgt = {}
    with localcontext(C):
        if c["rule"] == "SINGLE":
            tgt = {c["nodes"][0]: h * l["pv01"]}
        elif c["rule"] == "SPLIT":
            tgt = {n: h * l["pv01"] * d(w) for n, w in zip(c["nodes"], c["weights"])}
        elif c["rule"] == "KEY_RATE":
            tgt = {t: h * v for t, v in l["kr"].items()}
        else:
            tgt = {n: h * l["b"][b] for b, n in c["nodes"].items()}
        return [{"id": f"{cid}-{n}", "kind": "NOMINAL_GILT", "tenor": n, "value": str(p / unit_pv01(n))} for n, p in sorted(tgt.items())]


def fund() -> list[dict]:
    return plan_a([FX["plan_a"]["ldi_fund"]["sleeve"]])


def nav_at(h: D, shape: str = "parallel", cash=D(0)) -> D:
    sh = h if shape == "parallel" else {t: (h if t >= 20 else 0) for t in TEN}
    return port(fund(), nom=sh) + cash


def headroom(shape: str = "parallel", after=D(0), cash=D(0)) -> D:
    """Illinois (modified regula falsi) on f(h) = NAV(after + h) + cash."""
    f = lambda h: nav_at(d(after) + h, shape, cash)  # noqa: E731
    a, b = D(0), D(4000)
    fa, fb = f(a), f(b)
    if fa <= 0:
        return D(0)
    side = 0
    with localcontext(C):
        for _ in range(200):
            c = (a * fb - b * fa) / (fb - fa)
            fc = f(c)
            if abs(fc) < D("1e-30") or abs(b - a) < D("1e-40"):
                return c
            if fc * fb > 0:
                b, fb = c, fc
                if side == -1:
                    fa /= 2
                side = -1
            else:
                a, fa = c, fc
                if side == 1:
                    fb /= 2
                side = 1
        return c


def recap(shock_bp, shape: str = "parallel") -> D:
    pol = FX["plan_a"]["ldi_fund"]
    mn = D(pol["operational_buffer_bp"] + pol["market_stress_buffer_bp"])
    h = headroom(shape, d(shock_bp))
    if h >= mn:
        return D(0)
    return max(D(0), -nav_at(d(shock_bp) + D(pol["rebalance_target_bp"]), shape))


def expected() -> dict:
    ins = plan_a()
    out = {"assets": port(ins)}
    for b in ("ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS"):
        r = ratios("PLAN_A", b, ins)
        out[b] = {"L": r["l"]["value"], "A01": r["a"]["pv01"], "L01": r["l"]["pv01"], "total": r["total"], "funded": r["funded"],
                  "inflation": r["inflation"], "spread": r["spread"], "flags": r["shape"]["flagged"], "abuckets": r["a"]["b"], "lbuckets": r["l"]["b"],
                  "L_ie01": r["l"]["ie01"], "A_ie01": r["a"]["ie01"], "A_cs01": r["a"]["cs01"], "L_cs01": r["l"]["cs01"], "A_sw01": r["a"]["sw01"],
                  "A_gamma": r["a"]["gamma100"], "L_gamma": r["l"]["gamma100"],
                  "pnl": {k: pnl(k, b, ins) for k in SHOCKS}}
    f = fund()
    sa = sens_A(f)
    out["fund"] = {"nav": sa["value"], "pv01": sa["pv01"], "linear": sa["value"] / sa["pv01"], "head_par": headroom("parallel"),
                   "head_long": headroom("long_end"), "call100": recap(100), "call250": recap(250)}
    out["acceptance"] = {}
    for c in FX["candidates"]:
        ci = candidate(c["id"])
        r = ratios("PLAN_A", "TECHNICAL_PROVISIONS", ci)
        out["acceptance"][c["id"]] = {"total": r["total"], "flags": r["shape"]["flagged"], "flat": pnl("flat", "TECHNICAL_PROVISIONS", ci)["dS"],
                                      "steep": pnl("steep", "TECHNICAL_PROVISIONS", ci)["dS"], "par-50": pnl("par-50", "TECHNICAL_PROVISIONS", ci)["dS"]}
    mins = [dict(i) for i in FX["mldb"]["instruments"]]
    rm = ratios("MLDB", "TECHNICAL_PROVISIONS", mins, d(FX["mldb"]["assets"]))
    with localcontext(C):
        out["bug_a"] = {"reported": rm["a"]["pv01"] / (d(FX["mldb"]["assets"]) * (rm["l"]["pv01"] / (rm["l"]["value"] * BP)) * BP) * 100,
                        "total": rm["total"], "down50": pnl("par-50", "TECHNICAL_PROVISIONS", mins, "MLDB")["dS"]}
        ri = ratios("PLAN_A", "ACCOUNTING_IAS19", ins)
        pred = -(ri["a"]["pv01"] - ri["l"]["pv01"]) * 50
        out["bug_b"] = {"predicted": pred, "true": out["ACCOUNTING_IAS19"]["pnl"]["spr+50"]["dS"]}
        nv = candidate("H-NAIVE-10Y")
        rn = ratios("PLAN_A", "TECHNICAL_PROVISIONS", nv)
        fl = pnl("flat", "TECHNICAL_PROVISIONS", nv)
        out["bug_c"] = {"implied_flat": (rn["total"] / 100 - 1) * fl["dL"], "true_flat": fl["dS"]}
    au = FX["aurelia"]
    out["aurelia"] = {}
    for p in ("AUK", "ACE"):
        lb = {k: d(v) for k, v in au[p]["liability_kr"].items()}
        ab = {k: d(v) for k, v in au[p]["hedge"]["kr"].items()}
        out["aurelia"][p] = shape_rule(ab, lb)
    # Investigation I3: a 10 bp fall at the 30-year node only (technical provisions)
    kr = {30: -10}
    tp = "TECHNICAL_PROVISIONS"
    out["i3"] = {"dL": L("PLAN_A", tp, nom=kr) - L("PLAN_A", tp), "dA_actual": port(ins, nom=kr) - port(ins)}
    out["i3"]["dS_actual"] = out["i3"]["dA_actual"] - out["i3"]["dL"]
    return out


if __name__ == "__main__":
    e = expected()
    for b in ("ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS"):
        print(b, f"{e[b]['total']:.4f}", f"{e[b]['funded']:.4f}", e[b]["flags"])
    print("fund", f"{e['fund']['head_par']:.4f}", f"{e['fund']['call250']:.2f}")
