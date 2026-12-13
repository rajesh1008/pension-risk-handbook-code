#!/usr/bin/env python3
"""Independent oracle for Chapter 15 (stale observations).

Reads fixture_ch15.json as raw JSON and imports nothing from the Chapter 15 lab. Arithmetic differs on purpose:
dates become ordinal day numbers and business days are counted by walking a set of holiday ordinals; amounts use
fractions.Fraction (exact rationals) rather than Decimal; volatilities and correlations are computed from explicit
sums rather than the statistics module; the panel rules are restated as a short list of predicates. For the
post-valuation boundary study it uses the Chapter 14 *oracle* (closed-form Decimal-60 prices), not the Chapter 14 lab.
"""
from __future__ import annotations

import importlib.util
import json
import math
from datetime import date
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FX = json.loads((HERE / "fixture_ch15.json").read_text(encoding="utf-8"))
ORDER = ["FRESH", "AGING", "STALE", "EXPIRED"]


def o(s: str) -> int:
    return date.fromisoformat(s).toordinal()


def f(x) -> F:
    return F(str(x))


HOL = {k: {o(h) for h in v["holidays"]} for k, v in FX["calendars"].items()}


def bdays(a: str, b: str, cal: str) -> int:
    lo, hi = o(a), o(b)
    return sum(1 for n in range(lo + 1, hi + 1) if date.fromordinal(n).isoweekday() <= 5 and n not in HOL[cal])


def status(age: int, sla: dict) -> str:
    for name, key in (("FRESH", "fresh"), ("AGING", "aging"), ("STALE", "stale")):
        if age <= sla[key]:
            return name
    return "EXPIRED"


def age(feed: dict, as_at: str) -> tuple[int, str]:
    sla = FX["sla_classes"][feed["sla"]]
    a = bdays(feed["measured"], as_at, feed.get("calendar", "UK")) if sla["unit"] == "BUSINESS_DAYS" else o(as_at) - o(feed["measured"])
    return a, status(a, sla)


PA = FX["plan_a"]
AS_AT, PUB = PA["dashboard"]["as_at"], PA["dashboard"]["publication"]
TOTAL = sum(f(a["value"]) for a in PA["assets"])
MAT = f(FX["policy"]["materiality"])


def ledger() -> dict:
    out = {}
    for a in PA["assets"]:
        n, s = age(a, AS_AT)
        out[a["id"]] = {"age": n, "freshness": s, "weight": f(a["value"]) / TOTAL, "material": f(a["value"]) / TOTAL >= MAT,
                        "measured": a["measured"], "status": a["status"], "kind": "OBSERVATION"}
    for a in PA["liability_inputs"]:
        n, s = age(a, AS_AT)
        out[a["id"]] = {"age": n, "freshness": s, "weight": F(1), "material": True, "measured": a["measured"], "status": a["status"],
                        "kind": a.get("kind", "OBSERVATION")}
    out["L-PROXY"] = {"age": 0, "freshness": "FRESH", "weight": F(1), "material": True, "measured": AS_AT, "status": "ESTIMATED", "kind": "OBSERVATION"}
    return out


def badge() -> dict:
    L = {k: v for k, v in ledger().items() if v["material"] and v["kind"] == "OBSERVATION"}
    worst = max((v["freshness"] for v in L.values()), key=ORDER.index)
    stalest = sorted((v["measured"], k) for k, v in L.items() if v["freshness"] == worst)[0]
    oldest = sorted((v["measured"], k) for k, v in L.items())[0]
    return {"status": worst, "stalest": stalest, "oldest": oldest, "estimated": sorted(k for k, v in L.items() if v["status"] == "ESTIMATED"),
            "span": max(o(v["measured"]) for v in L.values()) - o(oldest[0])}


# ------------------------------------------------------------------ private markets
PM = PA["private_markets"]


def rolled() -> F:
    last = [n for n in PM["nav_history"] if o(n["nav_date"]) <= o(AS_AT) and o(n["received"]) <= o(PUB)]
    last.sort(key=lambda n: o(n["nav_date"]))
    nav = last[-1]
    v = f(nav["nav"])
    for c in PM["cash_flows"]:
        if o(nav["nav_date"]) < o(c["date"]) <= o(AS_AT):
            v += f(c["amount"]) if c["kind"] == "CAPITAL_CALL" else -f(c["amount"])
    return v


def proxy() -> dict:
    p = PM["proxy"]
    r = rolled()
    c = r * (1 + f(p["beta"]) * f(p["index_return_q1_2026"]))
    h = f(p["z"]) * f(p["idiosyncratic_sigma_quarter"]) * r
    final = next(f(n["nav"]) for n in PM["nav_history"] if n["nav_date"] == AS_AT)
    return {"rolled": r, "central": c, "half": h, "low": c - h, "high": c + h, "final": final}


def assets_with(pm: F) -> F:
    return TOTAL - f(next(a["value"] for a in PA["assets"] if a["id"] == "F-PM")) + pm


# ------------------------------------------------------------------ obligation proxy
OP = PA["obligation_proxy"]


def L_proxy(m: int, convex: bool = True, n=None, i=None) -> F:
    n = f(OP["nominal_bp_cumulative"][m - 1] if n is None else n)
    i = f(OP["inflation_bp_cumulative"][m - 1] if i is None else i)
    L0, Le = f(OP["anchor_value"]), f(OP["expected_closing"])
    v = L0 + (Le - L0) * m / 12 - f(OP["pv01"]) * n + f(OP["ie01"]) * i
    return v + (f(OP["convexity_per_bp2"]) * n * n if convex else 0)


def L_band(m: int) -> tuple[F, F]:
    v = L_proxy(m)
    h = f(OP["band_share_per_year"]) * v * F(m, 12)
    return v - h, v + h


CERT = f(PA["certified_valuation"]["technical_provisions"])


# ------------------------------------------------------------------ volatility (explicit sums)
def _sd(x):
    m = sum(x) / len(x)
    return math.sqrt(sum((a - m) ** 2 for a in x) / len(x))


def _corr(x, y):
    mx, my = sum(x) / len(x), sum(y) / len(y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    return sxy / math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))


def vol() -> dict:
    v = FX["volatility_illustration"]
    idx = [float(r) for r in v["index_monthly_returns"]]
    tr = [float(v["beta"]) * r + float(v["alpha_monthly"]) for r in idx]
    lv = [1.0]
    for r in tr:
        lv.append(lv[-1] * (1 + r))
    rep_lv = [1.0] + [lv[3 * ((m - 3) // 3) if m >= 3 else 0] for m in range(1, len(tr) + 1)]
    rep = [rep_lv[k + 1] / rep_lv[k] - 1 for k in range(len(tr))]
    return {"vol_true": _sd(tr) * math.sqrt(12), "vol_reported": _sd(rep) * math.sqrt(12),
            "corr_true": _corr(tr, idx), "corr_reported": _corr(rep, idx)}


# ------------------------------------------------------------------ boundary study via the Chapter 14 oracle
def _o14():
    spec = importlib.util.spec_from_file_location("_ch14_oracle_for_ch15", ROOT / "code" / "ch14_hedge_effectiveness" / "oracle.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def boundary() -> dict:
    m = _o14()
    s = m.sens_L("PLAN_A", "TECHNICAL_PROVISIONS")
    L0 = s["value"]
    out = {}
    for bp in PA["boundary_shocks_bp"]:
        ex = F(m.L("PLAN_A", "TECHNICAL_PROVISIONS", bp) - L0)
        lin = -F(s["pv01"]) * bp
        gam = lin + F(s["gamma100"]) / 2 * F(bp, 100) ** 2
        out[bp] = {"exact": ex, "err_linear": lin - ex, "err_gamma": gam - ex}
    return {"L0": F(L0), "pv01": F(s["pv01"]), "rows": out}


# ------------------------------------------------------------------ panel rules restated
def panel_ok(entries: list[dict], publication: str, headline: dict | None, retained: list[str]) -> bool:
    for e in entries:
        st = e.get("status")
        if st is None:
            return False
        if e.get("known_at") and o(e["known_at"]) > o(publication):
            return False
        lab = e.get("label", "").lower()
        if st == "ESTIMATED":
            if "estimate" not in lab or not e.get("band") or not e.get("anchor"):
                return False
            if ("valuation" in lab or "actuarial" in lab or "certified" in lab) and "not an actuarial" not in lab:
                return False
            if F(str(e["value"])) % 1000 != 0:
                return False
        if st == "UNAVAILABLE" and e.get("value") is not None:
            return False
        if st == "OBSERVED" and e.get("measured") and o(e["measured"]) < o(e["as_at"]) and not e.get("carried_forward_flag"):
            return False
    styles = {}
    for e in entries:
        styles.setdefault((e.get("series"), e.get("style")), set()).add(e.get("status"))
    if any({"ESTIMATED", "OBSERVED"} <= s for s in styles.values()):
        return False
    for r in retained:
        if not any(e["as_at"] == r and e.get("status") == "ESTIMATED" for e in entries):
            return False
    if headline is not None and headline.get("span_days", 0) > 0 and not headline.get("badge"):
        return False
    return True


# ------------------------------------------------------------------ expected values
def expected() -> dict:
    p = proxy()
    b = badge()
    Lc = L_proxy(12)
    lo, hi = L_band(12)
    a_c, a_lo, a_hi = assets_with(p["central"]), assets_with(p["low"]), assets_with(p["high"])
    st = PA["stress"]
    beta = f(PM["proxy"]["beta"])
    pub_after = assets_with(F(0)) * (1 + f(st["public_sleeve_return"]))
    pm_true = p["rolled"] * (1 + beta * f(st["index_return"]))
    k = OP["month_ends"].index("2025-12-31")
    Lskew = L_proxy(12, n=OP["nominal_bp_cumulative"][k], i=OP["inflation_bp_cumulative"][k])
    ml = FX["mldb"]
    nb = FX["northbridge"]["fund"]
    stale = f(nb["price_31mar_published"])
    fair = stale * (1 + f(nb["beta"]) * f(nb["proxy_index_march"]))
    units = f(FX["northbridge"]["switch"]["units_out"])
    au = FX["aurelia"]["plans"]
    fx30 = f(FX["aurelia"]["fx_eur_per_gbp"]["2026-04-30"]["rate"])
    fx01 = f(FX["aurelia"]["fx_eur_per_gbp"]["2026-05-01"]["rate"])
    A_ok = f(au["AUK"]["assets"]["2026-05-01"]) + f(au["ACE"]["assets"]["2026-04-30"]) / fx30
    L_ok = f(au["AUK"]["obligation_estimate"]["2026-05-01"]) + f(au["ACE"]["obligation_estimate"]["2026-04-30"]) / fx30
    A_nv = f(au["AUK"]["assets"]["2026-05-01"]) + f(au["ACE"]["assets"]["2026-04-30"]) / fx01
    L_nv = f(au["AUK"]["obligation_estimate"]["2026-05-01"]) + f(au["ACE"]["obligation_estimate"]["2026-04-30"]) / fx01
    return {
        "ages": {k: (v["age"], v["freshness"]) for k, v in ledger().items()},
        "badge": b,
        "pm": p,
        "i4": {"proxy_linear": L_proxy(12, False), "proxy": Lc, "error": CERT - Lc, "error_linear": CERT - L_proxy(12, False),
               "residual": CERT - Lc - f(PA["certified_valuation"]["experience_from_ch12"]), "low": lo, "high": hi},
        "ratio": {"naive": assets_with(p["rolled"]) / Lc * 100, "central": a_c / Lc * 100, "low": a_lo / hi * 100, "high": a_hi / lo * 100,
                  "final": assets_with(p["final"]) / CERT * 100, "pack": assets_with(p["rolled"]) / CERT * 100},
        "stress": {"reported": (pub_after + p["rolled"]) / CERT * 100, "true": (pub_after + pm_true) / CERT * 100,
                   "w_reported": p["rolled"] / (pub_after + p["rolled"]) * 100, "w_true": pm_true / (pub_after + pm_true) * 100},
        "bug_a_hidden_days": o(AS_AT) - o(b["stalest"][0]),
        "bug_b_delta": f(next(n["nav"] for n in PM["nav_history"] if n["nav_date"] == "2025-12-31")) - p["rolled"],
        "bug_c_phantom": Lskew - Lc,
        "mldb": {"ratio_31mar": f(ml["assets"]) / f(ml["technical_provisions"]) * 100, "naive_30apr": f(ml["assets"]) / f(ml["tp_without_M2004"]) * 100,
                 "reserve": f(ml["technical_provisions"]) - f(ml["tp_without_M2004"])},
        "aurelia": {"surplus": A_ok - L_ok, "ratio": A_ok / L_ok * 100, "naive_surplus": A_nv - L_nv, "fx_effect": (A_nv - L_nv) - (A_ok - L_ok)},
        "northbridge": {"fair": fair, "transfer": units * (stale - fair.limit_denominator(10000))},
    }


if __name__ == "__main__":
    e = expected()
    for k, v in e.items():
        print(k, v if not isinstance(v, dict) else {a: (float(b) if isinstance(b, F) else b) for a, b in v.items()})
    print("vol", vol())
    print("boundary", {k: {a: float(b) for a, b in v.items()} for k, v in boundary()["rows"].items()})
