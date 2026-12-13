#!/usr/bin/env python3
"""Independent oracle for Chapter 16 (accounting presentation).

Reads fixture_ch16.json as raw JSON and imports nothing from the Chapter 16 lab. Arithmetic differs on purpose: amounts
are exact rationals (fractions.Fraction) built straight from the pinned CH13 bridge lines; fractional compounding for
the ASC 715 expected return uses Decimal exp/ln at 60 digits rather than the power operator; the IAS 19 statements are
re-derived from the IAS 19 para 141 reconciliations (assets, obligation, ceiling) rather than from the bridge mapping;
the sensitivity revaluations come from the Chapter 14 and Chapter 10 *oracles*, not the labs; and the panel rules are
restated as a short ordered list of predicates over plain dictionaries.
"""
from __future__ import annotations

import importlib.util
import json
from datetime import date
from decimal import Decimal as D, Context, ROUND_HALF_EVEN, ROUND_HALF_UP, localcontext
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FX = json.loads((HERE / "fixture_ch16.json").read_text(encoding="utf-8"))
C60 = Context(prec=60, rounding=ROUND_HALF_EVEN)


def f(x) -> F:
    return F(str(x))


def pence(x: F) -> F:
    """Round half up to the penny, exactly."""
    n = x * 100
    q = (abs(n.numerator) * 2 + n.denominator) // (2 * n.denominator)
    return F(q if n >= 0 else -q, 100)


def lines(key: str) -> dict:
    b = FX["aurelia"][key] if key in ("AUK", "ACE_EUR", "ACE_GBP") else FX[key.lower()]["ias19_bridge"]
    return {k: (f(v["assets"]), f(v["dbo"])) for k, v in b["items"].items()}, {k: f(b[k]) for k in ("assets_opening", "dbo_opening", "assets_closing", "dbo_closing")}


# ------------------------------------------------------------------ IAS 19 via the para 141 reconciliations
def ias19(key: str = "PLAN_A") -> dict:
    it, e = lines(key)
    member = f(FX["plan_a"]["contributions_split"]["member"]) if key == "PLAN_A" else F(0)
    A = {"interest_income": it["NET_INTEREST"][0], "return_excl": it["RETURN_ON_ASSETS_EXCESS"][0],
         "contrib_total": it["CONTRIBUTIONS"][0], "benefits": it["BENEFITS_PAID"][0], "settle": it["SETTLEMENT_PAYMENT"][0],
         "admin": it["ADMIN_EXPENSES"][0], "fx": it["FX_TRANSLATION"][0]}
    L = {"csc": it["SERVICE_COST"][1], "ic": it["NET_INTEREST"][1], "psc": it["PAST_SERVICE_COST"][1],
         "settle_gl": it["SETTLEMENT_GAIN_LOSS"][1], "benefits": it["BENEFITS_PAID"][1], "settle": it["SETTLEMENT_PAYMENT"][1],
         "exp": it["EXPERIENCE"][1], "demo": it["DEMOGRAPHIC_ASSUMPTION"][1],
         "fin": it["FINANCIAL_ASSUMPTION_DISCOUNT"][1] + it["FINANCIAL_ASSUMPTION_INFLATION"][1], "fx": it["FX_TRANSLATION"][1]}
    assert e["assets_opening"] + sum(A.values()) == e["assets_closing"], key
    assert e["dbo_opening"] + sum(L.values()) == e["dbo_closing"], key
    pl_charge = (L["csc"] - member) + L["psc"] + L["settle_gl"] - A["admin"] + (L["ic"] - A["interest_income"])
    oci_gain = A["return_excl"] - L["exp"] - L["demo"] - L["fin"]
    return {"opening": e["assets_opening"] - e["dbo_opening"], "closing": e["assets_closing"] - e["dbo_closing"],
            "pl_charge": pl_charge, "operating": (L["csc"] - member) + L["psc"] + L["settle_gl"] - A["admin"],
            "finance": L["ic"] - A["interest_income"], "oci": oci_gain, "ctr": A["fx"] - L["fx"],
            "employer": A["contrib_total"] - member, "member": member, "A": A, "L": L, "e": e,
            "demo": -L["demo"], "fin": -L["fin"], "exp": -L["exp"], "ret": A["return_excl"]}


def ias19_identity(key: str) -> bool:
    r = ias19(key)
    return r["opening"] - r["pl_charge"] + r["oci"] + r["ctr"] + r["employer"] == r["closing"]


# ------------------------------------------------------------------ ceiling and IFRIC 14 para 24
def plan_a_ceiling(scenario: str) -> dict:
    s = ias19("PLAN_A")["closing"]
    cfg = FX["plan_a"]["ceiling"]["scenarios"][scenario]["ceiling"]
    lim = s if cfg == "SURPLUS" else f(cfg)
    eff = max(s - lim, F(0))
    return {"surplus": s, "ceiling": lim, "effect": eff, "recognised": s - eff, "oci_change": -eff}


def dexp_pow(base: F, t: F) -> D:
    with localcontext(C60):
        b = D(base.numerator) / D(base.denominator)
        tt = D(t.numerator) / D(t.denominator)
        return (tt * b.ln()).exp()


def mldb_p24() -> dict:
    rp = FX["mldb"]["recovery_plan"]
    r = f(rp["discount_rate"])
    o0 = date.fromisoformat(rp["agreed_at"]).toordinal()
    pv = D(0)
    with localcontext(C60):
        for i in rp["instalments"]:
            t = F(date.fromisoformat(i["date"]).toordinal() - o0, 365)
            pv += D(i["amount"]) / dexp_pow(1 + r, t)
    pvq = pence(F(pv))
    deficit = ias19("MLDB")["closing"]
    p24 = max(pvq + deficit, F(0))
    return {"pv": pvq, "p24": p24, "recognised_no_refund": deficit - p24, "recognised_refund": deficit}


def ceiling_interest() -> dict:
    ny = FX["plan_a"]["next_year_illustration"]
    r = f(ny["discount_rate"])
    s = ias19("PLAN_A")["closing"]
    gross = pence(r * s)
    return {"gross": gross, "on_effect": pence(r * s), "correct": gross - pence(r * s), "double": -pence(r * s), "omitted": gross}


# ------------------------------------------------------------------ ASC 715
def asc715() -> dict:
    a = FX["plan_a"]["asc715"]
    r = ias19("PLAN_A")
    e_ = f(a["expected_return_rate"])
    A0 = r["e"]["assets_opening"]
    end = date.fromisoformat(FX["reporting_period"]["end"]).toordinal()
    with localcontext(C60):
        acc = D(0)
        for fl in FX["plan_a"]["asset_flows"]:
            t = F(end - date.fromisoformat(fl["date"]).toordinal(), 365)
            acc += D(fl["amount"]) * (dexp_pow(1 + e_, t) - 1)
    er = pence(A0 * e_ + F(acc))
    corridor = pence(f(a["corridor_percent"]) * max(r["e"]["dbo_opening"], A0))
    loss0 = f(a["opening_aoci_net_loss"])
    amort = pence(max(loss0 - corridor, F(0)) / f(a["average_remaining_service_years"]))
    sc = r["L"]["csc"] - r["member"]
    npbc = sc + r["L"]["ic"] - er + amort
    actual = r["A"]["interest_income"] + r["A"]["return_excl"] + r["A"]["admin"]
    asset_gl = actual - er
    liab_gl = -(r["L"]["exp"] + r["L"]["demo"] + r["L"]["fin"] + r["L"]["settle_gl"])
    loss1 = loss0 - amort - asset_gl - liab_gl
    fs1 = r["opening"] - npbc + (asset_gl + liab_gl + amort) + r["employer"]
    return {"er": er, "corridor": corridor, "amort": amort, "npbc": npbc, "sc": sc, "actual": actual, "asset_gl": asset_gl,
            "liab_gl": liab_gl, "aoci1": loss1, "oci": asset_gl + liab_gl + amort, "fs1": fs1,
            "non_operating": r["L"]["ic"] - er + amort}


# ------------------------------------------------------------------ Aurelia (IAS 21)
def aurelia() -> dict:
    fx = FX["aurelia"]["fx"]
    cr, o = f(fx["rates"]["2026-03-31"]), f(fx["rates"]["2025-03-31"])
    eur, gbp, auk = ias19("ACE_EUR"), ias19("ACE_GBP"), ias19("AUK")
    src_open = eur["opening"] / cr - gbp["opening"]
    src_pl = -eur["pl_charge"] / cr + gbp["pl_charge"]
    src_con = eur["employer"] / cr - gbp["employer"]
    src_oci = eur["oci"] / cr - gbp["oci"]
    return {"ctr": gbp["ctr"], "sources": [pence(src_open), pence(src_pl), pence(src_con), pence(src_oci)],
            "exact_total": src_open + src_pl + src_con + src_oci, "closing_check": pence(eur["closing"] / cr) == gbp["closing"],
            "group_pl": auk["pl_charge"] + gbp["pl_charge"], "group_oci": auk["oci"] + gbp["oci"],
            "group_contrib": auk["employer"] + gbp["employer"], "group_open": auk["opening"] + gbp["opening"],
            "group_close": auk["closing"] + gbp["closing"], "asset": max(gbp["closing"], F(0)) + max(auk["closing"], F(0)),
            "liability": min(gbp["closing"], F(0)) + min(auk["closing"], F(0)), "opening_rate": o,
            "dec_closing": pence((f(FX["aurelia"]["ace_local_measurement_31_dec_2025"]["assets_eur"]) - f(FX["aurelia"]["ace_local_measurement_31_dec_2025"]["dbo_eur"])) / f(fx["rates"]["2025-12-31"]))}


# ------------------------------------------------------------------ disclosure
def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def sensitivities() -> dict:
    o14 = _load("_ch14_oracle_for_ch16", ROOT / "code/ch14_hedge_effectiveness/oracle.py")
    o10 = _load("_ch10_oracle_for_ch16", ROOT / "code/ch10_measurement_bases/oracle.py")
    base = o14.L("PLAN_A", "ACCOUNTING_IAS19")
    out = {"base": base,
           "DISCOUNT_MINUS_50BP": o14.L("PLAN_A", "ACCOUNTING_IAS19", nom=-50) - base,
           "DISCOUNT_PLUS_50BP": o14.L("PLAN_A", "ACCOUNTING_IAS19", nom=50) - base,
           "INFLATION_MINUS_50BP": o14.L("PLAN_A", "ACCOUNTING_IAS19", inf_bp=-50) - base,
           "INFLATION_PLUS_50BP": o14.L("PLAN_A", "ACCOUNTING_IAS19", inf_bp=50) - base}
    spec = {"curve": "ACCOUNTING_IAS19", "mortality": "TECHNICAL_PROVISIONS", "benefits": "ACCOUNTING_IAS19", "expenses": "ACCOUNTING_IAS19"}
    out["LONGEVITY_ONE_YEAR_SETBACK"] = o10.L("PLAN_A", spec) - base
    return out


def maturity() -> dict:
    d = FX["plan_a"]["disclosure"]
    r = f(d["single_equivalent_rate"])
    cf = {int(t): f(v) for t, v in d["cash_flows"].items()}
    v = {t: a / (1 + r) ** t for t, a in cf.items()}
    tot = sum(v.values())
    return {"pv": pence(tot), "duration": sum(t * x for t, x in v.items()) / tot,
            "buckets": {n: pence(sum((a for t, a in cf.items() if lo <= t <= hi), F(0))) for n, lo, hi in d["maturity_buckets"]}}


def northbridge() -> dict:
    nb = FX["northbridge"]
    return {"expense": f(nb["contributions_due_for_service"]),
            "closing_accrual": f(nb["opening_accrual"]) + f(nb["contributions_due_for_service"]) - f(nb["contributions_paid"])}


# ------------------------------------------------------------------ panels restated as predicates
RULES = [
    ("INAPPLICABLE_DC_PLAN", lambda p: p.get("plan_type") == "DC" and p.get("basis") != "IAS_19_DC"),
    ("MISSING_LABEL", lambda p: p.get("missing_label", False)),
    ("UNLABELLED_COMPARATIVE", lambda p: p.get("comparative_unlabelled", False)),
    ("MIXED_BASIS", lambda p: bool(p.get("foreign_basis_lines"))),
    ("PERIOD_MISMATCH", lambda p: bool(p.get("off_period_lines"))),
    ("CURRENCY_MISMATCH", lambda p: bool(p.get("foreign_currency_lines"))),
    ("ESTIMATE_AS_MEASUREMENT", lambda p: p.get("estimated", False)),
    ("REMEASUREMENT_IN_PROFIT_OR_LOSS", lambda p: p.get("remeasurement_in_pl", False)),
    ("MISSING_TRANSLATION_RESERVE", lambda p: p.get("translated", False) and not p.get("ctr_line", True)),
    ("OFFSET_WITHOUT_RIGHT", lambda p: p.get("offset", False) and not p.get("offset_right", False)),
    ("ASSET_CEILING_BREACH", lambda p: "recognised" in p and p["recognised"] > p["ceiling"] and p["recognised"] > 0),
    ("CEILING_INTEREST_DOUBLE_COUNT", lambda p: "pl_interest" in p and p["pl_interest"] < p["required_interest"]),
    ("CEILING_INTEREST_OMITTED", lambda p: "pl_interest" in p and p["pl_interest"] > p["required_interest"]),
    ("RECONCILIATION_BREAK", lambda p: "closing" in p and p["closing"] != p["components"]),
]


def classify(p: dict):
    for code, pred in RULES:
        if pred(p):
            return code
    return None


def panels() -> dict:
    a = ias19("PLAN_A")
    tp = f(FX["plan_a"]["tp_closing"]["deficit"])
    ci = ceiling_interest()
    nr = plan_a_ceiling("SENSITIVITY_NO_REFUND")
    P = {
        "P01": {"basis": "IAS_19", "closing": a["closing"], "components": a["closing"]},
        "P02": {"basis": "ASC_715", "closing": asc715()["fs1"], "components": a["closing"]},
        "P03": {"basis": "FRS_102_S28", "closing": a["closing"], "components": a["closing"]},
        "P04": {"basis": "IAS_19", "recognised": nr["recognised"], "ceiling": nr["ceiling"]},
        "P05": {"basis": "IAS_19", "closing": mldb_p24()["recognised_no_refund"], "components": mldb_p24()["recognised_no_refund"]},
        "P06": {"basis": "IAS_19", "translated": True, "ctr_line": True, "offset": False},
        "P07": {"basis": "IAS_19", "foreign_basis_lines": ["TP_DEFICIT"]},
        "P08": {"basis": "IAS_19", "closing": tp, "components": a["closing"]},
        "P09": {"basis": "IAS_19", "remeasurement_in_pl": True},
        "P10": {"basis": "IAS_19", "foreign_basis_lines": ["EXPECTED_RETURN"]},
        "P11": {"basis": "IAS_19", "translated": True, "ctr_line": False},
        "P12": {"basis": "IAS_19", "comparative_unlabelled": True},
        "P13": {"basis": "IAS_19", "off_period_lines": ["ACE 2025-01-01..2025-12-31"]},
        "P14": {"basis": "IAS_19", "recognised": nr["surplus"], "ceiling": nr["ceiling"]},
        "P15": {"basis": "IAS_19", "pl_interest": ci["correct"] + ci["double"], "required_interest": ci["correct"]},
        "P16": {"basis": "IAS_19", "translated": True, "ctr_line": True, "offset": True, "offset_right": FX["aurelia"]["offset_right"]},
        "P17": {"basis": "IAS_19", "estimated": True},
        "P18": {"basis": "IAS_19", "plan_type": "DC"},
        "P19": {"basis": "IAS_19_DC", "plan_type": "DC"},
        "P20": {"basis": "IAS_19", "missing_label": True},
        "P21": {"basis": "IAS_19", "foreign_currency_lines": ["ACE EUR"]},
        "P22": {"basis": "IAS_19", "pl_interest": ci["correct"], "required_interest": pence(f(FX["plan_a"]["next_year_illustration"]["discount_rate"]) * (nr["surplus"] - nr["effect"]))},
    }
    return {k: classify(v) for k, v in P.items()}


def expected() -> dict:
    a = ias19("PLAN_A")
    return {
        "plan_a": a, "identities": {k: ias19_identity(k) for k in ("PLAN_A", "MLDB", "AUK", "ACE_EUR", "ACE_GBP")},
        "mldb": ias19("MLDB"), "mldb_p24": mldb_p24(), "auk": ias19("AUK"), "ace_eur": ias19("ACE_EUR"), "ace_gbp": ias19("ACE_GBP"),
        "ceiling_base": plan_a_ceiling("BASE_UNCONDITIONAL_REFUND"), "ceiling_nr": plan_a_ceiling("SENSITIVITY_NO_REFUND"),
        "ceiling_interest": ceiling_interest(), "asc715": asc715(), "aurelia": aurelia(), "maturity": maturity(),
        "northbridge": northbridge(), "panels": panels(),
        "bug_a_misstatement": a["closing"] - f(FX["plan_a"]["tp_closing"]["deficit"]),
        "bug_b_buggy_pl": a["pl_charge"] - a["oci"],
        "para114_strict_net": a["closing"] - f(FX["plan_a"]["contributions_split"]["unpaid_at_period_end"]["employer"]) - f(FX["plan_a"]["contributions_split"]["unpaid_at_period_end"]["member_withheld"]),
    }


if __name__ == "__main__":
    e = expected()
    a = e["plan_a"]
    print("IAS 19 P&L", float(a["pl_charge"]), "OCI", float(a["oci"]), "closing", float(a["closing"]))
    print("ASC 715 NPBC", float(e["asc715"]["npbc"]), "ER", float(e["asc715"]["er"]))
    print("panels", e["panels"])
