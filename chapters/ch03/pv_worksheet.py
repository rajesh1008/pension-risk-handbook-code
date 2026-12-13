#!/usr/bin/env python3
"""Chapter 3 lab: the PV worksheet.

Discount one benefit over one, two and many years under several compounding conventions;
compare nominal cash at nominal rates with real cash at exact Fisher-consistent real rates;
quantify the error from an inconsistent curve; and run the acceptance challenge (change the
discount rate without changing the promised cash) on the Mercia Legacy DB Plan ladder.

Standard library only. Arithmetic in Decimal (40 significant digits); amounts are rounded only
for display. Fixture: fixture_ch03.json (CH3-1.0.0). Evidence label: derived under stated assumptions.

Usage:
  python3 code/ch03_present_value/pv_worksheet.py          # printed worksheet
  python3 code/ch03_present_value/pv_worksheet.py --json   # machine-readable
"""
from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, getcontext
from pathlib import Path

getcontext().prec = 40
HERE = Path(__file__).resolve().parent
FIXTURE_PATH = HERE / "fixture_ch03.json"
ONE = Decimal(1)
ZERO = Decimal(0)
PERIODS = {"annual": 1, "semiannual": 2, "quarterly": 4, "monthly": 12}
BASES = ("nominal", "real")


def D(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def q(x: Decimal, places: str = "0.01") -> Decimal:
    return D(x).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def load_fixture(path: Path = FIXTURE_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ------------------------------------------------------------------ errors
class RateDomainError(ValueError):
    """Rate outside the domain where the discount factor is positive and finite."""

    def __init__(self, rate, convention: str):
        self.rate, self.convention, self.code = rate, convention, "RATE_OUTSIDE_DOMAIN"
        super().__init__(f"{self.code}: rate {rate} invalid for {convention} compounding "
                         f"(need 1 + r/m > 0)")


class CurveBasisMismatchError(ValueError):
    """Cash flows and curve carry different inflation bases (nominal vs real)."""

    def __init__(self, cash_basis: str, curve_basis: str):
        self.cash_basis, self.curve_basis, self.code = cash_basis, curve_basis, "CASH_CURVE_BASIS_MISMATCH"
        super().__init__(f"{self.code}: {cash_basis} cash flows cannot be discounted on a {curve_basis} curve")


class CurrencyCurveMismatchError(ValueError):
    def __init__(self, cash_ccy: str, curve_ccy: str):
        self.cash_ccy, self.curve_ccy, self.code = cash_ccy, curve_ccy, "CURRENCY_CURVE_MISMATCH"
        super().__init__(f"{self.code}: {cash_ccy} cash flows cannot be discounted on a {curve_ccy} curve")


class SponsorPromiseInapplicableError(ValueError):
    """A DC account balance is already a market value, not a sponsor promise to be discounted."""

    def __init__(self, plan_id: str):
        self.plan_id, self.code = plan_id, "DC_BALANCE_NOT_A_SPONSOR_PROMISE"
        super().__init__(f"{self.code}: {plan_id} balance is a market value; no sponsor PV exists")


# ------------------------------------------------------------------ discount factors
def check_rate(rate, convention: str = "annual") -> Decimal:
    r = D(rate)
    if convention == "continuous":
        return r
    if convention not in PERIODS:
        raise ValueError(f"unknown convention {convention}")
    if ONE + r / PERIODS[convention] <= ZERO:
        raise RateDomainError(r, convention)
    return r


def discount_factor(rate, years, convention: str = "annual") -> Decimal:
    """v(t) = (1 + r/m)^(-m t) for discrete m; exp(-r t) for continuous. t in years, t >= 0."""
    r, t = check_rate(rate, convention), D(years)
    if t < ZERO:
        raise ValueError("time must be non-negative")
    if convention == "continuous":
        return (-r * t).exp()
    m = PERIODS[convention]
    base = ONE + r / m
    n = m * t
    if n == n.to_integral_value():
        return ONE / (base ** int(n))
    return (-(n * base.ln())).exp()


def pv_single(amount, rate, years, convention: str = "annual") -> Decimal:
    return D(amount) * discount_factor(rate, years, convention)


def equivalent_rate(rate, from_conv: str, to_conv: str) -> Decimal:
    """Rate in to_conv giving the same one-year growth as rate in from_conv."""
    growth = ONE / discount_factor(rate, 1, from_conv)
    if to_conv == "continuous":
        return growth.ln()
    m = PERIODS[to_conv]
    return m * ((growth.ln() / m).exp() - ONE)


def year_fraction(start: date, end: date, basis: str = "ACT/365F") -> Decimal:
    if basis == "ACT/365F":
        return D((end - start).days) / 365
    if basis == "ACT/360":
        return D((end - start).days) / 360
    if basis == "30/360":
        d1, d2 = min(start.day, 30), end.day
        if d1 == 30 and d2 == 31:
            d2 = 30
        return D(360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)) / 360
    raise ValueError(f"unknown day count {basis}")


# ------------------------------------------------------------------ tagged cash flows and curves
@dataclass(frozen=True)
class CashFlows:
    name: str
    basis: str            # "nominal" or "real" (today's money)
    currency: str
    flows: tuple          # ((t_years, amount), ...)

    def fingerprint(self) -> str:
        s = "|".join(f"{D(t)}:{D(a)}" for t, a in self.flows)
        return hashlib.sha256(f"{self.basis}|{self.currency}|{s}".encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Curve:
    name: str
    basis: str
    currency: str
    flat: Decimal | None = None
    spot: tuple = ()      # ((t_years, annual effective spot), ...); linear interpolation, flat ends

    def rate(self, t) -> Decimal:
        if self.flat is not None:
            return D(self.flat)
        pts = sorted((D(a), D(b)) for a, b in self.spot)
        t = D(t)
        if t <= pts[0][0]:
            return pts[0][1]
        for (t0, r0), (t1, r1) in zip(pts, pts[1:]):
            if t <= t1:
                return r0 + (r1 - r0) * (t - t0) / (t1 - t0)
        return pts[-1][1]

    def shifted(self, bp: int) -> "Curve":
        s = D(bp) / 10000
        if self.flat is not None:
            return Curve(f"{self.name}{bp:+d}bp", self.basis, self.currency, flat=D(self.flat) + s)
        return Curve(f"{self.name}{bp:+d}bp", self.basis, self.currency,
                     spot=tuple((t, D(r) + s) for t, r in self.spot))


def validate(cf: CashFlows, curve: Curve) -> None:
    """The automated curve-tag check of Session 3.5."""
    if cf.basis not in BASES or curve.basis not in BASES:
        raise ValueError("basis must be 'nominal' or 'real'")
    if cf.currency != curve.currency:
        raise CurrencyCurveMismatchError(cf.currency, curve.currency)
    if cf.basis != curve.basis:
        raise CurveBasisMismatchError(cf.basis, curve.basis)


def pv(cf: CashFlows, curve: Curve) -> Decimal:
    validate(cf, curve)
    return sum((D(a) * discount_factor(curve.rate(t), t) for t, a in cf.flows), ZERO)


def pv_unchecked(flows, rate) -> Decimal:
    return sum((D(a) * discount_factor(rate, t) for t, a in flows), ZERO)


def duration(flows, rate) -> Decimal:
    """Macaulay duration in years at a flat annual rate."""
    p = pv_unchecked(flows, rate)
    return sum((D(t) * D(a) * discount_factor(rate, t) for t, a in flows), ZERO) / p


# ------------------------------------------------------------------ Fisher
def fisher_real(nominal, inflation) -> Decimal:
    """Exact: 1 + r_real = (1 + r_nom) / (1 + pi)."""
    return (ONE + D(nominal)) / (ONE + D(inflation)) - ONE


def fisher_nominal(real, inflation) -> Decimal:
    return (ONE + D(real)) * (ONE + D(inflation)) - ONE


def fisher_linear(nominal, inflation) -> Decimal:
    """The shortcut r_nom - pi. Not exact; kept to measure its drift."""
    return D(nominal) - D(inflation)


def to_nominal(cf: CashFlows, inflation) -> CashFlows:
    if cf.basis != "real":
        raise ValueError("already nominal")
    g = ONE + D(inflation)
    return CashFlows(cf.name + "/nominal", "nominal", cf.currency,
                     tuple((t, D(a) * g ** int(D(t))) for t, a in cf.flows))


# ------------------------------------------------------------------ planted failures
def pv_inconsistent_real_at_nominal(real_flows, nominal_rate) -> Decimal:
    """PLANTED FAILURE: discounts real (today's money) cash at a nominal rate with no tag check.
    Understates the PV of inflation-linked cash whenever inflation is positive."""
    return pv_unchecked(real_flows, nominal_rate)


def pv_real_with_linear_fisher(real_flows, nominal_rate, inflation) -> Decimal:
    """PLANTED FAILURE: uses r_nom - pi as if it were the exact real rate."""
    return pv_unchecked(real_flows, fisher_linear(nominal_rate, inflation))


def mismatch_table(real_flows, nominal_rate, inflation) -> dict:
    """Correct PV and the error of each inconsistent pairing (Session 3.5 sign table)."""
    nom_flows = tuple((t, D(a) * (ONE + D(inflation)) ** int(D(t))) for t, a in real_flows)
    rr = fisher_real(nominal_rate, inflation)
    correct = pv_unchecked(real_flows, rr)
    cases = {
        "real_cash_at_nominal_rate": pv_unchecked(real_flows, nominal_rate),
        "nominal_cash_at_real_rate": pv_unchecked(nom_flows, rr),
        "real_cash_at_linear_fisher": pv_unchecked(real_flows, fisher_linear(nominal_rate, inflation)),
    }
    out = {"correct": correct, "nominal_check": pv_unchecked(nom_flows, nominal_rate), "real_rate": rr, "cases": {}}
    for k, v in cases.items():
        out["cases"][k] = {"pv": v, "error": v - correct, "error_pct": 100 * (v - correct) / correct}
    return out


# ------------------------------------------------------------------ annuities and ladders
def annuity_due(n: int, rate) -> Decimal:
    return sum((discount_factor(rate, k) for k in range(n)), ZERO)


def annuity_immediate(n: int, rate) -> Decimal:
    return sum((discount_factor(rate, k) for k in range(1, n + 1)), ZERO)


def geometric_shape(years: int, runoff) -> tuple:
    g = D(runoff)
    return tuple((t, g ** (t - 1)) for t in range(1, years + 1))


def mercia_ladder(fx: dict) -> CashFlows:
    """Shape scaled so that PV at the certified base rate equals base_pv_m; cash rounded to 1 pound."""
    m = fx["mercia_ladder"]
    shape = geometric_shape(m["years"], m["runoff_factor"])
    scale = D(m["base_pv_m"]) / pv_unchecked(shape, m["base_rate"])
    flows = tuple((t, q(scale * s, "0.000001")) for t, s in shape)
    return CashFlows("MLDB projected outgo", m["basis"], "GBP", flows)


def solve_rate(flows, target_pv, lo="-0.05", hi="0.20", tol="1e-12") -> Decimal:
    lo, hi, target = D(lo), D(hi), D(target_pv)
    for _ in range(200):
        mid = (lo + hi) / 2
        if pv_unchecked(flows, mid) > target:
            lo = mid
        else:
            hi = mid
        if hi - lo < D(tol):
            break
    return (lo + hi) / 2


def funding(assets, obligation) -> dict:
    a, o = D(assets), D(obligation)
    if o <= ZERO:
        raise ValueError("obligation must be positive for a funded percentage")
    return {"deficit": o - a, "funded_pct": 100 * a / o}


def acceptance_challenge(fx: dict) -> dict:
    """Change the discount rate without changing the promised cash."""
    m = fx["mercia_ladder"]
    cf = mercia_ladder(fx)
    before = cf.fingerprint()
    base = D(m["base_rate"])
    rows = []
    for bp in m["shifts_bp"]:
        curve = Curve("FV-2026.1", "nominal", "GBP", flat=base).shifted(bp)
        p = pv(cf, curve)
        f = funding(m["assets_before_m"], p)
        rows.append({"shift_bp": bp, "rate": curve.flat, "pv_m": p, "deficit_m": f["deficit"],
                     "funded_pct": f["funded_pct"]})
    r_star = solve_rate(cf.flows, m["target_pv_m"])
    after = cf.fingerprint()
    total_cash = sum((D(a) for _, a in cf.flows), ZERO)
    return {"rows": rows, "rate_for_target": r_star, "fall_bp": (base - r_star) * 10000,
            "duration_years": duration(cf.flows, base), "total_undiscounted_cash_m": total_cash,
            "cash_fingerprint_before": before, "cash_fingerprint_after": after,
            "opening": {"before": funding(m["assets_before_m"], m["base_pv_m"]),
                        "after": funding(m["assets_after_m"], pv_unchecked(cf.flows, r_star))}}


# ------------------------------------------------------------------ bases across purposes
def bases_table(fx: dict) -> list:
    cf = mercia_ladder(fx)
    out = []
    for b in fx["mercia_bases"]:
        p = pv(cf, Curve(b["basis_id"], "nominal", "GBP", flat=D(b["rate"])))
        out.append({**b, "pv_m": p, "vs_funding_m": p - D(fx["mercia_ladder"]["base_pv_m"])})
    return out


# ------------------------------------------------------------------ Aurelia and Northbridge
def aurelia(fx: dict) -> dict:
    out = {}
    plans = fx["aurelia"]["plans"]
    for p in plans:
        real = CashFlows(p["plan"], "real", p["currency"],
                         tuple((t, D(p["real_cash_first_year_m"]) * s) for t, s in geometric_shape(p["years"], p["runoff_factor"])))
        nom = to_nominal(real, p["inflation"])
        nom_curve = Curve(p["plan"] + "-NOM", "nominal", p["currency"], flat=D(p["nominal_rate"]))
        real_curve = Curve(p["plan"] + "-REAL", "real", p["currency"], flat=fisher_real(p["nominal_rate"], p["inflation"]))
        out[p["plan"]] = {"pv_nominal_route": pv(nom, nom_curve), "pv_real_route": pv(real, real_curve),
                          "real_rate": real_curve.flat, "nominal_flows": nom, "currency": p["currency"]}
    uk, eu = plans
    # inconsistent: EUR nominal cash discounted with the GBP nominal rate (tag check would reject)
    eur_nom = out[eu["plan"]]["nominal_flows"]
    wrong = pv_unchecked(eur_nom.flows, uk["nominal_rate"])
    fxr = D(fx["aurelia"]["fx"]["rate"])
    out["cross"] = {"eur_cash_at_gbp_rate": wrong, "error": wrong - out[eu["plan"]]["pv_nominal_route"],
                    "eur_pv_in_gbp": out[eu["plan"]]["pv_nominal_route"] * fxr,
                    "group_total_gbp": out[uk["plan"]]["pv_nominal_route"] + out[eu["plan"]]["pv_nominal_route"] * fxr}
    return out


def sponsor_pv_of_dc_balance(plan_id: str, plan_type: str, balance):
    if plan_type == "DC":
        raise SponsorPromiseInapplicableError(plan_id)
    raise ValueError("only DC balances are handled here")


def dc_projection(fx: dict) -> dict:
    n = fx["northbridge"]
    bal, c, r, pi, yrs = D(n["balance_gbp"]), D(n["annual_contribution_gbp"]), D(n["nominal_return"]), D(n["inflation"]), int(n["years"])
    path = []
    for _ in range(yrs):
        bal = bal * (ONE + r) + c
        path.append(bal)
    deflator = (ONE + pi) ** yrs
    return {"nominal_pot": bal, "real_pot_todays_money": bal / deflator, "deflator": deflator,
            "double_discount_error": D(n["balance_gbp"]) * discount_factor(r, yrs) - D(n["balance_gbp"])}


# ------------------------------------------------------------------ worksheet
def worksheet(fx: dict | None = None) -> dict:
    fx = fx or load_fixture()
    d = fx["daniel"]
    amt, r = D(d["annual_pension_gbp"]), D(d["base_rate"])
    horizons = {}
    for h in d["horizons_years"]:
        horizons[str(h)] = {c: pv_single(amt, r, h, c) for c in fx["compounding_conventions"]}
    ci = d["ch01_contingent"]
    exp_amt = D(ci["amount"]) * D(ci["survival"][0]) * D(ci["survival"][1])
    ix = d["ch01_indexed"]
    fis = fx["fisher"]
    fisher_rows = []
    rr, rl = fisher_real(fis["nominal_rate"], fis["inflation"]), fisher_linear(fis["nominal_rate"], fis["inflation"])
    for h in fis["horizons_years"]:
        nominal_cash = (ONE + D(fis["inflation"])) ** h * 100
        fisher_rows.append({"years": h, "nominal_route": pv_single(nominal_cash, fis["nominal_rate"], h),
                            "real_route_exact": pv_single(100, rr, h), "real_route_linear": pv_single(100, rl, h)})
    return {
        "fixture_version": fx["fixture_version"],
        "daniel_horizons": horizons,
        "annuity": {"due_20_at_3pct": annuity_due(d["lifetime_payments"], d["annuity_rate"]),
                    "due_20_at_5pct": annuity_due(d["lifetime_payments"], r)},
        "ch01_contingent": {"at_4": exp_amt * discount_factor(ci["rate_before"], 2),
                            "at_3": exp_amt * discount_factor(ci["rate_after"], 2)},
        "ch01_indexed": {"at_3pct_inflation": pv_single(D(ix["real_amount"]) * (ONE + D(ix["inflation_before"])) ** ix["years"], ix["nominal_rate"], ix["years"]),
                         "at_4pct_inflation": pv_single(D(ix["real_amount"]) * (ONE + D(ix["inflation_after"])) ** ix["years"], ix["nominal_rate"], ix["years"])},
        "fisher": {"real_exact": rr, "real_linear": rl, "rows": fisher_rows},
        "mismatch": mismatch_table(mercia_real_example(fx), fis["nominal_rate"], fis["inflation"]),
        "acceptance": acceptance_challenge(fx),
        "bases": bases_table(fx),
        "aurelia": aurelia(fx),
        "northbridge": dc_projection(fx),
    }


def mercia_real_example(fx: dict) -> tuple:
    """Inflation-linked version of the Mercia shape: real cash in today's money, first year 6.0m."""
    m = fx["mercia_ladder"]
    return tuple((t, D("6") * s) for t, s in geometric_shape(m["years"], m["runoff_factor"]))


def _jsonable(o):
    if isinstance(o, Decimal):
        return str(q(o, "0.000001"))
    if isinstance(o, CashFlows):
        return {"name": o.name, "basis": o.basis, "currency": o.currency, "n_flows": len(o.flows)}
    if isinstance(o, dict):
        return {k: _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    return o


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Chapter 3 PV worksheet")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    w = worksheet()
    if args.json:
        print(json.dumps(_jsonable(w), indent=2))
        return 0
    print(f"PV worksheet ({w['fixture_version']})")
    for h, row in w["daniel_horizons"].items():
        print(f"  GBP 1,200 in {h:>2} y at 5%: " + "; ".join(f"{c} {q(v)}" for c, v in row.items()))
    acc = w["acceptance"]
    print(f"  MLDB duration at 5.00%: {q(acc['duration_years'])} years; rate for 106m: {q(acc['rate_for_target']*100, '0.0001')}%"
          f" (fall {q(acc['fall_bp'], '0.1')} bp); cash unchanged: {acc['cash_fingerprint_before'] == acc['cash_fingerprint_after']}")
    for row in acc["rows"]:
        print(f"    {row['shift_bp']:+5d} bp  rate {q(row['rate']*100, '0.01')}%  PV {q(row['pv_m'], '0.01')}m"
              f"  deficit vs 90m {q(row['deficit_m'], '0.01')}m  funded {q(row['funded_pct'], '0.01')}%")
    o = acc["opening"]["after"]
    print(f"  Opening case after: deficit {q(o['deficit'], '0.01')}m; funded {q(o['funded_pct'], '0.01')}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
