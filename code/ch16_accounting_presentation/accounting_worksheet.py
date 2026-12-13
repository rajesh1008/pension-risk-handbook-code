"""Chapter 16 lab - Accounting presentation: the accounting worksheet.

The engine turns the pinned CH13 funded-status bridges into a sponsor's accounting worksheet: the IAS 19 statement of
financial position, profit or loss and other comprehensive income for FY2025/26 (1 April 2025 to 31 March 2026), the
IFRIC 14 asset ceiling and minimum-funding liability, the IAS 19 disclosure reconciliations, sensitivity table and
maturity profile, journals, a side-by-side US GAAP (ASC 715) worksheet for the same economic year with a bridge
between the two charges, an FRS 102 Section 28 copy for the sponsor's individual accounts, Aurelia Holdings' EUR plan
translated under IAS 21 with a separate translation reserve, the Mercia Legacy DB Plan's IFRIC 14 para 24 case and the
Northbridge DC refusal. A strict gate ties every line to its basis, reporting period, measurement date, currency and
status, and refuses a worksheet that mixes them.

All inputs are SYNTHETIC (fixture CH16-1.0.0). Python 3.13 standard library only.
"""
from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_HALF_UP, getcontext
from pathlib import Path

getcontext().prec = 50
HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture_ch16.json"
CODE = HERE.parent
ZERO, ONE = D(0), D(1)
CENT = D("0.01")

ACCOUNTING_BASES = ("IAS_19", "ASC_715", "FRS_102_S28", "IAS_19_DC")
IFRS_LIKE = ("IAS_19", "FRS_102_S28")
STATEMENTS = ("BS", "PL", "OCI", "CTR", "CASH", "AOCI")
# code -> (statement, bases on which the code may appear)
CODES = {
    "OPENING_NET": ("BS", ACCOUNTING_BASES),
    "CLOSING_NET": ("BS", ACCOUNTING_BASES),
    "CLOSING_PLAN_ASSETS": ("BS", ("IAS_19", "ASC_715", "FRS_102_S28")),
    "CLOSING_DBO": ("BS", ("IAS_19", "ASC_715", "FRS_102_S28")),
    "CLOSING_CEILING_EFFECT": ("BS", IFRS_LIKE),
    "CLOSING_IFRIC14_P24_LIABILITY": ("BS", ("IAS_19",)),
    "CLOSING_NET_OFFSET": ("BS", ACCOUNTING_BASES),
    "CURRENT_SERVICE_COST_NET": ("PL", IFRS_LIKE),
    "PAST_SERVICE_COST_AND_SETTLEMENT": ("PL", IFRS_LIKE),
    "ADMINISTRATION_COSTS": ("PL", IFRS_LIKE),
    "NET_INTEREST": ("PL", IFRS_LIKE),
    "INTEREST_ON_CEILING_EFFECT": ("PL", IFRS_LIKE),
    "RETURN_ON_ASSETS_EXCL_INTEREST": ("OCI", IFRS_LIKE),
    "ACTUARIAL_DEMOGRAPHIC": ("OCI", IFRS_LIKE),
    "ACTUARIAL_FINANCIAL": ("OCI", IFRS_LIKE),
    "ACTUARIAL_EXPERIENCE": ("OCI", IFRS_LIKE),
    "CEILING_CHANGE_EXCL_INTEREST": ("OCI", IFRS_LIKE),
    "IFRIC14_P24_CHANGE": ("OCI", ("IAS_19",)),
    "TRANSLATION_DIFFERENCE": ("CTR", ("IAS_19", "FRS_102_S28", "ASC_715")),
    "SERVICE_COST": ("PL", ("ASC_715",)),
    "INTEREST_COST": ("PL", ("ASC_715",)),
    "EXPECTED_RETURN": ("PL", ("ASC_715",)),
    "AMORTISATION_NET_LOSS": ("PL", ("ASC_715",)),
    "NET_GAIN_LOSS_ARISING": ("OCI", ("ASC_715",)),
    "AMORTISATION_RECLASSIFIED": ("OCI", ("ASC_715",)),
    "EMPLOYER_CONTRIBUTIONS": ("CASH", ("IAS_19", "ASC_715", "FRS_102_S28")),
    "DC_EXPENSE": ("PL", ("IAS_19_DC",)),
    "DC_CONTRIBUTIONS_PAID": ("CASH", ("IAS_19_DC",)),
    "TP_DEFICIT": ("BS", ()),
    "DASHBOARD_OBLIGATION_ESTIMATE": ("BS", ()),
}
REMEASUREMENTS = ("RETURN_ON_ASSETS_EXCL_INTEREST", "ACTUARIAL_DEMOGRAPHIC", "ACTUARIAL_FINANCIAL", "ACTUARIAL_EXPERIENCE",
                  "CEILING_CHANGE_EXCL_INTEREST", "IFRIC14_P24_CHANGE")
MOVEMENT_STATEMENTS = ("PL", "OCI", "CTR", "CASH")
REFUSAL_CODES = ("INAPPLICABLE_DC_PLAN", "MISSING_LABEL", "UNLABELLED_COMPARATIVE", "MIXED_BASIS", "PERIOD_MISMATCH",
                 "CURRENCY_MISMATCH", "ESTIMATE_AS_MEASUREMENT", "REMEASUREMENT_IN_PROFIT_OR_LOSS", "STATEMENT_MISMATCH",
                 "MISSING_TRANSLATION_RESERVE", "OFFSET_WITHOUT_RIGHT", "ASSET_CEILING_BREACH",
                 "CEILING_INTEREST_DOUBLE_COUNT", "CEILING_INTEREST_OMITTED", "RECONCILIATION_BREAK")


class PresentationError(Exception):
    pass


class PresentationRefused(PresentationError):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


class InapplicableDCPlanError(PresentationRefused):
    def __init__(self, message: str):
        super().__init__("INAPPLICABLE_DC_PLAN", message)


class FixtureTieError(PresentationError):
    pass


# ------------------------------------------------------------------ helpers
def dec(x) -> D:
    return x if isinstance(x, D) else D(str(x))


def r2(x) -> D:
    return dec(x).quantize(CENT, rounding=ROUND_HALF_UP)


def money(x) -> str:
    v = r2(x)
    s = f"{abs(v):,.2f}"
    return f"-{s}" if v < 0 else s


def pct(x, dp: int = 2) -> D:
    return (dec(x) * 100).quantize(D(1).scaleb(-dp), rounding=ROUND_HALF_UP)


def day_before(d: str) -> str:
    return (date.fromisoformat(d) - timedelta(days=1)).isoformat()


def load(path: Path | None = None) -> dict:
    return json.loads((path or FIXTURE).read_text(encoding="utf-8"))


# ------------------------------------------------------------------ worksheet objects
@dataclass(frozen=True)
class Line:
    code: str
    statement: str
    amount: D                 # effect on the net defined benefit asset (balances: + asset, - liability)
    basis: str | None
    period_start: str | None
    period_end: str | None
    measurement_date: str | None
    currency: str | None
    status: str = "MEASURED"
    entity: str = ""
    note: str = ""


@dataclass
class Worksheet:
    entity: str
    plan: str
    plan_type: str
    basis: str | None
    currency: str | None
    period_start: str | None
    period_end: str | None
    kind: str = "FULL_YEAR"        # FULL_YEAR | GROUP | NET_INTEREST_ONLY | DC
    lines: list = field(default_factory=list)
    comparatives: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    def total(self, statement: str, entity: str | None = None) -> D:
        return sum((l.amount for l in self.lines if l.statement == statement and (entity is None or l.entity == entity)), ZERO)

    def get(self, code: str, entity: str | None = None) -> D:
        return sum((l.amount for l in self.lines if l.code == code and (entity is None or l.entity == entity)), ZERO)

    def codes(self) -> list[str]:
        return [l.code for l in self.lines]


def period(ctx: dict) -> dict:
    return ctx["reporting_period"]


def _mk(ws_basis, cur, ps, pe, entity=""):
    def mk(code, amount, md=None, statement=None, status="MEASURED", note=""):
        st = statement or CODES[code][0]
        return Line(code, st, r2(amount), ws_basis, ps, pe, md or pe, cur, status, entity, note)
    return mk


# ------------------------------------------------------------------ pinned inputs and the tie to CH13
def bridge(ctx: dict, key: str) -> dict:
    if key in ("PLAN_A", "MLDB"):
        b = ctx[key.lower()]["ias19_bridge"]
    else:
        b = ctx["aurelia"][key]
    it = {k: (dec(v["assets"]), dec(v["dbo"])) for k, v in b["items"].items()}
    return {"currency": b["currency"], "A0": dec(b["assets_opening"]), "L0": dec(b["dbo_opening"]),
            "A1": dec(b["assets_closing"]), "L1": dec(b["dbo_closing"]), "rate": dec(b["discount_rate_opening"]), "items": it}


def tie_check(ctx: dict) -> dict:
    """Recompute the CH13 bridges live and confirm the pinned CH16 copies are identical."""
    sys.path.insert(0, str(CODE))
    from ch13_funding_bridge import funding_bridge as fb  # noqa: E402
    c13 = fb.load()
    live = {"PLAN_A": fb.build(c13, "PLAN_A", "ACCOUNTING_IAS19"), "MLDB": fb.build(c13, "MLDB", "ACCOUNTING_IAS19")}
    au = fb.aurelia(c13)
    live.update({"AUK": au["AUK"], "ACE_EUR": au["ACE_EUR"], "ACE_GBP": au["ACE_GBP"]})
    out = {}
    for k, b in live.items():
        p = bridge(ctx, k)
        ok = (p["A0"], p["L0"], p["A1"], p["L1"]) == (b.A0, b.L0, b.A1, b.L1) and all(
            p["items"][i.code] == (i.a, i.l) for i in b.items)
        if not ok:
            raise FixtureTieError(f"{k}: pinned CH16 bridge differs from live CH13")
        out[k] = True
    tp = fb.build(c13, "PLAN_A", "TECHNICAL_PROVISIONS")
    if dec(ctx["plan_a"]["tp_closing"]["deficit"]) != tp.S1:
        raise FixtureTieError("technical provisions deficit differs from CH13")
    out["TP"] = True
    return out


# ------------------------------------------------------------------ IAS 19 components (Plan A, MLDB, Aurelia)
def components(ctx: dict, key: str) -> dict:
    """Map a CH13 funded-status bridge to IAS 19 presentation components (effects on the net DB asset)."""
    b = bridge(ctx, key)
    it = b["items"]
    s = lambda c: it[c][0] - it[c][1] if c in it else ZERO  # noqa: E731
    member = dec(ctx["plan_a"]["contributions_split"]["member"]) if key == "PLAN_A" else ZERO
    contrib = it["CONTRIBUTIONS"][0]
    c = {
        "opening_assets": b["A0"], "opening_dbo": b["L0"], "closing_assets": b["A1"], "closing_dbo": b["L1"],
        "opening_net": b["A0"] - b["L0"], "closing_net_gross": b["A1"] - b["L1"], "rate": b["rate"],
        "current_service_cost_gross": it["SERVICE_COST"][1],
        "member_contributions": member,
        "CURRENT_SERVICE_COST_NET": -(it["SERVICE_COST"][1] - member),
        "PAST_SERVICE_COST_AND_SETTLEMENT": s("SETTLEMENT_GAIN_LOSS") + s("PAST_SERVICE_COST"),
        "ADMINISTRATION_COSTS": s("ADMIN_EXPENSES"),
        "NET_INTEREST": s("NET_INTEREST"),
        "interest_income": it["NET_INTEREST"][0], "interest_cost": it["NET_INTEREST"][1],
        "RETURN_ON_ASSETS_EXCL_INTEREST": s("RETURN_ON_ASSETS_EXCESS"),
        "ACTUARIAL_DEMOGRAPHIC": s("DEMOGRAPHIC_ASSUMPTION"),
        "ACTUARIAL_FINANCIAL": s("FINANCIAL_ASSUMPTION_DISCOUNT") + s("FINANCIAL_ASSUMPTION_INFLATION"),
        "ACTUARIAL_EXPERIENCE": s("EXPERIENCE"),
        "TRANSLATION_DIFFERENCE": s("FX_TRANSLATION"),
        "EMPLOYER_CONTRIBUTIONS": contrib - member,
        "benefits_paid": -it["BENEFITS_PAID"][0], "settlement_paid": -it["SETTLEMENT_PAYMENT"][0],
        "settlement_dbo_release": -it["SETTLEMENT_PAYMENT"][1] - it["SETTLEMENT_GAIN_LOSS"][1],
        "settlement_gain": s("SETTLEMENT_GAIN_LOSS"), "past_service_cost": -s("PAST_SERVICE_COST"),
        "admin_paid": -it["ADMIN_EXPENSES"][0], "currency": b["currency"],
    }
    pl = sum((c[k] for k in ("CURRENT_SERVICE_COST_NET", "PAST_SERVICE_COST_AND_SETTLEMENT", "ADMINISTRATION_COSTS", "NET_INTEREST")), ZERO)
    oci = sum((c[k] for k in ("RETURN_ON_ASSETS_EXCL_INTEREST", "ACTUARIAL_DEMOGRAPHIC", "ACTUARIAL_FINANCIAL", "ACTUARIAL_EXPERIENCE")), ZERO)
    c.update({"pl_total": pl, "oci_total": oci})
    res = c["opening_net"] + pl + oci + c["TRANSLATION_DIFFERENCE"] + c["EMPLOYER_CONTRIBUTIONS"] - c["closing_net_gross"]
    if res != 0:
        raise PresentationError(f"{key}: component residual {res}")
    return c


# ------------------------------------------------------------------ IFRIC 14
def pv_committed(ctx: dict) -> D:
    rp = ctx["mldb"]["recovery_plan"]
    r = dec(rp["discount_rate"])
    base = date.fromisoformat(rp["agreed_at"])
    tot = ZERO
    for i in rp["instalments"]:
        t = D((date.fromisoformat(i["date"]) - base).days) / D(365)
        tot += dec(i["amount"]) / (ONE + r) ** t
    return tot


def ceiling(ctx: dict, key: str = "PLAN_A", scenario: str = "BASE_UNCONDITIONAL_REFUND") -> dict:
    """IAS 19 paras 64, 126, 127(c); IFRIC 14 paras 11, 20-21, 23-24."""
    c = components(ctx, key)
    surplus = c["closing_net_gross"]
    if key == "PLAN_A":
        cfg = ctx["plan_a"]["ceiling"]
        lim = surplus if cfg["scenarios"][scenario]["ceiling"] == "SURPLUS" else dec(cfg["scenarios"][scenario]["ceiling"])
        opening = dec(cfg["opening_effect"])
        p24 = ZERO
    elif key == "MLDB":
        cfg = ctx["mldb"]
        opening = dec(cfg["opening_effect"])
        refund = cfg["scenarios"][scenario]["refund_right"] == "UNCONDITIONAL"
        lim = max(surplus, ZERO) if refund else ZERO
        pv = pv_committed(ctx)
        # contributions payable that would not be available once paid in (IFRIC 14 para 24)
        p24 = ZERO if refund else max(pv + surplus - lim, ZERO) if pv + surplus > 0 else ZERO
    else:
        raise PresentationError(f"no ceiling configuration for {key}")
    effect = max(surplus - lim, ZERO) if surplus > 0 else ZERO
    interest = r2(c["rate"] * opening)
    recognised = surplus - effect - r2(p24)
    return {"key": key, "scenario": scenario, "surplus": surplus, "ceiling": lim if surplus > 0 else ZERO,
            "effect_opening": opening, "interest_on_effect": interest, "effect_closing": effect,
            "remeasurement_of_effect": -(effect - opening - interest), "p24_liability": r2(p24),
            "recognised_net": recognised, "pv_committed": r2(pv_committed(ctx)) if key == "MLDB" else None}


# ------------------------------------------------------------------ IAS 19 / FRS 102 worksheet
def ias19_worksheet(ctx: dict, key: str = "PLAN_A", scenario: str | None = None, basis: str = "IAS_19") -> Worksheet:
    rp = period(ctx)
    ps, pe, od = rp["start"], rp["end"], rp["opening_measurement_date"]
    c = components(ctx, key)
    cur = c["currency"]
    mk = _mk(basis, cur, ps, pe)
    if key == "PLAN_A":
        cfg, plan_type, entity = ctx["plan_a"], "DB", ctx["plan_a"]["entity"]
        if basis == "FRS_102_S28":
            entity = ctx["plan_a"]["frs102"]["entity"]
        scenario = scenario or "BASE_UNCONDITIONAL_REFUND"
    elif key == "MLDB":
        cfg, plan_type, entity = ctx["mldb"], "DB", ctx["mldb"]["entity"]
        scenario = scenario or "UNCONDITIONAL_REFUND"
    else:
        raise PresentationError(f"use the Aurelia functions for {key}")
    cl = ceiling(ctx, key, scenario)
    lines = [mk("OPENING_NET", c["opening_net"] - cl["effect_opening"], od)]
    for k in ("CURRENT_SERVICE_COST_NET", "PAST_SERVICE_COST_AND_SETTLEMENT", "ADMINISTRATION_COSTS"):
        lines.append(mk(k, c[k]))
    lines.append(mk("NET_INTEREST", c["NET_INTEREST"] - cl["interest_on_effect"]))
    for k in ("RETURN_ON_ASSETS_EXCL_INTEREST", "ACTUARIAL_DEMOGRAPHIC", "ACTUARIAL_FINANCIAL", "ACTUARIAL_EXPERIENCE"):
        lines.append(mk(k, c[k]))
    lines.append(mk("CEILING_CHANGE_EXCL_INTEREST", cl["remeasurement_of_effect"]))
    if key == "MLDB":
        lines.append(mk("IFRIC14_P24_CHANGE", -cl["p24_liability"]))
    lines.append(mk("EMPLOYER_CONTRIBUTIONS", c["EMPLOYER_CONTRIBUTIONS"]))
    lines += [mk("CLOSING_PLAN_ASSETS", c["closing_assets"]), mk("CLOSING_DBO", -c["closing_dbo"]),
              mk("CLOSING_CEILING_EFFECT", -cl["effect_closing"])]
    if key == "MLDB":
        lines.append(mk("CLOSING_IFRIC14_P24_LIABILITY", -cl["p24_liability"]))
    lines.append(mk("CLOSING_NET", cl["recognised_net"]))
    comps = [{"label": f"{od} (comparative)", "basis": basis, "period_end": od, "measurement_date": od,
              "code": "NET_DEFINED_BENEFIT", "amount": r2(c["opening_net"] - cl["effect_opening"])}]
    return Worksheet(entity, key, plan_type, basis, cur, ps, pe, "FULL_YEAR", lines, comps,
                     {"scenario": scenario, "ceiling": cl["ceiling"], "surplus": cl["surplus"], "opening_effect": cl["effect_opening"],
                      "rate": c["rate"]})


def frs102_worksheet(ctx: dict) -> Worksheet:
    return ias19_worksheet(ctx, "PLAN_A", basis="FRS_102_S28")


def statement_view(ws: Worksheet) -> dict:
    """Profit or loss as charges (positive = cost), OCI as gains (positive = gain), balance sheet as reported."""
    pl = {l.code: -l.amount for l in ws.lines if l.statement == "PL"}
    oci = {l.code: l.amount for l in ws.lines if l.statement == "OCI"}
    pol = ctx_policy_split(ws)
    return {"pl_charge": pl, "pl_total_charge": sum(pl.values(), ZERO), "oci": oci, "oci_total": sum(oci.values(), ZERO),
            "ctr": ws.total("CTR"), "contributions": ws.total("CASH"),
            "opening": ws.get("OPENING_NET"), "closing": ws.get("CLOSING_NET"),
            "total_comprehensive_charge": sum(pl.values(), ZERO) - sum(oci.values(), ZERO) - ws.total("CTR"), **pol}


def ctx_policy_split(ws: Worksheet) -> dict:
    if ws.basis in IFRS_LIKE:
        op = -sum((l.amount for l in ws.lines if l.code in ("CURRENT_SERVICE_COST_NET", "PAST_SERVICE_COST_AND_SETTLEMENT", "ADMINISTRATION_COSTS")), ZERO)
        fin = -sum((l.amount for l in ws.lines if l.code in ("NET_INTEREST", "INTEREST_ON_CEILING_EFFECT")), ZERO)
        return {"operating_charge": op, "finance_charge": fin}
    if ws.basis == "ASC_715":
        op = -ws.get("SERVICE_COST")
        other = -sum((l.amount for l in ws.lines if l.code in ("INTEREST_COST", "EXPECTED_RETURN", "AMORTISATION_NET_LOSS")), ZERO)
        return {"operating_charge": op, "non_operating_charge": other}
    return {}


# ------------------------------------------------------------------ IAS 19 disclosure (paras 140-147)
def reconciliations(ctx: dict, key: str = "PLAN_A", scenario: str | None = None) -> dict:
    c = components(ctx, key)
    cl = ceiling(ctx, key, scenario or ("BASE_UNCONDITIONAL_REFUND" if key == "PLAN_A" else "UNCONDITIONAL_REFUND"))
    split = ctx["plan_a"]["contributions_split"] if key == "PLAN_A" else None
    emp = c["EMPLOYER_CONTRIBUTIONS"]
    assets = [("Opening fair value of plan assets", c["opening_assets"]), ("Interest income", c["interest_income"]),
              ("Return on plan assets excluding interest income", c["RETURN_ON_ASSETS_EXCL_INTEREST"]),
              ("Employer contributions", emp), ("Plan participants' contributions", c["member_contributions"]),
              ("Benefits paid", -c["benefits_paid"]), ("Settlement paid (transfer out)", -c["settlement_paid"]),
              ("Administration costs paid", -c["admin_paid"])]
    a_close = sum((v for _, v in assets), ZERO)
    dbo = [("Opening defined benefit obligation", c["opening_dbo"]), ("Current service cost", c["current_service_cost_gross"]),
           ("Interest cost", c["interest_cost"]), ("Past service cost", c["past_service_cost"]),
           ("Gain on settlement", -c["settlement_gain"]), ("Benefits paid", -c["benefits_paid"]),
           ("Settlement paid (transfer out)", -c["settlement_paid"]),
           ("Actuarial (gain) or loss: demographic assumptions", -c["ACTUARIAL_DEMOGRAPHIC"]),
           ("Actuarial (gain) or loss: financial assumptions", -c["ACTUARIAL_FINANCIAL"]),
           ("Actuarial (gain) or loss: experience", -c["ACTUARIAL_EXPERIENCE"])]
    l_close = sum((v for _, v in dbo), ZERO)
    eff = [("Opening effect of the asset ceiling", cl["effect_opening"]), ("Interest on the effect", cl["interest_on_effect"]),
           ("Change in the effect excluding interest", -cl["remeasurement_of_effect"])]
    e_close = sum((v for _, v in eff), ZERO)
    if a_close != c["closing_assets"] or l_close != c["closing_dbo"] or e_close != cl["effect_closing"]:
        raise PresentationError("para 141 reconciliation does not close")
    return {"assets": assets, "assets_closing": a_close, "dbo": dbo, "dbo_closing": l_close, "ceiling": eff, "ceiling_closing": e_close,
            "split": split}


def para114_view(ctx: dict) -> dict:
    """IAS 19 para 114: contributions due from the entity and unpaid are not plan assets. Presentation-only adjustment."""
    u = ctx["plan_a"]["contributions_split"]["unpaid_at_period_end"]
    unpaid = dec(u["employer"]) + dec(u["member_withheld"])
    c = components(ctx, "PLAN_A")
    strict_assets = c["closing_assets"] - unpaid
    return {"unpaid": unpaid, "dashboard_net": c["closing_net_gross"], "strict_assets": strict_assets,
            "strict_net": strict_assets - c["closing_dbo"], "payable_eliminated": unpaid,
            "equity_effect": (strict_assets - c["closing_dbo"]) - (c["closing_net_gross"] - unpaid)}


def sensitivity(ctx: dict) -> list[dict]:
    d = ctx["plan_a"]["disclosure"]
    base = dec(d["closing_dbo_revalued"])
    booked = components(ctx, "PLAN_A")["closing_dbo"]
    if r2(base) != booked:
        raise FixtureTieError("revalued closing DBO does not round to the booked DBO")
    labels = {"DISCOUNT_MINUS_50BP": "Discount rate -0.50%", "DISCOUNT_PLUS_50BP": "Discount rate +0.50%",
              "INFLATION_MINUS_50BP": "Inflation -0.50%", "INFLATION_PLUS_50BP": "Inflation +0.50%",
              "LONGEVITY_ONE_YEAR_SETBACK": "Life expectancy about +1 year (one-year age setback)"}
    out = []
    for k, lab in labels.items():
        v = dec(d["sensitivity_dbo"][k])
        out.append({"key": k, "label": lab, "dbo": r2(v), "change": r2(v - base), "change_pct": pct((v - base) / base)})
    return out


def maturity_profile(ctx: dict) -> dict:
    d = ctx["plan_a"]["disclosure"]
    cf = {int(t): dec(v) for t, v in d["cash_flows"].items()}
    r = dec(d["single_equivalent_rate"])
    pv = {t: v / (ONE + r) ** t for t, v in cf.items()}
    tot = sum(pv.values(), ZERO)
    buckets = []
    for name, lo, hi in d["maturity_buckets"]:
        und = sum((v for t, v in cf.items() if lo <= t <= hi), ZERO)
        buckets.append({"bucket": name, "undiscounted": r2(und), "pv": r2(sum((v for t, v in pv.items() if lo <= t <= hi), ZERO))})
    mac = sum((t * v for t, v in pv.items()), ZERO) / tot
    s = {x["key"]: x for x in sensitivity(ctx)}
    base = dec(d["closing_dbo_revalued"])
    eff = (dec(d["sensitivity_dbo"]["DISCOUNT_MINUS_50BP"]) - dec(d["sensitivity_dbo"]["DISCOUNT_PLUS_50BP"])) / (2 * D("0.005") * base)
    return {"pv_total": r2(tot), "undiscounted_total": r2(sum(cf.values(), ZERO)), "buckets": buckets,
            "weighted_average_duration": mac.quantize(CENT, rounding=ROUND_HALF_UP),
            "effective_duration_50bp": eff.quantize(CENT, rounding=ROUND_HALF_UP),
            "expected_employer_contributions": dec(d["expected_employer_contributions_next_year"]), "sens": s}


# ------------------------------------------------------------------ journals
def journals(ctx: dict) -> list[dict]:
    ws = ias19_worksheet(ctx)
    v = statement_view(ws)
    split = ctx["plan_a"]["contributions_split"]
    unpaid = dec(split["unpaid_at_period_end"]["employer"])
    emp = ws.get("EMPLOYER_CONTRIBUTIONS")
    j = [
        {"id": "J1", "narrative": "Defined benefit cost recognised in profit or loss (IAS 19 para 120(a)-(b))",
         "lines": [("Dr", "Staff costs (operating)", v["operating_charge"]), ("Dr", "Finance costs: net interest", v["finance_charge"]),
                   ("Cr", "Net defined benefit asset/liability", v["pl_total_charge"])]},
        {"id": "J2", "narrative": "Remeasurements recognised in OCI (IAS 19 para 120(c)); never reclassified (para 122)",
         "lines": [("Dr", "Net defined benefit asset/liability", v["oci_total"]), ("Cr", "OCI: remeasurement of defined benefit plans", v["oci_total"])]},
        {"id": "J3", "narrative": "Employer contributions for the year (regular 96,000.00 and deficit 350,000.00)",
         "lines": [("Dr", "Net defined benefit asset/liability", emp), ("Cr", "Cash", emp - unpaid),
                   ("Cr", "Contributions payable to the plan (March 2026)", unpaid)]},
    ]
    for e in j:
        dr = sum((a for s, _, a in e["lines"] if s == "Dr"), ZERO)
        cr = sum((a for s, _, a in e["lines"] if s == "Cr"), ZERO)
        if dr != cr:
            raise PresentationError(f"{e['id']} does not balance")
        e["total"] = dr
    net = -v["pl_total_charge"] + v["oci_total"] + emp
    if v["opening"] + net != v["closing"]:
        raise PresentationError("journals do not move the opening net position to the closing")
    return j


# ------------------------------------------------------------------ US GAAP (ASC 715) for the same economic year
def _tau(d: str, end: str) -> D:
    return D((date.fromisoformat(end) - date.fromisoformat(d)).days) / D(365)


def expected_return(ctx: dict, rate: D | None = None) -> dict:
    a = ctx["plan_a"]["asc715"]
    e = dec(a["expected_return_rate"]) if rate is None else dec(rate)
    A0 = dec(ctx["plan_a"]["ias19_bridge"]["assets_opening"])
    end = period(ctx)["end"]
    on_opening = A0 * e
    on_flows = sum((dec(f["amount"]) * ((ONE + e) ** _tau(f["date"], end) - ONE) for f in ctx["plan_a"]["asset_flows"]), ZERO)
    return {"rate": e, "on_opening": on_opening, "on_flows": on_flows, "total": r2(on_opening + on_flows)}


def asc715(ctx: dict) -> dict:
    a = ctx["plan_a"]["asc715"]
    c = components(ctx, "PLAN_A")
    er = expected_return(ctx)["total"]
    pbo0, mrv0 = c["opening_dbo"], c["opening_assets"]
    loss0 = dec(a["opening_aoci_net_loss"])
    corridor = r2(dec(a["corridor_percent"]) * max(pbo0, mrv0))
    excess = max(loss0 - corridor, ZERO)
    amort = r2(excess / dec(a["average_remaining_service_years"]))
    sc = c["current_service_cost_gross"] - c["member_contributions"]
    ic = c["interest_cost"]
    npbc = sc + ic - er + amort
    actual = c["closing_assets"] - c["opening_assets"] - c["EMPLOYER_CONTRIBUTIONS"] - c["member_contributions"] + c["benefits_paid"] + c["settlement_paid"]
    asset_gl = actual - er                          # gain (+) / loss (-)
    liab_gl = c["ACTUARIAL_DEMOGRAPHIC"] + c["ACTUARIAL_FINANCIAL"] + c["ACTUARIAL_EXPERIENCE"] + c["settlement_gain"]
    net_gl = asset_gl + liab_gl
    loss1 = loss0 - amort - net_gl
    return {"service_cost": sc, "interest_cost": ic, "expected_return": er, "corridor": corridor, "excess_over_corridor": excess,
            "amortisation": amort, "npbc": npbc, "actual_return": actual, "asset_gain_loss": asset_gl, "liability_gain_loss": liab_gl,
            "net_gain_loss": net_gl, "aoci_opening_loss": loss0, "aoci_closing_loss": loss1,
            "oci_total": net_gl + amort, "funded_status_opening": c["opening_net"], "funded_status_closing": c["closing_net_gross"],
            "operating": sc, "non_operating": ic - er + amort, "settlement_gain_unrecognised": c["settlement_gain"]}


def asc715_worksheet(ctx: dict) -> Worksheet:
    rp = period(ctx)
    ps, pe, od = rp["start"], rp["end"], rp["opening_measurement_date"]
    u = asc715(ctx)
    c = components(ctx, "PLAN_A")
    mk = _mk("ASC_715", "GBP", ps, pe)
    lines = [mk("OPENING_NET", u["funded_status_opening"], od), mk("SERVICE_COST", -u["service_cost"]),
             mk("INTEREST_COST", -u["interest_cost"]), mk("EXPECTED_RETURN", u["expected_return"]),
             mk("AMORTISATION_NET_LOSS", -u["amortisation"]), mk("NET_GAIN_LOSS_ARISING", u["net_gain_loss"]),
             mk("AMORTISATION_RECLASSIFIED", u["amortisation"]), mk("EMPLOYER_CONTRIBUTIONS", c["EMPLOYER_CONTRIBUTIONS"]),
             mk("CLOSING_PLAN_ASSETS", c["closing_assets"]), mk("CLOSING_DBO", -c["closing_dbo"]),
             mk("CLOSING_NET", u["funded_status_closing"])]
    comps = [{"label": f"{od} (comparative)", "basis": "ASC_715", "period_end": od, "measurement_date": od,
              "code": "FUNDED_STATUS", "amount": r2(u["funded_status_opening"])}]
    return Worksheet(ctx["plan_a"]["entity"] + " (US GAAP reporting package)", "PLAN_A", "DB", "ASC_715", "GBP", ps, pe,
                     "FULL_YEAR", lines, comps, {"aoci_opening_loss": u["aoci_opening_loss"], "aoci_closing_loss": u["aoci_closing_loss"]})


def gaap_bridge(ctx: dict) -> dict:
    """IAS 19 profit-or-loss charge to ASC 715 net periodic benefit cost for the same year and the same cash."""
    v = statement_view(ias19_worksheet(ctx))
    u = asc715(ctx)
    c = components(ctx, "PLAN_A")
    steps = [("IAS 19 charge in profit or loss", v["pl_total_charge"]),
             ("Expected return at 6.50% replaces interest income at 5.55%", -(u["expected_return"] - c["interest_income"])),
             ("Administration costs sit inside the return on assets under ASC 715", -(c["admin_paid"])),
             ("Settlement gain not recognised (settlement accounting not triggered)", c["settlement_gain"]),
             ("Corridor amortisation of the opening AOCI net loss", u["amortisation"])]
    tot = sum((v_ for _, v_ in steps), ZERO)
    if tot != u["npbc"]:
        raise PresentationError(f"GAAP bridge does not close: {tot} vs {u['npbc']}")
    ias_oci = v["oci_total"]
    return {"steps": steps, "npbc": u["npbc"], "ias19_charge": v["pl_total_charge"], "difference": u["npbc"] - v["pl_total_charge"],
            "ias19_oci": ias_oci, "asc715_oci": u["oci_total"], "tci_ias19": ias_oci - v["pl_total_charge"],
            "tci_asc715": u["oci_total"] - u["npbc"], "closing_ias19": v["closing"], "closing_asc715": u["funded_status_closing"],
            "no_refund_ias19_closing": ceiling(ctx, "PLAN_A", "SENSITIVITY_NO_REFUND")["recognised_net"]}


# ------------------------------------------------------------------ next-year ceiling interest (para 126)
def ceiling_interest(ctx: dict, mode: str = "CORRECT") -> Worksheet:
    """FY2026/27 opening-balance interest for the no-refund sensitivity: opening surplus 340,152.41 entirely ceilinged."""
    ny = ctx["plan_a"]["next_year_illustration"]
    r = dec(ny["discount_rate"])
    cl = ceiling(ctx, "PLAN_A", "SENSITIVITY_NO_REFUND")
    surplus, eff = cl["surplus"], cl["effect_closing"]
    gross = r2(r * surplus)
    on_eff = r2(r * eff)
    mk = _mk("IAS_19", "GBP", ny["period_start"], ny["period_end"])
    lines = [mk("OPENING_NET", surplus - eff, ny["opening_measurement_date"])]
    if mode == "CORRECT":
        lines.append(mk("NET_INTEREST", gross - on_eff, note="interest income on the surplus less interest on the effect of the ceiling"))
    elif mode == "DOUBLE_COUNT":
        lines.append(mk("NET_INTEREST", gross - on_eff, note="net interest on the net asset after the ceiling"))
        lines.append(mk("INTEREST_ON_CEILING_EFFECT", -on_eff, note="interest on the effect charged a second time"))
    elif mode == "GROSS_SURPLUS":
        lines.append(mk("NET_INTEREST", gross, note="net interest on the gross surplus, ceiling interest pushed into OCI"))
        lines.append(mk("CEILING_CHANGE_EXCL_INTEREST", -on_eff))
    else:
        raise PresentationError(mode)
    return Worksheet(ctx["plan_a"]["entity"], "PLAN_A", "DB", "IAS_19", "GBP", ny["period_start"], ny["period_end"], "NET_INTEREST_ONLY",
                     lines, [], {"rate": r, "opening_surplus": surplus, "opening_effect": eff, "gross_interest": gross, "interest_on_effect": on_eff})


# ------------------------------------------------------------------ Aurelia Holdings (IAS 21)
def _aurelia_ws(ctx: dict, key: str, basis="IAS_19") -> Worksheet:
    rp = period(ctx)
    ps, pe, od = rp["start"], rp["end"], rp["opening_measurement_date"]
    c = components(ctx, key)
    ent = {"AUK": "AUK", "ACE_EUR": "ACE", "ACE_GBP": "ACE"}[key]
    mk = _mk(basis, c["currency"], ps, pe, ent)
    lines = [mk("OPENING_NET", c["opening_net"], od), mk("CURRENT_SERVICE_COST_NET", c["CURRENT_SERVICE_COST_NET"]),
             mk("NET_INTEREST", c["NET_INTEREST"]), mk("RETURN_ON_ASSETS_EXCL_INTEREST", c["RETURN_ON_ASSETS_EXCL_INTEREST"]),
             mk("ACTUARIAL_DEMOGRAPHIC", c["ACTUARIAL_DEMOGRAPHIC"]), mk("ACTUARIAL_FINANCIAL", c["ACTUARIAL_FINANCIAL"]),
             mk("ACTUARIAL_EXPERIENCE", c["ACTUARIAL_EXPERIENCE"])]
    if key == "ACE_GBP":
        lines.append(mk("TRANSLATION_DIFFERENCE", c["TRANSLATION_DIFFERENCE"]))
    lines += [mk("EMPLOYER_CONTRIBUTIONS", c["EMPLOYER_CONTRIBUTIONS"]), mk("CLOSING_PLAN_ASSETS", c["closing_assets"]),
              mk("CLOSING_DBO", -c["closing_dbo"]), mk("CLOSING_NET", c["closing_net_gross"])]
    meta = {"translated_from": "EUR", "fx_difference": c["TRANSLATION_DIFFERENCE"]} if key == "ACE_GBP" else {}
    return Worksheet(ctx["aurelia"]["entity"] + f" - {ent}", key, "DB", basis, c["currency"], ps, pe, "FULL_YEAR", lines, [], meta)


def aurelia_translation(ctx: dict) -> dict:
    """IAS 21 paras 39-41: closing rate for balances, average for income and expense, payment-date rates for cash;
    the difference goes to the translation reserve. Decomposed into its sources."""
    fx = ctx["aurelia"]["fx"]
    rates = {k: dec(v) for k, v in fx["rates"].items()}
    o, cr, avg = rates["2025-03-31"], rates["2026-03-31"], dec(fx["average_rate"])
    e, g = components(ctx, "ACE_EUR"), components(ctx, "ACE_GBP")
    pl_eur = e["CURRENT_SERVICE_COST_NET"] + e["NET_INTEREST"]
    pl_gbp = g["CURRENT_SERVICE_COST_NET"] + g["NET_INTEREST"]
    src = {"opening_net_assets_retranslated": e["opening_net"] / cr - g["opening_net"],
           "profit_or_loss_average_vs_closing": pl_eur / cr - pl_gbp,
           "contributions_payment_date_vs_closing": e["EMPLOYER_CONTRIBUTIONS"] / cr - g["EMPLOYER_CONTRIBUTIONS"],
           "oci_items_at_closing": (e["oci_total"]) / cr - g["oci_total"]}
    exact = sum(src.values(), ZERO)
    parts = {k: r2(v) for k, v in src.items()}
    ctr = g["TRANSLATION_DIFFERENCE"]
    rounding = ctr - sum(parts.values(), ZERO)
    return {"opening_rate": o, "closing_rate": cr, "average_rate": avg, "sources": parts, "rounding": rounding, "ctr": ctr,
            "exact_sources_total": exact, "closing_eur": e["closing_net_gross"], "closing_gbp": g["closing_net_gross"],
            "check_closing": r2(e["closing_net_gross"] / cr) == g["closing_net_gross"], "pl_eur": pl_eur, "pl_gbp": pl_gbp}


def aurelia_group(ctx: dict, offset: bool = False, with_ctr: bool = True) -> Worksheet:
    rp = period(ctx)
    auk, ace = _aurelia_ws(ctx, "AUK"), _aurelia_ws(ctx, "ACE_GBP")
    lines = []
    for w in (auk, ace):
        for l in w.lines:
            if offset and l.code == "CLOSING_NET":
                continue
            if not with_ctr and l.code == "TRANSLATION_DIFFERENCE":
                continue
            if not with_ctr and l.code == "ACTUARIAL_FINANCIAL" and l.entity == "ACE":
                l = replace(l, amount=l.amount + ace.get("TRANSLATION_DIFFERENCE"), note="exchange difference folded in")
            lines.append(l)
    if offset:
        mk = _mk("IAS_19", "GBP", rp["start"], rp["end"], "GROUP")
        lines.append(mk("CLOSING_NET_OFFSET", auk.get("CLOSING_NET") + ace.get("CLOSING_NET")))
    return Worksheet(ctx["aurelia"]["entity"], "AURELIA_GROUP", "DB", "IAS_19", "GBP", rp["start"], rp["end"], "GROUP", lines,
                     [{"label": "31 March 2025 (comparative)", "basis": "IAS_19", "period_end": rp["opening_measurement_date"],
                       "measurement_date": rp["opening_measurement_date"], "code": "NET_DEFINED_BENEFIT",
                       "amount": auk.get("OPENING_NET") + ace.get("OPENING_NET")}],
                     {"translated_from": "EUR", "fx_difference": ace.get("TRANSLATION_DIFFERENCE"), "offset_right": ctx["aurelia"]["offset_right"],
                      "members": ["AUK", "ACE"]})


def aurelia_summary(ctx: dict) -> dict:
    g = aurelia_group(ctx)
    out = {}
    for ent in ("AUK", "ACE"):
        pl = -sum((l.amount for l in g.lines if l.entity == ent and l.statement == "PL"), ZERO)
        oci = sum((l.amount for l in g.lines if l.entity == ent and l.statement == "OCI"), ZERO)
        out[ent] = {"opening": g.get("OPENING_NET", ent), "pl_charge": pl, "oci": oci, "ctr": g.get("TRANSLATION_DIFFERENCE", ent),
                    "contributions": g.get("EMPLOYER_CONTRIBUTIONS", ent), "closing": g.get("CLOSING_NET", ent)}
    out["group"] = {k: out["AUK"][k] + out["ACE"][k] for k in out["AUK"]}
    out["presented_asset"] = max(out["ACE"]["closing"], ZERO) + max(out["AUK"]["closing"], ZERO)
    out["presented_liability"] = min(out["ACE"]["closing"], ZERO) + min(out["AUK"]["closing"], ZERO)
    return out


def ace_wrong_period(ctx: dict) -> Worksheet:
    """ACE's 31 December 2025 statutory measurement dropped into the 31 March 2026 group worksheet (IFRS 10 B92-B93)."""
    g = aurelia_group(ctx)
    loc = ctx["aurelia"]["ace_local_measurement_31_dec_2025"]
    fx = ctx["aurelia"]["fx"]["rates"]
    net = r2((dec(loc["assets_eur"]) - dec(loc["dbo_eur"])) / dec(fx["2025-12-31"]))
    lines = [l for l in g.lines if not (l.entity == "ACE" and l.code == "CLOSING_NET")]
    lines.append(Line("CLOSING_NET", "BS", net, "IAS_19", "2025-01-01", "2025-12-31", "2025-12-31", "GBP", entity="ACE",
                      note="ACE statutory year-end figure"))
    return replace(g, lines=lines)


# ------------------------------------------------------------------ Northbridge (DC)
def northbridge_db(ctx: dict):
    raise InapplicableDCPlanError(ctx["northbridge"]["rule"])


def northbridge_dc(ctx: dict) -> Worksheet:
    nb, rp = ctx["northbridge"], period(ctx)
    mk = _mk("IAS_19_DC", "GBP", rp["start"], rp["end"])
    due, paid, op = dec(nb["contributions_due_for_service"]), dec(nb["contributions_paid"]), dec(nb["opening_accrual"])
    lines = [mk("OPENING_NET", -op, rp["opening_measurement_date"]), mk("DC_EXPENSE", -due), mk("DC_CONTRIBUTIONS_PAID", paid),
             mk("CLOSING_NET", -op - due + paid)]
    return Worksheet(nb["entity"], "NB-DC", "DC", "IAS_19_DC", "GBP", rp["start"], rp["end"], "DC", lines, [], {})


# ------------------------------------------------------------------ the gate
def _refuse(code: str, msg: str):
    raise PresentationRefused(code, msg)


def gate(ws: Worksheet) -> dict:
    """Tie every line to the applicable basis and period, or refuse. Returns a summary when the worksheet is accepted."""
    if ws.plan_type == "DC" and ws.basis != "IAS_19_DC":
        raise InapplicableDCPlanError("a defined contribution plan has no obligation, plan assets, net interest or remeasurements")
    if ws.plan_type == "DB" and ws.basis == "IAS_19_DC":
        _refuse("MIXED_BASIS", "DC expense basis used for a DB plan")
    for f in ("basis", "currency", "period_start", "period_end"):
        if not getattr(ws, f):
            _refuse("MISSING_LABEL", f"worksheet has no {f}")
    for l in ws.lines:
        for f in ("basis", "period_start", "period_end", "measurement_date", "currency"):
            if not getattr(l, f):
                _refuse("MISSING_LABEL", f"{l.entity or ws.plan}/{l.code} has no {f}")
    for cmp_ in ws.comparatives:
        for f in ("label", "basis", "period_end", "measurement_date"):
            if not cmp_.get(f):
                _refuse("UNLABELLED_COMPARATIVE", f"comparative column without {f}")
    if ws.basis not in ACCOUNTING_BASES:
        _refuse("MIXED_BASIS", f"{ws.basis} is not an accounting basis")
    for l in ws.lines:
        if l.basis != ws.basis:
            _refuse("MIXED_BASIS", f"{l.code} labelled {l.basis} in a {ws.basis} worksheet")
        if l.code not in CODES:
            _refuse("STATEMENT_MISMATCH", f"unknown line {l.code}")
        if ws.basis not in CODES[l.code][1]:
            _refuse("MIXED_BASIS", f"{l.code} belongs to {CODES[l.code][1] or 'no accounting basis'}, not {ws.basis}")
    for cmp_ in ws.comparatives:
        if cmp_["basis"] != ws.basis:
            _refuse("MIXED_BASIS", f"comparative on {cmp_['basis']}")
        if cmp_["period_end"] >= ws.period_start:
            _refuse("PERIOD_MISMATCH", "comparative column is not a prior period")
    od = day_before(ws.period_start)
    for l in ws.lines:
        if (l.period_start, l.period_end) != (ws.period_start, ws.period_end):
            _refuse("PERIOD_MISMATCH", f"{l.entity or ws.plan}/{l.code} reports {l.period_start}..{l.period_end}")
        if l.code == "OPENING_NET" and l.measurement_date != od:
            _refuse("PERIOD_MISMATCH", f"opening balance measured {l.measurement_date}, not {od}")
        if l.statement == "BS" and l.code != "OPENING_NET" and l.measurement_date != ws.period_end:
            _refuse("PERIOD_MISMATCH", f"{l.code} measured {l.measurement_date}, not {ws.period_end}")
        if l.statement in MOVEMENT_STATEMENTS and not (od <= l.measurement_date <= ws.period_end):
            _refuse("PERIOD_MISMATCH", f"{l.code} measured outside the period")
    for l in ws.lines:
        if l.currency != ws.currency:
            _refuse("CURRENCY_MISMATCH", f"{l.entity or ws.plan}/{l.code} in {l.currency}; translate under IAS 21 first")
    for l in ws.lines:
        if l.status != "MEASURED":
            _refuse("ESTIMATE_AS_MEASUREMENT", f"{l.code} is {l.status}: a dashboard estimate is not an accounting measurement")
    for l in ws.lines:
        home = CODES[l.code][0]
        if l.statement != home:
            if l.code in REMEASUREMENTS and l.statement == "PL":
                _refuse("REMEASUREMENT_IN_PROFIT_OR_LOSS", f"{l.code} routed to profit or loss (IAS 19 para 120(c), 122)")
            _refuse("STATEMENT_MISMATCH", f"{l.code} presented in {l.statement}, belongs in {home}")
    if ws.meta.get("translated_from") and ws.meta.get("fx_difference", ZERO) != 0 and "TRANSLATION_DIFFERENCE" not in ws.codes():
        _refuse("MISSING_TRANSLATION_RESERVE", "translated plan without a separate exchange-difference line (IAS 21 paras 39(c), 41, 48)")
    if "CLOSING_NET_OFFSET" in ws.codes() and not ws.meta.get("offset_right"):
        _refuse("OFFSET_WITHOUT_RIGHT", "surplus in one plan offset against another plan's deficit without the para 131 right")
    if ws.basis in IFRS_LIKE and "ceiling" in ws.meta and ws.kind == "FULL_YEAR":
        recognised_pre_p24 = ws.get("CLOSING_PLAN_ASSETS") + ws.get("CLOSING_DBO") + ws.get("CLOSING_CEILING_EFFECT")
        lim = ws.meta["ceiling"]
        if recognised_pre_p24 > 0 and recognised_pre_p24 > lim:
            _refuse("ASSET_CEILING_BREACH", f"net asset {money(recognised_pre_p24)} recognised above the ceiling {money(lim)}")
    if ws.kind == "NET_INTEREST_ONLY":
        required = r2(ws.meta["rate"] * (ws.meta["opening_surplus"] - ws.meta["opening_effect"]))
        reported = ws.total("PL")
        if reported < required:
            _refuse("CEILING_INTEREST_DOUBLE_COUNT", f"interest in profit or loss {money(reported)}; para 123-126 require {money(required)}")
        if reported > required:
            _refuse("CEILING_INTEREST_OMITTED", f"interest in profit or loss {money(reported)}; para 123-126 require {money(required)}")
        return {"accepted": True, "net_interest": reported}
    # reconciliation: opening + movements = closing, per entity, and closing = components
    ents = sorted({l.entity for l in ws.lines})
    for ent in ents:
        op = ws.get("OPENING_NET", ent)
        mv = sum((l.amount for l in ws.lines if l.entity == ent and l.statement in MOVEMENT_STATEMENTS), ZERO)
        cl = ws.get("CLOSING_NET", ent)
        if ws.kind != "DC" and any(l.code == "CLOSING_PLAN_ASSETS" and l.entity == ent for l in ws.lines):
            comp = sum((ws.get(k, ent) for k in ("CLOSING_PLAN_ASSETS", "CLOSING_DBO", "CLOSING_CEILING_EFFECT", "CLOSING_IFRIC14_P24_LIABILITY")), ZERO)
            if comp != cl:
                _refuse("RECONCILIATION_BREAK", f"{ent or ws.plan}: closing {money(cl)} is not assets less obligation and ceiling {money(comp)}")
        if op + mv != cl and "CLOSING_NET_OFFSET" not in ws.codes():
            _refuse("RECONCILIATION_BREAK", f"{ent or ws.plan}: opening {money(op)} + movements {money(mv)} != closing {money(cl)}")
    return {"accepted": True, "closing": ws.get("CLOSING_NET"), "pl": ws.total("PL"), "oci": ws.total("OCI"), "ctr": ws.total("CTR")}


def check(ws: Worksheet) -> dict:
    try:
        return {"accepted": True, "code": None, "detail": gate(ws)}
    except PresentationRefused as e:
        return {"accepted": False, "code": e.code, "detail": str(e)}


def naive_check(ws: Worksheet) -> bool:
    """What a footing-only review accepts: opening + movements = closing for the whole worksheet."""
    if ws.kind == "NET_INTEREST_ONLY":
        return True
    op = ws.get("OPENING_NET")
    mv = sum((l.amount for l in ws.lines if l.statement in MOVEMENT_STATEMENTS), ZERO)
    cl = ws.get("CLOSING_NET") + ws.get("CLOSING_NET_OFFSET")
    return op + mv == cl


# ------------------------------------------------------------------ planted bugs
def bug_a(ctx: dict) -> dict:
    """Technical provisions deficit on the IAS 19 balance sheet."""
    ws = ias19_worksheet(ctx)
    tpd = dec(ctx["plan_a"]["tp_closing"]["deficit"])
    rp = period(ctx)
    honest = replace(ws, lines=[l for l in ws.lines if l.code != "CLOSING_NET"] +
                     [Line("TP_DEFICIT", "BS", tpd, "TECHNICAL_PROVISIONS", rp["start"], rp["end"], rp["end"], "GBP")])
    relabel = replace(ws, lines=[(replace(l, amount=tpd) if l.code == "CLOSING_NET" else l) for l in ws.lines])
    return {"tp_deficit": tpd, "ias19_net": ws.get("CLOSING_NET"), "misstatement": ws.get("CLOSING_NET") - tpd,
            "labelled": check(honest), "relabelled": check(relabel), "naive_labelled": naive_check(honest),
            "naive_relabelled": naive_check(relabel), "ws_labelled": honest, "ws_relabelled": relabel}


def bug_b(ctx: dict) -> dict:
    """Remeasurements routed to profit or loss."""
    ws = ias19_worksheet(ctx)
    moved = replace(ws, lines=[(replace(l, statement="PL") if l.code in REMEASUREMENTS else l) for l in ws.lines])
    v = statement_view(ws)
    bad_pl = -moved.total("PL")
    only_return = replace(ws, lines=[(replace(l, statement="PL") if l.code == "RETURN_ON_ASSETS_EXCL_INTEREST" else l) for l in ws.lines])
    return {"correct_pl_charge": v["pl_total_charge"], "buggy_pl_charge": bad_pl, "swing": v["pl_total_charge"] - bad_pl,
            "correct_oci": v["oci_total"], "buggy_oci": moved.total("OCI"), "tci_unchanged": ws.total("PL") + ws.total("OCI") == moved.total("PL") + moved.total("OCI"),
            "result": check(moved), "naive": naive_check(moved), "only_return": check(only_return),
            "actual_return_in_pl": components(ctx, "PLAN_A")["interest_income"] + components(ctx, "PLAN_A")["RETURN_ON_ASSETS_EXCL_INTEREST"],
            "ws": moved}


def bug_c(ctx: dict) -> dict:
    """Aurelia ACE translated without a separate translation-reserve line."""
    ws = aurelia_group(ctx, with_ctr=False)
    ok = aurelia_group(ctx)
    ace_oci_bad = sum((l.amount for l in ws.lines if l.entity == "ACE" and l.statement == "OCI"), ZERO)
    ace_oci_ok = sum((l.amount for l in ok.lines if l.entity == "ACE" and l.statement == "OCI"), ZERO)
    return {"ctr": ok.get("TRANSLATION_DIFFERENCE"), "ace_oci_correct": ace_oci_ok, "ace_oci_buggy": ace_oci_bad,
            "recyclable_lost": ok.get("TRANSLATION_DIFFERENCE"), "result": check(ws), "naive": naive_check(ws), "ws": ws}


# ------------------------------------------------------------------ acceptance challenge
def _p(pid, label, ws, expect):
    return {"id": pid, "label": label, "ws": ws, "expect": expect}


def panels(ctx: dict) -> list[dict]:
    rp = period(ctx)
    base = ias19_worksheet(ctx)
    asc = asc715_worksheet(ctx)
    er_line = next(l for l in asc.lines if l.code == "EXPECTED_RETURN")
    ni = next(l for l in base.lines if l.code == "NET_INTEREST")
    c = components(ctx, "PLAN_A")
    p10_lines = [l for l in base.lines if l.code != "NET_INTEREST"] + [
        replace(ni, amount=-c["interest_cost"]), replace(er_line, basis="IAS_19", code="EXPECTED_RETURN")]
    # to keep the IAS 19 total comprehensive income intact the planter moves the difference into OCI
    p10_lines = [(replace(l, amount=l.amount - (er_line.amount - c["interest_income"])) if l.code == "RETURN_ON_ASSETS_EXCL_INTEREST" else l) for l in p10_lines]
    unl = replace(base, comparatives=[{"label": "", "basis": "IAS_19", "period_end": "", "measurement_date": "", "code": "NET_DEFINED_BENEFIT",
                                       "amount": base.comparatives[0]["amount"]}])
    nr_full = ias19_worksheet(ctx, "PLAN_A", "SENSITIVITY_NO_REFUND")
    nr_full = replace(nr_full, lines=[(replace(l, amount=ZERO) if l.code in ("CEILING_CHANGE_EXCL_INTEREST", "CLOSING_CEILING_EFFECT") else
                                       replace(l, amount=c["closing_net_gross"]) if l.code == "CLOSING_NET" else l) for l in nr_full.lines])
    est = replace(base, lines=[(replace(l, amount=-dec(ctx["estimate_panel"]["amount"]), status="ESTIMATED") if l.code == "CLOSING_DBO" else l)
                               for l in base.lines])
    nocur = replace(base, lines=[(replace(l, currency=None) if l.code == "ACTUARIAL_FINANCIAL" else l) for l in base.lines])
    grp = aurelia_group(ctx)
    eur_lines = [l for l in grp.lines if l.entity != "ACE"] + list(_aurelia_ws(ctx, "ACE_EUR").lines)
    eur = replace(grp, lines=eur_lines, meta={**grp.meta, "translated_from": None})
    nb_db = Worksheet(ctx["northbridge"]["entity"], "NB-DC", "DC", "IAS_19", "GBP", rp["start"], rp["end"], "FULL_YEAR", [], [], {})
    return [
        _p("P01", "Plan A IAS 19 worksheet FY2025/26 (base: unconditional refund)", base, None),
        _p("P02", "Plan A ASC 715 worksheet, same year, separately labelled", asc, None),
        _p("P03", "Plan A FRS 102 Section 28 worksheet (sponsor's individual accounts)", frs102_worksheet(ctx), None),
        _p("P04", "Plan A IAS 19 no-refund sensitivity with the ceiling applied", ias19_worksheet(ctx, "PLAN_A", "SENSITIVITY_NO_REFUND"), None),
        _p("P05", "MLDB IAS 19 with the IFRIC 14 para 24 liability (no refund right)", ias19_worksheet(ctx, "MLDB", "NO_REFUND"), None),
        _p("P06", "Aurelia group: gross presentation, ACE translated with a translation reserve", grp, None),
        _p("P07", "bug a: technical provisions deficit on the IAS 19 balance sheet (labelled TP)", bug_a(ctx)["ws_labelled"], "MIXED_BASIS"),
        _p("P08", "bug a relabelled IAS 19 (the label is changed, the number is not)", bug_a(ctx)["ws_relabelled"], "RECONCILIATION_BREAK"),
        _p("P09", "bug b: remeasurements routed to profit or loss", bug_b(ctx)["ws"], "REMEASUREMENT_IN_PROFIT_OR_LOSS"),
        _p("P10", "ASC 715 expected return credit in an IAS 19 profit or loss", replace(base, lines=p10_lines), "MIXED_BASIS"),
        _p("P11", "bug c: Aurelia translation difference folded into remeasurements", bug_c(ctx)["ws"], "MISSING_TRANSLATION_RESERVE"),
        _p("P12", "comparative column without a period or basis label", unl, "UNLABELLED_COMPARATIVE"),
        _p("P13", "ACE 31 December 2025 statutory figure in the 31 March 2026 group worksheet", ace_wrong_period(ctx), "PERIOD_MISMATCH"),
        _p("P14", "full surplus recognised although there is no refund right", nr_full, "ASSET_CEILING_BREACH"),
        _p("P15", "FY2026/27: interest on the effect of the ceiling charged twice", ceiling_interest(ctx, "DOUBLE_COUNT"), "CEILING_INTEREST_DOUBLE_COUNT"),
        _p("P16", "Aurelia: ACE surplus offset against AUK deficit without a para 131 right", aurelia_group(ctx, offset=True), "OFFSET_WITHOUT_RIGHT"),
        _p("P17", "Chapter 15 dashboard obligation estimate presented as the IAS 19 DBO", est, "ESTIMATE_AS_MEASUREMENT"),
        _p("P18", "Northbridge DC plan pushed through a DB worksheet", nb_db, "INAPPLICABLE_DC_PLAN"),
        _p("P19", "Northbridge DC expense and accrual (IAS 19 paras 51-53)", northbridge_dc(ctx), None),
        _p("P20", "a remeasurement line with no currency label", nocur, "MISSING_LABEL"),
        _p("P21", "ACE lines in EUR inside the GBP group worksheet", eur, "CURRENCY_MISMATCH"),
        _p("P22", "FY2026/27: net interest on the net asset after the ceiling", ceiling_interest(ctx, "CORRECT"), None),
    ]


def acceptance_challenge(ctx: dict) -> dict:
    rows = []
    for p in panels(ctx):
        r = check(p["ws"])
        rows.append({"id": p["id"], "label": p["label"], "expect": p["expect"], "got": r["code"],
                     "ok": r["code"] == p["expect"], "naive_passes": naive_check(p["ws"]), "detail": r["detail"] if not r["accepted"] else None})
    bad = [r for r in rows if r["expect"]]
    return {"rows": rows, "n": len(rows), "as_expected": sum(r["ok"] for r in rows), "accepted": sum(r["got"] is None for r in rows),
            "refused": sum(r["got"] is not None for r in rows), "naive_accepts_bad": sum(r["naive_passes"] for r in bad),
            "passed": all(r["ok"] for r in rows)}


# ------------------------------------------------------------------ summary
def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    ws = ias19_worksheet(ctx)
    v = statement_view(ws)
    u = asc715(ctx)
    nr = ceiling(ctx, "PLAN_A", "SENSITIVITY_NO_REFUND")
    ml_r, ml_n = ias19_worksheet(ctx, "MLDB", "UNCONDITIONAL_REFUND"), ias19_worksheet(ctx, "MLDB", "NO_REFUND")
    au = aurelia_summary(ctx)
    tr = aurelia_translation(ctx)
    ac = acceptance_challenge(ctx)
    ci = {m: ceiling_interest(ctx, m).total("PL") for m in ("CORRECT", "DOUBLE_COUNT", "GROSS_SURPLUS")}
    mp = maturity_profile(ctx)
    return {
        "fixture": ctx["fixture_id"],
        "plan_a": {"pl_charge": v["pl_total_charge"], "operating": v["operating_charge"], "finance": v["finance_charge"],
                   "oci": v["oci_total"], "contributions": v["contributions"], "opening": v["opening"], "closing": v["closing"],
                   "pl": v["pl_charge"], "oci_lines": v["oci"]},
        "ceiling_no_refund": {"effect": nr["effect_closing"], "recognised": nr["recognised_net"], "oci": nr["remeasurement_of_effect"]},
        "ceiling_interest_fy27": ci,
        "asc715": {k: u[k] for k in ("service_cost", "interest_cost", "expected_return", "corridor", "amortisation", "npbc", "actual_return",
                                     "asset_gain_loss", "liability_gain_loss", "net_gain_loss", "aoci_closing_loss", "oci_total", "non_operating")},
        "mldb": {"refund_closing": ml_r.get("CLOSING_NET"), "no_refund_closing": ml_n.get("CLOSING_NET"),
                 "p24": ceiling(ctx, "MLDB", "NO_REFUND")["p24_liability"], "pv_committed": ceiling(ctx, "MLDB", "NO_REFUND")["pv_committed"],
                 "pl_charge": statement_view(ml_r)["pl_total_charge"], "oci_refund": statement_view(ml_r)["oci_total"]},
        "aurelia": {"group": au["group"], "asset": au["presented_asset"], "liability": au["presented_liability"], "ctr_sources": tr["sources"]},
        "northbridge": {"expense": -northbridge_dc(ctx).get("DC_EXPENSE"), "accrual": -northbridge_dc(ctx).get("CLOSING_NET")},
        "maturity": {"duration": mp["weighted_average_duration"], "effective_duration": mp["effective_duration_50bp"]},
        "acceptance": {"n": ac["n"], "as_expected": ac["as_expected"], "accepted": ac["accepted"], "refused": ac["refused"],
                       "naive_accepts_bad": ac["naive_accepts_bad"]},
    }


def fingerprint(ctx: dict | None = None) -> str:
    s = json.dumps(summary(ctx), sort_keys=True, default=str)
    return hashlib.sha256(s.encode()).hexdigest()[:16]


def main(argv=None) -> int:
    ctx = load()
    tie_check(ctx)
    s = summary(ctx)
    pa = s["plan_a"]
    print(f"CH16 accounting worksheet ({s['fixture']})")
    print(f"Plan A IAS 19 FY2025/26: P&L charge {money(pa['pl_charge'])} (operating {money(pa['operating'])}, finance {money(pa['finance'])}); "
          f"OCI {money(pa['oci'])}; contributions {money(pa['contributions'])}; {money(pa['opening'])} -> {money(pa['closing'])}")
    u = s["asc715"]
    print(f"ASC 715: NPBC {money(u['npbc'])} (ER {money(u['expected_return'])}, amortisation {money(u['amortisation'])}); AOCI loss -> {money(u['aoci_closing_loss'])}")
    print(f"Aurelia group: asset {money(s['aurelia']['asset'])}, liability {money(s['aurelia']['liability'])}, CTR {money(s['aurelia']['group']['ctr'])}")
    a = s["acceptance"]
    print(f"Acceptance: {a['as_expected']}/{a['n']} as expected ({a['accepted']} accepted, {a['refused']} refused); naive check accepts {a['naive_accepts_bad']} bad panels")
    print("fingerprint", fingerprint(ctx))
    return 0


if __name__ == "__main__":
    sys.exit(main())
