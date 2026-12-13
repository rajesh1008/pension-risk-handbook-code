#!/usr/bin/env python3
"""Independent oracle for Chapter 18 (composite dashboard).

Reads fixture_ch18.json as raw JSON and imports nothing from the Chapter 18 lab. Arithmetic differs on purpose:
  * every amount is an exact fractions.Fraction (the lab uses 50-digit Decimal);
  * EUR is translated by multiplying by the reciprocal rate, and group ratios are formed as one fraction;
  * the freshness worst-of is a rank lookup over a dictionary rather than max() over an ordered tuple;
  * business-day ages use calendar arithmetic (whole weeks plus a remainder) rather than day stepping;
  * RAG ratings are restated as threshold tables read top-down;
  * the acceptance gate is an ordered list of (code, predicate) pairs over the panel data.
"""
from __future__ import annotations

import json
from datetime import date
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
FX = json.loads((HERE / "fixture_ch18.json").read_text(encoding="utf-8"))
RANK = {"FRESH": 0, "AGING": 1, "STALE": 2, "EXPIRED": 3, "UNAVAILABLE": 4}


def fr(x) -> F:
    return F(str(x))


def r2(x: F) -> F:
    """Round half up to 2 dp, returned as a Fraction (ties away from zero for positives)."""
    s = 1 if x >= 0 else -1
    n = abs(x) * 100
    q = int(n)
    if n - q >= F(1, 2):
        q += 1
    return F(s * q, 100)


def P(pid):
    return FX["plans"][pid]


# ------------------------------------------------------------------ amounts and group views
def amounts(pid: str, basis: str, source: str = "CLOSING", rate_date: str | None = None) -> tuple[F, F, str, str | None]:
    p = P(pid)
    b = p["local_31_dec_2025"] if source == "LOCAL_31_DEC_2025" else p["bases"][basis]
    measured = b.get("measured", p["measured"])
    a, l = fr(b["assets"]), fr(b["liability"])
    fxd = None
    if p["currency"] == "EUR":
        fxd = rate_date or measured
        rate = fr(FX["fx"]["average_rate"]) if fxd == "AVERAGE" else fr(FX["fx"]["rates"][fxd])
        inv = 1 / rate
        a, l = a * inv, l * inv
    return a, l, measured, fxd


def ratio(a: F, l: F) -> F:
    return a * 100 / l


def group(g: str, basis: str) -> dict:
    rows = [(pid,) + amounts(pid, basis)[:2] for pid in FX["groups"][g]]
    A = sum(r[1] for r in rows)
    L = sum(r[2] for r in rows)
    gs = sum(max(r[1] - r[2], F(0)) for r in rows)
    gd = sum(max(r[2] - r[1], F(0)) for r in rows)
    rs = {r[0]: ratio(r[1], r[2]) for r in rows}
    lo = sorted(rs.items(), key=lambda kv: kv[1])[0]
    return {"A": A, "L": L, "ratio": ratio(A, L), "gs": gs, "gd": gd, "net": A - L, "min": lo,
            "mean": sum(rs.values()) / len(rs), "ratios": rs}


def i1() -> dict:
    ps = FX["i1"]["plans"]
    A = sum(fr(p["assets"]) for p in ps)
    L = sum(fr(p["liability"]) for p in ps)
    rs = [ratio(fr(p["assets"]), fr(p["liability"])) for p in ps]
    return {"aggregate": ratio(A, L), "naive": sum(rs) / len(rs), "A": A, "L": L}


def hedge(pid: str) -> F:
    h = P(pid)["hedge"]
    return fr(h["hedged_pv01"]) * 100 / fr(h["liability_pv01"])


def liquidity() -> dict:
    s = P("PLAN_A")["liquidity_stress"]
    cash = fr(s["same_day_cash"])
    return {"T0_100": cash / fr(s["call_100bp"]), "T0_250": cash / fr(s["call_250bp"]),
            "T5_250": fr(s["usable_5d_250bp"]) / fr(s["call_250bp"]),
            "gap_100": cash - fr(s["call_100bp"]), "gap_250": cash - fr(s["call_250bp"])}


# ------------------------------------------------------------------ freshness and ratings
def header(pids) -> tuple[str, str, str]:
    best = None
    for pid in pids:
        for r in P(pid).get("freshness", []):
            if not r["material"] or r.get("vintage"):
                continue
            key = (-RANK[r["status"]], r["measured"], r["id"])
            if best is None or key < best[0]:
                best = (key, r)
    r = best[1]
    return r["status"], r["id"], r["measured"]


def ratings(pid: str) -> dict:
    pol = FX["rag_policy"]
    p = P(pid)
    out = {}

    def band(x, table):
        for lim, lab in table:
            if x >= lim:
                return lab
        return "RED"

    if "TECHNICAL_PROVISIONS" in p["bases"]:
        a, l, _, _ = amounts(pid, "TECHNICAL_PROVISIONS")
        out["FUNDING_TP"] = band(ratio(a, l), [(fr(pol["FUNDING_TP"]["green_min_pct"]), "GREEN"), (fr(pol["FUNDING_TP"]["amber_min_pct"]), "AMBER")])
    a, l, _, _ = amounts(pid, "IAS_19")
    out["ACCOUNTING_IAS19"] = "GREEN" if a >= l else ("AMBER" if (l - a) / l <= fr(pol["ACCOUNTING_IAS19"]["amber_max_deficit_share"]) else "RED")
    gap = abs(hedge(pid) - fr(p["hedge"]["target_pct"]))
    out["HEDGE"] = "GREEN" if gap <= fr(pol["HEDGE"]["green_band_pp"]) else "AMBER" if gap <= fr(pol["HEDGE"]["amber_band_pp"]) else "RED"
    if p.get("leveraged_ldi"):
        out["COLLATERAL_HEADROOM"] = band(fr(p["ldi"]["headroom_bp"]), [(fr(pol["COLLATERAL_HEADROOM"]["green_min_bp"]), "GREEN"), (fr(pol["COLLATERAL_HEADROOM"]["amber_min_bp"]), "AMBER")])
        lq = liquidity()
        for k in ("T0_100", "T0_250", "T5_250"):
            out["LIQUIDITY_" + k] = band(lq[k], [(fr(pol["LIQUIDITY"]["green_min"]), "GREEN"), (fr(pol["LIQUIDITY"]["amber_min"]), "AMBER")])
    if "covenant" in p:
        out["COVENANT"] = pol["COVENANT"][p["covenant"]["status"]]
    out["FRESHNESS"] = pol["FRESHNESS"][header([pid])[0]]
    return out


def bd_age(a: date, b: date) -> int:
    days = (b - a).days
    weeks, rem = divmod(days, 7)
    n = weeks * 5
    wd = a.weekday()
    for i in range(1, rem + 1):
        if (wd + i) % 7 < 5:
            n += 1
    return n


def dc() -> dict:
    p = P("NB_DC")
    pub = date.fromisoformat(FX["dashboard"]["publication"])
    asat = date.fromisoformat(FX["dashboard"]["as_at"])
    rem = {}
    for r in p["remittances"]:
        dl = date.fromisoformat(r["deadline"])
        rem[r["month"]] = ("NOT_YET_DUE" if pub <= dl else "OVERDUE") if r["paid"] is None else ("ON_TIME" if date.fromisoformat(r["paid"]) <= dl else "LATE")
    pol = p["unit_price_policy"]
    prices = {}
    for u in p["unit_prices"]:
        age = bd_age(date.fromisoformat(u["priced"]), asat)
        prices[u["fund"]] = (age, "FRESH" if age <= pol["fresh_max_bd"] else "AGING" if age <= pol["aging_max_bd"] else "STALE")
    c = p["contributions_fy"]
    return {"remittances": rem, "prices": prices, "accrual": fr(c["opening_accrual"]) + fr(c["due"]) - fr(c["paid"])}


# ------------------------------------------------------------------ the gate, restated
def gate(p: dict) -> str | None:
    asat = FX["dashboard"]["as_at"]
    if p["kind"] == "HEDGE_GROUP":
        return "CROSS_CURRENCY_HEDGE_AGGREGATE" if len({c["currency"] for c in p["components"]}) != 1 else None
    if p["kind"] == "COMPOSITE":
        rows = p["rows"]
        truth = header([p["plan"]])[0]
        reds = {r["metric"] for r in rows if r["rating"] == "RED"}
        rules = [("BASIS_UNLABELLED", lambda: any(r["basis"] in (None, "") for r in rows)),
                 ("BLENDED_RAG", lambda: p["overall_light"] is not None),
                 ("FRESHNESS_OVERSTATED", lambda: RANK[p["header_status"]] < RANK[truth]),
                 ("ESCALATION_MISSING", lambda: not reds <= {e["dimension"] for e in p["escalations"]})]
        for code, pred in rules:
            if pred():
                return code
        return None
    cs = p["components"]
    A = sum(fr(c["assets"]) for c in cs)
    L = sum(fr(c["liability"]) for c in cs)
    rep = fr(p["reported_ratio"])
    mean = r2(sum(ratio(fr(c["assets"]), fr(c["liability"])) for c in cs) / len(cs))
    nets = [fr(c["assets"]) - fr(c["liability"]) for c in cs]
    rules = [("INAPPLICABLE_DC_PLAN", lambda: any(c["plan_type"] == "DC" for c in cs)),
             ("BASIS_UNLABELLED", lambda: any(not c["basis"] for c in cs)),
             ("MIXED_BASIS", lambda: len({c["basis"] for c in cs}) > 1),
             ("MIXED_CURRENCY", lambda: any(c["currency"] != FX["dashboard"]["presentation_currency"] for c in cs)),
             ("MEASUREMENT_DATE_MISMATCH", lambda: any(c["measured"] != asat for c in cs)),
             ("FX_RATE_DATE_MISMATCH", lambda: any(c["fx_date"] not in (None, c["measured"]) for c in cs)),
             ("AVERAGED_RATIO", lambda: rep != r2(ratio(A, L)) and rep == mean),
             ("RATIO_NOT_RECOMPUTED", lambda: rep != r2(ratio(A, L))),
             ("GROSS_DEFICIT_HIDDEN", lambda: any(n < 0 for n in nets) and not p["shows_gross"]),
             ("NETTED_RING_FENCED_SURPLUS", lambda: p["headline"] == "NET" and any(n < 0 for n in nets) and any(n > 0 for n in nets)
              and not FX["dashboard"]["offset_right"].get(p["group"], False)),
             ("EXTREMES_HIDDEN", lambda: not p["shows_extremes"])]
    for code, pred in rules:
        if pred():
            return code
    return None


# ------------------------------------------------------------------ planted bugs, restated
def blended(pid: str) -> tuple[F, str]:
    sc = FX["rag_policy"]["score"]
    rs = ratings(pid)
    m = F(sum(sc[v] for v in rs.values()), len(rs))
    lab = "GREEN" if m >= F(5, 2) else "AMBER/GREEN" if m >= 2 else "AMBER" if m >= F(3, 2) else "RED"
    return m, lab


def ace_local_overstatement() -> F:
    a, l, _, _ = amounts("ACE", "IAS_19", source="LOCAL_31_DEC_2025", rate_date=FX["dashboard"]["as_at"])
    a0, l0, _, _ = amounts("ACE", "IAS_19")
    return (a - l) - (a0 - l0)


def summary() -> dict:
    mt, mi, ai = group("MERCIA", "TECHNICAL_PROVISIONS"), group("MERCIA", "IAS_19"), group("AURELIA", "IAS_19")
    return {"mercia_tp": r2(mt["ratio"]), "mercia_ias19": r2(mi["ratio"]), "aurelia_ias19": r2(ai["ratio"]),
            "i1": r2(i1()["aggregate"]), "header": header(["PLAN_A", "MLDB", "AUK", "ACE"])[0]}


if __name__ == "__main__":
    for k, v in summary().items():
        print(k, float(v) if isinstance(v, F) else v)
