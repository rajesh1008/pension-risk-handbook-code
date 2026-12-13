#!/usr/bin/env python3
"""Chapter 9 lab: the curve grid (fixture CH9-1.0.0, consuming CH8-1.0.0).

Builds a term structure for nominal and inflation-linked cash, values the Chapter 8 survival-weighted
expected cash flows on it, and measures how the value moves when the curve moves:

  1. curves: synthetic nominal gilt spot curve, AA spread, RPI breakeven, RPI-CPI wedge (pre/post 2030);
     linear interpolation in spot rate, flat extrapolation; discount factors, one-year forwards;
     exact Fisher real curve; CPI forwards; LPI-capped effective increases.
  2. cash flows: the CH8 unit survival weights x CH7 segments x index ratios projected on the CPI forwards.
  3. valuation: PV on the full curve; the cash-flow-weighted single equivalent discount rate (SEDR).
  4. risk: parallel shifts, short-end / long-end / belly shifts, steepeners and flatteners, key-rate PV01,
     inflation IE01 and its buckets, effective duration and convexity.
  5. acceptance challenge: short-end versus long-end shifts, the hidden curve-shape risk of a flat shock,
     and a PV01-matched 10-year hedge.
  6. planted bugs: (a) real cash flows on a nominal curve / double-counted inflation, (b) unweighted average
     of spot rates as the single rate, (c) duration-only estimates of large shifts (convexity dropped).
  7. institutions: Mercia MLDB, Aurelia AUK (GBP) vs ACE (EUR), Northbridge (DC: refused).

All curves are SYNTHETIC. Decimal arithmetic at 50 significant digits; floats are refused.
"""
from __future__ import annotations

import copy
import hashlib
import json
from decimal import Decimal as D, Context, ROUND_HALF_UP, localcontext
from fractions import Fraction
from pathlib import Path

FIXTURE = Path(__file__).with_name("fixture_ch09.json")
CTX = Context(prec=50, rounding=ROUND_HALF_UP)
ZERO, ONE, BP = D(0), D(1), D("0.0001")
COHORTS = ("ACTIVE", "DEFERRED", "RETIRED")
SEG_CLASS = {"S1": "FIXED", "S2": "LPI5", "S3": "LPI25", "S4": "LPI25"}


class CurveError(Exception):
    """Base class for curve-grid errors."""


class CurrencyMismatchError(CurveError):
    """Cash flows in one currency discounted on a curve in another."""


class InapplicableMeasureError(CurveError):
    """The measure has no meaning for this plan (e.g. a DC plan)."""


class ReconciliationError(CurveError):
    """An identity that must hold does not."""


def load_fixture(path: Path | None = None) -> dict:
    return json.loads((path or FIXTURE).read_text(encoding="utf-8"))


def dec(x) -> D:
    if isinstance(x, float):
        raise TypeError("floats are refused; pass str, int, Fraction or Decimal")
    if isinstance(x, D):
        return x
    if isinstance(x, Fraction):
        with localcontext(CTX):
            return D(x.numerator) / D(x.denominator)
    if isinstance(x, str) and "/" in x:
        return dec(Fraction(x))
    return D(x)


def money(x: D) -> str:
    return f"{x.quantize(D('0.01'), rounding=ROUND_HALF_UP):,.2f}"


def bps(x: D) -> D:
    with localcontext(CTX):
        return x / BP


# ------------------------------------------------------------------ 1. curves
class Curve:
    """A spot (zero-coupon) curve: annual compounding, linear interpolation in spot, flat extrapolation."""

    def __init__(self, name: str, nodes: dict[int, D], currency: str, label: str = ""):
        self.name, self.currency, self.label = name, currency, label
        self.nodes = {int(t): dec(z) for t, z in sorted(nodes.items(), key=lambda kv: int(kv[0]))}
        self.tenors = list(self.nodes)
        self._df: dict = {}

    def spot(self, t) -> D:
        t = dec(t)
        ts = self.tenors
        if t <= ts[0]:
            return self.nodes[ts[0]]
        if t >= ts[-1]:
            return self.nodes[ts[-1]]
        with localcontext(CTX):
            for a, b in zip(ts, ts[1:]):
                if a <= t <= b:
                    w = (t - a) / D(b - a)
                    return self.nodes[a] + w * (self.nodes[b] - self.nodes[a])
        raise CurveError("interpolation failed")

    def df(self, t) -> D:
        key = str(t)
        if key in self._df:
            return self._df[key]
        t = dec(t)
        with localcontext(CTX):
            if t == 0:
                v = ONE
            elif t == t.to_integral_value():
                v = ONE / (ONE + self.spot(t)) ** int(t)
            else:
                v = (-(t * (ONE + self.spot(t)).ln())).exp()
        self._df[key] = v
        return v

    def forward(self, k: int) -> D:
        """One-year forward rate over (k - 1, k]."""
        with localcontext(CTX):
            return self.df(k - 1) / self.df(k) - ONE

    def shifted(self, fn, name: str | None = None) -> "Curve":
        with localcontext(CTX):
            return Curve(name or self.name + "*", {t: z + dec(fn(t)) for t, z in self.nodes.items()}, self.currency, self.label)

    def plus(self, other: "Curve", name: str | None = None) -> "Curve":
        if other.currency != self.currency:
            raise CurrencyMismatchError(f"{self.name} ({self.currency}) + {other.name} ({other.currency})")
        if other.tenors != self.tenors:
            raise CurveError("spread curve must share node tenors")
        with localcontext(CTX):
            return Curve(name or f"{self.name}+{other.name}", {t: self.nodes[t] + other.nodes[t] for t in self.tenors}, self.currency, self.label)


def flat_curve(rate, currency: str = "GBP", tenors=(1, 50)) -> Curve:
    r = dec(rate)
    return Curve(f"FLAT{r}", {t: r for t in tenors}, currency, "flat teaching rate")


class RealCurve:
    """Exact Fisher real curve: (1 + n(t)) = (1 + r(t)) (1 + b(t)); DF_real(t) = DF_n(t) (1 + b(t)) ** t."""

    def __init__(self, nominal: Curve, breakeven: Curve):
        if nominal.currency != breakeven.currency:
            raise CurrencyMismatchError("real curve needs nominal and breakeven in one currency")
        self.nominal, self.breakeven, self.currency = nominal, breakeven, nominal.currency
        self.name = f"REAL({nominal.name}/{breakeven.name})"

    def spot(self, t) -> D:
        with localcontext(CTX):
            return (ONE + self.nominal.spot(t)) / (ONE + self.breakeven.spot(t)) - ONE

    def df(self, t) -> D:
        t = dec(t)
        with localcontext(CTX):
            if t == 0:
                return ONE
            return ONE / (ONE + self.spot(t)) ** int(t) if t == t.to_integral_value() else (-(t * (ONE + self.spot(t)).ln())).exp()


class Inflation:
    """Index forwards from a breakeven spot curve, optionally converted from RPI to CPI by a wedge."""

    def __init__(self, breakeven: Curve, wedge: dict | None = None, name: str = ""):
        self.breakeven, self.currency = breakeven, breakeven.currency
        self.wedge = wedge
        self.name = name or breakeven.name
        self._f: dict[int, D] = {}

    def index_level(self, k: int) -> D:
        with localcontext(CTX):
            return (ONE + self.breakeven.spot(k)) ** k if k > 0 else ONE

    def raw_forward(self, k: int) -> D:
        with localcontext(CTX):
            return self.index_level(k) / self.index_level(k - 1) - ONE

    def wedge_for(self, k: int) -> D:
        if self.wedge is None:
            return ZERO
        return dec(self.wedge["pre_2030"]) if k <= self.wedge["last_pre_reform_forward_year"] else dec(self.wedge["post_2030"])

    def forward(self, k: int) -> D:
        if k not in self._f:
            with localcontext(CTX):
                self._f[k] = (ONE + self.raw_forward(k)) / (ONE + self.wedge_for(k)) - ONE
        return self._f[k]

    def shifted(self, fn) -> "Inflation":
        return Inflation(self.breakeven.shifted(fn), self.wedge, self.name + "*")


class FlatInflation:
    def __init__(self, rate, currency: str = "GBP"):
        self.rate, self.currency, self.name = dec(rate), currency, f"FLAT{rate}"

    def forward(self, k: int) -> D:
        return self.rate

    def shifted(self, fn) -> "FlatInflation":
        return FlatInflation(self.rate + dec(fn(1)), self.currency)


class NoInflation(FlatInflation):
    def __init__(self, currency: str = "GBP"):
        super().__init__(0, currency)
        self.name = "NONE"


def effective(f: D, cap, floor) -> D:
    """LPI hard capping on a deterministic forward: min(max(f, floor), cap); cap None = uncapped."""
    v = f if floor is None else max(f, dec(floor))
    return v if cap is None else min(v, dec(cap))


def curves(fx: dict) -> dict:
    c = {k: Curve(k, {int(t): dec(z) for t, z in v["spot"].items()}, v["currency"], v["label"]) for k, v in fx["curves"].items()}
    return c


def nominal_basis(fx: dict, name: str | None = None, shift=None) -> Curve:
    name = name or fx["headline_basis"]
    b = fx["bases"][name]
    cs = curves(fx)
    g = cs[b["curve"][0]]
    if shift is not None:
        g = g.shifted(shift)
    for extra in b["curve"][1:]:
        g = g.plus(cs[extra])
    if "margin" in b:
        m = dec(b["margin"])
        g = g.shifted(lambda t: m)
    g.name = name
    return g


def cpi(fx: dict, shift=None) -> Inflation:
    be = curves(fx)["GBP_RPI_BREAKEVEN"]
    if shift is not None:
        be = be.shifted(shift)
    return Inflation(be, fx["wedge"], "GBP_CPI")


def rpi(fx: dict) -> Inflation:
    return Inflation(curves(fx)["GBP_RPI_BREAKEVEN"], None, "GBP_RPI")


# ------------------------------------------------------------------ the grid (work product)
GRID_TENORS = (1, 2, 3, 5, 7, 10, 15, 20, 25, 30, 40, 50, 60, 70, 80)


def grid(fx: dict) -> list[dict]:
    gilt, aa, inf, r = nominal_basis(fx, "GILT"), nominal_basis(fx, "ACCOUNTING_AA"), cpi(fx), rpi(fx)
    real = RealCurve(gilt, curves(fx)["GBP_RPI_BREAKEVEN"])
    rows = []
    for t in GRID_TENORS:
        c = inf.forward(t)
        rows.append({"t": t, "gilt_spot": gilt.spot(t), "gilt_df": gilt.df(t), "gilt_fwd": gilt.forward(t),
                     "aa_spot": aa.spot(t), "aa_df": aa.df(t), "aa_fwd": aa.forward(t),
                     "rpi_breakeven": r.breakeven.spot(t), "real_gilt_spot": real.spot(t), "real_gilt_df": real.df(t),
                     "rpi_fwd": r.forward(t), "wedge": inf.wedge_for(t), "cpi_fwd": c,
                     "lpi5": effective(c, D("0.05"), ZERO), "lpi25": effective(c, D("0.025"), ZERO)})
    return rows


def grid_digest(rows: list[dict]) -> str:
    txt = "\n".join("|".join(f"{k}={v:.12f}" if isinstance(v, D) else f"{k}={v}" for k, v in r.items()) for r in rows)
    return hashlib.sha256(txt.encode()).hexdigest()[:16]


# ------------------------------------------------------------------ 2. cash flows
def _cum_index(inflation, cap, floor, horizon: int) -> list[D]:
    """P[y] = product over j = 2..y of (1 + effective(forward(j - 1))); P[0] = P[1] = 1."""
    out = [ONE, ONE]
    with localcontext(CTX):
        for j in range(2, horizon + 1):
            out.append(out[-1] * (ONE + effective(inflation.forward(j - 1), cap, floor)))
    return out


def cash_flows(fx: dict, inflation=None, members: list[dict] | None = None, weights: str = "DASHBOARD",
               caps_override: dict | None = None) -> dict:
    """Expected nominal cash flows by plan year: total, by cohort and by indexation class."""
    inflation = cpi(fx) if inflation is None else inflation
    ms = members if members is not None else fx["plan_a"]
    caps = copy.deepcopy(fx["caps"])
    if caps_override:
        for s, v in caps_override.items():
            caps[s].update(v)
    horizon = max(int(y) for m in ms for y in m["weights"][weights])
    first = dec(fx["first_increase_rate"])
    cache = {}
    tot = {y: ZERO for y in range(1, horizon + 1)}
    by_c = {k: dict(tot) for k in COHORTS}
    by_s = {k: dict(tot) for k in ("FIXED", "LPI5", "LPI25")}
    with localcontext(CTX):
        for m in sorted(ms, key=lambda z: z["member_token"]):
            f0 = m["first_plan_year"]
            for s, v in m["segments"].items():
                cap, floor = caps[s]["cap"], caps[s]["floor"]
                key = (cap, floor)
                if key not in cache:
                    cache[key] = _cum_index(inflation, cap, floor, horizon)
                P = cache[key]
                seg = dec(v)
                adj = ONE
                if m["status"] == "RETIRED":
                    adj = ONE + effective(first, cap, floor) * D(m["first_increase_months"]) / D(12)
                for ys, w in m["weights"][weights].items():
                    y = int(ys)
                    amt = seg * adj * (P[y] / P[f0]) * dec(w)
                    tot[y] += amt
                    by_c[m["status"]][y] += amt
                    by_s[SEG_CLASS[s]][y] += amt
    return {"total": tot, "by_cohort": by_c, "by_class": by_s, "horizon": horizon, "currency": "GBP", "inflation": inflation.name}


# ------------------------------------------------------------------ 3. valuation
def pv(cf: dict, curve, timing: str = "ANNUITY_DUE", currency: str | None = None) -> D:
    cur = currency or cf.get("currency", "GBP") if isinstance(cf, dict) and "total" in cf else currency
    flows = cf["total"] if isinstance(cf, dict) and "total" in cf else cf
    if cur is not None and getattr(curve, "currency", cur) != cur:
        raise CurrencyMismatchError(f"{cur} cash flows cannot be discounted on {curve.name} ({curve.currency})")
    with localcontext(CTX):
        if timing == "ANNUITY_DUE":
            return sum((a * curve.df(y - 1) for y, a in flows.items()), ZERO)
        if timing == "MONTHLY":
            tw = D(1) / D(12)
            return sum((a * tw * sum((curve.df(D(y - 1) + D(mm) / D(12)) for mm in range(12)), ZERO) for y, a in flows.items()), ZERO)
    raise CurveError(f"unknown timing {timing}")


def macaulay_duration(cf: dict, curve) -> D:
    flows = cf["total"]
    with localcontext(CTX):
        p = pv(cf, curve)
        return sum((D(y - 1) * a * curve.df(y - 1) for y, a in flows.items()), ZERO) / p


def flat_pv(flows: dict, r: D) -> D:
    with localcontext(CTX):
        v = ONE / (ONE + r)
        return sum((a * v ** (y - 1) for y, a in flows.items()), ZERO)


def sedr(cf: dict, target: D) -> D:
    """Cash-flow-weighted single equivalent discount rate: the flat rate that reproduces target (Newton)."""
    flows = cf["total"] if "total" in cf else cf
    r = D("0.05")
    with localcontext(CTX):
        for _ in range(100):
            v = ONE / (ONE + r)
            f = sum((a * v ** (y - 1) for y, a in flows.items()), ZERO) - target
            g = sum((-(y - 1) * a * v ** y for y, a in flows.items()), ZERO)
            step = f / g
            r -= step
            if abs(step) < D("1e-45"):
                return r
    raise CurveError("SEDR did not converge")


# ------------------------------------------------------------------ shift definitions
def parallel(s):
    return lambda t: s


def short_end(s):
    return lambda t: s if t <= 10 else 0


def long_end(s):
    return lambda t: s if t >= 20 else 0


def belly(s):
    return lambda t: s if 10 < t < 20 else 0


def key_rate(node, s):
    return lambda t: s if t == node else 0


def steepener(s):
    return lambda t: -s if t <= 10 else (s if t >= 20 else 0)


SCENARIOS = {"parallel": parallel, "short_end": short_end, "belly": belly, "long_end": long_end, "steepener": steepener}


class Valuer:
    """Values one set of members on one basis, with nominal and inflation shifts applied to the gilt and breakeven nodes."""

    def __init__(self, fx: dict, basis: str | None = None, members=None, weights: str = "DASHBOARD"):
        self.fx, self.basis, self.members, self.weights = fx, basis or fx["headline_basis"], members, weights
        self.cf0 = cash_flows(fx, cpi(fx), members, weights)
        self.curve0 = nominal_basis(fx, self.basis)
        self.pv0 = pv(self.cf0, self.curve0)

    def value(self, nominal_shift=None, inflation_shift=None, timing="ANNUITY_DUE") -> D:
        cf = self.cf0 if inflation_shift is None else cash_flows(self.fx, cpi(self.fx, inflation_shift), self.members, self.weights)
        c = self.curve0 if nominal_shift is None else nominal_basis(self.fx, self.basis, nominal_shift)
        return pv(cf, c, timing)

    def pv01(self) -> D:
        with localcontext(CTX):
            return (self.value(parallel(-BP)) - self.value(parallel(BP))) / 2

    def ie01(self) -> D:
        with localcontext(CTX):
            return (self.value(inflation_shift=parallel(BP)) - self.value(inflation_shift=parallel(-BP))) / 2

    def key_rate_pv01(self) -> dict[int, D]:
        with localcontext(CTX):
            return {n: (self.value(key_rate(n, -BP)) - self.value(key_rate(n, BP))) / 2 for n in self.fx["tenors"]}

    def key_rate_ie01(self) -> dict[int, D]:
        with localcontext(CTX):
            return {n: (self.value(inflation_shift=key_rate(n, BP)) - self.value(inflation_shift=key_rate(n, -BP))) / 2 for n in self.fx["tenors"]}

    def convexity(self, step_bp: int = 1) -> D:
        h = BP * step_bp
        with localcontext(CTX):
            return (self.value(parallel(h)) + self.value(parallel(-h)) - 2 * self.pv0) / (self.pv0 * h * h)

    def effective_duration(self) -> D:
        with localcontext(CTX):
            return self.pv01() / (self.pv0 * BP)


def bucket_shares(kr: dict[int, D]) -> dict:
    with localcontext(CTX):
        tot = sum(kr.values(), ZERO)
        s = sum((v for n, v in kr.items() if n <= 10), ZERO)
        b = sum((v for n, v in kr.items() if 10 < n < 20), ZERO)
        l = sum((v for n, v in kr.items() if n >= 20), ZERO)
        return {"short": s, "belly": b, "long": l, "total": tot, "short_pct": s / tot * 100, "belly_pct": b / tot * 100, "long_pct": l / tot * 100}


# ------------------------------------------------------------------ headline figures
def headline(fx: dict) -> dict:
    v = Valuer(fx)
    kr, ie = v.key_rate_pv01(), v.key_rate_ie01()
    p01, i01 = v.pv01(), v.ie01()
    with localcontext(CTX):
        res = {"basis": v.basis, "pv": v.pv0, "pv_by_cohort": {k: pv(v.cf0["by_cohort"][k], v.curve0, currency="GBP") for k in COHORTS},
               "pv_by_class": {k: pv(v.cf0["by_class"][k], v.curve0, currency="GBP") for k in v.cf0["by_class"]},
               "undiscounted": sum(v.cf0["total"].values(), ZERO), "horizon": v.cf0["horizon"],
               "sedr": sedr(v.cf0, v.pv0), "macaulay": macaulay_duration(v.cf0, v.curve0),
               "pv01": p01, "ie01": i01, "effective_duration": p01 / (v.pv0 * BP), "inflation_duration": i01 / (v.pv0 * BP),
               "convexity_1bp": v.convexity(1), "convexity_100bp": v.convexity(100),
               "kr_pv01": kr, "kr_ie01": ie, "kr_sum": sum(kr.values(), ZERO), "ie_sum": sum(ie.values(), ZERO),
               "kr_shares": bucket_shares(kr), "ie_shares": bucket_shares(ie)}
        res["kr_residual"] = res["kr_sum"] - p01
        res["ie_residual"] = res["ie_sum"] - i01
        res["sedr_by_cohort"] = {k: sedr(v.cf0["by_cohort"][k], res["pv_by_cohort"][k]) for k in COHORTS}
    return res


def parallel_table(fx: dict, v: "Valuer | None" = None) -> list[dict]:
    v = v or Valuer(fx)
    p01, conv = v.pv01(), v.convexity(1)
    dur = p01 / (v.pv0 * BP)
    rows = []
    with localcontext(CTX):
        for s in fx["parallel_shifts_bp"]:
            h = BP * s
            full = v.value(parallel(h)) - v.pv0
            lin = -dur * v.pv0 * h
            quad = lin + v.pv0 * conv * h * h / 2
            rows.append({"bp": s, "pv": v.pv0 + full, "change": full, "pct": full / v.pv0 * 100,
                         "duration_only": lin, "duration_only_error": lin - full, "with_convexity": quad, "with_convexity_error": quad - full})
    return rows


def bases_table(fx: dict) -> list[dict]:
    rows = []
    cf = cash_flows(fx)
    for name in ("GILT", "GILTS_PLUS_50", "ACCOUNTING_AA"):
        c = nominal_basis(fx, name)
        p = pv(cf, c)
        rows.append({"basis": name, "label": fx["bases"][name]["label"], "pv": p, "sedr": sedr(cf, p), "duration": macaulay_duration(cf, c)})
    ref = fx["consumes"]["reference"]
    flat = flat_curve(ref["rate_flat"])
    cf_flat = cash_flows(fx, FlatInflation(ref["cpi_flat"]))
    rows.append({"basis": "FLAT_5_CPI_3", "label": "Chapter 8 teaching placeholder", "pv": pv(cf_flat, flat), "sedr": dec(ref["rate_flat"]),
                 "duration": macaulay_duration(cf_flat, flat)})
    return rows


def flat_reconciliation(fx: dict) -> dict:
    """With a flat 5% curve and flat 3% CPI the curve machinery must reproduce Chapter 8 exactly."""
    ref = fx["consumes"]["reference"]
    flat = flat_curve(ref["rate_flat"])
    out = {}
    for w, key in (("DASHBOARD", "plan_a_pv_flat_5pc"), ("SB1", "plan_a_pv_flat_5pc_sb1")):
        p = pv(cash_flows(fx, FlatInflation(ref["cpi_flat"]), weights=w), flat)
        diff = p - dec(ref[key])
        if abs(diff) > D("1e-30"):
            raise ReconciliationError(f"flat-curve PV {p} does not reproduce CH8 {ref[key]}")
        out[w] = {"pv": p, "ch08": dec(ref[key]), "diff": diff}
    pm = pv(cash_flows(fx, FlatInflation(ref["cpi_flat"]), members=fx["mldb"]), flat)
    if abs(pm - dec(ref["mldb_pv_flat_5pc"])) > D("1e-30"):
        raise ReconciliationError("MLDB flat PV does not reproduce CH8")
    out["MLDB"] = {"pv": pm, "ch08": dec(ref["mldb_pv_flat_5pc"])}
    return out


def fisher_identity(fx: dict, horizon: int = 80) -> dict:
    """An uncapped RPI-linked unit stream: projected on RPI forwards and discounted on gilts equals unprojected on the real curve."""
    g, be = nominal_basis(fx, "GILT"), curves(fx)["GBP_RPI_BREAKEVEN"]
    real, r = RealCurve(g, be), rpi(fx)
    with localcontext(CTX):
        idx, nom, rl = ONE, ZERO, ZERO
        worst = ZERO
        for t in range(0, horizon + 1):
            if t > 0:
                idx = idx * (ONE + r.forward(t))
            a = idx * g.df(t)
            b_ = real.df(t)
            worst = max(worst, abs(a - b_))
            nom += a
            rl += b_
        additive = ZERO
        for t in range(0, horizon + 1):
            additive += ONE / (ONE + g.spot(t) - be.spot(t)) ** t if t else ONE
    return {"pv_nominal_projected": nom, "pv_real_unprojected": rl, "max_df_gap": worst, "pv_additive_real": additive,
            "additive_error_pct": (additive / rl - 1) * 100}


def timing_refinement(fx: dict) -> dict:
    v = Valuer(fx)
    m = v.value(timing="MONTHLY")
    with localcontext(CTX):
        return {"annuity_due": v.pv0, "monthly": m, "change": m - v.pv0, "pct": (m / v.pv0 - 1) * 100}


def inflation_scenarios(fx: dict) -> dict:
    """Shock nominal and inflation together and separately, and show what the caps do."""
    v = Valuer(fx)
    with localcontext(CTX):
        out = {"nominal_up_1bp": v.value(parallel(BP)) - v.pv0, "inflation_up_1bp": v.value(inflation_shift=parallel(BP)) - v.pv0,
               "both_up_1bp": v.value(parallel(BP), parallel(BP)) - v.pv0}
        unc = {s: {"cap": None} for s in ("S2", "S3", "S4")}
        cf_u = cash_flows(fx, cpi(fx), caps_override=unc)
        pu = pv(cf_u, v.curve0)
        rows = []
        for s in (-100, -50, 50, 100):
            h = BP * s
            capped = v.value(inflation_shift=parallel(h)) - v.pv0
            uncapped = pv(cash_flows(fx, cpi(fx, parallel(h)), caps_override=unc), v.curve0) - pu
            rows.append({"bp": s, "capped": capped, "capped_pct": capped / v.pv0 * 100, "uncapped": uncapped, "uncapped_pct": uncapped / pu * 100})
        out["cap_rows"] = rows
        out["pv_uncapped"] = pu
        by_class = {}
        for k in v.cf0["by_class"]:
            up = pv(cash_flows(fx, cpi(fx, parallel(BP)))["by_class"][k], v.curve0, currency="GBP")
            dn = pv(cash_flows(fx, cpi(fx, parallel(-BP)))["by_class"][k], v.curve0, currency="GBP")
            by_class[k] = (up - dn) / 2
        out["ie01_by_class"] = by_class
        inf = cpi(fx)
        out["binding_lpi25_years"] = [k for k in range(1, 84) if inf.forward(k) > D("0.025")]
        out["binding_lpi5_years"] = [k for k in range(1, 84) if inf.forward(k) > D("0.05")]
    return out


def longevity_on_curve(fx: dict) -> dict:
    """Chapter 8's SB1 longevity shock measured on the curve rather than at a flat 5%."""
    out = {}
    for name in ("ACCOUNTING_AA", "GILT"):
        c = nominal_basis(fx, name)
        b, s = pv(cash_flows(fx), c), pv(cash_flows(fx, weights="SB1"), c)
        out[name] = {"pv": b, "pv_sb1": s, "pct": (s / b - 1) * 100}
    ref = fx["consumes"]["reference"]
    out["FLAT_5"] = {"pv": dec(ref["plan_a_pv_flat_5pc"]), "pv_sb1": dec(ref["plan_a_pv_flat_5pc_sb1"]),
                     "pct": (dec(ref["plan_a_pv_flat_5pc_sb1"]) / dec(ref["plan_a_pv_flat_5pc"]) - 1) * 100}
    return out


# ------------------------------------------------------------------ 5. acceptance challenge
def node_average_change(fn, tenors) -> D:
    with localcontext(CTX):
        return sum((dec(fn(t)) for t in tenors), ZERO) / D(len(tenors))


def acceptance_challenge(fx: dict, members=None, label: str = "PLAN_A") -> dict:
    v = Valuer(fx, members=members)
    s = BP * fx["regional_shift_bp"]
    kr = v.key_rate_pv01()
    p01 = v.pv01()
    dur = p01 / (v.pv0 * BP)
    sed0 = sedr(v.cf0, v.pv0)
    rows = {}
    with localcontext(CTX):
        for name, f in SCENARIOS.items():
            for sign in (1, -1):
                fn = f(sign * s)
                p = v.value(fn)
                sd = sedr(v.cf0, p)
                avg = node_average_change(fn, fx["tenors"])
                rows[f"{name}{'+' if sign > 0 else '-'}"] = {
                    "change": p - v.pv0, "pct": (p - v.pv0) / v.pv0 * 100, "sedr_change_bp": bps(sd - sed0),
                    "node_average_bp": bps(avg), "flat_shock_estimate": flat_pv(v.cf0["total"], sed0 + avg) - v.pv0}
        sum_regions = rows["short_end+"]["change"] + rows["belly+"]["change"] + rows["long_end+"]["change"]
        # PV01-matched 10-year zero-coupon gilt hedge
        g0 = nominal_basis(fx, "GILT")
        T = fx["hedge"]["tenor"]
        unit01 = (nominal_basis(fx, "GILT", parallel(-BP)).df(T) - nominal_basis(fx, "GILT", parallel(BP)).df(T)) / 2
        notional = p01 / unit01
        h0 = notional * g0.df(T)
        hedge = {}
        for name in ("parallel+", "parallel-", "short_end+", "short_end-", "long_end+", "long_end-", "steepener+", "steepener-"):
            base, sign = name[:-1], (1 if name.endswith("+") else -1)
            fn = SCENARIOS[base](sign * s)
            dA = notional * nominal_basis(fx, "GILT", fn).df(T) - h0
            dL = rows[name]["change"]
            hedge[name] = {"asset": dA, "liability": dL, "surplus": dA - dL}
        out = {"label": label, "pv": v.pv0, "pv01": p01, "duration": dur, "sedr": sed0, "kr_shares": bucket_shares(kr), "rows": rows,
               "sum_of_regions": sum_regions, "parallel": rows["parallel+"]["change"],
               "regions_interaction": rows["parallel+"]["change"] - sum_regions,
               "long_to_short_ratio": rows["long_end+"]["change"] / rows["short_end+"]["change"],
               "hedge": {"tenor": T, "notional": notional, "value": h0, "unit_pv01": unit01, "scenarios": hedge}}
    return out


# ------------------------------------------------------------------ 6. planted bugs
def bug_real_flows_on_nominal_curve(fx: dict) -> dict:
    """Planted bug (a): cash flows left in today's money (no inflation projected) but discounted on the nominal curve."""
    c = nominal_basis(fx)
    good = pv(cash_flows(fx), c)
    bad = pv(cash_flows(fx, NoInflation()), c)
    with localcontext(CTX):
        return {"pv": bad, "correct": good, "error": bad - good, "error_pct": (bad / good - 1) * 100}


def diag_double_counted_inflation(fx: dict) -> dict:
    """Mirror of bug (a): projected nominal cash flows discounted on the real curve (inflation counted twice)."""
    c = nominal_basis(fx)
    real = RealCurve(c, curves(fx)["GBP_RPI_BREAKEVEN"])
    good = pv(cash_flows(fx), c)
    bad = pv(cash_flows(fx), real)
    with localcontext(CTX):
        return {"pv": bad, "correct": good, "error": bad - good, "error_pct": (bad / good - 1) * 100}


def bug_unweighted_average_rate(fx: dict) -> dict:
    """Planted bug (b): the simple average of the node spot rates used as the single discount rate."""
    c = nominal_basis(fx)
    cf = cash_flows(fx)
    good = pv(cf, c)
    with localcontext(CTX):
        avg = sum(c.nodes.values(), ZERO) / D(len(c.nodes))
        bad = flat_pv(cf["total"], avg)
        return {"average_rate": avg, "sedr": sedr(cf, good), "pv": bad, "correct": good, "error": bad - good, "error_pct": (bad / good - 1) * 100}


def bug_duration_only(fx: dict) -> dict:
    """Planted bug (c): large shifts estimated with duration alone (convexity dropped)."""
    rows = parallel_table(fx)
    return {"rows": rows, "worst": max(rows, key=lambda r: abs(r["duration_only_error"]))}


# ------------------------------------------------------------------ 7. institutions
def mercia_mldb(fx: dict) -> dict:
    if any(m["status"] == "ACTIVE" for m in fx["mldb"]):
        raise CurveError("MLDB is closed to accrual and must have no active members")
    ac = acceptance_challenge(fx, members=fx["mldb"], label="MLDB")
    v = Valuer(fx, members=fx["mldb"])
    return {"pv": v.pv0, "pv01": v.pv01(), "ie01": v.ie01(), "duration": v.effective_duration(), "acceptance": ac}


def _unit_annuity(spec: dict, curve, inflation) -> dict:
    s = {int(t): dec(p) for t, p in spec["survival"].items()}
    t0 = min(s)
    cap, amt = dec(spec["cap"]), dec(spec["pension"])
    flows, idx = {}, ONE
    with localcontext(CTX):
        for t in sorted(s):
            if t > t0:
                idx = idx * (ONE + effective(inflation.forward(t), cap, ZERO))
            flows[t + 1] = amt * idx * s[t]
    return {"total": flows, "currency": spec["currency"]}


def aurelia(fx: dict) -> dict:
    cs = curves(fx)
    out = {}
    for plan in ("AUK", "ACE"):
        sp = fx["aurelia"][plan]
        if plan == "AUK":
            curve, infl = nominal_basis(fx, "ACCOUNTING_AA"), cpi(fx)
        else:
            curve, infl = cs["EUR_AA"], Inflation(cs["EUR_HICP_BREAKEVEN"], None, "EUR_HICP")
        cf = _unit_annuity(sp, curve, infl)
        p = pv(cf, curve)
        up = pv(cf, curve.shifted(parallel(BP)))
        dn = pv(cf, curve.shifted(parallel(-BP)))
        kr = {n: (pv(cf, curve.shifted(key_rate(n, -BP))) - pv(cf, curve.shifted(key_rate(n, BP)))) / 2 for n in fx["tenors"]}
        with localcontext(CTX):
            out[plan] = {"currency": sp["currency"], "curve": curve.name, "pv": p, "pv01": (dn - up) / 2,
                         "duration": (dn - up) / 2 / (p * BP), "sedr": sedr(cf, p), "kr_shares": bucket_shares(kr),
                         "spot_30": curve.spot(30)}
    return {"plans": out, "rule": fx["aurelia"]["rule"]}


def aurelia_group_on_one_curve(fx: dict) -> None:
    sp = fx["aurelia"]["ACE"]
    cf = _unit_annuity(sp, curves(fx)["EUR_AA"], Inflation(curves(fx)["EUR_HICP_BREAKEVEN"]))
    pv(cf, nominal_basis(fx, "ACCOUNTING_AA"))  # raises CurrencyMismatchError


def northbridge(fx: dict, measure: str = "liability_pv01") -> dict:
    nb = fx["northbridge"]
    if measure != "member_annuity_illustration":
        raise InapplicableMeasureError("INAPPLICABLE_DC_PLAN: a DC plan has no liability to discount; interest-rate risk at retirement sits with the member")
    s = {int(t): dec(p) for t, p in nb["survival"].items()}
    flows = {t + 1: s[t] for t in s}
    out = {}
    for lab, sh in (("gilt", None), ("gilt_minus_100", parallel(-BP * 100)), ("gilt_plus_100", parallel(BP * 100))):
        out[lab] = pv({"total": flows, "currency": "GBP"}, nominal_basis(fx, "GILT", sh))
    with localcontext(CTX):
        out["minus_100_pct"] = (out["gilt_minus_100"] / out["gilt"] - 1) * 100
        out["plus_100_pct"] = (out["gilt_plus_100"] / out["gilt"] - 1) * 100
    out["note"] = nb["note"]
    return out


# ------------------------------------------------------------------ extrapolation sensitivity
class _TailShifted(Curve):
    def __init__(self, base: Curve, s: D, beyond: int):
        super().__init__(base.name + "~tail", base.nodes, base.currency, base.label)
        self._s, self._beyond = s, beyond

    def spot(self, t) -> D:
        z = super().spot(t)
        with localcontext(CTX):
            return z + self._s if dec(t) > self._beyond else z


def tail_sensitivity(fx: dict, s_bp: int = 50, basis: str | None = None) -> dict:
    """Moves only the spot rates used for payments beyond the last node (the extrapolated tail)."""
    c = nominal_basis(fx, basis)
    cf = cash_flows(fx)
    base = pv(cf, c)
    last = c.tenors[-1]
    with localcontext(CTX):
        up = pv(cf, _TailShifted(c, BP * s_bp, last)) - base
        dn = pv(cf, _TailShifted(c, -BP * s_bp, last)) - base
        tail = {y: a for y, a in cf["total"].items() if y - 1 > last}
        return {"basis": c.name, "last_node": last, "up": up, "down": dn, "tail_pv": pv(tail, c),
                "tail_undiscounted": sum(tail.values(), ZERO), "pv": base}


def wedge_sensitivity(fx: dict, cases=(("post", "0"), ("post", "1/200"), ("pre", "1/200"), ("pre", "3/200"))) -> list[dict]:
    """Re-values Plan A with the pre- or post-2030 RPI-CPI wedge replaced, all else fixed."""
    c = nominal_basis(fx)
    base = pv(cash_flows(fx), c)
    rows = []
    for which, val in cases:
        w = dict(fx["wedge"])
        w["pre_2030" if which == "pre" else "post_2030"] = val
        inf = Inflation(curves(fx)["GBP_RPI_BREAKEVEN"], w, "GBP_CPI~")
        p = pv(cash_flows(fx, inf), c)
        with localcontext(CTX):
            rows.append({"which": which, "wedge": dec(val), "pv": p, "change": p - base, "pct": (p / base - 1) * 100})
    return rows


def uncapped_ie01_by_class(fx: dict) -> dict:
    c = nominal_basis(fx)
    unc = {s: {"cap": None} for s in ("S2", "S3", "S4")}
    up = cash_flows(fx, cpi(fx, parallel(BP)), caps_override=unc)["by_class"]
    dn = cash_flows(fx, cpi(fx, parallel(-BP)), caps_override=unc)["by_class"]
    with localcontext(CTX):
        return {k: (pv(up[k], c, currency="GBP") - pv(dn[k], c, currency="GBP")) / 2 for k in up}


def pv01_at_shift(fx: dict, shifts_bp=(-100, 0, 100), basis: str | None = None) -> dict:
    """PV01 re-measured after a parallel shift: how the hedge requirement drifts as rates move (convexity)."""
    v = Valuer(fx, basis)
    out = {}
    with localcontext(CTX):
        for s in shifts_bp:
            h = BP * s
            out[s] = (v.value(parallel(h - BP)) - v.value(parallel(h + BP))) / 2
    return out


def key_rate_matched_hedge(fx: dict, members=None) -> dict:
    """A zero-coupon gilt at each node, sized so that its key-rate PV01 matches the liability's bucket."""
    v = Valuer(fx, members=members)
    kr = v.key_rate_pv01()
    g0 = nominal_basis(fx, "GILT")
    notional, unit = {}, {}
    with localcontext(CTX):
        for n in fx["tenors"]:
            u = (nominal_basis(fx, "GILT", key_rate(n, -BP)).df(n) - nominal_basis(fx, "GILT", key_rate(n, BP)).df(n)) / 2
            unit[n], notional[n] = u, kr[n] / u
        value = sum((notional[n] * g0.df(n) for n in notional), ZERO)
        s = BP * fx["regional_shift_bp"]
        out = {}
        for name in ("parallel+", "parallel-", "short_end+", "long_end+", "long_end-", "steepener+", "steepener-"):
            base, sign = name[:-1], (1 if name.endswith("+") else -1)
            fn = SCENARIOS[base](sign * s)
            g = nominal_basis(fx, "GILT", fn)
            dA = sum((notional[n] * (g.df(n) - g0.df(n)) for n in notional), ZERO)
            dL = v.value(fn) - v.pv0
            out[name] = {"asset": dA, "liability": dL, "surplus": dA - dL}
    return {"notional": notional, "value": value, "scenarios": out}


# ------------------------------------------------------------------ CLI
def summary(fx: dict) -> dict:
    h = headline(fx)
    return {"fixture": fx["fixture_id"], "basis": h["basis"], "pv": money(h["pv"]), "sedr_pct": f"{h['sedr'] * 100:.4f}",
            "pv01": money(h["pv01"]), "ie01": money(h["ie01"]), "effective_duration": f"{h['effective_duration']:.2f}",
            "convexity": f"{h['convexity_1bp']:.1f}", "grid_digest": grid_digest(grid(fx)), "label": fx["curve_label"]}


def main(argv=None) -> int:
    print(json.dumps(summary(load_fixture()), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
