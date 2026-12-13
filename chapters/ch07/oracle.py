#!/usr/bin/env python3
"""Independent oracle for the Chapter 7 benefit schedule (fixture CH7-1.0.0).

Never imports the lab. Reads only fixture_ch07.json. Uses different arithmetic on purpose:
  - dates as proleptic ordinals and (month, day) comparisons instead of date.replace;
  - segment apportionment by explicit ordinal intervals;
  - undiscounted member totals by closed-form geometric series instead of year-by-year loops;
  - cohort year-1 cash flows from the in-payment amounts directly.
"""
from __future__ import annotations

import json
from datetime import date
from fractions import Fraction as Q
from pathlib import Path

FX = json.loads(Path(__file__).with_name("fixture_ch07.json").read_text(encoding="utf-8"))
VD = date.fromisoformat(FX["valuation_date"])
CPI = Q(FX["assumptions"]["cpi"])
G = Q(FX["assumptions"]["salary_growth"])
LAST_AGE = 89


def o(s):
    return date.fromisoformat(s).toordinal()


def anniv_ord(s: str, n: int) -> int:
    d = date.fromisoformat(s)
    y = d.year + n
    leap = (y % 4 == 0 and y % 100 != 0) or y % 400 == 0
    if d.month == 2 and d.day == 29 and not leap:
        return date(y, 3, 1).toordinal()
    return date(y, d.month, d.day).toordinal()


def whole_years(s: str, e: str) -> int:
    ds, de = date.fromisoformat(s), date.fromisoformat(e)
    n = de.year - ds.year - (1 if (de.month, de.day) < (ds.month, ds.day) else 0)
    # a 29 February start reaches its anniversary on 1 March in non-leap years
    if ds.month == 2 and ds.day == 29 and (de.month, de.day) == (2, 29):
        pass
    while n > 0 and anniv_ord(s, n) > de.toordinal():
        n -= 1
    while anniv_ord(s, n + 1) <= de.toordinal():
        n += 1
    return max(0, n)


def years_and_days(s: str, e: str) -> Q:
    n = whole_years(s, e)
    return n + Q(o(e) - anniv_ord(s, n), 365)


SEG = [(x["segment"], o(x["from"]) if x["from"] else -10**9, o(x["to"]) if x["to"] else 10**9, Q(x["increase_cap"]), x["revaluation"])
       for x in FX["statutory_parameters"]["increase_segments"]]
CAP = {s[0]: min(CPI, s[3]) for s in SEG}
HI = min(CPI, Q(FX["statutory_parameters"]["revaluation"]["higher_maximum_rate"]))
LO = min(CPI, Q(FX["statutory_parameters"]["revaluation"]["lower_maximum_rate"]))
ACT08 = o(FX["statutory_parameters"]["revaluation"]["act_2008_commencement_day"])


def split(amount: Q, s: str, e: str, extra_s4_days: int = 0) -> dict:
    a, b = o(s), o(e)
    days = {name: max(0, min(b, hi) - max(a, lo)) for name, lo, hi, _, _ in SEG}
    days["S4"] += extra_s4_days
    t = sum(days.values())
    return {k: amount * v / t for k, v in days.items()}


def credit_split(m) -> dict:
    out = {k[0]: Q(0) for k in SEG}
    for t in m.get("transfer_credits", []):
        r = o(t["received_date"])
        name = next(n for n, lo, hi, _, _ in SEG if lo <= r < hi)
        out[name] += Q(t["credited_pension_pa"])
    return out


def reval(segs: dict, term: str, npa_iso: str) -> dict:
    n = whole_years(term, npa_iso)
    pre = o(term) < ACT08
    rv = {name: (HI if (pre or r == "higher") else LO) for name, _, _, _, r in SEG}
    return {k: v * (1 + rv[k]) ** n for k, v in segs.items()}


def geo(p: Q, r: Q, k: int) -> Q:
    """p + p(1+r) + ... + p(1+r)^(k-1)."""
    return p * k if r == 0 else p * ((1 + r) ** k - 1) / r


def member(m, plan, basis):
    npa = plan["normal_pension_age"]
    by = m["birth_year"]
    npa_iso = f"{by + npa}-03-31"
    if m["status"] == "RETIRED":
        segs = {k: v + credit_split(m)[k] for k, v in split(Q(m["own_pension_pa"]), m["service_start"], m["status_date"]).items()}
        sd = date.fromisoformat(m["status_date"])
        months = min(12, (2026 - sd.year) * 12 + (4 - sd.month) - (1 if 1 < sd.day else 0))
        first_age = VD.year - by
        k = LAST_AGE - first_age + 1
        total = sum(geo(v * (1 + CAP[s] * months / 12), CAP[s], k) for s, v in segs.items())
        y1 = sum(v * (1 + CAP[s] * months / 12) for s, v in segs.items())
        return {"first_plan_year": 1, "p0": sum(segs.values()), "payments": k, "total": total, "year1": y1, "segs": segs}
    if m["status"] == "DEFERRED":
        base = {k: v + credit_split(m)[k] for k, v in split(Q(m["own_pension_pa"]), m["service_start"], m["status_date"]).items()}
        segs = reval(base, m["status_date"], npa_iso)
    else:
        sal = Q(m["pensionable_salary"])
        past = years_and_days(m["service_start"], FX["valuation_date"])
        own = sal * past / plan["accrual_denominator"]
        assert own == Q(m["own_pension_pa"]), m["member_token"]
        cr = credit_split(m)
        if basis == "EARNED":
            segs = reval({k: v + cr[k] for k, v in split(own, m["service_start"], FX["valuation_date"]).items()}, FX["valuation_date"], npa_iso)
        else:
            n = whole_years(FX["valuation_date"], npa_iso)
            fs = sal * (1 + G) ** n
            fut = years_and_days(FX["valuation_date"], npa_iso)
            tot_own = fs * (past + fut) / plan["accrual_denominator"]
            so = split(tot_own, m["service_start"], FX["valuation_date"], extra_s4_days=o(npa_iso) - o(FX["valuation_date"]))
            sc = reval(cr, FX["valuation_date"], npa_iso)
            segs = {k: so[k] + sc[k] for k in so}
    k = LAST_AGE - npa + 1
    total = sum(geo(v, CAP[s], k) for s, v in segs.items())
    return {"first_plan_year": by + npa - VD.year + 1, "p0": sum(segs.values()), "payments": k, "total": total, "year1": Q(0), "segs": segs}


def schedule(members, plan_id, basis):
    plan = FX["plans"][plan_id]
    per = {m["member_token"]: (m["status"], member(m, plan, basis)) for m in members}
    coh = {}
    for c in ("ACTIVE", "DEFERRED", "RETIRED"):
        xs = [v for s, v in per.values() if s == c]
        coh[c] = {"members": len(xs), "accrued_pa": sum((Q(m["own_pension_pa"]) + Q(m.get("transfer_credit_pa", 0)) for m in members if m["status"] == c), Q(0)),
                  "p0": sum((x["p0"] for x in xs), Q(0)), "total": sum((x["total"] for x in xs), Q(0)),
                  "member_years": sum(x["payments"] for x in xs), "year1": sum((x["year1"] for x in xs), Q(0))}
    horizon = max(x["first_plan_year"] + x["payments"] - 1 for _, x in per.values())
    return {"per_member": {t: v for t, (s, v) in per.items()}, "cohorts": coh,
            "grand_total": sum(c["total"] for c in coh.values()), "horizon": horizon}


def vesting(start: str, vd: str, years: int) -> dict:
    a = anniv_ord(start, years)
    return {"vested": a <= o(vd), "vested_inclusive": a - 1 <= o(vd), "days_after": max(0, a - o(vd)),
            "vesting_date": date.fromordinal(a).isoformat()}


def priya() -> dict:
    """Payroll dates by weekday arithmetic on ordinals; PVs by closed-form geometric series in Decimal."""
    from decimal import Decimal, localcontext
    p, cal = FX["priya_timeline"], FX["payroll_calendar"]
    hol = {o(h) for h in cal["bank_holidays"]}
    moved = {}
    d0 = date.fromisoformat(p["first_due"])
    for k in range(p["instalments"]):
        mm = d0.month + k
        y, m = d0.year + (mm - 1) // 12, (mm - 1) % 12 + 1
        nominal = date(y + (1 if m == 12 else 0), 1 if m == 12 else m + 1, 1).toordinal()
        paid = nominal
        while (paid - 1) % 7 >= 5 or paid in hol:  # date.fromordinal(1) is a Monday
            paid -= 1
        if paid != nominal:
            moved[date.fromordinal(nominal).isoformat()] = date.fromordinal(paid).isoformat()
    r = Q(p["discount_rate_annual_effective"])
    n = p["instalments"] // 12
    with localcontext() as ctx:
        ctx.prec = 40
        v = Decimal(r.denominator) / Decimal(r.denominator + r.numerator)
        annual = Decimal(p["pension_pa"]) * v * (1 - v ** n) / (1 - v)
        vm = v ** (Decimal(1) / Decimal(12))
        monthly = Decimal(p["instalment"]) * vm * (1 - vm ** (12 * n)) / (1 - vm)
        q = Decimal("0.01")
        return {"moved": moved, "annual_pv": annual.quantize(q), "monthly_pv": monthly.quantize(q)}


def expected() -> dict:
    snap = FX["census_snapshot"]
    E = schedule(snap, "MSPA", "EARNED")
    P = schedule(snap, "MSPA", "PROJECTED")
    M = schedule(FX["mldb_snapshot"], "MLDB", "EARNED")
    pan = FX["aurelia_uk_vesting_panel"]
    plan = FX["plans"]["AUK"]
    v = {}
    for m in pan["members"]:
        x = vesting(m["service_start"], pan["valuation_date"], plan["vesting_years"])
        svc = years_and_days(m["service_start"], pan["valuation_date"])
        x["accrued_pa"] = Q(m["pensionable_salary"]) * svc / plan["accrual_denominator"]
        x["refund"] = Q(plan["member_contribution_rate"]) * Q(m["pensionable_salary"]) * svc
        v[m["member_token"]] = x
    # planted bug consequences, from first principles
    m33 = next(m for m in snap if m["member_token"] == "M-1033")
    s33 = member(m33, FX["plans"]["MSPA"], "EARNED")["segs"]
    full_minus_prorated = sum(v_ * CAP[s] for s, v_ in s33.items()) * Q(11, 12)
    single = Q(0)
    for m in snap:
        if m["status"] == "DEFERRED":
            base = {k: v_ + credit_split(m)[k] for k, v_ in split(Q(m["own_pension_pa"]), m["service_start"], m["status_date"]).items()}
            n = whole_years(m["status_date"], f"{m['birth_year'] + 65}-03-31")
            single += sum(base.values()) * (1 + HI) ** n
    return {"earned": E, "projected": P, "mldb": M, "auk_panel": v,
            "bug_first_increase_excess": full_minus_prorated,
            "bug_single_cap_deferred_p0": single, "priya": priya()}


if __name__ == "__main__":
    ex = expected()
    for k in ("earned", "projected", "mldb"):
        print(k, {c: (v["members"], float(v["p0"]), float(v["total"])) for c, v in ex[k]["cohorts"].items()}, float(ex[k]["grand_total"]), ex[k]["horizon"])
