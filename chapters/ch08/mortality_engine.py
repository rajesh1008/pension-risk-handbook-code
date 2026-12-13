#!/usr/bin/env python3
"""Chapter 8 lab: mortality, longevity and the survival-weighted cash flow (fixture CH8-1.0.0, consuming CH7-1.0.0).

Standard library only. Probabilities and money are decimal.Decimal at 50 significant digits; floats are refused.
All mortality tables, improvement scales, shocks and dependant assumptions are SYNTHETIC teaching inputs.

Pipeline:
  1. reconcile_with_ch07  - the frozen EARNED-basis handoff equals the live Chapter 7 schedule (the only CH7 import).
  2. validate_table       - contiguous ages, 0 < q < 1 below the limiting age, q = 1 at omega - 1.
  3. q_rate / survival    - one-year q and p by age and plan year (static or generational) and cumulative tpx
                            as a running product of conditional one-year survival probabilities.
  4. member_cash_flows    - CH7 payments extended to age 119 (truncation removed), weighted by tpx, plus the
                            spouse's reversion weighted by tpy * (cpx - tpx).
  5. survival_weighted_schedule - cohort columns, reconciliation identities, PV and duration at a flat teaching rate.
Planted teaching bugs: bug_one_year_as_cumulative, bug_static_period, bug_off_by_one_age.
Diagnostic of the reverse error: diag_cumulative_as_conditional.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from decimal import Decimal as D, localcontext, Context, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path

FIXTURE = Path(__file__).with_name("fixture_ch08.json")
COHORTS = ("ACTIVE", "DEFERRED", "RETIRED")
CTX = Context(prec=50, rounding=ROUND_HALF_UP)
ONE, ZERO = D(1), D(0)


class MortalityError(Exception):
    """Base class for Chapter 8 errors."""


class MortalityTableError(MortalityError):
    """A table breaks a structural rule (ages, bounds, limiting age)."""


class ReconciliationError(MortalityError):
    """An identity that must hold does not."""


class InapplicableMeasureError(MortalityError):
    """The measure does not exist for this arrangement."""


class BasisMismatchError(MortalityError):
    """Two plans on different bases were asked to share one table."""


def load_fixture(path: Path | None = None) -> dict:
    return json.loads((path or FIXTURE).read_text(encoding="utf-8"))


def dec(x) -> D:
    if isinstance(x, float):
        raise TypeError("floats are refused; pass str, int, Fraction or Decimal")
    if isinstance(x, D):
        return x
    if isinstance(x, int):
        return D(x)
    if isinstance(x, Fraction):
        with localcontext(CTX):
            return D(x.numerator) / D(x.denominator)
    if isinstance(x, str):
        return dec(Fraction(x)) if "/" in x else D(x)
    raise TypeError(f"unsupported type {type(x).__name__}")


def money(x: D, places: int = 2) -> str:
    q = D(1).scaleb(-places)
    v = x.quantize(q, rounding=ROUND_HALF_UP)
    return f"{v:,.{places}f}"


def r2(x: D) -> D:
    return x.quantize(D("0.01"), rounding=ROUND_HALF_UP)


# ------------------------------------------------------------------ audit trail
class AuditTrail:
    def __init__(self):
        self.entries: list[dict] = []
        self._h = "0" * 64

    def write(self, who: str, step: str, detail: dict):
        body = json.dumps({"who": who, "step": step, "detail": detail, "prev": self._h}, sort_keys=True)
        self._h = hashlib.sha256(body.encode()).hexdigest()
        self.entries.append({"who": who, "step": step, "detail": detail, "hash": self._h})

    @property
    def digest(self) -> str:
        return self._h[:16]


# ------------------------------------------------------------------ step 1: handoff from Chapter 7
def reconcile_with_ch07(fx: dict) -> dict:
    """The CH8 handoff must equal the live CH7 EARNED schedule, member by member (commencement and segments)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from ch07_benefit_schedule import benefit_schedule as bs  # the only Chapter 7 import
    fx7 = bs.load_fixture()
    live = bs.build_schedule(fx7, "EARNED")
    if fx["consumes"]["fixture"] != fx7["fixture_id"]:
        raise ReconciliationError("handoff fixture id differs from the live Chapter 7 fixture")
    seen = 0
    for h in fx["handoff"]:
        c = live["commencement"][h["member_token"]]
        if c["first_plan_year"] != h["first_plan_year"] or c["first_age"] != h["first_age"]:
            raise ReconciliationError(f"{h['member_token']}: commencement differs from CH7")
        if {k: Fraction(v) for k, v in h["segments"].items()} != c["segments"]:
            raise ReconciliationError(f"{h['member_token']}: segments differ from CH7")
        seen += 1
    if seen != len(live["commencement"]):
        raise ReconciliationError("member count differs from CH7")
    tot = Fraction(fx["consumes"]["mspa"]["grand_total_to_age_89"])
    if tot != live["reconciliation"]["grand_total"]:
        raise ReconciliationError("CH7 grand total differs")
    return {"members": seen, "ch07_grand_total_to_89": tot, "counts": live["reconciliation"]["counts"]}


# ------------------------------------------------------------------ step 2: tables
def validate_table(tab: dict, omega: int) -> dict[int, D]:
    q = {int(k): dec(v) for k, v in tab["q"].items()}
    ages = sorted(q)
    if ages != list(range(ages[0], ages[-1] + 1)):
        raise MortalityTableError("table ages are not contiguous")
    if ages[-1] != omega - 1:
        raise MortalityTableError(f"table must end at omega - 1 = {omega - 1}; last age is {ages[-1]} (no cap at omega)")
    if q[omega - 1] != ONE:
        raise MortalityTableError("q at omega - 1 must be 1 (nobody survives to the limiting age)")
    for a in ages[:-1]:
        if not (ZERO < q[a] < ONE):
            raise MortalityTableError(f"q at age {a} = {q[a]} is outside (0, 1)")
    return q


class Basis:
    """A mortality basis: base table, improvement scale, static or generational, optional shock."""

    def __init__(self, fx: dict, table: str = "SYN-U26", scale: str = "LTR15", generational: bool = True,
                 multiplier: D | None = None, setback: int = 0, age_offset: int = 0):
        self.omega = fx["tables"]["omega"]
        self.name = table
        self.q = validate_table(fx["tables"][table], self.omega)
        self.min_age = min(self.q)
        sc = fx["improvements"]["scales"][scale]
        self.scale = scale
        self.rate = dec(sc["rate"])
        self.full_to, self.zero_from = sc["full_to_age"], sc["zero_from_age"]
        self.generational = generational
        self.multiplier = multiplier
        self.setback = setback
        self.age_offset = age_offset  # used only by the planted off-by-one bug

    def improvement(self, age: int) -> D:
        with localcontext(CTX):
            if age <= self.full_to:
                return self.rate
            if age >= self.zero_from:
                return ZERO
            return self.rate * D(self.zero_from - age) / D(self.zero_from - self.full_to)

    def q_base(self, age: int) -> D:
        a = age + self.age_offset
        if a >= self.omega - 1:
            return ONE
        b = max(a - self.setback, self.min_age)
        v = self.q[b]
        if self.multiplier is not None:
            with localcontext(CTX):
                v = v * self.multiplier
        return v

    def q_rate(self, age: int, k: int) -> D:
        """One-year death probability at age in plan year k + 1 (k years after the base year)."""
        if age + self.age_offset >= self.omega - 1:
            return ONE
        base = self.q_base(age)
        if not self.generational or k == 0:
            return base
        with localcontext(CTX):
            return base * (ONE - self.improvement(age)) ** k

    def p_rate(self, age: int, k: int) -> D:
        with localcontext(CTX):
            return ONE - self.q_rate(age, k)


def basis(fx: dict, name: str = "DASHBOARD", **kw) -> Basis:
    b = fx["bases"][name]
    args = {"table": b["table"], "scale": b["scale"], "generational": b["generational"]}
    args.update(kw)
    return Basis(fx, **args)


def shocked_basis(fx: dict, shock_id: str, base_name: str = "DASHBOARD") -> Basis:
    s = next(z for z in fx["shocks"] if z["id"] == shock_id)
    if s["kind"] == "multiplier":
        return basis(fx, base_name, multiplier=dec(s["value"]))
    if s["kind"] == "setback":
        return basis(fx, base_name, setback=int(s["value"]))
    if s["kind"] == "scale":
        return basis(fx, base_name, scale=s["value"], generational=(s["value"] != "NONE"))
    raise MortalityError(f"unknown shock {shock_id}")


# ------------------------------------------------------------------ step 3: survival
def survival_curve(b: Basis, age: int, n: int | None = None) -> list[D]:
    """[0p_x, 1p_x, ..., np_x]: cumulative survival as a running product of conditional one-year survival."""
    n = (b.omega - age) if n is None else n
    out = [ONE]
    with localcontext(CTX):
        for k in range(n):
            out.append(out[-1] * b.p_rate(age + k, k))
    return out


def one_year_curve(b: Basis, age: int, n: int | None = None) -> list[D]:
    """[1, p_x, p_{x+1}, ...]: the one-year probability of surviving the year that ends at t (not cumulative)."""
    n = (b.omega - age) if n is None else n
    return [ONE] + [b.p_rate(age + k, k) for k in range(n)]


def life_expectancy(b: Basis, age: int) -> dict:
    """Curtate e_x = sum_{t>=1} tpx and the complete expectation approximated as curtate + 1/2."""
    s = survival_curve(b, age)
    with localcontext(CTX):
        cur = sum(s[1:], ZERO)
        return {"age": age, "curtate": cur, "complete": cur + D("0.5"), "survive_to_90": s[90 - age] if age <= 90 else None}


def survival_identities(weights: list[D], b: Basis, age: int) -> dict:
    """Checks a weight vector against the identities every cumulative survival curve must satisfy."""
    truth = survival_curve(b, age, len(weights) - 1)
    mono = all(weights[t] <= weights[t - 1] for t in range(1, len(weights)))
    with localcontext(CTX):
        rec = all(abs(weights[t] - weights[t - 1] * b.p_rate(age + t - 1, t - 1)) < D("1e-40") for t in range(1, len(weights)))
        implied_e = sum(weights[1:], ZERO)
        true_e = sum(truth[1:], ZERO)
    return {"starts_at_one": weights[0] == ONE, "non_increasing": mono, "recursion_holds": rec,
            "implied_curtate_e": implied_e, "table_curtate_e": true_e, "passes": rec and weights[0] == ONE}


# ------------------------------------------------------------------ step 4: member cash flows
def payment(h: dict, plan_year: int, cpi: D, caps: dict) -> D:
    """CH7 annual payment in force for plan_year (zero before commencement), with no truncation."""
    k = plan_year - h["first_plan_year"]
    if k < 0:
        return ZERO
    tot = ZERO
    with localcontext(CTX):
        for s, v in h["segments"].items():
            r = min(cpi, caps[s])
            amt = dec(v) * (ONE + r) ** k
            if h["status"] == "RETIRED":
                amt = amt * (ONE + r * D(h["first_increase_months"]) / D(12))
            tot += amt
    return tot


def _fin(fx):
    return dec(fx["financial"]["cpi"]), {k: dec(v) for k, v in fx["increase_caps"].items()}


def member_cash_flows(h: dict, fx: dict, b: Basis, spouse_b: Basis | None = None, weights: str = "CUMULATIVE",
                      with_spouse: bool = True) -> dict:
    """Plan-year rows: scheduled (no deaths), member expected, spouse expected. weights selects the planted variants."""
    cpi, caps = _fin(fx)
    x = h["age_at_valuation"]
    n = b.omega - x
    surv = survival_curve(b, x, n)
    if weights == "CUMULATIVE":
        w = surv
    elif weights == "ONE_YEAR":
        w = one_year_curve(b, x, n)
    elif weights == "CUMULATIVE_AS_CONDITIONAL":
        w = [ONE]
        with localcontext(CTX):
            for t in range(1, n + 1):
                w.append(w[-1] * surv[t])
    else:
        raise MortalityError(f"unknown weights {weights}")
    dep = fx["dependants"]
    m, rev, gap = dec(dep["proportion_married"]), dec(dep["reversion"]), dep["spouse_age_difference"]
    sb = spouse_b or b
    y = x - gap
    sp = survival_curve(sb, y, n) if with_spouse else None
    c = h["first_plan_year"] - 1
    rows = {}
    with localcontext(CTX):
        for t in range(0, n):
            py = t + 1
            sched = payment(h, py, cpi, caps)
            if sched == ZERO:
                continue
            mem = sched * w[t]
            spo = ZERO
            if with_spouse and t > c:
                spo = m * rev * sched * sp[t] * (surv[c] - surv[t])
            rows[py] = {"t": t, "age": x + t, "scheduled": sched, "member": mem, "spouse": spo}
    return {"member_token": h["member_token"], "status": h["status"], "age": x, "rows": rows,
            "survival": surv, "commencement_t": c}


# ------------------------------------------------------------------ step 5: the schedule
def survival_weighted_schedule(fx: dict, b: Basis | None = None, members: list[dict] | None = None,
                               weights: str = "CUMULATIVE", rate: D | None = None, with_spouse: bool = True,
                               spouse_b: Basis | None = None, reconcile: bool = False) -> dict:
    b = b or basis(fx)
    rate = dec(fx["financial"]["discount_rate"]) if rate is None else rate
    trail = AuditTrail()
    rec = reconcile_with_ch07(fx) if reconcile else None
    ms = copy.deepcopy(members if members is not None else fx["handoff"])
    per, horizon = {}, 0
    for h in sorted(ms, key=lambda z: z["member_token"]):
        cf = member_cash_flows(h, fx, b, spouse_b, weights, with_spouse)
        per[h["member_token"]] = cf
        horizon = max(horizon, max(cf["rows"]))
        trail.write(h["member_token"], "SURVIVAL_WEIGHTED", {
            "basis": f"{b.name}/{b.scale}/{'GEN' if b.generational else 'STATIC'}", "weights": weights,
            "years": f"{min(cf['rows'])}-{max(cf['rows'])}",
            "member": str(r2(sum((r['member'] for r in cf['rows'].values()), ZERO))),
            "spouse": str(r2(sum((r['spouse'] for r in cf['rows'].values()), ZERO)))})
    cols = {k: {y: ZERO for y in range(1, horizon + 1)} for k in COHORTS + ("SPOUSE", "SCHEDULED")}
    with localcontext(CTX):
        for tok, cf in per.items():
            for py, r in cf["rows"].items():
                cols[cf["status"]][py] += r["member"]
                cols["SPOUSE"][py] += r["spouse"]
                cols["SCHEDULED"][py] += r["scheduled"]
        total = {y: sum((cols[k][y] for k in COHORTS + ("SPOUSE",)), ZERO) for y in range(1, horizon + 1)}
        v = ONE / (ONE + rate)
        disc, f = {}, ONE
        for y in range(1, horizon + 1):
            disc[y] = f
            f = f * v
        pv = {k: sum((cols[k][y] * disc[y] for y in cols[k]), ZERO) for k in COHORTS + ("SPOUSE", "SCHEDULED")}
        pv_total = sum((pv[k] for k in COHORTS + ("SPOUSE",)), ZERO)
        undisc = {k: sum(cols[k].values(), ZERO) for k in COHORTS + ("SPOUSE", "SCHEDULED")}
        und_total = sum(total.values(), ZERO)
        dur = sum((D(y - 1) * total[y] * disc[y] for y in total), ZERO) / pv_total
        member_sum = sum((sum((r["member"] + r["spouse"] for r in cf["rows"].values()), ZERO) for cf in per.values()), ZERO)
        col_sum = sum((undisc[k] for k in COHORTS + ("SPOUSE",)), ZERO)
        if abs(member_sum - und_total) > D("1e-30"):
            raise ReconciliationError("member totals do not sum to the schedule total")
        if abs(col_sum - und_total) > D("1e-30"):
            raise ReconciliationError("cohort columns do not sum to the total")
    if weights == "CUMULATIVE" and any(undisc[k] > undisc["SCHEDULED"] for k in COHORTS):
        raise ReconciliationError("expected payments exceed scheduled payments")
    return {"fixture_id": fx["fixture_id"], "basis": {"table": b.name, "scale": b.scale, "generational": b.generational,
            "multiplier": None if b.multiplier is None else str(b.multiplier), "setback": b.setback},
            "weights": weights, "rate": rate, "per_member": per, "columns": cols, "total": total, "horizon": horizon,
            "undiscounted": undisc, "undiscounted_total": und_total, "pv": pv, "pv_total": pv_total, "duration": dur,
            "ch07_reconciliation": rec, "trail": trail}


def counts(fx: dict, members=None) -> dict:
    ms = members if members is not None else fx["handoff"]
    return {k: sum(1 for m in ms if m["status"] == k) for k in COHORTS}


def scheduled_to_89(fx: dict, members=None) -> D:
    """The CH7 truncated total recomputed from the handoff (identity with CH7's grand total)."""
    cpi, caps = _fin(fx)
    ms = members if members is not None else fx["handoff"]
    with localcontext(CTX):
        return sum((payment(h, py, cpi, caps) for h in ms for py in range(1, 91 - h["age_at_valuation"])), ZERO)


def year_one_bridge(s: dict) -> dict:
    return {"retired_year1": s["columns"]["RETIRED"][1], "scheduled_year1": s["columns"]["SCHEDULED"][1],
            "spouse_year1": s["columns"]["SPOUSE"][1]}


def five_year_bands(s: dict) -> list[dict]:
    out = []
    for lo in range(1, s["horizon"] + 1, 5):
        ys = range(lo, min(lo + 4, s["horizon"]) + 1)
        with localcontext(CTX):
            out.append({"years": f"{lo}-{ys[-1]}", **{k: sum((s["columns"][k][y] for y in ys), ZERO)
                        for k in COHORTS + ("SPOUSE", "SCHEDULED")}})
    return out


# ------------------------------------------------------------------ the acceptance challenge
def acceptance_challenge(fx: dict) -> dict:
    """One synthetic pensioner aged 65, 10,000 a year flat: one-year p vs cumulative tpx, and both planted errors."""
    a = fx["acceptance_panel"]
    b = basis(fx)
    x, amt = a["age"], dec(a["pension_pa"])
    cum = survival_curve(b, x)
    one = one_year_curve(b, x)
    rows = []
    with localcontext(CTX):
        cac = [ONE]
        for t in range(1, len(cum)):
            cac.append(cac[-1] * cum[t])
        for t in a["horizon_years"]:
            rows.append({"t": t, "age": x + t, "one_year_p": one[t], "cumulative_tpx": cum[t], "cum_as_cond": cac[t],
                         "ratio_one_to_cum": (one[t] / cum[t]) if cum[t] else None,
                         "expected_correct": amt * cum[t], "expected_one_year": amt * one[t]})
        rate = dec(fx["financial"]["discount_rate"])
        v = ONE / (ONE + rate)
        pv = lambda w: sum((amt * w[t] * v ** t for t in range(len(w) - 1)), ZERO)
        und = lambda w: sum((amt * w[t] for t in range(len(w) - 1)), ZERO)
        res = {"pv_correct": pv(cum), "pv_one_year": pv(one), "pv_cum_as_cond": pv(cac),
               "undisc_correct": und(cum), "undisc_one_year": und(one), "undisc_cum_as_cond": und(cac)}
        res["pv_overstatement_pct"] = (res["pv_one_year"] / res["pv_correct"] - 1) * 100
        res["pv_understatement_pct"] = (res["pv_cum_as_cond"] / res["pv_correct"] - 1) * 100
    return {"rows": rows, **res, "identities_correct": survival_identities(cum, b, x),
            "identities_one_year": survival_identities(one, b, x)}


def priya_check(fx: dict) -> dict:
    """CH1 Table 1.3 reproduced, then the 30-year shortcut error measured on the synthetic female table."""
    p = fx["priya"]
    amt = dec(p["pension_pa"])
    cond = [dec(c) for c in p["conditional"]]
    cum, rows = ONE, []
    with localcontext(CTX):
        for i, c in enumerate(cond, 1):
            cum = cum * c
            rows.append({"t": i, "conditional": c, "cumulative": cum, "expected": amt * cum})
        b = basis(fx, table=p["table"])
        s = survival_curve(b, p["age"], p["years"])
        one = one_year_curve(b, p["age"], p["years"])
        correct = sum((amt * s[t] for t in range(1, p["years"] + 1)), ZERO)
        flat = amt * one[1] * p["years"]
        oneyear = sum((amt * one[t] for t in range(1, p["years"] + 1)), ZERO)
    return {"table_1_3": rows, "p65": one[1], "s30": s[p["years"]], "correct_30": correct, "flat_shortcut_30": flat,
            "one_year_30": oneyear, "flat_error": flat - correct, "one_year_error": oneyear - correct,
            "last_payment_correct": amt * s[p["years"]], "last_payment_flat": amt * one[1]}


# ------------------------------------------------------------------ planted teaching bugs
def bug_one_year_as_cumulative(fx: dict) -> dict:
    """BUG (a): weights each payment by the one-year p for the year just ended instead of tpx."""
    return survival_weighted_schedule(fx, weights="ONE_YEAR")


def bug_static_period(fx: dict) -> dict:
    """BUG (b): the basis says generational, the code uses base rates in every year (period table)."""
    b = basis(fx, generational=False)
    return survival_weighted_schedule(fx, b=b, spouse_b=b)


def bug_off_by_one_age(fx: dict) -> dict:
    """BUG (c): looks up q at age x + 1 (age next birthday) where the convention says age at the start of the year."""
    b = basis(fx, age_offset=1)
    return survival_weighted_schedule(fx, b=b, spouse_b=b)


def diag_cumulative_as_conditional(fx: dict) -> dict:
    """Diagnostic of the reverse error: cumulative probabilities multiplied again as if conditional."""
    return survival_weighted_schedule(fx, weights="CUMULATIVE_AS_CONDITIONAL")


# ------------------------------------------------------------------ life expectancy and shocks
def life_expectancy_table(fx: dict) -> list[dict]:
    rows = []
    for t in ("SYN-M26", "SYN-F26", "SYN-U26"):
        for age in (45, 65, 75):
            per = life_expectancy(basis(fx, table=t, generational=False), age)
            coh = life_expectancy(basis(fx, table=t), age)
            rows.append({"table": t, "age": age, "period": per["complete"], "cohort": coh["complete"],
                         "gap": coh["complete"] - per["complete"]})
    return rows


def cohort_e65_at_retirement(fx: dict, age_now: int, table: str = "SYN-U26") -> D:
    """Complete expectation at 65 for someone aged age_now today, generational basis (improvement to 65 included)."""
    b = basis(fx, table=table)
    k0 = 65 - age_now
    with localcontext(CTX):
        s, cur = ONE, ZERO
        for j in range(b.omega - 65):
            s = s * b.p_rate(65 + j, k0 + j)
            cur += s
        return cur + D("0.5")


def shock_table(fx: dict, base_s: dict | None = None) -> list[dict]:
    base_s = base_s or survival_weighted_schedule(fx)
    e0 = life_expectancy(basis(fx), 65)["complete"]
    rows = []
    for sh in fx["shocks"]:
        b = shocked_basis(fx, sh["id"])
        s = survival_weighted_schedule(fx, b=b, spouse_b=b)
        e = life_expectancy(b, 65)["complete"]
        with localcontext(CTX):
            rows.append({"id": sh["id"], "label": sh["label"], "e65": e, "e65_change": e - e0,
                         "pv": s["pv_total"], "pv_change": s["pv_total"] - base_s["pv_total"],
                         "pv_change_pct": (s["pv_total"] / base_s["pv_total"] - 1) * 100,
                         "duration": s["duration"],
                         "by_cohort_pct": {k: (s["pv"][k] / base_s["pv"][k] - 1) * 100 for k in COHORTS + ("SPOUSE",)}})
    return rows


def bring_forward_omission(fx: dict, years: int = 9) -> dict:
    """Approximates forgetting to project a base table from its effective date: q x (1 / (1 - 1.5%)) ** years at all ages."""
    b0 = basis(fx)
    with localcontext(CTX):
        mult = (ONE / (ONE - b0.rate)) ** years
    b = basis(fx, multiplier=mult)
    base = survival_weighted_schedule(fx)
    s = survival_weighted_schedule(fx, b=b, spouse_b=b)
    with localcontext(CTX):
        return {"multiplier": mult, "pv": s["pv_total"], "pv_change": s["pv_total"] - base["pv_total"],
                "pv_change_pct": (s["pv_total"] / base["pv_total"] - 1) * 100}


def pensioner_setback_vs_duplication(fx: dict) -> dict:
    """Answers the CH6 prediction pause: one-year longer life for every pensioner versus 1 in 100 duplicated."""
    base = survival_weighted_schedule(fx)
    sb = shocked_basis(fx, "SB1")
    ret = [h for h in fx["handoff"] if h["status"] == "RETIRED"]
    oth = [h for h in fx["handoff"] if h["status"] != "RETIRED"]
    s_ret = survival_weighted_schedule(fx, b=sb, spouse_b=sb, members=ret)
    s_oth = survival_weighted_schedule(fx, members=oth)
    with localcontext(CTX):
        new = s_ret["pv_total"] + s_oth["pv_total"]
        e_base = life_expectancy(basis(fx), 70)["complete"]
        e_sb = life_expectancy(sb, 70)["complete"]
        return {"pv_base": base["pv_total"], "pv_pensioner_setback": new,
                "change_pct": (new / base["pv_total"] - 1) * 100, "duplication_pct": D(1),
                "e70_base": e_base, "e70_setback": e_sb}


def rate_interaction(fx: dict) -> dict:
    out = {}
    for lab, r in (("5%", dec(fx["financial"]["discount_rate"])), ("3%", dec(fx["financial"]["alt_discount_rate"])), ("0%", ZERO)):
        base = survival_weighted_schedule(fx, rate=r)
        b = shocked_basis(fx, "SB1")
        sh = survival_weighted_schedule(fx, b=b, spouse_b=b, rate=r)
        with localcontext(CTX):
            out[lab] = {"pv": base["pv_total"], "pv_sb1": sh["pv_total"], "pct": (sh["pv_total"] / base["pv_total"] - 1) * 100,
                        "duration": base["duration"]}
    return out


def sex_bracket(fx: dict) -> dict:
    out = {}
    for lab, mt, st in (("ALL_MALE", "SYN-M26", "SYN-F26"), ("ALL_FEMALE", "SYN-F26", "SYN-M26"), ("UNISEX", "SYN-U26", "SYN-U26")):
        s = survival_weighted_schedule(fx, b=basis(fx, table=mt), spouse_b=basis(fx, table=st))
        out[lab] = {"pv": s["pv_total"], "pv_member": sum((s["pv"][k] for k in COHORTS), ZERO), "pv_spouse": s["pv"]["SPOUSE"]}
    return out


# ------------------------------------------------------------------ member and portfolio uncertainty
def member_pv_distribution(h: dict, fx: dict, b: Basis, rate: D) -> dict:
    """Own pension only. K = curtate future lifetime; PV | K=k = sum_{t<=k} v^t B_t; exact mean and variance."""
    cpi, caps = _fin(fx)
    x = h["age_at_valuation"]
    n = b.omega - x
    s = survival_curve(b, x, n)
    with localcontext(CTX):
        v = ONE / (ONE + rate)
        mean = sq = cum = ZERO
        f = ONE
        for k in range(n):
            cum += f * payment(h, k + 1, cpi, caps)
            pk = s[k] - s[k + 1]
            mean += pk * cum
            sq += pk * cum * cum
            f = f * v
        var = sq - mean * mean
        sd = var.sqrt()
        cv = sd / mean if mean else None
    return {"member_token": h["member_token"], "mean": mean, "var": var, "sd": sd, "cv": cv}


def portfolio_uncertainty(fx: dict, copies=(1, 100, 10000)) -> dict:
    b = basis(fx)
    rate = dec(fx["financial"]["discount_rate"])
    hs = sorted(fx["handoff"], key=lambda z: z["member_token"])
    rows = [member_pv_distribution(h, fx, b, rate) for h in hs]
    sb = shocked_basis(fx, "Q90")
    rows_sh = [member_pv_distribution(h, fx, sb, rate) for h in hs]
    with localcontext(CTX):
        mean = sum((r["mean"] for r in rows), ZERO)
        var = sum((r["var"] for r in rows), ZERO)
        sys_shift = sum((r["mean"] for r in rows_sh), ZERO) - mean
        scale = []
        for n in copies:
            nd = D(n)
            sd = (var * nd).sqrt()
            scale.append({"copies": n, "members": len(hs) * n, "mean": mean * nd, "sd": sd, "sd_pct": sd / (mean * nd) * 100,
                          "systematic_q90": sys_shift * nd, "systematic_pct": sys_shift / mean * 100})
        psd = var.sqrt()
    return {"members": rows, "portfolio_mean": mean, "portfolio_sd": psd, "systematic_q90": sys_shift, "scaling": scale}


# ------------------------------------------------------------------ early retirement and cost neutrality
def annuity_due_from(fx: dict, b: Basis, age_now: int, start_age: int, rate: D) -> D:
    """Value at the valuation date of 1 a year payable from start_age for life (annuity-due, level)."""
    s = survival_curve(b, age_now)
    with localcontext(CTX):
        v = ONE / (ONE + rate)
        return sum((s[t] * v ** t for t in range(start_age - age_now, len(s) - 1)), ZERO)


def early_retirement_neutrality(fx: dict) -> dict:
    er = fx["early_retirement"]
    h = next(m for m in fx["handoff"] if m["member_token"] == er["test_member"])
    b = basis(fx)
    rate = dec(fx["financial"]["discount_rate"])
    x = h["age_at_valuation"]
    s = survival_curve(b, x)
    with localcontext(CTX):
        a65 = annuity_due_from(fx, b, x, er["npa"], rate)
        a60 = annuity_due_from(fx, b, x, er["test_age"], rate)
        neutral = a65 / a60
        plan = ONE - dec(er["plan_reduction_per_year"]) * (er["npa"] - er["test_age"])
        a65z = annuity_due_from(fx, b, x, er["npa"], ZERO)
        a60z = annuity_due_from(fx, b, x, er["test_age"], ZERO)
        surv = s[er["npa"] - x] / s[er["test_age"] - x]
    return {"member_token": h["member_token"], "age_now": x, "a65": a65, "a60": a60, "neutral_factor": neutral,
            "plan_factor": plan, "plan_minus_neutral": plan - neutral, "neutral_factor_no_discount": a65z / a60z,
            "survival_60_to_65": surv}


# ------------------------------------------------------------------ institutions
def mercia_mldb(fx: dict) -> dict:
    ms = fx["mldb_handoff"]
    if any(m["status"] == "ACTIVE" for m in ms):
        raise MortalityError("MLDB is closed to accrual and must have no active members")
    base = survival_weighted_schedule(fx, members=ms)
    b = shocked_basis(fx, "SB1")
    sh = survival_weighted_schedule(fx, b=b, spouse_b=b, members=ms)
    with localcontext(CTX):
        pct = (sh["pv_total"] / base["pv_total"] - 1) * 100
    return {"schedule": base, "pv": base["pv_total"], "pv_sb1": sh["pv_total"], "sb1_pct": pct, "duration": base["duration"]}


def aurelia_comparison(fx: dict) -> dict:
    a = fx["aurelia"]
    rate = dec(fx["financial"]["discount_rate"])
    out = {}
    for plan, age in (("AUK", a["auk_test_age"]), ("ACE", a["ace_age"])):
        b = basis(fx, plan)
        out[plan] = {"table": b.name, "scale": b.scale, "currency": fx["bases"][plan]["currency"],
                     "period_e65": life_expectancy(basis(fx, plan, generational=False), 65)["complete"],
                     "cohort_e65_now": life_expectancy(b, 65)["complete"],
                     "test_age": age, "deferred_annuity_65": annuity_due_from(fx, b, age, 65, rate)}
    return {"plans": out, "rule": a["rule"]}


def aurelia_group_single_table(fx: dict) -> None:
    tabs = {(fx["bases"][p]["table"], fx["bases"][p]["scale"]) for p in ("AUK", "ACE")}
    if len(tabs) > 1:
        raise BasisMismatchError(f"AUK and ACE are valued on different bases {sorted(tabs)}; the group view cites each plan's own basis")


def northbridge(fx: dict, measure: str = "survival_weighted_liability") -> dict:
    nb = fx["northbridge"]
    if measure != "member_longevity_illustration":
        raise InapplicableMeasureError("INAPPLICABLE_DC_PLAN: a defined contribution plan has no survival-weighted liability; longevity risk sits with the member")
    b = basis(fx)
    s = survival_curve(b, nb["member_illustration_age"])
    return {"plan_id": nb["plan_id"], "age": nb["member_illustration_age"],
            "survive_to": {a: s[a - nb["member_illustration_age"]] for a in nb["illustration_ages"]},
            "note": "member-level illustration of how long a pot may need to last; not a plan liability"}


# ------------------------------------------------------------------ CLI
def summary(fx: dict) -> dict:
    s = survival_weighted_schedule(fx, reconcile=True)
    return {"fixture": fx["fixture_id"], "members": len(s["per_member"]), "pv_total": money(s["pv_total"]),
            "undiscounted_total": money(s["undiscounted_total"]), "duration": str(s["duration"].quantize(D("0.01"))),
            "audit_digest": s["trail"].digest, "audit_entries": len(s["trail"].entries)}


def main(argv=None) -> int:
    fx = load_fixture()
    print(json.dumps(summary(fx), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
