#!/usr/bin/env python3
"""Independent oracle for the Chapter 5 meeting map (fixture CH5-1.0.0).

It never imports the lab module. Ownership is derived by scanning the fixture's rule table
(rows: regime, decision type, step, role, legal reference), a different encoding from the lab's
in-code AUTHORITY matrix. Arithmetic is exact (fractions) with integer-only rounding.
"""
from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

FIXTURE = Path(__file__).with_name("fixture_ch05.json")


def fx() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _r2(x: Fraction) -> str:
    """Round half away from zero to two places using integers only."""
    sign = "-" if x < 0 else ""
    y = abs(x) * 100
    q, rem = divmod(y.numerator, y.denominator)
    if 2 * rem >= y.denominator:
        q += 1
    return f"{sign}{q // 100}.{q % 100:02d}"


def m(x: Fraction, signed: bool = False) -> str:
    s = _r2(x) + "m"
    return "+" + s if signed and x > 0 else s


def pct(x: Fraction) -> str:
    return _r2(x * 100) + "%"


def regime(data: dict, setting: str, plan_id: str) -> str | None:
    for p in data["settings"][setting]["plans"]:
        if p["plan_id"] == plan_id:
            return p["regime"]
    return None


def rows(data: dict, reg: str, dtype: str) -> list[list[str]]:
    return [r for r in data["rule_table"] if r[0] == reg and r[1] == dtype]


def owner(data: dict, reg: str, dtype: str, step: str = "decide") -> str | None:
    hits = [r[3] for r in rows(data, reg, dtype) if r[2] == step]
    return hits[0] if hits else None


def route(data: dict, case: dict) -> dict:
    reg = regime(data, case["setting"], case["plan_id"])
    if reg == "DC_GOVERNANCE" and case["decision_type"] in ("FUNDING_ASSUMPTION_CHANGE", "RECOVERY_PLAN_CHANGE",
                                                             "ACCOUNTING_ASSUMPTION_CHANGE"):
        return {"outcome": "REJECTED", "error": "INAPPLICABLE_DECISION"}
    rs = rows(data, reg, case["decision_type"])
    if not rs:
        return {"outcome": "REJECTED", "error": "UNKNOWN_ROUTE"}
    dec = owner(data, reg, case["decision_type"])
    if case.get("attempted_approver") and case["attempted_approver"] != dec:
        return {"outcome": "REJECTED", "error": "AUTHORITY_VIOLATION"}
    out = {"outcome": "ROUTED"}
    for r in rs:
        out.setdefault(r[2], r[3])
    return out


def sequence(data: dict, reg: str, dtype: str) -> list[tuple[str, str]]:
    return [(r[2], r[3]) for r in rows(data, reg, dtype)]


def movement(data: dict) -> dict:
    mv = data["movement"]
    a0, o0 = Fraction(mv["open"]["assets"]), Fraction(mv["open"]["obligations"])
    a1, o1 = Fraction(mv["close"]["assets"]), Fraction(mv["close"]["obligations"])
    return {"deficit_open": m(o0 - a0), "deficit_close": m(o1 - a1), "deficit_change": m(o1 - a1 - o0 + a0, True),
            "ratio_open": pct(a0 / o0), "ratio_close": pct(a1 / o1), "asset_change": m(a1 - a0, True),
            "obligation_change": m(o1 - o0, True), "asset_change_pct": pct((a1 - a0) / a0),
            "obligation_change_pct": pct((o1 - o0) / o0)}


def recovery(data: dict) -> dict:
    rp, mv = data["recovery_plan"], data["movement"]
    d1 = Fraction(mv["close"]["obligations"]) - Fraction(mv["close"]["assets"])
    cur, n = Fraction(rp["annual_contribution"]), rp["years"]
    return {"current_annual": m(cur), "spread_13_over_4": m(d1 / n), "extra_per_year": m(d1 / n - cur),
            "extra_over_4": m(d1 - cur * n)}


def mortality(data: dict) -> dict:
    mv = data["movement"]
    a1, o1 = Fraction(mv["close"]["assets"]), Fraction(mv["close"]["obligations"])
    o2 = o1 + o1 * Fraction(data["mortality_update"]["obligation_uplift"])
    return {"obligation_after": m(o2), "ratio_after": pct(a1 / o2), "deficit_after": m(o2 - a1)}


def expected() -> dict:
    data = fx()
    return {"movement": movement(data), "recovery": recovery(data), "mortality": mortality(data),
            "routes": {c["case_id"]: route(data, c) for c in data["routing_cases"]}}


if __name__ == "__main__":
    print(json.dumps(expected(), indent=2))
