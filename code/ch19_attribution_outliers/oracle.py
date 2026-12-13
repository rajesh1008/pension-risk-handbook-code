#!/usr/bin/env python3
"""Independent oracle for the Chapter 19 movement scorecard.

Rebuilds every classification from the fixture with exact Fractions and its own rule table, without importing
attribution_outliers. Classical z-scores are compared through z^2 against 9, so no square root is taken; robust
scores use the median and the median absolute deviation exactly. Python 3.13 standard library only."""
from __future__ import annotations

import json
from fractions import Fraction as F
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent / "fixture_ch19.json"
REVIEW = {"UNEXPLAINED_BASIS_SWITCH", "UNEXPLAINED_METHOD_CHANGE", "STALE_FEED_MASK", "MEMBERSHIP_DATA_CORRECTION",
          "BOUNDARY_CROSSING", "DC_REMITTANCE_EXCEPTION"}
INVESTIGATE = {"QUANT_RESIDUAL_ABS", "QUANT_RESIDUAL_PCT", "QUANT_UNEXPLAINED_PP", "ROLLFORWARD_DEVIATION", "GROSS_ASSET_RESIDUAL",
               "GROSS_LIABILITY_RESIDUAL", "OFFSETTING_RESIDUALS", "ROBUST_OUTLIER", "STALE_MATERIAL_FEED"}
REPORT = {"EXPLAINED_LARGE", "DOCUMENTED_BASIS_CHANGE", "DOCUMENTED_METHOD_CHANGE", "STALE_DISCLOSED", "FX_TRANSLATION_RECLASSIFIED"}
BKEYS = ("liability_series", "discount_curve", "curve_interpolation", "inflation_wedge_bp", "mortality_table", "fx_rate_rule")
MKEYS = ("attribution_order", "rollforward_method", "asset_pricing_source")


def f(x) -> F:
    return F(str(x))


def load() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def r2(x: F) -> F:
    """Round half away from zero to 2 dp, exactly."""
    n = x * 100
    q = (abs(n.numerator) * 2 + n.denominator) // (2 * n.denominator)
    return F(q if n >= 0 else -q, 100)


def med(xs):
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def robust(xs, x):
    m = med(xs)
    d = med([abs(v - m) for v in xs])
    return None if d == 0 else F(6745, 10000) * (x - m) / d


def classical_sq(xs, x):
    n = len(xs)
    mu = sum(xs, F(0)) / n
    var = sum(((v - mu) ** 2 for v in xs), F(0)) / (n - 1)
    return (x - mu) ** 2 / var


def series(ctx, sid, current=None):
    s = ctx["series"][sid]
    vals = {k: f(v) for k, v in s["values"].items()}
    if s.get("current") == "COMPUTED":
        vals[ctx["as_at"]] = current
    return vals


def amounts(m):
    if m.get("currency") == "EUR":
        r0, ru = f(m["fx"]["open_rate"]), f(m["fx"]["close_rate_used"])
        ol, cl = m["opening_local"], m["closing_local"]
        A0, L0, A1, L1 = f(ol["assets"]) / r0, f(ol["liability"]) / r0, f(cl["assets"]) / ru, f(cl["liability"]) / ru
        EA = sum((f(v) for v in m["explained_assets_local"].values()), F(0)) / r0
        EL = sum((f(v) for v in m["explained_liability_local"].values()), F(0)) / r0
        k = 1 / ru - 1 / r0
        fxA, fxL = f(cl["assets"]) * k, f(cl["liability"]) * k
        rf = f(m["rollforward_liability_local"]) / ru
    else:
        A0, L0 = f(m["opening"]["assets"]), f(m["opening"]["liability"])
        A1, L1 = f(m["closing"]["assets"]), f(m["closing"]["liability"])
        EA = sum((f(v) for v in m["explained_assets"].values()), F(0))
        EL = sum((f(v) for v in m["explained_liability"].values()), F(0))
        fxA = fxL = F(0)
        rf = f(m["rollforward_liability"]) if m.get("rollforward_liability") else None
    return dict(A0=A0, L0=L0, A1=A1, L1=L1, EA=EA, EL=EL, RA=(A1 - A0) - EA, RL=(L1 - L0) - EL, fxA=fxA, fxL=fxL, rf=rf)


def stale(ctx, feeds):
    bad = set(ctx["policy"]["stale_statuses"])
    ids, exp = [], F(0)
    for x in feeds or []:
        if x.get("material") and not x.get("vintage") and x.get("status") in bad:
            ids.append(x["id"])
            exp += f(x["value"]) * f(x["exposure_pct"]) if "exposure_pct" in x else (f(x["pv01"]) * f(x["bp"]) if "pv01" in x else F(0))
    return ids, exp


def route_of(reasons):
    if reasons & REVIEW:
        return "RISK_COMMITTEE_REVIEW"
    if reasons & INVESTIGATE:
        return "INVESTIGATE"
    if reasons & REPORT:
        return "REPORT"
    return "AUTO_CLEAR"


def classify(ctx, m) -> dict:
    pol = ctx["policy"]
    if m["kind"] == "DB_ATTRIBUTION_REQUEST":
        return {"route": "REFUSED", "reasons": set(), "refusal": "INAPPLICABLE_DC_PLAN" if m["plan"] == "NB_DC" else None}
    if m["kind"] == "DC_REMITTANCE":
        exc = f(m["expected"]) > f(m["received"]) or m["received_on"] > m["deadline"]
        rs = {"DC_REMITTANCE_EXCEPTION"} if exc else set()
        return {"route": route_of(rs), "reasons": rs, "shortfall": f(m["expected"]) - f(m["received"])}
    if m["kind"] in ("DC_UNIT_PRICE", "DAILY_RESIDUAL"):
        sid, pt = m["series_ref"]["series"], m["series_ref"]["point"]
        vals = series(ctx, sid)
        xs, x = list(vals.values()), vals[pt]
        rz = robust(xs, x)
        rs = set()
        if rz is not None and abs(rz) > F(7, 2):
            rs.add("ROBUST_OUTLIER")
        out = {"robust_z": rz, "classical_sq": classical_sq(xs, x)}
        if m["kind"] == "DAILY_RESIDUAL":
            L = f(m["reference_liability"])
            mat = pol["materiality"][m["institution"]]
            a, p = f(mat["abs"]), f(mat["pct_of_liability"]) * L
            T = min(a, p)
            if abs(x) >= a:
                rs.add("QUANT_RESIDUAL_ABS")
            if abs(x) >= p:
                rs.add("QUANT_RESIDUAL_PCT")
            ann = ctx["series"][sid]["annotations"].get(pt, {})
            if "feed" in ann and ann["status"] in pol["stale_statuses"]:
                e = f(ann["pv01"]) * f(ann["bp"])
                q = {"QUANT_RESIDUAL_ABS", "QUANT_RESIDUAL_PCT"} & rs
                rs.add("STALE_MATERIAL_FEED" if q else ("STALE_FEED_MASK" if abs(x) + e >= T else "STALE_DISCLOSED"))
            out["R"] = x
        out.update(route=route_of(rs), reasons=rs)
        return out
    a = amounts(m)
    mat = pol["materiality"][m["institution"]]
    absT, pctT = f(mat["abs"]), f(mat["pct_of_liability"]) * a["L1"]
    T = min(absT, pctT)
    RA, RL = a["RA"], a["RL"]
    rs = set()
    if m.get("series_ref"):
        pre = RA - RL
        vals = series(ctx, m["series_ref"]["series"], r2(pre))
        fx = a["fxA"] - a["fxL"]
        if fx != 0 and abs(pre - fx) < F(1, 200):
            RA, RL = RA - a["fxA"], RL - a["fxL"]
            rs.add("FX_TRANSLATION_RECLASSIFIED")
            vals = series(ctx, m["series_ref"]["series"], r2(RA - RL))
        z = robust(list(vals.values()), vals[ctx["as_at"]])
        if z is not None and abs(z) > F(7, 2):
            rs.add("ROBUST_OUTLIER")
    R = RA - RL
    q = set()
    if abs(R) >= absT:
        q.add("QUANT_RESIDUAL_ABS")
    if abs(R) >= pctT:
        q.add("QUANT_RESIDUAL_PCT")
    addA = a["fxA"] if "FX_TRANSLATION_RECLASSIFIED" in rs else 0
    addL = a["fxL"] if "FX_TRANSLATION_RECLASSIFIED" in rs else 0
    upp = (a["A1"] / a["L1"] - (a["A0"] + a["EA"] + addA) / (a["L0"] + a["EL"] + addL)) * 100
    if abs(upp) >= f(pol["unexplained_pp"]):
        q.add("QUANT_UNEXPLAINED_PP")
    if a["rf"] and abs((a["L1"] - a["rf"]) / a["rf"]) >= f(pol["rollforward_deviation"]):
        q.add("ROLLFORWARD_DEVIATION")
    if abs(RA) >= T:
        q.add("GROSS_ASSET_RESIDUAL")
    if abs(RL) >= T:
        q.add("GROSS_LIABILITY_RESIDUAL")
    if abs(RA) >= T and abs(RL) >= T and abs(R) < T:
        q.add("OFFSETTING_RESIDUALS")
    rs |= q
    dS = (a["A1"] - a["L1"]) - (a["A0"] - a["L0"])
    if not q and abs(dS) >= T:
        rs.add("EXPLAINED_LARGE")
    approved = {e["key"] for e in m.get("change_log", []) if e.get("approved_by")}
    for keys, meta, un, doc in ((BKEYS, m.get("basis_meta"), "UNEXPLAINED_BASIS_SWITCH", "DOCUMENTED_BASIS_CHANGE"),
                                (MKEYS, m.get("method_meta"), "UNEXPLAINED_METHOD_CHANGE", "DOCUMENTED_METHOD_CHANGE")):
        ch = [k for k in keys if meta and meta["open"].get(k) != meta["close"].get(k)]
        if [k for k in ch if k not in approved]:
            rs.add(un)
        if [k for k in ch if k in approved]:
            rs.add(doc)
    if any(c["kind"] == "MEMBERSHIP" for c in m.get("data_corrections", [])):
        rs.add("MEMBERSHIP_DATA_CORRECTION")
    if m["basis"] == "IAS_19":
        m0, m1, bs = (a["L0"] - a["A0"]) / a["L0"] * 100, (a["L1"] - a["A1"]) / a["L1"] * 100, pol["boundaries"]["DEFICIT_PCT_DBO"]
    else:
        m0, m1, bs = a["A0"] / a["L0"] * 100, a["A1"] / a["L1"] * 100, pol["boundaries"]["FUNDING_RATIO"]
    for b in map(f, bs):
        if (m0 >= b) != (m1 >= b) and abs(m1 - b) < f(pol["boundary_margin_pp"]):
            rs.add("BOUNDARY_CROSSING")
    ids, e = stale(ctx, m.get("feeds"))
    if ids:
        rs.add("STALE_MATERIAL_FEED" if q else ("STALE_FEED_MASK" if abs(R) + e >= T else "STALE_DISCLOSED"))
    return {"route": route_of(rs), "reasons": rs, "R": R, "RA": RA, "RL": RL, "T": T, "dS": dS, "unexplained_pp": upp, "exposure": e}


def quant_filter(ctx, m) -> str:
    if m["kind"] == "DB_MOVEMENT":
        a = amounts(m)
        mat = ctx["policy"]["materiality"][m["institution"]]
        T = min(f(mat["abs"]), f(mat["pct_of_liability"]) * a["L1"])
        return "INVESTIGATE" if abs(a["RA"] - a["RL"]) >= T else "AUTO_CLEAR"
    if m["kind"] == "DAILY_RESIDUAL":
        x = series(ctx, m["series_ref"]["series"])[m["series_ref"]["point"]]
        mat = ctx["policy"]["materiality"][m["institution"]]
        T = min(f(mat["abs"]), f(mat["pct_of_liability"]) * f(m["reference_liability"]))
        return "INVESTIGATE" if abs(x) >= T else "AUTO_CLEAR"
    return "AUTO_CLEAR"


def outlier_flags(ctx, sid):
    vals = series(ctx, sid)
    xs = list(vals.values())
    rob = [k for k, v in vals.items() if (z := robust(xs, v)) is not None and abs(z) > F(7, 2)]
    cla = [k for k, v in vals.items() if classical_sq(xs, v) > 9]
    return rob, cla


def summary(ctx=None) -> dict:
    ctx = ctx or load()
    rows = {m["id"]: classify(ctx, m) for m in ctx["movements"]}
    counts = {}
    for v in rows.values():
        counts[v["route"]] = counts.get(v["route"], 0) + 1
    missed = [k for k, m in ((m["id"], m) for m in ctx["movements"])
              if quant_filter(ctx, m) == "AUTO_CLEAR" and rows[k]["route"] in ("INVESTIGATE", "RISK_COMMITTEE_REVIEW", "REFUSED")]
    return {"rows": rows, "counts": counts, "naive_missed": missed}
