#!/usr/bin/env python3
"""Independent oracle for Chapter 3 (standard library only).

Uses fractions.Fraction for exact rational arithmetic and math.exp for continuous
compounding. It never imports pv_worksheet, so agreement between the two is evidence,
not circularity. Fixture: fixture_ch03.json (CH3-1.0.0).
"""
from __future__ import annotations

import json
import math
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture_ch03.json"


def F(x) -> Fraction:
    if isinstance(x, Fraction):
        return x
    if isinstance(x, Decimal):
        return Fraction(x)
    return Fraction(str(x))


def load() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def df_annual(rate, years) -> Fraction:
    r, t = F(rate), F(years)
    if t.denominator == 1 and t.numerator >= 0:
        return 1 / (1 + r) ** t.numerator
    # fractional years: (1+r)^(-t) via float then Fraction; oracle callers prefer integer t
    return Fraction(math.exp(-float(t) * math.log(1 + float(r))))


def df_discrete(rate, years, m: int) -> Fraction:
    r, t = F(rate), F(years)
    base = 1 + r / m
    n = m * t
    if n.denominator == 1 and n.numerator >= 0:
        return 1 / base ** n.numerator
    return Fraction(math.exp(-float(n) * math.log(float(base))))


def df_continuous(rate, years) -> Fraction:
    return Fraction(math.exp(-float(F(rate)) * float(F(years))))


def df(rate, years, convention: str = "annual") -> Fraction:
    if convention == "continuous":
        return df_continuous(rate, years)
    m = {"annual": 1, "semiannual": 2, "quarterly": 4, "monthly": 12}[convention]
    return df_discrete(rate, years, m)


def pv_single(amount, rate, years, convention: str = "annual") -> Fraction:
    return F(amount) * df(rate, years, convention)


def fisher_real(nominal, inflation) -> Fraction:
    return (1 + F(nominal)) / (1 + F(inflation)) - 1


def fisher_linear(nominal, inflation) -> Fraction:
    return F(nominal) - F(inflation)


def pv_flows(flows, rate) -> Fraction:
    return sum((F(a) * df_annual(rate, t) for t, a in flows), Fraction(0))


def geometric(years: int, runoff) -> list:
    g = F(runoff)
    return [(t, g ** (t - 1)) for t in range(1, years + 1)]


def mercia_flows(fx: dict) -> list:
    m = fx["mercia_ladder"]
    shape = geometric(m["years"], m["runoff_factor"])
    scale = F(m["base_pv_m"]) / pv_flows(shape, m["base_rate"])
    # match module's 6-dp money rounding
    return [(t, Fraction(round(scale * s * 10**6), 10**6)) for t, s in shape]


def duration(flows, rate) -> Fraction:
    p = pv_flows(flows, rate)
    return sum((F(t) * F(a) * df_annual(rate, t) for t, a in flows), Fraction(0)) / p


def annuity_due(n: int, rate) -> Fraction:
    return sum((df_annual(rate, k) for k in range(n)), Fraction(0))


def solve_rate(flows, target, lo=Fraction(-1, 20), hi=Fraction(1, 5), iters=200) -> Fraction:
    target = F(target)
    for _ in range(iters):
        mid = (lo + hi) / 2
        if pv_flows(flows, mid) > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def acceptance(fx: dict | None = None) -> dict:
    fx = fx or load()
    flows = mercia_flows(fx)
    m = fx["mercia_ladder"]
    base = F(m["base_rate"])
    rows = []
    for bp in m["shifts_bp"]:
        r = base + F(bp) / 10000
        p = pv_flows(flows, r)
        rows.append({"shift_bp": bp, "rate": r, "pv": p, "deficit": p - F(m["assets_before_m"]),
                     "funded_pct": 100 * F(m["assets_before_m"]) / p})
    r_star = solve_rate(flows, m["target_pv_m"])
    after_pv = pv_flows(flows, r_star)
    return {"rows": rows, "rate_for_target": r_star, "fall_bp": (base - r_star) * 10000,
            "duration": duration(flows, base),
            "opening_after": {"deficit": after_pv - F(m["assets_after_m"]),
                              "funded_pct": 100 * F(m["assets_after_m"]) / after_pv},
            "total_cash": sum((F(a) for _, a in flows), Fraction(0))}


def mismatch(fx: dict | None = None) -> dict:
    fx = fx or load()
    fis = fx["fisher"]
    m = fx["mercia_ladder"]
    real = [(t, F(6) * s) for t, s in geometric(m["years"], m["runoff_factor"])]
    nom = [(t, a * (1 + F(fis["inflation"])) ** t) for t, a in real]
    rr = fisher_real(fis["nominal_rate"], fis["inflation"])
    correct = pv_flows(real, rr)
    return {
        "correct": correct,
        "nominal_check": pv_flows(nom, fis["nominal_rate"]),
        "real_at_nominal": pv_flows(real, fis["nominal_rate"]),
        "nominal_at_real": pv_flows(nom, rr),
        "real_at_linear": pv_flows(real, fisher_linear(fis["nominal_rate"], fis["inflation"])),
        "real_rate": rr,
    }


def ch01_contingent(fx: dict | None = None) -> dict:
    fx = fx or load()
    c = fx["daniel"]["ch01_contingent"]
    exp = F(c["amount"]) * F(c["survival"][0]) * F(c["survival"][1])
    return {"at_4": exp * df_annual(c["rate_before"], 2),
            "at_3": exp * df_annual(c["rate_after"], 2)}


def fisher_identity(nominal, inflation, years: int) -> dict:
    rr = fisher_real(nominal, inflation)
    nominal_cash = (1 + F(inflation)) ** years * 100
    return {"nominal_route": pv_single(nominal_cash, nominal, years),
            "real_route": pv_single(100, rr, years),
            "real_rate": rr}


if __name__ == "__main__":
    fx = load()
    a = acceptance(fx)
    print(f"oracle duration {float(a['duration']):.6f}")
    print(f"oracle rate for 106m {float(a['rate_for_target'])*100:.6f}% fall {float(a['fall_bp']):.2f} bp")
    o = a["opening_after"]
    print(f"oracle opening after deficit {float(o['deficit']):.6f}m funded {float(o['funded_pct']):.6f}%")
    m = mismatch(fx)
    print(f"oracle Fisher identity |delta| {abs(float(m['correct']-m['nominal_check'])):.3e}")
    print(f"oracle real@nominal error {float(m['real_at_nominal']-m['correct']):.4f}")
