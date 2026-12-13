#!/usr/bin/env python3
"""Chapter 18 lab: the composite (group) dashboard.

One canonical ledger of verified figures (fixture CH18-1.0.0, pinned from the live Chapter 13-17 engines) serves
five audience views without contradicting itself. The module:

* aggregates amounts on comparable bases before computing ratios (Required Investigation I1), converts EUR at the
  rate dated on the measurement date, publishes gross surpluses and deficits beside any consolidated view and never
  nets a surplus that cannot be transferred between plans;
* shows plan-level extremes next to every group figure;
* rates every risk dimension separately (funding, accounting, hedge, collateral headroom, liquidity by horizon,
  covenant, freshness) and escalates each RED to a named owner; it never computes an overall light;
* stamps the composite header with the worst material input across every displayed panel;
* ties every headline number back to its source module (tie-out engine);
* refuses DB-only panels for Northbridge's DC plan (INAPPLICABLE_DC_PLAN) and gives the DC governance view instead;
* runs the Chapter 18 acceptance challenge (recompute the weighted aggregate from amounts) over 20 candidate panels.

Planted teaching bugs (kept on purpose, never used by the dashboard): bug_a_blended (averaged ratios and an averaged
traffic light), bug_b_unlabelled (an IAS 19 funding ratio beside a technical-provisions hedge ratio with no basis
labels) and bug_c_header_date (a header stamped with the gilt-curve date over a stale private-markets NAV and
Aurelia's 31 December local figures).

Python 3.13 standard library only. All institutions, plans and figures are SYNTHETIC."""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 50
HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture_ch18.json"
HUNDRED = D(100)
STATUS_ORDER = ("FRESH", "AGING", "STALE", "EXPIRED", "UNAVAILABLE")
RATINGS = ("GREEN", "AMBER", "RED")
DB_ONLY_PANELS = ("FUNDING_TP", "ACCOUNTING_IAS19", "HEDGE", "COLLATERAL_HEADROOM", "LIQUIDITY_LADDER", "COVENANT")

# Owner, partner and timing for every RED rating; roles reuse the Chapter 5 meeting map (fixture CH5-1.0.0).
ESCALATION = {
    "FUNDING_TP": ("TRUSTEE_BOARD", "SCHEME_ACTUARY", "next trustee meeting; recovery-plan adequacy reviewed"),
    "ACCOUNTING_IAS19": ("SPONSOR_FINANCE", "AUDIT_COMMITTEE", "next audit committee; disclosure and sensitivity reviewed"),
    "HEDGE": ("TRUSTEE_BOARD", "INVESTMENT_MANAGER", "investment sub-committee within 10 business days"),
    "COLLATERAL_HEADROOM": ("TREASURY_ALCO", "INVESTMENT_MANAGER", "same business day; recapitalisation plan confirmed"),
    "LIQUIDITY_T0_100": ("TREASURY_ALCO", "TRUSTEE_CASH_MANAGER", "same business day, before the 14:00 cut-off"),
    "LIQUIDITY_T0_250": ("TREASURY_ALCO", "TRUSTEE_CASH_MANAGER", "same business day, before the 14:00 cut-off"),
    "LIQUIDITY_T5_250": ("TREASURY_ALCO", "TRUSTEE_CASH_MANAGER", "within the five-business-day collateral window"),
    "COVENANT": ("TRUSTEE_BOARD", "SPONSOR_FINANCE", "before the schedule-revision deadline"),
    "FRESHNESS": ("CUSTODIAN", "DASHBOARD_OWNER", "before publication; banner names the input"),
    "DC_TIMELINESS": ("DC_GOVERNANCE_COMMITTEE", "EMPLOYER_PAYROLL", "within the prescribed period; consider whether to report"),
    "DC_UNIT_PRICE": ("DC_GOVERNANCE_COMMITTEE", "PLATFORM_PROVIDER", "before the next member statement"),
    "DC_DEFAULT_OVERSIGHT": ("DC_GOVERNANCE_COMMITTEE", "INVESTMENT_ADVISER", "next committee meeting"),
}


class Refusal(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(f"{code}: {message}")
        self.code = code


# ------------------------------------------------------------------ helpers
def dec(x) -> D:
    return x if isinstance(x, D) else D(str(x))


def q2(x) -> D:
    return dec(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def money(x) -> str:
    return f"{q2(x):,.2f}"


def pct(x) -> str:
    return f"{q2(x):.2f}%"


def d(s) -> date:
    return s if isinstance(s, date) else date.fromisoformat(s)


def load(path: Path | None = None) -> dict:
    return json.loads((path or FIXTURE).read_text(encoding="utf-8"))


def plan(ctx: dict, pid: str) -> dict:
    return ctx["plans"][pid]


def as_at(ctx: dict) -> date:
    return d(ctx["dashboard"]["as_at"])


def ratio(assets, liability) -> D:
    """Funding ratio in per cent, exact (no rounding)."""
    liability = dec(liability)
    if liability <= 0:
        raise Refusal("NO_OBLIGATION", "ratio undefined without a positive obligation")
    return dec(assets) / liability * HUNDRED


def fx_rate(ctx: dict, on: str) -> D:
    rates = ctx["fx"]["rates"]
    if on not in rates:
        raise Refusal("FX_RATE_UNAVAILABLE", f"no EUR per GBP rate dated {on}")
    return dec(rates[on])


def to_gbp(amount, rate) -> D:
    """EUR to GBP with the rate quoted as EUR per GBP."""
    return dec(amount) / dec(rate)


# ------------------------------------------------------------------ amounts on a stated basis
def amounts(ctx: dict, pid: str, basis: str, source: str = "CLOSING", rate_date: str | None = None) -> dict:
    """Assets and obligation of one plan on one basis, in GBP, with the measurement and FX dates carried."""
    p = plan(ctx, pid)
    if p["plan_type"] == "DC":
        raise Refusal("INAPPLICABLE_DC_PLAN", f"{pid} is a DC plan: there is no {basis} obligation or funding ratio")
    if basis not in p.get("bases", {}):
        raise Refusal("BASIS_UNAVAILABLE", f"{pid} has no {basis} measurement in the canonical ledger")
    if source == "LOCAL_31_DEC_2025":
        b, measured = p["local_31_dec_2025"], p["local_31_dec_2025"]["measured"]
    else:
        b, measured = p["bases"][basis], p["measured"]
    a, l = dec(b["assets"]), dec(b["liability"])
    out = {"plan": pid, "basis": basis, "currency": "GBP", "local_currency": p["currency"], "measured": measured,
           "assets_local": a, "liability_local": l, "fx_rate": None, "fx_date": None}
    if p["currency"] != "GBP":
        rd = rate_date or measured
        r = dec(ctx["fx"]["average_rate"]) if rd == "AVERAGE" else fx_rate(ctx, rd)
        a, l = to_gbp(a, r), to_gbp(l, r)
        out.update(fx_rate=r, fx_date=rd)
    out.update(assets=a, liability=l, net=a - l, ratio=ratio(a, l))
    return out


def ias19_net_share(ctx: dict, pid: str) -> D:
    x = amounts(ctx, pid, "IAS_19")
    return (x["liability"] - x["assets"]) / x["liability"]


# ------------------------------------------------------------------ group dashboard (the work product)
def group_dashboard(ctx: dict, group: str, basis: str, rate_date: str | None = None) -> dict:
    """Sum amounts first, then divide; publish gross surplus and gross deficit; show plan-level extremes;
    label the net as a memo that cannot be offset when no right of offset exists."""
    pids = ctx["groups"][group]
    rows = [amounts(ctx, pid, basis, rate_date=rate_date) for pid in pids]
    ta = sum((r["assets"] for r in rows), D(0))
    tl = sum((r["liability"] for r in rows), D(0))
    gs = sum((max(r["net"], D(0)) for r in rows), D(0))
    gd = sum((max(-r["net"], D(0)) for r in rows), D(0))
    agg = ratio(ta, tl)
    weighted = sum((r["liability"] / tl * r["ratio"] for r in rows), D(0))
    lo = min(rows, key=lambda r: r["ratio"])
    hi = max(rows, key=lambda r: r["ratio"])
    offset = ctx["dashboard"]["offset_right"].get(group, False)
    notes = []
    if gs > 0 and gd > 0 and not offset:
        notes.append("RING_FENCED_SURPLUS_NOT_OFFSET")
    if any(r["fx_rate"] is not None for r in rows):
        notes.append("FX_AT_MEASUREMENT_DATE")
    return {"group": group, "basis": basis, "currency": "GBP", "as_at": ctx["dashboard"]["as_at"], "plans": rows,
            "total_assets": ta, "total_liability": tl, "ratio": agg, "gross_surplus": gs, "gross_deficit": gd,
            "net_memo": ta - tl, "offset_right": offset, "min_plan": (lo["plan"], lo["ratio"]),
            "max_plan": (hi["plan"], hi["ratio"]), "obligation_weighted_ratio": weighted,
            "identity_holds": q2(weighted) == q2(agg) and abs(weighted - agg) < D("1e-30"), "notes": notes}


def investigation_i1(ctx: dict) -> dict:
    ps = ctx["i1"]["plans"]
    a = [dec(p["assets"]) for p in ps]
    l = [dec(p["liability"]) for p in ps]
    r = [ratio(x, y) for x, y in zip(a, l)]
    agg = ratio(sum(a), sum(l))
    return {"ratios": r, "aggregate": agg, "naive_mean": sum(r) / len(r),
            "obligation_weighted": sum(y / sum(l) * x for x, y in zip(r, l)),
            "asset_weighted": sum(x / sum(a) * rr for x, rr in zip(a, r)),
            "gap_pp": agg - sum(r) / len(r), "total_assets": sum(a), "total_liability": sum(l)}


# ------------------------------------------------------------------ freshness
def worst_status(statuses) -> str:
    statuses = list(statuses)
    return max(statuses, key=STATUS_ORDER.index) if statuses else "UNAVAILABLE"


def freshness_rows(ctx: dict, pids) -> list[dict]:
    out = []
    for pid in pids:
        for r in plan(ctx, pid).get("freshness", []):
            out.append(dict(r, plan=pid))
    return out


def composite_header(ctx: dict, pids) -> dict:
    """The header states the as-at date and the worst material input across every displayed panel."""
    rows = freshness_rows(ctx, pids)
    mat = [r for r in rows if r["material"] and not r.get("vintage")]
    worst = worst_status(r["status"] for r in mat)
    stalest = min((r for r in mat if r["status"] == worst), key=lambda r: (r["measured"], r["id"]))
    oldest = min(mat, key=lambda r: (r["measured"], r["id"]))
    fx_dates = sorted({r["measured"] for r in rows if r.get("side") == "FX"})
    text = f"As at {ctx['dashboard']['as_at']} (published {ctx['dashboard']['publication']}). "
    if worst == "FRESH":
        text += f"All {len(mat)} material inputs FRESH, measured {oldest['measured']} or later."
    else:
        text += (f"Worst material input: {stalest['label']} measured {stalest['measured']} ({worst}). "
                 f"Oldest material input: {oldest['label']} measured {oldest['measured']}.")
    if fx_dates:
        text += f" EUR translated at the EUR per GBP rate of {', '.join(fx_dates)}."
    if any("local_31_dec_2025" in plan(ctx, p) for p in pids):
        text += " ACE's local statutory figures at 31 December 2025 are not used in this view."
    return {"as_at": ctx["dashboard"]["as_at"], "publication": ctx["dashboard"]["publication"], "status": worst,
            "stalest_id": stalest["id"], "stalest_date": stalest["measured"], "oldest_id": oldest["id"],
            "oldest_date": oldest["measured"], "fx_dates": fx_dates,
            "vintages": [(r["id"], r["measured"], r["status"]) for r in rows if r.get("vintage")],
            "material_ids": [r["id"] for r in mat], "text": text}


# ------------------------------------------------------------------ RAG rules (one dimension at a time)
def rag_funding_tp(ctx: dict, r: D) -> str:
    pol = ctx["rag_policy"]["FUNDING_TP"]
    return "GREEN" if r >= dec(pol["green_min_pct"]) else "AMBER" if r >= dec(pol["amber_min_pct"]) else "RED"


def rag_ias19(ctx: dict, net: D, liability: D) -> str:
    if net >= 0:
        return "GREEN"
    return "AMBER" if -net / liability <= dec(ctx["rag_policy"]["ACCOUNTING_IAS19"]["amber_max_deficit_share"]) else "RED"


def rag_hedge(ctx: dict, r: D, target: D) -> str:
    pol, gap = ctx["rag_policy"]["HEDGE"], abs(r - target)
    return "GREEN" if gap <= dec(pol["green_band_pp"]) else "AMBER" if gap <= dec(pol["amber_band_pp"]) else "RED"


def rag_headroom(ctx: dict, bp: D) -> str:
    pol = ctx["rag_policy"]["COLLATERAL_HEADROOM"]
    return "GREEN" if bp >= dec(pol["green_min_bp"]) else "AMBER" if bp >= dec(pol["amber_min_bp"]) else "RED"


def rag_liquidity(ctx: dict, coverage: D) -> str:
    pol = ctx["rag_policy"]["LIQUIDITY"]
    return "GREEN" if coverage >= dec(pol["green_min"]) else "AMBER" if coverage >= dec(pol["amber_min"]) else "RED"


def rag_freshness(ctx: dict, status: str) -> str:
    return ctx["rag_policy"]["FRESHNESS"][status]


def rag_covenant(ctx: dict, status: str) -> str:
    return ctx["rag_policy"]["COVENANT"][status]


def hedge_ratio(ctx: dict, pid: str) -> D:
    h = plan(ctx, pid)["hedge"]
    return dec(h["hedged_pv01"]) / dec(h["liability_pv01"]) * HUNDRED


def liquidity(ctx: dict, pid: str) -> dict:
    s = plan(ctx, pid)["liquidity_stress"]
    cash, c100, c250, u5 = dec(s["same_day_cash"]), dec(s["call_100bp"]), dec(s["call_250bp"]), dec(s["usable_5d_250bp"])
    return {"T0_100": {"available": cash, "obligation": c100, "coverage": cash / c100, "gap": cash - c100, "horizon": "same day, 14:00 cut-off, +100 bp"},
            "T0_250": {"available": cash, "obligation": c250, "coverage": cash / c250, "gap": cash - c250, "horizon": "same day, 14:00 cut-off, +250 bp"},
            "T5_250": {"available": u5, "obligation": c250, "coverage": u5 / c250, "gap": u5 - c250, "horizon": "five business days, +250 bp"}}


def plan_rag(ctx: dict, pid: str) -> dict:
    """Every dimension rated on its own; dimensions that do not apply are omitted, never scored."""
    p = plan(ctx, pid)
    if p["plan_type"] == "DC":
        return dc_dashboard(ctx)["ratings"]
    out = {}
    if "TECHNICAL_PROVISIONS" in p["bases"]:
        x = amounts(ctx, pid, "TECHNICAL_PROVISIONS")
        out["FUNDING_TP"] = {"value": x["ratio"], "basis": "TECHNICAL_PROVISIONS", "rating": rag_funding_tp(ctx, x["ratio"])}
    x = amounts(ctx, pid, "IAS_19")
    out["ACCOUNTING_IAS19"] = {"value": x["net"], "basis": "IAS_19", "rating": rag_ias19(ctx, x["net"], x["liability"])}
    h = hedge_ratio(ctx, pid)
    out["HEDGE"] = {"value": h, "basis": p["hedge"]["basis"], "target": dec(p["hedge"]["target_pct"]),
                    "rating": rag_hedge(ctx, h, dec(p["hedge"]["target_pct"]))}
    if p.get("leveraged_ldi"):
        bp = dec(p["ldi"]["headroom_bp"])
        out["COLLATERAL_HEADROOM"] = {"value": bp, "basis": "LDI_FUND", "rating": rag_headroom(ctx, bp)}
        for k, v in liquidity(ctx, pid).items():
            out["LIQUIDITY_" + k] = {"value": v["coverage"], "basis": "CASH", "horizon": v["horizon"], "rating": rag_liquidity(ctx, v["coverage"])}
    if "covenant" in p:
        out["COVENANT"] = {"value": p["covenant"]["status"], "basis": "COVENANT_STRESS", "deadline": p["covenant"]["deadline"],
                           "rating": rag_covenant(ctx, p["covenant"]["status"])}
    hdr = composite_header(ctx, [pid])
    out["FRESHNESS"] = {"value": hdr["status"], "basis": "INPUT_DATES", "stalest": hdr["stalest_id"], "rating": rag_freshness(ctx, hdr["status"])}
    return out


def escalations(ctx: dict, pid: str) -> list[dict]:
    out = []
    for dim, v in plan_rag(ctx, pid).items():
        if v["rating"] == "RED":
            owner, partner, when = ESCALATION[dim]
            out.append({"plan": pid, "dimension": dim, "owner": owner, "partner": partner, "when": when})
    return out


def disclosures(ctx: dict, pid: str) -> list[str]:
    hdr = composite_header(ctx, [pid])
    return [f"BANNER {hdr['stalest_id']} {hdr['stalest_date']} {hdr['status']}"] if hdr["status"] != "FRESH" else []


# ------------------------------------------------------------------ Northbridge DC governance view
def bd_between(a: date, b: date) -> int:
    """Weekdays after a up to and including b (the lab ignores holidays in March 2026, which has none)."""
    n, x = 0, a
    while x < b:
        x += timedelta(days=1)
        n += x.weekday() < 5
    return n


def dc_dashboard(ctx: dict) -> dict:
    p = plan(ctx, "NB_DC")
    pub = d(ctx["dashboard"]["publication"])
    rem = []
    for r in p["remittances"]:
        if r["paid"] is None:
            st = "NOT_YET_DUE" if pub <= d(r["deadline"]) else "OVERDUE"
        else:
            st = "ON_TIME" if d(r["paid"]) <= d(r["deadline"]) else "LATE"
        rem.append(dict(r, status=st))
    pol = p["unit_price_policy"]
    prices = []
    for u in p["unit_prices"]:
        age = bd_between(d(u["priced"]), as_at(ctx))
        stt = "FRESH" if age <= pol["fresh_max_bd"] else "AGING" if age <= pol["aging_max_bd"] else "STALE"
        prices.append(dict(u, age_bd=age, status=stt))
    last = d(p["default_oversight"]["last_review"])
    months = (as_at(ctx).year - last.year) * 12 + as_at(ctx).month - last.month
    t_rating = "RED" if any(r["status"] in ("LATE", "OVERDUE") for r in rem) else "GREEN"
    worst = worst_status(u["status"] for u in prices)
    o_rating = "GREEN" if months <= p["default_oversight"]["policy_months"] else "AMBER"
    ratings = {"DC_TIMELINESS": {"value": [r["status"] for r in rem], "basis": "CONTRIBUTION_DATES", "rating": t_rating},
               "DC_UNIT_PRICE": {"value": worst, "basis": "PRICE_DATES", "stalest": max(prices, key=lambda u: u["age_bd"])["fund"],
                                 "rating": rag_freshness(ctx, worst)},
               "DC_DEFAULT_OVERSIGHT": {"value": months, "basis": "REVIEW_DATE", "rating": o_rating}}
    c = p["contributions_fy"]
    accrual = dec(c["opening_accrual"]) + dec(c["due"]) - dec(c["paid"])
    return {"remittances": rem, "unit_prices": prices, "months_since_review": months, "ratings": ratings,
            "contributions_due": dec(c["due"]), "contributions_paid": dec(c["paid"]), "closing_accrual": accrual,
            "member_funds": dec(p["member_funds"])}


def refuse_db_panel(ctx: dict, pid: str, panel: str):
    if plan(ctx, pid)["plan_type"] == "DC" and panel in DB_ONLY_PANELS:
        raise Refusal("INAPPLICABLE_DC_PLAN", f"{panel} is a DB panel; {pid} is DC: members bear the investment risk and there is no promised benefit to fund")
    return None


# ------------------------------------------------------------------ canonical ledger and audience views
def ledger(ctx: dict) -> dict:
    """One fact per figure; every view reads these and only these."""
    f = {}

    def put(fid, value, basis, unit, source):
        f[fid] = {"id": fid, "value": value, "basis": basis, "unit": unit, "as_at": ctx["dashboard"]["as_at"], "source": source}

    for pid in ("PLAN_A", "MLDB", "AUK", "ACE"):
        for basis in plan(ctx, pid)["bases"]:
            x = amounts(ctx, pid, basis)
            src = "CH13/CH16" if pid in ("PLAN_A", "MLDB") else "CH16"
            for k in ("assets", "liability", "net", "ratio"):
                put(f"{pid}.{basis}.{k}", x[k], basis, "PCT" if k == "ratio" else "GBP", src)
        put(f"{pid}.HEDGE.ratio", hedge_ratio(ctx, pid), plan(ctx, pid)["hedge"]["basis"], "PCT", "CH14")
    pa = plan(ctx, "PLAN_A")
    put("PLAN_A.ASSETS.classes_total", sum((dec(v) for v in pa["asset_classes"].values()), D(0)), "MARKET_VALUE", "GBP", "CH11/CH14")
    put("PLAN_A.LIQ.tiers_total", sum((dec(v) for k, v in pa["liquidity_view"].items() if k != "note"), D(0)), "MARKET_VALUE", "GBP", "CH17")
    put("PLAN_A.LDI.headroom_bp", dec(pa["ldi"]["headroom_bp"]), "LDI_FUND", "BP", "CH14")
    for k, v in liquidity(ctx, "PLAN_A").items():
        put(f"PLAN_A.LIQ.{k}.coverage", v["coverage"], "CASH", "RATIO", "CH17")
        put(f"PLAN_A.LIQ.{k}.gap", v["gap"], "CASH", "GBP", "CH17")
    for k, v in pa["ias19_movement"].items():
        put(f"PLAN_A.IAS_19.{k}", dec(v), "IAS_19", "GBP", "CH16")
    put("MLDB.COVENANT.status", plan(ctx, "MLDB")["covenant"]["status"], "COVENANT_STRESS", "STATUS", "CH17")
    for g, basis in (("MERCIA", "TECHNICAL_PROVISIONS"), ("MERCIA", "IAS_19"), ("AURELIA", "IAS_19")):
        gd = group_dashboard(ctx, g, basis)
        for k in ("total_assets", "total_liability", "ratio", "gross_surplus", "gross_deficit", "net_memo"):
            put(f"{g}.{basis}.{k}", gd[k], basis, "PCT" if k == "ratio" else "GBP", "CH18")
    dc = dc_dashboard(ctx)
    put("NB_DC.CONTRIB.closing_accrual", dc["closing_accrual"], "IAS_19_DC", "GBP", "CH16")
    put("NB_DC.FUNDS.member_funds", dc["member_funds"], "DC_POTS", "GBP", "CH18")
    return f


VIEWS = {
    "TRUSTEE_IRM": {"role": "TRUSTEE_BOARD", "scope": "PLAN", "bases": ("TECHNICAL_PROVISIONS", "LDI_FUND", "CASH", "COVENANT_STRESS", "INPUT_DATES"),
                    "metrics": ("{p}.TECHNICAL_PROVISIONS.assets", "{p}.TECHNICAL_PROVISIONS.liability", "{p}.TECHNICAL_PROVISIONS.net",
                                "{p}.TECHNICAL_PROVISIONS.ratio", "{p}.HEDGE.ratio", "PLAN_A.LDI.headroom_bp", "PLAN_A.LIQ.T0_100.coverage",
                                "PLAN_A.LIQ.T5_250.coverage", "MLDB.COVENANT.status"),
                    "question": "Is benefit security adequate across funding, investment and covenant together, and does anything need a decision now?"},
    "CFO_AUDIT": {"role": "SPONSOR_FINANCE", "scope": "GROUP", "bases": ("IAS_19",),
                  "metrics": ("{p}.IAS_19.assets", "{p}.IAS_19.liability", "{p}.IAS_19.net", "PLAN_A.IAS_19.pl_charge", "PLAN_A.IAS_19.oci",
                              "{g}.IAS_19.gross_surplus", "{g}.IAS_19.gross_deficit", "{g}.IAS_19.net_memo"),
                  "question": "What do the plans put on the balance sheet, in profit or loss and in OCI, gross by plan?"},
    "TREASURY_LDI": {"role": "TREASURY_ALCO", "scope": "PLAN", "bases": ("TECHNICAL_PROVISIONS", "LDI_FUND", "CASH", "MARKET_VALUE"),
                     "metrics": ("PLAN_A.HEDGE.ratio", "PLAN_A.LDI.headroom_bp", "PLAN_A.LIQ.T0_100.coverage", "PLAN_A.LIQ.T0_100.gap",
                                 "PLAN_A.LIQ.T0_250.coverage", "PLAN_A.LIQ.T0_250.gap", "PLAN_A.LIQ.T5_250.coverage", "PLAN_A.LIQ.tiers_total"),
                     "question": "Can every call be met by its cut-off, and how far is the fund from its buffer?"},
    "DC_GOVERNANCE": {"role": "DC_GOVERNANCE_COMMITTEE", "scope": "DC", "bases": ("IAS_19_DC", "DC_POTS"),
                      "metrics": ("NB_DC.CONTRIB.closing_accrual", "NB_DC.FUNDS.member_funds"),
                      "question": "Are contributions arriving on time, are member prices current and is the default arrangement overseen?"},
    "GROUP_STEERING": {"role": "GROUP_PENSIONS_STEERING_COMMITTEE", "scope": "GROUP", "bases": ("TECHNICAL_PROVISIONS", "IAS_19"),
                       "metrics": ("{g}.{b}.total_assets", "{g}.{b}.total_liability", "{g}.{b}.ratio", "{g}.{b}.gross_surplus",
                                   "{g}.{b}.gross_deficit", "{g}.{b}.net_memo", "{p}.{b}.ratio", "{p}.{b}.net"),
                       "question": "On comparable bases, where does each group stand, which plan is the weakest, and what cannot be offset?"},
}


def build_view(ctx: dict, view: str, scope: str) -> list[dict]:
    """Rows for one audience; scope is a plan id (PLAN views), a group id (GROUP views) or NB_DC."""
    spec, L = VIEWS[view], ledger(ctx)
    if spec["scope"] == "PLAN":
        refuse_db_panel(ctx, scope, "FUNDING_TP")
        pids, groups = [scope], []
    elif spec["scope"] == "DC":
        if plan(ctx, scope)["plan_type"] != "DC":
            raise Refusal("NOT_A_DC_PLAN", scope)
        pids, groups = [scope], []
    else:
        pids, groups = list(ctx["groups"][scope]), [scope]
        for pid in pids:
            refuse_db_panel(ctx, pid, "FUNDING_TP")
    ids = []
    for m in spec["metrics"]:
        for b in (spec["bases"] if "{b}" in m else [None]):
            cands = []
            if "{p}" in m:
                cands = [m.replace("{p}", pid).replace("{b}", b or "") for pid in pids]
            elif "{g}" in m:
                cands = [m.replace("{g}", g).replace("{b}", b or "") for g in groups]
            else:
                cands = [m] if m.split(".")[0] in pids else []
            ids += [c for c in cands if c in L and c not in ids]
    return [dict(L[i], view=view, scope=scope) for i in ids]


def check_view_contract(ctx: dict, view: str, rows: list[dict]) -> list[str]:
    spec, L, bad = VIEWS[view], ledger(ctx), []
    for r in rows:
        if not r.get("basis"):
            bad.append(f"BASIS_UNLABELLED {r['id']}")
        elif r["basis"] not in spec["bases"]:
            bad.append(f"BASIS_NOT_IN_CONTRACT {r['id']} {r['basis']}")
        if r["id"] not in L or L[r["id"]]["value"] != r["value"]:
            bad.append(f"NOT_FROM_LEDGER {r['id']}")
        if r.get("as_at") != ctx["dashboard"]["as_at"]:
            bad.append(f"DATE_MISMATCH {r['id']}")
    if spec["scope"] == "PLAN" and len({r["id"].split(".")[0] for r in rows}) > 1:
        bad.append("SCOPE_MORE_THAN_ONE_PLAN")
    return bad


def all_views(ctx: dict) -> dict:
    out = {("TRUSTEE_IRM", "PLAN_A"): build_view(ctx, "TRUSTEE_IRM", "PLAN_A"),
           ("TRUSTEE_IRM", "MLDB"): build_view(ctx, "TRUSTEE_IRM", "MLDB"),
           ("CFO_AUDIT", "MERCIA"): build_view(ctx, "CFO_AUDIT", "MERCIA"),
           ("CFO_AUDIT", "AURELIA"): build_view(ctx, "CFO_AUDIT", "AURELIA"),
           ("TREASURY_LDI", "PLAN_A"): build_view(ctx, "TREASURY_LDI", "PLAN_A"),
           ("DC_GOVERNANCE", "NB_DC"): build_view(ctx, "DC_GOVERNANCE", "NB_DC"),
           ("GROUP_STEERING", "MERCIA"): build_view(ctx, "GROUP_STEERING", "MERCIA"),
           ("GROUP_STEERING", "AURELIA"): build_view(ctx, "GROUP_STEERING", "AURELIA")}
    return out


def cross_view_consistency(ctx: dict) -> dict:
    seen, conflicts, shared = {}, [], set()
    for key, rows in all_views(ctx).items():
        for r in rows:
            if r["id"] in seen:
                shared.add(r["id"])
                if seen[r["id"]] != r["value"]:
                    conflicts.append(r["id"])
            seen[r["id"]] = r["value"]
    return {"facts_shown": len(seen), "shared": sorted(shared), "conflicts": conflicts}


# ------------------------------------------------------------------ tie-out and invariant engine
def tieouts(ctx: dict) -> list[dict]:
    F, out = ledger(ctx), []
    L = {k: v["value"] for k, v in F.items()}

    def tie(tid, desc, lhs, rhs, exact=True):
        ok = (lhs == rhs) if exact else (q2(lhs) == q2(rhs))
        out.append({"id": tid, "description": desc, "lhs": lhs, "rhs": rhs, "ok": ok})

    pa = plan(ctx, "PLAN_A")
    tie("T01", "Plan A assets: IAS 19 card = technical-provisions card", L["PLAN_A.IAS_19.assets"], L["PLAN_A.TECHNICAL_PROVISIONS.assets"])
    tie("T02", "Plan A assets: funding card = sum of asset classes (Ch 11/14)", L["PLAN_A.IAS_19.assets"], L["PLAN_A.ASSETS.classes_total"])
    tie("T03", "Plan A assets: funding card = liquidity tiers (Ch 17)", L["PLAN_A.IAS_19.assets"], L["PLAN_A.LIQ.tiers_total"])
    m = pa["ias19_movement"]
    tie("T04", "Plan A IAS 19 net = assets - DBO = worksheet closing (Ch 16)", L["PLAN_A.IAS_19.net"], dec(m["closing"]))
    tie("T05", "Plan A IAS 19 movement: opening - P&L charge + OCI + contributions = closing",
        dec(m["opening"]) - dec(m["pl_charge"]) + dec(m["oci"]) + dec(m["contributions"]), dec(m["closing"]))
    for pid in ("PLAN_A", "MLDB", "AUK", "ACE"):
        for b in plan(ctx, pid)["bases"]:
            tie(f"T06.{pid}.{b}", f"{pid} {b} ratio = assets / liability", L[f"{pid}.{b}.ratio"],
                L[f"{pid}.{b}.assets"] / L[f"{pid}.{b}.liability"] * HUNDRED)
        h = plan(ctx, pid)["hedge"]
        tie(f"T07.{pid}", f"{pid} hedge ratio = hedged PV01 / liability PV01 ({h['basis']})", L[f"{pid}.HEDGE.ratio"],
            dec(h["hedged_pv01"]) / dec(h["liability_pv01"]) * HUNDRED)
    for g, b in (("MERCIA", "TECHNICAL_PROVISIONS"), ("MERCIA", "IAS_19"), ("AURELIA", "IAS_19")):
        pids = ctx["groups"][g]
        ta = sum((L[f"{p}.{b}.assets"] for p in pids), D(0))
        tl = sum((L[f"{p}.{b}.liability"] for p in pids), D(0))
        tie(f"T08.{g}.{b}", f"{g} {b} group ratio = sum of assets / sum of liabilities", L[f"{g}.{b}.ratio"], ta / tl * HUNDRED)
        tie(f"T09.{g}.{b}", f"{g} {b} gross surplus - gross deficit = net memo (to the penny)",
            L[f"{g}.{b}.gross_surplus"] - L[f"{g}.{b}.gross_deficit"], L[f"{g}.{b}.net_memo"], exact=False)
        tie(f"T10.{g}.{b}", f"{g} {b} group ratio = obligation-weighted mean of plan ratios",
            group_dashboard(ctx, g, b)["obligation_weighted_ratio"], L[f"{g}.{b}.ratio"], exact=False)
    ace = amounts(ctx, "ACE", "IAS_19")
    tie("T11", "ACE translated at the rate dated on its measurement date", ace["fx_date"], ace["measured"])
    tie("T12", "ACE ratio is the same in EUR and GBP at one rate", q2(ace["ratio"]), q2(ratio(ace["assets_local"], ace["liability_local"])))
    hdr = composite_header(ctx, ["PLAN_A", "MLDB", "AUK", "ACE"])
    tie("T13", "composite header status = worst material input across displayed panels", hdr["status"],
        worst_status(r["status"] for r in freshness_rows(ctx, ["PLAN_A", "MLDB", "AUK", "ACE"]) if r["material"] and not r.get("vintage")))
    lq = liquidity(ctx, "PLAN_A")
    tie("T14", "Plan A same-day coverage (+100 bp) = same-day cash / call", L["PLAN_A.LIQ.T0_100.coverage"], lq["T0_100"]["available"] / lq["T0_100"]["obligation"])
    tie("T15", "Plan A five-day coverage (+250 bp) = usable five-day liquidity / call", L["PLAN_A.LIQ.T5_250.coverage"], lq["T5_250"]["available"] / lq["T5_250"]["obligation"])
    unlabelled = [k for k, v in F.items() if not v["basis"]]
    tie("T16", "every ledger fact carries a basis label", len(unlabelled), 0)
    tie("T17", "MLDB assets identical on both bases", L["MLDB.IAS_19.assets"], L["MLDB.TECHNICAL_PROVISIONS.assets"])
    cv = cross_view_consistency(ctx)
    tie("T18", "no figure differs between audience views", len(cv["conflicts"]), 0)
    return out


# ------------------------------------------------------------------ profitable deficit, cross-border (Thought Experiment)
def aurelia_profitable_deficit(ctx: dict) -> dict:
    ace = plan(ctx, "ACE")
    r = ace["returns_eur"]
    actual = dec(r["interest_income"]) + dec(r["excess_return"])
    op_net = dec(ace["opening"]["assets"]) - dec(ace["opening"]["liability"])
    cl_net = dec(ace["bases"]["IAS_19"]["assets"]) - dec(ace["bases"]["IAS_19"]["liability"])
    g = ctx["aurelia_group_movement"]
    return {"ace_actual_return_eur": actual, "ace_surplus_change_eur": cl_net - op_net,
            "ace_surplus_change_gbp": dec(g["ace_closing_gbp"]) - dec(g["ace_opening_gbp"]),
            "group_net_change_gbp": dec(g["closing_net_gbp"]) - dec(g["opening_net_gbp"]),
            "group_contributions_gbp": dec(g["contributions_gbp"]), "ctr_gbp": dec(g["ctr_gbp"]),
            "auk_deficit_closing": -amounts(ctx, "AUK", "IAS_19")["net"]}


# ------------------------------------------------------------------ planted bugs
def bug_a_blended(ctx: dict) -> dict:
    """PLANTED BUG: averages plan ratios and scores lights GREEN=3, AMBER=2, RED=1 into one overall light."""
    score = ctx["rag_policy"]["score"]

    def label(m: D) -> str:
        return "GREEN" if m >= D("2.5") else "AMBER/GREEN" if m >= 2 else "AMBER" if m >= D("1.5") else "RED"

    plans = {}
    for pid in ("PLAN_A", "MLDB", "AUK", "ACE"):
        dims = plan_rag(ctx, pid)
        mean = D(sum(score[v["rating"]] for v in dims.values())) / len(dims)
        plans[pid] = {"mean": mean, "blended": label(mean), "hidden_reds": [k for k, v in dims.items() if v["rating"] == "RED"]}
    three = D(score["GREEN"] + score["GREEN"] + score["RED"]) / 3
    groups = {}
    for g, b in (("MERCIA", "TECHNICAL_PROVISIONS"), ("MERCIA", "IAS_19"), ("AURELIA", "IAS_19")):
        gd = group_dashboard(ctx, g, b)
        groups[f"{g}.{b}"] = {"naive_mean": sum((r["ratio"] for r in gd["plans"]), D(0)) / len(gd["plans"]), "aggregate": gd["ratio"]}
    return {"plans": plans, "three_panel_example": {"mean": three, "blended": label(three)}, "groups": groups,
            "i1": investigation_i1(ctx)}


def bug_b_unlabelled(ctx: dict) -> dict:
    """PLANTED BUG: an IAS 19 funding ratio on the funding panel beside a technical-provisions hedge ratio, unlabelled."""
    L = ledger(ctx)
    L = {k: v["value"] for k, v in L.items()}
    panel = [{"label": "Funding", "value": L["PLAN_A.IAS_19.ratio"], "basis": None},
             {"label": "Hedged", "value": L["PLAN_A.HEDGE.ratio"], "basis": None}]
    h = plan(ctx, "PLAN_A")["hedge"]
    ias_hedge = dec(h["ias19_hedged_pv01"]) / dec(h["ias19_liability_pv01"]) * HUNDRED
    return {"panel": panel, "codes": check_labels(panel),
            "true_pairs": {"TECHNICAL_PROVISIONS": (L["PLAN_A.TECHNICAL_PROVISIONS.ratio"], L["PLAN_A.HEDGE.ratio"]),
                           "IAS_19": (L["PLAN_A.IAS_19.ratio"], ias_hedge)},
            "funded_basis_hedge_tp": dec(h["funded_basis_pct"]),
            "mldb_claim": (dec(plan(ctx, "MLDB")["hedge"]["claimed_pct"]), L["MLDB.HEDGE.ratio"])}


def check_labels(rows: list[dict]) -> list[str]:
    codes = []
    if any(not r.get("basis") for r in rows):
        codes.append("BASIS_UNLABELLED")
    if len({r["basis"] for r in rows if r.get("basis")}) > 1 and not all(r.get("basis") for r in rows):
        codes.append("MIXED_BASIS")
    return codes


def bug_c_header_date(ctx: dict) -> dict:
    """PLANTED BUG: the header is stamped with the gilt-curve date and called current; Aurelia's EUR plan is taken
    from its 31 December 2025 local accounts and translated at the 31 March 2026 rate."""
    claimed = {"text": f"As at {ctx['dashboard']['as_at']} (gilt curve) - all inputs current", "status": "FRESH"}
    true = composite_header(ctx, ["PLAN_A", "MLDB", "AUK", "ACE"])
    wrong_ace = amounts(ctx, "ACE", "IAS_19", source="LOCAL_31_DEC_2025", rate_date=ctx["dashboard"]["as_at"])
    right_ace = amounts(ctx, "ACE", "IAS_19")
    auk = amounts(ctx, "AUK", "IAS_19")
    wrong_ratio = ratio(auk["assets"] + wrong_ace["assets"], auk["liability"] + wrong_ace["liability"])
    return {"claimed": claimed, "true": true, "wrong_ace": wrong_ace, "right_ace": right_ace,
            "surplus_overstatement": wrong_ace["net"] - right_ace["net"], "wrong_group_ratio": wrong_ratio,
            "right_group_ratio": group_dashboard(ctx, "AURELIA", "IAS_19")["ratio"],
            "codes": [c for c in ("FRESHNESS_OVERSTATED" if STATUS_ORDER.index(claimed["status"]) < STATUS_ORDER.index(true["status"]) else None,
                                  "MEASUREMENT_DATE_MISMATCH" if wrong_ace["measured"] != ctx["dashboard"]["as_at"] else None) if c]}


# ------------------------------------------------------------------ acceptance challenge: recompute the weighted aggregate from amounts
def _comp(ctx, pid, basis, **kw):
    if plan(ctx, pid)["plan_type"] == "DC":
        p = plan(ctx, pid)
        return {"plan": pid, "plan_type": "DC", "basis": "DC_POTS", "currency": "GBP", "measured": p["measured"],
                "assets": dec(p["member_funds"]), "liability": dec(p["member_funds"]), "fx_date": None, "converted": True}
    x = amounts(ctx, pid, basis, source=kw.get("source", "CLOSING"), rate_date=kw.get("rate_date"))
    conv = kw.get("converted", True)
    return {"plan": pid, "plan_type": "DB", "basis": basis if kw.get("labelled", True) else None,
            "currency": "GBP" if conv else x["local_currency"], "measured": x["measured"],
            "assets": x["assets"] if conv else x["assets_local"], "liability": x["liability"] if conv else x["liability_local"],
            "fx_date": x["fx_date"], "converted": conv}


def _group_panel(pid_, label, comps, reported, expect, shows_gross=True, shows_extremes=True, headline="RATIO", group=None):
    return {"id": pid_, "label": label, "kind": "GROUP", "group": group, "components": comps, "reported_ratio": q2(reported),
            "shows_gross": shows_gross, "shows_extremes": shows_extremes, "headline": headline, "overall_light": None,
            "header_status": None, "expect": expect}


def panels(ctx: dict) -> list[dict]:
    TP, IAS = "TECHNICAL_PROVISIONS", "IAS_19"
    mt, mi, ai = (group_dashboard(ctx, "MERCIA", TP), group_dashboard(ctx, "MERCIA", IAS), group_dashboard(ctx, "AURELIA", IAS))
    c = lambda *a, **k: _comp(ctx, *a, **k)  # noqa: E731
    i1 = investigation_i1(ctx)
    i1c = [{"plan": p["plan"], "plan_type": "DB", "basis": "ILLUSTRATIVE", "currency": "GBP", "measured": ctx["dashboard"]["as_at"],
            "assets": dec(p["assets"]), "liability": dec(p["liability"]), "fx_date": None, "converted": True} for p in ctx["i1"]["plans"]]
    mean = lambda comps: sum((ratio(x["assets"], x["liability"]) for x in comps), D(0)) / len(comps)  # noqa: E731
    out = []
    comps = [c("PLAN_A", TP), c("MLDB", TP)]
    out.append(_group_panel("P01", "Mercia TP group ratio from amounts, gross deficit and weakest plan shown", comps, mt["ratio"], None, group="MERCIA"))
    out.append(_group_panel("P02", "Mercia TP group ratio as the mean of plan ratios", comps, mean(comps), "AVERAGED_RATIO", group="MERCIA"))
    comps_i = [c("PLAN_A", IAS), c("MLDB", IAS)]
    out.append(_group_panel("P03", "Mercia IAS 19 group ratio, gross surplus and gross deficit shown", comps_i, mi["ratio"], None, group="MERCIA"))
    out.append(_group_panel("P04", "Mercia IAS 19 ratio with MLDB's deficit left off the page", comps_i, mi["ratio"], "GROSS_DEFICIT_HIDDEN", shows_gross=False, group="MERCIA"))
    mix = [c("PLAN_A", IAS), c("MLDB", TP)]
    out.append(_group_panel("P05", "Plan A on IAS 19 added to MLDB on technical provisions", mix,
                            ratio(sum(x["assets"] for x in mix), sum(x["liability"] for x in mix)), "MIXED_BASIS", group="MERCIA"))
    comps_a = [c("AUK", IAS), c("ACE", IAS)]
    out.append(_group_panel("P06", "Aurelia IAS 19 in GBP at the 31 March 2026 rate, AUK deficit shown gross", comps_a, ai["ratio"], None, group="AURELIA"))
    out.append(_group_panel("P07", "Aurelia headline 'fully funded: surplus 802,695.65' netting ACE against AUK", comps_a, ai["ratio"],
                            "NETTED_RING_FENCED_SURPLUS", headline="NET", group="AURELIA"))
    avg = [c("AUK", IAS), c("ACE", IAS, rate_date="AVERAGE")]
    out.append(_group_panel("P08", "Aurelia with ACE translated at the average rate 1.1710", avg,
                            ratio(sum(x["assets"] for x in avg), sum(x["liability"] for x in avg)), "FX_RATE_DATE_MISMATCH", group="AURELIA"))
    loc = [c("AUK", IAS), c("ACE", IAS, source="LOCAL_31_DEC_2025", rate_date=ctx["dashboard"]["as_at"])]
    out.append(_group_panel("P09", "Aurelia with ACE's 31 December 2025 local figures at the 31 March rate", loc,
                            ratio(sum(x["assets"] for x in loc), sum(x["liability"] for x in loc)), "MEASUREMENT_DATE_MISMATCH", group="AURELIA"))
    raw = [c("AUK", IAS), c("ACE", IAS, converted=False)]
    out.append(_group_panel("P10", "Aurelia adding EUR amounts to GBP amounts unconverted", raw,
                            ratio(sum(x["assets"] for x in raw), sum(x["liability"] for x in raw)), "MIXED_CURRENCY", group="AURELIA"))
    out.append(_group_panel("P11", "Investigation I1: 95 / 110 from amounts", i1c, i1["aggregate"], None, group="I1"))
    out.append(_group_panel("P12", "Investigation I1: the naive average of 90% and 50%", i1c, i1["naive_mean"], "AVERAGED_RATIO", group="I1"))
    out.append(_composite_panel(ctx, "P13", "Plan A composite with one blended overall light", overall="AMBER/GREEN", expect="BLENDED_RAG"))
    out.append(_composite_panel(ctx, "P14", "Plan A composite stamped 'all inputs current' on the gilt-curve date", header="FRESH", expect="FRESHNESS_OVERSTATED"))
    nb = [c("AUK", IAS), c("ACE", IAS), c("NB_DC", None)]
    out.append(_group_panel("P15", "League table adding Northbridge DC pots as a 100% funded plan", nb,
                            ratio(sum(x["assets"] for x in nb), sum(x["liability"] for x in nb)), "INAPPLICABLE_DC_PLAN", group="ALL"))
    out.append(_hedge_panel(ctx, "P16", "Aurelia group hedge ratio adding GBP and EUR PV01", "CROSS_CURRENCY_HEDGE_AGGREGATE"))
    out.append(_composite_panel(ctx, "P17", "Plan A 'Funding 107.89% / Hedged 73.31%' with no basis labels", unlabelled=True, expect="BASIS_UNLABELLED"))
    out.append(_composite_panel(ctx, "P18", "Plan A composite: each dimension rated, liquidity RED escalated, stale NAV in the header", expect=None))
    out.append(_group_panel("P19", "Mercia TP group ratio from amounts without the weakest plan", comps, mt["ratio"], "EXTREMES_HIDDEN",
                            shows_extremes=False, group="MERCIA"))
    aw_ = sum((x["assets"] / mt["total_assets"] * ratio(x["assets"], x["liability"]) for x in comps), D(0))
    out.append(_group_panel("P20", "Mercia TP group ratio as an asset-weighted mean of plan ratios", comps, aw_, "RATIO_NOT_RECOMPUTED", group="MERCIA"))
    return out


def _composite_panel(ctx, pid_, label, overall=None, header=None, unlabelled=False, expect=None):
    dims = plan_rag(ctx, "PLAN_A")
    rows = [{"metric": k, "value": v["value"], "basis": None if unlabelled and k in ("FUNDING_TP", "HEDGE") else v["basis"], "rating": v["rating"]}
            for k, v in dims.items()]
    if unlabelled:
        rows[0] = {"metric": "FUNDING", "value": ledger(ctx)["PLAN_A.IAS_19.ratio"]["value"], "basis": None, "rating": "GREEN"}
    return {"id": pid_, "label": label, "kind": "COMPOSITE", "plan": "PLAN_A", "rows": rows, "overall_light": overall,
            "header_status": header or composite_header(ctx, ["PLAN_A"])["status"], "escalations": escalations(ctx, "PLAN_A"), "expect": expect}


def _hedge_panel(ctx, pid_, label, expect):
    comps = []
    for p in ("AUK", "ACE"):
        h = plan(ctx, p)["hedge"]
        comps.append({"plan": p, "currency": h["currency"], "hedged": dec(h["hedged_pv01"]), "liability": dec(h["liability_pv01"])})
    r = dec(ctx["fx"]["rates"][ctx["dashboard"]["as_at"]])
    conv = lambda x, cur: x if cur == "GBP" else to_gbp(x, r)  # noqa: E731
    rep = sum(conv(x["hedged"], x["currency"]) for x in comps) / sum(conv(x["liability"], x["currency"]) for x in comps) * HUNDRED
    return {"id": pid_, "label": label, "kind": "HEDGE_GROUP", "components": comps, "reported_ratio": q2(rep), "expect": expect}


def gate(ctx: dict, p: dict) -> tuple[bool, str | None]:
    """Accept a dashboard panel only if every check passes; return the first failing code."""
    if p["kind"] == "HEDGE_GROUP":
        if len({x["currency"] for x in p["components"]}) > 1:
            return False, "CROSS_CURRENCY_HEDGE_AGGREGATE"
        return True, None
    if p["kind"] == "COMPOSITE":
        if check_labels(p["rows"]):
            return False, check_labels(p["rows"])[0]
        if p["overall_light"] is not None:
            return False, "BLENDED_RAG"
        true = composite_header(ctx, [p["plan"]])["status"]
        if STATUS_ORDER.index(p["header_status"]) < STATUS_ORDER.index(true):
            return False, "FRESHNESS_OVERSTATED"
        reds = {r["metric"] for r in p["rows"] if r["rating"] == "RED"}
        if reds - {e["dimension"] for e in p["escalations"]}:
            return False, "ESCALATION_MISSING"
        return True, None
    comps = p["components"]
    if any(x["plan_type"] == "DC" for x in comps):
        return False, "INAPPLICABLE_DC_PLAN"
    if any(not x["basis"] for x in comps):
        return False, "BASIS_UNLABELLED"
    if len({x["basis"] for x in comps}) > 1:
        return False, "MIXED_BASIS"
    if any(x["currency"] != "GBP" for x in comps):
        return False, "MIXED_CURRENCY"
    if any(x["measured"] != ctx["dashboard"]["as_at"] for x in comps):
        return False, "MEASUREMENT_DATE_MISMATCH"
    if any(x["fx_date"] is not None and x["fx_date"] != x["measured"] for x in comps):
        return False, "FX_RATE_DATE_MISMATCH"
    recomputed = q2(ratio(sum(x["assets"] for x in comps), sum(x["liability"] for x in comps)))
    if p["reported_ratio"] != recomputed:
        mean = q2(sum((ratio(x["assets"], x["liability"]) for x in comps), D(0)) / len(comps))
        return False, "AVERAGED_RATIO" if p["reported_ratio"] == mean else "RATIO_NOT_RECOMPUTED"
    nets = [x["assets"] - x["liability"] for x in comps]
    gd, gs = sum((-n for n in nets if n < 0), D(0)), sum((n for n in nets if n > 0), D(0))
    if gd > 0 and not p["shows_gross"]:
        return False, "GROSS_DEFICIT_HIDDEN"
    if p["headline"] == "NET" and gd > 0 and gs > 0 and not ctx["dashboard"]["offset_right"].get(p["group"], False):
        return False, "NETTED_RING_FENCED_SURPLUS"
    if not p["shows_extremes"]:
        return False, "EXTREMES_HIDDEN"
    return True, None


def naive_check(p: dict) -> bool:
    """The reviewer's shortcut: is the headline between the plan ratios, and is every line populated?"""
    if p["kind"] == "COMPOSITE":
        return all(r["value"] is not None for r in p["rows"])
    if p["kind"] == "HEDGE_GROUP":
        rs = [x["hedged"] / x["liability"] * HUNDRED for x in p["components"]]
    else:
        rs = [ratio(x["assets"], x["liability"]) for x in p["components"]]
    return min(rs) <= p["reported_ratio"] <= max(rs)


def acceptance_challenge(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    res = []
    for p in panels(ctx):
        ok, code = gate(ctx, p)
        res.append({"id": p["id"], "label": p["label"], "accepted": ok, "code": code, "expect": p["expect"],
                    "as_expected": (code == p["expect"]), "naive_accepts": naive_check(p),
                    "reported_ratio": p.get("reported_ratio")})
    return {"results": res, "all_as_expected": all(r["as_expected"] for r in res),
            "accepted": [r["id"] for r in res if r["accepted"]], "refused": [r["id"] for r in res if not r["accepted"]],
            "codes": sorted({r["code"] for r in res if r["code"]}),
            "naive_misjudged": [r["id"] for r in res if r["naive_accepts"] != r["accepted"]]}


# ------------------------------------------------------------------ summary and CLI
def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    ac = acceptance_challenge(ctx)
    return {"fixture": ctx["fixture_id"],
            "mercia_tp": q2(group_dashboard(ctx, "MERCIA", "TECHNICAL_PROVISIONS")["ratio"]),
            "mercia_ias19": q2(group_dashboard(ctx, "MERCIA", "IAS_19")["ratio"]),
            "aurelia_ias19": q2(group_dashboard(ctx, "AURELIA", "IAS_19")["ratio"]),
            "i1": q2(investigation_i1(ctx)["aggregate"]),
            "header": composite_header(ctx, ["PLAN_A", "MLDB", "AUK", "ACE"])["status"],
            "tieouts_ok": all(t["ok"] for t in tieouts(ctx)),
            "accepted": ac["accepted"], "codes": len(ac["codes"]), "naive_misjudged": len(ac["naive_misjudged"])}


def fingerprint(ctx: dict | None = None) -> str:
    return hashlib.sha256(json.dumps(summary(ctx), default=str, sort_keys=True).encode()).hexdigest()[:16]


def main(argv=None) -> int:
    ctx = load()
    for k, v in summary(ctx).items():
        print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
