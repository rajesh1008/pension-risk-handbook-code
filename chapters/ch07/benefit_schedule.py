#!/usr/bin/env python3
"""Chapter 7 lab: benefit cash-flow schedule (fixture CH7-1.0.0, consuming the CH6-1.0.0 accepted census).

Standard library only. Every amount is an exact Fraction of the plan currency; floats are refused.

Pipeline (each step writes to an append-only, hash-chained audit trail):
  1. reconcile_with_ch06 - the frozen census snapshot in the CH7 fixture must equal the live Chapter 6 output
                           (23 accepted: 9 active, 6 deferred, 8 retired; accrued 171,300 / 51,300 / 111,300 pa).
  2. vesting_status      - anniversary convention, with the inclusive reading used only to flag members whose
                           vested status depends on the convention (the acceptance challenge).
  3. segments            - each member's pension apportioned by days of service to S1-S4, which carry the
                           revaluation rate (higher / lower) and the increase cap in payment (0 / 5% / 2.5% / 2.5%).
  4. commencement        - the annual pension at the first plan year of payment: statutory revaluation for deferreds
                           and for actives on the EARNED basis; salary growth and future service on the PROJECTED basis.
  5. member_schedule     - annual cash flows by plan year (no decrements, undiscounted, truncated after age 89).
  6. build_schedule      - cohort schedules, reconciliation tables and the audit trail.
Planted teaching bugs: vested_by_calendar_year, revalue_single_cap, first_increase_full.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

FIXTURE = Path(__file__).with_name("fixture_ch07.json")
COHORTS = ("ACTIVE", "DEFERRED", "RETIRED")
BASES = ("EARNED", "PROJECTED")


class ScheduleError(Exception):
    """Base class for benefit schedule errors."""


class ReconciliationError(ScheduleError):
    """An identity that must hold does not."""


class InapplicableMeasureError(ScheduleError):
    """A defined benefit measure was requested for an arrangement that has no defined benefit promise."""


class VestingRuleError(ScheduleError):
    """A plan vesting rule breaches a stated legal maximum."""


class DataBoundaryError(ScheduleError):
    """A member's dates put them outside what the cohort rules can project (flagged, never silently dropped)."""


# ------------------------------------------------------------------ primitives
def load_fixture(path: Path | None = None) -> dict:
    return json.loads((path or FIXTURE).read_text(encoding="utf-8"))


def _d(s):
    return None if s is None else date.fromisoformat(s)


def _f(x) -> Fraction:
    if isinstance(x, float):
        raise TypeError("floats are refused; use int, str or Fraction")
    return Fraction(x)


def money(x: Fraction, places: int = 2) -> str:
    q = Fraction(10) ** places
    n = x * q
    r = (n.numerator * 2 + n.denominator) // (2 * n.denominator) if n >= 0 else -((-n.numerator * 2 + n.denominator) // (2 * n.denominator))
    s = f"{abs(r) // int(q):,}"
    if places:
        s += "." + str(abs(r) % int(q)).zfill(places)
    return ("-" if r < 0 else "") + s


def add_years(d: date, n: int, leap_rule: str = "MARCH_1") -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:  # 29 February in a non-leap target year
        return date(d.year + n, 3, 1) if leap_rule == "MARCH_1" else date(d.year + n, 2, 28)


def completed_anniversaries(start: date, end: date, leap_rule: str = "MARCH_1") -> int:
    if end < start:
        return 0
    n = end.year - start.year
    while n > 0 and add_years(start, n, leap_rule) > end:
        n -= 1
    return n


def service_years(start: date, end: date, leap_rule: str = "MARCH_1") -> Fraction:
    """ANNIVERSARY convention: completed anniversaries plus remaining days / 365."""
    n = completed_anniversaries(start, end, leap_rule)
    last = add_years(start, n, leap_rule)
    return n + Fraction((end - last).days, 365)


def npa_date(birth_year: int, npa: int) -> date:
    return date(birth_year + npa, 3, 31)


def plan_year_index(d: date, vd: date) -> int:
    """Plan year 1 begins the day after the valuation date (1 April 2026)."""
    return d.year - vd.year + (1 if (d.month, d.day) >= (4, 1) else 0)


# ------------------------------------------------------------------ audit trail
class AuditTrail:
    """Append-only, hash-chained record of every step that changed or classified an amount."""

    def __init__(self):
        self._e: list[dict] = []

    def write(self, member: str, step: str, detail: dict) -> None:
        prev = self._e[-1]["hash"] if self._e else "0" * 16
        body = json.dumps({"member": member, "step": step, "detail": detail, "prev": prev}, sort_keys=True, default=str)
        self._e.append({"seq": len(self._e) + 1, "member": member, "step": step, "detail": detail,
                        "prev": prev, "hash": hashlib.sha256(body.encode()).hexdigest()[:16]})

    @property
    def entries(self) -> tuple:
        return tuple(copy.deepcopy(self._e))

    def digest(self) -> str:
        return self._e[-1]["hash"] if self._e else "0" * 16

    def verify(self) -> bool:
        prev = "0" * 16
        for e in self._e:
            body = json.dumps({"member": e["member"], "step": e["step"], "detail": e["detail"], "prev": prev}, sort_keys=True, default=str)
            if e["prev"] != prev or hashlib.sha256(body.encode()).hexdigest()[:16] != e["hash"]:
                return False
            prev = e["hash"]
        return True


# ------------------------------------------------------------------ step 1: reconcile with Chapter 6
def reconcile_with_ch06(fx: dict) -> dict:
    """Re-run the Chapter 6 pipeline and compare it with the frozen snapshot. Any difference stops the schedule."""
    here = Path(__file__).resolve().parents[1]
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    from ch06_membership_data import census_validator as cv  # the only place Chapter 7 touches Chapter 6 code
    c = cv.build_census(cv.load_fixture())
    live = {t: (m["status"], m["birth_year"], m["pensionable_salary"], m["own_pension_pa"], m["transfer_credit_pa"])
            for t, m in c["accepted"].items()}
    snap = {m["member_token"]: (m["status"], m["birth_year"], None if m["pensionable_salary"] is None else Fraction(m["pensionable_salary"]),
                                Fraction(m["own_pension_pa"]), Fraction(m["transfer_credit_pa"])) for m in fx["census_snapshot"]}
    diffs = sorted(set(live) ^ set(snap)) + sorted(t for t in set(live) & set(snap) if live[t] != snap[t])
    counts = {k: sum(1 for v in snap.values() if v[0] == k) for k in COHORTS}
    accrued = {k: sum((v[3] + v[4] for v in snap.values() if v[0] == k), Fraction(0)) for k in COHORTS}
    accrued["TOTAL"] = sum(accrued.values(), Fraction(0))
    exp = fx["consumes"]
    out = {"live_fixture": c["fixture_id"], "members": len(snap), "counts": counts, "accrued_pa": accrued, "differences": diffs,
           "matches": not diffs and counts == exp["expected_counts"]
                      and {k: int(v) for k, v in accrued.items()} == exp["expected_accrued_pa"]}
    if not out["matches"]:
        raise ReconciliationError(f"CH7 snapshot does not reconcile to CH6: {diffs or (counts, accrued)}")
    return out


# ------------------------------------------------------------------ step 2: vesting
def vesting_status(service_start: str, valuation_date: str, years: int, leap_rule: str = "MARCH_1") -> dict:
    s, vd = _d(service_start), _d(valuation_date)
    anniv = add_years(s, years, leap_rule)
    inclusive = anniv - timedelta(days=1)
    vested = anniv <= vd
    vested_incl = inclusive <= vd
    days_after = (anniv - vd).days
    if vested and anniv == vd:
        flag = "VESTED_ON_VALUATION_DATE"
    elif vested:
        flag = "VESTED"
    elif days_after == 1:
        flag = "VESTS_DAY_AFTER_VALUATION"
    else:
        flag = "NOT_VESTED"
    return {"vesting_date": anniv.isoformat(), "vesting_date_inclusive": inclusive.isoformat(), "vested": vested,
            "vested_inclusive": vested_incl, "convention_sensitive": vested != vested_incl,
            "days_after_valuation": max(0, days_after), "flag": flag,
            "service_at_valuation": service_years(s, vd, leap_rule)}


def dc_qualifying_status(service_start: str, valuation_date: str, days: int, applies_from: str) -> dict:
    """The 30-day rule for money purchase only benefits (anniversary-style: completed on start + 30 days)."""
    s, vd = _d(service_start), _d(valuation_date)
    if s < _d(applies_from):
        return {"applies": False, "qualified": None}
    q = s + timedelta(days=days)
    return {"applies": True, "qualifying_date": q.isoformat(), "qualified": q <= vd,
            "qualified_inclusive": q - timedelta(days=1) <= vd, "days_after_valuation": max(0, (q - vd).days),
            "convention_sensitive": (q <= vd) != (q - timedelta(days=1) <= vd)}


# ------------------------------------------------------------------ step 3: segments
def segment_table(fx: dict) -> list[dict]:
    out = []
    for s in fx["statutory_parameters"]["increase_segments"]:
        out.append({"segment": s["segment"], "from": _d(s["from"]) or date.min, "to": _d(s["to"]) or date.max,
                    "increase_cap": _f(s["increase_cap"]), "revaluation": s["revaluation"]})
    return out


def segment_days(start: date, end: date, table: list[dict]) -> dict[str, int]:
    return {s["segment"]: max(0, (min(end, s["to"]) - max(start, s["from"])).days) for s in table}


def segment_of(d: date, table: list[dict]) -> str:
    for s in table:
        if s["from"] <= d < s["to"]:
            return s["segment"]
    raise ScheduleError(f"no segment for {d}")


def apportion(amount: Fraction, days: dict[str, int]) -> dict[str, Fraction]:
    tot = sum(days.values())
    if tot == 0:
        raise DataBoundaryError("zero days of service to apportion")
    return {k: amount * v / tot for k, v in days.items()}


def _add(a: dict, b: dict) -> dict:
    return {k: a.get(k, Fraction(0)) + b.get(k, Fraction(0)) for k in sorted(set(a) | set(b))}


# ------------------------------------------------------------------ step 4: commencement
def revaluation_factors(fx: dict, termination: date, npa_d: date, cpi: Fraction, single_cap: bool = False) -> dict[str, Fraction]:
    """Statutory minimum revaluation over complete years from termination to NPA (PSA 1993 Sch. 3)."""
    rp = fx["statutory_parameters"]["revaluation"]
    n = completed_anniversaries(termination, npa_d)
    hi = min(cpi, _f(rp["higher_maximum_rate"]))
    lo = min(cpi, _f(rp["lower_maximum_rate"]))
    before_2008_act = termination < _d(rp["act_2008_commencement_day"])
    out = {}
    for s in segment_table(fx):
        rate = hi if (single_cap or before_2008_act or s["revaluation"] == "higher") else lo
        out[s["segment"]] = (1 + rate) ** n
    out["_years"] = Fraction(n)
    return out


def _credits_by_segment(m: dict, table) -> dict[str, Fraction]:
    out: dict[str, Fraction] = {}
    for t in m.get("transfer_credits", []):
        k = segment_of(_d(t["received_date"]), table)
        out[k] = out.get(k, Fraction(0)) + _f(t["credited_pension_pa"])
    if sum(out.values(), Fraction(0)) != _f(m.get("transfer_credit_pa", 0)):
        raise ReconciliationError(f"{m['member_token']}: transfer credits do not sum to transfer_credit_pa")
    return out


def commencement(m: dict, fx: dict, plan: dict, basis: str = "EARNED", trail: AuditTrail | None = None,
                 single_cap: bool = False, retirement_age: int | None = None) -> dict:
    """Annual pension by segment in the first plan year of payment, and when that year is."""
    vd = _d(fx["valuation_date"])
    cpi = _f(fx["assumptions"]["cpi"])
    g = _f(fx["assumptions"]["salary_growth"])
    table = segment_table(fx)
    npa = plan["normal_pension_age"]
    age = retirement_age or npa
    tok, st = m["member_token"], m["status"]
    start = _d(m["service_start"])
    credits = _credits_by_segment(m, table)
    if st == "RETIRED":
        end = _d(m["status_date"])
        seg = _add(apportion(_f(m["own_pension_pa"]), segment_days(start, end, table)), credits)
        res = {"member_token": tok, "status": st, "basis": basis, "first_plan_year": 1, "first_age": vd.year - m["birth_year"],
               "segments": seg, "pension_at_commencement": sum(seg.values(), Fraction(0)), "in_payment_since": m["status_date"],
               "layers": None}
        if trail:
            trail.write(tok, "COMMENCEMENT_IN_PAYMENT", {"segments": {k: str(v) for k, v in seg.items()}, "since": m["status_date"]})
        return res
    ret_d = npa_date(m["birth_year"], age)
    if ret_d <= vd:
        raise DataBoundaryError(f"{tok}: {st} member at or past retirement age {age} at the valuation date; payment overdue, refer to administrator")
    reduction = Fraction(1)
    if age < npa:
        er = plan["early_retirement"]
        if age < er["earliest_age"]:
            raise DataBoundaryError(f"{tok}: retirement age {age} below the earliest age {er['earliest_age']}")
        reduction = 1 - _f(er["reduction_per_complete_year_early"]) * (npa - age)
    layers = None
    if st == "DEFERRED":
        term = _d(m["status_date"])
        base = _add(apportion(_f(m["own_pension_pa"]), segment_days(start, term, table)), credits)
        fac = revaluation_factors(fx, term, ret_d, cpi, single_cap)
        seg = {k: v * fac[k] * reduction for k, v in base.items()}
        detail = {"termination": term.isoformat(), "complete_years": int(fac["_years"]), "factors": {k: str(fac[k]) for k in base}}
    elif st == "ACTIVE":
        if basis not in BASES:
            raise ScheduleError(f"unknown basis {basis}")
        sal = _f(m["pensionable_salary"])
        den = plan["accrual_denominator"]
        past_days = segment_days(start, vd, table)
        past_years = service_years(start, vd)
        own = sal * past_years / den
        if own != _f(m["own_pension_pa"]):
            raise ReconciliationError(f"{tok}: own pension {own} != census {m['own_pension_pa']}")
        if basis == "EARNED":
            base = _add(apportion(own, past_days), credits)
            fac = revaluation_factors(fx, vd, ret_d, cpi, single_cap)
            seg = {k: v * fac[k] * reduction for k, v in base.items()}
            detail = {"termination": vd.isoformat(), "complete_years": int(fac["_years"]), "factors": {k: str(fac[k]) for k in base}}
        else:
            n = completed_anniversaries(vd, ret_d)
            fs = sal * (1 + g) ** n
            fut_years = service_years(vd, ret_d)
            days = _add({k: Fraction(v) for k, v in past_days.items()}, {"S4": Fraction((ret_d - vd).days)})
            tot_days = sum(days.values())
            total_own = fs * (past_years + fut_years) / den
            seg_own = {k: total_own * v / tot_days for k, v in days.items()}
            cfac = revaluation_factors(fx, vd, ret_d, cpi)
            seg_cr = {k: v * cfac[k] for k, v in credits.items()}
            seg = {k: v * reduction for k, v in _add(seg_own, seg_cr).items()}
            layers = {"accrued_at_current_salary": own, "salary_growth_on_past_service": (fs - sal) * past_years / den,
                      "future_service": fs * fut_years / den, "transfer_credit_revalued": sum(seg_cr.values(), Fraction(0)),
                      "final_salary": fs, "future_years": fut_years, "past_years": past_years}
            detail = {"final_salary": str(fs), "salary_years": n, "future_years": str(fut_years)}
    else:
        raise ScheduleError(f"unknown status {st}")
    p0 = sum(seg.values(), Fraction(0))
    res = {"member_token": tok, "status": st, "basis": basis, "first_plan_year": plan_year_index(ret_d + timedelta(days=1), vd),
           "first_age": age, "segments": seg, "pension_at_commencement": p0, "in_payment_since": None, "layers": layers,
           "reduction": reduction}
    if trail:
        trail.write(tok, f"COMMENCEMENT_{st}_{basis}", {**detail, "pension": str(p0), "first_plan_year": res["first_plan_year"],
                                                        "reduction": str(reduction)})
    return res


# ------------------------------------------------------------------ step 5: member schedule
def first_increase_months(in_payment_since: str | None, vd: date) -> int:
    """Complete months in payment at the first increase date (1 April after the valuation date)."""
    if in_payment_since is None:
        return 12
    s = _d(in_payment_since)
    inc = vd + timedelta(days=1)
    months = (inc.year - s.year) * 12 + (inc.month - s.month) - (1 if inc.day < s.day else 0)
    return max(0, min(12, months))


def member_schedule(c: dict, fx: dict, last_age: int = 89, full_first_increase: bool = False) -> dict[int, Fraction]:
    vd = _d(fx["valuation_date"])
    cpi = _f(fx["assumptions"]["cpi"])
    caps = {s["segment"]: s["increase_cap"] for s in segment_table(fx)}
    y0, a0 = c["first_plan_year"], c["first_age"]
    out: dict[int, Fraction] = {}
    if c["status"] == "RETIRED":
        m = 12 if full_first_increase else first_increase_months(c["in_payment_since"], vd)
        for k in range(0, last_age - a0 + 1):
            out[y0 + k] = sum((v * (1 + min(cpi, caps[s]) * m / 12) * (1 + min(cpi, caps[s])) ** k
                               for s, v in c["segments"].items()), Fraction(0))
    else:
        for k in range(0, last_age - a0 + 1):
            out[y0 + k] = sum((v * (1 + min(cpi, caps[s])) ** k for s, v in c["segments"].items()), Fraction(0))
    return out


# ------------------------------------------------------------------ step 6: the schedule
def build_schedule(fx: dict, basis: str = "EARNED", members: list[dict] | None = None, plan_id: str = "MSPA",
                   reconcile: bool = True) -> dict:
    trail = AuditTrail()
    rec = reconcile_with_ch06(fx) if (reconcile and members is None) else None
    plan = fx["plans"][plan_id]
    ms = copy.deepcopy(members if members is not None else fx["census_snapshot"])
    rows, comm, vest, flags = {}, {}, {}, []
    for m in sorted(ms, key=lambda x: x["member_token"]):
        tok = m["member_token"]
        if m["status"] == "ACTIVE":
            v = vesting_status(m["service_start"], fx["valuation_date"], plan["vesting_years"])
            vest[tok] = v
            trail.write(tok, "VESTING", {k: str(x) for k, x in v.items()})
            if v["flag"] != "VESTED" or v["convention_sensitive"]:
                flags.append({"member_token": tok, "flag": v["flag"], "convention_sensitive": v["convention_sensitive"]})
        c = commencement(m, fx, plan, basis, trail)
        comm[tok] = c
        rows[tok] = member_schedule(c, fx)
        trail.write(tok, "SCHEDULE", {"years": f"{min(rows[tok])}-{max(rows[tok])}", "payments": len(rows[tok]),
                                      "total": str(sum(rows[tok].values(), Fraction(0)))})
    status = {m["member_token"]: m["status"] for m in ms}
    horizon = max(max(r) for r in rows.values())
    by_cohort = {k: {y: Fraction(0) for y in range(1, horizon + 1)} for k in COHORTS}
    for tok, r in rows.items():
        for y, a in r.items():
            by_cohort[status[tok]][y] += a
    total = {y: sum(by_cohort[k][y] for k in COHORTS) for y in range(1, horizon + 1)}
    recon = reconcile_schedule(ms, rows, by_cohort, total, comm)
    return {"fixture_id": fx["fixture_id"], "plan_id": plan_id, "basis": basis, "valuation_date": fx["valuation_date"],
            "ch06_reconciliation": rec, "commencement": comm, "vesting": vest, "flags": flags, "member_rows": rows,
            "by_cohort": by_cohort, "total": total, "horizon": horizon, "reconciliation": recon, "trail": trail}


def reconcile_schedule(ms, rows, by_cohort, total, comm) -> dict:
    status = {m["member_token"]: m["status"] for m in ms}
    counts = {k: sum(1 for s in status.values() if s == k) for k in COHORTS}
    cohort_sum = {k: sum(by_cohort[k].values(), Fraction(0)) for k in COHORTS}
    member_sum = {k: sum((sum(r.values(), Fraction(0)) for t, r in rows.items() if status[t] == k), Fraction(0)) for k in COHORTS}
    grand = sum(total.values(), Fraction(0))
    payments = {k: sum(len(r) for t, r in rows.items() if status[t] == k) for k in COHORTS}
    accrued = {k: sum((_f(m["own_pension_pa"]) + _f(m.get("transfer_credit_pa", 0)) for m in ms if m["status"] == k), Fraction(0)) for k in COHORTS}
    at_comm = {k: sum((c["pension_at_commencement"] for t, c in comm.items() if status[t] == k), Fraction(0)) for k in COHORTS}
    out = {"members": len(ms), "counts": counts, "accrued_pa": accrued, "pension_at_commencement": at_comm,
           "uplift_to_commencement": {k: at_comm[k] - accrued[k] for k in COHORTS},
           "member_years": payments, "cohort_totals": cohort_sum, "grand_total": grand}
    if len(rows) != len(ms) or sum(counts.values()) != len(ms):
        raise ReconciliationError("members in schedule != members in census")
    if cohort_sum != member_sum:
        raise ReconciliationError("cohort totals != sum of member totals")
    if grand != sum(cohort_sum.values(), Fraction(0)):
        raise ReconciliationError("grand total != sum of cohorts")
    return out


def year_one_bridge(sched: dict, fx: dict) -> dict:
    """Retired cohort: pension in payment at the valuation date -> plan year 1 cash flow."""
    vd = _d(fx["valuation_date"])
    cpi = _f(fx["assumptions"]["cpi"])
    caps = {s["segment"]: s["increase_cap"] for s in segment_table(fx)}
    out = {"in_payment_pa": Fraction(0), "increase_by_segment": {}, "year_1": Fraction(0)}
    for tok, c in sched["commencement"].items():
        if c["status"] != "RETIRED":
            continue
        m = first_increase_months(c["in_payment_since"], vd)
        out["in_payment_pa"] += c["pension_at_commencement"]
        for s, v in c["segments"].items():
            inc = v * min(cpi, caps[s]) * m / 12
            out["increase_by_segment"][s] = out["increase_by_segment"].get(s, Fraction(0)) + inc
    out["increase"] = sum(out["increase_by_segment"].values(), Fraction(0))
    out["year_1"] = out["in_payment_pa"] + out["increase"]
    if out["year_1"] != sched["by_cohort"]["RETIRED"][1]:
        raise ReconciliationError("year-1 bridge does not reach the scheduled retired cash flow")
    return out


def five_year_bands(sched: dict) -> list[dict]:
    rows = []
    h = sched["horizon"]
    for lo in range(1, h + 1, 5):
        hi = min(h, lo + 4)
        r = {"years": f"{lo}-{hi}", "plan_years": f"{2025 + lo}/{(2026 + lo) % 100:02d}-{2025 + hi}/{(2026 + hi) % 100:02d}"}
        for k in COHORTS:
            r[k] = sum((sched["by_cohort"][k][y] for y in range(lo, hi + 1)), Fraction(0))
        r["TOTAL"] = sum(r[k] for k in COHORTS)
        rows.append(r)
    return rows


def peak_year(sched: dict) -> tuple[int, Fraction]:
    y = max(sched["total"], key=lambda k: (sched["total"][k], -k))
    return y, sched["total"][y]


# ------------------------------------------------------------------ the acceptance challenge
def vesting_boundary_report(fx: dict) -> dict:
    """Aurelia UK panel: who is vested at the valuation date, and what each measure includes."""
    p = fx["aurelia_uk_vesting_panel"]
    plan = fx["plans"][p["plan_id"]]
    vd = p["valuation_date"]
    rate = _f(plan["member_contribution_rate"])
    rows = []
    for m in p["members"]:
        v = vesting_status(m["service_start"], vd, plan["vesting_years"], fx["conventions"]["leap_day_anniversary"])
        sal = _f(m["pensionable_salary"])
        svc = v["service_at_valuation"]
        accrued = sal * svc / plan["accrual_denominator"]
        refund = rate * sal * svc
        rows.append({"member_token": m["member_token"], "service_start": m["service_start"], **v, "accrued_pa": accrued,
                     "refund": refund, "vested_measure_pension_pa": accrued if v["vested"] else Fraction(0),
                     "vested_measure_refund": Fraction(0) if v["vested"] else refund})
    out = {"plan_id": p["plan_id"], "valuation_date": vd, "rows": rows,
           "active_members": len(rows), "vested": sum(r["vested"] for r in rows), "not_vested": sum(not r["vested"] for r in rows),
           "convention_sensitive": [r["member_token"] for r in rows if r["convention_sensitive"]],
           "ongoing_accrued_pa": sum((r["accrued_pa"] for r in rows), Fraction(0)),
           "vested_pension_pa": sum((r["vested_measure_pension_pa"] for r in rows), Fraction(0)),
           "refunds_if_left": sum((r["vested_measure_refund"] for r in rows), Fraction(0)),
           "vests_day_after": [r["member_token"] for r in rows if r["flag"] == "VESTS_DAY_AFTER_VALUATION"]}
    if out["vested"] + out["not_vested"] != out["active_members"]:
        raise ReconciliationError("vested + not vested != active members")
    return out


# ------------------------------------------------------------------ institutions
def mercia_mldb(fx: dict) -> dict:
    s = build_schedule(fx, "EARNED", members=fx["mldb_snapshot"], plan_id="MLDB")
    if s["reconciliation"]["counts"]["ACTIVE"]:
        raise ScheduleError("MLDB is closed to accrual and must have no active members")
    return s


def aurelia_continental(fx: dict) -> dict:
    p = fx["aurelia_continental_panel"]
    if p["vesting_years"] > 3:
        raise VestingRuleError("vesting period exceeds the three-year maximum (Directive 2014/50/EU Art. 4(1)(a))")
    rows = []
    for m in p["members"]:
        at_plan = vesting_status(m["service_start"], p["valuation_date"], p["vesting_years"])
        at_group = vesting_status(m["service_start"], p["group_reporting_date"], p["vesting_years"])
        rows.append({"member_token": m["member_token"], "at_plan_valuation": at_plan, "at_group_date": at_group,
                     "restatement_needed": at_plan["vested"] != at_group["vested"]})
    return {"plan_id": p["plan_id"], "currency": p["currency"], "rows": rows,
            "rule": "report vesting at the plan's own valuation date; the group view cites it and does not restate it"}


def northbridge(fx: dict, measure: str = "benefit_schedule") -> dict:
    p = fx["northbridge_dc_panel"]
    if measure != "qualifying_service":
        raise InapplicableMeasureError("INAPPLICABLE_DC_PLAN: a defined contribution arrangement has no benefit cash-flow schedule")
    sp = fx["statutory_parameters"]
    rows = [{"member_token": m["member_token"], **dc_qualifying_status(m["service_start"], p["valuation_date"],
            sp["dc_only_qualifying_days"], sp["dc_only_rule_applies_to_service_beginning_on_or_after"])} for m in p["members"]]
    return {"plan_id": p["plan_id"], "rows": rows}


# ------------------------------------------------------------------ what-if: which changes touch which benefits
def rule_change_impact(fx: dict, change: str) -> dict:
    """Compare the PROJECTED schedule before and after a rule change, split by cohort and by layer."""
    base = build_schedule(fx, "PROJECTED")
    fx2 = copy.deepcopy(fx)
    if change == "future_accrual_80ths":
        # future service accrues at 1/80 from the valuation date; past service unchanged at 1/60
        pass
    elif change == "cpi_plus_half":
        fx2["assumptions"]["cpi"] = str(_f(fx["assumptions"]["cpi"]) + Fraction(1, 200))
    elif change == "salary_growth_zero":
        fx2["assumptions"]["salary_growth"] = "0"
    else:
        raise ScheduleError(f"unknown change {change}")
    if change == "future_accrual_80ths":
        new = copy.deepcopy(base)
        rows = {}
        for tok, c in base["commencement"].items():
            if c["status"] == "ACTIVE":
                L = c["layers"]
                cut = L["future_service"] - L["future_service"] * 60 / 80
                c2 = copy.deepcopy(c)
                c2["segments"]["S4"] -= cut
                c2["pension_at_commencement"] -= cut
                rows[tok] = member_schedule(c2, fx)
            else:
                rows[tok] = base["member_rows"][tok]
        after = {k: sum((sum(r.values(), Fraction(0)) for t, r in rows.items() if base["commencement"][t]["status"] == k), Fraction(0)) for k in COHORTS}
    else:
        new = build_schedule(fx2, "PROJECTED")
        after = new["reconciliation"]["cohort_totals"]
    before = base["reconciliation"]["cohort_totals"]
    return {"change": change, "before": before, "after": after, "delta": {k: after[k] - before[k] for k in COHORTS}}


def early_retirement_option(fx: dict, token: str, age: int, basis: str = "EARNED") -> dict:
    m = next(x for x in fx["census_snapshot"] if x["member_token"] == token)
    plan = fx["plans"]["MSPA"]
    at_npa = commencement(m, fx, plan, basis)
    early = commencement(m, fx, plan, basis, retirement_age=age)
    s_npa, s_early = member_schedule(at_npa, fx), member_schedule(early, fx)
    return {"member_token": token, "age": age, "at_npa": at_npa["pension_at_commencement"], "early": early["pension_at_commencement"],
            "reduction": early["reduction"], "first_year_npa": at_npa["first_plan_year"], "first_year_early": early["first_plan_year"],
            "total_npa": sum(s_npa.values(), Fraction(0)), "total_early": sum(s_early.values(), Fraction(0)),
            "payments_npa": len(s_npa), "payments_early": len(s_early)}


# ------------------------------------------------------------------ the monthly payroll behind the annual schedule (ch01 promise)
def _month_end(y: int, m: int) -> date:
    return (date(y + (m // 12), m % 12 + 1, 1) - timedelta(days=1))


def payroll_dates(fx: dict) -> list[dict]:
    """Priya's monthly instalments: due at each month end, payroll-dated the 1st of the next month,
    moved to the previous working day when that is a weekend or an England and Wales bank holiday."""
    p, cal = fx["priya_timeline"], fx["payroll_calendar"]
    hol = {_d(h) for h in cal["bank_holidays"]}
    if cal["rule"] != "PREVIOUS_WORKING_DAY":
        raise ScheduleError(f"unknown payroll rule {cal['rule']}")
    first = _d(p["first_due"])
    out = []
    for k in range(p["instalments"]):
        y, m = first.year + (first.month - 1 + k) // 12, (first.month - 1 + k) % 12 + 1
        due = _month_end(y, m)
        nominal = due + timedelta(days=1)
        paid = nominal
        reasons = []
        while paid.weekday() >= 5 or paid in hol:
            reasons.append("weekend" if paid.weekday() >= 5 else "bank holiday")
            paid -= timedelta(days=1)
        out.append({"n": k + 1, "due": due.isoformat(), "nominal": nominal.isoformat(), "paid": paid.isoformat(),
                    "moved": paid != nominal, "reasons": reasons, "amount": _f(p["instalment"])})
    return out


def monthly_vs_annual(fx: dict) -> dict:
    """Present value at retirement of three years of Priya's pension: annual in arrears versus monthly in arrears,
    at the Chapter 3 teaching rate (5% annual effective), with no survival (Chapter 8). Decimal, 40 digits."""
    from decimal import Decimal, localcontext
    p = fx["priya_timeline"]
    r = _f(p["discount_rate_annual_effective"])
    years = p["instalments"] // 12
    with localcontext() as ctx:
        ctx.prec = 40
        v = Decimal(r.denominator) / Decimal(r.denominator + r.numerator)
        annual = sum(Decimal(p["pension_pa"]) * v ** t for t in range(1, years + 1))
        vm = v ** (Decimal(1) / Decimal(12))
        monthly = sum(Decimal(p["instalment"]) * vm ** k for k in range(1, 12 * years + 1))
        q = Decimal("0.01")
        return {"annual_pv": annual.quantize(q), "monthly_pv": monthly.quantize(q), "difference": (monthly - annual).quantize(q),
                "difference_pct": ((monthly - annual) / annual * 100).quantize(Decimal("0.001")),
                "undiscounted_annual": Fraction(p["pension_pa"]) * years, "undiscounted_monthly": Fraction(p["instalment"]) * 12 * years}


# ------------------------------------------------------------------ planted teaching bugs (kept on purpose)
def vested_by_calendar_year(service_start: str, valuation_date: str, years: int) -> bool:
    """PLANTED BUG: compares calendar years, so a 1 April 2024 joiner looks vested on 31 March 2026."""
    return _d(valuation_date).year - _d(service_start).year >= years


def revalue_single_cap(fx: dict, basis: str = "EARNED") -> dict:
    """PLANTED BUG: revalues every segment at the higher (5%) cap, ignoring the 2009 split."""
    plan = fx["plans"]["MSPA"]
    comm = {m["member_token"]: commencement(m, fx, plan, basis, single_cap=True) for m in fx["census_snapshot"] if m["status"] == "DEFERRED"}
    return {t: c["pension_at_commencement"] for t, c in comm.items()}


def first_increase_full(fx: dict) -> Fraction:
    """PLANTED BUG: gives a pension that started one month ago a full first increase."""
    plan = fx["plans"]["MSPA"]
    tot = Fraction(0)
    for m in fx["census_snapshot"]:
        if m["status"] == "RETIRED":
            tot += member_schedule(commencement(m, fx, plan), fx, full_first_increase=True)[1]
    return tot


# ------------------------------------------------------------------ CLI
def main(argv=None) -> int:
    fx = load_fixture()
    s = build_schedule(fx)
    r = s["reconciliation"]
    print(f"CH7 {fx['fixture_id']} MSPA {s['basis']}: members {r['members']} = " + " + ".join(f"{r['counts'][k]} {k.lower()}" for k in COHORTS))
    print("accrued pa " + " / ".join(money(r["accrued_pa"][k], 0) for k in COHORTS) + "; at commencement " +
          " / ".join(money(r["pension_at_commencement"][k], 0) for k in COHORTS))
    print("undiscounted " + " / ".join(money(r["cohort_totals"][k], 0) for k in COHORTS) + f" = {money(r['grand_total'], 0)}; horizon {s['horizon']} plan years")
    b = vesting_boundary_report(fx)
    print(f"AUK panel: {b['active_members']} active = {b['vested']} vested + {b['not_vested']} not vested; vests day after: {b['vests_day_after']}; convention-sensitive: {b['convention_sensitive']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
