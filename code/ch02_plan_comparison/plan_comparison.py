#!/usr/bin/env python3
"""Chapter 2 lab: compare a defined contribution (DC) plan and a defined benefit (DB) plan
for the same synthetic employee, find who absorbs investment and longevity variance, model a
cash-balance plan with a minimum return guarantee, and run the Northbridge DC-only acceptance case.

Standard library only. Money is held as Decimal and rounded to pence only for display.
Fixture: fixture_ch02.json (CH2-1.0.0). Evidence label: derived under stated assumptions.

Usage:
  python3 code/ch02_plan_comparison/plan_comparison.py            # summary of every scenario
  python3 code/ch02_plan_comparison/plan_comparison.py --json     # machine-readable
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, getcontext
from fractions import Fraction
from pathlib import Path

getcontext().prec = 40
HERE = Path(__file__).resolve().parent
FIXTURE_PATH = HERE / "fixture_ch02.json"
PENNY = Decimal("0.01")
ZERO = Decimal("0")


def D(x) -> Decimal:
    if isinstance(x, Fraction):
        return Decimal(x.numerator) / Decimal(x.denominator)
    return Decimal(str(x))


def money(x: Decimal) -> Decimal:
    return x.quantize(PENNY, rounding=ROUND_HALF_UP)


def load_fixture(path: Path = FIXTURE_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ------------------------------------------------------------------ errors
class FundedRatioInapplicableError(ValueError):
    """Raised when a sponsor DB funding measure is requested for a plan whose sponsor bears no
    benefit obligation. Carries a reviewer-readable code."""

    def __init__(self, plan_id: str, plan_type: str, code: str = "DB_MEASURE_ON_DC_PLAN"):
        self.plan_id, self.plan_type, self.code = plan_id, plan_type, code
        super().__init__(f"{code}: {plan_id} is {plan_type}; a sponsor funded ratio or deficit has no "
                         "denominator because the sponsor owes contributions, not benefits")


class InterpretationRequired(ValueError):
    """Raised when plan terms are ambiguous and a measure depends on how they are read."""


# ------------------------------------------------------------------ the two tiny plans
@dataclass(frozen=True)
class Employee:
    salaries: tuple[Decimal, ...]
    service_years: int

    @property
    def final_salary(self) -> Decimal:
        return self.salaries[-1]


def employee_from(fx: dict) -> Employee:
    e = fx["employee"]
    return Employee(tuple(D(s) for s in e["salaries_gbp"]), int(e["service_years_in_plan"]))


def contributions(emp: Employee, rate: Decimal) -> list[Decimal]:
    return [s * rate for s in emp.salaries]


def accumulate(contribs: list[Decimal], returns: list[Decimal]) -> list[Decimal]:
    """Year-by-year balance; contribution paid at the END of each year, so year t's return
    applies to the balance brought forward from year t-1 (zero in year 1)."""
    if len(contribs) != len(returns):
        raise ValueError("one return per contribution year is required")
    bal, path = ZERO, []
    for c, r in zip(contribs, returns):
        if r <= Decimal(-1):
            raise ValueError("a return of -100% or worse is not a valid annual return")
        bal = bal * (1 + r) + c
        path.append(bal)
    return path


def annuity_factor(years: int, rate: Decimal) -> Decimal:
    """Price of 1 a year paid annually in advance for a fixed number of years (no mortality;
    lifetime treated as known so that longevity can be changed one step at a time)."""
    if years < 0:
        raise ValueError("years must be non-negative")
    v, f, disc = 1 / (1 + rate), ZERO, Decimal(1)
    for _ in range(years):
        f += disc
        disc *= v
    return f


def db_pension(emp: Employee, accrual: Fraction) -> Decimal:
    return D(accrual) * emp.service_years * emp.final_salary


@dataclass
class ScenarioResult:
    name: str
    returns: list[Decimal]
    payment_years: int
    annuity_rate: Decimal
    fund_path: list[Decimal]
    dc_balance: Decimal
    dc_pension: Decimal
    db_pension: Decimal
    db_cost: Decimal
    db_fund: Decimal
    db_surplus: Decimal          # fund - cost; negative = deficit the sponsor must meet

    def as_dict(self) -> dict:
        return {"name": self.name, "payment_years": self.payment_years, "annuity_rate": str(self.annuity_rate),
                "fund_path": [str(money(x)) for x in self.fund_path], "dc_balance": str(money(self.dc_balance)),
                "dc_pension": str(money(self.dc_pension)), "db_pension": str(money(self.db_pension)),
                "db_cost": str(money(self.db_cost)), "db_surplus": str(money(self.db_surplus))}


def run_scenario(fx: dict, name: str, payment_years: int | None = None, annuity_rate: Decimal = ZERO,
                 returns: list[Decimal] | None = None) -> ScenarioResult:
    emp = employee_from(fx)
    rets = returns if returns is not None else [D(r) for r in fx["return_scenarios"][name]]
    years = payment_years if payment_years is not None else int(fx["longevity"]["expected_payment_years"])
    dc_path = accumulate(contributions(emp, D(fx["dc_plan"]["contribution_rate"])), rets)
    db_path = accumulate(contributions(emp, D(fx["db_plan"]["funding_contribution_rate"])), rets)
    af = annuity_factor(years, annuity_rate)
    pension = db_pension(emp, Fraction(fx["db_plan"]["accrual_fraction"]))
    cost = pension * af
    return ScenarioResult(name, rets, years, annuity_rate, dc_path, dc_path[-1], dc_path[-1] / af,
                          pension, cost, db_path[-1], db_path[-1] - cost)


@dataclass(frozen=True)
class Absorption:
    """Who absorbs the change from baseline, in pounds of value at retirement."""
    scenario: str
    shock_value: Decimal          # change in what the plan's money (or promise) is worth
    dc_member: Decimal
    dc_sponsor: Decimal
    db_member: Decimal
    db_sponsor: Decimal


def absorption(base: ScenarioResult, shocked: ScenarioResult) -> Absorption:
    """Investment shock only (same payment years and annuity rate). Sign: positive = better off.
    DC: the member's retirement value is the account, so the member takes the whole change.
    DB: the member's pension is fixed by formula; the sponsor's position is the plan surplus."""
    if shocked.payment_years != base.payment_years or shocked.annuity_rate != base.annuity_rate:
        raise ValueError("absorption() compares investment shocks; use longevity_absorption() for lifetimes")
    shock = shocked.db_fund - base.db_fund
    return Absorption(shocked.name, shock, shocked.dc_balance - base.dc_balance, ZERO, ZERO,
                      shocked.db_surplus - base.db_surplus)


def longevity_absorption(fx: dict, rate: Decimal = ZERO) -> Absorption:
    """Member lives longer_life_payment_years instead of expected_payment_years. DB: sponsor meets the
    extra cost. DC: member who drew an income sized for the expected lifetime runs out; the unfunded
    income is the member's loss (valued without discounting when rate is zero)."""
    lo = fx["longevity"]
    b = run_scenario(fx, "baseline", annuity_rate=rate)
    l = run_scenario(fx, "baseline", payment_years=int(lo["longer_life_payment_years"]), annuity_rate=rate)
    dd = drawdown(b.dc_balance, b.payment_years, l.payment_years, rate)
    # value at retirement of the income the member can no longer draw (equals dd.unfunded_income at 0%)
    unfunded_pv = dd.planned_income * (annuity_factor(l.payment_years, rate) - annuity_factor(b.payment_years, rate))
    return Absorption("longevity", -(l.db_cost - b.db_cost), -unfunded_pv, ZERO, ZERO,
                      l.db_surplus - b.db_surplus)


@dataclass(frozen=True)
class Drawdown:
    planned_income: Decimal
    years_funded: int
    years_lived: int
    unfunded_years: int
    unfunded_income: Decimal
    final_balance: Decimal


def drawdown(balance: Decimal, planned_years: int, years_lived: int, rate: Decimal = ZERO) -> Drawdown:
    """DC member draws a level income sized for planned_years, in advance, at a constant return."""
    income = balance / annuity_factor(planned_years, rate)
    bal, funded = balance, 0
    for _ in range(years_lived):
        if bal + Decimal("0.000001") < income:  # cannot pay a full year's income
            break
        bal = (bal - income) * (1 + rate)
        funded += 1
    unfunded = years_lived - funded
    return Drawdown(income, funded, years_lived, unfunded, income * unfunded, bal)


# ------------------------------------------------------------------ hybrid: cash balance with a floor
@dataclass(frozen=True)
class HybridResult:
    reading: str
    credited_path: list[Decimal]
    guaranteed_balance: Decimal
    assets: Decimal
    sponsor_shortfall: Decimal
    guarantee_coverage: Decimal | None   # assets / guaranteed balance, a DB-style ratio that re-enters


def cash_balance(contribs: list[Decimal], actual: list[Decimal], floor: Decimal, reading: str) -> HybridResult:
    """Two readings of 'members are credited with the fund return, subject to a minimum of 2%':
    ANNUAL_RATCHET  - each year's credit is max(actual return, floor);
    MATURITY_UNDERPIN - the account is the higher of actual accumulation and contributions
                        accumulated at the floor, tested only at retirement."""
    assets_path = accumulate(contribs, actual)
    if reading == "ANNUAL_RATCHET":
        credited = accumulate(contribs, [max(r, floor) for r in actual])
        guaranteed = credited[-1]
    elif reading == "MATURITY_UNDERPIN":
        underpin = accumulate(contribs, [floor] * len(actual))
        credited = assets_path
        guaranteed = max(assets_path[-1], underpin[-1])
    else:
        raise InterpretationRequired(f"unknown guarantee reading {reading!r}; the plan rules must be read "
                                     "by the scheme lawyer and actuary before a liability can be measured")
    assets = assets_path[-1]
    shortfall = max(ZERO, guaranteed - assets)
    return HybridResult(reading, credited, guaranteed, assets, shortfall,
                        assets / guaranteed if guaranteed else None)


# ------------------------------------------------------------------ classification
@dataclass(frozen=True)
class PlanTerms:
    plan_id: str
    benefit_basis: str                 # 'account_actual_returns' | 'formula' | 'account_credited'
    sponsor_return_guarantee: Decimal | None = None
    sponsor_benefit_underpin: bool = False
    sponsor_must_fund_shortfall: bool | None = None   # None = rules silent / not yet read
    contribution_rate: Decimal | None = None
    discretionary_increases: bool = False
    collective_pooling_with_benefit_adjustment: bool = False


@dataclass(frozen=True)
class Classification:
    plan_id: str
    category: str                      # 'DC' | 'DB' | 'HYBRID_SPONSOR_RISK' | 'INTERPRETATION_REQUIRED'
    funded_ratio_applicable: bool
    reasons: tuple[str, ...]
    owner: str


def classify(t: PlanTerms) -> Classification:
    """Risk-bearing test: does the sponsor have any legal or constructive obligation to pay more if
    the assets turn out to be insufficient? Any guarantee of a return or underpin means yes."""
    reasons: list[str] = []
    if t.benefit_basis == "formula":
        return Classification(t.plan_id, "DB", True, ("benefit set by formula; sponsor funds the cost",),
                              "Scheme Actuary measures; trustees set funding")
    if t.sponsor_return_guarantee is not None:
        reasons.append(f"sponsor guarantees a minimum return of {t.sponsor_return_guarantee}")
    if t.sponsor_benefit_underpin:
        reasons.append("benefit underpin: member receives the higher of two calculations")
    if t.sponsor_must_fund_shortfall:
        reasons.append("rules oblige the sponsor to fund any shortfall")
    if reasons:
        return Classification(t.plan_id, "HYBRID_SPONSOR_RISK", True, tuple(reasons) + (
            "measure the guarantee as a DB-style obligation; funded ratio applies to the guaranteed part",),
            "Scheme Actuary measures the guarantee; legal adviser confirms the reading")
    if t.collective_pooling_with_benefit_adjustment:
        return Classification(t.plan_id, "INTERPRETATION_REQUIRED", False, (
            "collective pooling: benefits adjust rather than the sponsor paying more; confirm local definition",),
            "Legal adviser and Scheme Actuary")
    if t.benefit_basis in ("account_actual_returns", "account_credited") and t.sponsor_must_fund_shortfall is None:
        if t.benefit_basis == "account_credited" or t.discretionary_increases:
            return Classification(t.plan_id, "INTERPRETATION_REQUIRED", False, (
                "account credited by the plan but rules silent on who funds a shortfall",),
                "Legal adviser reads the rules")
    return Classification(t.plan_id, "DC", False, ("sponsor obligation ends when the contribution is paid",),
                          "Employer pays on time; governance committee oversees investment")


def classify_naive(t: PlanTerms) -> Classification:
    """PLANTED FAILURE (do not use): labels any plan with a stated contribution rate as DC,
    ignoring guarantees. Kept so that tests can prove the defect is caught."""
    if t.contribution_rate is not None:
        return Classification(t.plan_id, "DC", False, ("has a contribution rate",), "nobody")
    return Classification(t.plan_id, "DB", True, ("no contribution rate",), "Scheme Actuary")


def funded_ratio(plan_id: str, category: str, assets: Decimal, obligations: Decimal | None) -> Decimal:
    if category == "DC":
        raise FundedRatioInapplicableError(plan_id, category)
    if category == "INTERPRETATION_REQUIRED":
        raise InterpretationRequired(f"{plan_id}: classify the plan before computing a funded ratio")
    if obligations is None or obligations <= 0:
        raise ValueError(f"{plan_id}: obligation missing or non-positive; hold the ratio")
    return assets / obligations


def funded_ratio_request(plan_id: str, category: str, assets: Decimal, obligations: Decimal | None) -> dict:
    """Structured form for dashboards: never raises; returns either a value or a rejection."""
    try:
        return {"plan_id": plan_id, "status": "OK", "funded_ratio": str((funded_ratio(plan_id, category, assets,
                                                                                         obligations) * 100).quantize(PENNY))}
    except FundedRatioInapplicableError as e:
        return {"plan_id": plan_id, "status": "REJECTED", "code": e.code, "replacement_measures": [
            "contribution timeliness by member", "unallocated cash in suspense", "aggregate member investment outcomes"]}
    except (InterpretationRequired, ValueError) as e:
        return {"plan_id": plan_id, "status": "HELD", "reason": str(e)}


# ------------------------------------------------------------------ Northbridge DC-only acceptance case
@dataclass
class MemberContribution:
    member_id: str
    due: Decimal
    received_by_due: Decimal
    received_total: Decimal
    last_receipt: date | None
    status: str
    days_late: int | None
    days_outstanding: int | None


@dataclass
class TimelinessReport:
    as_of: date
    due_date: date
    total_due: Decimal
    total_received_allocated: Decimal
    total_received_including_suspense: Decimal
    suspense_balance: Decimal
    suspense_items: list[dict]
    members: list[MemberContribution]
    on_time_count: int
    on_time_rate: Decimal
    total_only_difference: Decimal
    flags: list[str] = field(default_factory=list)


def _d(s: str) -> date:
    return date.fromisoformat(s)


def contribution_timeliness(nb: dict, as_of: str) -> TimelinessReport:
    """Member-level reconciliation of payroll 'due' to provider 'received', as known at as_of."""
    cut, due_date = _d(as_of), _d(nb["due_date"])
    rate = D(nb["employer_rate"]) + D(nb["employee_rate"])
    receipts = [r for r in nb["receipts"] if _d(r["received"]) <= cut]
    suspense = [r for r in receipts if r.get("member_id") is None]
    members: list[MemberContribution] = []
    review_days = int(nb["material_significance_review_days"])
    flags: list[str] = []
    for m in nb["members"]:
        due = D(m["pensionable_pay"]) * rate
        mine = [r for r in receipts if r.get("member_id") == m["member_id"]]
        by_due = sum((D(r["amount"]) for r in mine if _d(r["received"]) <= due_date), ZERO)
        total = sum((D(r["amount"]) for r in mine), ZERO)
        last = max((_d(r["received"]) for r in mine), default=None)
        if total == 0:
            status = "MISSING" if cut > due_date else "NOT_YET_DUE"
        elif total < due:
            status = "UNDERPAID"
        elif total > due:
            status = "OVERPAID"
        elif by_due >= due:
            status = "ON_TIME"
        else:
            status = "LATE_PAID"
        days_late = (last - due_date).days if status == "LATE_PAID" and last else None
        outstanding = (cut - due_date).days if status in ("MISSING", "UNDERPAID") and cut > due_date else None
        if outstanding is not None and outstanding >= review_days:
            flags.append(f"{m['member_id']}: {status} outstanding {outstanding} days >= {review_days}: "
                         "trustees assess material significance and reporting duty")
        members.append(MemberContribution(m["member_id"], due, by_due, total, last, status, days_late, outstanding))
    total_due = sum((x.due for x in members), ZERO)
    allocated = sum((x.received_total for x in members), ZERO)
    susp = sum((D(r["amount"]) for r in suspense), ZERO)
    on_time = sum(1 for x in members if x.status == "ON_TIME")
    if susp:
        flags.append(f"suspense {money(susp)} unallocated: match to a member only with payroll evidence")
    if any(m["member_id"] in nb.get("payroll_extract_missing", []) for m in nb["members"]):
        flags.append("payroll extract omitted members: " + ", ".join(nb["payroll_extract_missing"]))
    return TimelinessReport(cut, due_date, total_due, allocated, allocated + susp, susp,
                            [{"receipt_id": r["receipt_id"], "amount": r["amount"], "received": r["received"],
                              "reference": r.get("reference", "")} for r in suspense],
                            members, on_time, Decimal(on_time) / len(members),
                            (allocated + susp) - total_due, flags)


def reconcile_total_only(nb: dict, as_of: str) -> str:
    """PLANTED FAILURE (do not use): compares total cash to total due and declares success when they
    agree. Misses offsetting member errors and unallocated suspense."""
    rep = contribution_timeliness(nb, as_of)
    return "RECONCILED" if rep.total_only_difference == 0 else "BREAK"


def investment_report(nb: dict) -> list[dict]:
    """Aggregate member-level investment reporting by fund, with small-cell suppression."""
    k = int(nb["min_cell_size"])
    out = []
    for code, f in nb["funds"].items():
        ms = [m for m in nb["members"] if m["fund"] == code]
        assets = sum((D(m["balance"]) for m in ms), ZERO)
        net = D(f["gross_return_q"]) - D(f["charge_q"])
        row = {"fund": code, "name": f["name"], "net_return_q_pct": str((net * 100).quantize(Decimal("0.001"))),
               "objective_q_pct": str((D(f["objective_q"]) * 100).quantize(Decimal("0.001"))),
               "net_minus_objective_bp": str(((net - D(f["objective_q"])) * 10000).quantize(Decimal("0.1"))),
               "charge_q_pct": str((D(f["charge_q"]) * 100).quantize(Decimal("0.0001")))}
        if len(ms) < k:
            row.update({"members": f"<{k}", "assets": "suppressed"})
        else:
            row.update({"members": len(ms), "assets": str(money(assets))})
        out.append(row)
    return out


def northbridge_pack(fx: dict, as_of: str = "2026-07-31") -> dict:
    nb = fx["northbridge"]
    rejection = funded_ratio_request(nb["plan_id"], "DC", sum((D(m["balance"]) for m in nb["members"]), ZERO), None)
    rep = contribution_timeliness(nb, as_of)
    return {"plan_id": nb["plan_id"], "as_of": as_of, "funded_ratio": rejection,
            "contributions": {"total_due": str(money(rep.total_due)),
                              "received_allocated": str(money(rep.total_received_allocated)),
                              "suspense": str(money(rep.suspense_balance)),
                              "on_time": f"{rep.on_time_count}/{len(rep.members)}",
                              "total_only_difference": str(money(rep.total_only_difference)),
                              "members": {m.member_id: m.status for m in rep.members}, "flags": rep.flags},
            "investment": investment_report(nb)}


# ------------------------------------------------------------------ institutional transfer
def institutional_transfer(fx: dict) -> dict:
    emp = employee_from(fx)
    hp = fx["hybrid_plan"]
    contribs = contributions(emp, D(hp["pay_credit_rate"]))
    down = [D(r) for r in fx["return_scenarios"]["down"]]
    # Aurelia Continental: same shape of plan, read in EUR, 2% floor; cohort of 400 identical members
    aur = cash_balance(contribs, down, D(hp["minimum_return"]), "ANNUAL_RATCHET")
    mercia = funded_ratio_request("MLDB", "DB", Decimal(93), Decimal(106))
    return {
        "Mercia Clearing Bank": {"arrangement": "closed DB (MLDB) + DC for current staff",
                                 "measure": mercia, "deficit_m": "13",
                                 "decision_rights": "Trustee Board: funding and schedule; sponsor: contributions"},
        "Aurelia Holdings": {"arrangement": "UK DB (GBP) + continental account plan with 2% floor (EUR)",
                             "per_member_shortfall_eur": str(money(aur.sponsor_shortfall)),
                             "cohort_400_shortfall_eur": str(money(aur.sponsor_shortfall * 400)),
                             "guarantee_coverage_pct": str((aur.guarantee_coverage * 100).quantize(PENNY)),
                             "decision_rights": "local board reads rules; group finance measures under IAS 19"},
        "Northbridge Retail Bank": {"arrangement": "DC only", "measure": northbridge_pack(fx)["funded_ratio"],
                                    "decision_rights": "employer: timely payment; committee: default fund"},
    }


# ------------------------------------------------------------------ CLI
def summary(fx: dict) -> dict:
    out: dict = {"fixture_version": fx["fixture_version"], "scenarios": {}, "absorption": {}, "longevity": {},
                 "hybrid": {}}
    base = run_scenario(fx, "baseline")
    for name in fx["return_scenarios"]:
        s = run_scenario(fx, name)
        out["scenarios"][name] = s.as_dict()
        a = absorption(base, s)
        out["absorption"][name] = {k: str(money(v)) for k, v in a.__dict__.items() if k != "scenario"}
    for rate in fx["longevity"]["annuity_rates"]:
        r = D(rate)
        b = run_scenario(fx, "baseline", annuity_rate=r)
        l = run_scenario(fx, "baseline", payment_years=int(fx["longevity"]["longer_life_payment_years"]), annuity_rate=r)
        dd = drawdown(b.dc_balance, b.payment_years, l.payment_years, r)
        out["longevity"][rate] = {"af20": str(annuity_factor(20, r).quantize(Decimal("0.0001"))),
                                  "af25": str(annuity_factor(25, r).quantize(Decimal("0.0001"))),
                                  "db_cost_20": str(money(b.db_cost)), "db_cost_25": str(money(l.db_cost)),
                                  "db_surplus_20": str(money(b.db_surplus)), "db_surplus_25": str(money(l.db_surplus)),
                                  "dc_income_planned": str(money(dd.planned_income)), "dc_years_funded": dd.years_funded,
                                  "dc_unfunded_income": str(money(dd.unfunded_income)),
                                  "dc_income_if_priced_25": str(money(b.dc_balance / annuity_factor(25, r)))}
    emp = employee_from(fx)
    hp = fx["hybrid_plan"]
    c = contributions(emp, D(hp["pay_credit_rate"]))
    for name in ("baseline", "down", "early_good", "late_good", "volatile"):
        rets = [D(r) for r in fx["return_scenarios"][name]]
        out["hybrid"][name] = {rd: {"guaranteed": str(money(h.guaranteed_balance)), "assets": str(money(h.assets)),
                                    "shortfall": str(money(h.sponsor_shortfall)),
                                    "coverage_pct": str((h.guarantee_coverage * 100).quantize(PENNY))}
                               for rd in hp["readings"] for h in [cash_balance(c, rets, D(hp["minimum_return"]), rd)]}
    out["northbridge"] = {d: northbridge_pack(fx, d) for d in fx["northbridge"]["as_of_dates"]}
    out["transfer"] = institutional_transfer(fx)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    fx = load_fixture()
    s = summary(fx)
    if args.json:
        print(json.dumps(s, indent=2, default=str))
        return 0
    print(f"Fixture {s['fixture_version']}")
    for name, v in s["scenarios"].items():
        a = s["absorption"][name]
        print(f"{name:>10}: DC pot {v['dc_balance']:>10} pension {v['dc_pension']:>9} | DB cost {v['db_cost']} "
              f"surplus {v['db_surplus']:>9} | shock {a['shock_value']:>9} DC member {a['dc_member']:>9} DB sponsor {a['db_sponsor']:>9}")
    for rate, v in s["longevity"].items():
        print(f"longevity @ {rate}: DB cost {v['db_cost_20']} -> {v['db_cost_25']}; surplus {v['db_surplus_20']} -> "
              f"{v['db_surplus_25']}; DC income {v['dc_income_planned']} funds {v['dc_years_funded']} yrs, unfunded "
              f"{v['dc_unfunded_income']}; repriced income {v['dc_income_if_priced_25']}")
    for name, v in s["hybrid"].items():
        print(f"hybrid {name:>10}: " + "; ".join(f"{rd} guaranteed {x['guaranteed']} assets {x['assets']} shortfall "
                                                   f"{x['shortfall']} cover {x['coverage_pct']}%" for rd, x in v.items()))
    for d, p in s["northbridge"].items():
        c = p["contributions"]
        print(f"Northbridge @ {d}: funded ratio {p['funded_ratio']['status']} {p['funded_ratio'].get('code', '')}; due "
              f"{c['total_due']} allocated {c['received_allocated']} suspense {c['suspense']} on time {c['on_time']} "
              f"total-only diff {c['total_only_difference']}")
        for f in c["flags"]:
            print(f"    flag: {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
