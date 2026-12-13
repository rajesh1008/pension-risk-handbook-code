#!/usr/bin/env python3
"""Chapter 12 lab: the obligation bridge (fixture CH12-1.0.0, consuming CH10-1.0.0 and CH11-1.0.0).

The obligation bridge rolls a defined benefit obligation from 31 March 2025 to 31 March 2026, line by line:

  opening DBO
  + current service cost (nil for a plan closed to accrual)
  + interest cost (opening rate; full year on the opening DBO and service cost; less interest forgone on each
    benefit payment and settlement reserve from its own date; plus interest on past service cost from its date)
  - benefits paid (pensions and lump sums: cash, traced to the CH11 ledger)
  - settlement payment (cash paid on the transfer-out, traced to the CH11 ledger)
  + settlement gain/loss (cash paid minus liability extinguished)
  + past service cost / curtailment
  + experience (itemised OBSERVED_DATA items only)
  + demographic assumption change (exact revaluation of the closing data)
  + financial assumption change: discount, then inflation (exact revaluation)
  + FX translation (EUR plans presented in GBP only)
  = closing DBO, with a residual of exactly zero.

Acceptance challenge: benefits paid (216,300.00 for Plan A) are traced to the CH11 ledger and may never sit
inside an assumption or experience line. validate_bridge() raises MisclassifiedBridgeItemError when a remeasurement
or experience line differs from its independently derived value by benefit cash, UnreconciledBenefitOutflowError when
the benefit lines do not reproduce the ledger, and keeps settlement cash and the liability extinguished apart.

Planted bugs: (a) interest on the opening DBO alone; (b) benefits paid absorbed in the financial-assumption line so
the bridge still foots; (c) a linear, stale-duration roll-forward across a 3-year gap and a 100 bp move.

All amounts are SYNTHETIC. Decimal arithmetic, 50 significant digits; bridge lines rounded to pence (half up).
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal as D, Context, localcontext, ROUND_HALF_UP
from pathlib import Path

FIXTURE = Path(__file__).with_name("fixture_ch12.json")
ROOT = Path(__file__).resolve().parents[2]
CTX = Context(prec=50)
P = D("0.01")
ZERO, ONE = D(0), D(1)
BP = D("0.0001")
REMEASUREMENT = ("EXPERIENCE", "DEMOGRAPHIC_ASSUMPTION", "FINANCIAL_ASSUMPTION_DISCOUNT", "FINANCIAL_ASSUMPTION_INFLATION", "FX_TRANSLATION")
CASH_LINES = ("BENEFITS_PAID", "SETTLEMENT_PAYMENT")


class RollForwardError(Exception):
    """Base class for Chapter 12 errors."""


class BridgeResidualError(RollForwardError):
    pass


class ClosingMismatchError(RollForwardError):
    pass


class UnreconciledBenefitOutflowError(RollForwardError):
    pass


class MisclassifiedBridgeItemError(RollForwardError):
    pass


class InterestTimingError(RollForwardError):
    pass


class UnexplainedExperienceError(RollForwardError):
    pass


class ServiceCostOnClosedPlanError(RollForwardError):
    pass


class CurrencyMismatchError(RollForwardError):
    pass


class InapplicableBridgeError(RollForwardError):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


def r2(x: D) -> D:
    return x.quantize(P, rounding=ROUND_HALF_UP)


def money(x) -> str:
    x = r2(D(x))
    s = f"{abs(x):,.2f}"
    return f"-{s}" if x < 0 else s


# ------------------------------------------------------------------ context
@dataclass
class Ctx:
    fx: dict
    fx11: dict
    path: Path


def load(path: Path | None = None) -> Ctx:
    p = path or FIXTURE
    fx = json.loads(p.read_text(encoding="utf-8"))
    c11 = fx["consumes"]["ch11"]
    fx11 = json.loads((ROOT / c11["path"]).read_text(encoding="utf-8"))
    if fx11["fixture_id"] != c11["fixture"]:
        raise RollForwardError("consumed CH11 fixture id mismatch")
    fx10 = json.loads((ROOT / fx["consumes"]["ch10"]["path"]).read_text(encoding="utf-8"))
    if fx10["fixture_id"] != fx["consumes"]["ch10"]["fixture"]:
        raise RollForwardError("consumed CH10 fixture id mismatch")
    if fx10["valuation_date"] != fx["period"]["end"]:
        raise RollForwardError("CH10 valuation date must be the roll-forward end date")
    return Ctx(fx, fx11, p)


def tau(ctx: Ctx, d: str) -> D:
    """ACT/365F year fraction from d to the period end."""
    days = (date.fromisoformat(ctx.fx["period"]["end"]) - date.fromisoformat(d)).days
    if days < 0 or date.fromisoformat(d) <= date.fromisoformat(ctx.fx["period"]["start"]):
        raise RollForwardError(f"cash-flow date {d} outside the roll-forward period")
    return D(days) / D(365)


def growth(r: D, t: D) -> D:
    with localcontext(CTX):
        return (ONE + r) ** t - ONE


# ------------------------------------------------------------------ bridge objects
@dataclass
class Line:
    code: str
    amount: D
    label: str = ""
    items: list = field(default_factory=list)  # {"ref", "amount", "source"}


@dataclass
class Bridge:
    plan: str
    basis: str
    currency: str
    opening: D
    closing: D
    lines: list
    synthetic: bool = True

    def get(self, code: str) -> D:
        return sum((l.amount for l in self.lines if l.code == code), ZERO)

    def has(self, code: str) -> bool:
        return any(l.code == code for l in self.lines)

    @property
    def movements(self) -> D:
        return sum((l.amount for l in self.lines), ZERO)

    @property
    def residual(self) -> D:
        return self.closing - self.opening - self.movements

    def table(self) -> list[tuple[str, str]]:
        rows = [("OPENING", money(self.opening))]
        rows += [(l.code, money(l.amount)) for l in self.lines]
        rows.append(("CLOSING", money(self.closing)))
        return rows


# ------------------------------------------------------------------ benefits from the CH11 ledger
def ledger_benefits(ctx: Ctx) -> list[dict]:
    codes = ctx.fx["consumes"]["ch11"]["benefit_codes"]
    out = []
    for row in ctx.fx11["plan_a"]["ledger"]:
        if row["code"] in codes:
            out.append({"ref": row["id"], "date": row["date"], "code": row["code"], "cash": -D(row["amount"]), "line": codes[row["code"]]})
    return out


def plan_payments(ctx: Ctx, plan: str) -> list[dict]:
    if plan == "PLAN_A":
        return [b for b in ledger_benefits(ctx) if b["line"] == "BENEFITS_PAID"]
    if plan == "MLDB":
        return [{"ref": f["ref"], "date": f["date"], "code": "PENSION", "cash": D(f["amount"]), "line": "BENEFITS_PAID"} for f in ctx.fx["mldb"]["benefit_flows"]]
    raise RollForwardError(f"no payment source for {plan}")


def plan_spec(ctx: Ctx, plan: str, basis: str) -> dict:
    if plan == "NB-DC":
        northbridge(ctx)
    key = {"PLAN_A": "plan_a", "MLDB": "mldb"}.get(plan)
    if key is None:
        raise RollForwardError(f"unknown plan {plan}")
    return ctx.fx[key]["bases"][basis]


# ------------------------------------------------------------------ interest cost
def interest_components(ctx: Ctx, opening: D, r: D, sc: D, payments: list[dict], settlements: list[dict], pscs: list[dict],
                        convention: str = "EXACT") -> dict:
    """Interest cost by component. convention: EXACT (own dates), MID_YEAR (every flow at tau = 1/2), OPENING_ONLY (bug a)."""
    with localcontext(CTX):
        half = D(1) / D(2)
        t = (lambda d: half) if convention == "MID_YEAR" else (lambda d: tau(ctx, d))
        c = {"on_opening": r * opening, "on_service_cost": r * sc,
             "forgone_on_pensions": -sum((p["cash"] * growth(r, t(p["date"])) for p in payments if p["code"] == "PENSION"), ZERO),
             "forgone_on_lump_sums": -sum((p["cash"] * growth(r, t(p["date"])) for p in payments if p["code"] == "LUMPSUM"), ZERO),
             "forgone_on_settlement_reserve": -sum((s["reserve"] * growth(r, t(s["date"])) for s in settlements), ZERO),
             "on_past_service_cost": sum((q["amount"] * growth(r, t(q["date"])) for q in pscs), ZERO)}
        if convention == "OPENING_ONLY":
            c = {k: (v if k == "on_opening" else ZERO) for k, v in c.items()}
        c["total_exact"] = sum(c.values(), ZERO)
        c["total"] = r2(c["total_exact"])
        return c


# ------------------------------------------------------------------ build the bridge
def build_bridge(ctx: Ctx, plan: str = "PLAN_A", basis: str = "ACCOUNTING_IAS19", interest_convention: str = "EXACT") -> Bridge:
    s = plan_spec(ctx, plan, basis)
    status = ctx.fx["plan_a" if plan == "PLAN_A" else "mldb"]["status"]
    sc = D(s["service_cost"])
    if "closed to accrual" in status and sc != 0:
        raise ServiceCostOnClosedPlanError(f"{plan} is closed to accrual: current service cost must be nil, got {money(sc)}")
    o, r = D(s["opening_dbo"]), D(s["discount_rate_opening"])
    pays = plan_payments(ctx, plan)
    st = s.get("settlement")
    settles = [{"ref": st["ledger_ref"], "date": st["date"], "cash": D(st["cash"]), "reserve": D(st["reserve_released"])}] if st else []
    pscs = [{"date": q["date"], "amount": D(q["amount"]), "label": q["label"]} for q in s["past_service_cost"]]
    ic = interest_components(ctx, o, r, sc, pays, settles, pscs, interest_convention)
    lv = s["revaluation"]
    L0, L1, L2, L3 = (D(lv[k]) for k in ("L0_closing_data_opening_assumptions", "L1_after_demographic", "L2_after_discount", "L3_closing"))
    lines = [Line("SERVICE_COST", r2(sc), "current service cost (start of year, opening assumptions)"),
             Line("INTEREST_COST", ic["total"], f"opening rate {r * 100:.2f}%"),
             Line("BENEFITS_PAID", -sum((p["cash"] for p in pays), ZERO), "pensions and lump sums (cash)",
                  [{"ref": p["ref"], "amount": -p["cash"], "source": "LEDGER"} for p in pays])]
    for x in settles:
        lines.append(Line("SETTLEMENT_PAYMENT", -x["cash"], "cash paid on the transfer-out", [{"ref": x["ref"], "amount": -x["cash"], "source": "LEDGER"}]))
        lines.append(Line("SETTLEMENT_GAIN_LOSS", r2(x["cash"] - x["reserve"]), "cash paid minus liability extinguished",
                          [{"ref": x["ref"] + "-RESERVE", "amount": r2(x["cash"] - x["reserve"]), "source": "VALUATION"}]))
    lines.append(Line("PAST_SERVICE_COST", r2(sum((q["amount"] for q in pscs), ZERO)), "; ".join(q["label"] for q in pscs) or "none"))
    exp_items = [{"ref": i["code"], "amount": D(i["amount"]), "source": i["kind"]} for i in s["experience_items"]]
    lines += [Line("EXPERIENCE", sum((i["amount"] for i in exp_items), ZERO), "itemised observed-data experience", exp_items),
              Line("DEMOGRAPHIC_ASSUMPTION", L1 - L0, "exact revaluation: mortality basis change"),
              Line("FINANCIAL_ASSUMPTION_DISCOUNT", L2 - L1, "exact revaluation: discount curve change"),
              Line("FINANCIAL_ASSUMPTION_INFLATION", L3 - L2, "exact revaluation: inflation curve change")]
    closing = D(ctx.fx["consumes"]["ch10"]["closing"][plan][basis])
    if L3 != closing:
        raise ClosingMismatchError(f"revaluation closing {L3} differs from CH10 closing {closing}")
    cur = ctx.fx["plan_a" if plan == "PLAN_A" else "mldb"]["currency"]
    b = Bridge(plan, basis, cur, o, closing, lines)
    if interest_convention == "EXACT" and b.residual != 0:
        raise BridgeResidualError(f"{plan} {basis} residual {b.residual}")
    return b


def expected_closing(b: Bridge) -> D:
    """Expected DBO at the period end on opening assumptions: opening + every non-remeasurement line."""
    return b.opening + sum((l.amount for l in b.lines if l.code not in REMEASUREMENT), ZERO)


def revalue_live(ctx: Ctx, plan: str, basis: str) -> dict:
    """Recompute the four revaluation levels with the live CH10 pipeline (tests compare them with the fixture)."""
    sys.path.insert(0, str(ROOT / "code"))
    from ch10_measurement_bases import basis_crosswalk as bx  # noqa: E402
    from ch09_curves import curve_grid as cg  # noqa: E402
    c10 = bx.load()
    oa = ctx.fx["opening_assumptions"]
    nom, inf = cg.parallel(D(oa["nominal_shift"])), cg.parallel(D(oa["inflation_shift"]))
    s_new = bx.spec_of(c10, basis)
    s_old = dict(s_new)
    if oa["mortality"].get(basis):
        s_old["mortality"] = oa["mortality"][basis]
    vals = [bx.liability(c10, plan, s_old, nominal_shift=nom, inflation_shift=inf)["total"],
            bx.liability(c10, plan, s_new, nominal_shift=nom, inflation_shift=inf)["total"],
            bx.liability(c10, plan, s_new, inflation_shift=inf)["total"],
            bx.liability(c10, plan, s_new)["total"]]
    return dict(zip(("L0_closing_data_opening_assumptions", "L1_after_demographic", "L2_after_discount", "L3_closing"), [str(r2(v)) for v in vals]))


def alternative_order(ctx: Ctx, plan: str = "PLAN_A", basis: str = "ACCOUNTING_IAS19") -> dict:
    """Session 12.7: run financial steps first (discount, inflation) on the old mortality, then mortality."""
    sys.path.insert(0, str(ROOT / "code"))
    from ch10_measurement_bases import basis_crosswalk as bx  # noqa: E402
    from ch09_curves import curve_grid as cg  # noqa: E402
    c10 = bx.load()
    oa = ctx.fx["opening_assumptions"]
    nom, inf = cg.parallel(D(oa["nominal_shift"])), cg.parallel(D(oa["inflation_shift"]))
    s_new = bx.spec_of(c10, basis)
    s_old = dict(s_new)
    if oa["mortality"].get(basis):
        s_old["mortality"] = oa["mortality"][basis]
    a = [r2(bx.liability(c10, plan, s_old, nominal_shift=nom, inflation_shift=inf)["total"]),
         r2(bx.liability(c10, plan, s_old, inflation_shift=inf)["total"]),
         r2(bx.liability(c10, plan, s_old)["total"]),
         r2(bx.liability(c10, plan, s_new)["total"])]
    return {"FINANCIAL_ASSUMPTION_DISCOUNT": a[1] - a[0], "FINANCIAL_ASSUMPTION_INFLATION": a[2] - a[1],
            "DEMOGRAPHIC_ASSUMPTION": a[3] - a[2], "levels": a}


def demographic_by_status(ctx: Ctx, plan: str = "PLAN_A", basis: str = "ACCOUNTING_IAS19") -> dict:
    """Session 12.7 Table 12.9: the mortality change by member status (groups rounded separately)."""
    sys.path.insert(0, str(ROOT / "code"))
    from ch10_measurement_bases import basis_crosswalk as bx  # noqa: E402
    from ch09_curves import curve_grid as cg  # noqa: E402
    c10 = bx.load()
    oa = ctx.fx["opening_assumptions"]
    nom, inf = cg.parallel(D(oa["nominal_shift"])), cg.parallel(D(oa["inflation_shift"]))
    s_new = bx.spec_of(c10, basis)
    s_old = dict(s_new)
    s_old["mortality"] = oa["mortality"][basis]
    out = {}
    for st in ("ACTIVE", "DEFERRED", "RETIRED"):
        ms = [m for m in bx.plan_members(c10, plan) if m["status"] == st]
        x0 = r2(bx.liability(c10, plan, s_old, nominal_shift=nom, inflation_shift=inf, members=ms)["total"])
        x1 = r2(bx.liability(c10, plan, s_new, nominal_shift=nom, inflation_shift=inf, members=ms)["total"])
        out[st] = {"n": len(ms), "L0": x0, "L1": x1, "change": x1 - x0}
    return out


# ------------------------------------------------------------------ acceptance challenge: trace benefits
def _benefit_subset(ctx: Ctx, diff: D) -> list[str] | None:
    """Return ledger refs whose cash sums to |diff| (pension months, lump sum, transfer), or None."""
    led = ledger_benefits(ctx)
    pens = [b for b in led if b["code"] == "PENSION"]
    others = [b for b in led if b["code"] != "PENSION"]
    target = abs(diff)
    if target == 0:
        return None
    unit = pens[0]["cash"] if pens else None
    for mask in range(1 << len(others)):
        chosen = [o for i, o in enumerate(others) if mask >> i & 1]
        rest = target - sum((o["cash"] for o in chosen), ZERO)
        if rest < 0:
            continue
        if rest == 0:
            return [o["ref"] for o in chosen]
        if unit and rest % unit == 0 and rest / unit <= len(pens):
            n = int(rest / unit)
            return [p["ref"] for p in pens[:n]] + [o["ref"] for o in chosen]
    return None


def validate_bridge(ctx: Ctx, submitted: Bridge, reference: Bridge | None = None) -> dict:
    """Validate a submitted Plan A bridge against independently derived lines and the CH11 benefit ledger."""
    ref = reference or build_bridge(ctx, submitted.plan, submitted.basis)
    led = ledger_benefits(ctx) if submitted.plan == "PLAN_A" else plan_payments(ctx, submitted.plan)
    # 1. no ledger cash item may sit inside a remeasurement line
    for l in submitted.lines:
        if l.code in REMEASUREMENT and any(i.get("source") == "LEDGER" for i in l.items):
            raise MisclassifiedBridgeItemError(f"{l.code} carries ledger cash items: {[i['ref'] for i in l.items if i.get('source') == 'LEDGER']}")
    # 2. interest cost must be the date-weighted figure
    if submitted.get("INTEREST_COST") != ref.get("INTEREST_COST"):
        raise InterestTimingError(f"interest cost {money(submitted.get('INTEREST_COST'))} differs from the date-weighted {money(ref.get('INTEREST_COST'))}")
    # 3. a remeasurement that differs from its independent value by benefit cash is a misclassified outflow
    diffs = {code: submitted.get(code) - ref.get(code) for code in REMEASUREMENT}
    for code, diff in diffs.items():
        refs = _benefit_subset(ctx, diff) if submitted.plan == "PLAN_A" else None
        if refs is not None:
            raise MisclassifiedBridgeItemError(f"{code} differs from its independent value by {money(diff)}, which is benefit cash {refs}")
    # 4. settlement: the liability extinguished must be shown apart from the cash paid
    if ref.has("SETTLEMENT_GAIN_LOSS") and submitted.get("SETTLEMENT_GAIN_LOSS") != ref.get("SETTLEMENT_GAIN_LOSS"):
        g = submitted.get("SETTLEMENT_GAIN_LOSS")
        if g == ref.get("SETTLEMENT_GAIN_LOSS") + ref.get("SETTLEMENT_PAYMENT"):
            raise MisclassifiedBridgeItemError(f"settlement cash {money(-ref.get('SETTLEMENT_PAYMENT'))} netted with the liability extinguished on one line ({money(g)}); show SETTLEMENT_PAYMENT and SETTLEMENT_GAIN_LOSS separately")
        raise MisclassifiedBridgeItemError(f"settlement gain/loss {money(ref.get('SETTLEMENT_GAIN_LOSS'))} not separated: submitted {money(g)}")
    # 5. any other remeasurement difference
    for code, diff in diffs.items():
        if diff == 0:
            continue
        if code == "EXPERIENCE":
            raise UnexplainedExperienceError(f"EXPERIENCE {money(submitted.get(code))} differs from the itemised observed-data total {money(ref.get(code))} by {money(diff)}")
        raise MisclassifiedBridgeItemError(f"{code} {money(submitted.get(code))} differs from the exact revaluation {money(ref.get(code))} by {money(diff)}")
    # 6. benefit lines reproduce the ledger, line by line
    for code in CASH_LINES:
        want = -sum((b["cash"] for b in led if b["line"] == code), ZERO)
        if submitted.get(code) != want:
            raise UnreconciledBenefitOutflowError(f"{code} {money(submitted.get(code))} does not reproduce the ledger {money(want)} (difference {money(submitted.get(code) - want)})")
    # 7. zero residual
    if submitted.residual != 0:
        raise BridgeResidualError(f"residual {money(submitted.residual)}")
    return trace_benefits(ctx, submitted)


def trace_benefits(ctx: Ctx, b: Bridge) -> dict:
    led = ledger_benefits(ctx)
    rows, total = [], ZERO
    for x in led:
        line = next((l.code for l in b.lines if any(i["ref"] == x["ref"] for i in l.items)), None)
        rows.append({"ref": x["ref"], "date": x["date"], "code": x["code"], "cash": x["cash"], "bridge_line": line})
        total += x["cash"]
    by = {}
    for r in rows:
        by[r["bridge_line"]] = by.get(r["bridge_line"], ZERO) + r["cash"]
    return {"rows": rows, "ledger_total": total, "by_line": by, "untraced": [r["ref"] for r in rows if r["bridge_line"] is None],
            "in_remeasurement": [r["ref"] for r in rows if r["bridge_line"] in REMEASUREMENT],
            "control_total": D(ctx.fx["consumes"]["ch11"]["control_total"])}


def _mutate(b: Bridge, moves: dict, drop_items: tuple = ()) -> Bridge:
    nb = copy.deepcopy(b)
    for l in nb.lines:
        if l.code in moves:
            l.amount += moves[l.code]
        if l.code in drop_items:
            l.items = []
    nb.lines = [l for l in nb.lines if not (l.code in moves and moves[l.code] == "DROP")]
    return nb


def scenarios(ctx: Ctx) -> list[dict]:
    a = build_bridge(ctx, "PLAN_A", "ACCOUNTING_IAS19")
    tp = build_bridge(ctx, "PLAN_A", "TECHNICAL_PROVISIONS")
    B, S, G = a.get("BENEFITS_PAID"), a.get("SETTLEMENT_PAYMENT"), a.get("SETTLEMENT_GAIN_LOSS")
    out = []

    def add(code, label, bridge, ref=a):
        out.append({"id": code, "label": label, "bridge": bridge, "reference": ref})

    add("S01", "correct IAS 19 bridge", a)
    add("S02", "correct technical provisions bridge", tp, tp)
    add("S03", "benefits and transfer omitted; bridge left unbalanced", _mutate(a, {"BENEFITS_PAID": -B, "SETTLEMENT_PAYMENT": -S}, ("BENEFITS_PAID", "SETTLEMENT_PAYMENT")))
    add("S04", "all 216,300.00 of outflows booked in the discount-rate remeasurement (bug b)",
        _mutate(a, {"BENEFITS_PAID": -B, "SETTLEMENT_PAYMENT": -S, "FINANCIAL_ASSUMPTION_DISCOUNT": B + S}, ("BENEFITS_PAID", "SETTLEMENT_PAYMENT")))
    add("S05", "all 216,300.00 of outflows booked as experience", _mutate(a, {"BENEFITS_PAID": -B, "SETTLEMENT_PAYMENT": -S, "EXPERIENCE": B + S}, ("BENEFITS_PAID", "SETTLEMENT_PAYMENT")))
    add("S06", "lump sum booked as a demographic (exit) assumption change", _mutate(a, {"BENEFITS_PAID": D(60000), "DEMOGRAPHIC_ASSUMPTION": D(-60000)}))
    netted = _mutate(a, {"SETTLEMENT_PAYMENT": -S, "SETTLEMENT_GAIN_LOSS": S}, ("SETTLEMENT_PAYMENT",))
    add("S07", "transfer cash and liability extinguished netted on one settlement line", netted)
    add("S08", "settlement gain moved into experience", _mutate(a, {"SETTLEMENT_GAIN_LOSS": -G, "EXPERIENCE": G}))
    add("S09", "pensions counted twice and offset in experience", _mutate(a, {"BENEFITS_PAID": D(-111300), "EXPERIENCE": D(111300)}))
    add("S10", "March pensions payroll missing; no plug", _mutate(a, {"BENEFITS_PAID": D(9275)}))
    return out


def acceptance_challenge(ctx: Ctx) -> dict:
    res = []
    for s in scenarios(ctx):
        b = s["bridge"]
        rec = {"id": s["id"], "label": s["label"], "residual": b.residual, "naive_passes": b.residual == 0}
        try:
            t = validate_bridge(ctx, b, s["reference"])
            rec.update(status="PASS", traced=t["ledger_total"], by_line=t["by_line"])
        except RollForwardError as e:
            rec.update(status="BLOCKED", error=type(e).__name__, message=str(e))
        res.append(rec)
    expected_pass = {"S01", "S02"}
    ok = sum(1 for r in res if (r["status"] == "PASS") == (r["id"] in expected_pass))
    return {"scenarios": res, "correct": ok, "total": len(res), "naive_passes": sum(1 for r in res if r["naive_passes"]),
            "blocked": sum(1 for r in res if r["status"] == "BLOCKED")}


# ------------------------------------------------------------------ approximate roll-forward (the actual year)
def approximate_roll_forward(ctx: Ctx, plan: str = "PLAN_A", basis: str = "ACCOUNTING_IAS19") -> dict:
    b = build_bridge(ctx, plan, basis)
    lv = plan_spec(ctx, plan, basis)["revaluation"]
    oa = ctx.fx["opening_assumptions"]
    with localcontext(CTX):
        dn_bp = -D(oa["nominal_shift"]) / BP   # +40: closing rates higher
        di_bp = -D(oa["inflation_shift"]) / BP  # -10: closing inflation lower
        pv01, ie01 = D(lv["pv01_opening_assumptions"]), D(lv["ie01_opening_assumptions"])
        up, dn, c0 = D(lv["convexity_bump_up"]), D(lv["convexity_bump_dn"]), D(lv["centre"])
        gamma = (up + dn - 2 * c0)  # second difference per bp^2 (pounds)
        exp_close = expected_closing(b)
        lin = -pv01 * dn_bp + ie01 * di_bp
        conv = gamma * dn_bp * dn_bp / 2
        approx_lin, approx_conv = exp_close + lin, exp_close + lin + conv
        exact_fin = b.get("FINANCIAL_ASSUMPTION_DISCOUNT") + b.get("FINANCIAL_ASSUMPTION_INFLATION")
        return {"expected_closing": exp_close, "nominal_move_bp": dn_bp, "inflation_move_bp": di_bp,
                "pv01": pv01, "ie01": ie01, "linear_financial": r2(lin), "convexity_term": r2(conv),
                "approx_linear": r2(approx_lin), "approx_with_convexity": r2(approx_conv), "exact_closing": b.closing,
                "exact_financial": exact_fin, "gap_linear": b.closing - r2(approx_lin), "gap_convexity": b.closing - r2(approx_conv),
                "gap_parts": {"experience": b.get("EXPERIENCE"), "demographic": b.get("DEMOGRAPHIC_ASSUMPTION"),
                              "financial_nonlinearity_linear": exact_fin - r2(lin), "financial_nonlinearity_convexity": exact_fin - r2(lin) - r2(conv)}}


# ------------------------------------------------------------------ drift study (flat rate, 1-3 years)
def _cf(ctx: Ctx) -> list[tuple[int, D]]:
    return sorted((int(k), D(v)) for k, v in ctx.fx["drift_study"]["cash_flows"].items())


def pv_flat(cf, r: D, k: int = 0) -> D:
    with localcontext(CTX):
        v = ONE / (ONE + r)
        return sum((a * v ** (t - k) for t, a in cf if t >= k), ZERO)


def dur_conv(cf, r: D, k: int = 0) -> tuple[D, D]:
    with localcontext(CTX):
        v = ONE / (ONE + r)
        pv = pv_flat(cf, r, k)
        d = sum(((t - k) * a * v ** (t - k + 1) for t, a in cf if t >= k), ZERO) / pv
        c = sum(((t - k) * (t - k + 1) * a * v ** (t - k + 2) for t, a in cf if t >= k), ZERO) / pv
        return d, c


def drift_study(ctx: Ctx) -> dict:
    ds = ctx.fx["drift_study"]
    cf, r, delta = _cf(ctx), D(ds["flat_rate"]), D(ds["demographic_drift_per_year"])
    L0 = pv_flat(cf, r)
    D0, C0 = dur_conv(cf, r)
    rows = []
    with localcontext(CTX):
        for k in ds["years"]:
            paid = sum((a * (ONE + r) ** (k - t) for t, a in cf if t < k), ZERO)
            expected = L0 * (ONE + r) ** k - paid
            Dk, Ck = dur_conv(cf, r, k)
            for bp in ds["rate_moves_bp"]:
                dlt = D(bp) * BP
                exact_rate = pv_flat(cf, r + dlt, k)
                exact = exact_rate * (ONE + delta) ** k
                lin = expected * (ONE - D0 * dlt)
                dc = expected * (ONE - D0 * dlt + C0 * dlt * dlt / 2)
                fresh = expected * (ONE - Dk * dlt + Ck * dlt * dlt / 2)
                rows.append({"years": k, "bp": bp, "expected": expected, "exact_rate_only": exact_rate, "exact": exact,
                             "linear_stale": lin, "dc_stale": dc, "dc_refreshed": fresh, "D_k": Dk, "C_k": Ck,
                             "err_linear": lin - exact, "err_dc_stale": dc - exact, "err_dc_refreshed": fresh - exact,
                             "err_linear_pct": (lin - exact) / exact * 100, "err_dc_refreshed_pct": (fresh - exact) / exact * 100,
                             "method_err_linear": lin - exact_rate, "method_err_dc_stale": dc - exact_rate, "method_err_dc_refreshed": fresh - exact_rate,
                             "demographic_part": exact - exact_rate,
                             "sensitivity_age_years": {"linear_stale": k, "dc_stale": k, "dc_refreshed": 0},
                             "labels": {"linear_stale": "STALE_SENSITIVITY", "dc_stale": "STALE_SENSITIVITY",
                                        "dc_refreshed": "REFRESHED_SENSITIVITY"}})
    return {"L0": L0, "D0": D0, "C0": C0, "rate": r, "rows": rows}


# ------------------------------------------------------------------ planted bugs
def bug_a_interest_opening_only(ctx: Ctx, plan: str = "PLAN_A", basis: str = "ACCOUNTING_IAS19") -> dict:
    good = build_bridge(ctx, plan, basis)
    bad = build_bridge(ctx, plan, basis, interest_convention="OPENING_ONLY")
    delta = bad.get("INTEREST_COST") - good.get("INTEREST_COST")
    plugged = _mutate(bad, {"EXPERIENCE": -delta})
    try:
        validate_bridge(ctx, plugged, good)
        caught = None
    except RollForwardError as e:
        caught = type(e).__name__
    mid = build_bridge(ctx, plan, basis, interest_convention="MID_YEAR")
    return {"correct": good.get("INTEREST_COST"), "buggy": bad.get("INTEREST_COST"), "delta": delta,
            "plugged_experience": plugged.get("EXPERIENCE"), "plugged_residual": plugged.residual, "caught_by": caught,
            "mid_year": mid.get("INTEREST_COST"), "mid_year_delta": mid.get("INTEREST_COST") - good.get("INTEREST_COST")}


def bug_b_benefits_in_financial(ctx: Ctx) -> dict:
    s = next(x for x in scenarios(ctx) if x["id"] == "S04")
    good = s["reference"]
    try:
        validate_bridge(ctx, s["bridge"], good)
        caught = None
    except RollForwardError as e:
        caught = type(e).__name__
    return {"residual": s["bridge"].residual, "reported_discount": s["bridge"].get("FINANCIAL_ASSUMPTION_DISCOUNT"),
            "true_discount": good.get("FINANCIAL_ASSUMPTION_DISCOUNT"), "hidden": good.get("BENEFITS_PAID") + good.get("SETTLEMENT_PAYMENT"),
            "caught_by": caught}


def bug_c_linear_roll_forward(ctx: Ctx) -> dict:
    d = drift_study(ctx)
    row = next(x for x in d["rows"] if x["years"] == 3 and x["bp"] == 100)
    return {"row": row, "error": row["err_linear"], "error_pct": row["err_linear_pct"], "refreshed_error": row["err_dc_refreshed"]}


# ------------------------------------------------------------------ institutions
def mldb(ctx: Ctx) -> dict:
    return {b: build_bridge(ctx, "MLDB", b) for b in ("ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS")}


def aurelia_local(ctx: Ctx, code: str) -> Bridge:
    a = ctx.fx["aurelia"][code]
    o, r, sc = D(a["opening_dbo"]), D(a["discount_rate_opening"]), D(a["service_cost"])
    pays = [{"ref": f["ref"], "date": f["date"], "code": "PENSION", "cash": D(f["amount"]), "line": "BENEFITS_PAID"} for f in a["benefit_flows"]]
    ic = interest_components(ctx, o, r, sc, pays, [], [])
    lines = [Line("SERVICE_COST", r2(sc)), Line("INTEREST_COST", ic["total"]),
             Line("BENEFITS_PAID", -sum((p["cash"] for p in pays), ZERO), "", [{"ref": p["ref"], "amount": -p["cash"], "source": "LEDGER"} for p in pays]),
             Line("PAST_SERVICE_COST", ZERO),
             Line("EXPERIENCE", sum((D(i["amount"]) for i in a["experience_items"]), ZERO)),
             Line("DEMOGRAPHIC_ASSUMPTION", D(a["demographic"])), Line("FINANCIAL_ASSUMPTION_DISCOUNT", D(a["financial"]))]
    b = Bridge("AURELIA_" + code, "ACCOUNTING_IAS19", a["currency"], o, D(a["closing_dbo"]), lines)
    if b.residual != 0:
        raise BridgeResidualError(f"Aurelia {code} residual {b.residual}")
    return b


def translate(ctx: Ctx, b: Bridge) -> Bridge:
    """Present a EUR bridge in GBP: each line at its policy rate, then an explicit FX_TRANSLATION line."""
    fxs = ctx.fx["aurelia"]["fx"]
    rates = {k: D(v) for k, v in fxs["rates"].items()}
    avg = D(fxs["average_rate"])
    o_rate, c_rate = rates[ctx.fx["period"]["start"]], rates[ctx.fx["period"]["end"]]
    with localcontext(CTX):
        lines = []
        for l in b.lines:
            if l.code == "BENEFITS_PAID":
                amt = sum((i["amount"] / rates[next(f["date"] for f in ctx.fx["aurelia"]["ACE"]["benefit_flows"] if f["ref"] == i["ref"])] for i in l.items), ZERO)
            elif l.code in ("SERVICE_COST", "INTEREST_COST"):
                amt = l.amount / avg
            else:
                amt = l.amount / c_rate
            lines.append(Line(l.code, r2(amt), l.label, copy.deepcopy(l.items)))
        opening, closing = r2(b.opening / o_rate), r2(b.closing / c_rate)
        fxl = closing - opening - sum((l.amount for l in lines), ZERO)
        lines.append(Line("FX_TRANSLATION", fxl, f"EUR/GBP {o_rate} -> {c_rate}"))
    return Bridge(b.plan, b.basis, "GBP", opening, closing, lines)


def add_bridges(a: Bridge, b: Bridge) -> dict:
    if a.currency != b.currency:
        raise CurrencyMismatchError(f"refused: {a.plan} in {a.currency} + {b.plan} in {b.currency}; translate first and show FX_TRANSLATION")
    codes = []
    for l in a.lines + b.lines:
        if l.code not in codes:
            codes.append(l.code)
    return {"currency": a.currency, "opening": a.opening + b.opening, "closing": a.closing + b.closing,
            "lines": {c: a.get(c) + b.get(c) for c in codes}, "residual": a.residual + b.residual}


def aurelia(ctx: Ctx) -> dict:
    auk, ace = aurelia_local(ctx, "AUK"), aurelia_local(ctx, "ACE")
    ace_gbp = translate(ctx, ace)
    return {"AUK": auk, "ACE_EUR": ace, "ACE_GBP": ace_gbp, "group": add_bridges(auk, ace_gbp)}


def northbridge(ctx: Ctx):
    raise InapplicableBridgeError("INAPPLICABLE_DC_PLAN", "Northbridge NB-DC is defined contribution: no obligation to roll forward; members' pots are valued at unit prices (Chapter 11)")


def bridge_hash(b: Bridge) -> str:
    """SHA-256 over fixture id, plan, basis, currency and each line's code and amount: the identifier Chapter 13 consumes."""
    payload = json.dumps({"fixture": "CH12-1.0.0", "plan": b.plan, "basis": b.basis, "currency": b.currency,
                          "lines": [[l.code, str(l.amount)] for l in b.lines]}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

# ------------------------------------------------------------------ summary
def summary(ctx: Ctx | None = None) -> dict:
    ctx = ctx or load()
    a = build_bridge(ctx, "PLAN_A", "ACCOUNTING_IAS19")
    t = build_bridge(ctx, "PLAN_A", "TECHNICAL_PROVISIONS")
    ac = acceptance_challenge(ctx)
    return {"ias19": a.table(), "tp": t.table(), "trace": money(trace_benefits(ctx, a)["ledger_total"]),
            "acceptance": f"{ac['correct']}/{ac['total']}", "naive_passes": ac["naive_passes"]}


def main(argv=None) -> int:
    ctx = load()
    s = summary(ctx)
    for k in ("ias19", "tp"):
        print(k)
        for code, amt in s[k]:
            print(f"  {code:<32}{amt:>16}")
    print("benefits traced", s["trace"], "acceptance", s["acceptance"], "naive passes", s["naive_passes"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
