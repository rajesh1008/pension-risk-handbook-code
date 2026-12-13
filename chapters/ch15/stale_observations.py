"""Chapter 15 lab - Stale observations: the freshness timeline.

The engine keeps three dates for every input (measurement, receipt, publication), classifies each feed's age
against a freshness SLA (FRESH, AGING, STALE, EXPIRED), builds the composite dashboard badge ("a ratio is only as
fresh as its stalest material input"), rolls a lagged private-markets NAV forward for cash flows and for a
public-market proxy with an explicit band, rolls the obligation forward between actuarial figures as a labelled
ESTIMATE, measures the proxy's errors against later certified figures and against full revaluation, and refuses
to publish a headline that silently mixes dates or presents an estimate as an actuarial valuation.

All inputs are SYNTHETIC (fixture CH15-1.0.0). Python 3.13 standard library only.
"""
from __future__ import annotations

import hashlib
import json
import math
import statistics
import sys
import warnings
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_HALF_UP, getcontext
from pathlib import Path

getcontext().prec = 50
HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture_ch15.json"
CODE = HERE.parent
FRESHNESS = ("FRESH", "AGING", "STALE", "EXPIRED")
VALUE_STATUSES = ("OBSERVED", "ESTIMATED", "UNAVAILABLE")
ZERO, ONE, HUNDRED = D(0), D(1), D(100)
Q2 = D("0.01")


class StaleObservationError(Exception):
    """Base class for refusals raised by the Chapter 15 lab."""


class MixedDateHeadlineError(StaleObservationError):
    """Inputs measured on different dates were combined into one 'as at' figure without a freshness badge."""


class StalePublicationError(StaleObservationError):
    """A figure resting on a stale, expired, estimated or unavailable material input lacks its banner or band."""


class KnowledgeDateError(StaleObservationError):
    """A value was shown on a dashboard published before the value was received."""


class InapplicableMeasureError(StaleObservationError):
    """A DB funding measure was requested for a DC arrangement."""


class CurrencyMismatchError(StaleObservationError):
    """Amounts in different currencies were added without translation."""


class StaleDataWarning(UserWarning):
    """Emitted (optionally) when a material input is STALE or EXPIRED."""


# ------------------------------------------------------------------ basics
def dec(x) -> D:
    return x if isinstance(x, D) else D(str(x))


def q2(x: D) -> D:
    return dec(x).quantize(Q2, rounding=ROUND_HALF_UP)


def money(x) -> str:
    return f"{q2(x):,.2f}"


def pct(x, n=2) -> str:
    return f"{dec(x).quantize(D(1).scaleb(-n), rounding=ROUND_HALF_UP)}%"


def d(s) -> date:
    return s if isinstance(s, date) else date.fromisoformat(s)


def load(path: Path | None = None) -> dict:
    with open(path or FIXTURE, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------ calendars and ages
def is_business_day(x: date, ctx: dict, cal: str) -> bool:
    return x.weekday() < 5 and x.isoformat() not in ctx["calendars"][cal]["holidays"]


def business_days_between(start, end, ctx: dict, cal: str) -> int:
    """Business days in the half-open interval (start, end] on calendar cal (negative if end < start)."""
    s, e = d(start), d(end)
    if e < s:
        return -business_days_between(e, s, ctx, cal)
    n, x = 0, s
    while x < e:
        x += timedelta(days=1)
        if is_business_day(x, ctx, cal):
            n += 1
    return n


def add_business_days(start, n: int, ctx: dict, cal: str) -> date:
    x, k = d(start), 0
    while k < n:
        x += timedelta(days=1)
        if is_business_day(x, ctx, cal):
            k += 1
    return x


def latest_business_day(on_or_before, ctx: dict, cal: str) -> date:
    x = d(on_or_before)
    while not is_business_day(x, ctx, cal):
        x -= timedelta(days=1)
    return x


def classify(age: int, sla: dict) -> str:
    if age <= sla["fresh"]:
        return "FRESH"
    if age <= sla["aging"]:
        return "AGING"
    if age <= sla["stale"]:
        return "STALE"
    return "EXPIRED"


def feed_age(ctx: dict, feed: dict, as_at) -> dict:
    sla = ctx["sla_classes"][feed["sla"]]
    cal = feed.get("calendar", "UK")
    cd = (d(as_at) - d(feed["measured"])).days
    bd = business_days_between(feed["measured"], as_at, ctx, cal)
    units = bd if sla["unit"] == "BUSINESS_DAYS" else cd
    return {"calendar_days": cd, "business_days": bd, "age": units, "unit": sla["unit"], "freshness": classify(units, sla)}


def ledger_row(ctx: dict, feed: dict, as_at, publication, weight: D, side: str) -> dict:
    a = feed_age(ctx, feed, as_at)
    mat = dec(ctx["policy"]["materiality"])
    if d(feed["received"]) > d(publication):
        raise KnowledgeDateError(f"{feed['id']} received {feed['received']} after publication {publication}")
    return {"id": feed["id"], "label": feed["label"], "side": side, "kind": feed.get("kind", "OBSERVATION"),
            "status": feed["status"], "measured": feed["measured"], "received": feed["received"],
            "publication": d(publication).isoformat(),
            "receipt_lag_days": (d(feed["received"]) - d(feed["measured"])).days,
            "sla": feed["sla"], **a, "weight": weight, "material": weight >= mat,
            "value": dec(feed["value"]) if "value" in feed else None}


def plan_a_ledger(ctx: dict, as_at=None, publication=None) -> list[dict]:
    pa = ctx["plan_a"]
    as_at = as_at or pa["dashboard"]["as_at"]
    publication = publication or pa["dashboard"]["publication"]
    total = sum(dec(f["value"]) for f in pa["assets"])
    rows = [ledger_row(ctx, f, as_at, publication, dec(f["value"]) / total, "ASSETS") for f in pa["assets"]]
    rows += [ledger_row(ctx, f, as_at, publication, dec(f["weight"]), "OBLIGATION") for f in pa["liability_inputs"]]
    curve = next(f for f in pa["liability_inputs"] if f["id"] == "L-CURVE")
    months = (d(as_at).year - d(op(ctx)["anchor_date"]).year) * 12 + d(as_at).month - d(op(ctx)["anchor_date"]).month
    if 1 <= months <= 12 and d(as_at).isoformat() == op(ctx)["month_ends"][months - 1]:
        proxy = {"id": "L-PROXY", "label": "Technical provisions roll-forward estimate", "sla": curve["sla"], "calendar": "UK",
                 "measured": curve["measured"], "received": curve["received"], "status": "ESTIMATED",
                 "value": str(obligation_proxy(ctx, months)["value"])}
        rows.append(ledger_row(ctx, proxy, as_at, publication, ONE, "OBLIGATION"))
    return rows


# ------------------------------------------------------------------ composite badge and headline
def worst(statuses) -> str:
    return max(statuses, key=FRESHNESS.index) if statuses else "FRESH"


def composite_badge(rows: list[dict], estimated_obligation: bool = True, emit: bool = False) -> dict:
    """A ratio is only as fresh as its stalest material input.

    Observations (not assumption vintages) that are material set the composite status (worst status) and the
    oldest material measurement date; every ESTIMATED or UNAVAILABLE material input is listed on the badge."""
    obs = [r for r in rows if r["material"] and r["kind"] != "ASSUMPTION"]
    status = worst([r["freshness"] for r in obs])
    oldest = min(obs, key=lambda r: (r["measured"], -FRESHNESS.index(r["freshness"])))
    worst_rows = [r for r in obs if r["freshness"] == status]
    stalest = min(worst_rows, key=lambda r: r["measured"])
    freshest = max(r["measured"] for r in rows if r["kind"] != "ASSUMPTION")
    estimated = [r["id"] for r in obs if r["status"] == "ESTIMATED"]
    unavailable = [r["id"] for r in obs if r["status"] == "UNAVAILABLE"]
    vintages = [(r["id"], r["measured"], r["freshness"]) for r in rows if r["kind"] == "ASSUMPTION"]
    span = (d(freshest) - d(oldest["measured"])).days
    if emit and status in ("STALE", "EXPIRED"):
        warnings.warn(f"material input {stalest['id']} is {status} ({stalest['age']} {stalest['unit'].lower()})", StaleDataWarning, stacklevel=2)
    banner = (f"Markets to {fmt_date(freshest)}. Stalest material input: {stalest['label']} measured {fmt_date(stalest['measured'])} "
              f"({stalest['freshness']}, {stalest['calendar_days']} days, {pct(stalest['weight'] * HUNDRED)} of its side). "
              f"Oldest material input: {oldest['label']} measured {fmt_date(oldest['measured'])}.")
    if estimated_obligation:
        banner += " Obligation ESTIMATED (roll-forward), not an actuarial valuation."
    return {"status": status, "stalest_id": stalest["id"], "stalest_date": stalest["measured"],
            "oldest_id": oldest["id"], "oldest_date": oldest["measured"], "freshest_date": freshest,
            "span_days": span, "estimated": estimated, "unavailable": unavailable, "vintages": vintages,
            "material_ids": [r["id"] for r in obs], "banner": banner}


def fmt_date(x) -> str:
    x = d(x)
    return f"{x.day} {x.strftime('%B %Y')}"


def headline(value: D, rows: list[dict], label: str, badge: dict | None = None) -> dict:
    """Return a headline figure. Mixed-date inputs cannot be combined silently: without a badge the call raises."""
    dates = {r["measured"] for r in rows if r["material"] and r["kind"] != "ASSUMPTION"}
    if len(dates) > 1 and badge is None:
        raise MixedDateHeadlineError(f"{label}: {len(dates)} material measurement dates ({min(dates)} to {max(dates)}) and no freshness badge")
    if badge is not None and badge["stalest_date"] not in badge["banner"] and fmt_date(badge["stalest_date"]) not in badge["banner"]:
        raise MixedDateHeadlineError("badge does not surface the stalest material date")
    as_at = max(dates)
    text = f"{label}: {value} as at {fmt_date(as_at)}"
    if badge is not None and len(dates) > 1:
        text += f" [composite {badge['status']}; stalest material input {fmt_date(badge['stalest_date'])}; oldest {fmt_date(badge['oldest_date'])}]"
    return {"value": value, "label": label, "text": text, "dates": sorted(dates), "badge": badge}


# ------------------------------------------------------------------ private markets: lag, roll-forward, proxy
def pm(ctx):
    return ctx["plan_a"]["private_markets"]


def nav_known(ctx: dict, as_at, known_at) -> dict | None:
    """Bitemporal lookup: the latest NAV measured on or before as_at AND received on or before known_at."""
    c = [n for n in pm(ctx)["nav_history"] if d(n["nav_date"]) <= d(as_at) and d(n["received"]) <= d(known_at)]
    return max(c, key=lambda n: n["nav_date"]) if c else None


def rolled_nav(ctx: dict, as_at=None, known_at=None) -> dict:
    as_at = as_at or ctx["plan_a"]["dashboard"]["as_at"]
    known_at = known_at or ctx["plan_a"]["dashboard"]["publication"]
    n = nav_known(ctx, as_at, known_at)
    flows = [f for f in pm(ctx)["cash_flows"] if d(n["nav_date"]) < d(f["date"]) <= d(as_at) and d(f["date"]) <= d(known_at)]
    adj = sum((dec(f["amount"]) if f["kind"] == "CAPITAL_CALL" else -dec(f["amount"])) for f in flows)
    return {"nav_date": n["nav_date"], "nav": dec(n["nav"]), "received": n["received"], "flows": flows, "flow_adjustment": adj,
            "rolled": dec(n["nav"]) + adj, "lag_days": (d(as_at) - d(n["nav_date"])).days}


def proxy_nav(ctx: dict, index_return=None, beta=None, sigma=None, z=None) -> dict:
    p = pm(ctx)["proxy"]
    r = rolled_nav(ctx)
    ir = dec(p["index_return_q1_2026"] if index_return is None else index_return)
    b = dec(p["beta"] if beta is None else beta)
    s = dec(p["idiosyncratic_sigma_quarter"] if sigma is None else sigma)
    zz = dec(p["z"] if z is None else z)
    adj = r["rolled"] * b * ir
    central = r["rolled"] + adj
    half = zz * s * r["rolled"]
    final = final_nav(ctx)
    return {"rolled": r["rolled"], "beta": b, "index_return": ir, "adjustment": adj, "central": central,
            "half_width": half, "low": central - half, "high": central + half,
            "final": final, "error_proxy": central - final if final is not None else None,
            "error_rolled": r["rolled"] - final if final is not None else None,
            "error_forward_fill": r["nav"] - final if final is not None else None,
            "final_inside_band": (central - half) <= final <= (central + half) if final is not None else None}


def final_nav(ctx: dict, as_at=None) -> D | None:
    as_at = as_at or ctx["plan_a"]["dashboard"]["as_at"]
    for n in pm(ctx)["nav_history"]:
        if n["nav_date"] == as_at:
            return dec(n["nav"])
    return None


def plan_a_assets(ctx: dict, pm_value: D) -> D:
    return sum(dec(f["value"]) for f in ctx["plan_a"]["assets"] if f["id"] != "F-PM") + dec(pm_value)


# ------------------------------------------------------------------ obligation proxy (I4) and the freshness timeline
def op(ctx):
    return ctx["plan_a"]["obligation_proxy"]


def obligation_proxy(ctx: dict, month: int, variant: str = "convexity", n_bp=None, i_bp=None) -> dict:
    """Roll the 31 March 2025 anchor forward m months: straight-line expected movement + PV01/IE01 market terms (+ convexity)."""
    o = op(ctx)
    L0, Le = dec(o["anchor_value"]), dec(o["expected_closing"])
    n = dec(o["nominal_bp_cumulative"][month - 1] if n_bp is None else n_bp) if month or n_bp is not None else ZERO
    i = dec(o["inflation_bp_cumulative"][month - 1] if i_bp is None else i_bp) if month or i_bp is not None else ZERO
    expected = L0 + (Le - L0) * D(month) / D(12)
    linear = -dec(o["pv01"]) * n + dec(o["ie01"]) * i
    conv = dec(o["convexity_per_bp2"]) * n * n if variant == "convexity" else ZERO
    value = expected + linear + conv
    t = D(month) / D(12)
    half = dec(o["band_share_per_year"]) * value * t
    return {"month": month, "expected": expected, "linear": linear, "convexity": conv, "value": value,
            "half_width": half, "low": value - half, "high": value + half, "n_bp": n, "i_bp": i, "variant": variant}


def investigation_i4(ctx: dict) -> dict:
    cv = ctx["plan_a"]["certified_valuation"]
    cert = dec(cv["technical_provisions"])
    lin = obligation_proxy(ctx, 12, "linear")
    cvx = obligation_proxy(ctx, 12, "convexity")
    exp = dec(cv["experience_from_ch12"])
    err_c = cert - cvx["value"]
    return {"certified": cert, "proxy_linear": lin["value"], "proxy_convexity": cvx["value"],
            "error_linear": cert - lin["value"], "error_convexity": err_c,
            "experience": exp, "nonlinearity_residual": err_c - exp,
            "band_low": cvx["low"], "band_high": cvx["high"], "half_width": cvx["half_width"],
            "inside_band": cvx["low"] <= cert <= cvx["high"],
            "error_share": err_c / cert * HUNDRED}


def publication_date(ctx: dict, as_at) -> date:
    return add_business_days(latest_business_day(as_at, ctx, "UK") if not is_business_day(d(as_at), ctx, "UK") else as_at,
                             ctx["policy"]["publication_lag_business_days"], ctx, "UK")


def timeline(ctx: dict, known_at=None, real_time: bool = True) -> list[dict]:
    """The freshness timeline. real_time=True shows each month as it could have been published (known_at = its own
    publication date); otherwise every point is shown as known at known_at. Observed, estimated and unavailable
    values are kept in separate fields; an actuarial value never replaces an estimate."""
    pa = ctx["plan_a"]
    o = op(ctx)
    anchor_rx = d(next(f for f in pa["liability_inputs"] if f["id"] == "L-ANCHOR")["received"])
    cv = pa["certified_valuation"]
    sla = ctx["sla_classes"]["QUARTERLY_NAV"]
    pts = []
    dates = [o["anchor_date"]] + o["month_ends"]
    for m, as_at in enumerate(dates):
        pub = publication_date(ctx, as_at)
        k = pub if real_time else d(known_at)
        if k < pub:
            continue
        assets = dec(pa["asset_month_ends"][as_at])
        nav = nav_known(ctx, as_at, k)
        pm_age = (d(as_at) - d(nav["nav_date"])).days if nav else None
        pm_fresh = classify(pm_age, sla) if nav else "EXPIRED"
        pt = {"as_at": as_at, "publication": pub.isoformat(), "known_at": k.isoformat(),
              "assets": {"status": "OBSERVED", "value": assets, "pm_nav_date": nav["nav_date"] if nav else None,
                         "pm_age_days": pm_age, "pm_freshness": pm_fresh}}
        if m == 0:
            pt["actuarial"] = ({"status": "OBSERVED", "kind": "ACTUARIAL", "value": dec(o["anchor_value"]), "source": "31 March 2025 actuarial figure"}
                               if k >= anchor_rx else {"status": "UNAVAILABLE", "kind": "ACTUARIAL", "reason": f"anchor received {anchor_rx.isoformat()}"})
            pt["estimate"] = None
        else:
            if k >= anchor_rx:
                pr = obligation_proxy(ctx, m)
                pt["estimate"] = {"status": "ESTIMATED", "kind": "ROLL_FORWARD", "value": pr["value"], "low": pr["low"], "high": pr["high"],
                                  "anchor": o["anchor_date"], "method": "straight-line expected + PV01/IE01 + convexity"}
            else:
                pt["estimate"] = {"status": "UNAVAILABLE", "kind": "ROLL_FORWARD", "reason": f"anchor not received until {anchor_rx.isoformat()}"}
            pt["actuarial"] = None
            if as_at == cv["effective_date"]:
                pt["actuarial"] = ({"status": "OBSERVED", "kind": "ACTUARIAL", "value": dec(cv["technical_provisions"]), "signed": cv["signed"]}
                                   if k >= d(cv["received"]) else {"status": "UNAVAILABLE", "kind": "ACTUARIAL", "reason": f"valuation signed {cv['signed']}"})
        obl = pt["actuarial"] if (pt["actuarial"] and pt["actuarial"]["status"] == "OBSERVED") else pt["estimate"]
        if obl and obl["status"] != "UNAVAILABLE" and pm_fresh != "EXPIRED":
            r = assets / obl["value"] * HUNDRED
            pt["ratio"] = {"status": "ESTIMATED" if obl["status"] == "ESTIMATED" or pm_fresh != "FRESH" else "OBSERVED",
                           "value": r, "on": obl["kind"]}
            if obl["status"] == "ESTIMATED":
                pt["ratio"]["low"] = assets / obl["high"] * HUNDRED
                pt["ratio"]["high"] = assets / obl["low"] * HUNDRED
        else:
            pt["ratio"] = {"status": "UNAVAILABLE", "reason": "obligation unavailable" if not obl or obl["status"] == "UNAVAILABLE" else "private-markets NAV expired"}
        pts.append(pt)
    return pts


# ------------------------------------------------------------------ funding-ratio band and lagged-NAV distortion
def ratio_band(ctx: dict) -> dict:
    p = proxy_nav(ctx)
    lp = obligation_proxy(ctx, 12)
    a_c, a_lo, a_hi = plan_a_assets(ctx, p["central"]), plan_a_assets(ctx, p["low"]), plan_a_assets(ctx, p["high"])
    a_rep = plan_a_assets(ctx, p["rolled"])
    cert = dec(ctx["plan_a"]["certified_valuation"]["technical_provisions"])
    a_final = plan_a_assets(ctx, p["final"])
    return {"assets_reported": a_rep, "assets_central": a_c, "assets_low": a_lo, "assets_high": a_hi,
            "obligation_central": lp["value"], "obligation_low": lp["low"], "obligation_high": lp["high"],
            "ratio_naive_headline": a_rep / lp["value"] * HUNDRED,
            "ratio_central": a_c / lp["value"] * HUNDRED,
            "ratio_low": a_lo / lp["high"] * HUNDRED, "ratio_high": a_hi / lp["low"] * HUNDRED,
            "ratio_ch11_pack": a_rep / cert * HUNDRED, "assets_final": a_final,
            "ratio_final": a_final / cert * HUNDRED,
            "final_inside": a_lo / lp["high"] * HUNDRED <= a_final / cert * HUNDRED <= a_hi / lp["low"] * HUNDRED}


def lag_distortion(ctx: dict, index_return=None, public_return=None) -> dict:
    """Apply a market move between the NAV date and the dashboard date: the reported figure keeps the stale NAV."""
    s = ctx["plan_a"]["stress"]
    ir = dec(s["index_return"] if index_return is None else index_return)
    pr = dec(s["public_sleeve_return"] if public_return is None else public_return)
    beta = dec(pm(ctx)["proxy"]["beta"])
    pm_rep = rolled_nav(ctx)["rolled"]
    public = plan_a_assets(ctx, ZERO)
    public_after = public * (ONE + pr)
    pm_true = pm_rep * (ONE + beta * ir)
    L = dec(ctx["plan_a"]["certified_valuation"]["technical_provisions"])
    a_rep, a_true = public_after + pm_rep, public_after + pm_true
    band = ctx["policy"]["rebalancing_band"]
    w_rep, w_true = pm_rep / a_rep, pm_true / a_true
    lo, hi = dec(band["low"]), dec(band["high"])
    return {"index_return": ir, "public_return": pr, "pm_reported": pm_rep, "pm_true": pm_true,
            "assets_reported": a_rep, "assets_true": a_true, "ratio_reported": a_rep / L * HUNDRED,
            "ratio_true": a_true / L * HUNDRED, "distortion_pp": (a_rep - a_true) / L * HUNDRED,
            "deficit_reported": a_rep - L, "deficit_true": a_true - L,
            "weight_reported": w_rep * HUNDRED, "weight_true": w_true * HUNDRED,
            "trigger_reported": not (lo <= w_rep <= hi), "trigger_true": not (lo <= w_true <= hi)}


def volatility_smoothing(ctx: dict, forward_fill_only: bool = False) -> dict:
    """True monthly returns of a stylised sleeve versus the reported series (quarter-end NAV, one quarter late, forward-filled)."""
    v = ctx["volatility_illustration"]
    idx = [float(x) for x in v["index_monthly_returns"]]
    true = [float(v["beta"]) * r + float(v["alpha_monthly"]) for r in idx]
    public = [float(v["public_beta"]) * r + float(v["public_alpha_monthly"]) for r in idx]
    levels = [1.0]
    for r in true:
        levels.append(levels[-1] * (1 + r))
    rep_levels = []
    for m in range(1, len(true) + 1):
        if forward_fill_only:
            q = (m // 3) * 3          # last quarter-end NAV, no reporting delay
        else:
            q = max(0, ((m - 3) // 3) * 3)   # quarter-end NAV reported one quarter later
        rep_levels.append(levels[q])
    rep_levels = [levels[0]] + rep_levels
    reported = [rep_levels[i + 1] / rep_levels[i] - 1 for i in range(len(true))]
    ann = math.sqrt(12)
    s_true, s_rep = statistics.pstdev(true) * ann, statistics.pstdev(reported) * ann
    def mdd(lv):
        peak, worst_dd = lv[0], 0.0
        for x in lv:
            peak = max(peak, x)
            worst_dd = min(worst_dd, x / peak - 1)
        return worst_dd
    w = 0.1166
    port_true = [w * a + (1 - w) * b for a, b in zip(true, public)]
    port_rep = [w * a + (1 - w) * b for a, b in zip(reported, public)]
    te_true = statistics.pstdev([a - b for a, b in zip(true, idx)]) * ann
    te_rep = statistics.pstdev([a - b for a, b in zip(reported, idx)]) * ann
    return {"vol_true": s_true, "vol_reported": s_rep, "dampening": s_rep / s_true,
            "corr_true": statistics.correlation(true, idx), "corr_reported": statistics.correlation(reported, idx),
            "mdd_true": mdd(levels), "mdd_reported": mdd(rep_levels),
            "portfolio_vol_true": statistics.pstdev(port_true) * ann, "portfolio_vol_reported": statistics.pstdev(port_rep) * ann,
            "te_true": te_true, "te_reported": te_rep, "cum_true": levels[-1] - 1, "cum_reported": rep_levels[-1] - 1,
            "true": true, "reported": reported}


# ------------------------------------------------------------------ post-valuation daily proxy against full revaluation
def _ch14():
    if str(CODE) not in sys.path:
        sys.path.insert(0, str(CODE))
    from ch14_hedge_effectiveness import hedge_effectiveness as he
    return he


def sensitivities_31mar2026() -> dict:
    he = _ch14()
    c = he.load()
    s = he.liab_sens(c, "PLAN_A", "TECHNICAL_PROVISIONS")
    return {"value": s["value"], "pv01": s["pv01"], "ie01": s["ie01"], "gamma100": s["gamma100"]}


def proxy_vs_full(ctx: dict, shocks=None) -> list[dict]:
    he = _ch14()
    c = he.load()
    s = sensitivities_31mar2026()
    L0 = s["value"]
    tol = dec(ctx["policy"]["proxy_tolerance_share"]) * L0
    rows = []
    for bp in (shocks or ctx["plan_a"]["boundary_shocks_bp"]):
        b = dec(bp)
        exact = he.liability(c, "PLAN_A", "TECHNICAL_PROVISIONS", he.parallel(c, bp)) - L0
        lin = -s["pv01"] * b
        gam = lin + s["gamma100"] / 2 * (b / HUNDRED) ** 2
        rows.append({"bp": bp, "exact": exact, "linear": lin, "gamma": gam, "err_linear": lin - exact, "err_gamma": gam - exact,
                     "linear_ok": abs(lin - exact) <= tol, "gamma_ok": abs(gam - exact) <= tol, "tolerance": tol})
    return rows


def april_daily(ctx: dict) -> list[dict]:
    he = _ch14()
    c = he.load()
    s = sensitivities_31mar2026()
    L0 = s["value"]
    a = ctx["plan_a"]["april_2026_daily"]
    out = []
    for dt, bp in zip(a["dates"], a["nominal_bp_cumulative"]):
        b = dec(bp)
        sc = he.parallel(c, bp)
        exact = he.liability(c, "PLAN_A", "TECHNICAL_PROVISIONS", sc)
        gam = L0 - s["pv01"] * b + s["gamma100"] / 2 * (b / HUNDRED) ** 2
        out.append({"date": dt, "bp": bp, "proxy": gam, "full": exact, "error": gam - exact, "fund_nav": he.fund_nav(c, sc)})
    return out


# ------------------------------------------------------------------ decision gates
def publish_gate(badge: dict, banner: str | None = None, band: tuple | None = None, purpose: str = "DASHBOARD") -> dict:
    """Decide whether a funding ratio may be published, or whether a rebalancing trigger may fire automatically."""
    reasons = []
    if badge["unavailable"]:
        reasons.append("UNAVAILABLE_INPUT")
    if badge["status"] == "EXPIRED":
        reasons.append("EXPIRED_INPUT")
    needs_banner = badge["status"] != "FRESH" or bool(badge["estimated"])
    needs_band = badge["status"] in ("STALE", "EXPIRED") or bool(badge["estimated"])
    if purpose == "REBALANCING_TRIGGER":
        if reasons:
            return {"decision": "BLOCKED", "reasons": reasons}
        if badge["status"] in ("STALE", "EXPIRED") or badge["estimated"]:
            return {"decision": "HOLD_FOR_REVIEW", "reasons": ["STALE_OR_ESTIMATED_INPUT_IN_AUTOMATED_TRIGGER"]}
        return {"decision": "AUTOMATIC", "reasons": []}
    if needs_banner and not banner:
        reasons.append("MISSING_STALENESS_BANNER")
    if banner and badge["stalest_date"] not in banner and fmt_date(badge["stalest_date"]) not in banner:
        reasons.append("BANNER_HIDES_STALEST_DATE")
    if needs_band and not band:
        reasons.append("MISSING_UNCERTAINTY_BAND")
    if reasons:
        return {"decision": "BLOCKED", "reasons": reasons}
    return {"decision": "PUBLISH_WITH_BANNER" if needs_banner else "PUBLISH", "reasons": []}


def require_publishable(badge, banner=None, band=None):
    g = publish_gate(badge, banner, band)
    if g["decision"] == "BLOCKED":
        raise StalePublicationError(", ".join(g["reasons"]))
    return g


# ------------------------------------------------------------------ acceptance challenge
ACTUARIAL_WORDS = ("valuation", "actuarial", "certified")


def check_panel(p: dict, ctx: dict) -> list[str]:
    """Return the failure codes for a submitted dashboard panel (empty list = accepted)."""
    fails = []
    pub = d(p["publication"])
    rnd = dec(ctx["policy"]["estimate_display_rounding"])
    series_styles = {}
    for e in p["entries"]:
        st = e.get("status")
        if e.get("known_at") and d(e["known_at"]) > pub:
            fails.append("KNOWLEDGE_DATE_VIOLATION")
        if st is None:
            fails.append("UNLABELLED_ESTIMATE" if e.get("is_estimate_in_truth") else "UNLABELLED_VALUE")
            continue
        if st == "ESTIMATED":
            lab = e.get("label", "").lower()
            if "estimate" not in lab:
                fails.append("UNLABELLED_ESTIMATE")
            if any(w in lab for w in ACTUARIAL_WORDS) and "not an actuarial" not in lab:
                fails.append("ACTUARIAL_LABEL_ON_ESTIMATE")
            if not e.get("band"):
                fails.append("MISSING_BAND")
            if not e.get("anchor"):
                fails.append("MISSING_ANCHOR")
            if e.get("value") is not None and dec(e["value"]) % rnd != 0:
                fails.append("FALSE_PRECISION")
        if st == "UNAVAILABLE" and e.get("value") is not None:
            fails.append("UNAVAILABLE_SHOWN_AS_VALUE")
        if st == "OBSERVED" and e.get("measured") and d(e["measured"]) < d(e["as_at"]) and not e.get("carried_forward_flag"):
            fails.append("UNFLAGGED_CARRY_FORWARD")
        series_styles.setdefault((e.get("series"), e.get("style")), set()).add(st)
    for (_, _), sts in series_styles.items():
        if "ESTIMATED" in sts and "OBSERVED" in sts:
            fails.append("SERIES_MERGED")
    hist = p.get("previously_published_estimates", [])
    shown = {(e["as_at"], e.get("status")) for e in p["entries"]}
    for h in hist:
        if (h, "ESTIMATED") not in shown:
            fails.append("OVERWRITE_WITHOUT_RETENTION")
    h = p.get("headline")
    if h is not None:
        if h.get("span_days", 0) > 0 and not h.get("badge"):
            fails.append("MIXED_DATE_HEADLINE")
    return sorted(set(fails))


def naive_check(p: dict, known_values: list[D]) -> bool:
    """The check a busy reviewer runs: does every number on the panel agree (to 1,000) with a figure we have computed?"""
    for e in p["entries"]:
        if e.get("value") is None:
            continue
        if not any(abs(dec(e["value"]) - k) <= 1000 for k in known_values):
            return False
    return True


def panels(ctx: dict) -> dict:
    i4 = investigation_i4(ctx)
    est = i4["proxy_convexity"]
    est_disp = (est / 1000).quantize(ONE, rounding=ROUND_HALF_UP) * 1000
    half = (i4["half_width"] / 1000).quantize(ONE, rounding=ROUND_HALF_UP) * 1000
    cert = i4["certified"]
    cv = ctx["plan_a"]["certified_valuation"]
    badge = composite_badge(plan_a_ledger(ctx))
    good_est = {"as_at": "2026-03-31", "series": "estimate", "style": "dashed", "status": "ESTIMATED", "value": est_disp,
                "label": "Technical provisions - estimate (roll-forward), not an actuarial figure", "band": (est_disp - half, est_disp + half),
                "anchor": "2025-03-31", "known_at": "2026-04-02"}
    good_act = {"as_at": "2026-03-31", "series": "actuarial", "style": "solid", "status": "OBSERVED", "value": cert,
                "label": "Technical provisions - actuarial valuation (signed 30 September 2026)", "measured": "2026-03-31", "known_at": cv["received"]}
    hl = {"span_days": badge["span_days"], "badge": badge["banner"]}
    rt = {"publication": "2026-04-02", "headline": hl}
    rv = {"publication": "2026-10-01", "headline": hl, "previously_published_estimates": ["2026-03-31"]}
    mk = lambda base, **kw: {**base, **kw}  # noqa: E731
    P = {
        "P01": {**rt, "entries": [good_est], "expect": "ACCEPT", "desc": "real-time panel: rounded estimate with band, anchor and label"},
        "P02": {**rv, "entries": [mk(good_est, label="Technical provisions - superseded estimate (roll-forward), not an actuarial figure"), good_act],
                "expect": "ACCEPT", "desc": "revised panel: estimate retained beside the signed valuation, separate series"},
        "P03": {**rt, "entries": [mk(good_est, status=None, label="Technical provisions", is_estimate_in_truth=True)], "expect": "REFUSE", "desc": "status dropped"},
        "P04": {**rt, "entries": [mk(good_est, label="Technical provisions (actuarial valuation) estimate")], "expect": "REFUSE", "desc": "estimate wears an actuarial label"},
        "P05": {**rt, "entries": [mk(good_est, band=None)], "expect": "REFUSE", "desc": "no band"},
        "P06": {**rt, "entries": [mk(good_est, value=est)], "expect": "REFUSE", "desc": "estimate shown to the penny"},
        "P07": {**rv, "entries": [good_act], "expect": "REFUSE", "desc": "signed valuation overwrote the published estimate"},
        "P08": {**rt, "entries": [mk(good_act, known_at=cv["received"])], "expect": "REFUSE", "desc": "2 April panel shows a figure signed on 30 September"},
        "P09": {**rv, "entries": [mk(good_est, series="tp", style="solid"), mk(good_act, series="tp", style="solid")], "expect": "REFUSE", "desc": "one continuous line"},
        "P10": {"publication": "2026-04-02", "headline": {"span_days": badge["span_days"], "badge": None}, "entries": [good_est], "expect": "REFUSE",
                "desc": "headline stamped as at 31 March 2026 with no badge"},
        "P11": {"publication": "2026-05-05", "entries": [{"as_at": "2026-04-30", "series": "tp", "style": "solid", "status": "OBSERVED",
                                                         "value": dec(ctx["mldb"]["technical_provisions"]), "measured": "2026-03-31", "label": "Technical provisions"}],
                "expect": "REFUSE", "desc": "MLDB: 31 March figure carried forward to 30 April unflagged"},
        "P12": {"publication": "2026-05-05", "entries": [{"as_at": "2026-04-30", "series": "tp", "style": "solid", "status": "UNAVAILABLE", "value": None,
                                                         "label": "Technical provisions - unavailable: dependant's data awaited"}],
                "expect": "ACCEPT", "desc": "MLDB: obligation shown as unavailable"},
    }
    return P


def acceptance_challenge(ctx: dict) -> dict:
    P = panels(ctx)
    i4 = investigation_i4(ctx)
    known = [i4["proxy_convexity"], i4["certified"], dec(ctx["mldb"]["technical_provisions"])]
    rows = {}
    for k, p in P.items():
        f = check_panel(p, ctx)
        verdict = "ACCEPT" if not f else "REFUSE"
        rows[k] = {"verdict": verdict, "failures": f, "expect": p["expect"], "naive": naive_check(p, known), "desc": p["desc"]}
    # mixed-date proof: the headline API refuses without a badge
    rows_l = plan_a_ledger(ctx)
    try:
        headline(D("96.77"), rows_l, "Funding level")
        mixed_refused = False
    except MixedDateHeadlineError:
        mixed_refused = True
    return {"rows": rows, "passed": sum(r["verdict"] == r["expect"] for r in rows.values()), "total": len(rows),
            "refused": sum(r["verdict"] == "REFUSE" for r in rows.values()),
            "naive_passes": sum(r["naive"] for r in rows.values()), "mixed_date_refused": mixed_refused}


# ------------------------------------------------------------------ planted bugs
def bug_a_freshest_stamp(ctx: dict) -> dict:
    """BUG (a): the composite is stamped with the freshest feed's date, hiding the 31 December 2025 NAV."""
    rows = plan_a_ledger(ctx)
    freshest = max(r["measured"] for r in rows)
    label = f"as at {fmt_date(freshest)}"
    badge = composite_badge(rows)
    hidden = [r for r in rows if r["material"] and r["measured"] < freshest and r["kind"] != "ASSUMPTION"]
    return {"label": label, "correct_status": badge["status"], "stalest_hidden": badge["stalest_date"] not in label and fmt_date(badge["stalest_date"]) not in label,
            "hidden": [(r["id"], r["measured"], r["calendar_days"]) for r in hidden],
            "hidden_pm_value": next(r["value"] for r in rows if r["id"] == "F-PM"),
            "hidden_pm_share": next(r["weight"] for r in rows if r["id"] == "F-PM") * HUNDRED}


def bug_b_forward_fill(ctx: dict) -> dict:
    """BUG (b): the stale NAV is forward-filled - no cash-flow roll-forward, no flag, volatility taken at face value."""
    r = rolled_nav(ctx)
    ff = r["nav"]
    cert = dec(ctx["plan_a"]["certified_valuation"]["technical_provisions"])
    vs = volatility_smoothing(ctx)
    return {"pm_bug": ff, "pm_rolled": r["rolled"], "pm_final": final_nav(ctx), "assets_bug": plan_a_assets(ctx, ff),
            "delta_vs_rolled": ff - r["rolled"], "delta_vs_final": ff - final_nav(ctx),
            "ratio_bug": plan_a_assets(ctx, ff) / cert * HUNDRED, "flag_raised": False,
            "vol_claimed": vs["vol_reported"], "vol_true": vs["vol_true"], "corr_claimed": vs["corr_reported"], "corr_true": vs["corr_true"],
            "mdd_claimed": vs["mdd_reported"], "mdd_true": vs["mdd_true"]}


def bug_c_date_skew(ctx: dict) -> dict:
    """BUG (c): 31 March 2026 assets set against an obligation re-rated on the 31 December 2025 curve: a phantom deficit."""
    o = op(ctx)
    k_dec = o["month_ends"].index("2025-12-31")
    n_dec, i_dec = o["nominal_bp_cumulative"][k_dec], o["inflation_bp_cumulative"][k_dec]
    good = obligation_proxy(ctx, 12)
    bad = obligation_proxy(ctx, 12, n_bp=n_dec, i_bp=i_dec)
    a = plan_a_assets(ctx, rolled_nav(ctx)["rolled"])
    return {"obligation_good": good["value"], "obligation_bug": bad["value"], "phantom_deficit": bad["value"] - good["value"],
            "deficit_good": a - good["value"], "deficit_bug": a - bad["value"],
            "ratio_good": a / good["value"] * HUNDRED, "ratio_bug": a / bad["value"] * HUNDRED,
            "curve_dates": ("2026-03-31", "2025-12-31"), "skew_days": (d("2026-03-31") - d("2025-12-31")).days}


# ------------------------------------------------------------------ institutions
def mldb(ctx: dict) -> dict:
    m = ctx["mldb"]
    out = []
    for db in m["dashboards"]:
        as_at, known = d(db["as_at"]), d(db["known_at"])
        events = [e for e in m["events"] if d(e["event_date"]) <= as_at and d(e["received"]) <= known]
        a_age = (as_at - d(m["valuation_date"])).days
        a_fresh = classify(a_age, ctx["sla_classes"][m["assets_sla"]])
        if not events:
            obl = {"status": "OBSERVED" if as_at == d(m["valuation_date"]) else "ESTIMATED", "value": dec(m["technical_provisions"])}
        elif any(e.get("dependant_data") == "UNAVAILABLE" for e in events):
            obl = {"status": "UNAVAILABLE", "value": None, "reason": "; ".join(e["note"] for e in events)}
        else:
            obl = {"status": "ESTIMATED", "value": dec(m["tp_without_M2004"])}
        naive = dec(m["assets"]) / dec(m["tp_without_M2004"]) * HUNDRED if events else None
        ratio = (dec(m["assets"]) / obl["value"] * HUNDRED) if obl["value"] is not None else None
        out.append({"as_at": db["as_at"], "known_at": db["known_at"], "events_known": [e["member"] for e in events],
                    "assets": dec(m["assets"]), "assets_measured": m["valuation_date"], "assets_age": a_age, "assets_freshness": a_fresh,
                    "obligation": obl, "ratio": ratio, "naive_ratio": naive,
                    "publish": "WITHHOLD_RATIO" if obl["status"] == "UNAVAILABLE" else "PUBLISH"})
    return {"dashboards": out, "reserve_of_M2004": dec(m["technical_provisions"]) - dec(m["tp_without_M2004"])}


def aurelia(ctx: dict, as_at=None) -> dict:
    a = ctx["aurelia"]
    as_at = d(as_at or a["dashboard"]["as_at"])
    plans = {}
    for k, p in a["plans"].items():
        m = latest_business_day(as_at, ctx, p["calendar"])
        plans[k] = {"currency": p["currency"], "measured": m.isoformat(), "assets": dec(p["assets"][m.isoformat()]),
                    "obligation": dec(p["obligation_estimate"][m.isoformat()]),
                    "age_bd": business_days_between(m, as_at, ctx, p["calendar"]), "age_cd": (as_at - m).days}
    ace = plans["ACE"]
    fx_date = ace["measured"]
    fx = dec(a["fx_eur_per_gbp"][fx_date]["rate"])
    fx_naive = dec(a["fx_eur_per_gbp"][as_at.isoformat()]["rate"]) if as_at.isoformat() in a["fx_eur_per_gbp"] else fx
    auk = plans["AUK"]
    A = auk["assets"] + ace["assets"] / fx
    L = auk["obligation"] + ace["obligation"] / fx
    An = auk["assets"] + ace["assets"] / fx_naive
    Ln = auk["obligation"] + ace["obligation"] / fx_naive
    dates = sorted({auk["measured"], ace["measured"]})
    return {"as_at": as_at.isoformat(), "plans": plans, "fx_date": fx_date, "fx": fx, "fx_naive": fx_naive,
            "group_assets": A, "group_obligation": L, "group_ratio": A / L * HUNDRED, "group_surplus": A - L,
            "naive_ratio": An / Ln * HUNDRED, "naive_surplus": An - Ln, "fx_effect_surplus": (An - Ln) - (A - L),
            "dates": dates, "date_skew": len(dates) > 1,
            "label": (f"Group as at {fmt_date(as_at)}: AUK measured {fmt_date(auk['measured'])}, ACE measured {fmt_date(ace['measured'])} "
                      f"translated at the {fmt_date(fx_date)} rate {fx}")}


def add_amounts(x: tuple, y: tuple) -> tuple:
    if x[1] != y[1]:
        raise CurrencyMismatchError(f"{x[1]} + {y[1]}: translate first")
    return (x[0] + y[0], x[1])


def northbridge(ctx: dict) -> dict:
    n = ctx["northbridge"]
    f = n["fund"]
    sw = n["switch"]
    as_at = d(sw["date"])
    v_age = (as_at - d(f["last_property_valuation"])).days
    v_fresh = classify(v_age, ctx["sla_classes"][f["valuation_sla"]])
    stale = dec(f["price_31mar_published"])
    adj = dec(f["beta"]) * dec(f["proxy_index_march"])
    fair = (stale * (ONE + adj)).quantize(D("0.0001"), rounding=ROUND_HALF_UP)
    half = (dec(f["z"]) * dec(f["sigma_month"]) * stale).quantize(D("0.0001"), rounding=ROUND_HALF_UP)
    units = dec(sw["units_out"])
    paid, fair_paid = units * stale, units * fair
    remaining = dec(f["units_in_issue"]) - units
    transfer = paid - fair_paid
    return {"valuation_age": v_age, "valuation_freshness": v_fresh, "stale_price": stale, "fair_price": fair,
            "adjustment": adj, "band": (fair - half, fair + half), "half_width": half, "paid": paid, "fair_paid": fair_paid,
            "transfer_from_remaining": transfer, "per_remaining_unit": transfer / remaining,
            "significant_event": abs(adj) >= dec(f["significant_event_threshold"]),
            "decision": ("FAIR_VALUE_REVIEW_BEFORE_DEALING" if (v_fresh in ("STALE", "EXPIRED") or abs(adj) >= dec(f["significant_event_threshold"]))
                         else "DEAL"),
            "funding_ratio": "INAPPLICABLE_DC_PLAN"}


def funding_ratio(plan: str, ctx: dict):
    if plan == "NORTHBRIDGE":
        raise InapplicableMeasureError("Northbridge is a DC arrangement: no funding ratio; show unit-price freshness instead")
    if plan == "PLAN_A":
        return ratio_band(ctx)["ratio_central"]
    raise KeyError(plan)


# ------------------------------------------------------------------ summary
def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    rows = plan_a_ledger(ctx)
    b = composite_badge(rows)
    i4 = investigation_i4(ctx)
    rb = ratio_band(ctx)
    p = proxy_nav(ctx)
    ac = acceptance_challenge(ctx)
    return {"fixture": ctx["fixture_id"], "composite": b["status"], "stalest": b["stalest_id"], "oldest": b["oldest_id"],
            "pm_rolled": money(p["rolled"]), "pm_proxy": money(p["central"]), "pm_band": (money(p["low"]), money(p["high"])),
            "i4_error": money(i4["error_convexity"]), "ratio_central": pct(rb["ratio_central"]),
            "ratio_band": (pct(rb["ratio_low"]), pct(rb["ratio_high"])), "acceptance": f"{ac['passed']}/{ac['total']}",
            "naive_passes": ac["naive_passes"], "mixed_date_refused": ac["mixed_date_refused"]}


def stale_hash(ctx: dict | None = None) -> str:
    s = json.dumps(summary(ctx), sort_keys=True, default=str)
    return hashlib.sha256(s.encode()).hexdigest()[:16]


def main(argv=None) -> int:
    ctx = load()
    for r in plan_a_ledger(ctx):
        print(f"{r['id']:<9} {r['status']:<10} measured {r['measured']} received {r['received']} age {r['age']:>4} {r['unit'][:3]} {r['freshness']:<8} weight {pct(r['weight'] * HUNDRED)}")
    for k, v in summary(ctx).items():
        print(f"{k}: {v}")
    print("hash", stale_hash(ctx))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
