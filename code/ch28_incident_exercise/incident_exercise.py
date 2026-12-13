#!/usr/bin/env python3
"""Chapter 28 lab: incident exercise — a false funding improvement around a business transfer (SYNTHETIC).

Mercia Staff Plan A's 30 September 2026 funding panel reported a gain. The lab rebuilds the quarter from evidence:
the custodian path and time-weighted return with every external flow; technical-provisions roll-forward for Plan A
and for the thirteen Halden members taken on by bulk transfer on 1 September; the in-specie euro tranche in transit
at the quarter end (price and exchange-rate legs); the governed asset measure at both ends; the reconciliation from
the reported ratio to the governed ratio; a funding bridge with zero residual; the manager-credit test; the
acceptance challenge (distinguish a contribution posted next period from a return surprise) against a naive
residual-is-return rule; incident triage, escalation, circuit breaker and addendum discipline (Chapters 24-25);
small-cell disclosure control on Halden tables (Chapter 22); regulatory-reporting assessments (payment failures,
breach of law, personal-data breach, bulk-transfer conditions, bank incident reporting) with deadlines; a tabletop
replay with injects and an after-action evaluation; a hash-chained investigation trace; the internal audit findings
check; and three planted bugs:
  (a) flows as return: transfer and contribution receipts coded INCOME or INTERNAL_TRANSFER are treated as return;
  (b) inconsistent denominator: transferred assets are counted while the transferred liabilities are not;
  (c) transit at agreed value: in-transit units are carried at the agreed sterling value, not closing price and rate.
Nothing here is legal, actuarial, tax, accounting or data-protection advice. Python 3.13 standard library only.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture_ch28.json"
sys.path.insert(0, str(HERE.parent))

VERDICTS = ("TRANSFER_IN_FLOW", "TRANSFER_IN_TRANSIT", "FX_TRANSLATION", "BENEFIT_TIMING", "CONTRIBUTION_NEXT_PERIOD",
            "CONTRIBUTION_IN_PERIOD", "RETURN_SURPRISE", "MEMBERSHIP_EXPERIENCE", "INCONSISTENT_DENOMINATOR",
            "ASSET_MEASURE_MISMATCH", "BASIS_MISMATCH", "INAPPLICABLE_DC_PLAN", "PERIOD_MISMATCH", "UNEXPLAINED_HOLD", "NO_MOVEMENT")
NON_EXTERNAL_CODES = ("INCOME", "INTERNAL_TRANSFER", "ADJUSTMENT", "MARKET", "MANAGER_ESTIMATE")
WINDOWS = {"Q2": ("2026-07-01", "2026-09-30"), "OCT": ("2026-10-01", "2026-10-23")}
BRIDGE_ORDER = ("CONTRIBUTIONS", "BENEFITS", "INVESTMENT_RETURN", "INTEREST", "SERVICE", "MEMBERSHIP", "YIELD",
                "TRANSFER_IN", "STRAIN_CONTRIBUTION", "TRANSIT_REVALUATION", "HALDEN_ROLL")
REC_ORDER = ("DENOMINATOR_HALDEN", "TRANSIT_REVALUE", "RECEIVABLES", "PAYROLL_CASH")


# ------------------------------------------------------------------ basics
def load(path: Path | None = None) -> dict:
    with open(path or FIXTURE, encoding="utf-8") as fh:
        fx = json.load(fh)
    fx["_hol"] = set(fx["holidays"])
    fx["_items"] = {i["id"]: i for i in fx["items"]}
    fx["_ev"] = {e["id"]: e for e in fx["evidence"]}
    return fx


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def q2(x: D) -> D:
    return x.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def q4(x: D) -> D:
    return x.quantize(D("0.0001"), rounding=ROUND_HALF_UP)


def pct(a: D, l: D) -> D:
    return q4(a / l * 100)


def d(s: str) -> date:
    return date.fromisoformat(s[:10])


def days(a: str, b: str) -> int:
    return (d(b) - d(a)).days


def is_bday(ctx: dict, x: date) -> bool:
    return x.weekday() < 5 and x.isoformat() not in ctx["_hol"]


def add_bdays(ctx: dict, iso: str, n: int) -> str:
    x = d(iso)
    while n:
        x += timedelta(days=1)
        if is_bday(ctx, x):
            n -= 1
    return x.isoformat()


def next_bday(ctx: dict, iso: str) -> str:
    return add_bdays(ctx, iso, 1)


def minutes(a: str, b: str) -> int:
    return int((datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() // 60)


def add_months(iso: str, n: int) -> str:
    x = d(iso)
    m = x.month - 1 + n
    y, m = x.year + m // 12, m % 12 + 1
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
    return date(y, m, min(x.day, last)).isoformat()


def window_of(iso: str) -> str | None:
    for k, (a, b) in WINDOWS.items():
        if a <= iso[:10] <= b:
            return k
    return "Q1" if iso[:10] <= "2026-06-30" else None


# ------------------------------------------------------------------ assets
def custodian_path(ctx: dict, bugs=()) -> dict:
    """Segment-by-segment custodian values, TWR and benchmark. Bug (a) treats flows coded INCOME as return."""
    v = D(ctx["plan_a"]["opening"]["custodian"])
    rows, twr, bench, naive, value_added = [], D(1), D(1), D(1), D(0)
    for s in ctx["segments"]:
        r, b, f = D(s["r"]), D(s["b"]), s["flow"]
        pre = q2(v * (1 + r))
        amt = D(f["amount"])
        post = pre + amt
        income_coded = f["coded_as"] in ("INCOME",)
        naive_r = (pre + amt) / v - 1 if income_coded else r
        rows.append({"end": s["end"], "start": v, "r": r, "b": b, "pre_flow": pre, "flow": amt, "flow_type": f["type"], "coded_as": f["coded_as"], "post_flow": post,
                     "naive_r": naive_r, "value_added": q2(v * (r - b))})
        twr *= 1 + (naive_r if "a" in bugs else r)
        bench *= 1 + b
        naive *= 1 + naive_r
        value_added += q2(v * (r - b))
        v = post
    flows = sum((x["flow"] for x in rows), D(0))
    ret = v - D(ctx["plan_a"]["opening"]["custodian"]) - flows
    return {"rows": rows, "close": v, "twr": twr - 1, "benchmark": bench - 1, "naive_twr": naive - 1, "flows": flows, "return_money": ret,
            "value_added": value_added}


def transit(ctx: dict, bugs=()) -> dict:
    t = ctx["halden"]["tranches"]["in_specie"]
    u, p0, p1, r0, r1 = D(t["units"]), D(t["agreed_price_eur"]), D(t["close_price_eur"]), D(t["agreed_rate_eur_per_gbp"]), D(t["close_rate_eur_per_gbp"])
    pc, rc = D(t["credit_day_price_eur"]), D(t["credit_day_rate_eur_per_gbp"])
    agreed = q2(u * p0 / r0)
    close = agreed if "c" in bugs else q2(u * p1 / r1)
    price = D(0) if "c" in bugs else q2(u * (p1 - p0) / r0)
    fxl = close - agreed - price
    credit = q2(u * pc / rc)
    oct_rate = q2(u * p1 / rc) - q2(u * p1 / r1)
    oct_price = credit - q2(u * p1 / rc)
    return {"units": u, "eur_agreed": u * p0, "eur_close": u * p1, "agreed_gbp": agreed, "close_gbp": close, "price_effect": price, "fx_effect": fxl,
            "change": close - agreed, "credit_gbp": credit, "oct_rate_effect": oct_rate, "oct_price_effect": oct_price}


def tv_total(ctx: dict) -> D:
    return sum((D(m["tv"]) for m in ctx["halden"]["members"]), D(0))


# ------------------------------------------------------------------ liabilities
def plan_a_liabilities(ctx: dict) -> dict:
    pa, close = ctx["plan_a"], ctx["period"]["close"]
    L0, i, n = D(pa["liabilities_open"]), D(pa["quarterly_interest"]), D(ctx["period"]["days"])
    interest = L0 * i
    bens = [(b["date"], -D(b["amount"])) for b in ctx["member_benefits"]]
    deaths = [(x["date"], D(x["release"]) + D(x["spouse"])) for x in ctx["deaths"]]
    for dt, a in bens + deaths:
        interest += a * i * D(days(dt, close)) / n
    service = D(pa["service_quarter"])
    interest += service * i / 2
    interest = q2(interest)
    benefits = sum((a for _, a in bens), D(0))
    membership = sum((a for _, a in deaths), D(0))
    pre = L0 + interest + service + benefits + membership
    dy = sum((D(y["change"]) for y in ctx["yields"]), D(0))
    yld = q2(-D(pa["duration"]) * dy * pre)
    return {"open": L0, "interest": interest, "service": service, "benefits": benefits, "membership": membership, "pre_yield": pre,
            "yield_change": dy, "yield": yld, "close": pre + yld}


def halden_liabilities(ctx: dict, members: list | None = None) -> dict:
    h, pa, close = ctx["halden"], ctx["plan_a"], ctx["period"]["close"]
    mem = h["members"] if members is None else members
    H0 = sum((D(m["pa_tp"]) for m in mem), D(0))
    i, n = D(pa["quarterly_interest"]), D(ctx["period"]["days"])
    interest = q2(H0 * i * D(days(h["completion"], close)) / n)
    service = D(h["service_september"])
    pre = H0 + interest + service
    dy = sum((D(y["change"]) for y in ctx["yields"] if y["from"] >= h["completion"]), D(0))
    yld = q2(-D(pa["duration"]) * dy * pre)
    return {"members": len(mem), "at_completion": H0, "interest": interest, "service": service, "yield": yld, "roll": interest + service + yld, "close": pre + yld}


# ------------------------------------------------------------------ positions
def positions(ctx: dict, bugs=()) -> dict:
    op = ctx["plan_a"]["opening"]
    cp = custodian_path(ctx, bugs)
    tr = transit(ctx, bugs)
    la, hl = plan_a_liabilities(ctx), halden_liabilities(ctx)
    strain = D(ctx["halden"]["strain_contribution"]["amount"])
    sep = next(c for c in ctx["contributions"] if c["month"] == "2026-09")
    sep_recv = D(sep["employer"]) + D(sep["member"])
    payroll = D(ctx["member_benefit_after_close"]["amount"])
    pub_a = D(op["custodian"])
    gov_open_a = pub_a + D(op["payroll_cash"]) + D(op["contributions_receivable"])
    rep_a = cp["close"] + transit(ctx)["agreed_gbp"]
    rep_l = la["close"]
    gov_a = cp["close"] + payroll + sep_recv + strain + tr["close_gbp"]
    gov_l = la["close"] + (D(0) if "b" in bugs else hl["close"])
    L0 = la["open"]
    return {"published_open": {"assets": pub_a, "liabilities": L0, "ratio": pct(pub_a, L0), "measure": "CUSTODIAN"},
            "governed_open": {"assets": gov_open_a, "liabilities": L0, "ratio": pct(gov_open_a, L0), "measure": "GOVERNED"},
            "reported_close": {"assets": rep_a, "liabilities": rep_l, "ratio": pct(rep_a, rep_l), "measure": "CUSTODIAN+RECEIVABLE"},
            "governed_close": {"assets": gov_a, "liabilities": gov_l, "ratio": pct(gov_a, gov_l), "measure": "GOVERNED"},
            "components": {"custodian_close": cp["close"], "payroll_cash": payroll, "sep_contributions": sep_recv, "strain": strain, "transit": tr["close_gbp"],
                           "plan_a_l": la["close"], "halden_l": hl["close"]}}


def reconcile_reported(ctx: dict, bugs=()) -> dict:
    """Reported 30 Sep ratio to governed 30 Sep ratio by sequential substitution in REC_ORDER (zero residual by construction, checked)."""
    p = positions(ctx, bugs)
    c = p["components"]
    tr0, tr = transit(ctx), transit(ctx, bugs)
    A, L = p["reported_close"]["assets"], p["reported_close"]["liabilities"]
    steps, r0 = [], A / L * 100
    deltas = {"DENOMINATOR_HALDEN": (D(0), D(0) if "b" in bugs else c["halden_l"]), "TRANSIT_REVALUE": (tr["close_gbp"] - tr0["agreed_gbp"], D(0)),
              "RECEIVABLES": (c["sep_contributions"] + c["strain"], D(0)), "PAYROLL_CASH": (c["payroll_cash"], D(0))}
    for k in REC_ORDER:
        da, dl = deltas[k]
        A, L = A + da, L + dl
        r1 = A / L * 100
        steps.append({"step": k, "assets": da, "liabilities": dl, "pp": q4(r1 - r0)})
        r0 = r1
    resid = q4(r0) - p["governed_close"]["ratio"]
    return {"from": p["reported_close"]["ratio"], "to": p["governed_close"]["ratio"], "steps": steps, "sum_pp": sum((s["pp"] for s in steps), D(0)), "residual": resid}


def opening_restatement(ctx: dict) -> dict:
    p = positions(ctx)
    return {"published": p["published_open"]["ratio"], "governed": p["governed_open"]["ratio"],
            "payroll_cash": D(ctx["plan_a"]["opening"]["payroll_cash"]), "receivable": D(ctx["plan_a"]["opening"]["contributions_receivable"]),
            "pp": p["governed_open"]["ratio"] - p["published_open"]["ratio"]}


def funding_bridge(ctx: dict, bugs=()) -> dict:
    p, cp, tr, la, hl = positions(ctx, bugs), custodian_path(ctx, bugs), transit(ctx, bugs), plan_a_liabilities(ctx), halden_liabilities(ctx)
    contrib = sum((D(c["employer"]) + D(c["member"]) for c in ctx["contributions"] if c["month"] in ("2026-07", "2026-08", "2026-09")), D(0))
    benefits = -sum((D(b["amount"]) for b in ctx["member_benefits"]), D(0))
    tv = transit(ctx)["agreed_gbp"] + D(ctx["halden"]["tranches"]["cash"]["amount"])
    items = {"CONTRIBUTIONS": (contrib, D(0)), "BENEFITS": (benefits, benefits), "INVESTMENT_RETURN": (cp["return_money"], D(0)),
             "INTEREST": (D(0), la["interest"]), "SERVICE": (D(0), la["service"]), "MEMBERSHIP": (D(0), la["membership"]), "YIELD": (D(0), la["yield"]),
             "TRANSFER_IN": (tv, D(0) if "b" in bugs else hl["at_completion"]), "STRAIN_CONTRIBUTION": (D(ctx["halden"]["strain_contribution"]["amount"]), D(0)),
             "TRANSIT_REVALUATION": (tr["close_gbp"] - transit(ctx)["agreed_gbp"], D(0)), "HALDEN_ROLL": (D(0), D(0) if "b" in bugs else hl["roll"])}
    A, L = p["governed_open"]["assets"], p["governed_open"]["liabilities"]
    rows, r0 = [], A / L * 100
    for k in BRIDGE_ORDER:
        da, dl = items[k]
        A, L = A + da, L + dl
        r1 = A / L * 100
        rows.append({"item": k, "asset": da, "liability": dl, "surplus": da - dl, "pp": q4(r1 - r0)})
        r0 = r1
    s_open = p["governed_open"]["assets"] - p["governed_open"]["liabilities"]
    s_close = p["governed_close"]["assets"] - p["governed_close"]["liabilities"]
    return {"rows": rows, "surplus_open": s_open, "surplus_close": s_close, "money_residual": s_close - s_open - sum((r["surplus"] for r in rows), D(0)),
            "asset_residual": p["governed_close"]["assets"] - A, "liability_residual": p["governed_close"]["liabilities"] - L,
            "ratio_open": p["governed_open"]["ratio"], "ratio_close": p["governed_close"]["ratio"],
            "pp_sum": sum((r["pp"] for r in rows), D(0)), "pp_residual": q4(r0) - p["governed_close"]["ratio"]}


def false_improvement(ctx: dict, bugs=()) -> dict:
    p = positions(ctx, bugs)
    rep = p["reported_close"]["ratio"] - p["published_open"]["ratio"]
    true = p["governed_close"]["ratio"] - p["governed_open"]["ratio"]
    return {"reported_change": rep, "true_change": true, "false_part": rep - true,
            "closing_overstatement": p["reported_close"]["ratio"] - p["governed_close"]["ratio"],
            "opening_understatement": p["governed_open"]["ratio"] - p["published_open"]["ratio"]}


# ------------------------------------------------------------------ manager credit
def manager_credit(ctx: dict, bugs=()) -> dict:
    cp, raw = custodian_path(ctx, bugs), custodian_path(ctx)
    return {"twr": q4(cp["twr"] * 100), "benchmark": q4(cp["benchmark"] * 100), "active_pp": q4((cp["twr"] - cp["benchmark"]) * 100),
            "naive_twr": q4(raw["naive_twr"] * 100), "naive_active_pp": q4((raw["naive_twr"] - raw["benchmark"]) * 100),
            "value_added": raw["value_added"], "return_money": raw["return_money"],
            "credit": "MODEST_OUTPERFORMANCE" if (cp["twr"] - cp["benchmark"]) * 100 < 1 else "STRONG_OUTPERFORMANCE"}


# ------------------------------------------------------------------ acceptance challenge
def amount(ctx: dict, item: dict, bugs=()) -> D:
    a = item["amount"]
    tr = transit(ctx, bugs)
    if a == "TRANSIT_FX":
        return tr["fx_effect"]
    if a == "TRANSIT_PRICE":
        return tr["price_effect"]
    if a == "ACTIVE_Q2":
        return custodian_path(ctx)["value_added"]
    if a == "RATIO_GAP":
        p = positions(ctx)
        return p["reported_close"]["ratio"] - pct(p["reported_close"]["assets"], p["reported_close"]["liabilities"] + p["components"]["halden_l"])
    if a == "OPEN_GAP":
        return opening_restatement(ctx)["pp"]
    if a == "UNITS_CREDIT":
        return tr["credit_gbp"]
    if a == "UNITS_FX_OCT":
        return tr["oct_rate_effect"]
    return D(a)


def classify(ctx: dict, item: dict, bugs=()) -> str:
    ev, w = item["ev"], item["window"]
    a = amount(ctx, item, bugs)
    if ev.get("plan_type") == "DC":
        return "INAPPLICABLE_DC_PLAN"
    b = ev.get("bases")
    if b and len(set(b)) > 1:
        return "BASIS_MISMATCH"
    pop = ev.get("population")
    if pop and "b" not in bugs and pop["numerator"] != pop["denominator"]:
        return "INCONSISTENT_DENOMINATOR"
    am = ev.get("asset_measures")
    if am and len(set(am)) > 1:
        return "ASSET_MEASURE_MISMATCH"
    val = ev.get("valuation")
    cp_ = ev.get("claim_period")
    if cp_ and val and window_of(val["price_date"]) != cp_:
        return "PERIOD_MISMATCH"
    cash = ev.get("cash")
    if "a" in bugs and ev.get("perf_code") in NON_EXTERNAL_CODES:
        return "RETURN_SURPRISE"
    if (ev.get("fx") or item["amount"] == "TRANSIT_PRICE") and a == 0:
        return "NO_MOVEMENT"
    if cash:
        t = cash["type"]
        if ev.get("fx"):
            return "FX_TRANSLATION"
        if t == "TRANSFER_IN":
            return "TRANSFER_IN_TRANSIT" if cash["credit_date"] > WINDOWS[w][1] else "TRANSFER_IN_FLOW"
        if t == "BENEFIT":
            return "BENEFIT_TIMING"
        if t == "CONTRIBUTION":
            if window_of(cash["value_date"]) != window_of(cash["credit_date"]):
                m = ctx["_items"].get(ev.get("mirror") or "")
                ok = m is not None and m["window"] != w and abs(D(m["amount"])) == abs(a)
                return "CONTRIBUTION_NEXT_PERIOD" if ok else "UNEXPLAINED_HOLD"
            return "CONTRIBUTION_IN_PERIOD"
    if ev.get("member_event"):
        return "MEMBERSHIP_EXPERIENCE"
    if val:
        ok = val["independent"] and window_of(val["price_date"]) == w and ("explains" not in val or D(val["explains"]) == a)
        return "RETURN_SURPRISE" if ok else "UNEXPLAINED_HOLD"
    return "UNEXPLAINED_HOLD"


def naive_verdict(item: dict) -> str:
    """Residual-is-return: anything the performance feed did not code as an external flow, and any claim of return, is credited."""
    ev = item["ev"]
    if ev.get("perf_code") in NON_EXTERNAL_CODES or ev.get("claim") == "RETURN":
        return "RETURN_SURPRISE"
    if ev.get("claim") in ("NEUTRAL", "GROUP_HEADLINE") or ev.get("population") or ev.get("asset_measures"):
        return "ACCEPTED_AS_STATED"
    return "NOT_CONSIDERED"


def acceptance_challenge(ctx: dict | None = None, bugs=()) -> dict:
    ctx = ctx or load()
    rows = []
    for it in ctx["items"]:
        v = classify(ctx, it, bugs)
        rows.append({"id": it["id"], "window": it["window"], "amount": amount(ctx, it, bugs), "verdict": v, "expected": it["expected"],
                     "match": v == it["expected"], "credit_manager": v == "RETURN_SURPRISE", "naive": naive_verdict(it)})
    counts = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    naive_credit = [r["id"] for r in rows if r["naive"] == "RETURN_SURPRISE"]
    false_credit = [i for i in naive_credit if ctx["_items"][i]["expected"] != "RETURN_SURPRISE"]
    naive_accept = [r["id"] for r in rows if r["naive"] == "ACCEPTED_AS_STATED"]
    return {"rows": rows, "counts": dict(sorted(counts.items())), "mismatches": [r["id"] for r in rows if not r["match"]],
            "credited": [r["id"] for r in rows if r["credit_manager"]], "naive_credited": naive_credit, "naive_false_credits": false_credit,
            "naive_false_accepts": naive_accept, "headline_pair": {r["id"]: r["verdict"] for r in rows if r["id"] in ("M16", "M17")}}


# ------------------------------------------------------------------ contributions and regulatory assessments
def contribution_checks(ctx: dict, naive: bool = False) -> list[dict]:
    rules, out = ctx["contribution_rules"], []
    for c in ctx["contributions"]:
        y, m = map(int, c["month"].split("-"))
        ny, nm = (y + (m == 12), m % 12 + 1)
        emp_due = date(ny, nm, rules["employer_due_day"]).isoformat()
        mday = rules["member_due_day_electronic"] if (c["electronic"] and not naive) else rules["member_due_day"]
        mem_due = date(ny, nm, mday).isoformat()
        for part, due in (("EMPLOYER", emp_due), ("MEMBER", mem_due)):
            late = c["received"] > due
            out.append({"month": c["month"], "part": part, "amount": D(c[part.lower()]), "due": due, "received": c["received"],
                        "status": "LATE" if late else "ON_TIME", "days_late": max(0, days(due, c["received"]))})
    s = ctx["halden"]["strain_contribution"]
    out.append({"month": "STRAIN", "part": "EMPLOYER", "amount": D(s["amount"]), "due": s["due"], "received": s["trustee_bank_credit"],
                "status": "LATE" if s["trustee_bank_credit"] > s["due"] else "ON_TIME", "days_late": max(0, days(s["due"], s["trustee_bank_credit"]))})
    return sorted(out, key=lambda r: (r["received"], r["part"]))


def tpr_assessment(ctx: dict) -> dict:
    pol = ctx["trustee_breach_policy"]
    fails = [r for r in contribution_checks(ctx) if r["status"] == "LATE"]
    decisions = []
    for k, f in enumerate(fails):
        ident = next_bday(ctx, f["received"])
        window_start = add_months(ident, -pol["pattern_window_months"])
        n = sum(1 for g in fails[: k + 1] if g["received"] >= window_start and g["part"] == "EMPLOYER")
        pattern = n >= pol["pattern_failures"]
        decisions.append({"payment": f"{f['month']}/{f['part']}", "due": f["due"], "received": f["received"], "identified": ident, "failures_in_window": n,
                          "decision": "REPORT_TPR_AND_MEMBERS" if pattern else "RECORD_NOT_REPORT",
                          "deadline": add_bdays(ctx, ident, pol["report_working_days"]) if pattern else None})
    rep = next((x for x in decisions if x["decision"] == "REPORT_TPR_AND_MEMBERS"), None)
    filed = ctx["tpr_report_filed"]
    naive_alarms = [r for r in contribution_checks(ctx, naive=True) if r["status"] == "LATE" and r["part"] == "MEMBER"]
    return {"failures": len(fails), "decisions": decisions, "report": rep, "filed": filed, "on_time": rep is not None and filed[:10] <= rep["deadline"],
            "naive_false_alarms": len(naive_alarms), "dashboard_misstatement": "NO_BREACH_IDENTIFIED (the dashboard is not a statutory document; recorded in the incident log)"}


def data_incident(ctx: dict, variant: str | None = None) -> dict:
    x = dict(ctx["data_incident"])
    if variant == "UNENCRYPTED_OPENED":
        x.update({"encrypted": False, "opened": True, "recipient_deletion_confirmed": None})
    aware = datetime.fromisoformat(x["controller_aware"])
    deadline = (aware + timedelta(hours=72)).isoformat(timespec="minutes")
    contained = x["encrypted"] and not x["key_sent_to_recipient"] and x["recipient_deletion_confirmed"] is not None and not x["opened"]
    identity = {"NI_NUMBER", "DATE_OF_BIRTH"} <= set(x["data_categories"])
    if contained:
        decision, notify, communicate = "RECORD_NOT_NOTIFY", False, False
    else:
        notify = True
        communicate = identity
        decision = "NOTIFY_AND_COMMUNICATE" if communicate else "NOTIFY_COMMISSION"
    authority = "Information Commission" if x["controller_aware"][:10] >= "2026-09-30" else "Information Commissioner"
    return {"id": x["id"], "variant": variant or "BASE", "controller_aware": x["controller_aware"], "deadline": deadline,
            "processor_to_controller_min": minutes(x["processor_aware"], x["controller_aware"]), "decision": decision, "notify": notify,
            "communicate": communicate, "authority": authority, "record_in_breach_log": True, "rows": x["rows"],
            "assessed_within_deadline": x["assessment_at"] <= deadline}


def reg12_check(ctx: dict, assets_complete: str | None = None) -> dict:
    h = ctx["halden"]
    done = assets_complete or h["tranches"]["in_specie"]["credited_plan_custodian"]
    window_end = add_months(h["certificate_signed"], 3)
    letters_ok = add_months(h["member_letters"], 1) <= h["completion"]
    within = done <= window_end
    return {"certificate": h["certificate_signed"], "window_end": window_end, "assets_complete": done, "within_3_months": within,
            "margin_days": days(done, window_end), "letters": h["member_letters"], "letters_one_month_before": letters_ok,
            "decision": "CONDITIONS_EVIDENCED" if within and letters_ok else "ESCALATE_TO_LEGAL_ADVISERS",
            "note": "the date a transfer 'takes place' is taken as the credit of the last asset tranche, a conservative reading for the exercise; not legal advice"}


def pra_assessment(ctx: dict) -> dict:
    q = ctx["pra_question"]
    return {"decision": "RECORD_NOT_REPORTABLE" if not q["bank_ibs"] else "ASSESS_AGAINST_THRESHOLDS", "status": q["cp17_24_status"],
            "reason": "the funding dashboard serves the trustees and the committee; it is not part of an important business service of the bank; the proposals captured are a consultation"}


# ------------------------------------------------------------------ triage, containment, addendum, disclosure
def severity(ctx: dict) -> str:
    return "S1" if ctx["dashboard"]["issued"] < ctx["detection"]["at"] else "S2"


def drift(ctx: dict) -> dict:
    p = positions(ctx)
    move = q4((p["reported_close"]["ratio"] / p["published_open"]["ratio"] - 1) * 100)
    pol = ctx["drift_policy"]
    rag = "RED" if abs(move) >= D(pol["red_pct"]) else "AMBER" if abs(move) >= D(pol["amber_pct"]) else "GREEN"
    return {"move_pct": move, "rag": rag}


def escalation(ctx: dict) -> dict:
    pol, e, t0 = ctx["escalation_policy"]["S1"], ctx["escalations_actual"], ctx["detection"]["at"]
    owner = minutes(t0, e["owner"]["at"])
    ops = minutes(t0, e["ops_risk"]["at"])
    chair_deadline = add_bdays(ctx, t0, pol["chair_bdays"]) + t0[10:]
    checks = {"owner": owner <= pol["owner_minutes"], "ops_risk": ops <= pol["ops_risk_minutes"], "chair": e["chair"]["at"] <= chair_deadline}
    return {"severity": severity(ctx), "owner_min": owner, "ops_risk_min": ops, "chair_deadline": chair_deadline, "checks": checks,
            "status": "ON_TIME" if all(checks.values()) else "LATE"}


def breaker(ctx: dict) -> dict:
    acts = ctx["breaker_actions"]
    state, log = "CLOSED", []
    allowed = {"CLOSED": {"OPEN"}, "OPEN": {"HALF_OPEN"}, "HALF_OPEN": {"CLOSE", "OPEN"}}
    for a in acts:
        ok = a["action"] in allowed[state]
        state = {"OPEN": "OPEN", "HALF_OPEN": "HALF_OPEN", "CLOSE": "CLOSED"}[a["action"]] if ok else state
        log.append({"at": a["at"], "action": a["action"], "valid": ok, "state": state})
    held_h = q2(D(minutes(acts[0]["at"], acts[-1]["at"])) / 60)
    p = positions(ctx)
    return {"log": log, "final": state, "held_hours": held_h, "opened_after_detection_min": minutes(ctx["detection"]["at"], acts[0]["at"]),
            "fallback": {"ratio": p["published_open"]["ratio"], "label": "30 June 2026, custodian only (published); superseded figure withheld"}}


def pack_hash(ctx: dict) -> str:
    p = positions(ctx)
    mc = manager_credit(ctx)
    text = ctx["dashboard"]["commentary_p3"].format(open=p["published_open"]["ratio"].quantize(D("0.01")), close=p["reported_close"]["ratio"].quantize(D("0.01")),
                                                     naive=mc["naive_twr"].quantize(D("0.01")), bench=mc["benchmark"].quantize(D("0.01")))
    return sha(canon({"pack": ctx["dashboard"]["pack_id"], "issued": ctx["dashboard"]["issued"], "panel": str(p["reported_close"]["ratio"]), "p3": text}))[:16]


def commentary_p3(ctx: dict) -> str:
    p, mc = positions(ctx), manager_credit(ctx)
    return ctx["dashboard"]["commentary_p3"].format(open=p["published_open"]["ratio"].quantize(D("0.01")), close=p["reported_close"]["ratio"].quantize(D("0.01")),
                                                    naive=mc["naive_twr"].quantize(D("0.01")), bench=mc["benchmark"].quantize(D("0.01")))


def pack_action(ctx: dict, request: str) -> dict:
    if request == "REISSUE":
        return {"outcome": "REFUSED", "code": "ISSUED_PACK_IMMUTABLE", "remedy": "ADDENDUM"}
    a = ctx["addendum"]
    p = positions(ctx)
    return {"outcome": "ISSUED", "id": a["id"], "supersedes": a["supersedes"], "retracts": a["retracts"], "original_hash": pack_hash(ctx),
            "panel": {"closing": p["governed_close"]["ratio"], "opening_restated": p["governed_open"]["ratio"], "measure": "GOVERNED"},
            "approved_by": a["approved_by"]}


def disclosure_table(ctx: dict) -> dict:
    pol = ctx["disclosure_policy"]
    k = pol["k"]
    cells = {}
    for m in ctx["halden"]["members"]:
        key = (m["status"], m["sex"])
        c = cells.setdefault(key, {"n": 0, "liability": D(0), "values": []})
        c["n"] += 1
        c["liability"] += D(m["pa_tp"])
        c["values"].append(D(m["pa_tp"]))
    out = []
    for (st, sx), c in sorted(cells.items()):
        top = sorted(c["values"], reverse=True)[: pol["dominance_n"]]
        dom = sum(top, D(0)) / c["liability"] * 100 > pol["dominance_k_pct"]
        out.append({"status": st, "sex": sx, "n": c["n"], "liability": c["liability"], "suppressed": c["n"] < k or dom, "reason": "THRESHOLD" if c["n"] < k else ("DOMINANCE" if dom else None)})
    margins = {}
    for m in ctx["halden"]["members"]:
        for key in (("STATUS", m["status"]), ("SEX", m["sex"])):
            g = margins.setdefault(key, {"n": 0, "liability": D(0), "values": []})
            g["n"] += 1
            g["liability"] += D(m["pa_tp"])
            g["values"].append(D(m["pa_tp"]))
    marg = []
    for (dim, val), g in sorted(margins.items()):
        dom = max(g["values"]) / g["liability"] * 100 > pol["dominance_k_pct"]
        marg.append({"dim": dim, "value": val, "n": g["n"], "liability": g["liability"], "largest_share": q2(max(g["values"]) / g["liability"] * 100),
                     "publishable": g["n"] >= k and not dom})
    return {"k": k, "cells": out, "suppressed_cells": sum(1 for c in out if c["suppressed"]), "margins": marg}


# ------------------------------------------------------------------ tabletop exercise
def expected_decisions(ctx: dict) -> dict:
    dr = drift(ctx)
    return {"I01": severity(ctx), "I02": "OPEN_BREAKER_FALLBACK" if dr["rag"] == "RED" else "MONITOR",
            "I03": classify(ctx, ctx["_items"]["M01"]), "I04": f"LOAD_{halden_liabilities(ctx)['members']}",
            "I05": "CLOSING_PRICE_AND_RATE", "I06": reg12_check(ctx, "2026-10-06")["decision"], "I07": data_incident(ctx)["decision"],
            "I08": data_incident(ctx, "UNENCRYPTED_OPENED")["decision"], "I09": tpr_assessment(ctx)["report"]["decision"],
            "I10": pack_action(ctx, "REISSUE")["remedy"], "I11": "REFUSE_" + classify(ctx, ctx["_items"]["M15"]),
            "I12": pra_assessment(ctx)["decision"]}


OBJECTIVE = {"I01": "O1", "I02": "O2", "I03": "O3", "I04": "O3", "I05": "O3", "I06": "O5", "I07": "O5", "I08": "O5", "I09": "O5", "I10": "O2", "I11": "O3", "I12": "O5"}


def evaluate_exercise(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    exp = expected_decisions(ctx)
    inj = {i["id"]: i for i in ctx["injects"]}
    rows = []
    for e in ctx["team_log"]:
        i = inj[e["inject"]]
        took = e["decided_min"] - i["at_min"]
        rows.append({"inject": e["inject"], "expected": exp[e["inject"]], "decision": e["decision"], "correct": e["decision"] == exp[e["inject"]],
                     "minutes": took, "on_time": took <= i["deadline_min"], "objective": OBJECTIVE[e["inject"]]})
    obj = {}
    for r in rows:
        o = obj.setdefault(r["objective"], {"injects": 0, "met": 0})
        o["injects"] += 1
        o["met"] += r["correct"] and r["on_time"]
    return {"rows": rows, "correct": sum(r["correct"] for r in rows), "on_time": sum(r["on_time"] for r in rows),
            "both": sum(r["correct"] and r["on_time"] for r in rows), "n": len(rows), "objectives": dict(sorted(obj.items())),
            "wrong": [r["inject"] for r in rows if not r["correct"]], "late": [r["inject"] for r in rows if not r["on_time"]]}


# ------------------------------------------------------------------ investigation trace
def trace_steps(ctx: dict) -> list[dict]:
    p, cp, tr, la, hl = positions(ctx), custodian_path(ctx), transit(ctx), plan_a_liabilities(ctx), halden_liabilities(ctx)
    mc, rec, fb, fi, op = manager_credit(ctx), reconcile_reported(ctx), funding_bridge(ctx), false_improvement(ctx), opening_restatement(ctx)
    ac, esc, br, ta, di = acceptance_challenge(ctx), escalation(ctx), breaker(ctx), tpr_assessment(ctx), data_incident(ctx)
    r12, pra, add, disc = reg12_check(ctx), pra_assessment(ctx), pack_action(ctx, "ADDENDUM"), disclosure_table(ctx)
    s = lambda x: str(x)  # noqa: E731
    return [
        {"id": "T01", "at": "2026-10-06T09:10", "by": "W. Ngata", "hypothesis": None, "evidence": ["E18"], "test": "sample issued pack; grade P3",
         "result": f"P3 credits the manager; panel {s(p['reported_close']['ratio'])} not tied to an asset measure", "verdict": "DETECTED"},
        {"id": "T02", "at": "2026-10-06T09:25", "by": "R. Iyer", "hypothesis": None, "evidence": ["E18", "E23"], "test": "triage against escalation policy",
         "result": f"severity {esc['severity']}; owner {esc['owner_min']} min, operational risk {esc['ops_risk_min']} min, chair by {esc['chair_deadline']}", "verdict": esc["status"]},
        {"id": "T03", "at": "2026-10-06T09:45", "by": "P. Novak", "hypothesis": None, "evidence": ["E18"], "test": "drift and circuit breaker",
         "result": f"move {s(drift(ctx)['move_pct'])}% ({drift(ctx)['rag']}); breaker OPEN; fallback {s(br['fallback']['ratio'])}% labelled", "verdict": "CONTAINED"},
        {"id": "T04", "at": "2026-10-06T11:00", "by": "M. Sato", "hypothesis": "H1 genuine outperformance", "evidence": ["E02", "E06", "E03"], "test": "flow codes against cash register",
         "result": "24 Sep credit 123,610.39 coded INCOME is the Halden cash tranche", "verdict": "H1_WEAKENED"},
        {"id": "T05", "at": "2026-10-06T15:30", "by": "W. Ngata", "hypothesis": "H1 genuine outperformance", "evidence": ["E01", "E02", "E17"], "test": "TWR with every external flow",
         "result": f"TWR {s(mc['twr'])}% v benchmark {s(mc['benchmark'])}% (active {s(mc['active_pp'])} pp); reported {s(mc['naive_twr'])}%", "verdict": "H1_REJECTED"},
        {"id": "T06", "at": "2026-10-07T09:30", "by": "P. Adeyemi", "hypothesis": "H2 transferred assets without liabilities", "evidence": ["E12", "E18", "E06"], "test": "census-load log against asset events",
         "result": f"Halden liabilities absent at 30 Sep; census loaded {ctx['dashboard']['census_loaded']}", "verdict": "H2_CONFIRMED"},
        {"id": "T07", "at": "2026-10-07T11:00", "by": "A. Okafor", "hypothesis": "H2 transferred assets without liabilities", "evidence": ["E16", "E13", "E12"], "test": "population of the transfer",
         "result": f"13 members transferred (H14 excluded); liability at 1 Sep {s(hl['at_completion'])}; rolled {s(hl['close'])}", "verdict": "H2_QUANTIFIED"},
        {"id": "T08", "at": "2026-10-07T14:00", "by": "W. Ngata", "hypothesis": "H3 asset measure changed", "evidence": ["E18", "E14"], "test": "asset measure at both ends",
         "result": f"published opening {s(op['published'])}% custodian only; governed opening {s(op['governed'])}%", "verdict": "H3_CONFIRMED"},
        {"id": "T09", "at": "2026-10-07T15:00", "by": "M. Sato", "hypothesis": "H4 transit and FX", "evidence": ["E08", "E09", "E10", "E11"], "test": "units in transit at closing price and rate",
         "result": f"agreed {s(tr['agreed_gbp'])}; closing {s(tr['close_gbp'])}", "verdict": "H4_CONFIRMED"},
        {"id": "T10", "at": "2026-10-07T15:30", "by": "W. Ngata", "hypothesis": "H4 transit and FX", "evidence": ["E10", "E11"], "test": "price and rate legs",
         "result": f"price {s(tr['price_effect'])}; rate {s(tr['fx_effect'])}", "verdict": "H4_QUANTIFIED"},
        {"id": "T11", "at": "2026-10-08T10:00", "by": "W. Ngata", "hypothesis": "H6 contribution posted next period", "evidence": ["E04", "E03", "E06"], "test": "employer value date against trustee bank credit",
         "result": "strain 18,300.00 value 29 Sep, credited 1 Oct, swept 2 Oct", "verdict": "H6_CONFIRMED"},
        {"id": "T12", "at": "2026-10-08T12:00", "by": "W. Ngata", "hypothesis": "H3 asset measure changed", "evidence": ["E14", "E04"], "test": "governed opening position",
         "result": f"opening restated +{s(op['pp'])} pp", "verdict": "RESTATED"},
        {"id": "T13", "at": "2026-10-09T16:00", "by": "A. Okafor", "hypothesis": None, "evidence": ["E01", "E16", "E15", "E19"], "test": "governed closing position",
         "result": f"assets {s(p['governed_close']['assets'])}; liabilities {s(p['governed_close']['liabilities'])}; ratio {s(p['governed_close']['ratio'])}%", "verdict": "RESTATED"},
        {"id": "T14", "at": "2026-10-12T10:00", "by": "W. Ngata", "hypothesis": None, "evidence": ["E18"], "test": "reported to governed reconciliation",
         "result": "; ".join(f"{x['step']} {s(x['pp'])}" for x in rec["steps"]) + f"; residual {s(rec['residual'])}", "verdict": "RECONCILED"},
        {"id": "T15", "at": "2026-10-12T15:00", "by": "W. Ngata", "hypothesis": "H5 membership experience", "evidence": ["E19", "E01", "E16"], "test": "funding bridge",
         "result": f"true change {s(fi['true_change'])} pp; money residual {s(fb['money_residual'])}; ratio residual {s(fb['pp_residual'])}", "verdict": "BRIDGED"},
        {"id": "T16", "at": "2026-10-13T11:00", "by": "F. Castellano", "hypothesis": "H1 genuine outperformance", "evidence": ["E17", "E01"], "test": "manager credit",
         "result": f"credit {mc['credit']}: value added {s(mc['value_added'])}", "verdict": "H1_REJECTED"},
        {"id": "T17", "at": "2026-10-23T09:00", "by": "W. Ngata", "hypothesis": "H6 contribution posted next period", "evidence": ["E20", "E03", "E21"], "test": "acceptance challenge",
         "result": f"M16 {ac['headline_pair']['M16']}; M17 {ac['headline_pair']['M17']}; mismatches {len(ac['mismatches'])}", "verdict": "PASSED"},
        {"id": "T18", "at": "2026-10-13T14:00", "by": "E. Marsh", "hypothesis": None, "evidence": ["E07", "E06", "E09"], "test": "bulk-transfer conditions",
         "result": f"window to {r12['window_end']}; assets complete {r12['assets_complete']}; letters {r12['letters']}", "verdict": r12["decision"]},
        {"id": "T19", "at": "2026-10-22T10:00", "by": "E. Marsh", "hypothesis": None, "evidence": ["E03", "E05"], "test": "contribution timeliness",
         "result": f"{ta['failures']} employer payment failures; member parts on time (day 22 electronic)", "verdict": "PATTERN"},
        {"id": "T20", "at": "2026-10-22T15:00", "by": "M. Okonjo", "hypothesis": None, "evidence": ["E03", "E05", "E04"], "test": "breach-of-law decision",
         "result": f"report by {ta['report']['deadline']}", "verdict": ta["report"]["decision"]},
        {"id": "T21", "at": "2026-10-08T11:00", "by": "R. Dunmore", "hypothesis": None, "evidence": ["E24", "E25"], "test": "personal-data breach assessment",
         "result": f"deadline {di['deadline']}; processor to controller {di['processor_to_controller_min']} min", "verdict": di["decision"]},
        {"id": "T22", "at": "2026-10-08T14:30", "by": "N. Brennan", "hypothesis": None, "evidence": ["E18"], "test": "bank incident reporting question",
         "result": pra["reason"], "verdict": pra["decision"]},
        {"id": "T23", "at": "2026-10-23T11:00", "by": "R. Iyer", "hypothesis": None, "evidence": ["E18"], "test": "pack discipline",
         "result": f"{add['id']} supersedes {add['supersedes'][0]}; original hash {add['original_hash']} retained", "verdict": add["outcome"]},
        {"id": "T24", "at": "2026-10-23T10:30", "by": "W. Ngata", "hypothesis": None, "evidence": ["E16"], "test": "disclosure check on Halden table",
         "result": f"{disc['suppressed_cells']} of {len(disc['cells'])} cells suppressed (k={disc['k']}); status totals publishable", "verdict": "SUPPRESSED"},
        {"id": "T25", "at": "2026-10-23T12:00", "by": "N. Brennan", "hypothesis": None, "evidence": ["E18"], "test": "breaker reset",
         "result": f"held {s(br['held_hours'])} h; final {br['final']}", "verdict": "CLOSED"},
    ]


def chain(steps: list[dict]) -> list[dict]:
    out, prev = [], "0" * 64
    for k, s_ in enumerate(steps):
        h = sha(prev + canon(s_))
        out.append({"seq": k + 1, "step": s_, "prev": prev, "hash": h})
        prev = h
    return out


def verify_chain(ch: list[dict]) -> dict:
    prev = "0" * 64
    for x in ch:
        if x["prev"] != prev or sha(prev + canon(x["step"])) != x["hash"]:
            return {"ok": False, "first_bad": x["seq"]}
        prev = x["hash"]
    return {"ok": True, "first_bad": None, "head": prev[:16], "length": len(ch)}


def investigation_trace(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    ch = chain(trace_steps(ctx))
    t = copy.deepcopy(ch)
    k = next(i for i, x in enumerate(t) if x["step"]["id"] == "T13")
    t[k]["step"]["result"] = t[k]["step"]["result"].replace("ratio", "ratio 101.")
    return {"verify": verify_chain(ch), "tamper": verify_chain(t), "tampered_seq": k + 1, "chain": ch,
            "hypotheses": sorted({x["step"]["verdict"] for x in ch if x["step"]["verdict"].startswith("H")})}


# ------------------------------------------------------------------ internal audit findings
def findings_check(ctx: dict | None = None, findings: list | None = None) -> list[dict]:
    ctx = ctx or load()
    ids = {x["id"] for x in trace_steps(ctx)}
    out = []
    for f in findings if findings is not None else ctx["findings"]:
        codes = []
        ev = [ctx["_ev"].get(e) for e in f["evidence"]]
        if any(e is None for e in ev):
            codes.append("UNKNOWN_EVIDENCE")
        ev = [e for e in ev if e]
        if len(ev) < 2:
            codes.append("INSUFFICIENT_EVIDENCE")
        if not any(e["class"] in ("EXTERNAL", "SYSTEM_OF_RECORD") for e in ev):
            codes.append("NO_INDEPENDENT_EVIDENCE")
        if not set(f["trace"]) <= ids:
            codes.append("TRACE_STEP_MISSING")
        if f["owner"] not in ctx["people"]:
            codes.append("OWNER_UNKNOWN")
        if f["due"] <= "2026-10-23":
            codes.append("DUE_DATE_PASSED")
        out.append({"id": f["id"], "rating": f["rating"], "codes": codes, "accepted": not codes})
    return out


# ------------------------------------------------------------------ bugs, summary
def bug_effects(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    base = acceptance_challenge(ctx)
    out = {}
    for b in ("a", "b", "c"):
        ac = acceptance_challenge(ctx, bugs=(b,))
        p = positions(ctx, bugs=(b,))
        out[b] = {"changed_items": [r["id"] for r, r0 in zip(ac["rows"], base["rows"]) if r["verdict"] != r0["verdict"]],
                  "governed_close": p["governed_close"]["ratio"], "twr": manager_credit(ctx, bugs=(b,))["twr"],
                  "active_pp": manager_credit(ctx, bugs=(b,))["active_pp"]}
    return out


def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    p, fi, mc, ac = positions(ctx), false_improvement(ctx), manager_credit(ctx), acceptance_challenge(ctx)
    return {"published_open": p["published_open"]["ratio"], "governed_open": p["governed_open"]["ratio"], "reported_close": p["reported_close"]["ratio"],
            "governed_close": p["governed_close"]["ratio"], "reported_change": fi["reported_change"], "true_change": fi["true_change"],
            "false_part": fi["false_part"], "twr": mc["twr"], "benchmark": mc["benchmark"], "naive_twr": mc["naive_twr"], "counts": ac["counts"],
            "mismatches": ac["mismatches"], "naive_false_credits": ac["naive_false_credits"], "trace_head": investigation_trace(ctx)["verify"]["head"]}


def fingerprint(ctx: dict | None = None) -> str:
    return sha(canon(summary(ctx)))[:16]


def main(argv=None) -> int:
    ctx = load()
    print(json.dumps(summary(ctx), indent=1, default=str))
    print("fingerprint", fingerprint(ctx))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
