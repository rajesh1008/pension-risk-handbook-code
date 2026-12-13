#!/usr/bin/env python3
"""Independent oracle for the Chapter 2 lab (fixture CH2-1.0.0).

Written separately from plan_comparison.py and deliberately by different methods:
  * exact rational arithmetic (fractions.Fraction) rather than Decimal;
  * closed-form future values (each contribution grown by the product of LATER returns) rather
    than a year-by-year loop;
  * closed-form annuity factors (1 - v^n) / (1 - v) rather than summation;
  * a decision table for Northbridge member statuses built from a per-member ledger.
It imports nothing from plan_comparison.py. Run: python3 code/ch02_plan_comparison/oracle.py
"""
from __future__ import annotations

import json
from datetime import date
from fractions import Fraction as F
from math import prod
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent / "fixture_ch02.json"


def fx() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def pence(x: F) -> str:
    q = (abs(x) * 100 + F(1, 2)).__floor__()   # half-up to the penny on the magnitude
    s = f"{q // 100}.{q % 100:02d}"
    return "-" + s if x < 0 and q else s


def fv(contribs: list[F], returns: list[F]) -> F:
    n = len(contribs)
    return sum(contribs[t] * prod((1 + returns[s] for s in range(t + 1, n)), start=F(1)) for t in range(n))


def af(n: int, i: F) -> F:
    if i == 0:
        return F(n)
    v = 1 / (1 + i)
    return (1 - v ** n) / (1 - v)


def tiny(f: dict, scenario: str, years: int | None = None, i: F = F(0)) -> dict:
    sal = [F(s) for s in f["employee"]["salaries_gbp"]]
    r = [F(x) for x in f["return_scenarios"][scenario]]
    c = [s * F(f["dc_plan"]["contribution_rate"]) for s in sal]
    n = years or f["longevity"]["expected_payment_years"]
    pot = fv(c, r)
    pension = F(f["db_plan"]["accrual_fraction"]) * f["employee"]["service_years_in_plan"] * sal[-1]
    cost = pension * af(n, i)
    return {"pot": pot, "dc_pension": pot / af(n, i), "db_pension": pension, "db_cost": cost, "surplus": pot - cost}


def hybrid(f: dict, scenario: str, reading: str) -> dict:
    sal = [F(s) for s in f["employee"]["salaries_gbp"]]
    c = [s * F(f["hybrid_plan"]["pay_credit_rate"]) for s in sal]
    r = [F(x) for x in f["return_scenarios"][scenario]]
    g = F(f["hybrid_plan"]["minimum_return"])
    assets = fv(c, r)
    if reading == "ANNUAL_RATCHET":
        guaranteed = fv(c, [x if x > g else g for x in r])
    else:
        guaranteed = max(assets, fv(c, [g] * len(r)))
    return {"assets": assets, "guaranteed": guaranteed, "shortfall": max(F(0), guaranteed - assets)}


# Measures that make sense for each risk-bearing category (independent restatement of the rule).
MEASURES = {
    "DB": {"funded_ratio", "deficit", "contribution_schedule"},
    "HYBRID_SPONSOR_RISK": {"funded_ratio_of_guarantee", "guarantee_shortfall", "contribution_timeliness"},
    "DC": {"contribution_timeliness", "suspense", "member_investment_outcomes"},
}


def funded_ratio_allowed(category: str) -> bool:
    return "funded_ratio" in MEASURES.get(category, set()) or "funded_ratio_of_guarantee" in MEASURES.get(category, set())


def northbridge(f: dict, as_of: str) -> dict:
    nb = f["northbridge"]
    cut, due_day = date.fromisoformat(as_of).toordinal(), date.fromisoformat(nb["due_date"]).toordinal()
    rate = F(nb["employer_rate"]) + F(nb["employee_rate"])
    ledger: dict = {m["member_id"]: [] for m in nb["members"]}
    suspense = F(0)
    for rc in nb["receipts"]:
        day = date.fromisoformat(rc["received"]).toordinal()
        if day > cut:
            continue
        if rc["member_id"] is None:
            suspense += F(rc["amount"])
        else:
            ledger[rc["member_id"]].append((day, F(rc["amount"])))
    status, outstanding = {}, {}
    for m in nb["members"]:
        due = F(m["pensionable_pay"]) * rate
        got = sum((a for _, a in ledger[m["member_id"]]), F(0))
        early = sum((a for d, a in ledger[m["member_id"]] if d <= due_day), F(0))
        table = [
            (got == 0 and cut <= due_day, "NOT_YET_DUE"),
            (got == 0, "MISSING"),
            (0 < got < due, "UNDERPAID"),
            (got > due, "OVERPAID"),
            (got == due and early == due, "ON_TIME"),
            (got == due and early < due, "LATE_PAID"),
        ]
        status[m["member_id"]] = next(label for cond, label in table if cond)
        if status[m["member_id"]] in ("MISSING", "UNDERPAID") and cut > due_day:
            outstanding[m["member_id"]] = cut - due_day
    total_due = sum(F(m["pensionable_pay"]) * rate for m in nb["members"])
    allocated = sum(a for v in ledger.values() for _, a in v)
    return {"total_due": total_due, "allocated": allocated, "suspense": suspense, "status": status,
            "outstanding": outstanding, "total_only_difference": allocated + suspense - total_due,
            "review": sorted(k for k, d in outstanding.items() if d >= nb["material_significance_review_days"])}


if __name__ == "__main__":
    f = fx()
    for s in f["return_scenarios"]:
        t = tiny(f, s)
        print(f"{s:>10}: pot {pence(t['pot'])} DB surplus {pence(t['surplus'])}")
    for i in (F(0), F(3, 100)):
        b, l = tiny(f, "baseline", 20, i), tiny(f, "baseline", 25, i)
        print(f"longevity i={float(i):.2f}: DB cost {pence(b['db_cost'])} -> {pence(l['db_cost'])}")
    for s in ("down", "early_good", "volatile"):
        print(s, {rd: pence(hybrid(f, s, rd)["shortfall"]) for rd in ("ANNUAL_RATCHET", "MATURITY_UNDERPIN")})
    for d in f["northbridge"]["as_of_dates"]:
        n = northbridge(f, d)
        print(d, pence(n["allocated"]), pence(n["suspense"]), pence(n["total_only_difference"]), n["review"])
