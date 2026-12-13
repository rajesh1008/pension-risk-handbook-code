#!/usr/bin/env python3
"""Facts for the expert case conference "The plan that improves on paper and runs out of cash" and the advanced
executable case walkthrough. Every figure quoted in packets/case_conference_plan_runs_out_of_cash.md (inputs only),
assessor/case_conference_plan_runs_out_of_cash_key.md and manuscript/back/advanced_case_walkthrough.md is produced
here from the live engine (cash_call.py) or, for the Part 1 hand calculation, from exact fractions.

Run: python3 code/advanced_case/conference.py  (prints the facts as JSON; planning/_facts_advanced_case.out keeps a copy)
"""
from __future__ import annotations

import json
import sys
from fractions import Fraction as Fr
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT / "code") not in sys.path:
    sys.path.insert(0, str(ROOT / "code"))

from advanced_case import cash_call as cc  # noqa: E402
from advanced_case import oracle  # noqa: E402

CONFERENCE_ID = "ECC-1.0.0"


def _r(x: Fr, dp: int = 2) -> str:
    return oracle.rnd(x, dp)


def part1() -> dict:
    """The Chapter 1 first attempt (Table 1.12), recomputed exactly."""
    s1, s2, i = Fr(98, 100), Fr(97, 100), Fr(4, 100)
    v = 1 / (1 + i)
    return {"survival_2y": _r(s1 * s2, 4), "expected_payment": _r(10000 * s1 * s2), "pv_contingent": _r(10000 * s1 * s2 * v ** 2),
            "pv_certain": _r(10000 * v ** 2), "pv_one_year": _r(10000 * s1 * v), "pv_split": _r(5000 * s1 * v + 5000 * s1 * s2 * v ** 2),
            "survival_value": _r(10000 * v ** 2 - 10000 * s1 * s2 * v ** 2), "pv_at_3pct": _r(10000 * s1 * s2 / Fr(103, 100) ** 2),
            "near_miss_once": _r(10000 * s1 * s2 * v), "near_miss_uncond": _r(10000 * s2 * v ** 2)}


def member_on_scheme_basis(F: dict) -> dict:
    """Part 2-3 bridge: the same 10,000 promise discounted on the scheme's technical-provisions basis before and after
    the stress; the cash still owed on the day is unchanged."""
    s = Fr(98, 100) * Fr(97, 100)
    y0 = oracle.fr(F["market"]["gilt_yield"]) + oracle.fr(next(b["spread"] for b in F["bases"] if b["id"] == "TECHNICAL_PROVISIONS"))
    worst = max(p["cum_bp"] for p in F["stress_path"])
    y1 = y0 + Fr(worst, 10000)
    return {"tp_rate_base": _r(y0 * 100, 2), "tp_rate_stressed": _r(y1 * 100, 2), "pv_base": _r(10000 * s / (1 + y0) ** 2),
            "pv_stressed": _r(10000 * s / (1 + y1) ** 2), "fall": _r(10000 * s / (1 + y0) ** 2 - 10000 * s / (1 + y1) ** 2),
            "cash_due_if_alive": "10000.00"}


def facts() -> dict:
    E = cc.load()
    T = cc.load_teaching()
    F = oracle.fx_load("fixture_adv_2.json")
    fs = cc.funded_status(E)
    v0 = cc.valuation(E, 0)
    worst = max(p["cum_bp"] for p in E["stress_path"])
    vw = cc.valuation(E, worst)
    led = cc.run_ledger(E)
    br = cc.bridge(E)
    lad = cc.ladder(E)
    ac = cc.acceptance_challenge(E)
    o = oracle.run()
    fs_t = cc.funded_status(T)
    R = cc.variant(E, ldi_policy={"target_leverage": "3.00"})
    oR, cR = cc.outcome(R), cc.calls(R)
    bc = oracle.bug_catch()
    out = {
        "conference": CONFERENCE_ID, "fixture": E["fixture_id"], "teaching_fixture": T["fixture_id"], "engine_fingerprint": cc.fingerprint(E),
        "teaching": {"ratio_before": cc.pct(fs_t["rows"][0]["ratio"], 2),
                     "ratio_after": cc.pct(fs_t["rows"][1]["ratio"], 2), "shortfall": str(cc.q2(cc.run_ledger(T)["misses"][0]["shortfall"])),
                     "bridge": str(cc.q2(cc.bridge(T)["required"])), "closing": str(cc.q2(cc.run_ledger(T)["closing"])),
                     "hours": str(cc.q2(cc.run_ledger(T)["cures"][0]["hours"])), "tie": cc.teaching_tie(T)["ok"]},
        "part1": part1(), "member": member_on_scheme_basis(F),
        "valuation_base": {"t1": cc.money(v0["t1"]), "mmf": cc.money(v0["mmf"]), "gilt": cc.money(v0["gilt"]), "credit": cc.money(v0["credit"]),
                           "equity": cc.money(v0["equity"]), "property": cc.money(v0["property"]), "ldi_pv": cc.money(v0["ldi_pv"]),
                           "ldi_nav": cc.money(v0["ldi_nav"]), "assets": cc.money(v0["assets"]),
                           "liabilities": {k: cc.money(x) for k, x in v0["liabilities"].items()},
                           "leverage": str(cc.q4(v0["ldi_pv"] / v0["ldi_nav"]))},
        "valuation_worst": {"bp": str(worst), "assets": cc.money(vw["assets"]), "liabilities": {k: cc.money(x) for k, x in vw["liabilities"].items()},
                            "ldi_pv": cc.money(vw["ldi_pv"]), "gilt": cc.money(vw["gilt"]), "credit": cc.money(vw["credit"])},
        "funded": [{"point": r["point"], "basis": r["basis"], "assets": cc.money(r["assets"]), "liabilities": cc.money(r["liabilities"]),
                    "surplus": cc.money(r["surplus"]), "ratio": cc.pct(r["ratio"])} for r in fs["rows"]],
        "change_pp": {k: str(cc.q4(x)) for k, x in fs["change_pp"].items()},
        "hedge_ratio": cc.pct(cc.hedge_ratio(E) * 100, 2),
        "calls": [{"id": c["id"], "date": c["date"].isoformat(), "bp": str(c["bp"]), "pv": cc.money(c["pv"]), "nav_before": cc.money(c["nav_before"]),
                   "leverage_before": str(cc.q4(c["leverage_before"])), "amount": cc.money(c["amount"])} for c in cc.calls(E)],
        "calls_total": cc.money(sum((c["amount"] for c in cc.calls(E)), cc.ZERO)),
        "value_points": {t["id"]: [cc.value_point(E, t)[0].isoformat(), cc.value_point(E, t)[1]] for t in E["trades"]},
        "value_points_weekdays": {t["id"]: [cc.value_point(E, t, cc.method_for(("d",)))[0].isoformat(), cc.value_point(E, t, cc.method_for(("d",)))[1]] for t in E["trades"]},
        "ledger": [{"date": e["date"], "time": e["time"], "id": e["id"], "amount": cc.money(e["amount"]), "balance": cc.money(e["balance"]), "note": e["note"]} for e in led["log"]],
        "misses": [{"id": m["id"], "date": m["date"].isoformat(), "cutoff": m["cutoff"], "amount": cc.money(m["amount"]), "shortfall": cc.money(m["shortfall"])} for m in led["misses"]],
        "cures": [{"id": c["id"], "cured": c["cured"].isoformat(sep=" "), "hours": str(cc.q2(c["hours"]))} for c in led["cures"]],
        "total_shortfall": cc.money(led["total_shortfall"]), "bridge": cc.money(br["required"]), "bridge_at": br["id"],
        "min_opening_cash": cc.money(br["min_opening_cash"]), "opening_cash": cc.money(cc.opening_cash(E)), "closing": cc.money(led["closing"]),
        "chain": {"head": led["head"][:16], "events": len(led["log"])},
        "ladder": {"best_case_bridge": cc.money(lad["best_case_bridge"]), "buffer": cc.money(lad["buffer"]),
                   "sources": [{"source": s["source"], "value": cc.money(s["value"]), "date": s["date"].isoformat(), "time": s["time"]} for s in lad["sources"]],
                   "rows": [{"id": r["id"], "at": r["at"].isoformat(sep=" "), "available": cc.money(r["available"]), "required": cc.money(r["required"]),
                             "gap": cc.money(r["gap"])} for r in lad["rows"]]},
        "counterfactuals": {k: {"status": v["status"], "misses": [(a, cc.money(b)) for a, b in v["misses"]], "total": cc.money(v["total_shortfall"]),
                                "bridge": cc.money(v["bridge"]), "drawn": cc.money(v["drawn"]), "closing": cc.money(v["closing"])} for k, v in cc.counterfactuals(E).items()},
        "twists": {k: {"status": v["status"], "misses": [(a, cc.money(b)) for a, b in v["misses"]], "total": cc.money(v["total_shortfall"]),
                       "bridge": cc.money(v["bridge"])} for k, v in cc.twists(E).items()},
        "bugs": {k: {"status": v["status"], "total": cc.money(v["total_shortfall"]), "hidden": cc.money(v["hidden_shortfall"]),
                     "buffer": cc.money(v["buffer"]), "overstatement": cc.money(v["buffer_overstatement"])} for k, v in cc.bug_effects(E).items()},
        "acceptance": {"rows": [(r["id"], r["verdict"], r["codes"], r["naive"]) for r in ac["rows"]], "accepted": ac["accepted"],
                       "refused": len(ac["refused"]), "naive_false_accepts": ac["naive_false_accepts"], "naive_false_rejects": ac["naive_false_rejects"],
                       "codes_raised": ac["codes_raised"], "all_as_expected": ac["all_as_expected"]},
        "reassessment": {"version": CONFERENCE_ID + "-R", "change": "LDI manager restores leverage to 3.00 instead of 3.25",
                         "calls": [(c["id"], cc.money(c["amount"])) for c in cR], "status": oR["status"],
                         "misses": [(a, cc.money(b)) for a, b in oR["misses"]], "total": cc.money(oR["total_shortfall"]),
                         "bridge": cc.money(oR["bridge"]), "closing": cc.money(oR["closing"]),
                         "ratios_unchanged": cc.funded_status(R)["rows"] == fs["rows"]},
        "oracle": {"passed": o["passed"], "total": o["total"]},
        "bug_catch": {b: [x[:3] for x in f] for b, f in bc.items()},
    }
    return out


if __name__ == "__main__":
    print(json.dumps(facts(), indent=1, default=str))
