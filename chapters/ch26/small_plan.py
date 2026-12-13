#!/usr/bin/env python3
"""Chapter 26 lab: small plan adaptation (SYNTHETIC).

The Wyvern Building Society Staff Pension Scheme (WBS): 142 members, a quarterly custodian statement, a triennial valuation
(31 Mar 2025, received 20 Feb 2026) and an annual actuarial report (31 Mar 2026, received 14 Sep 2026). The engine rolls the
technical provisions forward from the latest known base using only the disclosed assumptions (discount margin over a public gilt
yield, a rounded duration, a rounded inflation sensitivity, benefit outgo), rolls the assets forward from the latest known
statement using public proxies, applies events the administrator knows of, and attaches a band built from what the inputs do
not tell us: proxy tracking error and unpriced assets since the statement date, the rounding of the disclosed sensitivities,
membership experience not yet reflected (member-level, so lumpy for a small plan) and a roll-forward method allowance. A
publication rule (PUB-RULES-1.0) turns the band into a cadence and a precision: a daily point, a daily range, a month-end range
or the statement-date figure only, and refuses daily precision the inputs cannot support. Disclosure controls from Chapter 22
(k = 5, dominance (1, 80%), extreme statistics, secondary suppression) are applied to the scheme's small tables. Acceptance
challenge: widen uncertainty or withhold unsupported daily precision. Three planted bugs:
  (a) the band omits membership experience and the method allowance (a large-plan default);
  (b) asset staleness is counted from the statement's receipt date, not its as-at date;
  (c) secondary suppression is skipped, so a suppressed cell can be recovered from the total.
Python 3.13 standard library only.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal as D, localcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture_ch26.json"
sys.path.insert(0, str(HERE.parent))

CODES = {
    "DC_NOT_APPLICABLE": "a defined benefit funding measure requested for a defined contribution plan",
    "BACKDATED_KNOWLEDGE": "the output uses a valuation, report or statement before it was received",
    "SUPERSEDED_BASE": "a newer liability base or statement was known on the publication date",
    "MIN_INFO_MISSING": "a minimum-information item needed for this output is missing",
    "UNPRICED_EVENT": "a known event after the statement date is not reflected in the estimate",
    "DAILY_NOT_SUPPORTED": "the band on this date does not support a daily figure",
    "NOT_A_PUBLICATION_DATE": "the supported cadence does not publish on this date",
    "BASIS_CONFLATION": "assets or liabilities are on a different basis from the measure's label",
    "PERIOD_LABEL_MISSING": "the dates of the asset and liability inputs, or the roll-forward flag, are not shown",
    "UNSUPPORTED_PRECISION": "the figure is shown more precisely than the band supports",
    "BAND_MISSING": "an estimated figure is shown without its band",
    "BAND_TOO_NARROW": "the band shown is narrower than the band the inputs support",
    "SMALL_CELL": "a published non-zero cell has fewer members than the threshold",
    "DOMINANCE": "the largest contributor exceeds the dominance share of the cell",
    "DIFFERENCING": "a suppressed cell could be recovered from the published cells and total",
    "EXTREME_STATISTIC": "a maximum or minimum of a small population identifies a person",
}
REVISABLE = {"PERIOD_LABEL_MISSING", "UNSUPPORTED_PRECISION", "BAND_MISSING", "BAND_TOO_NARROW", "SMALL_CELL", "DOMINANCE", "DIFFERENCING"}
LADDER_ORDER = ("DAILY_POINT_2DP", "DAILY_POINT_1DP", "DAILY_RANGE", "MONTHLY_RANGE", "QUARTERLY_ONLY", "WITHHELD")
STEP = {"DAILY_POINT_2DP": D("0.01"), "DAILY_POINT_1DP": D("0.1"), "DAILY_RANGE": D("1"), "MONTHLY_RANGE": D("1"), "QUARTERLY_ONLY": D("1")}
MIN_INFO = ("BASE_TP", "DISCOUNT_REFERENCE", "DURATION", "INFLATION_SENSITIVITY", "OUTGO", "MEMBER_DATA", "CUSTODIAN_STATEMENT",
            "FUND_PROXIES", "CASHFLOW_LOG", "MARKET_INDICES")


# ------------------------------------------------------------------ basics
def load(path: Path | None = None) -> dict:
    ctx = json.loads((path or FIXTURE).read_text(encoding="utf-8"))
    ctx["_mk"] = {r["date"]: r for r in ctx["market"]}
    ctx["_hol"] = set(ctx["holidays"])
    ctx["_base"] = {b["id"]: b for b in ctx["liability_bases"]}
    return ctx


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def d_(s: str) -> date:
    return date.fromisoformat(s)


def q2(x: D) -> D:
    return x.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def q4(x: D) -> D:
    return x.quantize(D("0.0001"), rounding=ROUND_HALF_UP)


def sqrt(x: D) -> D:
    with localcontext() as c:
        c.prec = 40
        return x.sqrt() if x > 0 else D(0)


def is_bday(ctx: dict, d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in ctx["_hol"]


def bdays(ctx: dict, a: str, b: str) -> list[str]:
    """Business days in (a, b]."""
    out, d = [], d_(a) + timedelta(days=1)
    while d <= d_(b):
        if is_bday(ctx, d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def window_days(ctx: dict) -> list[str]:
    w = ctx["window"]
    return [w["start"]] + bdays(ctx, w["start"], w["end"]) if is_bday(ctx, d_(w["start"])) else bdays(ctx, w["start"], w["end"])


def market(ctx: dict, t: str) -> dict:
    """Market row on t, or the last business day before t."""
    d = d_(t)
    while d.isoformat() not in ctx["_mk"]:
        d -= timedelta(days=1)
        if d < date(2026, 3, 31):
            raise KeyError(t)
    return ctx["_mk"][d.isoformat()]


def month_end_bday(ctx: dict, t: str) -> bool:
    d = d_(t)
    n = d + timedelta(days=1)
    while not is_bday(ctx, n):
        n += timedelta(days=1)
    return n.month != d.month


# ------------------------------------------------------------------ bases and members
def known_base(ctx: dict, t: str) -> dict:
    known = [b for b in ctx["liability_bases"] if b["received"] <= t]
    return max(known, key=lambda b: b["effective"])


def known_statement(ctx: dict, t: str) -> dict:
    known = [s for s in ctx["statements"] if s["received"] <= t]
    return max(known, key=lambda s: s["as_at"])


def base_members(ctx: dict, base_id: str) -> list[dict]:
    """Uninsured members at the base date with reserve, release fraction and one-year death probability."""
    out = []
    if base_id == "R1":
        for m in ctx["members_r1"]:
            if not m["insured"]:
                out.append({"member": m["member"], "status": m["status"], "reserve": D(m["reserve_r1"]), "release": D(m["release_on_death"]), "q": D(m["q_r1"])})
    else:
        for m in ctx["members_r1"]:
            if not m["insured"] and m["reserve_v0"] is not None:
                out.append({"member": m["member"], "status": m["status"], "reserve": D(m["reserve_v0"]), "release": D(m["release_on_death"]), "q": D(m["q_v0"])})
        for x in ctx["exits_before_r1"]:
            out.append({"member": x["member"], "status": x["status"], "reserve": D(x["reserve_v0"]), "release": D(x["release_on_death"]), "q": D(x["q_v0"])})
    return out


def tp_uninsured(ctx: dict, base_id: str) -> D:
    return sum((m["reserve"] for m in base_members(ctx, base_id)), D(0))


def tp_insured(ctx: dict, base_id: str) -> D:
    return D(ctx["_base"][base_id]["tp_insured"])


# ------------------------------------------------------------------ liability roll-forward
def tau(a: str, b: str) -> D:
    return D((d_(b) - d_(a)).days) / D(365)


def known_events(ctx: dict, base: dict, t: str, skip: tuple = ()) -> list[dict]:
    """Events after the base effective date and known by t: pre-R1 exits (for a V0 base) and live events."""
    ev = []
    if base["id"] == "V0":
        for x in ctx["exits_before_r1"]:
            if base["effective"] < x["date"] and x["known"] <= t:
                ev.append({"member": x["member"], "kind": x["event"], "date": x["date"], "reserve": D(x["reserve_v0"]),
                           "release": D(x["release_on_death"]) if x["event"] == "DEATH" else D(1), "cetv": D(x.get("cetv") or 0)})
    for e in ctx["events"]:
        if base["effective"] < e["date"] and e["known"] <= t and e["event_id"] not in skip:
            m = next(r for r in ctx["members_r1"] if r["member"] == e["member"])
            res = D(m["reserve_r1"] if base["id"] == "R1" else m["reserve_v0"])
            ev.append({"member": e["member"], "kind": e["kind"], "date": e["date"], "reserve": res, "release": D(1), "cetv": D(e["cetv"])})
    return ev


def liabilities(ctx: dict, t: str, base_id: str | None = None, apply_events: bool = True, skip: tuple = ()) -> dict:
    base = ctx["_base"][base_id] if base_id else known_base(ctx, t)
    L0 = tp_uninsured(ctx, base["id"])
    i = (D(base["gilt_at_effective"]) + D(base["discount_margin"])) / 100
    tt = tau(base["effective"], t)
    mk = market(ctx, t) if t >= "2026-03-31" else None
    if base["effective"] == "2025-03-31" and t == "2026-03-31":
        mk = ctx["_mk"]["2026-03-31"]
    dy = (D(mk["gilt_15y"]) - D(base["gilt_at_effective"])) / 100
    dpi = (D(mk["breakeven_15y"]) - D(base["breakeven_at_effective"])) / 100
    Dur, Dpi, w = D(base["duration_disclosed"]), D(base["inflation_duration_disclosed"]), D(base["inflation_linked_share"])
    L_int = L0 * (1 + i * tt) - D(base["outgo_uninsured_pa"]) * tt
    factor = 1 - Dur * dy + Dpi * w * dpi
    scale = (L_int * factor) / L0
    ev = known_events(ctx, base, t, skip) if apply_events else []
    released = sum((e["reserve"] * e["release"] * scale for e in ev), D(0))
    Lu = L_int * factor - released
    return {"base": base["id"], "tau": tt, "L0": L0, "i": i, "dy": dy, "dpi": dpi, "L_int": L_int, "factor": factor, "scale": scale,
            "events": ev, "released": released, "L_uninsured": Lu, "L_insured": tp_insured(ctx, base["id"]), "L_total": Lu + tp_insured(ctx, base["id"])}


def experience_var(ctx: dict, base_id: str, tt: D, scale: D = D(1)) -> D:
    """Variance of the liability release from deaths not yet reflected: tau * sum q(1-q)(release * reserve * scale)^2."""
    return tt * sum((m["q"] * (1 - m["q"]) * (m["release"] * m["reserve"] * scale) ** 2 for m in base_members(ctx, base_id)), D(0))


def liability_var(ctx: dict, lia: dict, bugs: tuple = ()) -> dict:
    base = ctx["_base"][lia["base"]]
    r3 = sqrt(D(3))
    sd_dur = lia["L_int"] * abs(lia["dy"]) * D(base["duration_rounding"]) / r3
    sd_inf = lia["L_int"] * D(base["inflation_linked_share"]) * abs(lia["dpi"]) * D(base["inflation_duration_rounding"]) / r3
    var = {"duration_rounding": sd_dur ** 2, "inflation_rounding": sd_inf ** 2}
    if "a" not in bugs:
        var["experience"] = experience_var(ctx, lia["base"], lia["tau"], lia["scale"])
        var["method"] = (D(ctx["policy"]["method_error_pa"]) * lia["tau"] * lia["L_uninsured"]) ** 2
    return var


# ------------------------------------------------------------------ assets
def assets(ctx: dict, t: str, stmt_id: str | None = None, apply_events: bool = True, bugs: tuple = (), skip: tuple = ()) -> dict:
    s = next(x for x in ctx["statements"] if x["statement_id"] == stmt_id) if stmt_id else known_statement(ctx, t)
    mk_t, mk_s = market(ctx, t), ctx["_mk"][s["as_at"]]
    funds = {f["fund"]: f for f in ctx["funds"]}
    val, var = {}, {}
    start = s["received"] if "b" in bugs else s["as_at"]
    n = D(len(bdays(ctx, start, t))) if t > start else D(0)
    tdp = D(ctx["policy"]["trading_days_pa"])
    for k, h in s["holdings"].items():
        f, H = funds[k], D(h)
        if f["proxy"]:
            v = H * D(mk_t[f["proxy"]]) / D(mk_s[f["proxy"]])
            var[k] = (v * D(f["tracking_error_pa"])) ** 2 * n / tdp
        else:
            v = H
            var[k] = (v * D(f["volatility_pa"])) ** 2 * n / tdp
        val[k] = v
    flows = [c for c in ctx["cashflows"] if s["as_at"] < c["date"] <= t]
    cf = sum((D(c["amount"]) for c in flows), D(0))
    ev = [e for e in ctx["events"] if s["as_at"] < e["date"] <= t and e["known"] <= t and e["event_id"] not in skip] if apply_events else []
    evc = sum((D(e["cetv"]) for e in ev), D(0))
    val["CASH"] = val["CASH"] + cf - evc
    unpriced = sum((val[k] for k in val if not funds[k]["proxy"] and k != "CASH"), D(0))
    Au = sum(val.values(), D(0))
    return {"statement": s["statement_id"], "as_at": s["as_at"], "received": s["received"], "bdays_since": int(n), "funds": val, "var": var,
            "cashflows": cf, "events": [e["event_id"] for e in ev], "event_cash": evc, "A_uninsured": Au, "unpriced_share": unpriced / Au}


# ------------------------------------------------------------------ band and publication rule
def band(ctx: dict, t: str, bugs: tuple = (), base_id: str | None = None, stmt_id: str | None = None,
         apply_events: bool = True, drop: tuple = (), skip: tuple = ()) -> dict:
    lia = liabilities(ctx, t, base_id, apply_events, skip)
    ast = assets(ctx, t, stmt_id, apply_events, bugs, skip)
    if base_id is None:
        lia_base = known_base(ctx, t)["id"]
    else:
        lia_base = base_id
    ins = tp_insured(ctx, lia_base)
    A, L = ast["A_uninsured"] + ins, lia["L_uninsured"] + ins
    lv = liability_var(ctx, lia, bugs)
    if "MEMBER_DATA" in drop and "experience" in lv:
        lv["experience"] = (D(ctx["policy"]["experience_fallback_pa"]) * sqrt(lia["tau"]) * lia["L_uninsured"]) ** 2
    vA, vL = sum(ast["var"].values(), D(0)), sum(lv.values(), D(0))
    r = A / L
    rel = sqrt(vA / A ** 2 + vL / L ** 2)
    z = D(ctx["policy"]["z"])
    h = z * r * rel * 100
    return {"date": t, "base": lia_base, "statement": ast["statement"], "A": A, "L": L, "deficit": A - L, "ratio_pct": r * 100,
            "sd_A": sqrt(vA), "sd_L": sqrt(vL), "half_width_pp": h, "lo_pct": r * 100 - h, "hi_pct": r * 100 + h,
            "var_A": ast["var"], "var_L": lv, "assets": ast, "liabilities": lia, "unpriced_share": ast["unpriced_share"]}


def ladder(ctx: dict, h: D) -> str:
    for name, lim in ctx["policy"]["ladder"]:
        if name.startswith("DAILY_POINT") or name == "DAILY_RANGE":
            if (h < D(lim)) if name.startswith("DAILY_POINT") else (h <= D(lim)):
                return name
        elif h <= D(lim):
            return name
    return ctx["policy"]["else"]


def cadence(ctx: dict, t: str, bugs: tuple = (), drop: tuple = ()) -> dict:
    """PUB-RULES-1.0: the most frequent and precise publication the inputs support on date t."""
    reasons = []
    if {"BASE_TP", "DISCOUNT_REFERENCE", "DURATION", "CUSTODIAN_STATEMENT"} & set(drop):
        return {"date": t, "cadence": "WITHHELD", "reasons": ["MIN_INFO_MISSING:" + ",".join(sorted({"BASE_TP", "DISCOUNT_REFERENCE", "DURATION", "CUSTODIAN_STATEMENT"} & set(drop)))]}
    b = band(ctx, t, bugs, drop=drop)
    c = ladder(ctx, b["half_width_pp"])
    if b["unpriced_share"] > D(ctx["policy"]["stale_share_max"]) and LADDER_ORDER.index(c) < LADDER_ORDER.index("MONTHLY_RANGE"):
        c, _ = "MONTHLY_RANGE", reasons.append("STALE_SHARE")
    for item, worst in (("INFLATION_SENSITIVITY", "MONTHLY_RANGE"), ("OUTGO", "MONTHLY_RANGE"),
                        ("CASHFLOW_LOG", "QUARTERLY_ONLY"), ("FUND_PROXIES", "QUARTERLY_ONLY"), ("MARKET_INDICES", "QUARTERLY_ONLY")):
        if item in drop and LADDER_ORDER.index(c) < LADDER_ORDER.index(worst):
            c = worst
            reasons.append("MIN_INFO_MISSING:" + item)
    if "MEMBER_DATA" in drop:
        reasons.append("MIN_INFO_MISSING:MEMBER_DATA (fallback experience allowance)")
    if b["liabilities"]["tau"] > 1:
        reasons.append("BASE_OLDER_THAN_ONE_YEAR")
    return {"date": t, "cadence": c, "reasons": reasons, "half_width_pp": b["half_width_pp"], "ratio_pct": b["ratio_pct"],
            "base": b["base"], "statement": b["statement"], "band": b}


def display(ctx: dict, b: dict, cad: str) -> dict:
    """The publishable figure: point to the ladder's step, or the range rounded outward to whole percentage points."""
    if cad.startswith("DAILY_POINT"):
        st = STEP[cad]
        return {"kind": "POINT", "value": b["ratio_pct"].quantize(st, rounding=ROUND_HALF_UP), "lo": (b["lo_pct"] / st).to_integral_value(ROUND_FLOOR) * st,
                "hi": (b["hi_pct"] / st).to_integral_value(ROUND_CEILING) * st}
    if cad == "WITHHELD":
        return {"kind": "NONE"}
    return {"kind": "RANGE", "lo": b["lo_pct"].to_integral_value(ROUND_FLOOR), "hi": b["hi_pct"].to_integral_value(ROUND_CEILING)}


def timeline(ctx: dict, bugs: tuple = ()) -> list[dict]:
    out = []
    for t in window_days(ctx):
        c = cadence(ctx, t, bugs)
        out.append({"date": t, "cadence": c["cadence"], "h": q4(c["half_width_pp"]), "ratio": q4(c["ratio_pct"]), "base": c["base"], "statement": c["statement"]})
    return out


def timeline_summary(ctx: dict, bugs: tuple = ()) -> dict:
    tl = timeline(ctx, bugs)
    counts = {}
    for r in tl:
        counts[r["cadence"]] = counts.get(r["cadence"], 0) + 1
    changes = [(tl[k]["date"], tl[k - 1]["cadence"], tl[k]["cadence"]) for k in range(1, len(tl)) if tl[k]["cadence"] != tl[k - 1]["cadence"]]
    daily = sum(v for k, v in counts.items() if k.startswith("DAILY"))
    return {"days": len(tl), "counts": counts, "daily_supported_days": daily, "changes": changes,
            "first": tl[0], "last": tl[-1], "max_h": max(r["h"] for r in tl), "min_h": min(r["h"] for r in tl)}


def publications(ctx: dict, bugs: tuple = ()) -> list[dict]:
    """What the administrator actually publishes over the window under PUB-RULES-1.0."""
    pubs = []
    for t in window_days(ctx):
        c = cadence(ctx, t, bugs)
        cad = c["cadence"]
        if cad.startswith("DAILY") or (cad == "MONTHLY_RANGE" and month_end_bday(ctx, t)):
            pubs.append({"date": t, "cadence": cad, **display(ctx, c["band"], cad), "base": c["base"], "statement": c["statement"]})
    for s in ctx["statements"]:
        w = ctx["window"]
        if w["start"] <= s["received"] <= w["end"]:
            b = band(ctx, s["as_at"], bugs, base_id=known_base(ctx, s["received"])["id"], stmt_id=s["statement_id"])
            pubs.append({"date": s["received"], "cadence": "QUARTERLY_ONLY", "as_at": s["as_at"], **display(ctx, b, "QUARTERLY_ONLY"), "base": b["base"], "statement": s["statement_id"]})
    return sorted(pubs, key=lambda p: (p["date"], p["cadence"]))


def projected_stop(ctx: dict, after: str | None = None, limit: str = "2027-06-30", bugs: tuple = ()) -> dict:
    """First business day after the window on which a daily range is no longer supported, if no new statement or report arrives
    and markets stay at their last observed level."""
    d = d_(after or ctx["window"]["end"])
    while d.isoformat() <= limit:
        d += timedelta(days=1)
        if not is_bday(ctx, d):
            continue
        c = cadence(ctx, d.isoformat(), bugs)
        if not c["cadence"].startswith("DAILY"):
            return {"date": d.isoformat(), "cadence": c["cadence"], "h": q4(c["half_width_pp"]), "statement": c["statement"], "base": c["base"]}
    return {"date": None}


# ------------------------------------------------------------------ backtests and rebase
def backtest_liabilities(ctx: dict) -> dict:
    """Roll the 2025 valuation forward to 31 Mar 2026 and compare with the 2026 actuarial report."""
    act = tp_uninsured(ctx, "R1")
    out = {"actual": act}
    for name, ev, bugs in (("naive_no_events", False, ()), ("event_adjusted", True, ()), ("event_adjusted_market_only", True, ("a",))):
        l = liabilities(ctx, "2026-03-31", "V0", ev)
        v = liability_var(ctx, l, bugs)
        sd = sqrt(sum(v.values(), D(0)))
        miss = act - l["L_uninsured"]
        out[name] = {"rolled": q2(l["L_uninsured"]), "miss": q2(miss), "miss_pct": q4(miss / l["L_uninsured"] * 100), "sd": q2(sd),
                     "z": q4(miss / sd), "inside_2sd": abs(miss) <= 2 * sd, "released": q2(l["released"]),
                     "components": {k: q2(sqrt(x)) for k, x in v.items()}}
    return out


def backtest_assets(ctx: dict, bugs: tuple = ()) -> list[dict]:
    out = []
    st = sorted(ctx["statements"], key=lambda s: s["as_at"])
    for a, b in zip(st, st[1:]):
        e = assets(ctx, b["as_at"], a["statement_id"], True, bugs)
        act = sum((D(v) for v in b["holdings"].values()), D(0))
        sd = sqrt(sum(e["var"].values(), D(0)))
        out.append({"from": a["as_at"], "to": b["as_at"], "estimate": q2(e["A_uninsured"]), "actual": q2(act), "miss": q2(act - e["A_uninsured"]),
                    "sd": q2(sd), "z": q4((act - e["A_uninsured"]) / sd), "inside_2sd": abs(act - e["A_uninsured"]) <= 2 * sd,
                    "funds": {k: {"estimate": q2(e["funds"][k]), "actual": b["holdings"][k], "miss": q2(D(b["holdings"][k]) - e["funds"][k]),
                                  "sd": q2(sqrt(e["var"][k]))} for k in e["funds"]}})
    return out


def rebase_check(ctx: dict) -> list[dict]:
    """Month-end ranges published on the 2025 base, against the estimate for the same date rebuilt on the 2026 report."""
    out = []
    for p in publications(ctx):
        if p["cadence"] == "MONTHLY_RANGE" and p["base"] == "V0":
            r1 = band(ctx, p["date"], base_id="R1")
            out.append({"date": p["date"], "published": [p["lo"], p["hi"]], "rebased": q4(r1["ratio_pct"]),
                        "inside": p["lo"] <= r1["ratio_pct"] <= p["hi"], "v0_central": q4(band(ctx, p["date"])["ratio_pct"])})
    return out


def one_cheque(ctx: dict) -> dict:
    """EV-01: one CETV paid on 9 Sep 2026. Before and after, and the counterfactual where the cheque equals the reserve."""
    e = ctx["events"][0]
    t = e["date"]
    before, after = band(ctx, t, skip=(e["event_id"],)), band(ctx, t)
    lia = after["liabilities"]
    ev = next(x for x in lia["events"] if x["member"] == e["member"])
    reserve_t = ev["reserve"] * lia["scale"]
    cetv = D(e["cetv"])
    A0, L0 = before["A"], before["L"]
    eq = {"A": A0 - reserve_t, "L": L0 - reserve_t}
    return {"date": t, "member": e["member"], "cetv": cetv, "reserve_rolled": q2(reserve_t),
            "before": {"A": q2(A0), "L": q2(L0), "deficit": q2(A0 - L0), "ratio": q4(A0 / L0 * 100)},
            "after": {"A": q2(after["A"]), "L": q2(after["L"]), "deficit": q2(after["A"] - after["L"]), "ratio": q4(after["A"] / after["L"] * 100)},
            "deficit_change": q2((after["A"] - after["L"]) - (A0 - L0)), "ratio_change_pp": q4((after["A"] / after["L"] - A0 / L0) * 100),
            "equal_cheque": {"deficit_change": q2((eq["A"] - eq["L"]) - (A0 - L0)), "ratio": q4(eq["A"] / eq["L"] * 100),
                             "ratio_change_pp": q4((eq["A"] / eq["L"] - A0 / L0) * 100)},
            "cetv_share_of_assets_pct": q4(cetv / A0 * 100), "material": cetv / A0 > D(ctx["policy"]["event_materiality_assets"]),
            "unadjusted_overstates_ratio_pp": q4((A0 / L0 - after["A"] / after["L"]) * 100)}


# ------------------------------------------------------------------ disclosure controls (Chapter 22 policy)
def tables(ctx: dict, scale: int = 1) -> dict:
    by = {}
    for m in ctx["members_r1"]:
        by.setdefault(m["status"], []).append(D(m["reserve_r1"]))
    t_status = {"id": "T-STATUS", "title": "Members by status at 31 March 2026", "measure": "count",
                "cells": {s: {"n": len(v) * scale, "values": v * scale} for s, v in sorted(by.items())}}
    ex = {}
    for x in ctx["exits_before_r1"]:
        amt = D(x.get("cetv") or 0) if x["event"] == "TRANSFER_OUT" else D(x["reserve_v0"]) * D(x["release_on_death"])
        ex.setdefault(x["event"], []).append(amt)
    t_exits = {"id": "T-EXITS", "title": "Exits in the year to 31 March 2026 (liability released or transfer paid)", "measure": "amount",
               "cells": {k: {"n": len(v) * scale, "values": v * scale} for k, v in sorted(ex.items())}}
    qv = [D(q["amount"]) for q in ctx["cetv_quotes"] if "2025-10-01" <= q["issued"] <= "2026-09-30"]
    t_quotes = {"id": "T-QUOTES", "title": "Transfer value quotations issued in the year to 30 September 2026", "measure": "amount",
                "cells": {"QUOTATIONS": {"n": len(qv) * scale, "values": qv * scale}}}
    return {"T-STATUS": t_status, "T-EXITS": t_exits, "T-QUOTES": t_quotes}


def protect(ctx: dict, table: dict, bugs: tuple = ()) -> dict:
    P = ctx["consumes"]["CH22_policy"]
    k, dom = P["k"], D(P["dominance_k_pct"])
    codes, sup, why = [], set(), {}
    for lab, c in table["cells"].items():
        if 0 < c["n"] < k:
            sup.add(lab); why[lab] = "SMALL_CELL"
        elif c["n"] >= k and table["measure"] == "amount" and c["values"] and max(c["values"]) * 100 > sum(c["values"]) * dom:
            sup.add(lab); why[lab] = "DOMINANCE"
    codes += sorted(set(why.values()))
    multi = len(table["cells"]) > 1
    if multi and len(sup) == 1 and "c" not in bugs:
        rest = [(table["cells"][l]["n"], sum(table["cells"][l]["values"]), l) for l in table["cells"] if l not in sup and table["cells"][l]["n"] > 0]
        if rest:
            sec = min(rest)[2]
            sup.add(sec); why[sec] = "DIFFERENCING"; codes.append("DIFFERENCING")
    def val(c):
        return c["n"] if table["measure"] == "count" else sum(c["values"], D(0))
    total = sum((val(c) for c in table["cells"].values()), 0)
    published = {l: (None if l in sup else val(c)) for l, c in table["cells"].items()}
    recovered = {}
    hidden = [l for l in published if published[l] is None]
    if multi and len(hidden) == 1:
        recovered[hidden[0]] = total - sum(v for v in published.values() if v is not None)
    counts_only = {l: table["cells"][l]["n"] for l in table["cells"] if why.get(l) == "DOMINANCE"}
    return {"id": table["id"], "codes": codes, "suppressed": {l: why[l] for l in sorted(sup)}, "published": published,
            "total": total if multi else None, "recovered": recovered, "counts_published_for_dominant_cells": counts_only}


def extreme_statistic(ctx: dict, stat: str = "MAX") -> dict:
    P = ctx["consumes"]["CH22_policy"]
    return {"stat": stat, "decision": "WITHHOLD" if stat in P["extreme_statistics"] else "PUBLISH", "code": "EXTREME_STATISTIC"}


# ------------------------------------------------------------------ minimum information, controls profile, Northbridge, scaling
def min_info_effects(ctx: dict, t: str = "2026-10-15") -> list[dict]:
    full = cadence(ctx, t)
    out = [{"dropped": None, "cadence": full["cadence"], "h": q4(full["half_width_pp"])}]
    for item in MIN_INFO:
        c = cadence(ctx, t, drop=(item,))
        out.append({"dropped": item, "cadence": c["cadence"], "h": q4(c["half_width_pp"]) if "half_width_pp" in c else None, "reasons": c["reasons"]})
    return out


CONTROLS = (
    ("RETAIN_ORIGINALS", "KEEP", "every valuation, report and statement kept with its hash; superseded figures stay readable"),
    ("AS_KNOWN_QUERY", "KEEP", "rebuild what the trustees were shown on a date; the rebase on 14 Sep makes it necessary"),
    ("AUTHORITY_BY_ROLE", "KEEP", "the secretary prepares, a trustee approves; the Scheme Actuary signs liability figures"),
    ("NO_SELF_APPROVAL", "KEEP", "four people are enough for separation; the administrator never approves a figure it produced"),
    ("FRESHNESS_FROM_SOURCE_DATE", "KEEP", "statements dated by as-at, not by receipt"),
    ("RETENTION", "KEEP", "same retention classes as Chapter 25"),
    ("REVISION_LEDGER", "SIMPLIFY", "a short register; the scheme expects one or two entries a year"),
    ("CHANGE_CONTROL", "SIMPLIFY", "a versioned workbook and a change note signed by a trustee; no registry"),
    ("FREEZE_WINDOW", "SIMPLIFY", "no change to the method between paper cut-off and the trustee meeting"),
    ("ESCALATION_LADDER", "SIMPLIFY", "administrator to chair within one business day"),
    ("AUDIT_LOG", "SIMPLIFY", "an append-only publication log with a hash per entry"),
    ("OVERRIDES", "SIMPLIFY", "an override is a minuted trustee decision with an expiry"),
    ("FEED_MONITOR", "REPLACE", "no daily feed: replaced by the statement receipt check (as-at date, receipt date, overdue flag)"),
    ("DRIFT_SCORING", "REPLACE", "no daily truth to score against: replaced by the statement-to-estimate reconciliation each quarter"),
    ("CIRCUIT_BREAKERS", "REPLACE", "nothing automatic to break: replaced by PUB-RULES-1.0, which lowers cadence or withholds"),
    ("KILL_SWITCH", "NOT_APPLICABLE", "no automated publication to halt; the chair can withdraw a figure"),
    ("PROMPT_AND_RUBRIC_REGISTRY", "NOT_APPLICABLE", "no assistant drafts commentary for this scheme"),
)


def controls_profile() -> dict:
    counts = {}
    for _, d, _ in CONTROLS:
        counts[d] = counts.get(d, 0) + 1
    return {"controls": [{"control": c, "treatment": d, "reason": r} for c, d, r in CONTROLS], "counts": counts}


def northbridge(ctx: dict, t: str = "2026-10-15") -> dict:
    nb = ctx["northbridge"]
    pr = [p for p in nb["unit_prices"] if p["published"][:10] <= t]
    last = max(pr, key=lambda p: p["price_date"])
    value = q2(D(nb["units_in_default_fund"]) * D(last["price"]))
    return {"funding_request": {"decision": "WITHHOLD", "code": "DC_NOT_APPLICABLE"},
            "pot_value": {"decision": "PUBLISH", "value": value, "price_date": last["price_date"], "published": last["published"],
                          "label": f"Default fund value {value} at unit price dated {last['price_date']}"}}


def scaled_half_width(ctx: dict, t: str, factor: int) -> D:
    """Half-width if the membership were factor times larger with the same total liability (each member's reserve / factor)."""
    b = band(ctx, t)
    lv = dict(b["var_L"])
    lv["experience"] = lv["experience"] / factor
    rel = sqrt(sum(b["var_A"].values(), D(0)) / b["A"] ** 2 + sum(lv.values(), D(0)) / b["L"] ** 2)
    return D(ctx["policy"]["z"]) * b["ratio_pct"] / 100 * rel * 100


def h_components(ctx: dict, t: str, bugs: tuple = ()) -> dict:
    """Each component's contribution to the half-width, in percentage points, if it were the only source."""
    b = band(ctx, t, bugs)
    z, r = D(ctx["policy"]["z"]), b["ratio_pct"]
    out = {}
    for k, v in b["var_A"].items():
        out["A:" + k] = q4(z * r * sqrt(v) / b["A"])
    for k, v in b["var_L"].items():
        out["L:" + k] = q4(z * r * sqrt(v) / b["L"])
    return out


def variance_split(ctx: dict, t: str, bugs: tuple = ()) -> dict:
    """Share of the funding-level variance from assets, liabilities, and the largest components, on date t."""
    b = band(ctx, t, bugs)
    va = {k: v / b["A"] ** 2 for k, v in b["var_A"].items()}
    vl = {k: v / b["L"] ** 2 for k, v in b["var_L"].items()}
    tot = sum(va.values(), D(0)) + sum(vl.values(), D(0))
    return {"assets_pct": q4(sum(va.values(), D(0)) / tot * 100), "liabilities_pct": q4(sum(vl.values(), D(0)) / tot * 100),
            "components_pct": {**{"A:" + k: q4(v / tot * 100) for k, v in va.items()}, **{"L:" + k: q4(v / tot * 100) for k, v in vl.items()}}}


def daily_moves(ctx: dict, start: str = "2026-09-14") -> dict:
    """Size of day-to-day changes in the central estimate over the daily-range days, against the half-width."""
    days = [d for d in window_days(ctx) if d >= start]
    bs = [band(ctx, d) for d in days]
    ch = sorted(abs(bs[k]["ratio_pct"] - bs[k - 1]["ratio_pct"]) for k in range(1, len(bs)))
    n = len(ch)
    med = ch[n // 2] if n % 2 else (ch[n // 2 - 1] + ch[n // 2]) / 2
    return {"days": len(days), "changes": n, "median_abs_pp": q4(med), "max_abs_pp": q4(ch[-1]),
            "min_h": q4(min(b["half_width_pp"] for b in bs)), "max_h": q4(max(b["half_width_pp"] for b in bs))}


def faster_statement_h(ctx: dict, t: str, as_at: str) -> D:
    """Half-width on t if a statement dated as_at had been available (asset variance counted from as_at instead)."""
    b = band(ctx, t)
    n_now = D(b["assets"]["bdays_since"])
    n_new = D(len(bdays(ctx, as_at, t)))
    va = sum(b["var_A"].values(), D(0)) * n_new / n_now
    rel = sqrt(va / b["A"] ** 2 + sum(b["var_L"].values(), D(0)) / b["L"] ** 2)
    return D(ctx["policy"]["z"]) * b["ratio_pct"] / 100 * rel * 100


# ------------------------------------------------------------------ acceptance challenge
PRIORITY = ("DC_NOT_APPLICABLE", "BACKDATED_KNOWLEDGE", "SUPERSEDED_BASE", "BASIS_CONFLATION", "MIN_INFO_MISSING", "UNPRICED_EVENT",
            "DAILY_NOT_SUPPORTED", "NOT_A_PUBLICATION_DATE", "EXTREME_STATISTIC", "BAND_TOO_NARROW", "UNSUPPORTED_PRECISION", "BAND_MISSING",
            "PERIOD_LABEL_MISSING", "SMALL_CELL", "DOMINANCE", "DIFFERENCING")
PLACES = {D("0.01"): 2, D("0.1"): 1, D("1"): 0}


def _result(cand: dict, codes: list[str], supported=None) -> dict:
    codes = sorted(set(codes), key=PRIORITY.index)
    hard = [c for c in codes if c not in REVISABLE]
    decision = "WITHHOLD" if hard else ("REVISE" if codes else "PUBLISH")
    return {"id": cand["id"], "decision": decision, "codes": codes, "primary": codes[0] if codes else None, "supported": supported}


def decide(ctx: dict, cand: dict, bugs: tuple = ()) -> dict:
    if cand["plan"] == "NB_DC":
        if cand["measure"] != "DC_POT_VALUE":
            return _result(cand, ["DC_NOT_APPLICABLE"])
        nb = northbridge(ctx, cand["date"])["pot_value"]
        codes = [] if cand.get("price_date") == nb["price_date"] else ["PERIOD_LABEL_MISSING"]
        return _result(cand, codes, nb["label"])
    if cand["measure"] == "EXTREME":
        return _result(cand, ["EXTREME_STATISTIC"] if extreme_statistic(ctx, cand["stat"])["decision"] == "WITHHOLD" else [])
    if cand["measure"] == "TABLE":
        p = protect(ctx, tables(ctx)[cand["table"]], bugs)
        codes = [p["suppressed"][l] for l, v in cand["published"].items() if v is not None and l in p["suppressed"]]
        return _result(cand, codes, p["published"])
    t = cand["date"]
    base, stmt = ctx["_base"][cand["base"]], next(s for s in ctx["statements"] if s["statement_id"] == cand["statement"])
    if base["received"] > t or stmt["received"] > t:
        return _result(cand, ["BACKDATED_KNOWLEDGE"])
    if cand["cadence_claimed"] != "STATEMENT" and (base["id"] != known_base(ctx, t)["id"] or stmt["statement_id"] != known_statement(ctx, t)["statement_id"]):
        return _result(cand, ["SUPERSEDED_BASE"])
    if cand["basis"] != "TECHNICAL_PROVISIONS":
        return _result(cand, ["BASIS_CONFLATION"])
    if cand["drop"]:
        c = cadence(ctx, t, bugs, tuple(cand["drop"]))
        if c["cadence"] == "WITHHELD":
            return _result(cand, ["MIN_INFO_MISSING"])
    if cand["cadence_claimed"] == "STATEMENT":
        b = band(ctx, cand["as_at"], bugs, base_id=base["id"], stmt_id=stmt["statement_id"])
        cad = "QUARTERLY_ONLY"
    else:
        lia_events = [e for e in ctx["events"] if stmt["as_at"] < e["date"] <= t and e["known"] <= t]
        if lia_events and not cand["events_applied"]:
            return _result(cand, ["UNPRICED_EVENT"])
        c = cadence(ctx, t, bugs, tuple(cand["drop"]))
        cad, b = c["cadence"], c["band"]
        if cand["cadence_claimed"] == "DAILY" and not cad.startswith("DAILY"):
            return _result(cand, ["DAILY_NOT_SUPPORTED"])
        if cand["cadence_claimed"] == "MONTH_END" and not (cad == "MONTHLY_RANGE" and month_end_bday(ctx, t)) and not cad.startswith("DAILY"):
            return _result(cand, ["NOT_A_PUBLICATION_DATE"])
    sup = display(ctx, b, cad)
    sh, codes = cand["shown"], []
    if not cand["labels"]:
        codes.append("PERIOD_LABEL_MISSING")
    if sh["decimals"] > PLACES[STEP[cad]]:
        codes.append("UNSUPPORTED_PRECISION")
    if sh["lo"] is None or sh["hi"] is None:
        codes.append("BAND_MISSING")
    else:
        tol = D("0.005")
        if D(sh["lo"]) > b["lo_pct"] + tol or D(sh["hi"]) < b["hi_pct"] - tol:
            codes.append("BAND_TOO_NARROW")
    return _result(cand, codes, {"lo": sup.get("lo"), "hi": sup.get("hi"), "cadence": cad, "date": cand.get("as_at") or t,
                                 "label": f"WBS technical provisions funding level {sup.get('lo')}% to {sup.get('hi')}%: assets rolled forward from statement {stmt['as_at']}, liabilities rolled forward from {base['effective']} ({base['id']})"})


def acceptance_challenge(ctx: dict, bugs: tuple = ()) -> dict:
    rows = []
    for c in ctx["candidates"]:
        r = decide(ctx, c, bugs)
        r["expected"], r["expected_code"] = c["expected"], c["expected_code"]
        r["match"] = r["decision"] == c["expected"] and r["primary"] == c["expected_code"]
        rows.append(r)
    counts = {}
    for r in rows:
        counts[r["decision"]] = counts.get(r["decision"], 0) + 1
    naive_false_accepts = [r["id"] for r in rows if r["expected"] != "PUBLISH"]
    return {"rows": rows, "counts": counts, "mismatches": [r["id"] for r in rows if not r["match"]],
            "naive": {"published": len(rows), "false_accepts": len(naive_false_accepts), "ids": naive_false_accepts}}


def bug_effects(ctx: dict) -> dict:
    out = {}
    for bug in ("a", "b", "c"):
        ac = acceptance_challenge(ctx, (bug,))
        out[bug] = {"mismatches": ac["mismatches"], "decisions": {r["id"]: r["decision"] for r in ac["rows"] if not r["match"]}}
    out["a"]["timeline"] = timeline_summary(ctx, ("a",))["counts"]
    out["a"]["backtest_z"] = backtest_liabilities(ctx)["event_adjusted_market_only"]["z"]
    out["b"]["h_2026_09_25"] = [q4(cadence(ctx, "2026-09-25")["half_width_pp"]), q4(cadence(ctx, "2026-09-25", ("b",))["half_width_pp"])]
    out["c"]["recovered"] = protect(ctx, tables(ctx)["T-STATUS"], ("c",))["recovered"]
    return out


# ------------------------------------------------------------------ summary
def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    ts = timeline_summary(ctx)
    ac = acceptance_challenge(ctx)
    return {"fixture": ctx["fixture_id"], "tp": {b: str(tp_uninsured(ctx, b) + tp_insured(ctx, b)) for b in ("V0", "R1")},
            "timeline": {"counts": ts["counts"], "changes": ts["changes"], "max_h": str(ts["max_h"]), "min_h": str(ts["min_h"])},
            "projected_stop": projected_stop(ctx), "backtest_liabilities": backtest_liabilities(ctx), "backtest_assets": [{k: v for k, v in x.items() if k != "funds"} for x in backtest_assets(ctx)],
            "rebase": rebase_check(ctx), "one_cheque": one_cheque(ctx),
            "tables": {k: protect(ctx, t) for k, t in tables(ctx).items()}, "controls": controls_profile()["counts"],
            "acceptance": {"counts": ac["counts"], "mismatches": ac["mismatches"], "naive_false_accepts": ac["naive"]["false_accepts"]},
            "publications": len(publications(ctx))}


def fingerprint(ctx: dict | None = None) -> str:
    return sha(json.dumps(summary(ctx), sort_keys=True, default=str))[:16]


def main(argv=None) -> int:
    ctx = load()
    print(json.dumps(summary(ctx), indent=1, default=str))
    print("fingerprint", fingerprint(ctx))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
