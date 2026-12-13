#!/usr/bin/env python3
"""Chapter 14 lab: hedge effectiveness (fixture CH14-1.0.0, consuming CH9, CH10, CH11 and CH13).

The work product is a duration comparison: the interest-rate and inflation sensitivity of Plan A's assets set
against the same sensitivity of its obligation, on both measurement bases, by key-rate bucket and under shocks.

  1. sensitivities   PV01, key-rate PV01, IE01, CS01 (AA spread), SW01 (swap spread), dollar convexity, for every
                     instrument, sleeve and the obligation (Chapter 10 valuation, Chapter 9 curves).
  2. hedge ratios    total-liability basis (asset PV01 / liability PV01) and funded basis (divided by the funding
                     ratio); inflation hedge ratio; bucket ratios (short 1-10y, mid 15y, long 20-50y).
  3. curve shape     CurveShapeMismatchWarning / structured flag whenever a headline ratio hides a material bucket gap.
  4. shocks          full revaluation under parallel, steepener, flattener, long-end, credit-spread, swap-spread and
                     inflation shocks; first-order attribution into level, shape and convexity; dollar offset.
  5. collateral      LDI fund NAV, yield-rise headroom (linear and full revaluation), recapitalisation call against
                     the buffer policy, and the trustees' liquidity waterfall revalued in the same shock.
  6. acceptance      a partial hedge that leaves curve-shape exposure: five candidate hedges, each 80% on the headline.
  7. planted bugs    (a) funded-basis ratio reported as total, (b) gilt PV01 treated as a hedge of AA-spread moves,
                     (c) headline-only approval without bucket dispersion.
  8. institutions    Mercia Legacy DB Plan, Aurelia (GBP and EUR with currency isolation), Northbridge (DC: refused).

All instruments, spreads, leverage, buffers and shocks are SYNTHETIC.
"""
from __future__ import annotations

import hashlib
import json
import sys
import warnings
from dataclasses import dataclass
from decimal import Decimal as D, localcontext, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURE = HERE / "fixture_ch14.json"
if str(ROOT / "code") not in sys.path:
    sys.path.insert(0, str(ROOT / "code"))

from ch09_curves import curve_grid as cg  # noqa: E402
from ch10_measurement_bases import basis_crosswalk as bc  # noqa: E402

CTX = cg.CTX
BP = cg.BP
ZERO, ONE = D(0), D(1)
BUCKETS = ("short", "mid", "long")
BASES = ("ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS")
RATE_KINDS = ("NOMINAL_GILT", "INDEX_LINKED_GILT", "CORPORATE", "RECEIVER_SWAP")


class HedgeError(Exception):
    pass


class CurrencyMismatchError(HedgeError):
    pass


class InapplicableHedgeError(HedgeError):
    pass


class FixtureTieError(HedgeError):
    pass


class CurveShapeMismatchWarning(UserWarning):
    """Raised as a warning (emit=True) when a headline hedge ratio masks a material bucket-level gap."""


def dec(x) -> D:
    if isinstance(x, float):
        raise TypeError("floats are refused")
    if isinstance(x, str) and "/" in x:
        x = Fraction(x)
    if isinstance(x, Fraction):
        with localcontext(CTX):
            return D(x.numerator) / D(x.denominator)
    return D(x)


def q2(x: D) -> D:
    return x.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def money(x: D) -> str:
    return f"{q2(x):,.2f}"


def bucket_of(t: int) -> str:
    return "short" if t <= 10 else ("mid" if t < 20 else "long")


# ------------------------------------------------------------------ scenarios
@dataclass(frozen=True)
class Scenario:
    """Node shifts in basis points (tuples aligned with the CH9 tenors). Hashable, so valuations can be cached."""
    name: str
    nominal: tuple = ()
    spread: tuple = ()
    swap: tuple = ()
    inflation: tuple = ()

    def fn(self, which: str, tenors):
        v = getattr(self, which)
        if not v:
            return None
        m = {t: dec(s) * BP for t, s in zip(tenors, v)}
        return lambda t: m.get(int(t), ZERO) if int(t) in m else ZERO


class Ctx:
    def __init__(self, fx: dict, c10):
        self.fx, self.c10, self.fx9 = fx, c10, c10.fx9
        self.tenors = list(self.fx9["tenors"])
        self._cache: dict = {}


def load(path: Path | None = None) -> Ctx:
    fx = json.loads((path or FIXTURE).read_text(encoding="utf-8"))
    c10 = bc.load()
    if c10.fx["fixture_id"] != fx["consumes"]["ch10"]["fixture"] or c10.fx9["fixture_id"] != fx["consumes"]["ch09"]["fixture"]:
        raise FixtureTieError("consumed fixture id mismatch")
    if c10.fx9["valuation_date"] != fx["valuation_date"]:
        raise FixtureTieError("valuation dates differ")
    return Ctx(fx, c10)


def scen(ctx: Ctx, name: str, **parts) -> Scenario:
    """parts: which -> callable(t) giving bp, or a number for a parallel shift."""
    out = {}
    for k, v in parts.items():
        f = v if callable(v) else (lambda t, v=v: v)
        out[k] = tuple(str(dec(f(t))) for t in ctx.tenors)
    return Scenario(name, **out)


def base(ctx):
    return Scenario("base")


def parallel(ctx, bp, which="nominal"):
    return scen(ctx, f"{which}_parallel_{bp:+}", **{which: bp})


def key_rate(ctx, node, bp, which="nominal"):
    return scen(ctx, f"{which}_kr{node}_{bp:+}", **{which: (lambda t: bp if t == node else 0)})


def steepener(ctx, bp):
    """Chapter 9 steepener: short end (<=10y) down bp, long end (>=20y) up bp, 15y unchanged."""
    return scen(ctx, f"steepener_{bp}", nominal=lambda t: -bp if t <= 10 else (bp if t >= 20 else 0))


def flattener(ctx, bp):
    return scen(ctx, f"flattener_{bp}", nominal=lambda t: bp if t <= 10 else (-bp if t >= 20 else 0))


def long_end(ctx, bp):
    return scen(ctx, f"long_end_{bp:+}", nominal=lambda t: bp if t >= 20 else 0)


# ------------------------------------------------------------------ curves and instruments
def _curve(ctx: Ctx, name: str, shift=None) -> cg.Curve:
    c = cg.curves(ctx.fx9)[name]
    return c if shift is None else c.shifted(shift)


def gilt_curve(ctx: Ctx, s: Scenario) -> cg.Curve:
    return _curve(ctx, "GBP_GILT_NOMINAL", s.fn("nominal", ctx.tenors))


def credit_curve(ctx: Ctx, s: Scenario) -> cg.Curve:
    return gilt_curve(ctx, s).plus(_curve(ctx, "GBP_AA_SPREAD", s.fn("spread", ctx.tenors)))


def swap_curve(ctx: Ctx, s: Scenario) -> cg.Curve:
    sw = cg.Curve("SWAP_SPREAD", {int(k): dec(v) for k, v in ctx.fx["swap_spread"]["spot"].items()}, "GBP")
    f = s.fn("swap", ctx.tenors)
    if f is not None:
        sw = sw.shifted(f)
    return gilt_curve(ctx, s).plus(sw)


def rpi_index(ctx: Ctx, s: Scenario, t: int) -> D:
    b = _curve(ctx, "GBP_RPI_BREAKEVEN", s.fn("inflation", ctx.tenors))
    with localcontext(CTX):
        return (ONE + b.spot(t)) ** t


def value(ctx: Ctx, ins: dict, s: Scenario) -> D:
    """Full revaluation of one teaching instrument under a scenario."""
    k, T = ins["kind"], int(ins["tenor"])
    key = ("I", ins["id"], ins.get("value"), ins.get("fixed_leg_pv"), T, k, s)
    if key in ctx._cache:
        return ctx._cache[key]
    b0 = base(ctx)
    with localcontext(CTX):
        if k == "NOMINAL_GILT":
            v = dec(ins["value"]) / gilt_curve(ctx, b0).df(T) * gilt_curve(ctx, s).df(T)
        elif k == "CORPORATE":
            v = dec(ins["value"]) / credit_curve(ctx, b0).df(T) * credit_curve(ctx, s).df(T)
        elif k == "INDEX_LINKED_GILT":
            real_face = dec(ins["value"]) / (rpi_index(ctx, b0, T) * gilt_curve(ctx, b0).df(T))
            v = real_face * rpi_index(ctx, s, T) * gilt_curve(ctx, s).df(T)
        elif k == "RECEIVER_SWAP":
            n = dec(ins["fixed_leg_pv"]) / swap_curve(ctx, b0).df(T)
            v = n * (swap_curve(ctx, s).df(T) - swap_curve(ctx, b0).df(T))
        elif k in ("REPO", "UNHEDGED", "CASH"):
            v = dec(ins["value"])
        else:
            raise HedgeError(f"unknown instrument kind {k}")
    ctx._cache[key] = v
    return v


def portfolio_value(ctx: Ctx, instruments: list[dict], s: Scenario) -> D:
    return sum((value(ctx, i, s) for i in instruments), ZERO)


def liability(ctx: Ctx, plan: str, basis: str, s: Scenario) -> D:
    """Chapter 10 obligation under a scenario. Gilt shifts move every basis; AA-spread shifts move only a basis whose
    curve contains the AA spread (IAS 19 here); swap shifts move no obligation; inflation shifts move CPI forwards."""
    key = ("L", plan, basis, s.nominal, s.spread if "GBP_AA_SPREAD" in ctx.c10.fx["bases"][basis]["curve"] else (), s.inflation)
    if key in ctx._cache:
        return ctx._cache[key]
    nf = s.fn("nominal", ctx.tenors)
    sf = s.fn("spread", ctx.tenors) if "GBP_AA_SPREAD" in ctx.c10.fx["bases"][basis]["curve"] else None
    if nf is None and sf is None:
        comb = None
    else:
        comb = lambda t: (nf(t) if nf else ZERO) + (sf(t) if sf else ZERO)  # noqa: E731
    v = bc.liability(ctx.c10, plan, bc.spec_of(ctx.c10, basis), nominal_shift=comb, inflation_shift=s.fn("inflation", ctx.tenors))["total"]
    ctx._cache[key] = v
    return v


# ------------------------------------------------------------------ sensitivities
def _sym(f, dn: Scenario, up: Scenario) -> D:
    with localcontext(CTX):
        return (f(dn) - f(up)) / 2


def sens(ctx: Ctx, f) -> dict:
    """PV01, key-rate PV01 by node, IE01 and its key rates, CS01, SW01, dollar convexity (+/-100bp) for a valuation f(s)."""
    T = ctx.tenors
    with localcontext(CTX):
        v0 = f(base(ctx))
        out = {"value": v0,
               "pv01": _sym(f, parallel(ctx, -1), parallel(ctx, 1)),
               "kr": {n: _sym(f, key_rate(ctx, n, -1), key_rate(ctx, n, 1)) for n in T},
               "ie01": -_sym(f, parallel(ctx, -1, "inflation"), parallel(ctx, 1, "inflation")),
               "cs01": _sym(f, parallel(ctx, -1, "spread"), parallel(ctx, 1, "spread")),
               "sw01": _sym(f, parallel(ctx, -1, "swap"), parallel(ctx, 1, "swap")),
               "gamma100": f(parallel(ctx, 100)) + f(parallel(ctx, -100)) - 2 * v0}
        out["kr_bucket"] = {b: sum((v for n, v in out["kr"].items() if bucket_of(n) == b), ZERO) for b in BUCKETS}
        out["kr_sum"] = sum(out["kr"].values(), ZERO)
    return out


def ie_buckets(ctx: Ctx, f) -> dict:
    with localcontext(CTX):
        kr = {n: -_sym(f, key_rate(ctx, n, -1, "inflation"), key_rate(ctx, n, 1, "inflation")) for n in ctx.tenors}
        return {b: sum((v for n, v in kr.items() if bucket_of(n) == b), ZERO) for b in BUCKETS} | {"nodes": kr}


def liab_sens(ctx: Ctx, plan: str, basis: str) -> dict:
    key = ("LS", plan, basis)
    if key not in ctx._cache:
        ctx._cache[key] = sens(ctx, lambda s: liability(ctx, plan, basis, s))
    return ctx._cache[key]


def instruments(ctx: Ctx, plan: str = "PLAN_A", sleeves=None) -> list[dict]:
    sl = ctx.fx["plan_a"]["sleeves"]
    return [dict(i, sleeve=k) for k in (sleeves or sl) for i in sl[k]]


def asset_sens(ctx: Ctx, ins: list[dict]) -> dict:
    return sens(ctx, lambda s: portfolio_value(ctx, ins, s))


def assets_total(ctx: Ctx) -> D:
    return portfolio_value(ctx, instruments(ctx), base(ctx))


def check_ties(ctx: Ctx) -> dict:
    """Sleeves must tie to the Chapter 11 categories and total; liabilities to Chapter 10."""
    cats = ctx.fx["consumes"]["ch11"]["categories"]
    sl = ctx.fx["plan_a"]["sleeves"]
    out = {}
    for k, v in cats.items():
        got = sum((dec(i["value"]) for i in sl[k]), ZERO)
        if got != dec(v):
            raise FixtureTieError(f"sleeve {k} {got} != Chapter 11 {v}")
        out[k] = got
    tot = assets_total(ctx)
    if q2(tot) != q2(dec(ctx.fx["consumes"]["ch11"]["total"])):
        raise FixtureTieError("assets do not tie to Chapter 11 net assets")
    for key, v in ctx.fx["consumes"]["ch10"]["liabilities"].items():
        plan, basis = key.split("/")
        if q2(liability(ctx, plan, basis, base(ctx))) != dec(v):
            raise FixtureTieError(f"{key} does not tie to Chapter 10")
    out["total"] = tot
    return out


# ------------------------------------------------------------------ hedge ratios and the curve-shape check
def ratio(a: D, l: D) -> D:
    with localcontext(CTX):
        return a / l * 100 if l != 0 else ZERO


def curve_shape_check(asset_b: dict, liab_b: dict, tol_pp=None, materiality=None, policy: dict | None = None,
                      label: str = "", emit: bool = False, kind: str = "PV01") -> dict:
    pol = policy or {"tolerance_pp": "10", "materiality_share": "5"}
    tol = dec(tol_pp if tol_pp is not None else pol["tolerance_pp"])
    mat = dec(materiality if materiality is not None else pol["materiality_share"])
    with localcontext(CTX):
        A, L = sum((asset_b[b] for b in BUCKETS), ZERO), sum((liab_b[b] for b in BUCKETS), ZERO)
        h = ratio(A, L)
        rows, flags = {}, []
        for b in BUCKETS:
            share = ratio(liab_b[b], L)
            r = ratio(asset_b[b], liab_b[b])
            gap = r - h
            masked = asset_b[b] - h / 100 * liab_b[b]
            material = share >= mat
            rows[b] = {"asset": asset_b[b], "liability": liab_b[b], "share": share, "ratio": r, "gap_pp": gap, "masked": masked,
                       "material": material, "flag": material and abs(gap) > tol}
            if rows[b]["flag"]:
                flags.append({"code": "CURVE_SHAPE_MISMATCH" if kind == "PV01" else "INFLATION_CURVE_SHAPE_MISMATCH", "bucket": b,
                              "bucket_ratio": r, "headline": h, "gap_pp": gap, "label": label})
        res = {"headline": h, "buckets": rows, "flags": flags, "masked_abs": sum((abs(rows[b]["masked"]) for b in BUCKETS), ZERO),
               "max_gap_pp": max(abs(rows[b]["gap_pp"]) for b in BUCKETS if rows[b]["material"]), "tolerance_pp": tol, "materiality": mat}
    if emit and flags:
        worst = max(flags, key=lambda f: abs(f["gap_pp"]))
        warnings.warn(CurveShapeMismatchWarning(
            f"{label}: headline {kind} hedge {h:.1f}% masks the {worst['bucket']} bucket at {worst['bucket_ratio']:.1f}% "
            f"({worst['gap_pp']:+.1f} pp; tolerance {tol} pp)"), stacklevel=2)
    return res


def hedge_ratios(ctx: Ctx, plan: str = "PLAN_A", basis: str = "TECHNICAL_PROVISIONS", ins: list[dict] | None = None, emit: bool = False) -> dict:
    ins = ins if ins is not None else instruments(ctx)
    a = asset_sens(ctx, ins)
    l = liab_sens(ctx, plan, basis)
    A = portfolio_value(ctx, ins, base(ctx)) if plan == "PLAN_A" else dec(ctx.fx["mldb"]["assets"])
    with localcontext(CTX):
        fr = A / l["value"]
        total = ratio(a["pv01"], l["pv01"])
        out = {"basis": basis, "assets": A, "liability": l["value"], "funding_ratio": fr * 100,
               "asset_pv01": a["pv01"], "liability_pv01": l["pv01"], "total": total, "funded": total / fr,
               "asset_ie01": a["ie01"], "liability_ie01": l["ie01"], "inflation_total": ratio(a["ie01"], l["ie01"]),
               "inflation_funded": ratio(a["ie01"], l["ie01"]) / fr,
               "asset_cs01": a["cs01"], "liability_cs01": l["cs01"], "spread_ratio": ratio(a["cs01"], l["cs01"]),
               "asset_sw01": a["sw01"],
               "surplus_pv01": a["pv01"] - l["pv01"], "surplus_ie01": a["ie01"] - l["ie01"], "surplus_cs01": a["cs01"] - l["cs01"],
               "asset_gamma100": a["gamma100"], "liability_gamma100": l["gamma100"], "surplus_gamma100": a["gamma100"] - l["gamma100"],
               "asset_kr": a["kr_bucket"], "liability_kr": l["kr_bucket"], "asset_kr_nodes": a["kr"], "liability_kr_nodes": l["kr"],
               "kr_residual_liability": l["kr_sum"] - l["pv01"]}
        out["curve_shape"] = curve_shape_check(a["kr_bucket"], l["kr_bucket"], policy=ctx.fx["curve_shape_policy"],
                                               label=f"{plan}/{basis}", emit=emit)
        out["asset_duration"] = a["pv01"] / (A * BP)
        out["liability_duration"] = l["pv01"] / (l["value"] * BP)
    return out


def sleeve_table(ctx: Ctx) -> list[dict]:
    rows = []
    for ins in instruments(ctx):
        if ins["kind"] not in RATE_KINDS and ins["kind"] != "REPO":
            continue
        s = sens(ctx, lambda sc, i=ins: value(ctx, i, sc))
        rows.append({"id": ins["id"], "sleeve": ins["sleeve"], "kind": ins["kind"], "tenor": ins["tenor"], "value": s["value"],
                     "pv01": s["pv01"], "ie01": s["ie01"], "cs01": s["cs01"], "sw01": s["sw01"], "bucket": bucket_of(int(ins["tenor"])) if ins["tenor"] else "-"})
    return rows


def ie_bucket_check(ctx: Ctx, basis: str = "TECHNICAL_PROVISIONS", ins=None, emit: bool = False) -> dict:
    ins = ins if ins is not None else instruments(ctx)
    a = ie_buckets(ctx, lambda s: portfolio_value(ctx, ins, s))
    key = ("LIE", basis)
    if key not in ctx._cache:
        ctx._cache[key] = ie_buckets(ctx, lambda s: liability(ctx, "PLAN_A", basis, s))
    l = ctx._cache[key]
    return curve_shape_check(a, l, policy=ctx.fx["curve_shape_policy"], label=f"PLAN_A/{basis} inflation", emit=emit, kind="IE01") | {"liability_nodes": l["nodes"]}


def hedge_targets(ctx: Ctx, basis: str) -> dict:
    """Surplus hedge (asset PV01 = liability PV01) versus ratio hedge (asset PV01 = funding ratio x liability PV01)."""
    l = liab_sens(ctx, "PLAN_A", basis)
    A = assets_total(ctx)
    with localcontext(CTX):
        fr = A / l["value"]
        return {"surplus_hedge_pv01": l["pv01"], "ratio_hedge_pv01": fr * l["pv01"], "funding_ratio": fr * 100,
                "ratio_hedge_total_pct": fr * 100, "surplus_hedge_funded_pct": 100 / fr}


def target_hedge_shock(ctx: Ctx, basis: str, bp: int = -50) -> dict:
    """A 1bp-linear illustration: under a parallel shift, the surplus hedge holds surplus, the ratio hedge holds the ratio."""
    t = hedge_targets(ctx, basis)
    l = liab_sens(ctx, "PLAN_A", basis)
    A = assets_total(ctx)
    out = {}
    with localcontext(CTX):
        dL = -l["pv01"] * bp
        for k in ("surplus_hedge_pv01", "ratio_hedge_pv01"):
            dA = -t[k] * bp
            out[k] = {"dA": dA, "dL": dL, "dS": dA - dL, "ratio_before": A / l["value"] * 100, "ratio_after": (A + dA) / (l["value"] + dL) * 100}
    return out


# ------------------------------------------------------------------ shocks
def shock_set(ctx: Ctx) -> list[Scenario]:
    b = ctx.fx["shocks_bp"]
    return [parallel(ctx, -b["parallel"]), parallel(ctx, b["parallel"]), steepener(ctx, b["twist"]), flattener(ctx, b["twist"]),
            long_end(ctx, -b["long_end"]), long_end(ctx, b["long_end"]), parallel(ctx, b["credit"], "spread"),
            parallel(ctx, -b["credit"], "spread"), parallel(ctx, -b["swap"], "swap"), parallel(ctx, b["inflation"], "inflation")]


def shock_pnl(ctx: Ctx, s: Scenario, basis: str = "TECHNICAL_PROVISIONS", ins: list[dict] | None = None, plan: str = "PLAN_A") -> dict:
    ins = ins if ins is not None else instruments(ctx)
    b0 = base(ctx)
    with localcontext(CTX):
        A0, A1 = portfolio_value(ctx, ins, b0), portfolio_value(ctx, ins, s)
        L0, L1 = liability(ctx, plan, basis, b0), liability(ctx, plan, basis, s)
        dA, dL = A1 - A0, L1 - L0
        out = {"scenario": s.name, "basis": basis, "dA": dA, "dL": dL, "dS": dA - dL,
               "offset": dA / dL * 100 if dL != 0 else None}
        if s.nominal and not (s.spread or s.swap or s.inflation):
            a, l = asset_sens(ctx, ins), liab_sens(ctx, plan, basis)
            sh = {n: dec(x) for n, x in zip(ctx.tenors, s.nominal)}
            first = -sum(((a["kr"][n] - l["kr"][n]) * sh[n] for n in ctx.tenors), ZERO)
            sbar = sum((l["kr"][n] * sh[n] for n in ctx.tenors), ZERO) / l["kr_sum"]
            level = -(a["kr_sum"] - l["kr_sum"]) * sbar
            shape = -sum((a["kr"][n] * (sh[n] - sbar) for n in ctx.tenors), ZERO)
            out.update({"first_order": first, "level": level, "shape": shape, "convexity_residual": out["dS"] - first, "sbar": sbar})
    return out


def shock_table(ctx: Ctx, basis: str, ins=None) -> list[dict]:
    return [shock_pnl(ctx, s, basis, ins) for s in shock_set(ctx)]


# ------------------------------------------------------------------ LDI fund collateral and headroom
def ldi_instruments(ctx: Ctx) -> list[dict]:
    return instruments(ctx, sleeves=[ctx.fx["plan_a"]["ldi_fund"]["sleeve"]])


def fund_nav(ctx: Ctx, s: Scenario) -> D:
    return portfolio_value(ctx, ldi_instruments(ctx), s)


def _shift_scen(ctx, shape: str, bp):
    if shape == "parallel":
        return scen(ctx, f"stress_par_{bp}", nominal=bp)
    if shape == "long_end":
        return scen(ctx, f"stress_long_{bp}", nominal=lambda t: bp if t >= 20 else 0)
    raise HedgeError(shape)


def headroom(ctx: Ctx, shape: str = "parallel", after_bp=0, cash=ZERO) -> D:
    """Yield rise (bp, beyond after_bp) at which fund NAV plus added cash reaches zero, by bisection on full revaluation."""
    nav = lambda h: fund_nav(ctx, _shift_scen(ctx, shape, dec(after_bp) + h)) + cash  # noqa: E731
    if nav(ZERO) <= 0:
        return ZERO
    lo, hi = ZERO, D(5000)
    if nav(hi) > 0:
        return D("Infinity")
    with localcontext(CTX):
        for _ in range(60):
            mid = (lo + hi) / 2
            if nav(mid) > 0:
                lo = mid
            else:
                hi = mid
    return (lo + hi) / 2


def collateral(ctx: Ctx) -> dict:
    pol = ctx.fx["plan_a"]["ldi_fund"]
    ins = ldi_instruments(ctx)
    s = asset_sens(ctx, ins)
    nav = s["value"]
    gross = sum((dec(i["value"]) if i["kind"] != "RECEIVER_SWAP" else dec(i["fixed_leg_pv"]) for i in ins if i["kind"] != "REPO"), ZERO)
    with localcontext(CTX):
        res = {"nav": nav, "pv01": s["pv01"], "exposure": gross, "leverage": gross / nav,
               "repo": -sum((dec(i["value"]) for i in ins if i["kind"] == "REPO"), ZERO),
               "linear_headroom": nav / s["pv01"], "headroom_parallel": headroom(ctx, "parallel"),
               "headroom_long_end": headroom(ctx, "long_end"),
               "minimum_bp": D(pol["operational_buffer_bp"] + pol["market_stress_buffer_bp"]), "target_bp": D(pol["rebalance_target_bp"])}
        res["compliant"] = res["headroom_parallel"] >= res["minimum_bp"] and res["headroom_long_end"] >= res["minimum_bp"]
    return res


def recap_call(ctx: Ctx, shock_bp, shape: str = "parallel") -> dict:
    """After a yield rise, the fund calls cash if headroom falls below the minimum, sized to restore the rebalance target."""
    pol = ctx.fx["plan_a"]["ldi_fund"]
    mn = D(pol["operational_buffer_bp"] + pol["market_stress_buffer_bp"])
    tgt = D(pol["rebalance_target_bp"])
    sc = _shift_scen(ctx, shape, dec(shock_bp))
    with localcontext(CTX):
        nav1 = fund_nav(ctx, sc)
        h = headroom(ctx, shape, after_bp=shock_bp)
        call = ZERO
        if h < mn:
            call = max(ZERO, -fund_nav(ctx, _shift_scen(ctx, shape, dec(shock_bp) + tgt)))
        h_after = headroom(ctx, shape, after_bp=shock_bp, cash=call) if call > 0 else h
        return {"shock_bp": dec(shock_bp), "shape": shape, "nav_before": fund_nav(ctx, base(ctx)), "nav_after": nav1,
                "nav_loss": nav1 - fund_nav(ctx, base(ctx)), "headroom_after": h, "call": call, "headroom_restored": h_after}


def waterfall(ctx: Ctx, shock_bp, shape: str = "parallel") -> dict:
    """Liquidity available to meet the call within the deadline, with every source revalued in the same shock."""
    rc = recap_call(ctx, shock_bp, shape)
    sc = _shift_scen(ctx, shape, dec(shock_bp))
    byid = {i["id"]: i for i in instruments(ctx)}
    steps, cum = [], ZERO
    deadline = ctx.fx["plan_a"]["call_deadline_days"]
    with localcontext(CTX):
        for w in ctx.fx["plan_a"]["waterfall"]:
            if w["ids"]:
                v = sum((value(ctx, byid[i], sc) for i in w["ids"]), ZERO)
                v0 = sum((value(ctx, byid[i], base(ctx)) for i in w["ids"]), ZERO)
            else:
                v = v0 = dec(w["amount"])
            v = v * (1 - dec(w.get("haircut", "0")))
            if w["days"] <= deadline:
                cum += v
            steps.append({"step": w["step"], "source": w["source"], "days": w["days"], "base": v0, "stressed": v, "cumulative": cum})
        need, met, used = rc["call"], ZERO, []
        for st in steps:
            if met >= need:
                break
            take = min(st["stressed"], need - met)
            met += take
            used.append((st["source"], take))
        return {"call": rc, "steps": steps, "available": cum, "coverage": (cum / need if need > 0 else None), "used": used,
                "met": met >= need}


# ------------------------------------------------------------------ candidate hedges (acceptance challenge)
def unit_pv01(ctx: Ctx, kind: str, T: int) -> D:
    i = {"id": f"U{T}", "kind": kind, "tenor": T, "value": "1"}
    return _sym(lambda s: value(ctx, i, s), parallel(ctx, -1), parallel(ctx, 1))


def candidate(ctx: Ctx, cid: str, basis: str = "TECHNICAL_PROVISIONS") -> list[dict]:
    c = next(x for x in ctx.fx["candidates"] if x["id"] == cid)
    l = liab_sens(ctx, "PLAN_A", basis)
    h = dec(c["ratio"]) / 100
    target: dict[int, D] = {}
    with localcontext(CTX):
        if c["rule"] == "SINGLE":
            target[c["nodes"][0]] = h * l["pv01"]
        elif c["rule"] == "SPLIT":
            for n, w in zip(c["nodes"], c["weights"]):
                target[n] = h * l["pv01"] * dec(w)
        elif c["rule"] == "KEY_RATE":
            target = {n: h * v for n, v in l["kr"].items()}
        elif c["rule"] == "BUCKET":
            for b, n in c["nodes"].items():
                target[n] = h * l["kr_bucket"][b]
        out = []
        for n, p in sorted(target.items()):
            mv = p / unit_pv01(ctx, "NOMINAL_GILT", n)
            out.append({"id": f"{cid}-{n}", "kind": "NOMINAL_GILT", "tenor": n, "value": str(mv), "label": "SYNTHETIC gilt-equivalent exposure"})
    return out


def acceptance_challenge(ctx: Ctx, basis: str = "TECHNICAL_PROVISIONS") -> dict:
    """A partial hedge that leaves curve-shape exposure. Five candidates and Plan A's actual portfolio, judged by a naive
    headline check (within 5 pp of 80%) and by the curve-shape check; then all are shocked."""
    shocks = [parallel(ctx, -50), parallel(ctx, 50), steepener(ctx, 50), flattener(ctx, 50), long_end(ctx, -50), long_end(ctx, 50)]
    rows = {}
    for c in ctx.fx["candidates"]:
        ins = candidate(ctx, c["id"], basis)
        hr = hedge_ratios(ctx, "PLAN_A", basis, ins)
        rows[c["id"]] = {"ratios": hr, "naive_pass": abs(hr["total"] - 80) <= 5, "flagged": bool(hr["curve_shape"]["flags"]),
                         "pnl": {s.name: shock_pnl(ctx, s, basis, ins) for s in shocks}, "instruments": ins}
    act = hedge_ratios(ctx, "PLAN_A", basis)
    rows["PLAN_A_ACTUAL"] = {"ratios": act, "naive_pass": abs(act["total"] - 80) <= 5, "flagged": bool(act["curve_shape"]["flags"]),
                             "pnl": {s.name: shock_pnl(ctx, s, basis) for s in shocks}, "instruments": instruments(ctx)}
    with localcontext(CTX):
        for r in rows.values():
            r["worst_twist"] = min(r["pnl"]["steepener_50"]["dS"], r["pnl"]["flattener_50"]["dS"])
            r["worst_long"] = min(r["pnl"]["long_end_-50"]["dS"], r["pnl"]["long_end_+50"]["dS"])
    expected_flag = {"H-NAIVE-10Y": True, "H-KRM": False, "H-BKT3": False, "H-LONG-30Y": True, "H-BARBELL": True}
    ok = all(rows[k]["flagged"] == v for k, v in expected_flag.items())
    return {"rows": rows, "passed": ok, "flagged": sorted(k for k, r in rows.items() if r["flagged"]),
            "naive_passes": sorted(k for k, r in rows.items() if r["naive_pass"])}


# ------------------------------------------------------------------ planted bugs
def bug_a_funded_as_total(ctx: Ctx, plan: str = "MLDB", basis: str = "TECHNICAL_PROVISIONS") -> dict:
    """Bug (a): hedge ratio reported as Asset PV01 / (Assets x Liability duration x 1bp): the funded-basis ratio,
    labelled as the total-liability ratio."""
    ins = mldb_instruments(ctx) if plan == "MLDB" else instruments(ctx)
    hr = hedge_ratios(ctx, plan, basis, ins)
    with localcontext(CTX):
        buggy = hr["asset_pv01"] / (hr["assets"] * hr["liability_duration"] * BP) * 100
        s = parallel(ctx, -50)
        p = shock_pnl(ctx, s, basis, ins, plan)
        return {"reported": buggy, "total": hr["total"], "funded": hr["funded"], "delta_pp": buggy - hr["total"],
                "surplus_pv01": hr["surplus_pv01"], "pnl_down50": p, "claimed_dS": ZERO}


def bug_b_gilt_as_spread_hedge(ctx: Ctx, bp: int = 50) -> dict:
    """Bug (b): every pound of asset PV01 treated as moving with the IAS 19 discount rate in an AA-spread shock."""
    hr = hedge_ratios(ctx, "PLAN_A", "ACCOUNTING_IAS19")
    s = parallel(ctx, bp, "spread")
    true = shock_pnl(ctx, s, "ACCOUNTING_IAS19")
    with localcontext(CTX):
        pred = -(hr["asset_pv01"] - hr["liability_pv01"]) * bp
        pred_dA = -hr["asset_pv01"] * bp
        return {"predicted_dS": pred, "predicted_dA": pred_dA, "true": true, "delta": true["dS"] - pred,
                "true_spread_ratio": hr["spread_ratio"], "claimed_spread_ratio": hr["total"]}


def bug_c_headline_only(ctx: Ctx, cid: str = "H-NAIVE-10Y", basis: str = "TECHNICAL_PROVISIONS") -> dict:
    """Bug (c): the headline parallel ratio approved without bucket dispersion or convexity: the twist is unseen."""
    ins = candidate(ctx, cid, basis)
    hr = hedge_ratios(ctx, "PLAN_A", basis, ins)
    with localcontext(CTX):
        implied = {s.name: (hr["total"] / 100 - 1) * shock_pnl(ctx, s, basis, ins)["dL"] for s in (flattener(ctx, 50), steepener(ctx, 50))}
        true = {s.name: shock_pnl(ctx, s, basis, ins)["dS"] for s in (flattener(ctx, 50), steepener(ctx, 50))}
        return {"reported_ratio": hr["total"], "approved": True, "implied": implied, "true": true,
                "delta": {k: true[k] - implied[k] for k in true}, "flags_ignored": hr["curve_shape"]["flags"]}


# ------------------------------------------------------------------ institutions
def mldb_instruments(ctx: Ctx) -> list[dict]:
    return [dict(i, sleeve="MLDB") for i in ctx.fx["mldb"]["instruments"]]


def mldb(ctx: Ctx) -> dict:
    ins = mldb_instruments(ctx)
    tot = portfolio_value(ctx, ins, base(ctx))
    if q2(tot) != dec(ctx.fx["mldb"]["assets"]):
        raise FixtureTieError("MLDB hedge sleeve must equal its 820,000.00 assets")
    return {b: hedge_ratios(ctx, "MLDB", b, ins) for b in BASES} | {"bug_a": bug_a_funded_as_total(ctx)}


def aurelia(ctx: Ctx) -> dict:
    au = ctx.fx["aurelia"]
    out = {}
    for p in ("AUK", "ACE"):
        x = au[p]
        if x["hedge"]["currency"] != x["currency"]:
            raise CurrencyMismatchError(f"{p}: {x['hedge']['currency']} hedge against a {x['currency']} obligation")
        lb = {b: dec(v) for b, v in x["liability_kr"].items()}
        ab = {b: dec(v) for b, v in x["hedge"]["kr"].items()}
        cs = curve_shape_check(ab, lb, policy=ctx.fx["curve_shape_policy"], label=f"AURELIA_{p}")
        with localcontext(CTX):
            fr = dec(x["assets"]) / dec(x["dbo"])
            out[p] = {"currency": x["currency"], "liability_pv01": sum(lb.values(), ZERO), "asset_pv01": sum(ab.values(), ZERO),
                      "total": cs["headline"], "funded": cs["headline"] / fr, "funding_ratio": fr * 100, "curve_shape": cs,
                      "surplus": dec(x["assets"]) - dec(x["dbo"]), "duration": sum(lb.values(), ZERO) / (dec(x["dbo"]) * BP)}
    return out


def add_pv01(a: tuple, b: tuple) -> tuple:
    """(amount, currency) + (amount, currency); refuses mixed currencies."""
    if a[1] != b[1]:
        raise CurrencyMismatchError(f"refused: PV01 in {a[1]} + PV01 in {b[1]}; translate first at a declared rate and date")
    return (a[0] + b[0], a[1])


def assign_hedge(hedge_ccy: str, liability_ccy: str) -> None:
    if hedge_ccy != liability_ccy:
        raise CurrencyMismatchError(f"refused: a {hedge_ccy} rate hedge does not hedge a {liability_ccy} obligation (different curve, plus FX)")


def aurelia_group(ctx: Ctx) -> dict:
    au = aurelia(ctx)
    r = dec(ctx.fx["aurelia"]["fx"]["rate"])
    with localcontext(CTX):
        ace_l, ace_a = au["ACE"]["liability_pv01"] / r, au["ACE"]["asset_pv01"] / r
        L = add_pv01((au["AUK"]["liability_pv01"], "GBP"), (ace_l, "GBP"))[0]
        A = add_pv01((au["AUK"]["asset_pv01"], "GBP"), (ace_a, "GBP"))[0]
        ace_surplus_gbp = au["ACE"]["surplus"] / r
        fx1 = ace_surplus_gbp - au["ACE"]["surplus"] / (r * dec("1.01"))
        return {"liability_pv01_gbp": L, "asset_pv01_gbp": A, "total": ratio(A, L), "ace_liability_pv01_gbp": ace_l,
                "ace_asset_pv01_gbp": ace_a, "ace_surplus_gbp": ace_surplus_gbp, "fx_1pct_eur_weaker": fx1,
                "note": "EUR rate risk translated at 1.1500 EUR per GBP (31 March 2026); a EUR rate move does not hedge or offset a GBP rate move"}


def northbridge(ctx: Ctx) -> dict:
    raise InapplicableHedgeError(ctx.fx["northbridge"]["rule"])


# ------------------------------------------------------------------ Chapter 13 lines
def ch13_lines(ctx: Ctx) -> dict:
    """Read Chapter 13's realised discount-rate and inflation lines against today's sensitivities (labelled crude)."""
    out = {}
    lines = ctx.fx["consumes"]["ch13"]["lines"]
    for b in BASES:
        hr = hedge_ratios(ctx, "PLAN_A", b)
        with localcontext(CTX):
            disc, infl = dec(lines[b]["FINANCIAL_ASSUMPTION_DISCOUNT"]), dec(lines[b]["FINANCIAL_ASSUMPTION_INFLATION"])
            out[b] = {"discount_line": disc, "inflation_line": infl, "implied_bp": -disc / hr["liability_pv01"],
                      "implied_ie_bp": infl / hr["liability_ie01"],
                      "hedge_offset_if_closing_ratio": disc * hr["total"] / 100,
                      "label": "CRUDE: closing sensitivities applied to a whole year's move; the opening hedge and path are unknown",
                      "flag": "EXCESS_RETURN_NOT_HEDGE_PERFORMANCE"}
    return out


# ------------------------------------------------------------------ Investigation I3
def full_hedge(ctx: Ctx, rule: str, basis: str = "TECHNICAL_PROVISIONS") -> list[dict]:
    """A 100% hedge built either as one 10-year instrument matching total PV01 (DURATION) or node by node (KEY_RATE)."""
    l = liab_sens(ctx, "PLAN_A", basis)
    tgt = {10: l["pv01"]} if rule == "DURATION" else dict(l["kr"])
    with localcontext(CTX):
        return [{"id": f"I3-{rule}-{n}", "kind": "NOMINAL_GILT", "tenor": n, "value": str(p / unit_pv01(ctx, "NOMINAL_GILT", n))}
                for n, p in sorted(tgt.items())]


def investigation_i3(ctx: Ctx, node: int = 30, bp: int = -10, basis: str = "TECHNICAL_PROVISIONS") -> dict:
    """Shock one curve point with assets fixed; then with Plan A's assets; then a duration-matched and a key-rate-matched
    100% hedge; report what remains."""
    s = key_rate(ctx, node, bp)
    cases = {"ASSETS_FIXED": [], "PLAN_A_ACTUAL": instruments(ctx), "DURATION_MATCHED_10Y": full_hedge(ctx, "DURATION", basis),
             "KEY_RATE_MATCHED": full_hedge(ctx, "KEY_RATE", basis)}
    out = {}
    for k, ins in cases.items():
        out[k] = shock_pnl(ctx, s, basis, ins)
    km = cases["KEY_RATE_MATCHED"]
    out["key_rate_matched_other"] = {x.name: shock_pnl(ctx, x, basis, km) for x in
                                     (parallel(ctx, -50), flattener(ctx, 50), parallel(ctx, 50, "inflation"), parallel(ctx, 50, "spread"))}
    out["key_rate_matched_ias_spread"] = shock_pnl(ctx, parallel(ctx, 50, "spread"), "ACCOUNTING_IAS19", km)
    return out


# ------------------------------------------------------------------ summary
def summary(ctx: Ctx | None = None) -> dict:
    ctx = ctx or load()
    check_ties(ctx)
    tp, ias = hedge_ratios(ctx, basis="TECHNICAL_PROVISIONS"), hedge_ratios(ctx, basis="ACCOUNTING_IAS19")
    col = collateral(ctx)
    return {"fixture": ctx.fx["fixture_id"], "assets": money(tp["assets"]),
            "TP": {"L": money(tp["liability"]), "A01": money(tp["asset_pv01"]), "L01": money(tp["liability_pv01"]),
                   "total": f"{tp['total']:.2f}", "funded": f"{tp['funded']:.2f}", "infl": f"{tp['inflation_total']:.2f}",
                   "flags": [f["bucket"] for f in tp["curve_shape"]["flags"]]},
            "IAS19": {"L": money(ias["liability"]), "total": f"{ias['total']:.2f}", "funded": f"{ias['funded']:.2f}",
                      "infl": f"{ias['inflation_total']:.2f}", "spread": f"{ias['spread_ratio']:.2f}"},
            "ldi": {"nav": money(col["nav"]), "pv01": money(col["pv01"]), "lev": f"{col['leverage']:.3f}",
                    "lin": f"{col['linear_headroom']:.1f}", "par": f"{col['headroom_parallel']:.1f}", "long": f"{col['headroom_long_end']:.1f}"}}


def hedge_hash(ctx: Ctx | None = None) -> str:
    return hashlib.sha256(json.dumps(summary(ctx), sort_keys=True).encode()).hexdigest()[:16]


def main(argv=None) -> int:
    print(json.dumps(summary(), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
