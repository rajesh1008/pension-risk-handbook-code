#!/usr/bin/env python3
"""Chapter 19 lab: attribution and outliers -- the movement scorecard.

Every period movement on the sponsor dashboard is scored before anyone calls it news. For each movement line the
scorecard (fixture CH19-1.0.0, pinned from the live Chapter 13, 15 and 18 engines):

1. decomposes the observed change in surplus into explained attribution (tying to the Chapter 13 bridge) and a
   residual, separately for assets and liabilities, so that two large errors cannot hide inside a small net figure;
2. tests the residual against quantitative materiality three ways -- absolute amount, unexplained percentage-point
   change in the funding ratio, and deviation of the closing liability from the roll-forward expectation;
3. applies the Chapter 15 freshness gate: no movement is called NORMAL while a material, non-vintage feed is stale,
   and a stale feed whose plausible error could carry a small residual over the threshold sends the line to review;
4. scores outliers with the median/MAD modified z-score (Iglewicz and Hoaglin; threshold 3.5) and shows how the
   classical mean/standard-deviation z-score lets one extreme day mask a second error;
5. applies qualitative (governance) triggers that override size: an unexplained basis switch, an unexplained method
   change, a membership-data correction, a fragile boundary crossing and a late or short DC remittance all go to the
   risk committee whatever their amount.

The Chapter 19 acceptance challenge ("send a small unexplained basis switch to review") runs over the panels marked
challenge in the fixture. Planted teaching bugs, never used by the scorecard: bug_a_net_only (alerts on the net
residual only), bug_b_classical_z (mean/SD z-scores) and bug_c_quant_only (governance triggers suppressed below the
quantitative threshold).

Python 3.13 standard library only. All institutions, plans, figures and policies are SYNTHETIC."""
from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 50
HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture_ch19.json"
HUNDRED = D(100)
ZERO = D(0)
ROUTES = ("AUTO_CLEAR", "REPORT", "INVESTIGATE", "RISK_COMMITTEE_REVIEW")
PRIORITIES = ("NONE", "LOW", "MEDIUM", "HIGH")
BASIS_KEYS = ("liability_series", "discount_curve", "curve_interpolation", "inflation_wedge_bp", "mortality_table", "fx_rate_rule")
METHOD_KEYS = ("attribution_order", "rollforward_method", "asset_pricing_source")

# code -> (route, priority, presenter, partner, meaning). Roles reuse the Chapter 5 meeting map (CH5-1.0.0).
REASONS = {
    "UNEXPLAINED_BASIS_SWITCH": ("RISK_COMMITTEE_REVIEW", "HIGH", "SCHEME_ACTUARY", "DASHBOARD_OWNER", "a measurement-basis key changed between opening and closing with no approved change-log entry"),
    "UNEXPLAINED_METHOD_CHANGE": ("RISK_COMMITTEE_REVIEW", "HIGH", "DASHBOARD_OWNER", "SCHEME_ACTUARY", "an attribution, roll-forward or pricing method changed with no approved change-log entry"),
    "STALE_FEED_MASK": ("RISK_COMMITTEE_REVIEW", "HIGH", "DASHBOARD_OWNER", "CUSTODIAN", "a stale material feed could carry a sub-threshold residual over the threshold"),
    "MEMBERSHIP_DATA_CORRECTION": ("RISK_COMMITTEE_REVIEW", "HIGH", "ADMINISTRATOR", "SCHEME_ACTUARY", "member records were corrected; the control failure behind the correction is unexplained"),
    "BOUNDARY_CROSSING": ("RISK_COMMITTEE_REVIEW", "MEDIUM", "TRUSTEE_BOARD", "SPONSOR_FINANCE", "a policy boundary was crossed and the closing figure sits within the boundary margin"),
    "DC_REMITTANCE_EXCEPTION": ("RISK_COMMITTEE_REVIEW", "HIGH", "DC_GOVERNANCE_COMMITTEE", "EMPLOYER_PAYROLL", "a DC contribution remittance was late or short"),
    "QUANT_RESIDUAL_ABS": ("INVESTIGATE", "MEDIUM", "DASHBOARD_OWNER", "SCHEME_ACTUARY", "net residual at or above the absolute threshold"),
    "QUANT_RESIDUAL_PCT": ("INVESTIGATE", "MEDIUM", "DASHBOARD_OWNER", "SCHEME_ACTUARY", "net residual at or above the percentage-of-liabilities threshold"),
    "QUANT_UNEXPLAINED_PP": ("INVESTIGATE", "MEDIUM", "DASHBOARD_OWNER", "SCHEME_ACTUARY", "unexplained funding-ratio change at or above the percentage-point threshold"),
    "ROLLFORWARD_DEVIATION": ("INVESTIGATE", "MEDIUM", "SCHEME_ACTUARY", "DASHBOARD_OWNER", "closing liability deviates from the roll-forward expectation by the threshold or more"),
    "GROSS_ASSET_RESIDUAL": ("INVESTIGATE", "MEDIUM", "CUSTODIAN", "DASHBOARD_OWNER", "asset-side residual at or above the threshold"),
    "GROSS_LIABILITY_RESIDUAL": ("INVESTIGATE", "MEDIUM", "SCHEME_ACTUARY", "DASHBOARD_OWNER", "liability-side residual at or above the threshold"),
    "OFFSETTING_RESIDUALS": ("INVESTIGATE", "HIGH", "DASHBOARD_OWNER", "CUSTODIAN", "material gross residuals offset inside a sub-threshold net residual"),
    "ROBUST_OUTLIER": ("INVESTIGATE", "MEDIUM", "DASHBOARD_OWNER", "INVESTMENT_MANAGER", "modified z-score above 3.5 against its own series"),
    "STALE_MATERIAL_FEED": ("INVESTIGATE", "MEDIUM", "CUSTODIAN", "DASHBOARD_OWNER", "material residual measured on a stale feed: refresh and re-score before attributing"),
    "EXPLAINED_LARGE": ("REPORT", "LOW", "DASHBOARD_OWNER", None, "large movement fully explained; report, do not investigate"),
    "DOCUMENTED_BASIS_CHANGE": ("REPORT", "LOW", "SCHEME_ACTUARY", None, "approved basis change shown as its own attribution line"),
    "DOCUMENTED_METHOD_CHANGE": ("REPORT", "LOW", "DASHBOARD_OWNER", None, "approved method change disclosed"),
    "STALE_DISCLOSED": ("REPORT", "LOW", "DASHBOARD_OWNER", None, "stale material feed disclosed; its plausible error cannot change the classification"),
    "FX_TRANSLATION_RECLASSIFIED": ("REPORT", "LOW", "SPONSOR_FINANCE", None, "residual equal to the FX translation effect reclassified as translation"),
}


class Refusal(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(f"{code}: {message}")
        self.code = code


def dec(x) -> D:
    return x if isinstance(x, D) else D(str(x))


def q2(x) -> D:
    r = dec(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)
    return abs(r) if r == 0 else r


def money(x) -> str:
    return f"{q2(x):,.2f}"


def load(path: Path | None = None) -> dict:
    return json.loads((path or FIXTURE).read_text(encoding="utf-8"))


def row(ctx: dict, rid: str) -> dict:
    for m in ctx["movements"]:
        if m["id"] == rid:
            return m
    raise KeyError(rid)


def _sum(d: dict | None) -> D:
    return sum((dec(v) for v in (d or {}).values()), ZERO)


# ------------------------------------------------------------------ robust and classical scores
def median(xs) -> D:
    s = sorted(dec(x) for x in xs)
    n = len(s)
    if n == 0:
        raise ValueError("empty series")
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def mad(xs) -> D:
    m = median(xs)
    return median([abs(dec(x) - m) for x in xs])


def robust_z(xs, x, constant: D = D("0.6745")) -> D | None:
    m, s = median(xs), mad(xs)
    if s == 0:
        return None
    return constant * (dec(x) - m) / s


def mean(xs) -> D:
    xs = [dec(x) for x in xs]
    return sum(xs, ZERO) / len(xs)


def sample_sd(xs) -> D:
    xs = [dec(x) for x in xs]
    mu = mean(xs)
    return (sum(((x - mu) ** 2 for x in xs), ZERO) / (len(xs) - 1)).sqrt()


def classical_z(xs, x) -> D:
    return (dec(x) - mean(xs)) / sample_sd(xs)


def max_classical_z(n: int) -> D:
    """Largest |z| any point can reach in a sample of n with sample SD: (n-1)/sqrt(n) (NIST 1.3.5.17)."""
    return D(n - 1) / D(n).sqrt()


def series_values(ctx: dict, sid: str, current: D | None = None) -> dict:
    s = ctx["series"][sid]
    vals = {k: dec(v) for k, v in s["values"].items()}
    if s.get("current") == "COMPUTED":
        if current is None:
            raise ValueError("series needs a computed current point")
        vals[ctx["as_at"]] = dec(current)
    return vals


def outlier_review(ctx: dict, sid: str, current: D | None = None) -> dict:
    vals = series_values(ctx, sid, current)
    xs = list(vals.values())
    k, t_r, t_c = dec(ctx["policy"]["robust"]["constant"]), dec(ctx["policy"]["robust"]["threshold"]), dec(ctx["policy"]["classical"]["threshold"])
    pts = []
    for dd, x in vals.items():
        rz = robust_z(xs, x, k)
        cz = classical_z(xs, x)
        pts.append({"date": dd, "value": x, "robust_z": rz, "classical_z": cz,
                    "robust_flag": rz is not None and abs(rz) > t_r, "classical_flag": abs(cz) > t_c})
    return {"series": sid, "n": len(xs), "median": median(xs), "mad": mad(xs), "mean": mean(xs), "sd": sample_sd(xs),
            "max_classical_z": max_classical_z(len(xs)), "points": pts,
            "robust_flags": [p["date"] for p in pts if p["robust_flag"]],
            "classical_flags": [p["date"] for p in pts if p["classical_flag"]]}


def masking_demo(ctx: dict, sid: str = "PA_DAILY_RESIDUAL", shock: str = "2026-03-10", target: str = "2026-03-19") -> dict:
    vals = series_values(ctx, sid)
    xs = list(vals.values())
    without = [v for k, v in vals.items() if k != shock]
    return {"classical_with_shock": classical_z(xs, vals[target]), "classical_without_shock": classical_z(without, vals[target]),
            "robust_with_shock": robust_z(xs, vals[target]), "robust_without_shock": robust_z(without, vals[target]),
            "sd_with_shock": sample_sd(xs), "sd_without_shock": sample_sd(without),
            "mad_with_shock": mad(xs), "mad_without_shock": mad(without)}


# ------------------------------------------------------------------ decomposition
def _fx(m: dict) -> dict | None:
    if m.get("currency") != "EUR":
        return None
    r0, r_used, r1 = dec(m["fx"]["open_rate"]), dec(m["fx"]["close_rate_used"]), dec(m["fx"]["close_rate"])
    return {"r0": r0, "r_used": r_used, "r1": r1}


def decompose(ctx: dict, m: dict) -> dict:
    fx = _fx(m)
    if fx:
        ol, cl = m["opening_local"], m["closing_local"]
        A0, L0 = dec(ol["assets"]) / fx["r0"], dec(ol["liability"]) / fx["r0"]
        A1, L1 = dec(cl["assets"]) / fx["r_used"], dec(cl["liability"]) / fx["r_used"]
        EA, EL = _sum(m["explained_assets_local"]) / fx["r0"], _sum(m["explained_liability_local"]) / fx["r0"]
        fxA = dec(cl["assets"]) * (1 / fx["r_used"] - 1 / fx["r0"])
        fxL = dec(cl["liability"]) * (1 / fx["r_used"] - 1 / fx["r0"])
        rf = dec(m["rollforward_liability_local"]) / fx["r_used"]
    else:
        A0, L0 = dec(m["opening"]["assets"]), dec(m["opening"]["liability"])
        A1, L1 = dec(m["closing"]["assets"]), dec(m["closing"]["liability"])
        EA, EL = _sum(m["explained_assets"]), _sum(m["explained_liability"])
        fxA = fxL = ZERO
        rf = dec(m["rollforward_liability"]) if m.get("rollforward_liability") else None
    dA, dL = A1 - A0, L1 - L0
    RA, RL = dA - EA, dL - EL
    out = {"A0": A0, "L0": L0, "A1": A1, "L1": L1, "S0": A0 - L0, "S1": A1 - L1, "dA": dA, "dL": dL, "dS": dA - dL,
           "EA": EA, "EL": EL, "E": EA - EL, "RA": RA, "RL": RL, "R": RA - RL,
           "ratio0": A0 / L0 * HUNDRED, "ratio1": A1 / L1 * HUNDRED, "fxA": fxA, "fxL": fxL, "fx": fxA - fxL}
    out["pp"] = out["ratio1"] - out["ratio0"]
    out["ratio_expl"] = (A0 + EA) / (L0 + EL) * HUNDRED
    out["unexplained_pp"] = out["ratio1"] - out["ratio_expl"]
    out["rf"] = rf
    out["rf_dev"] = (L1 - rf) / rf if rf else None
    out["deficit_pct0"] = (L0 - A0) / L0 * HUNDRED
    out["deficit_pct1"] = (L1 - A1) / L1 * HUNDRED
    return out


def threshold(ctx: dict, m: dict, liability: D) -> dict:
    pol = ctx["policy"]["materiality"][m["institution"]]
    a, p = dec(pol["abs"]), dec(pol["pct_of_liability"]) * liability
    return {"abs": a, "pct_amount": p, "T": min(a, p)}


def basis_diff(m: dict, keys) -> dict:
    meta = m.get("basis_meta" if keys is BASIS_KEYS else "method_meta") or {"open": {}, "close": {}}
    log = {e["key"]: e for e in m.get("change_log", []) if e.get("approved_by")}
    changed = [k for k in keys if meta["open"].get(k) != meta["close"].get(k)]
    return {"changed": changed, "documented": [k for k in changed if k in log], "unexplained": [k for k in changed if k not in log],
            "detail": {k: (meta["open"].get(k), meta["close"].get(k)) for k in changed}}


def switch_impact(ctx: dict, m: dict, dc: dict) -> D | None:
    old = m.get("closing_old_basis")
    if old is None:
        return None
    if old == "RECOMPUTE_AT_CLOSE_RATE":
        fx = _fx(m)
        s1l = dec(m["closing_local"]["assets"]) - dec(m["closing_local"]["liability"])
        return s1l / fx["r_used"] - s1l / fx["r1"]
    return dc["S1"] - (dec(old["assets"]) - dec(old["liability"]))


def colour(ctx: dict, basis: str, ratio: D, deficit_pct: D) -> str:
    if basis == "IAS_19":
        return "AMBER" if deficit_pct > dec(ctx["policy"]["boundaries"]["DEFICIT_PCT_DBO"][0]) else "GREEN_OR_AMBER_SURPLUS"
    lo, hi = (dec(x) for x in ctx["policy"]["boundaries"]["FUNDING_RATIO"])
    return "GREEN" if ratio >= hi else ("AMBER" if ratio >= lo else "RED")


def boundary_check(ctx: dict, m: dict, dc: dict) -> dict:
    margin = dec(ctx["policy"]["boundary_margin_pp"])
    if m["basis"] == "IAS_19":
        metric, m0, m1 = "DEFICIT_PCT_DBO", dc["deficit_pct0"], dc["deficit_pct1"]
    else:
        metric, m0, m1 = "FUNDING_RATIO", dc["ratio0"], dc["ratio1"]
    crossed = []
    for b in (dec(x) for x in ctx["policy"]["boundaries"][metric]):
        if (m0 >= b) != (m1 >= b):
            crossed.append({"boundary": b, "distance": abs(m1 - b), "fragile": abs(m1 - b) < margin})
    return {"metric": metric, "open": m0, "close": m1, "crossed": crossed, "fragile": any(c["fragile"] for c in crossed)}


def stale_feeds(ctx: dict, feeds) -> tuple[list, D]:
    bad = set(ctx["policy"]["stale_statuses"])
    out, exposure = [], ZERO
    for f in feeds or []:
        if f.get("material") and not f.get("vintage") and f.get("status") in bad:
            if "exposure_pct" in f:
                e = dec(f["value"]) * dec(f["exposure_pct"])
            elif "pv01" in f:
                e = dec(f["pv01"]) * dec(f["bp"])
            else:
                e = ZERO
            out.append({"id": f["id"], "status": f["status"], "exposure": e})
            exposure += e
    return out, exposure


# ------------------------------------------------------------------ scoring
def _finish(m: dict, reasons: list, extra: dict) -> dict:
    reasons = list(dict.fromkeys(reasons))
    route = max((REASONS[r][0] for r in reasons), key=ROUTES.index, default="AUTO_CLEAR")
    priority = max((REASONS[r][1] for r in reasons), key=PRIORITIES.index, default="NONE")
    review = [r for r in reasons if REASONS[r][0] == "RISK_COMMITTEE_REVIEW"]
    if review:
        cls = "GOVERNANCE_TRIGGER"
    elif any(r.startswith(("QUANT_", "GROSS_", "OFFSETTING", "ROLLFORWARD")) for r in reasons):
        cls = "UNEXPLAINED_MATERIAL"
    elif "ROBUST_OUTLIER" in reasons:
        cls = "OUTLIER"
    elif "EXPLAINED_LARGE" in reasons:
        cls = "EXPLAINED_MATERIAL"
    else:
        cls = "EXPLAINED_IMMATERIAL"
    top = [r for r in reasons if REASONS[r][0] == route]
    owner = (REASONS[top[0]][2], REASONS[top[0]][3]) if top else (None, None)
    stale = extra.get("stale") or []
    if route in ("INVESTIGATE", "RISK_COMMITTEE_REVIEW"):
        call = "WITHHELD_STALE" if stale else "UNDER_REVIEW"
    else:
        call = "WITHHELD_STALE" if stale else "NORMAL"
    out = {"id": m["id"], "plan": m["plan"], "institution": m["institution"], "kind": m["kind"], "reasons": reasons, "route": route,
           "priority": priority, "classification": cls, "presenter": owner[0], "partner": owner[1], "market_call": call,
           "challenge": m.get("challenge", False)}
    out.update(extra)
    return out


def score(ctx: dict, m: dict) -> dict:
    kind = m["kind"]
    if kind == "DB_ATTRIBUTION_REQUEST":
        plan_type = "DC" if m["plan"] == "NB_DC" else "DB"
        if plan_type == "DC":
            return {"id": m["id"], "plan": m["plan"], "institution": m["institution"], "kind": kind, "route": "REFUSED",
                    "refusal": "INAPPLICABLE_DC_PLAN", "reasons": [], "priority": "NONE", "classification": "REFUSED",
                    "presenter": None, "partner": None, "market_call": "REFUSED", "challenge": m.get("challenge", False)}
    if kind == "DC_REMITTANCE":
        short = dec(m["expected"]) - dec(m["received"])
        late = m["received_on"] > m["deadline"]
        reasons = ["DC_REMITTANCE_EXCEPTION"] if (short > dec(ctx["policy"]["dc"]["remittance_tolerance"]) or late) else []
        days_late = (date.fromisoformat(m["received_on"]) - date.fromisoformat(m["deadline"])).days
        return _finish(m, reasons, {"shortfall": short, "late": late, "days_late": max(days_late, 0),
                                    "shortfall_pct": short / dec(m["expected"]) * HUNDRED})
    if kind == "DC_UNIT_PRICE":
        rev = outlier_review(ctx, m["series_ref"]["series"])
        p = next(x for x in rev["points"] if x["date"] == m["series_ref"]["point"])
        return _finish(m, ["ROBUST_OUTLIER"] if p["robust_flag"] else [],
                       {"value": p["value"], "robust_z": p["robust_z"], "classical_z": p["classical_z"], "classical_flag": p["classical_flag"]})
    if kind == "DAILY_RESIDUAL":
        sid, pt = m["series_ref"]["series"], m["series_ref"]["point"]
        rev = outlier_review(ctx, sid)
        p = next(x for x in rev["points"] if x["date"] == pt)
        L = dec(m["reference_liability"])
        th = threshold(ctx, m, L)
        R = p["value"]
        reasons = []
        if abs(R) >= th["abs"]:
            reasons.append("QUANT_RESIDUAL_ABS")
        if abs(R) >= th["pct_amount"]:
            reasons.append("QUANT_RESIDUAL_PCT")
        if p["robust_flag"]:
            reasons.append("ROBUST_OUTLIER")
        ann = ctx["series"][sid]["annotations"].get(pt, {})
        feeds = [dict(id=ann["feed"], status=ann["status"], material=True, vintage=False, pv01=ann["pv01"], bp=ann["bp"])] if "feed" in ann else []
        stale, exposure = stale_feeds(ctx, feeds)
        if stale:
            if any(r.startswith("QUANT_") for r in reasons):
                reasons.append("STALE_MATERIAL_FEED")
            elif abs(R) + exposure >= th["T"]:
                reasons.append("STALE_FEED_MASK")
            else:
                reasons.append("STALE_DISCLOSED")
        return _finish(m, reasons, {"R": R, "T": th["T"], "robust_z": p["robust_z"], "classical_z": p["classical_z"],
                                    "classical_flag": p["classical_flag"], "stale": stale, "exposure": exposure})
    # DB_MOVEMENT
    dc = decompose(ctx, m)
    th = threshold(ctx, m, dc["L1"])
    T = th["T"]
    reasons = []
    triage = None
    R, RA, RL = dc["R"], dc["RA"], dc["RL"]
    if m.get("series_ref"):
        rev = outlier_review(ctx, m["series_ref"]["series"], current=q2(R))
        pre = next(x for x in rev["points"] if x["date"] == ctx["as_at"])
        triage = {"pre_residual": R, "pre_robust_z": pre["robust_z"], "pre_flag": pre["robust_flag"], "fx": dc["fx"]}
        if dc["fx"] != 0 and abs(R - dc["fx"]) < D("0.005"):
            R, RA, RL = R - dc["fx"], RA - dc["fxA"], RL - dc["fxL"]
            reasons.append("FX_TRANSLATION_RECLASSIFIED")
            post = outlier_review(ctx, m["series_ref"]["series"], current=q2(R))
            pp = next(x for x in post["points"] if x["date"] == ctx["as_at"])
            triage.update(post_residual=R, post_robust_z=pp["robust_z"], post_flag=pp["robust_flag"])
            if pp["robust_flag"]:
                reasons.append("ROBUST_OUTLIER")
        elif pre["robust_flag"]:
            reasons.append("ROBUST_OUTLIER")
    quant = []
    if abs(R) >= th["abs"]:
        quant.append("QUANT_RESIDUAL_ABS")
    if abs(R) >= th["pct_amount"]:
        quant.append("QUANT_RESIDUAL_PCT")
    unexpl_pp = dc["ratio1"] - (dc["A0"] + dc["EA"] + (dc["fxA"] if "FX_TRANSLATION_RECLASSIFIED" in reasons else 0)) / (
        dc["L0"] + dc["EL"] + (dc["fxL"] if "FX_TRANSLATION_RECLASSIFIED" in reasons else 0)) * HUNDRED
    if abs(unexpl_pp) >= dec(ctx["policy"]["unexplained_pp"]):
        quant.append("QUANT_UNEXPLAINED_PP")
    if dc["rf_dev"] is not None and abs(dc["rf_dev"]) >= dec(ctx["policy"]["rollforward_deviation"]):
        quant.append("ROLLFORWARD_DEVIATION")
    ga, gl = abs(RA) >= T, abs(RL) >= T
    if ga:
        quant.append("GROSS_ASSET_RESIDUAL")
    if gl:
        quant.append("GROSS_LIABILITY_RESIDUAL")
    if ga and gl and abs(R) < T:
        quant.append("OFFSETTING_RESIDUALS")
    reasons += quant
    if not quant and abs(dc["dS"]) >= T:
        reasons.append("EXPLAINED_LARGE")
    bd, md = basis_diff(m, BASIS_KEYS), basis_diff(m, METHOD_KEYS)
    if bd["unexplained"]:
        reasons.append("UNEXPLAINED_BASIS_SWITCH")
    if bd["documented"]:
        reasons.append("DOCUMENTED_BASIS_CHANGE")
    if md["unexplained"]:
        reasons.append("UNEXPLAINED_METHOD_CHANGE")
    if md["documented"]:
        reasons.append("DOCUMENTED_METHOD_CHANGE")
    if any(c["kind"] == "MEMBERSHIP" for c in m.get("data_corrections", [])):
        reasons.append("MEMBERSHIP_DATA_CORRECTION")
    bc = boundary_check(ctx, m, dc)
    if bc["fragile"]:
        reasons.append("BOUNDARY_CROSSING")
    stale, exposure = stale_feeds(ctx, m.get("feeds"))
    if stale:
        if quant:
            reasons.append("STALE_MATERIAL_FEED")
        elif abs(R) + exposure >= T:
            reasons.append("STALE_FEED_MASK")
        else:
            reasons.append("STALE_DISCLOSED")
    imp = switch_impact(ctx, m, dc) if bd["changed"] else None
    colour_change = None
    if imp is not None and m.get("closing_old_basis") not in (None, "RECOMPUTE_AT_CLOSE_RATE"):
        old = m["closing_old_basis"]
        ra_old = dec(old["assets"]) / dec(old["liability"]) * HUNDRED
        dp_old = (dec(old["liability"]) - dec(old["assets"])) / dec(old["liability"]) * HUNDRED
        colour_change = (colour(ctx, m["basis"], ra_old, dp_old), colour(ctx, m["basis"], dc["ratio1"], dc["deficit_pct1"]))
    return _finish(m, reasons, {"dc": dc, "R": R, "RA": RA, "RL": RL, "T": T, "threshold": th, "unexplained_pp": unexpl_pp,
                                "basis_diff": bd, "method_diff": md, "switch_impact": imp, "colour_change": colour_change,
                                "boundary": bc, "stale": stale, "exposure": exposure, "triage": triage})


def scorecard(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    rows = [score(ctx, m) for m in ctx["movements"]]
    counts = {r: sum(1 for x in rows if x["route"] == r) for r in ROUTES + ("REFUSED",)}
    reasons = {}
    for x in rows:
        for c in x["reasons"]:
            reasons[c] = reasons.get(c, 0) + 1
    return {"rows": rows, "counts": counts, "reason_counts": dict(sorted(reasons.items())), "n": len(rows)}


def review_agenda(ctx: dict | None = None) -> list[dict]:
    """Risk-committee agenda: REVIEW rows ordered by priority then by absolute switch or residual amount."""
    sc = scorecard(ctx)
    items = [x for x in sc["rows"] if x["route"] == "RISK_COMMITTEE_REVIEW"]
    def size(x):
        v = x.get("switch_impact") if x.get("switch_impact") is not None else x.get("R", x.get("shortfall", ZERO))
        return abs(dec(v or 0))
    return sorted(items, key=lambda x: (-PRIORITIES.index(x["priority"]), -size(x), x["id"]))


# ------------------------------------------------------------------ naive filter and planted bugs
def quant_only_filter(ctx: dict, m: dict) -> str:
    """What a pure quantitative-threshold filter does: alert iff the reported net residual reaches the threshold."""
    if m["kind"] == "DB_MOVEMENT":
        dc = decompose(ctx, m)
        th = threshold(ctx, m, dc["L1"])
        return "INVESTIGATE" if abs(dc["R"]) >= th["T"] else "AUTO_CLEAR"
    if m["kind"] == "DAILY_RESIDUAL":
        R = series_values(ctx, m["series_ref"]["series"])[m["series_ref"]["point"]]
        return "INVESTIGATE" if abs(R) >= threshold(ctx, m, dec(m["reference_liability"]))["T"] else "AUTO_CLEAR"
    if m["kind"] == "DC_REMITTANCE":
        return "INVESTIGATE" if dec(m["expected"]) - dec(m["received"]) >= dec(ctx["policy"]["materiality"]["MERCIA"]["abs"]) else "AUTO_CLEAR"
    return "AUTO_CLEAR"


def naive_check(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    sc = {x["id"]: x for x in scorecard(ctx)["rows"]}
    out, missed = {}, []
    for m in ctx["movements"]:
        n = quant_only_filter(ctx, m)
        s = sc[m["id"]]["route"]
        out[m["id"]] = (n, s)
        if n == "AUTO_CLEAR" and s in ("INVESTIGATE", "RISK_COMMITTEE_REVIEW", "REFUSED"):
            missed.append(m["id"])
    return {"pairs": out, "missed": missed, "n_missed": len(missed),
            "agree": sum(1 for n, s in out.values() if n == s)}


def bug_a_net_only(ctx: dict, m: dict) -> bool:
    """PLANTED BUG A: alert only on the headline net residual; gross asset and liability residuals are never examined."""
    dc = decompose(ctx, m)
    return abs(dc["R"]) >= threshold(ctx, m, dc["L1"])["T"]


def bug_b_classical_z(ctx: dict, sid: str = "PA_DAILY_RESIDUAL") -> list[str]:
    """PLANTED BUG B: flag |classical z| > 3 using the mean and sample SD of a series that contains the shock."""
    return outlier_review(ctx, sid)["classical_flags"]


def bug_c_quant_only(ctx: dict, m: dict) -> str:
    """PLANTED BUG C: governance triggers apply only when the switch impact reaches the quantitative threshold."""
    s = score(ctx, m)
    if s["route"] == "REFUSED":
        return "REFUSED"
    gov = {"UNEXPLAINED_BASIS_SWITCH", "UNEXPLAINED_METHOD_CHANGE", "STALE_FEED_MASK", "MEMBERSHIP_DATA_CORRECTION", "BOUNDARY_CROSSING"}
    T = s.get("T")
    imp = abs(dec(s.get("switch_impact") or 0))
    kept = [r for r in s["reasons"] if r not in gov or (T is not None and imp >= T)]
    return max((REASONS[r][0] for r in kept), key=ROUTES.index, default="AUTO_CLEAR")


# ------------------------------------------------------------------ Plan A monthly series: movements versus residuals
def plan_a_monthly(ctx: dict) -> dict:
    rows = ctx["plan_a_monthly"]
    prev_a, prev_l = None, None
    out = []
    first_a = dec(ctx["movements"][0]["opening"]["assets"])
    first_l = dec(ctx["movements"][0]["opening"]["liability"])
    prev_a, prev_l = first_a, first_l
    for r in rows:
        a, l = dec(r["assets"]), dec(r["liability_proxy"])
        cash = _sum(r["cash_flows"])
        dS = (a - l) - (prev_a - prev_l)
        out.append({"month_end": r["month_end"], "dS": dS, "cash": cash, "ex_cash": dS - cash, "ratio": a / l * HUNDRED})
        prev_a, prev_l = a, l
    raw = [x["dS"] for x in out]
    exc = [x["ex_cash"] for x in out]
    for x in out:
        x["robust_raw"] = robust_z(raw, x["dS"])
        x["robust_ex_cash"] = robust_z(exc, x["ex_cash"])
    return {"rows": out, "raw_flags": [x["month_end"] for x in out if abs(x["robust_raw"]) > D("3.5")],
            "ex_cash_flags": [x["month_end"] for x in out if abs(x["robust_ex_cash"]) > D("3.5")],
            "total_dS": sum(raw, ZERO)}


def three_measures(ctx: dict, rid: str = "PA-FY-TP") -> dict:
    s = score(ctx, row(ctx, rid))
    dc = s["dc"]
    return {"absolute_dS": dc["dS"], "pp_change": dc["pp"], "rf_deviation_pct": dc["rf_dev"] * HUNDRED if dc["rf_dev"] is not None else None,
            "residual": s["R"], "unexplained_pp": s["unexplained_pp"], "T": s["T"]}


# ------------------------------------------------------------------ acceptance challenge
EXPECT = {
    "AC-PA-INTERP": ("RISK_COMMITTEE_REVIEW", "UNEXPLAINED_BASIS_SWITCH"),
    "AC-PA-WEDGE": ("RISK_COMMITTEE_REVIEW", "UNEXPLAINED_BASIS_SWITCH"),
    "AC-PA-APPROVED": ("REPORT", "DOCUMENTED_BASIS_CHANGE"),
    "AC-PA-TWO-SWITCH": ("RISK_COMMITTEE_REVIEW", "UNEXPLAINED_BASIS_SWITCH"),
    "AC-PA-MORT": ("RISK_COMMITTEE_REVIEW", "UNEXPLAINED_BASIS_SWITCH"),
    "AC-PA-METHOD": ("RISK_COMMITTEE_REVIEW", "UNEXPLAINED_METHOD_CHANGE"),
    "AC-PA-STALE-MASK": ("RISK_COMMITTEE_REVIEW", "STALE_FEED_MASK"),
    "AC-PA-LARGE": ("INVESTIGATE", "QUANT_RESIDUAL_ABS"),
    "AC-MLDB-CURVE": ("RISK_COMMITTEE_REVIEW", "UNEXPLAINED_BASIS_SWITCH"),
    "AC-AUK-CONTROL": ("AUTO_CLEAR", None),
    "AC-ACE-FXDATE": ("RISK_COMMITTEE_REVIEW", "UNEXPLAINED_BASIS_SWITCH"),
}


def acceptance_challenge(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    res = []
    for m in ctx["movements"]:
        if not m.get("challenge"):
            continue
        s = score(ctx, m)
        exp_route, exp_reason = EXPECT[m["id"]]
        ok = s["route"] == exp_route and (exp_reason is None and not s["reasons"] or exp_reason in s["reasons"])
        res.append({"id": m["id"], "route": s["route"], "reasons": s["reasons"], "expected": exp_route, "ok": ok,
                    "quant_filter": quant_only_filter(ctx, m), "bug_c": bug_c_quant_only(ctx, m),
                    "impact": s.get("switch_impact"), "R": s.get("R"), "T": s.get("T")})
    small_switch = [x for x in res if "UNEXPLAINED_BASIS_SWITCH" in x["reasons"] or "UNEXPLAINED_METHOD_CHANGE" in x["reasons"]]
    return {"panels": res, "n": len(res), "passed": all(x["ok"] for x in res),
            "quant_cleared_but_reviewed": [x["id"] for x in res if x["quant_filter"] == "AUTO_CLEAR" and x["route"] == "RISK_COMMITTEE_REVIEW"],
            "small_switches_all_reviewed": all(x["route"] == "RISK_COMMITTEE_REVIEW" for x in small_switch),
            "small_switches_below_T": all(abs(dec(x["impact"] or 0)) < x["T"] for x in small_switch),
            "n_small_switch": len(small_switch)}


# ------------------------------------------------------------------ tie-outs to Chapters 13, 15 and 18
def tieouts(ctx: dict | None = None) -> list[dict]:
    import sys
    ctx = ctx or load()
    sys.path.insert(0, str(HERE.parent))
    from ch13_funding_bridge import funding_bridge as fb
    from ch15_stale_observations import stale_observations as st
    from ch18_composite_dashboard import composite_dashboard as cd
    c13, c15, c18 = fb.load(), st.load(), cd.load()
    out = []

    def tie(tid, desc, lhs, rhs):
        out.append({"id": tid, "desc": desc, "lhs": lhs, "rhs": rhs, "ok": lhs == rhs})

    tp = fb.build(c13, "PLAN_A", "TECHNICAL_PROVISIONS")
    fy = score(ctx, row(ctx, "PA-FY-TP"))
    tie("T01", "PA-FY surplus change equals Chapter 13 S1 - S0", q2(fy["dc"]["dS"]), q2(tp.S1 - tp.S0))
    tie("T02", "PA-FY explained total equals Chapter 13 item total", q2(fy["dc"]["E"]), q2(sum((i.s for i in tp.items), ZERO)))
    tie("T03", "PA-FY residual equals Chapter 13 residual (nil)", q2(fy["R"]), q2(tp.S1 - tp.S0 - sum((i.s for i in tp.items), ZERO)))
    tie("T04", "roll-forward expectation equals Chapter 15 proxy month 12", q2(fy["dc"]["rf"]), q2(st.obligation_proxy(c15, 12)["value"]))
    q1 = row(ctx, "PA-Q1-TP")
    ame = c15["plan_a"]["asset_month_ends"]
    tie("T05", "PA-Q1 opening assets equal Chapter 15 month end 31 Dec 2025", q2(q1["opening"]["assets"]), q2(ame["2025-12-31"]))
    tie("T06", "PA-Q1 opening liability equals Chapter 15 proxy month 9", q2(q1["opening"]["liability"]), q2(st.obligation_proxy(c15, 9)["value"]))
    pm = {r["id"]: r["freshness"] for r in st.plan_a_ledger(c15)}["F-PM"]
    tie("T07", "F-PM status equals Chapter 15 ledger", next(f["status"] for f in q1["feeds"] if f["id"] == "F-PM"), pm)
    tie("T08", "Chapter 18 ledger fingerprint unchanged", ctx["ch18_fingerprint"], cd.fingerprint(c18))
    ml = score(ctx, row(ctx, "MLDB-Q1-TP"))
    tie("T09", "MLDB closing ratio equals Chapter 18 (2dp)", q2(ml["dc"]["ratio1"]), q2(cd.amounts(c18, "MLDB", "TECHNICAL_PROVISIONS")["ratio"]))
    ace = score(ctx, row(ctx, "ACE-Q1-GBP"))
    auk = score(ctx, row(ctx, "AUK-Q1-IAS19"))
    g = cd.group_dashboard(c18, "AURELIA", "IAS_19")
    tie("T10", "ACE + AUK closing GBP assets equal Chapter 18 Aurelia group assets", q2(ace["dc"]["A1"] + auk["dc"]["A1"]), q2(g["total_assets"]))
    tie("T11", "ACE + AUK closing GBP liabilities equal Chapter 18 Aurelia group liabilities", q2(ace["dc"]["L1"] + auk["dc"]["L1"]), q2(g["total_liability"]))
    tie("T12", "funding boundaries equal Chapter 18 RAG policy", [D(x) for x in ctx["policy"]["boundaries"]["FUNDING_RATIO"]],
        [D(c18["rag_policy"]["FUNDING_TP"]["amber_min_pct"]), D(c18["rag_policy"]["FUNDING_TP"]["green_min_pct"])])
    tie("T13", "deficit boundary equals Chapter 18 IAS 19 policy", D(ctx["policy"]["boundaries"]["DEFICIT_PCT_DBO"][0]) / HUNDRED,
        D(c18["rag_policy"]["ACCOUNTING_IAS19"]["amber_max_deficit_share"]))
    tie("T14", "FX rates equal Chapter 18", (row(ctx, "ACE-Q1-GBP")["fx"]["open_rate"], row(ctx, "ACE-Q1-GBP")["fx"]["close_rate"]),
        (c18["fx"]["rates"]["2025-12-31"], c18["fx"]["rates"]["2026-03-31"]))
    return out


# ------------------------------------------------------------------ summary
def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    sc = scorecard(ctx)
    ac = acceptance_challenge(ctx)
    return {"fixture": ctx["fixture_id"], "counts": sc["counts"], "reason_counts": sc["reason_counts"],
            "routes": {x["id"]: x["route"] for x in sc["rows"]},
            "acceptance": {"passed": ac["passed"], "quant_cleared_but_reviewed": ac["quant_cleared_but_reviewed"]},
            "naive_missed": naive_check(ctx)["missed"], "bug_b": bug_b_classical_z(ctx),
            "robust_daily": outlier_review(ctx, "PA_DAILY_RESIDUAL")["robust_flags"]}


def fingerprint(ctx: dict | None = None) -> str:
    return hashlib.sha256(json.dumps(summary(ctx), default=str, sort_keys=True).encode()).hexdigest()[:16]


def main(argv=None) -> int:
    ctx = load()
    sc = scorecard(ctx)
    for x in sc["rows"]:
        print(f"{x['id']:<18} {x['route']:<22} {x['priority']:<6} {','.join(x['reasons']) or x.get('refusal', '-')}")
    print("counts", sc["counts"])
    ac = acceptance_challenge(ctx)
    print("acceptance", ac["passed"], ac["quant_cleared_but_reviewed"])
    print("fingerprint", fingerprint(ctx))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
