#!/usr/bin/env python3
"""Chapter 13 lab: the funding bridge (fixture CH13-1.0.0, consuming CH11-1.0.0 assets and CH12-1.0.0 obligations).

The funding bridge explains the change in a defined benefit plan's funded status from 31 March 2025 to
31 March 2026 twice: in money (surplus or deficit, assets minus obligation) and in the funding ratio (assets
divided by obligation). Each bridge item k carries an asset effect a_k (from the Chapter 11 asset bridge) and an
obligation effect l_k (from the Chapter 12 obligation bridge); its surplus effect is a_k - l_k.

  NET_INTEREST                 interest income on assets at the liability discount rate less interest cost
  SERVICE_COST                 current service cost (obligation side only)
  CONTRIBUTIONS                employer regular, employer deficit and member contributions (asset side only)
  ADMIN_EXPENSES               administration costs other than managing the assets (IAS 19 para 130)
  BENEFITS_PAID                pensions and lump sums: equal on both sides, so zero in money
  SETTLEMENT_PAYMENT           transfer-out cash: equal on both sides, so zero in money
  SETTLEMENT_GAIN_LOSS         cash paid minus liability extinguished (obligation side only)
  PAST_SERVICE_COST            plan amendments (obligation side only)
  RETURN_ON_ASSETS_EXCESS      actual return on assets less interest income (asset side only)
  EXPERIENCE, DEMOGRAPHIC_ASSUMPTION, FINANCIAL_ASSUMPTION_DISCOUNT, FINANCIAL_ASSUMPTION_INFLATION
  FX_TRANSLATION               translation of a EUR plan into GBP (asset effect and obligation effect)

The money bridge is additive and foots with a zero residual. The ratio bridge is not additive, because the
ratio is non-linear in its denominator; three exact attributions are offered, none with a plug:

  SEQUENTIAL     items applied one at a time in a declared order; effect = ratio after minus ratio before
  SHAPLEY        each item's sequential effect averaged over every order (exact, order-free, symmetric)
  OPENING_RATIO  effect_k = (a_k - R0 * l_k) / L1, an exact additive identity: R1 - R0 = sum_k (a_k - R0 l_k) / L1

Acceptance challenge (TOC): explain why equal cash payments can change a percentage. Paying B from assets and
discharging B of obligation leaves the surplus unchanged and moves the ratio by -B (1 - R) / (L - B): down in an
underfunded plan, up in an overfunded plan, unchanged only at exactly 100 per cent.

Planted bugs: (a) benefits assumed ratio-neutral, with the ratio residual dumped in OTHER; (b) IAS 19 obligation
bridged with the technical-provisions expected return (the money bridge still foots); (c) standalone one-at-a-time
ratio deltas summed, with the interaction reported as "market movements".

All amounts are SYNTHETIC. Money in Decimal (pence, half up); ratios in exact Fractions.
"""
from __future__ import annotations

import copy
import hashlib
import itertools
import json
import math
import sys
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal as D, Context, localcontext, ROUND_HALF_UP
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURE = HERE / "fixture_ch13.json"
if str(ROOT / "code") not in sys.path:
    sys.path.insert(0, str(ROOT / "code"))

from ch11_asset_data import asset_performance as ap  # noqa: E402
from ch12_roll_forward import obligation_bridge as ob  # noqa: E402
from ch04_funding_card import funding_card as fc  # noqa: E402

CTX = Context(prec=50)
P = D("0.01")
ZERO = D(0)
LINE_ORDER = ("NET_INTEREST", "SERVICE_COST", "CONTRIBUTIONS", "ADMIN_EXPENSES", "BENEFITS_PAID", "SETTLEMENT_PAYMENT",
              "SETTLEMENT_GAIN_LOSS", "PAST_SERVICE_COST", "RETURN_ON_ASSETS_EXCESS", "EXPERIENCE", "DEMOGRAPHIC_ASSUMPTION",
              "FINANCIAL_ASSUMPTION_DISCOUNT", "FINANCIAL_ASSUMPTION_INFLATION", "FX_TRANSLATION")
CASH_BOTH_SIDES = ("BENEFITS_PAID", "SETTLEMENT_PAYMENT")
PLUG_CODES = ("OTHER", "OTHER_MARKET_MOVEMENTS", "BALANCING_ITEM", "MARKET_MOVEMENTS")


# ------------------------------------------------------------------ errors
class FundingBridgeError(Exception):
    """Base class for funding-bridge refusals."""


class SurplusResidualError(FundingBridgeError):
    """The money bridge does not foot."""


class RatioResidualError(FundingBridgeError):
    """The ratio bridge does not foot."""


class EndpointMismatchError(FundingBridgeError):
    """Opening or closing assets or obligation differ from CH11 / CH12."""


class CrossBridgeMismatchError(FundingBridgeError):
    """A bridge line differs from the consumed asset or obligation bridge."""


class BasisMismatchError(FundingBridgeError):
    """Interest income on assets computed at a rate other than the obligation basis's discount rate."""


class BenefitCashAsymmetryError(FundingBridgeError):
    """Benefit or settlement cash shown on one side only, or in different amounts."""


class HiddenPlugError(FundingBridgeError):
    """A non-zero OTHER / balancing line in either bridge."""


class RatioNeutralityError(FundingBridgeError):
    """Benefits shown with no ratio effect although the plan is not exactly 100 per cent funded."""


class UndeclaredOrderError(FundingBridgeError):
    """A sequential ratio waterfall without a declared substitution order."""


class AssetCeilingError(FundingBridgeError):
    """A net defined benefit asset recognised above the asset ceiling."""


class CurrencyMismatchError(FundingBridgeError):
    """Amounts in different currencies added without translation."""


class InapplicableFundingBridgeError(FundingBridgeError):
    """No funded status exists (defined contribution)."""


# ------------------------------------------------------------------ helpers
def r2(x) -> D:
    return D(x).quantize(P, rounding=ROUND_HALF_UP)


def fr(x) -> F:
    return x if isinstance(x, F) else F(D(x))


def money(x) -> str:
    q = r2(x)
    s = f"{abs(q):,.2f}"
    return f"-{s}" if q < 0 else s


def pp(x: F, dp: int = 3) -> D:
    """A ratio difference (a Fraction) in percentage points, rounded half up."""
    with localcontext(CTX):
        return (D(x.numerator) * 100 / D(x.denominator)).quantize(D(1).scaleb(-dp), rounding=ROUND_HALF_UP)


def pct(x: F, dp: int = 2) -> D:
    return pp(x, dp)


# ------------------------------------------------------------------ context
@dataclass
class Ctx:
    fx: dict
    c11: ap.Ctx
    c12: ob.Ctx


def load(path: Path | None = None) -> Ctx:
    fx = json.loads((path or FIXTURE).read_text(encoding="utf-8"))
    c11, c12 = ap.load(), ob.load()
    if c11.fx["fixture_id"] != fx["consumes"]["ch11"]["fixture"] or c12.fx["fixture_id"] != fx["consumes"]["ch12"]["fixture"]:
        raise FundingBridgeError("consumed fixture id mismatch")
    return Ctx(fx, c11, c12)


def g(ctx: Ctx, r: D, d: str) -> D:
    """(1 + r)^tau - 1 from date d to the period end (the CH12 convention)."""
    return ob.growth(r, ob.tau(ctx.c12, d))


# ------------------------------------------------------------------ bridge objects
@dataclass
class Item:
    code: str
    a: D            # effect on assets
    l: D            # effect on obligation
    refs: list = field(default_factory=list)

    @property
    def s(self) -> D:
        return self.a - self.l


@dataclass
class FundingBridge:
    plan: str
    basis: str
    currency: str
    A0: D
    L0: D
    A1: D
    L1: D
    items: list
    asset_rate: D
    liability_rate: D
    meta: dict = field(default_factory=dict)

    def get(self, code: str) -> Item:
        for i in self.items:
            if i.code == code:
                return i
        return Item(code, ZERO, ZERO)

    @property
    def S0(self) -> D:
        return self.A0 - self.L0

    @property
    def S1(self) -> D:
        return self.A1 - self.L1

    @property
    def R0(self) -> F:
        return fr(self.A0) / fr(self.L0)

    @property
    def R1(self) -> F:
        return fr(self.A1) / fr(self.L1)

    @property
    def surplus_residual(self) -> D:
        return self.S1 - self.S0 - sum((i.s for i in self.items), ZERO)

    @property
    def asset_residual(self) -> D:
        return self.A1 - self.A0 - sum((i.a for i in self.items), ZERO)

    @property
    def liability_residual(self) -> D:
        return self.L1 - self.L0 - sum((i.l for i in self.items), ZERO)

    def money_table(self) -> list[tuple[str, D]]:
        return [("OPENING_SURPLUS", self.S0)] + [(i.code, i.s) for i in self.items] + [("CLOSING_SURPLUS", self.S1)]


# ------------------------------------------------------------------ asset side (CH11)
def asset_flows(ctx: Ctx, plan: str) -> list[dict]:
    """External asset flows with dates and funding-bridge line codes."""
    if plan == "PLAN_A":
        m = ctx.fx["asset_line_map"]
        led = {e["id"]: e for e in ctx.c11.fx["plan_a"]["ledger"]}
        out = []
        for d_, cat, amt, ref in ap.external_flows(ctx.c11).detail:
            out.append({"ref": ref, "date": d_, "amount": amt, "line": m[cat], "code": led[ref]["code"]})
        return out
    src = {"MLDB": ctx.c11.fx["mldb"], "AURELIA_AUK": ctx.c11.fx["aurelia"]["AUK"], "AURELIA_ACE": ctx.c11.fx["aurelia"]["ACE"]}[plan]
    m = {"SPONSOR_CONTRIBUTION": "CONTRIBUTIONS", "BENEFIT": "BENEFITS_PAID"}
    return [{"ref": f"{plan}-{f['category'][:3]}-{f['date']}", "date": f["date"], "amount": D(f["amount"]), "line": m[f["category"]], "code": f["category"]}
            for f in src["flows"]]


def asset_endpoints(ctx: Ctx, plan: str) -> tuple[D, D, D]:
    """Opening value, closing value and actual return (net of investment management costs) from CH11."""
    if plan == "PLAN_A":
        b = ap.asset_bridge(ctx.c11)
        return b["v0"], b["v1"], b["net_return"]
    if plan == "MLDB":
        m = ap.mldb(ctx.c11)
        return m["v0"], m["v1"], m["gain"]
    au = ap.aurelia(ctx.c11)
    k = {"AURELIA_AUK": "AUK", "AURELIA_ACE": "ACE_EUR"}[plan]
    return au[k]["v0"], au[k]["v1"], au[k]["gain"]


def interest_income_components(ctx: Ctx, A0: D, r: D, flows: list[dict]) -> dict:
    """IAS 19 para 125: interest income at the discount rate on opening assets, adjusted for contributions and
    benefit payments from their own dates (same compounding convention as the CH12 interest cost)."""
    with localcontext(CTX):
        c = {"on_opening": r * A0}
        for line in ("CONTRIBUTIONS", "ADMIN_EXPENSES", "BENEFITS_PAID", "SETTLEMENT_PAYMENT"):
            c["on_" + line.lower()] = sum((f["amount"] * g(ctx, r, f["date"]) for f in flows if f["line"] == line), ZERO)
        c["total_exact"] = sum(c.values(), ZERO)
        c["total"] = r2(c["total_exact"])
    return c


# ------------------------------------------------------------------ liability side (CH12)
def obligation_bridge(ctx: Ctx, plan: str, basis: str):
    if plan in ("PLAN_A", "MLDB"):
        return ob.build_bridge(ctx.c12, plan, basis)
    au = ob.aurelia(ctx.c12)
    return {"AURELIA_AUK": au["AUK"], "AURELIA_ACE": au["ACE_EUR"]}[plan]


def liability_rate(ctx: Ctx, plan: str, basis: str) -> D:
    if plan in ("PLAN_A", "MLDB"):
        return D(ob.plan_spec(ctx.c12, plan, basis)["discount_rate_opening"])
    return D(ctx.c12.fx["aurelia"][plan.split("_")[1]]["discount_rate_opening"])


# ------------------------------------------------------------------ build the funding bridge
def build(ctx: Ctx, plan: str = "PLAN_A", basis: str = "ACCOUNTING_IAS19", asset_rate: D | None = None) -> FundingBridge:
    if plan == "NB-DC":
        northbridge(ctx)
    if plan.startswith("AURELIA") and basis != "ACCOUNTING_IAS19":
        raise FundingBridgeError("Aurelia obligations exist on the IAS 19 basis only in CH12-1.0.0")
    lb = obligation_bridge(ctx, plan, basis)
    rl = liability_rate(ctx, plan, basis)
    ra = rl if asset_rate is None else D(asset_rate)
    A0, A1, ret = asset_endpoints(ctx, plan)
    flows = asset_flows(ctx, plan)
    ii = interest_income_components(ctx, A0, ra, flows)["total"]
    tot = lambda line: sum((f["amount"] for f in flows if f["line"] == line), ZERO)  # noqa: E731
    refs = lambda line: [f["ref"] for f in flows if f["line"] == line]  # noqa: E731
    L = lb.get
    items = [Item("NET_INTEREST", ii, L("INTEREST_COST")),
             Item("SERVICE_COST", ZERO, L("SERVICE_COST")),
             Item("CONTRIBUTIONS", tot("CONTRIBUTIONS"), ZERO, refs("CONTRIBUTIONS")),
             Item("ADMIN_EXPENSES", tot("ADMIN_EXPENSES"), ZERO, refs("ADMIN_EXPENSES")),
             Item("BENEFITS_PAID", tot("BENEFITS_PAID"), L("BENEFITS_PAID"), refs("BENEFITS_PAID")),
             Item("SETTLEMENT_PAYMENT", tot("SETTLEMENT_PAYMENT"), L("SETTLEMENT_PAYMENT"), refs("SETTLEMENT_PAYMENT")),
             Item("SETTLEMENT_GAIN_LOSS", ZERO, L("SETTLEMENT_GAIN_LOSS")),
             Item("PAST_SERVICE_COST", ZERO, L("PAST_SERVICE_COST")),
             Item("RETURN_ON_ASSETS_EXCESS", ret - ii, ZERO),
             Item("EXPERIENCE", ZERO, L("EXPERIENCE")),
             Item("DEMOGRAPHIC_ASSUMPTION", ZERO, L("DEMOGRAPHIC_ASSUMPTION")),
             Item("FINANCIAL_ASSUMPTION_DISCOUNT", ZERO, L("FINANCIAL_ASSUMPTION_DISCOUNT")),
             Item("FINANCIAL_ASSUMPTION_INFLATION", ZERO, L("FINANCIAL_ASSUMPTION_INFLATION")),
             Item("FX_TRANSLATION", ZERO, L("FX_TRANSLATION"))]
    fb = FundingBridge(plan, basis, lb.currency, A0, lb.opening, A1, lb.closing, items, ra, rl,
                       {"ch12_hash": ob.bridge_hash(lb), "actual_return": ret})
    if fb.asset_residual != 0 or fb.liability_residual != 0 or fb.surplus_residual != 0:
        raise SurplusResidualError(f"{plan} {basis}: residuals A {fb.asset_residual} L {fb.liability_residual} S {fb.surplus_residual}")
    return fb


def net_interest_components(ctx: Ctx, fb: FundingBridge) -> dict:
    """Split NET_INTEREST into its sources, exactly. Benefit interest cancels; only flows on one side remain."""
    r = fb.liability_rate
    flows = asset_flows(ctx, fb.plan)
    ii = interest_income_components(ctx, fb.A0, fb.asset_rate, flows)
    lb = obligation_bridge(ctx, fb.plan, fb.basis)
    spec = None if fb.plan.startswith("AURELIA") else ob.plan_spec(ctx.c12, fb.plan, fb.basis)
    pays = ob.plan_payments(ctx.c12, fb.plan) if spec else []
    st = spec.get("settlement") if spec else None
    settles = [{"ref": st["ledger_ref"], "date": st["date"], "cash": D(st["cash"]), "reserve": D(st["reserve_released"])}] if st else []
    pscs = [{"date": q["date"], "amount": D(q["amount"]), "label": q["label"]} for q in spec["past_service_cost"]] if spec else []
    sc = lb.get("SERVICE_COST")
    if spec is None:
        a = ctx.c12.fx["aurelia"][fb.plan.split("_")[1]]
        pays = [{"ref": f["ref"], "date": f["date"], "code": "PENSION", "cash": D(f["amount"]), "line": "BENEFITS_PAID"} for f in a["benefit_flows"]]
    ic = ob.interest_components(ctx.c12, fb.L0, r, sc, pays, settles, pscs)
    with localcontext(CTX):
        out = {"unwind_on_opening_surplus": ii["on_opening"] - ic["on_opening"],
               "on_service_cost": -ic["on_service_cost"],
               "on_contributions": ii["on_contributions"],
               "on_admin_expenses": ii["on_admin_expenses"],
               "on_benefits_assets": ii["on_benefits_paid"],
               "on_benefits_obligation": -(ic["forgone_on_pensions"] + ic["forgone_on_lump_sums"]),
               "on_settlement": ii["on_settlement_payment"] - ic["forgone_on_settlement_reserve"],
               "on_past_service_cost": -ic["on_past_service_cost"]}
        out["benefits_net"] = out["on_benefits_assets"] + out["on_benefits_obligation"]
        exact = sum((v for k, v in out.items() if k != "benefits_net"), ZERO)
        out["exact_total"] = exact
        out["pence_rounding"] = fb.get("NET_INTEREST").s - exact
        out["total"] = fb.get("NET_INTEREST").s
    return out


# ------------------------------------------------------------------ ratio attribution
def _vec(fb: FundingBridge, codes=None):
    codes = codes or [i.code for i in fb.items]
    return [(c, fr(fb.get(c).a), fr(fb.get(c).l)) for c in codes]


def sequential(fb: FundingBridge, order=None) -> dict:
    """Apply items one at a time in a declared order; each effect is the ratio after minus the ratio before."""
    if order is None:
        raise UndeclaredOrderError("a sequential ratio waterfall needs a declared substitution order")
    if sorted(order) != sorted(i.code for i in fb.items):
        raise UndeclaredOrderError("order must list every bridge item exactly once")
    A, L = fr(fb.A0), fr(fb.L0)
    prev, eff, path = A / L, {}, []
    for c in order:
        it = fb.get(c)
        A, L = A + fr(it.a), L + fr(it.l)
        now = A / L
        eff[c] = now - prev
        path.append((c, now))
        prev = now
    return {"method": "SEQUENTIAL", "order": list(order), "effects": eff, "path": path,
            "residual": fb.R1 - fb.R0 - sum(eff.values(), F(0))}


def opening_ratio(fb: FundingBridge) -> dict:
    """Exact additive identity: R1 - R0 = sum_k (a_k - R0 * l_k) / L1."""
    R0, L1 = fb.R0, fr(fb.L1)
    eff = {i.code: (fr(i.a) - R0 * fr(i.l)) / L1 for i in fb.items}
    return {"method": "OPENING_RATIO", "effects": eff, "residual": fb.R1 - fb.R0 - sum(eff.values(), F(0))}


_SHAPLEY_CACHE: dict = {}


def shapley(fb: FundingBridge) -> dict:
    """Average sequential effect over all orders, via the subset formula; null items (a = l = 0) get zero.
    Results are cached by the bridge's content hash (a pure function of the bridge)."""
    key = funding_hash(fb)
    if key not in _SHAPLEY_CACHE:
        _SHAPLEY_CACHE[key] = _shapley(fb)
    return copy.deepcopy(_SHAPLEY_CACHE[key])


def _shapley(fb: FundingBridge) -> dict:
    vec = _vec(fb)
    active = [(c, a, l) for c, a, l in vec if a != 0 or l != 0]
    n = len(active)
    A0, L0 = fr(fb.A0), fr(fb.L0)
    R0 = A0 / L0
    w = [F(math.factorial(k) * math.factorial(n - k - 1), math.factorial(n)) for k in range(n)]
    eff = {c: F(0) for c, _, _ in vec}
    lo = {c: None for c, _, _ in vec}
    hi = {c: None for c, _, _ in vec}
    for j, (cj, aj, lj) in enumerate(active):
        others = [x for i, x in enumerate(active) if i != j]
        tot = F(0)
        for k in range(n):
            for sub in itertools.combinations(others, k):
                sa = A0 + sum((x[1] for x in sub), F(0))
                sl = L0 + sum((x[2] for x in sub), F(0))
                m = (sa + aj) / (sl + lj) - sa / sl
                tot += w[k] * m
                lo[cj] = m if lo[cj] is None or m < lo[cj] else lo[cj]
                hi[cj] = m if hi[cj] is None or m > hi[cj] else hi[cj]
        eff[cj] = tot
    for c in eff:
        if lo[c] is None:
            lo[c] = hi[c] = F(0)
    return {"method": "SHAPLEY", "effects": eff, "min": lo, "max": hi,
            "residual": fb.R1 - fb.R0 - sum(eff.values(), F(0)), "active_items": n, "R0": R0}


def amount_denominator(fb: FundingBridge) -> dict:
    """TOC depth sequence: ratio change = amount effect + denominator effect, in an explicit substitution order."""
    A0, L0, A1, L1 = map(fr, (fb.A0, fb.L0, fb.A1, fb.L1))
    tot = A1 / L1 - A0 / L0
    af = {"amount": (A1 - A0) / L0, "denominator": A1 / L1 - A1 / L0}          # assets first
    lf = {"denominator": A0 / L1 - A0 / L0, "amount": (A1 - A0) / L1}          # obligation first
    return {"total": tot, "assets_first": af, "obligation_first": lf,
            "order_gap_amount": af["amount"] - lf["amount"],
            "assets_first_residual": tot - af["amount"] - af["denominator"],
            "obligation_first_residual": tot - lf["amount"] - lf["denominator"]}


def display(effects: dict, total: F, dp: int = 3) -> dict:
    """Largest-remainder display rounding so the displayed lines sum to the displayed total (disclosed)."""
    unit = F(1, 10 ** dp) / 100
    tgt = round_half_up(total / unit)
    floors = {c: math.floor(v / unit) for c, v in effects.items()}
    rem = {c: v / unit - floors[c] for c, v in effects.items()}
    short = tgt - sum(floors.values())
    order = sorted(effects, key=lambda c: (-rem[c], list(effects).index(c)))
    shown = dict(floors)
    adjusted = []
    for c in order[:max(short, 0)]:
        shown[c] += 1
    plain = {c: round_half_up(v / unit) for c, v in effects.items()}
    adjusted = [c for c in effects if shown[c] != plain[c]]
    q = D(1).scaleb(-dp)
    return {"lines": {c: D(shown[c]) * q for c in effects}, "total": D(tgt) * q, "adjusted": adjusted}


def round_half_up(x: F) -> int:
    return math.floor(x + F(1, 2))


# ------------------------------------------------------------------ equal cash payments (acceptance core)
def pay_both_sides(A, L, B) -> dict:
    A, L, B = fr(A), fr(L), fr(B)
    before, after = A / L, (A - B) / (L - B)
    return {"surplus_before": A - L, "surplus_after": (A - B) - (L - B), "ratio_before": before, "ratio_after": after,
            "change": after - before, "formula": -B * (1 - before) / (L - B),
            "direction": "falls" if A < L else "rises" if A > L else "unchanged"}


def benefit_leverage(ctx: Ctx, fb: FundingBridge) -> dict:
    """The ratio effect of the year's benefit cash (benefits paid plus settlement cash) at four positions."""
    B = -(fb.get("BENEFITS_PAID").a + fb.get("SETTLEMENT_PAYMENT").a)
    at_open = pay_both_sides(fb.A0, fb.L0, B)
    at_close = pay_both_sides(fb.A1 + B, fb.L1 + B, B)
    sh = shapley(fb)
    orr = opening_ratio(fb)
    seq = sequential(fb, LINE_ORDER)
    eff = lambda d: d["effects"]["BENEFITS_PAID"] + d["effects"]["SETTLEMENT_PAYMENT"]  # noqa: E731
    return {"cash": B, "money_effect": fb.get("BENEFITS_PAID").s + fb.get("SETTLEMENT_PAYMENT").s,
            "first": at_open["change"], "last": at_close["change"], "shapley": eff(sh), "opening_ratio": eff(orr),
            "sequential_declared": eff(seq), "ch04_check": fc.pay_benefit(fb.A0, fb.L0, B)["ratio_change"] == at_open["change"]}


def payment_effects(ctx: Ctx, fb: FundingBridge) -> dict:
    """Ratio effects at the opening position of one month's pensions, of benefits paid, of the transfer cash, of the
    settlement gain alone and of the transfer as cash plus gain (Session 13.6)."""
    A0, L0 = fr(fb.A0), fr(fb.L0)
    month = -max((f["amount"] for f in asset_flows(ctx, fb.plan) if f["code"] == "PENSION"), default=ZERO)
    bp, sp = -fb.get("BENEFITS_PAID").a, -fb.get("SETTLEMENT_PAYMENT").a
    gain = -fb.get("SETTLEMENT_GAIN_LOSS").l
    return {"one_month": pay_both_sides(A0, L0, month)["change"] if month else F(0),
            "benefits_paid": pay_both_sides(A0, L0, bp)["change"],
            "transfer_cash": pay_both_sides(A0, L0, sp)["change"] if sp else F(0),
            "settlement_gain_alone": A0 / (L0 - fr(gain)) - A0 / L0,
            "transfer_cash_plus_gain": (A0 - fr(sp)) / (L0 - fr(sp) - fr(gain)) - A0 / L0}


def basis_gap(ctx: Ctx, plan: str = "PLAN_A") -> dict:
    """Item-by-item explanation of the change in the gap between the IAS 19 surplus and the TP surplus."""
    ias, tp = build(ctx, plan, "ACCOUNTING_IAS19"), build(ctx, plan, "TECHNICAL_PROVISIONS")
    lines = {i.code: i.s - tp.get(i.code).s for i in ias.items if i.s != tp.get(i.code).s}
    return {"opening_gap": tp.L0 - ias.L0, "closing_gap": tp.L1 - ias.L1, "lines": lines,
            "residual": (tp.L1 - ias.L1) - (tp.L0 - ias.L0) - sum(lines.values(), ZERO)}


def point_values(fb: FundingBridge, amount=100000) -> dict:
    """Points of ratio from adding an amount to assets or removing it from the obligation, at opening and closing."""
    x = fr(amount)
    out = {}
    for k, A, L in (("opening", fr(fb.A0), fr(fb.L0)), ("closing", fr(fb.A1), fr(fb.L1))):
        out[k] = {"assets": x / L, "obligation": A / (L - x) - A / L}
    return out


def equal_cash_grid(ctx: Ctx) -> list[dict]:
    gcfg = ctx.fx["equal_cash_grid"]
    L, B = D(gcfg["obligation"]), D(gcfg["payment"])
    out = []
    for r in gcfg["ratios"]:
        A = L * D(r)
        p = pay_both_sides(A, L, B)
        out.append({"ratio": D(r), **p})
    return out


# ------------------------------------------------------------------ expected vs actual (analysis of surplus)
EXPECTED = ("NET_INTEREST", "SERVICE_COST", "CONTRIBUTIONS", "ADMIN_EXPENSES", "BENEFITS_PAID", "SETTLEMENT_PAYMENT",
            "SETTLEMENT_GAIN_LOSS", "PAST_SERVICE_COST")


def expected_vs_actual(fb: FundingBridge) -> dict:
    exp = fb.S0 + sum((fb.get(c).s for c in EXPECTED), ZERO)
    gains = {c: fb.get(c).s for c in LINE_ORDER if c not in EXPECTED}
    return {"expected_closing": exp, "actual_closing": fb.S1, "gain_loss": fb.S1 - exp, "by_source": gains,
            "residual": fb.S1 - exp - sum(gains.values(), ZERO),
            "funding_vs_accrual": fb.get("CONTRIBUTIONS").s + fb.get("SERVICE_COST").s + fb.get("ADMIN_EXPENSES").s}


# ------------------------------------------------------------------ asset ceiling (IAS 19 para 64; IFRIC 14)
def asset_ceiling(ctx: Ctx, fb: FundingBridge, scenario: str = "BASE_UNCONDITIONAL_REFUND", mfr_override=None) -> dict:
    """IAS 19 paras 8, 64, 126, 127(c); IFRIC 14 paras 11-12, 16-17, 20-22, 23-24. mfr_override replaces the annual
    minimum funding contribution for future service (what-if for Exercise 13.9)."""
    if fb.basis != "ACCOUNTING_IAS19":
        raise FundingBridgeError("the asset ceiling is an IAS 19 measurement; funding bases have no ceiling")
    cfg = ctx.fx["asset_ceiling"][fb.plan]
    sc = cfg["scenarios"][scenario]
    opening_effect = D(cfg["opening_effect"])
    interest_on_effect = r2(fb.liability_rate * opening_effect)
    surplus = fb.S1
    if surplus <= 0:
        ceiling, eb_reduction, kind = ZERO, ZERO, "NOT_APPLICABLE_DEFICIT"
    elif sc["refund_right"] == "UNCONDITIONAL":
        ceiling, eb_reduction, kind = surplus, None, "REFUND"
    else:
        rate = D(ctx.c12.fx["drift_study"]["flat_rate"])
        fsc, n = D(sc["entity_future_service_cost"]), int(sc["horizon_years"])
        mfr = D(sc["mfr_future_service_contribution"]) if mfr_override is None else D(mfr_override)
        with localcontext(CTX):
            eb = sum((max(fsc - mfr, ZERO) / (1 + rate) ** (D(t) + D("0.5")) for t in range(n)), ZERO)
        ceiling, eb_reduction, kind = r2(eb), r2(eb), "CONTRIBUTION_REDUCTION"
    effect = max(surplus - ceiling, ZERO) if surplus > 0 else ZERO
    recognised = surplus - effect
    para24 = r2(sum((D(x["amount"]) for x in sc.get("outstanding_past_service_mfr", [])), ZERO))
    return {"scenario": scenario, "kind": kind, "surplus": surplus, "ceiling": ceiling, "eb_reduction": eb_reduction,
            "effect_closing": effect, "effect_opening": opening_effect, "interest_on_effect": interest_on_effect,
            "remeasurement_of_effect": effect - opening_effect - interest_on_effect,
            "recognised_net_asset": recognised - para24, "para24_liability": para24,
            "gross_ratio": fb.R1}


# ------------------------------------------------------------------ institutions
def mldb(ctx: Ctx) -> dict:
    return {b: build(ctx, "MLDB", b) for b in ("ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS")}


def translate(ctx: Ctx, fb: FundingBridge) -> FundingBridge:
    """ACE (EUR) into GBP: asset lines at the CH12 policy rates; FX_TRANSLATION computed on each side."""
    fxs = ctx.c12.fx["aurelia"]["fx"]
    rates = {k: D(v) for k, v in fxs["rates"].items()}
    avg = D(fxs["average_rate"])
    o_rate, c_rate = rates[ctx.c12.fx["period"]["start"]], rates[ctx.c12.fx["period"]["end"]]
    lg = ob.translate(ctx.c12, obligation_bridge(ctx, fb.plan, fb.basis))
    flows = asset_flows(ctx, fb.plan)
    items = []
    with localcontext(CTX):
        for it in fb.items:
            c = it.code
            if c == "FX_TRANSLATION":
                continue
            if c == "NET_INTEREST":
                a = r2(it.a / avg)
            elif c in ("CONTRIBUTIONS", "BENEFITS_PAID", "SETTLEMENT_PAYMENT", "ADMIN_EXPENSES"):
                a = r2(sum((f["amount"] / rates[f["date"]] for f in flows if f["line"] == c), ZERO))
            else:
                a = r2(it.a / c_rate)
            lmap = {"NET_INTEREST": "INTEREST_COST"}.get(c, c)
            l = lg.get(lmap) if lmap in [x.code for x in lg.lines] else ZERO
            items.append(Item(c, a, l, list(it.refs)))
        A0, A1 = r2(fb.A0 / o_rate), r2(fb.A1 / c_rate)
        fxa = A1 - A0 - sum((i.a for i in items), ZERO)
        items.append(Item("FX_TRANSLATION", fxa, lg.get("FX_TRANSLATION")))
    out = FundingBridge(fb.plan, fb.basis, "GBP", A0, lg.opening, A1, lg.closing, items, fb.asset_rate, fb.liability_rate,
                        {"translated_from": "EUR", "rates": f"{o_rate} -> {c_rate}, average {avg}"})
    if out.surplus_residual != 0:
        raise SurplusResidualError(f"translated ACE residual {out.surplus_residual}")
    return out


def add(a: FundingBridge, b: FundingBridge) -> FundingBridge:
    if a.currency != b.currency:
        raise CurrencyMismatchError(f"refused: {a.plan} in {a.currency} + {b.plan} in {b.currency}; translate first")
    items = [Item(c, a.get(c).a + b.get(c).a, a.get(c).l + b.get(c).l) for c in LINE_ORDER]
    return FundingBridge("AURELIA_GROUP", a.basis, a.currency, a.A0 + b.A0, a.L0 + b.L0, a.A1 + b.A1, a.L1 + b.L1, items,
                         D(-1), D(-1), {"members": [a.plan, b.plan]})


def aurelia(ctx: Ctx) -> dict:
    auk = build(ctx, "AURELIA_AUK")
    ace = build(ctx, "AURELIA_ACE")
    ace_gbp = translate(ctx, ace)
    grp = add(auk, ace_gbp)
    return {"AUK": auk, "ACE_EUR": ace, "ACE_GBP": ace_gbp, "group": grp,
            "gross_surplus_closing": max(auk.S1, ZERO) + max(ace_gbp.S1, ZERO),
            "gross_deficit_closing": min(auk.S1, ZERO) + min(ace_gbp.S1, ZERO),
            "fx_on_surplus": ace_gbp.get("FX_TRANSLATION").s}


def northbridge(ctx: Ctx):
    raise InapplicableFundingBridgeError("INAPPLICABLE_DC_PLAN", ctx.fx["northbridge"]["rule"])


# ------------------------------------------------------------------ validation of a submitted funding bridge
@dataclass
class Submission:
    bridge: FundingBridge
    ratio_method: str = "SHAPLEY"
    order: list | None = None
    ratio_effects: dict | None = None      # Fraction effects as submitted; None = compute from method
    recognised_net_asset: D | None = None
    ceiling_scenario: str = "BASE_UNCONDITIONAL_REFUND"
    label: str = ""


def ratio_effects_for(sub: Submission) -> dict:
    if sub.ratio_effects is not None:
        return sub.ratio_effects
    fb = sub.bridge
    if sub.ratio_method == "SEQUENTIAL":
        return sequential(fb, sub.order)["effects"]
    if sub.ratio_method == "SHAPLEY":
        return shapley(fb)["effects"]
    if sub.ratio_method == "OPENING_RATIO":
        return opening_ratio(fb)["effects"]
    raise UndeclaredOrderError(f"unknown ratio method {sub.ratio_method}")


def validate(ctx: Ctx, sub: Submission, reference: FundingBridge | None = None) -> dict:
    fb = sub.bridge
    ref = reference or build(ctx, fb.plan, fb.basis)
    for k in ("A0", "L0", "A1", "L1"):
        if getattr(fb, k) != getattr(ref, k):
            raise EndpointMismatchError(f"{k}: submitted {money(getattr(fb, k))}, consumed {money(getattr(ref, k))}")
    if fb.asset_rate != fb.liability_rate:
        raise BasisMismatchError(f"interest income at {fb.asset_rate} but the {fb.basis} obligation is discounted at {fb.liability_rate}")
    for c in CASH_BOTH_SIDES:
        it = fb.get(c)
        if it.a != it.l or it.a != ref.get(c).a:
            raise BenefitCashAsymmetryError(f"{c}: assets {money(it.a)}, obligation {money(it.l)}, ledger {money(ref.get(c).a)}")
    for it in fb.items:
        if it.code in PLUG_CODES and (it.a != 0 or it.l != 0):
            raise HiddenPlugError(f"{it.code} carries {money(it.s)}: a funding bridge has no balancing line")
        if it.code not in PLUG_CODES:
            rf = ref.get(it.code)
            if (it.a, it.l) != (rf.a, rf.l):
                raise CrossBridgeMismatchError(f"{it.code}: submitted ({money(it.a)}, {money(it.l)}) vs consumed ({money(rf.a)}, {money(rf.l)})")
    if fb.surplus_residual != 0:
        raise SurplusResidualError(f"money residual {money(fb.surplus_residual)}")
    if sub.ratio_method == "SEQUENTIAL" and not sub.order:
        raise UndeclaredOrderError("sequential ratio waterfall submitted without its order")
    eff = ratio_effects_for(sub)
    for k, v in eff.items():
        if k in PLUG_CODES and v != 0:
            raise HiddenPlugError(f"ratio line {k} carries {pp(v)} pp")
    if fb.R0 != 1 and fb.get("BENEFITS_PAID").a != 0 and eff.get("BENEFITS_PAID", F(0)) == 0:
        raise RatioNeutralityError("benefits paid shown with no ratio effect although the plan is not 100 per cent funded")
    resid = fb.R1 - fb.R0 - sum(eff.values(), F(0))
    if resid != 0:
        raise RatioResidualError(f"ratio residual {pp(resid, 6)} pp")
    if sub.recognised_net_asset is not None and fb.basis == "ACCOUNTING_IAS19" and fb.plan in ctx.fx["asset_ceiling"]:
        ac = asset_ceiling(ctx, fb, sub.ceiling_scenario)
        if sub.recognised_net_asset != ac["recognised_net_asset"]:
            raise AssetCeilingError(f"recognised {money(sub.recognised_net_asset)}; ceiling test gives {money(ac['recognised_net_asset'])}")
    return {"status": "ACCEPTED", "money_residual": fb.surplus_residual, "ratio_residual": resid}


def naive_check(sub: Submission) -> bool:
    """What a residual-only reviewer checks: does the money bridge foot, and do the ratio lines sum to the change?"""
    fb = sub.bridge
    try:
        eff = ratio_effects_for(sub)
    except FundingBridgeError:
        return False
    return fb.surplus_residual == 0 and fb.R1 - fb.R0 - sum(eff.values(), F(0)) == 0


# ------------------------------------------------------------------ planted bugs
def bug_a_benefits_ratio_neutral(ctx: Ctx, basis: str = "ACCOUNTING_IAS19") -> dict:
    fb = build(ctx, "PLAN_A", basis)
    eff = dict(shapley(fb)["effects"])
    hidden = eff["BENEFITS_PAID"] + eff["SETTLEMENT_PAYMENT"]
    eff["BENEFITS_PAID"] = eff["SETTLEMENT_PAYMENT"] = F(0)
    eff["OTHER"] = hidden
    return {"effects": eff, "plug": hidden, "submission": Submission(fb, "SHAPLEY", ratio_effects=eff, label="bug a")}


def bug_b_mixed_basis(ctx: Ctx) -> dict:
    """IAS 19 obligation bridged with the technical-provisions expected return: the money bridge still foots."""
    tp_rate = liability_rate(ctx, "PLAN_A", "TECHNICAL_PROVISIONS")
    good = build(ctx, "PLAN_A", "ACCOUNTING_IAS19")
    bad = build(ctx, "PLAN_A", "ACCOUNTING_IAS19", asset_rate=tp_rate)
    d_ni = bad.get("NET_INTEREST").s - good.get("NET_INTEREST").s
    d_ex = bad.get("RETURN_ON_ASSETS_EXCESS").s - good.get("RETURN_ON_ASSETS_EXCESS").s
    return {"bridge": bad, "net_interest_delta": d_ni, "excess_return_delta": d_ex, "foots": bad.surplus_residual == 0,
            "submission": Submission(bad, "SHAPLEY", label="bug b")}


def bug_c_standalone_deltas(ctx: Ctx, basis: str = "ACCOUNTING_IAS19") -> dict:
    fb = build(ctx, "PLAN_A", basis)
    A0, L0 = fr(fb.A0), fr(fb.L0)
    raw = {i.code: (A0 + fr(i.a)) / (L0 + fr(i.l)) - A0 / L0 for i in fb.items}
    gap = fb.R1 - fb.R0 - sum(raw.values(), F(0))
    eff = dict(raw)
    eff["MARKET_MOVEMENTS"] = gap
    return {"raw": raw, "sum_raw": sum(raw.values(), F(0)), "gap": gap, "effects": eff,
            "submission": Submission(fb, "SHAPLEY", ratio_effects=eff, label="bug c")}


# ------------------------------------------------------------------ acceptance challenge
def _with(fb: FundingBridge, **changes) -> FundingBridge:
    nb = copy.deepcopy(fb)
    for code, (a, l) in changes.items():
        it = nb.get(code)
        if it in nb.items:
            it.a, it.l = D(a), D(l)
        else:
            nb.items.append(Item(code, D(a), D(l)))
    return nb


def scenarios(ctx: Ctx) -> list[dict]:
    ias = build(ctx, "PLAN_A", "ACCOUNTING_IAS19")
    tp = build(ctx, "PLAN_A", "TECHNICAL_PROVISIONS")
    bp = ias.get("BENEFITS_PAID").a
    ac_b = asset_ceiling(ctx, ias, "SENSITIVITY_NO_REFUND")
    asym = _with(ias, BENEFITS_PAID=(bp, 0), EXPERIENCE=(0, ias.get("EXPERIENCE").l + bp))
    wrong_end = copy.deepcopy(ias)
    wrong_end.L1 = tp.L1
    wrong_end.items = [Item(i.code, i.a, tp.get(i.code).l) for i in ias.items]
    wrong_end.items[0] = Item("NET_INTEREST", ias.get("NET_INTEREST").a, tp.get("NET_INTEREST").l)
    wrong_end = _with(wrong_end, OTHER=(0, (tp.L1 - tp.L0) - (wrong_end.L1 - wrong_end.L0) + (tp.L0 - ias.L0)))
    return [
        {"id": "S01", "label": "IAS 19 funding bridge, Shapley ratio attribution", "sub": Submission(ias, "SHAPLEY"), "expect": None},
        {"id": "S02", "label": "technical provisions funding bridge, declared sequential order", "sub": Submission(tp, "SEQUENTIAL", list(LINE_ORDER)), "expect": None},
        {"id": "S03", "label": "IAS 19, opening-ratio identity, recognised asset after the base ceiling test",
         "sub": Submission(ias, "OPENING_RATIO", recognised_net_asset=asset_ceiling(ctx, ias)["recognised_net_asset"]), "expect": None},
        {"id": "S04", "label": "bug a: benefits ratio-neutral, ratio residual in OTHER", "sub": bug_a_benefits_ratio_neutral(ctx)["submission"], "expect": "HiddenPlugError"},
        {"id": "S05", "label": "benefits ratio-neutral with the residual spread pro rata over the remeasurements",
         "sub": Submission(ias, "SHAPLEY", ratio_effects=_spread(ias)), "expect": "RatioNeutralityError"},
        {"id": "S06", "label": "bug b: IAS 19 obligation with the TP expected return", "sub": bug_b_mixed_basis(ctx)["submission"], "expect": "BasisMismatchError"},
        {"id": "S07", "label": "bug c: standalone ratio deltas with the gap as market movements", "sub": bug_c_standalone_deltas(ctx)["submission"], "expect": "HiddenPlugError"},
        {"id": "S08", "label": "benefits taken from assets only; obligation release booked in experience", "sub": Submission(asym, "SHAPLEY"), "expect": "BenefitCashAsymmetryError"},
        {"id": "S09", "label": "sequential waterfall with no declared order", "sub": Submission(ias, "SEQUENTIAL", None), "expect": "UndeclaredOrderError"},
        {"id": "S10", "label": "full surplus recognised although no refund right (IFRIC 14 sensitivity)",
         "sub": Submission(ias, "SHAPLEY", recognised_net_asset=ias.S1, ceiling_scenario="SENSITIVITY_NO_REFUND"), "expect": "AssetCeilingError"},
    ]


def _spread(fb: FundingBridge) -> dict:
    """Benefits set to zero and their Shapley effect spread over the four remeasurement lines pro rata (bridge foots)."""
    eff = dict(shapley(fb)["effects"])
    hidden = eff["BENEFITS_PAID"] + eff["SETTLEMENT_PAYMENT"]
    eff["BENEFITS_PAID"] = eff["SETTLEMENT_PAYMENT"] = F(0)
    rem = ("EXPERIENCE", "DEMOGRAPHIC_ASSUMPTION", "FINANCIAL_ASSUMPTION_DISCOUNT", "FINANCIAL_ASSUMPTION_INFLATION")
    base = sum((eff[c] for c in rem), F(0))
    for c in rem:
        eff[c] += hidden * eff[c] / base
    return eff


def acceptance_challenge(ctx: Ctx) -> dict:
    rows, correct, naive = [], 0, 0
    for s in scenarios(ctx):
        try:
            validate(ctx, s["sub"])
            got = None
        except FundingBridgeError as e:
            got = type(e).__name__
        ok = got == s["expect"]
        correct += ok
        nv = naive_check(s["sub"])
        naive += nv
        rows.append({"id": s["id"], "label": s["label"], "expect": s["expect"], "got": got, "ok": ok, "naive_passes": nv})
    grid = equal_cash_grid(ctx)
    grid_ok = all(x["surplus_before"] == x["surplus_after"] and x["change"] == x["formula"] and
                  ((x["change"] < 0) == (x["ratio"] < 1)) and ((x["change"] == 0) == (x["ratio"] == 1)) for x in grid)
    lev = {b: benefit_leverage(ctx, build(ctx, "PLAN_A", b)) for b in ("ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS")}
    lev_ok = all(v["money_effect"] == 0 and v["ch04_check"] for v in lev.values())
    return {"rows": rows, "correct": correct, "total": len(rows), "naive_passes": naive, "grid": grid, "grid_ok": grid_ok,
            "leverage": lev, "leverage_ok": lev_ok, "passed": correct == len(rows) and grid_ok and lev_ok}


# ------------------------------------------------------------------ hashes and summary
def funding_hash(fb: FundingBridge) -> str:
    payload = json.dumps({"fixture": "CH13-1.0.0", "plan": fb.plan, "basis": fb.basis, "currency": fb.currency,
                          "ends": [str(fb.A0), str(fb.L0), str(fb.A1), str(fb.L1)],
                          "items": [[i.code, str(i.a), str(i.l)] for i in fb.items]}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def summary(ctx: Ctx | None = None) -> dict:
    ctx = ctx or load()
    out = {}
    for b in ("ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS"):
        fb = build(ctx, "PLAN_A", b)
        sh = shapley(fb)
        out[b] = {"S0": fb.S0, "S1": fb.S1, "R0": pct(fb.R0), "R1": pct(fb.R1),
                  "money": [(c, money(v)) for c, v in fb.money_table()],
                  "ratio_shapley_pp": {c: pp(v) for c, v in sh["effects"].items()}, "hash": funding_hash(fb)[:16]}
    ac = acceptance_challenge(ctx)
    out["acceptance"] = f"{ac['correct']}/{ac['total']}"
    out["naive_passes"] = ac["naive_passes"]
    return out


def main(argv=None) -> int:
    s = summary()
    for b in ("ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS"):
        print(b, "funded ratio", s[b]["R0"], "->", s[b]["R1"], "hash", s[b]["hash"])
        for c, v in s[b]["money"]:
            print(f"  {c:<34}{v:>16}   {s[b]['ratio_shapley_pp'].get(c, '')}")
    print("acceptance", s["acceptance"], "naive passes", s["naive_passes"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
