#!/usr/bin/env python3
"""Independent oracle for the Chapter 28 lab (fixture CH28-1.0.0).

Recomputes from the fixture alone, with exact Fractions (cents rounded half-up only where a custodian or actuary would
report a figure) and its own rule table, everything the chapter quotes: the custodian path, time-weighted and naive
returns, value added, the in-transit tranche and its price and rate legs, both liability roll-forwards, the four
positions, the reconciliation and the funding bridge (zero residuals), the verdict for every acceptance item and the
naive comparator, contribution timeliness, reporting deadlines, the bulk-transfer window, escalation timing, the
disclosure check, the exercise score, the trace chain and the effect of each planted bug. It shares no computation
with incident_exercise.py; it imports that module only to compare results.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, datetime, timedelta
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch28_incident_exercise import incident_exercise as j  # noqa: E402  (only to compare results, never to compute them)

FX = json.loads(Path(__file__).with_name("fixture_ch28.json").read_text(encoding="utf-8"))
HOL = set(FX["holidays"])


def fr(x) -> F:
    return F(str(x))


def cents(x: F) -> F:
    n = x * 100
    fl = n.numerator // n.denominator
    return F(fl + (1 if n - fl >= F(1, 2) else 0), 100)


def r4(x: F) -> F:
    n = x * 10000
    fl = n.numerator // n.denominator
    return F(fl + (1 if n - fl >= F(1, 2) else 0), 10000)


def eq(a, b) -> bool:
    return fr(a) == fr(b)


def dd(s):
    return date.fromisoformat(s[:10])


def bday_plus(iso, n):
    x = dd(iso)
    while n:
        x += timedelta(days=1)
        if x.weekday() < 5 and x.isoformat() not in HOL:
            n -= 1
    return x.isoformat()


# ---------------------------------------------------------------- independent model
def path():
    v = fr(FX["plan_a"]["opening"]["custodian"])
    tw, bm, nv, va, flows = F(1), F(1), F(1), F(0), F(0)
    for s in FX["segments"]:
        r, b, a = fr(s["r"]), fr(s["b"]), fr(s["flow"]["amount"])
        pre = cents(v * (1 + r))
        tw *= 1 + r
        bm *= 1 + b
        nv *= (pre + a) / v if s["flow"]["coded_as"] == "INCOME" else 1 + r
        va += cents(v * (r - b))
        flows += a
        v = pre + a
    return {"close": v, "twr": tw - 1, "bench": bm - 1, "naive": nv - 1, "va": va, "ret": v - fr(FX["plan_a"]["opening"]["custodian"]) - flows}


def transit():
    t = FX["halden"]["tranches"]["in_specie"]
    u = fr(t["units"])
    ag = cents(u * fr(t["agreed_price_eur"]) / fr(t["agreed_rate_eur_per_gbp"]))
    cl = cents(u * fr(t["close_price_eur"]) / fr(t["close_rate_eur_per_gbp"]))
    pr = cents(u * (fr(t["close_price_eur"]) - fr(t["agreed_price_eur"])) / fr(t["agreed_rate_eur_per_gbp"]))
    return {"agreed": ag, "close": cl, "price": pr, "fx": cl - ag - pr}


def liab_a():
    pa = FX["plan_a"]
    L0, i, n = fr(pa["liabilities_open"]), fr(pa["quarterly_interest"]), 92
    end = dd(FX["period"]["close"])
    ev = [(b["date"], -fr(b["amount"])) for b in FX["member_benefits"]] + [(x["date"], fr(x["release"]) + fr(x["spouse"])) for x in FX["deaths"]]
    intr = L0 * i + sum((a * i * F((end - dd(t)).days, n) for t, a in ev), F(0)) + fr(pa["service_quarter"]) * i / 2
    intr = cents(intr)
    pre = L0 + intr + fr(pa["service_quarter"]) + sum((a for _, a in ev), F(0))
    dy = sum((fr(y["change"]) for y in FX["yields"]), F(0))
    return {"interest": intr, "pre": pre, "yield": cents(-fr(pa["duration"]) * dy * pre), "close": pre + cents(-fr(pa["duration"]) * dy * pre)}


def liab_h(members=None):
    h = FX["halden"]
    mem = h["members"] if members is None else members
    H0 = sum((fr(m["pa_tp"]) for m in mem), F(0))
    intr = cents(H0 * fr(FX["plan_a"]["quarterly_interest"]) * F((dd(FX["period"]["close"]) - dd(h["completion"])).days, 92))
    pre = H0 + intr + fr(h["service_september"])
    dy = sum((fr(y["change"]) for y in FX["yields"] if y["from"] >= h["completion"]), F(0))
    y = cents(-fr(FX["plan_a"]["duration"]) * dy * pre)
    return {"h0": H0, "close": pre + y, "roll": intr + fr(h["service_september"]) + y}


def positions():
    p, t, la, lh = path(), transit(), liab_a(), liab_h()
    op = FX["plan_a"]["opening"]
    L0 = fr(FX["plan_a"]["liabilities_open"])
    sep = next(c for c in FX["contributions"] if c["month"] == "2026-09")
    extra = fr(FX["member_benefit_after_close"]["amount"]) + fr(sep["employer"]) + fr(sep["member"]) + fr(FX["halden"]["strain_contribution"]["amount"])
    return {"pub": (fr(op["custodian"]), L0), "gov_open": (fr(op["custodian"]) + fr(op["payroll_cash"]) + fr(op["contributions_receivable"]), L0),
            "rep": (p["close"] + t["agreed"], la["close"]), "gov": (p["close"] + extra + t["close"], la["close"] + lh["close"])}


def ratio(x):
    return r4(x[0] / x[1] * 100)


# ---------------------------------------------------------------- own rule table for the acceptance items
def win(iso):
    if "2026-07-01" <= iso <= "2026-09-30":
        return "Q2"
    if "2026-10-01" <= iso <= "2026-10-23":
        return "OCT"
    return "OTHER"


def verdict(it):
    e = it["ev"]
    tests = [
        (e.get("plan_type") == "DC", "INAPPLICABLE_DC_PLAN"),
        (bool(e.get("bases")) and len(set(e.get("bases", []))) > 1, "BASIS_MISMATCH"),
        (bool(e.get("population")) and e.get("population", {}).get("numerator") != e.get("population", {}).get("denominator"), "INCONSISTENT_DENOMINATOR"),
        (bool(e.get("asset_measures")) and len(set(e.get("asset_measures", []))) > 1, "ASSET_MEASURE_MISMATCH"),
        (bool(e.get("claim_period")) and bool(e.get("valuation")) and win(e.get("valuation", {}).get("price_date", "")) != e.get("claim_period"), "PERIOD_MISMATCH"),
    ]
    for cond, v in tests:
        if cond:
            return v
    c = e.get("cash")
    if c:
        if e.get("fx"):
            return "FX_TRANSLATION"
        if c["type"] == "TRANSFER_IN":
            return "TRANSFER_IN_FLOW" if win(c["credit_date"]) == it["window"] else "TRANSFER_IN_TRANSIT"
        if c["type"] == "BENEFIT":
            return "BENEFIT_TIMING"
        if c["type"] == "CONTRIBUTION":
            if win(c["value_date"]) == win(c["credit_date"]):
                return "CONTRIBUTION_IN_PERIOD"
            m = next((x for x in FX["items"] if x["id"] == e.get("mirror")), None)
            return "CONTRIBUTION_NEXT_PERIOD" if m and m["window"] != it["window"] and abs(fr(m["amount"])) == abs(fr(it["amount"])) else "UNEXPLAINED_HOLD"
    if e.get("member_event"):
        return "MEMBERSHIP_EXPERIENCE"
    v = e.get("valuation")
    if v and v["independent"] and win(v["price_date"]) == it["window"]:
        return "RETURN_SURPRISE"
    return "UNEXPLAINED_HOLD"


def naive_credits():
    out = []
    for it in FX["items"]:
        e = it["ev"]
        if e.get("perf_code") in ("INCOME", "INTERNAL_TRANSFER", "ADJUSTMENT", "MARKET", "MANAGER_ESTIMATE") or e.get("claim") == "RETURN":
            out.append(it["id"])
    return out


def chain_ok(ch):
    prev = "0" * 64
    for x in ch:
        h = hashlib.sha256((prev + json.dumps(x["step"], sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)).encode()).hexdigest()
        if x["prev"] != prev or h != x["hash"]:
            return x["seq"]
        prev = h
    return None


# ---------------------------------------------------------------- checks
def run() -> list[tuple[str, bool, str]]:
    ctx = j.load()
    res = []
    add = lambda n, ok, m="": res.append((n, bool(ok), m))  # noqa: E731
    p, t, la, lh, pos = path(), transit(), liab_a(), liab_h(), positions()
    cp, mc = j.custodian_path(ctx), j.manager_credit(ctx)
    add("custodian_close", eq(cp["close"], p["close"]), f"{float(p['close']):.2f}")
    add("twr_benchmark", eq(mc["twr"], r4(p["twr"] * 100)) and eq(mc["benchmark"], r4(p["bench"] * 100)) and eq(mc["active_pp"], r4((p["twr"] - p["bench"]) * 100)), f"{float(p['twr']*100):.4f}")
    add("naive_twr", eq(mc["naive_twr"], r4(p["naive"] * 100)), f"{float(p['naive']*100):.4f}")
    add("value_added_and_return", eq(mc["value_added"], p["va"]) and eq(mc["return_money"], p["ret"]), f"{float(p['va']):.2f}")
    tr = j.transit(ctx)
    add("transit_legs", all(eq(tr[a], t[b]) for a, b in (("agreed_gbp", "agreed"), ("close_gbp", "close"), ("price_effect", "price"), ("fx_effect", "fx"))), f"{float(t['close']):.2f}")
    add("plan_a_liabilities", eq(j.plan_a_liabilities(ctx)["close"], la["close"]) and eq(j.plan_a_liabilities(ctx)["interest"], la["interest"]), f"{float(la['close']):.2f}")
    add("halden_liabilities", eq(j.halden_liabilities(ctx)["close"], lh["close"]) and lh["h0"] == 224300 and eq(j.halden_liabilities(ctx, ctx["halden"]["members"] + ctx["halden"]["excluded"])["at_completion"], liab_h(FX["halden"]["members"] + FX["halden"]["excluded"])["h0"]), f"{float(lh['close']):.2f}")
    jp = j.positions(ctx)
    add("four_positions", all(eq(jp[a]["ratio"], ratio(pos[b])) for a, b in (("published_open", "pub"), ("governed_open", "gov_open"), ("reported_close", "rep"), ("governed_close", "gov"))),
        " ".join(f"{float(ratio(pos[k])):.4f}" for k in ("pub", "gov_open", "rep", "gov")))
    rec = j.reconcile_reported(ctx)
    add("reconciliation_zero_residual", rec["residual"] == 0 and abs(fr(rec["sum_pp"]) - (ratio(pos["gov"]) - ratio(pos["rep"]))) <= F(4, 10000), f"{float(ratio(pos['gov'])-ratio(pos['rep'])):.4f}")
    fb = j.funding_bridge(ctx)
    s_open, s_close = pos["gov_open"][0] - pos["gov_open"][1], pos["gov"][0] - pos["gov"][1]
    add("bridge_zero_residual", fb["money_residual"] == 0 and fb["pp_residual"] == 0 and eq(fb["surplus_close"] - fb["surplus_open"], s_close - s_open), f"{float(s_close-s_open):.2f}")
    fi = j.false_improvement(ctx)
    add("false_improvement", eq(fi["false_part"], (ratio(pos["rep"]) - ratio(pos["pub"])) - (ratio(pos["gov"]) - ratio(pos["gov_open"]))), f"{float((ratio(pos['rep'])-ratio(pos['pub']))-(ratio(pos['gov'])-ratio(pos['gov_open']))):.4f}")
    ac = j.acceptance_challenge(ctx)
    mine = {it["id"]: verdict(it) for it in FX["items"]}
    add("verdicts_independent", all(r["verdict"] == mine[r["id"]] == r["expected"] for r in ac["rows"]), f"{sum(1 for r in ac['rows'] if r['verdict']==mine[r['id']])}/24")
    nc = naive_credits()
    false_nc = [i for i in nc if mine[i] != "RETURN_SURPRISE"]
    add("naive_false_credits", ac["naive_false_credits"] == false_nc and len(false_nc) == 6, ",".join(false_nc))
    late, alarms = 0, 0
    for c in FX["contributions"]:
        y, m = map(int, c["month"].split("-"))
        nm = date(y + (m == 12), m % 12 + 1, 1)
        late += c["received"] > nm.replace(day=19).isoformat()
        alarms += c["received"] > nm.replace(day=19).isoformat() and c["received"] <= nm.replace(day=22).isoformat()
    s = FX["halden"]["strain_contribution"]
    late += s["trustee_bank_credit"] > s["due"]
    ta = j.tpr_assessment(ctx)
    add("contribution_timeliness", ta["failures"] == late == 3 and ta["naive_false_alarms"] == alarms == 2, f"late {late} alarms {alarms}")
    add("tpr_deadline", ta["report"]["deadline"] == bday_plus("2026-10-22", 10) == "2026-11-05" and ta["on_time"], bday_plus("2026-10-22", 10))
    di = j.data_incident(ctx)
    dl = (datetime.fromisoformat(FX["data_incident"]["controller_aware"]) + timedelta(hours=72)).isoformat(timespec="minutes")
    add("data_deadline", di["deadline"] == dl and di["decision"] == "RECORD_NOT_NOTIFY" and j.data_incident(ctx, "UNENCRYPTED_OPENED")["decision"] == "NOTIFY_AND_COMMUNICATE", dl)
    r12, r12v = j.reg12_check(ctx), j.reg12_check(ctx, "2026-10-06")
    add("reg12_window", r12["window_end"] == "2026-10-03" and r12["decision"] == "CONDITIONS_EVIDENCED" and r12v["decision"] == "ESCALATE_TO_LEGAL_ADVISERS", r12["window_end"])
    es = j.escalation(ctx)
    ops = int((datetime.fromisoformat(FX["escalations_actual"]["ops_risk"]["at"]) - datetime.fromisoformat(FX["detection"]["at"])).total_seconds() // 60)
    add("escalation_timing", es["ops_risk_min"] == ops == 160 and es["status"] == "LATE" and es["checks"]["owner"] and es["checks"]["chair"], f"ops {ops} min")
    cells = {}
    for m in FX["halden"]["members"]:
        cells[(m["status"], m["sex"])] = cells.get((m["status"], m["sex"]), 0) + 1
    supp = sum(1 for n in cells.values() if n < FX["disclosure_policy"]["k"])
    dt = j.disclosure_table(ctx)
    add("disclosure", dt["suppressed_cells"] == supp == 4 and all(x["publishable"] for x in dt["margins"]), f"{supp} cells")
    ex = j.evaluate_exercise(ctx)
    inj = {i["id"]: i for i in FX["injects"]}
    ontime = sum(1 for e in FX["team_log"] if e["decided_min"] - inj[e["inject"]]["at_min"] <= inj[e["inject"]]["deadline_min"])
    add("exercise_score", ex["on_time"] == ontime == 10 and ex["correct"] == 10 and ex["both"] == 8 and ex["wrong"] == ["I04", "I08"], f"{ex['correct']}/{ex['on_time']}/{ex['both']}")
    it = j.investigation_trace(ctx)
    add("trace_chain", chain_ok(it["chain"]) is None and it["tamper"]["first_bad"] == 13 and it["verify"]["length"] == 25, it["verify"]["head"])
    ba = j.acceptance_challenge(ctx, bugs=("a",))
    add("bug_a_caught", not eq(j.manager_credit(ctx, bugs=("a",))["twr"], r4(p["twr"] * 100)) and {"M01", "M16"} <= set(ba["mismatches"]), ",".join(ba["mismatches"]))
    pb = j.positions(ctx, bugs=("b",))
    add("bug_b_caught", not eq(pb["governed_close"]["ratio"], ratio(pos["gov"])) and set(j.acceptance_challenge(ctx, bugs=("b",))["mismatches"]) == {"M11", "M12"}, f"{pb['governed_close']['ratio']}")
    pc = j.positions(ctx, bugs=("c",))
    add("bug_c_caught", not eq(pc["governed_close"]["ratio"], ratio(pos["gov"])) and set(j.acceptance_challenge(ctx, bugs=("c",))["mismatches"]) == {"M03", "M04"}, f"{pc['governed_close']['ratio']}")
    bad = [dict(f) for f in FX["findings"]]
    bad[3] = dict(bad[3], evidence=["E18"])
    fc, fb2 = j.findings_check(ctx), j.findings_check(ctx, bad)
    add("findings_sufficiency", all(x["accepted"] for x in fc) and fb2[3]["codes"] == ["INSUFFICIENT_EVIDENCE"], "F4 mutated rejected")
    move = r4((ratio(pos["rep"]) / ratio(pos["pub"]) - 1) * 100)
    add("drift_and_severity", j.drift(ctx)["rag"] == "RED" and eq(j.drift(ctx)["move_pct"], move) and j.severity(ctx) == "S1", f"{float(move):.4f}")
    return res


def main() -> int:
    res = run()
    for n, ok, m in res:
        print("PASS" if ok else "FAIL", n, m)
    print(f"{sum(ok for _, ok, _ in res)}/{len(res)}")
    return 0 if all(ok for _, ok, _ in res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
