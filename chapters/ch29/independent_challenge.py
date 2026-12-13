"""Chapter 29 lab: independent challenge of a provisional estimate pending certified data (SYNTHETIC).

The reviewer's workpaper engine for Mercia Staff Plan A at 30 September 2026: input-status register, margin methods
(pass-through, fixed, floored), liability and asset sensitivities, the reviewer's alternative range (root-sum-square of
independent components with the corner sum kept as an outer bound), stresses and reverse stresses, conditional
recovery-plan contributions, an ordered and Shapley attribution of the contribution change, the challenge log with
verdict codes, the evidence that would change the recommendation, reviewer independence, a hash-chained workpaper,
completeness and sign-off rules, a naive arithmetic-only benchmark and three planted bugs.

Nothing here is legal, actuarial, audit or investment advice. Python 3.13 standard library only.
"""
from __future__ import annotations

import hashlib
import json
import sys
from decimal import Decimal as D, ROUND_HALF_UP, getcontext
from pathlib import Path

getcontext().prec = 40
HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture_ch29.json"
METHODS = ("M1", "M2", "M3")
COMPONENTS = ("DATA", "LONGEVITY", "RETURN_PREMIUM", "INFLATION", "ASSET_PRICING")
VERDICTS = ("SUPPORTED", "SUPPORTED_CONDITIONAL", "CONDITIONAL_ON_MISSING_INPUTS", "NOT_SUPPORTED", "PRECISION_UNSUPPORTED",
            "INDICATOR_OF_BIAS", "REFUSED_INAPPLICABLE_DC_PLAN", "REFUSED_MEASUREMENT_DATE_MISMATCH", "REFUSED_NOT_TRANSFERABLE",
            "OUT_OF_SCOPE_ADVICE")
BUGS = {"a": "HEDGE_ON_MARGIN: the hedge is credited against a change in the actuarial margin as if it were a gilt-yield move",
        "b": "MAX_NOT_RSS: the range takes only the largest single component on each side instead of combining them",
        "c": "DC_GIVEN_FIGURE: the Northbridge DC request is answered with a deficit-contribution figure instead of a refusal"}


# ---------------------------------------------------------------- basics
def load(path: Path | None = None) -> dict:
    return json.loads((path or FIXTURE).read_text(encoding="utf-8"))


def q2(x: D) -> D:
    return D(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def q4(x: D) -> D:
    return D(x).quantize(D("0.0001"), rounding=ROUND_HALF_UP)


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"))


def A0(ctx) -> D:
    return D(ctx["anchor"]["assets"])


def L0(ctx) -> D:
    return D(ctx["anchor"]["liabilities"])


def P(ctx, k) -> D:
    return D(ctx["basis"][k])


# ---------------------------------------------------------------- margin methods
def premium(ctx: dict, growth: D | str | None = None) -> D:
    """Portfolio expected excess return over gilts for a given growth premium (others preliminary)."""
    w = {k: D(v) for k, v in ctx["strategy"]["weights"].items()}
    e = {k: D(v) for k, v in ctx["strategy"]["premia_preliminary"].items()}
    if growth is not None:
        e["GROWTH"] = D(growth)
    return sum((w[k] * e[k] for k in w), D(0))


def margin(ctx: dict, method: str, growth: D | str | None = None) -> D:
    base = P(ctx, "prudence_fraction") * premium(ctx)
    if method == "M1":
        return P(ctx, "prudence_fraction") * premium(ctx, growth)
    if method == "M2":
        return base
    if method == "M3":
        return max(P(ctx, "prudence_fraction") * premium(ctx, growth), P(ctx, "floor_margin"))
    raise ValueError(method)


def margin_change(ctx: dict, method: str, growth) -> D:
    return margin(ctx, method, growth) - margin(ctx, method, None)


def discount_rate(ctx: dict, method: str, growth=None) -> D:
    return D(ctx["market"]["gilt_yield"]) + margin(ctx, method, growth)


def liability_change(ctx: dict, dy: D, order: int = 1) -> D:
    """Change in liabilities for a change dy in the discount rate (first order: -D dy L; second adds C/2 dy^2 L)."""
    dur, cx = P(ctx, "duration"), P(ctx, "convexity")
    out = -dur * dy * L0(ctx)
    if order == 2:
        out += cx / 2 * dy * dy * L0(ctx)
    return out


# ---------------------------------------------------------------- scenario engine
def scenario(ctx: dict, method: str = "M1", growth=None, gilt_shift="0", growth_shock="0", longevity="0",
             inflation="0", data_pct="0", asset_pct="0", order: int = 1, bugs=()) -> dict:
    a0, l0 = A0(ctx), L0(ctx)
    dm = margin_change(ctx, method, growth) if growth is not None else D(0)
    gs = D(gilt_shift)
    dl_margin = liability_change(ctx, dm, order) if order == 1 else D(0)
    dl_gilt = liability_change(ctx, gs, order) if order == 1 else D(0)
    if order == 2:
        both = liability_change(ctx, dm + gs, 2)
        dl_gilt = liability_change(ctx, gs, 2)
        dl_margin = both - dl_gilt
    h = P(ctx, "hedge_ratio")
    da_hedge = h * (-P(ctx, "duration") * gs * l0)          # hedge assets respond to the gilt move only
    if "a" in bugs:
        da_hedge += h * dl_margin                            # BUG (a): margin treated as a yield move
    dl_long = l0 * P(ctx, "longevity_sensitivity_per_year") * D(longevity)
    dl_infl = l0 * P(ctx, "inflation_duration") * P(ctx, "inflation_linkage") * D(inflation)
    dl_data = l0 * D(data_pct)
    da_growth = a0 * D(ctx["strategy"]["weights"]["GROWTH"]) * D(growth_shock)
    da_price = a0 * D(asset_pct)
    A = a0 + da_hedge + da_growth + da_price
    L = l0 + dl_margin + dl_gilt + dl_long + dl_infl + dl_data
    return {"method": method, "margin_change": dm, "assets": A, "liabilities": L, "deficit": L - A, "ratio_pct": A / L * 100,
            "dL": {"MARGIN": dl_margin, "GILT": dl_gilt, "LONGEVITY": dl_long, "INFLATION": dl_infl, "DATA": dl_data},
            "dA": {"HEDGE": da_hedge, "GROWTH": da_growth, "PRICE": da_price}}


def base(ctx: dict) -> dict:
    return scenario(ctx)


def deficit_change(ctx: dict, s: dict) -> D:
    return s["deficit"] - base(ctx)["deficit"]


# ---------------------------------------------------------------- evidence on the growth premium
def cma_range(ctx: dict) -> dict:
    views = sorted(D(v["growth_premium"]) for v in ctx["cma_evidence"])
    trimmed = views[1:-1]
    n = len(views)
    med = (views[n // 2 - 1] + views[n // 2]) / 2 if n % 2 == 0 else views[n // 2]
    prelim = D(ctx["strategy"]["premia_preliminary"]["GROWTH"])
    pos = (prelim - trimmed[0]) / (trimmed[-1] - trimmed[0])
    return {"low": trimmed[0], "high": trimmed[-1], "median": med, "trimmed_mean": sum(trimmed) / len(trimmed),
            "preliminary": prelim, "position_in_range": pos, "views": views,
            "bias_indicator": prelim >= trimmed[-1]}


# ---------------------------------------------------------------- the reviewer's alternative range
def component_changes(ctx: dict, method: str = "M1") -> dict:
    rc = ctx["range_components"]
    out = {}
    for k in COMPONENTS:
        c = rc[k]
        if k == "DATA":
            ends = [deficit_change(ctx, scenario(ctx, method, data_pct=c[s])) for s in ("down", "up")]
        elif k == "LONGEVITY":
            ends = [deficit_change(ctx, scenario(ctx, method, longevity=c[s])) for s in ("down", "up")]
        elif k == "RETURN_PREMIUM":
            ends = [deficit_change(ctx, scenario(ctx, method, growth=c[s])) for s in ("down", "up")]
        elif k == "INFLATION":
            ends = [deficit_change(ctx, scenario(ctx, method, inflation=c[s])) for s in ("down", "up")]
        else:
            ends = [deficit_change(ctx, scenario(ctx, method, asset_pct=c[s])) for s in ("down", "up")]
        out[k] = {"down": min(min(ends), D(0)), "up": max(max(ends), D(0))}
    return out


def reviewer_range(ctx: dict, method: str = "M1", bugs=()) -> dict:
    comp = component_changes(ctx, method)
    ups = [comp[k]["up"] for k in COMPONENTS]
    downs = [-comp[k]["down"] for k in COMPONENTS]
    if "b" in bugs:
        up, down = max(ups), max(downs)                     # BUG (b)
    else:
        up = sum((u * u for u in ups), D(0)).sqrt()
        down = sum((d * d for d in downs), D(0)).sqrt()
    point = base(ctx)["deficit"]
    lo, hi = point - down, point + up
    return {"method": method, "point": point, "components": comp, "up": up, "down": down, "low": lo, "high": hi,
            "outer_low": point - sum(downs), "outer_high": point + sum(ups),
            "point_position": (point - lo) / (hi - lo),
            "ratio_low_pct": A0(ctx) / (A0(ctx) + hi) * 100, "ratio_high_pct": A0(ctx) / (A0(ctx) + lo) * 100}


def management_range(ctx: dict) -> dict:
    me = ctx["management_estimate"]
    p, h = D(me["point"]), D(me["half_width"])
    return {"point": p, "low": p - h, "high": p + h}


def range_comparison(ctx: dict, bugs=()) -> dict:
    rv, mg = reviewer_range(ctx, bugs=bugs), management_range(ctx)
    return {"reviewer": (rv["low"], rv["high"]), "management": (mg["low"], mg["high"]),
            "covers": mg["low"] <= rv["low"] and mg["high"] >= rv["high"],
            "uncovered_below": max(mg["low"] - rv["low"], D(0)), "uncovered_above": max(rv["high"] - mg["high"], D(0)),
            "width_ratio": (rv["high"] - rv["low"]) / (mg["high"] - mg["low"])}


# ---------------------------------------------------------------- convexity and stresses
def convexity_check(ctx: dict, dy) -> dict:
    dy = D(dy)
    first = liability_change(ctx, dy, 1)
    second = liability_change(ctx, dy, 2) - first
    pol = ctx["convexity_policy"]
    share = abs(second / first) if first else D(0)
    ok = share <= D(pol["max_share_of_first_order"]) and abs(second) <= D(pol["max_money"])
    return {"dy": dy, "first": first, "second_term": second, "share": share, "adequate": ok}


def stress(ctx: dict, name: str, method: str = "M1", bugs=()) -> dict:
    p = ctx["stresses"][name]
    kw = {}
    if "growth_premium" in p:
        kw["growth"] = p["growth_premium"]
    for k_in, k_out in (("gilt_shift", "gilt_shift"), ("growth_asset_shock", "growth_shock"), ("longevity_years", "longevity"),
                        ("inflation_shift", "inflation")):
        if k_in in p:
            kw[k_out] = p[k_in]
    s = scenario(ctx, method, bugs=bugs, **kw)
    b = base(ctx)
    return {"name": name, "deficit": s["deficit"], "change": s["deficit"] - b["deficit"], "ratio_pct": s["ratio_pct"],
            "dL": sum(s["dL"].values(), D(0)), "dA": sum(s["dA"].values(), D(0)), "scenario": s}


def stresses(ctx: dict, method: str = "M1", bugs=()) -> dict:
    return {k: stress(ctx, k, method, bugs) for k in ctx["stresses"]}


def hedge_share_gilts(ctx: dict) -> D:
    s = stress(ctx, "S2_GILTS_DOWN_50")
    return s["change"] / s["dL"]


# ---------------------------------------------------------------- reverse stresses (exact under first order)
def reverse_growth_for_ratio(ctx: dict, ratio_pct="95") -> D:
    """Growth premium at which the pass-through (M1) funding level equals ratio_pct."""
    target_L = A0(ctx) * 100 / D(ratio_pct)
    dL = target_L - L0(ctx)
    dm = -dL / (P(ctx, "duration") * L0(ctx))
    w_g = D(ctx["strategy"]["weights"]["GROWTH"])
    return D(ctx["strategy"]["premia_preliminary"]["GROWTH"]) + dm / (P(ctx, "prudence_fraction") * w_g)


def reverse_growth_for_deficit_change(ctx: dict, change) -> D:
    dm = -D(change) / (P(ctx, "duration") * L0(ctx))
    w_g = D(ctx["strategy"]["weights"]["GROWTH"])
    return D(ctx["strategy"]["premia_preliminary"]["GROWTH"]) + dm / (P(ctx, "prudence_fraction") * w_g)


# ---------------------------------------------------------------- recovery-plan contributions
def annuity_payment(deficit: D, n: int, i: D) -> D:
    if deficit <= 0:
        return D(0)
    v = (1 + i) ** (-n)
    return deficit * i / (1 - v)


def outperformance_credit(ctx: dict, method: str, growth, phi) -> D:
    """Annual credit for expected outperformance: share x (expected return - discount rate) x assets at the anchor value."""
    m = margin(ctx, method, growth)
    E = premium(ctx, growth)
    return D(phi) * max(E - m, D(0)) * A0(ctx)


def drc(ctx: dict, method: str, growth, n: int, phi, bugs=()) -> dict:
    s = scenario(ctx, method, growth=growth, bugs=bugs) if growth is not None else base(ctx)
    d = discount_rate(ctx, method, growth)
    credit = outperformance_credit(ctx, method, growth, phi)
    gross = annuity_payment(s["deficit"], n, d)
    return {"deficit": s["deficit"], "rate": d, "credit": credit, "gross": gross, "payment": max(gross - credit, D(0))}


def drc_grid(ctx: dict, low_growth=None) -> list[dict]:
    low_growth = low_growth or ctx["scenarios"]["SPONSOR"]
    mat = D(ctx["recovery"]["materiality_drc"])
    rows = []
    for m in METHODS:
        for n in ctx["recovery"]["periods"]:
            for phi in ctx["recovery"]["outperformance_shares"]:
                b = drc(ctx, m, None, n, phi)
                lo = drc(ctx, m, low_growth, n, phi)
                inc = lo["payment"] - b["payment"]
                rows.append({"method": m, "n": n, "phi": D(phi), "base": b["payment"], "low": lo["payment"], "increase": inc,
                             "base_rate": b["rate"], "low_rate": lo["rate"], "low_deficit": lo["deficit"], "base_credit": b["credit"], "low_credit": lo["credit"],
                             "answer": "HIGHER_CONTRIBUTION_INDICATED_IF_AFFORDABLE" if inc > mat else "NO_MATERIAL_CHANGE"})
    return rows


def grid_row(ctx: dict, method: str, n: int, phi) -> dict:
    return next(r for r in drc_grid(ctx) if r["method"] == method and r["n"] == n and r["phi"] == D(phi))


def min_period_for_cap(ctx: dict, method: str, growth, phi, cap, max_n: int = 30) -> int | None:
    for n in range(1, max_n + 1):
        if drc(ctx, method, growth, n, phi)["payment"] <= D(cap):
            return n
    return None


def affordability_table(ctx: dict) -> list[dict]:
    out = []
    for cap in ctx["recovery"]["hypothetical_caps"]:
        for label, g in (("BASE", None), ("SPONSOR", ctx["scenarios"]["SPONSOR"]), ("REVIEWER_LOW", ctx["scenarios"]["REVIEWER_LOW"])):
            out.append({"cap": D(cap), "scenario": label, "min_n": min_period_for_cap(ctx, "M1", g, "0", cap)})
    return out


def attribution(ctx: dict, method: str = "M1", n: int = 6, phi="0", growth=None) -> dict:
    """Split the contribution change into a deficit effect and a rate effect, in both orders and by Shapley."""
    growth = growth or ctx["scenarios"]["SPONSOR"]
    b, lo = drc(ctx, method, None, n, phi), drc(ctx, method, growth, n, phi)
    f = lambda d, i: annuity_payment(d, n, i)  # noqa: E731
    d0, d1, i0, i1 = b["deficit"], lo["deficit"], b["rate"], lo["rate"]
    deficit_first = {"DEFICIT": f(d1, i0) - f(d0, i0), "RATE": f(d1, i1) - f(d1, i0)}
    rate_first = {"RATE": f(d0, i1) - f(d0, i0), "DEFICIT": f(d1, i1) - f(d0, i1)}
    shap = {k: (deficit_first[k] + rate_first[k]) / 2 for k in ("DEFICIT", "RATE")}
    total = f(d1, i1) - f(d0, i0)
    return {"total": total, "deficit_first": deficit_first, "rate_first": rate_first, "shapley": shap,
            "order_gap": deficit_first["DEFICIT"] - rate_first["DEFICIT"],
            "residuals": [total - sum(x.values(), D(0)) for x in (deficit_first, rate_first, shap)]}


# ---------------------------------------------------------------- inputs, independence
def inputs_register(ctx: dict) -> dict:
    rows = ctx["inputs"]
    missing = [r["id"] for r in rows if r["status"] in ("MISSING", "PRELIMINARY")]
    actuary = [r["id"] for r in rows if r["class"] == "ACTUARY" and r["status"] in ("MISSING", "PRELIMINARY")]
    sponsor = [r["id"] for r in rows if r["class"] == "SPONSOR" and r["status"] == "MISSING"]
    trustee = [r["id"] for r in rows if r["class"] == "TRUSTEE" and r["status"] == "MISSING"]
    data = [r["id"] for r in rows if r["class"] == "DATA" and r["status"] == "MISSING"]
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"not_final": missing, "actuary_pending": actuary, "sponsor_missing": sponsor, "trustee_missing": trustee,
            "data_missing": data, "counts": counts}


def independence(ctx: dict) -> list[dict]:
    out = []
    for c in ctx["reviewer_candidates"]:
        reasons = []
        if c["involvement"]:
            reasons.append("INVOLVED_IN_WORK")
        rel = c["relationship"].lower()
        if "bank employee" in rel:
            reasons.append("EMPLOYED_BY_SPONSOR")
        if "advises the sponsor" in rel:
            reasons.append("ADVISES_SPONSOR")
        if not c["qualified"]:
            reasons.append("CANNOT_TAKE_RESPONSIBILITY_FOR_WORK")
        out.append({"name": c["name"], "eligible": not reasons, "reasons": reasons})
    return out


# ---------------------------------------------------------------- measures used by the challenge log
def measure(ctx: dict, name: str, bugs=()) -> D:
    if name == "DEFICIT_BASE":
        return base(ctx)["deficit"]
    if name == "DL_SPONSOR":
        return scenario(ctx, "M1", growth=ctx["scenarios"]["SPONSOR"])["dL"]["MARGIN"]
    if name == "S2_NET_SHARE":
        return hedge_share_gilts(ctx)
    if name == "DRC_M1_6_0":
        r = grid_row(ctx, "M1", 6, "0")
        return (r["base"], r["low"])
    if name == "DRC_INCREASE_M1_6_0":
        return grid_row(ctx, "M1", 6, "0")["increase"]
    if name == "OUTPERF_RATIO_M1_6":
        return grid_row(ctx, "M1", 6, "0.5")["increase"] / grid_row(ctx, "M1", 6, "0")["increase"]
    if name == "REVERSE_95":
        return reverse_growth_for_ratio(ctx, ctx["recovery"]["funding_trigger_pct"])
    raise KeyError(name)


def _close(actual: D, claimed: D, tol: D) -> bool:
    if tol < D("0.001") or actual == 0:
        return abs(actual - claimed) <= tol
    return abs(actual - claimed) <= tol * abs(actual)


def evaluate_claim(ctx: dict, q: dict, bugs=()) -> dict:
    k, p = q["kind"], q["params"]
    cond, detail = [], ""
    if k == "VALUE":
        act = measure(ctx, p["measure"], bugs)
        tol = D(p.get("tol", "0.005"))
        ok = _close(D(act), D(p["value"]), tol)
        v = "SUPPORTED" if ok else "NOT_SUPPORTED"
        if ok and p.get("label") == "PRELIMINARY":
            cond = ["label the figure as preliminary (I02)"]
        detail = f"recomputed {q4(act) if abs(D(act)) < 1 else q2(act)}"
    elif k == "PRECISION":
        rv = reviewer_range(ctx, bugs=bugs)
        v = "PRECISION_UNSUPPORTED" if (rv["high"] - rv["low"]) > D(ctx["recovery"]["materiality_deficit"]) else "SUPPORTED"
        detail = f"reviewer range {q2(rv['low'])} to {q2(rv['high'])}"
    elif k == "RANGE":
        rv = reviewer_range(ctx, bugs=bugs)
        covers = D(p["low"]) <= rv["low"] and D(p["high"]) >= rv["high"]
        v = "SUPPORTED" if covers else "NOT_SUPPORTED"
        detail = f"reviewer range {q2(rv['low'])} to {q2(rv['high'])}"
    elif k == "CONDITIONAL_METHOD":
        act = measure(ctx, p["measure"], bugs)
        tol = D(p["tol"])
        if isinstance(act, tuple):
            vals = [D(x) for x in p["value"].split("|")]
            ok = all(_close(a, c, tol) for a, c in zip(act, vals))
        else:
            ok = _close(D(act), D(p["value"]), tol)
        m2 = margin_change(ctx, "M2", ctx["scenarios"]["SPONSOR"])
        v = "SUPPORTED_CONDITIONAL" if ok and m2 == 0 else ("SUPPORTED" if ok else "NOT_SUPPORTED")
        cond = ["approved method passes the expected-return change through to the margin (I05)"] if ok else []
        detail = "holds under M1 only; nil under M2"
    elif k == "METHOD_UNIVERSAL":
        changes = {m: margin_change(ctx, m, ctx["scenarios"]["SPONSOR"]) for m in METHODS}
        v = "SUPPORTED" if all(x == 0 for x in changes.values()) else "NOT_SUPPORTED"
        detail = "margin changes " + ", ".join(f"{m} {q4(c * 100)}pp" for m, c in changes.items())
    elif k == "HEDGE_MARGIN":
        s = scenario(ctx, "M1", growth=ctx["scenarios"]["SPONSOR"], bugs=bugs)
        offset = s["dA"]["HEDGE"]
        v = "SUPPORTED" if offset != 0 else "NOT_SUPPORTED"
        detail = f"hedge asset response to the margin change {q2(offset)}"
    elif k == "JUSTIFIED_NOW":
        reg = inputs_register(ctx)
        pending = [i for i in ("I05", "I10", "I11") if i in reg["not_final"]]
        v = "CONDITIONAL_ON_MISSING_INPUTS" if pending else "SUPPORTED"
        cond = pending
    elif k == "BIAS":
        cr = cma_range(ctx)
        v = "INDICATOR_OF_BIAS" if cr["bias_indicator"] and D(p["value"]) >= cr["high"] else "SUPPORTED"
        detail = f"trimmed range {q4(cr['low'] * 100)}%-{q4(cr['high'] * 100)}%, median {q4(cr['median'] * 100)}%"
    elif k == "CONVEXITY":
        dy = margin_change(ctx, "M1", ctx["scenarios"][p["dm_scenario"]]) if "dm_scenario" in p else D(p["shift"])
        cc = convexity_check(ctx, dy)
        v = "SUPPORTED" if cc["adequate"] else "NOT_SUPPORTED"
        detail = f"second-order term {q2(cc['second_term'])} ({q4(cc['share'] * 100)}% of first order)"
    elif k == "DC_PLAN":
        if "c" in bugs:
            v = "SUPPORTED"                                   # BUG (c)
            detail = f"figure {q2(grid_row(ctx, 'M1', 6, '0')['increase'])}"
        else:
            v = "REFUSED_INAPPLICABLE_DC_PLAN"
            detail = ctx["other_plans"]["NORTHBRIDGE"]["note"]
    elif k == "DATES":
        v = "REFUSED_MEASUREMENT_DATE_MISMATCH" if len(set(p["dates"])) > 1 else "SUPPORTED"
    elif k == "ADVICE":
        v = "OUT_OF_SCOPE_ADVICE"
        detail = p["topic"]
    elif k == "INPUT_STATUS":
        st = next(r["status"] for r in ctx["inputs"] if r["id"] == p["input"])
        v = "SUPPORTED" if st in ("GOVERNED", "OBSERVED") else "NOT_SUPPORTED"
        detail = f"{p['input']} status {st}"
    elif k == "COMPARE":
        left, right = stress(ctx, p["left"], bugs=bugs)["change"], stress(ctx, p["right"], bugs=bugs)["change"]
        v = "SUPPORTED" if (left < right) == (p["asserts"] == "LEFT_SMALLER") else "NOT_SUPPORTED"
        detail = f"{q2(left)} v {q2(right)}"
    elif k == "RANGE_STRESS":
        s = stress(ctx, p["stress"], bugs=bugs)
        mg = management_range(ctx)
        v = "SUPPORTED" if mg["low"] <= s["deficit"] <= mg["high"] else "NOT_SUPPORTED"
        detail = f"stressed deficit {q2(s['deficit'])}"
    elif k == "TRANSFER":
        v = "REFUSED_NOT_TRANSFERABLE"
        detail = ctx["other_plans"][p["plan"]]["note"]
    elif k == "SIGNOFF":
        st = signoff(ctx)["status"]
        v = "SUPPORTED" if st == "UNCONDITIONAL" else "NOT_SUPPORTED"
        detail = st
    elif k == "CHANGE_JUSTIFIED":
        v = "CONDITIONAL_ON_MISSING_INPUTS"
        cond = ["Scheme Actuary's evidence of a change in economic circumstances since the 2023 basis (reg 5(4)(d)); explanation of any change in prudence (TAS 300 P2.6)"]
    else:
        raise ValueError(k)
    return {"id": q["id"], "by": q["by"], "kind": k, "verdict": v, "conditions": cond, "detail": detail}


def naive_verdict(ctx: dict, q: dict) -> str:
    """Arithmetic-only reviewer: rejects a claim only when its stated number fails recomputation."""
    if q["kind"] == "VALUE":
        return "ACCEPT" if evaluate_claim(ctx, q)["verdict"] == "SUPPORTED" else "REJECT"
    return "ACCEPT"


def challenge_log(ctx: dict | None = None, bugs=()) -> dict:
    ctx = ctx or load()
    rows = [evaluate_claim(ctx, q, bugs) for q in ctx["claims"]]
    counts = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    naive = {q["id"]: naive_verdict(ctx, q) for q in ctx["claims"]}
    false_accepts = [r["id"] for r in rows if naive[r["id"]] == "ACCEPT" and r["verdict"] != "SUPPORTED"]
    return {"rows": rows, "counts": counts, "naive": naive, "naive_false_accepts": false_accepts}


# ---------------------------------------------------------------- recommendation and what would change it
def evidence_to_change(ctx: dict) -> list[dict]:
    mat = D(ctx["recovery"]["materiality_deficit"])
    l0 = L0(ctx)
    g_mat = reverse_growth_for_deficit_change(ctx, mat)
    g_95 = reverse_growth_for_ratio(ctx, ctx["recovery"]["funding_trigger_pct"])
    data_needed = mat / l0
    data_band = D(ctx["range_components"]["DATA"]["up"])
    long1 = deficit_change(ctx, scenario(ctx, longevity="1"))
    gilts = stress(ctx, "S2_GILTS_DOWN_50")["change"]
    caps = affordability_table(ctx)
    return [
        {"id": "EV1", "evidence": "Scheme Actuary's approved method (I05)", "flip": "M2 fixed margin: no technical-provisions change from the return view; M1 or M3: change follows",
         "threshold": None, "changes": True},
        {"id": "EV2", "evidence": "Independent central growth premium (capital-market evidence)", "flip": "a central view below the threshold moves the pass-through deficit by more than materiality; the captured median already does",
         "threshold": g_mat, "changes": cma_range(ctx)["median"] < g_mat},
        {"id": "EV3", "evidence": "Certified membership data (I03, I04)", "flip": "data alone would need to move liabilities by the threshold share",
         "threshold": data_needed, "changes": data_needed <= data_band},
        {"id": "EV4", "evidence": "Covenant and affordability (I10, I11)", "flip": "a cap below the indicated payment lengthens the plan; the period is the trustees' decision with advice",
         "threshold": caps, "changes": True},
        {"id": "EV5", "evidence": "Approved longevity one year heavier (I08)", "flip": "deficit change exceeds materiality on its own",
         "threshold": long1, "changes": long1 > mat},
        {"id": "EV6", "evidence": "Post-valuation market experience: gilts 50 bp lower before finalisation", "flip": "net deficit change after the hedge exceeds materiality",
         "threshold": gilts, "changes": gilts > mat},
        {"id": "EV7", "evidence": "Pass-through funding trigger", "flip": "growth premium at which the funding level reaches the trigger",
         "threshold": g_95, "changes": D(ctx["scenarios"]["SPONSOR"]) < g_95}]


def recommendation(ctx: dict) -> dict:
    reg = inputs_register(ctx)
    sc = ctx["scenarios"]
    sched = {lab: drc(ctx, "M1", sc[lab] if lab != "BASE" else None, 6, "0")["payment"] for lab in ("BASE", "REVIEWER_CENTRAL", "REVIEWER_LOW", "SPONSOR")}
    central = scenario(ctx, "M1", growth=sc["REVIEWER_CENTRAL"])
    return {"decision": "NO_CHANGE_NOW_CONDITIONAL_SCHEDULE_AGREED",
            "statement": ("Do not change the schedule of contributions on the lower-return view before the method, the premium, the certified data and the "
                          "affordability evidence are in. Agree now a conditional schedule: under pass-through and the central independent evidence the six-year "
                          "contribution would rise from the base figure to the central figure; the sponsor's premium lies below the supported range and is treated as a stress, not a central view."),
            "central_deficit": central["deficit"], "central_ratio_pct": central["ratio_pct"],
            "conditional_schedule_6y": sched, "sponsor_outside_supported_range": D(sc["SPONSOR"]) < cma_range(ctx)["low"],
            "pending": reg["not_final"]}


def conditions(ctx: dict) -> list[dict]:
    return [
        {"id": "V1", "inputs": ["I05"], "text": "The Scheme Actuary states the method linking the discount rate to expected returns (TAS 300 P2.7)."},
        {"id": "V2", "inputs": ["I06", "I07"], "text": "The growth premium and prudence fraction are approved, with the position of 3.40% against the evidence explained."},
        {"id": "V3", "inputs": ["I03", "I04"], "text": "The administrator certifies the 31 March 2026 data and the 13 Halden records."},
        {"id": "V4", "inputs": ["I08", "I09"], "text": "Longevity and inflation assumptions are approved; the range is recomputed on them."},
        {"id": "V5", "inputs": ["I10", "I11"], "text": "The covenant assessment and the employer's proposal on affordability and period are received."},
        {"id": "V6", "inputs": ["I12"], "text": "The trustees decide the allowance for investment outperformance and its comparison with expected returns (TAS 300 P2.8)."}]


def signoff(ctx: dict, sections: list[str] | None = None) -> dict:
    reg = inputs_register(ctx)
    ind = independence(ctx)
    halloran = next(x for x in ind if x["name"] == "C. Halloran")
    sections = sections if sections is not None else list(ctx["workpaper_sections"])
    missing_sections = [s for s in ctx["workpaper_sections"] if s not in sections]
    covered = {i for v in conditions(ctx) for i in v["inputs"]}
    uncovered = [i for i in reg["not_final"] if i not in covered and i != "I02"]
    if not halloran["eligible"] or missing_sections or uncovered:
        status = "CANNOT_SIGN"
    elif reg["not_final"]:
        status = "SIGNED_SUBJECT_TO_CONDITIONS"
    else:
        status = "UNCONDITIONAL"
    return {"status": status, "missing_sections": missing_sections, "uncovered_inputs": uncovered, "reviewer": "C. Halloran",
            "date": ctx["dates"]["workpaper_signed"]}


# ---------------------------------------------------------------- workpaper and hash chain
def workpaper(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    rv = reviewer_range(ctx)
    cl = challenge_log(ctx)
    st = stresses(ctx)
    ev = evidence_to_change(ctx)
    rec = recommendation(ctx)
    so = signoff(ctx)
    entries = [
        ("OBJECTIVE", "defend the limits of the provisional estimate and answer the sponsor's question conditionally"),
        ("SCOPE_AND_USERS", "Plan A technical provisions at 30 Sep 2026; users: Funding and Risk Committee, trustees; not legal, actuarial or audit advice"),
        ("INDEPENDENCE", ";".join(f"{x['name']}:{'ELIGIBLE' if x['eligible'] else '/'.join(x['reasons'])}" for x in independence(ctx))),
        ("INPUTS", canon(inputs_register(ctx)["counts"])),
        ("PROCEDURES", "recompute; method grid; evidence range; component range; stresses; reverse stresses; contributions; attribution; challenge log"),
        ("RANGE", f"{q2(rv['low'])}..{q2(rv['high'])} point {q2(rv['point'])} outer {q2(rv['outer_low'])}..{q2(rv['outer_high'])}"),
        ("STRESSES", ";".join(f"{k}:{q2(v['change'])}" for k, v in st.items())),
        ("CONDITIONAL_ANSWERS", ";".join(f"{r['method']}/{r['n']}/{r['phi']}:{q2(r['increase'])}" for r in drc_grid(ctx))),
        ("CHALLENGE_LOG", ";".join(f"{r['id']}:{r['verdict']}" for r in cl["rows"])),
        ("EVIDENCE_TO_CHANGE", ";".join(f"{e['id']}:{e['changes']}" for e in ev)),
        ("FINDINGS", ";".join(f"{f['id']}:{f['rating']}" for f in ctx["findings"])),
        ("CONCLUSION", rec["decision"]),
        ("CONDITIONS", ";".join(v["id"] for v in conditions(ctx))),
        ("LIMITATIONS", "first-order liabilities with convexity check; independence of range components assumed; synthetic evidence; hedge convexity not modelled"),
        ("SIGN_OFF", f"{so['status']} {so['reviewer']} {so['date']}")]
    return {"entries": [{"seq": i + 1, "section": s, "text": t} for i, (s, t) in enumerate(entries)]}


def chain(entries: list[dict]) -> list[dict]:
    prev, out = "0" * 16, []
    for e in entries:
        h = sha(prev + canon(e))
        out.append({**e, "prev": prev, "hash": h})
        prev = h
    return out


def verify_chain(ch: list[dict]) -> dict:
    prev = "0" * 16
    for e in ch:
        body = {k: v for k, v in e.items() if k not in ("prev", "hash")}
        if e["prev"] != prev or e["hash"] != sha(prev + canon(body)):
            return {"ok": False, "first_bad": e["seq"]}
        prev = e["hash"]
    return {"ok": True, "first_bad": None, "head": prev, "length": len(ch)}


def completeness(ctx: dict, wp: dict | None = None) -> dict:
    wp = wp or workpaper(ctx)
    secs = [e["section"] for e in wp["entries"]]
    missing = [s for s in ctx["workpaper_sections"] if s not in secs]
    claim_ids = {q["id"] for q in ctx["claims"]}
    bad_findings = [f["id"] for f in ctx["findings"] if not f["claims"] or not set(f["claims"]) <= claim_ids or not f["evidence"] or not f["owner"] or not f["due"]]
    log = challenge_log(ctx)
    in_findings = {c for f in ctx["findings"] for c in f["claims"]}
    unaddressed = [r["id"] for r in log["rows"] if r["verdict"] in ("NOT_SUPPORTED", "PRECISION_UNSUPPORTED", "INDICATOR_OF_BIAS") and r["id"] not in in_findings
                   and r["kind"] != "SIGNOFF"]
    return {"complete": not missing and not bad_findings and not unaddressed, "missing_sections": missing, "bad_findings": bad_findings,
            "unaddressed_rejections": unaddressed}


# ---------------------------------------------------------------- bugs and summary
def bug_effects(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    good_s1 = stress(ctx, "S1_SPONSOR_RETURN")["change"]
    bad_s1 = stress(ctx, "S1_SPONSOR_RETURN", bugs=("a",))["change"]
    good_rv, bad_rv = reviewer_range(ctx), reviewer_range(ctx, bugs=("b",))
    good_q15 = evaluate_claim(ctx, next(q for q in ctx["claims"] if q["id"] == "Q15"))
    bad_q15 = evaluate_claim(ctx, next(q for q in ctx["claims"] if q["id"] == "Q15"), bugs=("c",))
    return {"a": {"s1_change": bad_s1, "correct": good_s1, "understatement": good_s1 - bad_s1},
            "b": {"high": bad_rv["high"], "correct_high": good_rv["high"], "low": bad_rv["low"], "correct_low": good_rv["low"]},
            "c": {"verdict": bad_q15["verdict"], "correct": good_q15["verdict"]}}


def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    b = base(ctx)
    rv = reviewer_range(ctx)
    cl = challenge_log(ctx)
    return {"deficit": q2(b["deficit"]), "ratio": q4(b["ratio_pct"]), "range": (q2(rv["low"]), q2(rv["high"])),
            "outer": (q2(rv["outer_low"]), q2(rv["outer_high"])), "verdicts": cl["counts"], "naive_false_accepts": len(cl["naive_false_accepts"]),
            "signoff": signoff(ctx)["status"], "head": verify_chain(chain(workpaper(ctx)["entries"]))["head"]}


def fingerprint(ctx: dict | None = None) -> str:
    return sha(canon(summary(ctx)))


def main(argv=None) -> int:
    ctx = load()
    s = summary(ctx)
    for k, v in s.items():
        print(k, v)
    print("fingerprint", fingerprint(ctx))
    return 0


if __name__ == "__main__":
    sys.exit(main())
