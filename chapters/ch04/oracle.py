#!/usr/bin/env python3
"""Independent oracle for the Chapter 4 funding card (fixture CH4-1.0.0).

Written separately from funding_card.py and never imports it. Uses only fractions.Fraction and
integer arithmetic, reads the fixture JSON directly, and re-derives every expected figure:
ratio, signed position, deficit, display state, rounding under two rules, Thought Experiment 2,
Required Investigation (1) and the Simpson weighting trap.
"""
from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

FIXTURE = Path(__file__).with_name("fixture_ch04.json")


def frac(s):
    """Parse a decimal string such as '72.8' or '-106' into an exact Fraction by hand."""
    if s is None:
        return None
    s = str(s).strip()
    neg = s.startswith("-")
    s = s.lstrip("+-")
    whole, _, dec = s.partition(".")
    f = Fraction(int(whole or "0")) + (Fraction(int(dec), 10 ** len(dec)) if dec else 0)
    return -f if neg else f


def rnd(x: Fraction, places: int, rule: str) -> str:
    """Round to 'places' decimals; return a plain string such as '87.74' or '-13.00'."""
    neg = x < 0
    m = abs(x) * 10 ** places
    q, r = divmod(m.numerator, m.denominator)
    twice = 2 * r
    if twice > m.denominator or (twice == m.denominator and (rule == "HALF_UP" or q % 2 == 1)):
        q += 1
    digits = str(q).rjust(places + 1, "0")
    out = digits[:-places] + "." + digits[-places:] if places else digits
    return ("-" if neg and q != 0 else "") + out


def pct(x: Fraction, rule: str = "HALF_UP") -> str:
    return rnd(x * 100, 2, rule) + "%"


def amt(x: Fraction, signed: bool = True) -> str:
    s = rnd(x, 2, "HALF_UP")
    return ("+" + s if signed and not s.startswith("-") else s) + "m"


def state(d: dict) -> str:
    a, o = frac(d.get("assets")), frac(d.get("obligations"))
    if d.get("plan_type") == "DC":
        return "INAPPLICABLE_DC_PLAN"
    if o is None:
        return "HELD_MISSING_OBLIGATION"
    if o < 0:
        return "INVALID_NEGATIVE_DENOMINATOR"
    if o == 0:
        if a is None:
            return "HELD_MISSING_ASSETS"
        return "UNAVAILABLE_ZERO_DENOMINATOR" if a >= 0 else "REVIEW_NEGATIVE_ASSETS"
    if a is None:
        return "HELD_MISSING_ASSETS"
    if not d.get("obligation_basis") or d.get("asset_basis") != d.get("obligation_basis"):
        return "HELD_BASIS_MISMATCH"
    if a < 0:
        return "REVIEW_NEGATIVE_ASSETS"
    return "OK"


def card(d: dict) -> dict:
    st = state(d)
    a, o = frac(d.get("assets")), frac(d.get("obligations"))
    show_pos = st in ("OK", "UNAVAILABLE_ZERO_DENOMINATOR", "REVIEW_NEGATIVE_ASSETS")
    return {"state": st,
            "ratio": a / o if st == "OK" else None,
            "ratio_display": pct(a / o) if st == "OK" else "n/a",
            "position": a - o if show_pos else None,
            "position_display": amt(a - o) if show_pos else "n/a",
            "deficit": max(o - a, Fraction(0)) if show_pos else None}


def te2(a, o, b) -> dict:
    a, o, b = frac(a), frac(o), frac(b)
    r0, r1 = a / o, (a - b) / (o - b)
    return {"before": r0, "after": r1, "change": r1 - r0, "closed_form": b * (a - o) / (o * (o - b)),
            "position_before": a - o, "position_after": (a - b) - (o - b)}


def group(plans: list[dict]) -> dict:
    A = sum(frac(p["assets"]) for p in plans)
    O = sum(frac(p["obligations"]) for p in plans)
    deficits = [max(frac(p["obligations"]) - frac(p["assets"]), Fraction(0)) for p in plans]
    surpluses = [max(frac(p["assets"]) - frac(p["obligations"]), Fraction(0)) for p in plans]
    naive = sum(frac(p["assets"]) / frac(p["obligations"]) for p in plans) / len(plans)
    return {"aggregate": A / O, "naive": naive, "gross_deficit": sum(deficits), "gross_surplus": sum(surpluses),
            "net": A - O}


def expected() -> dict:
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    out = {"cards": {d["case_id"]: card(d) for d in fx["cards"]},
           "te2": {t["case_id"]: te2(t["assets"], t["obligations"], t["benefit"]) for t in fx["thought_experiment_2"]},
           "ri1": group(fx["required_investigation_1"]["plans"]),
           "ri1_ring": group(fx["required_investigation_1"]["ring_fence_variant"]["plans"]),
           "simpson_1": group(fx["required_investigation_1"]["simpson"]["period_1"]),
           "simpson_2": group(fx["required_investigation_1"]["simpson"]["period_2"]),
           "rounding": {r["case_id"]: {"HALF_UP": pct(frac(r["assets"]) / frac(r["obligations"]), "HALF_UP"),
                                       "HALF_EVEN": pct(frac(r["assets"]) / frac(r["obligations"]), "HALF_EVEN")}
                        for r in fx["rounding_cases"]}}
    return out


if __name__ == "__main__":
    e = expected()
    for k, v in e["cards"].items():
        print(f"{k:16s} {v['state']:30s} {v['ratio_display']:>8s} {v['position_display']:>9s}")
    for k, v in e["te2"].items():
        print(f"{k:16s} {pct(v['before'])} -> {pct(v['after'])}  change {rnd(v['change'] * 100, 4, 'HALF_UP')}pp")
    for k in ("ri1", "ri1_ring", "simpson_1", "simpson_2"):
        v = e[k]
        print(f"{k:10s} aggregate {pct(v['aggregate'])} naive {pct(v['naive'])} gross deficit {amt(v['gross_deficit'], False)} net {amt(v['net'])}")
    print(e["rounding"])
