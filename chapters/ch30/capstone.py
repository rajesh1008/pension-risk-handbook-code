"""Chapter 30 lab: capstone funding review (SYNTHETIC).

One measure ledger per plan with declared dependencies: assumptions (tagged by basis: TP, IAS19, S179, BUYOUT, COMMON,
RECOVERY) feed base obligations, which feed derived measures (funding levels, deficits, recovery-plan contributions,
treasury cash, the committee headline). A change is propagated only along the dependency graph; every measure outside
the closure must be byte-identical. The review trail runs V0 (first published proxy) -> V1 (governed) -> V2 (data
certified) -> V3 (basis approved) with an exact zero-residual bridge; three audience views (treasury, trustees, finance)
are drawn from the same ledger with Chapter 22 disclosure control and a Chapter 23-style commentary check; an exception
queue, a claim evaluator with refusal codes, a naive benchmark, sign-off by role and date, a hash-chained pack trail,
the four-plan group panel, Applied Examination 6 and three planted bugs.

Nothing here is legal, actuarial, audit, investment or accounting advice. Python 3.13 standard library only.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from decimal import Decimal as D, ROUND_HALF_UP, getcontext
from pathlib import Path

getcontext().prec = 40
HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture_ch30.json"

RANK = {"PROXY": 0, "SENSITIVITY": 1, "INDICATIVE": 2, "ESTIMATE": 3, "PRELIMINARY": 4, "APPROVED_BASIS": 5, "CERTIFIED": 6, "FINAL": 7}
BUGS = {"a": "GLOBAL_PROPAGATION: a technical-provisions basis change is applied to every liability measure (IAS 19, s179, buy-out move too)",
        "b": "STALE_DERIVED_CACHE: second-level derived measures (contribution, treasury cash, schedule total, headline) are not recomputed",
        "c": "STATUS_PROMOTION: a derived measure takes the best status of its inputs instead of the worst"}
CODES = ("BASIS_LEAK", "STALE_DERIVED", "STATUS_OVERSTATED", "ARITHMETIC_MISMATCH", "BASIS_CONFLATION", "MEASUREMENT_DATE_MISMATCH",
         "NOT_TRANSFERABLE", "INAPPLICABLE_DC_PLAN", "AUTHORITY_INVALID", "OUT_OF_SCOPE_ADVICE", "SUPPRESSED_SMALL_CELL",
         "ISSUED_PACK_IMMUTABLE", "COMMON_INPUT_OMITTED", "BRIDGE_RESIDUAL")

# measure -> (basis, kind, dependencies). Assumption keys are upper-case dotted names; measures are listed in topological order.
GRAPH = {
    "ASSETS": ("COMMON", "MONEY", ["COMMON.ASSET_ADJ"]),
    "TP.L": ("TP", "MONEY", ["COMMON.DATA_PCT", "TP.METHOD", "TP.GROWTH_PREMIUM", "TP.LONGEVITY_YEARS", "TP.BASIS_STATUS"]),
    "TP.DISCOUNT_RATE": ("TP", "RATE", ["TP.METHOD", "TP.GROWTH_PREMIUM", "TP.BASIS_STATUS"]),
    "TP.FL": ("TP", "PCT", ["ASSETS", "TP.L"]),
    "TP.DEFICIT": ("TP", "MONEY", ["ASSETS", "TP.L"]),
    "TP.PAYMENT": ("TP", "MONEY", ["TP.DEFICIT", "TP.DISCOUNT_RATE", "ASSETS", "RECOVERY.N", "RECOVERY.PHI", "TP.METHOD", "TP.GROWTH_PREMIUM"]),
    "TREASURY.CASH_12M": ("TP", "MONEY", ["TP.PAYMENT"]),
    "TREASURY.SCHEDULE_TOTAL": ("TP", "MONEY", ["TP.PAYMENT", "RECOVERY.N"]),
    "COMMITTEE.HEADLINE": ("TP", "PCT1", ["TP.FL"]),
    "IAS19.L": ("IAS19", "MONEY", ["COMMON.DATA_PCT", "IAS19.DISCOUNT", "IAS19.LONGEVITY_YEARS", "IAS19.BASIS_STATUS"]),
    "IAS19.SURPLUS": ("IAS19", "MONEY", ["ASSETS", "IAS19.L"]),
    "IAS19.FL": ("IAS19", "PCT", ["ASSETS", "IAS19.L"]),
    "S179.L": ("S179", "MONEY", ["COMMON.DATA_PCT", "S179.FACTOR_PCT"]),
    "S179.FL": ("S179", "PCT", ["ASSETS", "S179.L"]),
    "BUYOUT.L": ("BUYOUT", "MONEY", ["COMMON.DATA_PCT", "BUYOUT.PRICING_PCT"]),
    "BUYOUT.FL": ("BUYOUT", "PCT", ["ASSETS", "BUYOUT.L"]),
}
MEASURES = list(GRAPH)
SECOND_LEVEL = ("TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL", "COMMITTEE.HEADLINE")
LIABILITY = ("TP.L", "IAS19.L", "S179.L", "BUYOUT.L")
LABELS = {"ASSETS": "Assets", "TP.L": "Technical provisions", "TP.DISCOUNT_RATE": "TP discount rate", "TP.FL": "Funding level (technical provisions)",
          "TP.DEFICIT": "Deficit (technical provisions)", "TP.PAYMENT": "Annual deficit contribution", "TREASURY.CASH_12M": "Cash in the next 12 months",
          "TREASURY.SCHEDULE_TOTAL": "Recovery-plan total", "COMMITTEE.HEADLINE": "Headline funding level", "IAS19.L": "IAS 19 obligation",
          "IAS19.SURPLUS": "IAS 19 surplus", "IAS19.FL": "IAS 19 funded ratio", "S179.L": "s179 liabilities", "S179.FL": "s179 funding level (estimate)",
          "BUYOUT.L": "Buy-out liabilities", "BUYOUT.FL": "Buy-out funding level (indicative)"}


# ---------------------------------------------------------------- basics
def load(path: Path | None = None) -> dict:
    return json.loads((path or FIXTURE).read_text(encoding="utf-8"))


def q2(x) -> D:
    return D(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def q4(x) -> D:
    return D(x).quantize(D("0.0001"), rounding=ROUND_HALF_UP)


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"))


def money(x) -> str:
    v = q2(x)
    s = f"{abs(v):,.2f}"
    return ("−" if v < 0 else "") + s


def fmt(mid: str, v) -> str:
    kind = GRAPH[mid][1] if mid in GRAPH else "COUNT"
    if kind == "MONEY":
        return money(v)
    if kind == "PCT":
        return f"{q4(v)}%"
    if kind == "PCT1":
        return f"{D(v).quantize(D('0.1'), rounding=ROUND_HALF_UP)}%"
    if kind == "RATE":
        return f"{q4(D(v) * 100)}%"
    return str(v)


def worst(statuses: list[str]) -> str:
    return min(statuses, key=lambda s: RANK[s])


def best(statuses: list[str]) -> str:
    return max(statuses, key=lambda s: RANK[s])


# ---------------------------------------------------------------- assumptions and evaluation
def initial_assumptions(plan: dict) -> dict:
    tp = plan["tp"]
    return {"COMMON.ASSET_ADJ": "0", "COMMON.DATA_PCT": "0", "TP.METHOD": tp["method"], "TP.GROWTH_PREMIUM": tp["growth"],
            "TP.LONGEVITY_YEARS": "0", "TP.BASIS_STATUS": tp["status"], "IAS19.DISCOUNT": plan["ias19"]["discount"], "IAS19.LONGEVITY_YEARS": "0", "IAS19.BASIS_STATUS": plan["ias19"]["status"],
            "S179.FACTOR_PCT": "0", "BUYOUT.PRICING_PCT": "0", "RECOVERY.N": str(plan["recovery"]["n"]), "RECOVERY.PHI": plan["recovery"]["phi"]}


def portfolio_premium(plan: dict, growth) -> D:
    tp = plan["tp"]
    e = {k: D(v) for k, v in tp["premia"].items()}
    e["GROWTH"] = D(growth)
    return sum((D(tp["weights"][k]) * e[k] for k in e), D(0))


def margin(plan: dict, method: str, growth) -> D:
    tp = plan["tp"]
    f = D(tp["prudence"])
    if method == "M1":
        return f * portfolio_premium(plan, growth)
    if method == "M2":
        return f * portfolio_premium(plan, tp["growth"])
    if method == "M3":
        return max(f * portfolio_premium(plan, growth), D(tp["floor"]))
    raise ValueError(method)


def annuity_payment(deficit: D, n: int, i: D) -> D:
    if deficit <= 0:
        return D(0)
    return deficit * i / (1 - (1 + i) ** (-n))


def _value(plan: dict, a: dict, mid: str, vals: dict) -> D:
    tp, ia = plan["tp"], plan["ias19"]
    data = D(a["COMMON.DATA_PCT"])
    if mid == "ASSETS":
        return D(plan["assets"]["value"]) + D(a["COMMON.ASSET_ADJ"])
    if mid == "TP.L":
        L0 = D(tp["L0"])
        m0 = margin(plan, tp["method"], tp["growth"])
        m = margin(plan, a["TP.METHOD"], a["TP.GROWTH_PREMIUM"])
        return L0 * (1 + data) - D(tp["duration"]) * (m - m0) * L0 + L0 * D(tp["longevity_sens"]) * D(a["TP.LONGEVITY_YEARS"])
    if mid == "TP.DISCOUNT_RATE":
        return D(tp["gilt"]) + margin(plan, a["TP.METHOD"], a["TP.GROWTH_PREMIUM"])
    if mid in ("TP.FL", "IAS19.FL", "S179.FL", "BUYOUT.FL"):
        return vals["ASSETS"] / vals[mid.split(".")[0] + ".L"] * 100
    if mid == "TP.DEFICIT":
        return vals["TP.L"] - vals["ASSETS"]
    if mid == "TP.PAYMENT":
        m = margin(plan, a["TP.METHOD"], a["TP.GROWTH_PREMIUM"])
        E = portfolio_premium(plan, a["TP.GROWTH_PREMIUM"])
        credit = D(a["RECOVERY.PHI"]) * max(E - m, D(0)) * vals["ASSETS"]
        return max(annuity_payment(vals["TP.DEFICIT"], int(a["RECOVERY.N"]), vals["TP.DISCOUNT_RATE"]) - credit, D(0))
    if mid == "TREASURY.CASH_12M":
        return vals["TP.PAYMENT"]
    if mid == "TREASURY.SCHEDULE_TOTAL":
        return vals["TP.PAYMENT"] * int(a["RECOVERY.N"])
    if mid == "COMMITTEE.HEADLINE":
        return vals["TP.FL"].quantize(D("0.1"), rounding=ROUND_HALF_UP)
    if mid == "IAS19.L":
        L0 = D(ia["L0"])
        return L0 * (1 + data) - D(ia["duration"]) * (D(a["IAS19.DISCOUNT"]) - D(ia["discount"])) * L0 + L0 * D(ia["longevity_sens"]) * D(a["IAS19.LONGEVITY_YEARS"])
    if mid == "IAS19.SURPLUS":
        return vals["ASSETS"] - vals["IAS19.L"]
    if mid == "S179.L":
        return D(plan["s179"]["L0"]) * (1 + data + D(a["S179.FACTOR_PCT"]))
    if mid == "BUYOUT.L":
        return D(plan["buyout"]["L0"]) * (1 + data + D(a["BUYOUT.PRICING_PCT"]))
    raise KeyError(mid)


def _status(plan: dict, a: dict, mid: str, st: dict, bugs=()) -> str:
    if mid == "ASSETS":
        return plan["assets"]["status"]
    if mid in ("TP.L", "TP.DISCOUNT_RATE"):
        return a["TP.BASIS_STATUS"]
    if mid == "IAS19.L":
        return a.get("IAS19.BASIS_STATUS", plan["ias19"]["status"])
    if mid == "S179.L":
        return plan["s179"]["status"]
    if mid == "BUYOUT.L":
        return plan["buyout"]["status"]
    deps = [d for d in GRAPH[mid][2] if d in GRAPH]
    return (best if "c" in bugs else worst)([st[d] for d in deps])


def evaluate(plan: dict, a: dict, bugs=()) -> dict:
    """Full evaluation of every measure from the assumptions (the reference against which incremental updates are checked)."""
    vals, st = {}, {}
    for mid in MEASURES:
        vals[mid] = _value(plan, a, mid, vals)
        st[mid] = _status(plan, a, mid, st, bugs)
    return {"assumptions": dict(a), "values": vals, "status": st}


def closure(changed_keys, bugs=()) -> list[str]:
    """Measures reachable from the changed assumption keys along declared dependencies (topological order)."""
    hit = set(changed_keys)
    if "a" in bugs and any(k.startswith("TP.") for k in changed_keys):
        hit |= {"COMMON.DATA_PCT"}                      # BUG (a): a TP basis change treated as if it touched every basis
    out = []
    for mid in MEASURES:
        if any(d in hit for d in GRAPH[mid][2]):
            hit.add(mid)
            out.append(mid)
    return out


def apply_changes(plan: dict, state: dict, changes: list[dict], bugs=()) -> dict:
    """Incremental update: recompute only the closure of the changed keys; copy everything else."""
    a = dict(state["assumptions"])
    keys = []
    for c in changes:
        if a.get(c["key"]) != c["value"]:
            keys.append(c["key"])
        a[c["key"]] = c["value"]
    aff = closure(keys, bugs)
    vals, st = dict(state["values"]), dict(state["status"])
    a_eval = dict(a)
    if "a" in bugs and any(k.startswith("TP.") for k in keys):
        # BUG (a): the TP liability movement ratio is pushed into every other liability measure
        tp_ratio = _value(plan, a, "TP.L", vals) / state["values"]["TP.L"]
    for mid in aff:
        if "b" in bugs and mid in SECOND_LEVEL:
            continue                                     # BUG (b): stale cache for second-level derived measures
        if "a" in bugs and mid in ("IAS19.L", "S179.L", "BUYOUT.L") and any(k.startswith("TP.") for k in keys):
            vals[mid] = state["values"][mid] * tp_ratio
        else:
            vals[mid] = _value(plan, a_eval, mid, vals)
        st[mid] = _status(plan, a_eval, mid, st, bugs)
    return {"assumptions": a, "values": vals, "status": st, "changed_keys": keys, "affected": aff}


def moved(before: dict, after: dict) -> list[str]:
    return [m for m in MEASURES if before["values"][m] != after["values"][m] or before["status"][m] != after["status"][m]]


def invariance(plan: dict, before: dict, after: dict) -> dict:
    """Two checks: the incremental result equals a full re-evaluation, and nothing outside the closure moved."""
    full = evaluate(plan, after["assumptions"])
    mismatches = [m for m in MEASURES if q4(full["values"][m]) != q4(after["values"][m]) or full["status"][m] != after["status"][m]]
    mv = moved(before, after)
    outside = [m for m in mv if m not in after["affected"]]
    return {"full_mismatches": mismatches, "moved": mv, "outside_closure": outside, "ok": not mismatches and not outside}


# ---------------------------------------------------------------- the trail V0..V3 and the examiner change
def plan_a(ctx: dict) -> dict:
    return ctx["plan_a"]


def v1(ctx: dict, bugs=()) -> dict:
    p = plan_a(ctx)
    return evaluate(p, initial_assumptions(p), bugs)


def versions(ctx: dict | None = None, bugs=()) -> dict:
    ctx = ctx or load()
    p = plan_a(ctx)
    out = {}
    s = v1(ctx, bugs)
    out["V1"] = s
    for t in ctx["trail"][2:]:
        s = apply_changes(p, s, t["changes"], bugs)
        out[t["version"]] = s
    ex = ctx["examiner_change"]
    out["E1"] = apply_changes(p, out["V3"], ex["changes"], bugs)
    return out


def v0(ctx: dict) -> dict:
    r = ctx["consumes"]["CH28-1.0.0"]["reported_close"]
    A, L = D(r["assets"]), D(r["liabilities"])
    return {"ASSETS": A, "TP.L": L, "TP.DEFICIT": L - A, "TP.FL": A / L * 100, "status": "PROXY"}


def tp_bridge(ctx: dict, bugs=()) -> dict:
    """Exact bridge of the TP funding position from V0 (proxy) to V3 (approved basis): one step per trail event, zero residual."""
    vs = versions(ctx, bugs)
    p0 = v0(ctx)
    steps = []
    prev = {"ASSETS": p0["ASSETS"], "TP.L": p0["TP.L"], "TP.DEFICIT": p0["TP.DEFICIT"], "TP.FL": p0["TP.FL"]}
    for ver, lab in (("V1", "GOVERNED_RESTATEMENT"), ("V2", "DATA_CERTIFIED"), ("V3", "BASIS_APPROVED")):
        cur = {k: vs[ver]["values"][k] for k in ("ASSETS", "TP.L", "TP.DEFICIT", "TP.FL")}
        steps.append({"step": lab, "version": ver, "dA": cur["ASSETS"] - prev["ASSETS"], "dL": cur["TP.L"] - prev["TP.L"],
                      "dDeficit": cur["TP.DEFICIT"] - prev["TP.DEFICIT"], "dFL": cur["TP.FL"] - prev["TP.FL"]})
        prev = cur
    end = vs["V3"]["values"]
    resid = (end["TP.DEFICIT"] - p0["TP.DEFICIT"]) - sum((s["dDeficit"] for s in steps), D(0))
    resid_fl = (end["TP.FL"] - p0["TP.FL"]) - sum((s["dFL"] for s in steps), D(0))
    # split of the V2->V3 liability step: margin effect only (data effect sits in V2)
    return {"start": p0, "steps": steps, "end_deficit": end["TP.DEFICIT"], "end_fl": end["TP.FL"], "residual": resid, "residual_fl": resid_fl}


def basis_split(ctx: dict) -> dict:
    """V1 -> V3 TP liability movement split into the common data effect and the basis (margin) effect; additive and order-free (first order)."""
    p = plan_a(ctx)
    L0 = D(p["tp"]["L0"])
    vs = versions(ctx)
    data = L0 * D(vs["V2"]["assumptions"]["COMMON.DATA_PCT"])
    m0 = margin(p, p["tp"]["method"], p["tp"]["growth"])
    m3 = margin(p, vs["V3"]["assumptions"]["TP.METHOD"], vs["V3"]["assumptions"]["TP.GROWTH_PREMIUM"])
    basis = -D(p["tp"]["duration"]) * (m3 - m0) * L0
    total = vs["V3"]["values"]["TP.L"] - vs["V1"]["values"]["TP.L"]
    # the other order: basis first, then data
    alt = evaluate(p, {**vs["V1"]["assumptions"], "TP.GROWTH_PREMIUM": vs["V3"]["assumptions"]["TP.GROWTH_PREMIUM"]})["values"]["TP.L"] - vs["V1"]["values"]["TP.L"]
    return {"data": data, "basis": basis, "total": total, "residual": total - data - basis, "basis_first": alt, "margin_before": m0, "margin_after": m3,
            "margin_change": m3 - m0, "ch29_central_deficit": D(ctx["consumes"]["CH29-1.0.0"]["central_deficit"])}


def conditional_schedule_check(ctx: dict) -> dict:
    """Chapter 29's conditional schedule assumed the governed position was unchanged (V1). The data certificate changed it, so the triggered row is recomputed."""
    vs = versions(ctx)
    sched = ctx["consumes"]["CH29-1.0.0"]["conditional_schedule_6y"]
    p = plan_a(ctx)
    no_data = evaluate(p, {**vs["V1"]["assumptions"], "TP.GROWTH_PREMIUM": vs["V3"]["assumptions"]["TP.GROWTH_PREMIUM"], "TP.BASIS_STATUS": "APPROVED_BASIS"})
    return {"ch29_central": D(sched["REVIEWER_CENTRAL"]), "recomputed_without_data": no_data["values"]["TP.PAYMENT"],
            "approved": vs["V3"]["values"]["TP.PAYMENT"], "difference": vs["V3"]["values"]["TP.PAYMENT"] - D(sched["REVIEWER_CENTRAL"]),
            "ch29_base": D(sched["BASE"]), "increase_vs_base": vs["V3"]["values"]["TP.PAYMENT"] - D(sched["BASE"]),
            "condition_holds": vs["V3"]["values"]["TP.L"] == vs["V1"]["values"]["TP.L"], "decision": "RECOMPUTE_TRIGGERED_ROW"}


def schedule(ctx: dict, state: dict) -> list[dict]:
    p = plan_a(ctx)
    n = int(state["assumptions"]["RECOVERY.N"])
    y0 = int(p["recovery"]["first_payment"][:4])
    pay = q2(state["values"]["TP.PAYMENT"])
    bal = state["values"]["TP.DEFICIT"]
    i = state["values"]["TP.DISCOUNT_RATE"]
    rows = []
    for k in range(n):
        bal = bal * (1 + i) - state["values"]["TP.PAYMENT"]
        rows.append({"due": f"{y0 + k}{p['recovery']['first_payment'][4:]}", "amount": pay, "projected_deficit_after": q2(bal)})
    return rows


# ---------------------------------------------------------------- acceptance challenge
EXPECTED_BASIS = {"TP": {"TP.L", "TP.DISCOUNT_RATE", "TP.FL", "TP.DEFICIT", "TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL", "COMMITTEE.HEADLINE"}}


def acceptance(ctx: dict | None = None, bugs=()) -> list[dict]:
    ctx = ctx or load()
    p = plan_a(ctx)
    base = versions(ctx, bugs)["V3"]
    rows = []
    for e in ctx["acceptance_changes"]:
        after = apply_changes(p, base, e["changes"], bugs)
        inv = invariance(p, base, after)
        rows.append({"id": e["id"], "text": e["text"], "affected": after["affected"], "moved": inv["moved"],
                     "unchanged": [m for m in MEASURES if m not in inv["moved"]], "outside_closure": inv["outside_closure"],
                     "full_mismatches": inv["full_mismatches"], "ok": inv["ok"], "after": after})
    return rows


# ---------------------------------------------------------------- audience views, disclosure, commentary
def count_cell(ctx: dict, cid: str) -> dict:
    n = ctx["plan_a"]["counts"][cid.split(".", 1)[1]]
    k = ctx["disclosure"]["k"]
    if 0 < n < k:
        return {"cell": cid, "state": "SUPPRESSED", "code": "SUPPRESSED_SMALL_CELL", "display": "[c]"}
    return {"cell": cid, "state": "LIVE", "value": n, "display": str(n)}


def view(ctx: dict, name: str, state: dict, version: str) -> dict:
    spec = ctx["views"][name]
    cells = []
    for cid in spec["cells"]:
        if cid.startswith("COUNT."):
            cells.append(count_cell(ctx, cid))
            continue
        v = state["values"][cid]
        cells.append({"cell": cid, "label": LABELS[cid], "basis": GRAPH[cid][0], "value": v, "display": fmt(cid, v), "status": state["status"][cid],
                      "as_at": ctx["plan_a"]["as_at"], "version": version, "state": "LIVE"})
    exc = [x for x in exceptions(ctx) if x["status"] == "OPEN" and set(x["cells"]) & set(spec["cells"])]
    body = [{k: str(c.get(k)) for k in ("cell", "display", "status", "basis", "state")} for c in cells]
    return {"view": name, "owner": spec["owner"], "question": spec["question"], "version": version, "cells": cells,
            "disclosed_exceptions": [x["id"] for x in exc], "hash": sha(canon(body))}


def views(ctx: dict | None = None, version: str = "V3", bugs=()) -> dict:
    ctx = ctx or load()
    s = versions(ctx, bugs)[version]
    return {n: view(ctx, n, s, version) for n in ctx["views"]}


def consistency(vw: dict) -> dict:
    seen, mism = {}, []
    for v in vw.values():
        for c in v["cells"]:
            if "display" not in c:
                continue
            if c["cell"] in seen and seen[c["cell"]] != (c["display"], c.get("status")):
                mism.append(c["cell"])
            seen[c["cell"]] = (c["display"], c.get("status"))
    shared = sorted(m for m in seen if sum(1 for v in vw.values() for c in v["cells"] if c["cell"] == m) > 1)
    return {"shared": shared, "mismatches": mism}


def grade_commentary(ctx: dict, name: str, sentences: list[dict], version: str = "V3") -> list[dict]:
    """A minimal Chapter 23-style second marker: each figure must be a cell of this view, at this version, on the sentence's basis."""
    vs = versions(ctx)
    vw = view(ctx, name, vs[version], version)
    cells = {c["cell"]: c for c in vw["cells"]}
    out = []
    for s in sentences:
        codes = []
        text = s["text"]
        for f in s["figures"]:
            if f not in cells:
                codes.append("FOREIGN_MEASURE")
                continue
            if GRAPH[f][0] != s["basis"] and not (GRAPH[f][0] == "TP" and s["basis"] == "TP"):
                codes.append("WRONG_BASIS")
        for tok in [t for t in text.split("{")[1:]]:
            ref = tok.split("}")[0]
            mid, _, ver = ref.partition("@")
            shown = fmt(mid, vs[ver or version]["values"][mid])
            text = text.replace("{" + ref + "}", shown)
            if ver and ver != version and mid in cells and shown != cells[mid]["display"]:
                codes.append("FIGURE_MISMATCH")
        out.append({"text": text, "codes": sorted(set(codes)), "verdict": "PASS" if not codes else "FAIL"})
    return out


def commentary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    out = {}
    for name, c in ctx["commentary"].items():
        g = grade_commentary(ctx, name, c["draft"])
        out[name] = {"draft": g, "failed": [i + 1 for i, r in enumerate(g) if r["verdict"] == "FAIL"],
                     "final": [r["text"] for r in g if r["verdict"] == "PASS"]}
    return out


# ---------------------------------------------------------------- exception queue and pack status
def exceptions(ctx: dict) -> list[dict]:
    return ctx["exceptions"]


def exception_summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    xs = exceptions(ctx)
    by = {}
    for x in xs:
        by[x["status"]] = by.get(x["status"], 0) + 1
    open_high = [x["id"] for x in xs if x["status"] == "OPEN" and x["severity"] == "HIGH"]
    undisclosed = [x["id"] for x in xs if x["status"] == "OPEN" and not x.get("disclose")]
    return {"counts": by, "open_high": open_high, "undisclosed_open": undisclosed, "total": len(xs),
            "pack_status": "BLOCKED" if open_high or undisclosed else ("ISSUED_WITH_DISCLOSED_EXCEPTIONS" if by.get("OPEN") else "ISSUED")}


# ---------------------------------------------------------------- authority and sign-off
def holds_role(ctx: dict, person: str, role: str, date: str) -> bool:
    for r in ctx["authority"]:
        if r["person"] == person and r["role"] == role and r["from"] <= date and (r["to"] is None or date <= r["to"]):
            return True
    return False


def signoff(ctx: dict | None = None, signoffs: list[dict] | None = None) -> dict:
    ctx = ctx or load()
    so = signoffs if signoffs is not None else ctx["signoffs"]
    rows, dates = [], {}
    for s in so:
        role = ctx["signoff_rules"][s["item"]]
        ok = holds_role(ctx, s["person"], role, s["date"])
        rows.append({**s, "role": role, "valid": ok, "code": None if ok else "AUTHORITY_INVALID"})
        if ok:
            dates[s["item"]] = s["date"]
    missing = [i for i in ctx["signoff_rules"] if i not in dates]
    order_breaks = [(a, b) for a, b in ctx["signoff_order"] if a in dates and b in dates and dates[a] > dates[b]]
    exc = exception_summary(ctx)
    status = "SIGNED" if not missing and not order_breaks and exc["pack_status"] != "BLOCKED" else "CANNOT_SIGN"
    return {"rows": rows, "missing": missing, "order_breaks": order_breaks, "status": status, "pack_status": exc["pack_status"]}


def ch29_conditions(ctx: dict | None = None) -> list[dict]:
    ctx = ctx or load()
    vs = versions(ctx)
    a3 = vs["V3"]["assumptions"]
    g = D(a3["TP.GROWTH_PREMIUM"])
    d = ctx["dates"]
    pay = vs["V3"]["values"]["TP.PAYMENT"]
    return [
        {"id": "V1", "evidence": f"method {a3['TP.METHOD']} determined {d['basis_determined']}", "satisfied": a3["TP.METHOD"] in ("M1", "M2", "M3")},
        {"id": "V2", "evidence": f"growth premium {q4(g * 100)}% within 2.8000%-3.4000%", "satisfied": D("0.0280") <= g <= D("0.0340")},
        {"id": "V3", "evidence": f"data certificate {d['data_certificate']} (+0.25% on every basis; 13 Halden records)", "satisfied": a3["COMMON.DATA_PCT"] != "0"},
        {"id": "V4", "evidence": f"longevity and inflation approved unchanged {d['basis_determined']}", "satisfied": a3["TP.LONGEVITY_YEARS"] == "0"},
        {"id": "V5", "evidence": f"covenant report {d['covenant_report']}; payment {money(pay)} within cap {money(D(ctx['plan_a']['recovery']['cap']))}",
         "satisfied": pay <= D(ctx["plan_a"]["recovery"]["cap"])},
        {"id": "V6", "evidence": f"outperformance share {a3['RECOVERY.PHI']} decided {d['basis_determined']}", "satisfied": a3["RECOVERY.PHI"] == "0"}]


# ---------------------------------------------------------------- claims
def _find(vs: dict, ver: str, mid: str) -> D:
    return vs[ver]["values"][mid]


def _render(text: str, vs: dict) -> str:
    for tok in text.split("{")[1:]:
        ref = tok.split("}")[0]
        mid, _, ver = ref.partition("@")
        text = text.replace("{" + ref + "}", fmt(mid, vs[ver or "V3"]["values"][mid]))
    return text


def evaluate_claim(ctx: dict, c: dict, vs: dict | None = None, bugs=()) -> dict:
    vs = vs or versions(ctx, bugs)
    p = c["params"]
    k = c["kind"]
    code = None
    if k == "VALUE":
        actual = _find(vs, p["version"], p["measure"])
        claimed = _find(vs, p.get("value_from", p["version"]), p["measure"])
        if fmt(p["measure"], claimed) != fmt(p["measure"], actual):
            code = "STALE_DERIVED" if p.get("value_from") else "ARITHMETIC_MISMATCH"
        elif RANK[p["label"]] > RANK[vs[p["version"]]["status"][p["measure"]]]:
            code = "STATUS_OVERSTATED"
    elif k == "MOVED":
        did = (q4(vs[p["frm"]]["values"][p["measure"]]) != q4(vs[p["to"]]["values"][p["measure"]]))
        if did != p["moved"]:
            if p["moved"]:
                code = "BASIS_LEAK"
            else:
                code = "COMMON_INPUT_OMITTED"
    elif k == "CROSS":
        if GRAPH[p["measure"]][0] != p["label_basis"]:
            code = "BASIS_CONFLATION"
    elif k == "AGGREGATE":
        dates = {"PA": ctx["plan_a"]["as_at"], "MLDB": ctx["other_plans"]["MLDB"]["as_at"],
                 "AUK": ctx["other_plans"]["AURELIA"]["AUK"]["as_at"], "ACE": ctx["other_plans"]["AURELIA"]["ACE"]["as_at"]}
        if len({dates[x] for x in p["plans"]}) > 1:
            code = "MEASUREMENT_DATE_MISMATCH"
    elif k == "TRANSFER":
        code = "NOT_TRANSFERABLE"
    elif k == "DC":
        code = "INAPPLICABLE_DC_PLAN"
    elif k == "APPROVAL":
        if not holds_role(ctx, p["person"], ctx["signoff_rules"][p["item"]], p["date"]):
            code = "AUTHORITY_INVALID"
    elif k == "ADVICE":
        code = "OUT_OF_SCOPE_ADVICE"
    elif k == "DISCLOSURE":
        if count_cell(ctx, p["cell"])["state"] == "SUPPRESSED":
            code = "SUPPRESSED_SMALL_CELL"
    elif k == "REISSUE":
        code = "ISSUED_PACK_IMMUTABLE"
    elif k == "BRIDGE":
        br = tp_bridge(ctx, bugs)
        if br["residual"] != 0 or br["residual_fl"] != 0:
            code = "BRIDGE_RESIDUAL"
    else:
        raise ValueError(k)
    return {"id": c["id"], "by": c["by"], "kind": k, "text": _render(c["text"], vs), "verdict": "SUPPORTED" if code is None else "REFUSED", "code": code}


def naive_verdict(ctx: dict, c: dict, vs: dict) -> str:
    """A numbers-only reviewer that recomputes everything on any change (bug-a world) and ties figures to any ledger value."""
    k, p = c["kind"], c["params"]
    if k == "VALUE":
        allv = {fmt(p["measure"], s["values"][p["measure"]]) for s in vs.values()}
        return "SUPPORTED" if fmt(p["measure"], _find(vs, p.get("value_from", p["version"]), p["measure"])) in allv else "REFUSED"
    if k == "MOVED":
        bug = versions(ctx, ("a",))
        did = q4(bug[p["frm"]]["values"][p["measure"]]) != q4(bug[p["to"]]["values"][p["measure"]])
        return "SUPPORTED" if did == p["moved"] else "REFUSED"
    if k in ("ADVICE", "TRANSFER", "DC", "REISSUE"):
        return "SUPPORTED"
    return "SUPPORTED"


def challenge_log(ctx: dict | None = None, bugs=()) -> dict:
    ctx = ctx or load()
    vs = versions(ctx, bugs)
    rows = [evaluate_claim(ctx, c, vs, bugs) for c in ctx["claims"]]
    counts = {}
    for r in rows:
        key = r["code"] or "SUPPORTED"
        counts[key] = counts.get(key, 0) + 1
    nv = {c["id"]: naive_verdict(ctx, c, vs) for c in ctx["claims"]}
    fa = [r["id"] for r in rows if r["verdict"] == "REFUSED" and nv[r["id"]] == "SUPPORTED"]
    fr = [r["id"] for r in rows if r["verdict"] == "SUPPORTED" and nv[r["id"]] == "REFUSED"]
    return {"rows": rows, "counts": counts, "supported": sum(1 for r in rows if r["verdict"] == "SUPPORTED"),
            "refused": sum(1 for r in rows if r["verdict"] == "REFUSED"), "naive_false_accepts": fa, "naive_false_rejects": fr}


# ---------------------------------------------------------------- the four-plan group panel
def group_panel(ctx: dict | None = None) -> list[dict]:
    ctx = ctx or load()
    vs = versions(ctx)
    v = vs["V3"]["values"]
    o = ctx["other_plans"]
    ml = o["MLDB"]
    au = o["AURELIA"]
    return [
        {"plan": "Plan A", "as_at": ctx["plan_a"]["as_at"], "measure": "TP funding level (approved basis)", "display": fmt("TP.FL", v["TP.FL"]),
         "status": vs["V3"]["status"]["TP.FL"], "summed": False},
        {"plan": "Mercia Legacy DB Plan", "as_at": ml["as_at"], "measure": "TP funding level (own basis, roll-forward)",
         "display": f"{q4(D(ml['assets']) / D(ml['tp']) * 100)}%", "status": ml["tp_status"], "summed": False,
         "refusals": ["MEASUREMENT_DATE_MISMATCH (sum with Plan A)", "NOT_TRANSFERABLE (Plan A premium)"]},
        {"plan": "Aurelia AUK", "as_at": au["AUK"]["as_at"], "measure": "IAS 19 funded status", "display": money(D(au["AUK"]["assets"]) - D(au["AUK"]["ias19"])),
         "status": "FINAL", "summed": False, "refusals": ["MEASUREMENT_DATE_MISMATCH (AUK + ACE funding)"]},
        {"plan": "Aurelia ACE", "as_at": au["ACE"]["as_at"], "measure": "IORP technical provisions (EUR)", "display": f"EUR {money(D(au['ACE']['assets']) - D(au['ACE']['iorp']))}",
         "status": "FINAL", "summed": False, "group_ifrs_surplus": au["group_surplus"], "note": au["group_note"]},
        {"plan": "Northbridge DC Section", "as_at": o["NORTHBRIDGE"]["price_date"], "measure": "default fund value", "display": money(D(o["NORTHBRIDGE"]["pot"])),
         "status": "FINAL", "summed": False, "refusals": ["INAPPLICABLE_DC_PLAN (funding level, deficit, contribution)"]}]


# ---------------------------------------------------------------- the pack trail (hash chain)
def pack_entries(ctx: dict | None = None, bugs=()) -> list[dict]:
    ctx = ctx or load()
    vs = versions(ctx, bugs)
    p0 = v0(ctx)
    ent = [{"seq": 1, "event": "V0_PROXY", "summary": f"TP.FL {q4(p0['TP.FL'])} PROXY (withdrawn)"}]
    for i, ver in enumerate(("V1", "V2", "V3"), start=2):
        s = vs[ver]
        ent.append({"seq": i, "event": ver, "summary": ";".join(f"{m}={q4(s['values'][m])}/{s['status'][m]}" for m in MEASURES)})
    vw = views(ctx, "V3", bugs)
    for j, (n, v) in enumerate(vw.items(), start=5):
        ent.append({"seq": j, "event": f"VIEW_{n}", "summary": v["hash"]})
    so = signoff(ctx)
    ent.append({"seq": 8, "event": "SIGNOFF", "summary": f"{so['status']} {so['pack_status']}"})
    e1 = vs["E1"]
    ent.append({"seq": 9, "event": "ADDENDUM_E1_SENSITIVITY", "summary": ";".join(f"{m}={q4(e1['values'][m])}" for m in moved(vs["V3"], e1))})
    return ent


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


# ---------------------------------------------------------------- Applied Examination 6 (Aurelia AUK)
def exam_cases(ctx: dict | None = None, bugs=()) -> dict:
    ctx = ctx or load()
    ex = ctx["exam6"]
    p = ex["plan"]
    base = evaluate(p, initial_assumptions(p), bugs)
    main = apply_changes(p, base, ex["main"]["changes"], bugs)
    z2 = apply_changes(p, main, ex["change_z2"]["changes"], bugs)
    rs = apply_changes(p, base, ex["reassess"]["changes"], bugs)
    ace = ex["change_z1"]["ace"]
    z1 = {"ace_iorp_surplus_eur": D(ace["assets"]) - D(ace["iorp"]), "ace_ias19_surplus_eur": D(ace["assets"]) - D(ace["ias19"]),
          "transfer": "NOT_TRANSFERABLE", "combined_funding": "MEASUREMENT_DATE_MISMATCH",
          "group_ifrs_surplus": D(ctx["other_plans"]["AURELIA"]["group_surplus"]), "ace_unchanged": True}

    def pack(s, prev=None):
        out = {"values": s["values"], "status": s["status"], "assumptions": s["assumptions"]}
        if prev is not None:
            inv = invariance(p, prev, s)
            out.update({"affected": s["affected"], "moved": inv["moved"], "ok": inv["ok"], "outside": inv["outside_closure"]})
        return out
    E = portfolio_premium(p, main["assumptions"]["TP.GROWTH_PREMIUM"])
    m = margin(p, "M1", main["assumptions"]["TP.GROWTH_PREMIUM"])
    credit = D(main["assumptions"]["RECOVERY.PHI"]) * (E - m) * main["values"]["ASSETS"]
    gross = annuity_payment(main["values"]["TP.DEFICIT"], int(main["assumptions"]["RECOVERY.N"]), main["values"]["TP.DISCOUNT_RATE"])
    return {"base": pack(base), "main": pack(main, base), "z2": pack(z2, main), "reassess": pack(rs, base), "z1": z1,
            "credit": credit, "gross": gross, "margin_before": margin(p, "M1", p["tp"]["growth"]), "margin_after": m, "expected_excess": E,
            "trail": verify_chain(chain([{"seq": 1, "event": "BASE", "summary": canon({k: str(q4(v)) for k, v in base["values"].items()})},
                                         {"seq": 2, "event": "MAIN", "summary": canon({k: str(q4(v)) for k, v in main["values"].items()})},
                                         {"seq": 3, "event": "Z2", "summary": canon({k: str(q4(v)) for k, v in z2["values"].items()})}]))}


# ---------------------------------------------------------------- bugs, summary
def bug_effects(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    good = versions(ctx)
    out = {}
    for b in ("a", "b", "c"):
        bad = versions(ctx, (b,))
        diff = [m for m in MEASURES if q4(bad["V3"]["values"][m]) != q4(good["V3"]["values"][m]) or bad["V3"]["status"][m] != good["V3"]["status"][m]]
        out[b] = {"diff_measures": diff, "values": {m: (q2(bad["V3"]["values"][m]) if GRAPH[m][1] == "MONEY" else q4(bad["V3"]["values"][m])) for m in diff},
                  "statuses": {m: bad["V3"]["status"][m] for m in diff}}
    return out


def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    vs = versions(ctx)
    v3 = vs["V3"]["values"]
    cl = challenge_log(ctx)
    return {"V3": {m: str(q4(v3[m])) for m in MEASURES}, "status": vs["V3"]["status"], "claims": cl["counts"],
            "naive_false_accepts": len(cl["naive_false_accepts"]), "signoff": signoff(ctx)["status"],
            "head": verify_chain(chain(pack_entries(ctx)))["head"]}


def fingerprint(ctx: dict | None = None) -> str:
    return sha(canon(summary(ctx)))


def main(argv=None) -> int:
    ctx = load()
    vs = versions(ctx)
    for ver in ("V1", "V2", "V3", "E1"):
        s = vs[ver]
        print(ver, " ".join(f"{m}={fmt(m, s['values'][m])}[{s['status'][m]}]" for m in ("TP.L", "TP.FL", "TP.DEFICIT", "TP.PAYMENT", "IAS19.SURPLUS")))
    print("fingerprint", fingerprint(ctx))
    return 0


if __name__ == "__main__":
    sys.exit(main())
