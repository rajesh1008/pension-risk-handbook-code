#!/usr/bin/env python3
"""Chapter 10 lab: the basis crosswalk (fixture CH10-1.0.0, consuming CH9-1.0.0).

One set of cash-flow data, one valuation date (31 March 2026), five measurement purposes:

  1. ACCOUNTING_IAS19     sponsor accounts: gilts + SYNTHETIC AA spread, best-estimate mortality
  2. TECHNICAL_PROVISIONS scheme funding: gilts + 0.75% (SYNTHETIC prudent margin), one-year setback
  3. LOW_DEPENDENCY       long-term objective: gilts + 0.50% (SYNTHETIC), one-year setback
  4. PPF_S179_SYN         protection levy (SYNTHETIC teaching approximation): PPF-style compensation, gilts + 0.30%,
                          one-year setback, A12-shaped expense scale
  5. BUYOUT_SYN           settlement (SYNTHETIC insurer-style pricing): gilts - 0.20%, two-year setback, 2.5% loading

The crosswalk reports, for each basis: liability, assets, surplus or deficit, funding ratio, single equivalent
rate, effective duration, PV01 and IE01. The attribution bridge decomposes the gap between any two bases into
curve, mortality, benefit and expense steps by sequential substitution, with an exact zero residual.

Acceptance challenge: no cross-basis comparison without a purpose label on each valuation and an explicit
BasisChangeDeclaration naming both bases and both purposes; a missing declaration raises
UnlabelledBasisComparisonError (compare) or returns a BLOCKED record (compare_or_block).

Planted bugs: (a) mixed-basis funding ratio, (b) basis change booked as experience/investment loss,
(c) one flat buyout/IAS 19 multiplier reused across plans and member mixes.

All spreads, margins, loadings and asset values are SYNTHETIC. Decimal arithmetic (CH9 context, 50 digits).
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from dataclasses import dataclass, field
from decimal import Decimal as D, localcontext
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch09_curves import curve_grid as cg  # noqa: E402

FIXTURE = Path(__file__).with_name("fixture_ch10.json")
ROOT = Path(__file__).resolve().parents[2]
CTX = cg.CTX
BP = cg.BP
ZERO, ONE = D(0), D(1)
COMPONENTS = ("curve", "mortality", "benefits", "expenses")
CATEGORY = "BASIS_CHANGE"


class MeasurementError(Exception):
    """Base class for measurement-basis errors."""


class UnlabelledBasisComparisonError(MeasurementError):
    """Two valuations compared without purpose labels and an explicit basis-change declaration."""


class DeclarationMismatchError(MeasurementError):
    """A declaration that does not describe the two valuations it is attached to."""


class ValuationDateMismatchError(MeasurementError):
    """A crosswalk comparison across two valuation dates (that is a roll-forward, not a basis change)."""


class CashFlowReconciliationError(MeasurementError):
    """The two valuations do not rest on the same membership and benefit data."""


class InapplicableBasisError(MeasurementError):
    """The basis has no meaning for this plan (DC plan, or a UK statutory basis for a non-UK plan)."""


CurrencyMismatchError = cg.CurrencyMismatchError


# ------------------------------------------------------------------ context
@dataclass
class Ctx:
    fx: dict
    fx9: dict

    @property
    def date(self) -> str:
        return self.fx["valuation_date"]


def load(path: Path | None = None) -> Ctx:
    fx = json.loads((path or FIXTURE).read_text(encoding="utf-8"))
    fx9 = json.loads((ROOT / fx["consumes"]["path"]).read_text(encoding="utf-8"))
    if fx9["fixture_id"] != fx["consumes"]["fixture"]:
        raise MeasurementError("consumed fixture id mismatch")
    if fx9["valuation_date"] != fx["valuation_date"]:
        raise ValuationDateMismatchError("CH9 curves and CH10 bases must share the valuation date")
    return Ctx(fx, fx9)


def plan_members(ctx: Ctx, plan: str) -> list[dict]:
    if plan == "PLAN_A":
        ms = copy.deepcopy(ctx.fx9["plan_a"])
        for m in ms:
            m["weights"]["SB2"] = ctx.fx["weights_extra"]["plan_a"]["SB2"][m["member_token"]]
    elif plan == "MLDB":
        ms = copy.deepcopy(ctx.fx9["mldb"])
        for m in ms:
            m["weights"].update(ctx.fx["weights_extra"]["mldb"][m["member_token"]])
    elif plan == "NB-DC":
        raise InapplicableBasisError("INAPPLICABLE_DC_PLAN: NB-DC is defined contribution; there is no promised benefit to measure on any basis")
    else:
        raise MeasurementError(f"unknown plan {plan}")
    return ms


def data_digest(members: list[dict]) -> str:
    """Digest of the membership and benefit data (not of any assumption): what must match before bases are compared."""
    rows = sorted((m["member_token"], m["status"], str(m["age_at_valuation"]), str(m["first_plan_year"]),
                   json.dumps(m["segments"], sort_keys=True), str(m.get("first_increase_months"))) for m in members)
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:16]


def spec_of(ctx: Ctx, basis: str) -> dict:
    if basis not in ctx.fx["bases"]:
        raise MeasurementError(f"unknown basis {basis}")
    return {c: basis for c in COMPONENTS}


# ------------------------------------------------------------------ components
def curve_for(ctx: Ctx, basis: str, shift=None) -> cg.Curve:
    b = ctx.fx["bases"][basis]
    cs = cg.curves(ctx.fx9)
    g = cs[b["curve"][0]]
    if shift is not None:
        g = g.shifted(shift)
    for extra in b["curve"][1:]:
        g = g.plus(cs[extra])
    m = cg.dec(b.get("margin", "0"))
    if m != 0:
        g = g.shifted(lambda t: m)
    g.name = basis
    return g


def apply_benefits(members: list[dict], bspec: dict) -> list[dict]:
    lvl = cg.dec(bspec["non_pensioner_level"])
    if lvl == ONE:
        return members
    out = copy.deepcopy(members)
    with localcontext(CTX):
        for m in out:
            if m["status"] != "RETIRED":
                m["segments"] = {s: cg.dec(v) * lvl for s, v in m["segments"].items()}
    return out


def ppf_expenses(ctx: Ctx, liab: D, members: list[dict]) -> D:
    sc = ctx.fx["ppf_a12_scale"]
    with localcontext(CTX):
        w = ZERO
        for lo, hi, rate in sc["bands"]:
            lo, hi = cg.dec(lo), cg.dec(hi)
            if liab > lo:
                w += (min(liab, hi) - lo) * cg.dec(rate)
        w = min(w, cg.dec(sc["wind_up_max"]))
        inst = ZERO
        for m in members:
            if m["status"] == "RETIRED":
                age = int(m["age_at_valuation"])
                inst += next(cg.dec(a) for lo, hi, a in sc["pensioner_age_bands"] if lo <= age < hi)
            else:
                inst += cg.dec(sc["non_pensioner_per_member"])
        return w + inst


def expenses(ctx: Ctx, basis: str, pv_benefits: D, members: list[dict]) -> D:
    e = ctx.fx["bases"][basis]["expenses"]
    if e["kind"] == "NONE":
        return ZERO
    if e["kind"] == "PROPORTIONAL":
        with localcontext(CTX):
            return pv_benefits * cg.dec(e["rate"])
    if e["kind"] == "PPF_A12_SCALE":
        return ppf_expenses(ctx, pv_benefits, members)
    raise MeasurementError(f"unknown expense kind {e['kind']}")


def liability(ctx: Ctx, plan: str, spec: dict, nominal_shift=None, inflation_shift=None, members=None) -> dict:
    """PV of benefits plus expenses for a (possibly hybrid) spec: each component names the basis it is taken from."""
    ms = members if members is not None else plan_members(ctx, plan)
    b = ctx.fx["bases"]
    ben = b[spec["benefits"]]["benefits"]
    ms2 = apply_benefits(ms, ben)
    caps = ben["caps_override"] or None
    cf = cg.cash_flows(ctx.fx9, cg.cpi(ctx.fx9, inflation_shift), ms2, b[spec["mortality"]]["mortality"], caps)
    curve = curve_for(ctx, spec["curve"], nominal_shift)
    pvb = cg.pv(cf, curve)
    exp = expenses(ctx, spec["expenses"], pvb, ms)
    with localcontext(CTX):
        return {"pv_benefits": pvb, "expenses": exp, "total": pvb + exp, "cf": cf, "curve": curve}


# ------------------------------------------------------------------ valuations
@dataclass
class Valuation:
    plan: str
    basis: str
    purpose_label: str | None
    valuation_date: str
    data_digest: str
    liability: D
    pv_benefits: D
    expenses: D
    assets: D
    surplus: D
    funding_ratio: D
    sedr: D
    duration: D
    pv01: D
    ie01: D
    undiscounted: D
    synthetic: bool = True
    card: dict = field(default_factory=dict)


def value(ctx: Ctx, plan: str, basis: str, risk: bool = True, members=None) -> Valuation:
    ms = members if members is not None else plan_members(ctx, plan)
    s = spec_of(ctx, basis)
    base = liability(ctx, plan, s, members=ms)
    L = base["total"]
    A = cg.dec(ctx.fx["assets"][plan]["value"])
    p01 = i01 = dur = ZERO
    with localcontext(CTX):
        if risk:
            dn = liability(ctx, plan, s, nominal_shift=cg.parallel(-BP), members=ms)["total"]
            up = liability(ctx, plan, s, nominal_shift=cg.parallel(BP), members=ms)["total"]
            iu = liability(ctx, plan, s, inflation_shift=cg.parallel(BP), members=ms)["total"]
            idn = liability(ctx, plan, s, inflation_shift=cg.parallel(-BP), members=ms)["total"]
            p01, i01 = (dn - up) / 2, (iu - idn) / 2
            dur = p01 / (L * BP)
        card = ctx.fx["purpose_cards"][basis]
        return Valuation(plan, basis, card["purpose_label"], ctx.date, data_digest(ms), L, base["pv_benefits"], base["expenses"], A,
                         A - L, A / L * 100, cg.sedr(base["cf"], base["pv_benefits"]), dur, p01, i01,
                         sum(base["cf"]["total"].values(), ZERO), True, card)


def crosswalk(ctx: Ctx, plan: str = "PLAN_A", risk: bool = True) -> list[Valuation]:
    return [value(ctx, plan, b, risk) for b in ctx.fx["order"]]


# ------------------------------------------------------------------ attribution bridge
def bridge(ctx: Ctx, plan: str, from_basis: str, to_basis: str, order=None) -> dict:
    """Sequential substitution from one basis to another; every step is a BASIS_CHANGE, never experience or investment."""
    order = tuple(order or ctx.fx["bridge_order"])
    if sorted(order) != sorted(COMPONENTS):
        raise MeasurementError(f"bridge order must be a permutation of {COMPONENTS}")
    ms = plan_members(ctx, plan)
    spec = spec_of(ctx, from_basis)
    start = liability(ctx, plan, spec, members=ms)["total"]
    prev, steps = start, []
    for comp in order:
        spec = dict(spec)
        spec[comp] = to_basis
        v = liability(ctx, plan, spec, members=ms)["total"]
        with localcontext(CTX):
            steps.append({"component": comp, "category": CATEGORY, "value_after": v, "delta": v - prev})
        prev = v
    end = liability(ctx, plan, spec_of(ctx, to_basis), members=ms)["total"]
    with localcontext(CTX):
        explained = sum((s["delta"] for s in steps), ZERO)
        return {"plan": plan, "from": from_basis, "to": to_basis, "order": order, "start": start, "end": end, "steps": steps,
                "explained": explained, "gap": end - start, "residual": end - start - explained,
                "experience": ZERO, "investment": ZERO}


def bridge_matrix(ctx: Ctx, plan: str = "PLAN_A", anchor: str = "ACCOUNTING_IAS19") -> list[dict]:
    return [bridge(ctx, plan, anchor, b) for b in ctx.fx["order"] if b != anchor]


def order_dependence(ctx: Ctx, plan: str = "PLAN_A", a: str = "ACCOUNTING_IAS19", b: str = "BUYOUT_SYN") -> dict:
    f = bridge(ctx, plan, a, b)
    r = bridge(ctx, plan, a, b, order=tuple(reversed(ctx.fx["bridge_order"])))
    by_f = {s["component"]: s["delta"] for s in f["steps"]}
    by_r = {s["component"]: s["delta"] for s in r["steps"]}
    with localcontext(CTX):
        return {"forward": by_f, "reversed": by_r, "difference": {k: by_r[k] - by_f[k] for k in by_f},
                "gap": f["gap"], "residual_forward": f["residual"], "residual_reversed": r["residual"]}


# ------------------------------------------------------------------ acceptance challenge
@dataclass(frozen=True)
class BasisChangeDeclaration:
    from_basis: str
    to_basis: str
    from_purpose: str
    to_purpose: str
    declared_by: str
    reason: str


def declaration_for(a: Valuation, b: Valuation, declared_by: str = "Scheme Actuary", reason: str = "crosswalk on a common date") -> BasisChangeDeclaration:
    return BasisChangeDeclaration(a.basis, b.basis, a.purpose_label, b.purpose_label, declared_by, reason)


def label_text(a: Valuation, b: Valuation) -> str:
    return (f"BASIS CHANGE, not a gain or loss: {a.card['short']} [{a.purpose_label}] -> {b.card['short']} [{b.purpose_label}], "
            f"same data, same date {a.valuation_date}")


def compare(a: Valuation, b: Valuation, declaration: BasisChangeDeclaration | None = None, ctx: Ctx | None = None) -> dict:
    if not a.purpose_label or not b.purpose_label:
        raise UnlabelledBasisComparisonError(f"valuation without a purpose label: {a.basis if not a.purpose_label else b.basis}")
    if a.basis != b.basis and declaration is None:
        raise UnlabelledBasisComparisonError(
            f"refused: {a.basis} [{a.purpose_label}] vs {b.basis} [{b.purpose_label}] has no basis-change declaration; "
            "label the change of valuation purpose before any numerical comparison")
    if declaration is not None:
        if not declaration.declared_by.strip() or not declaration.reason.strip():
            raise UnlabelledBasisComparisonError("declaration must name who declares it and why")
        if (declaration.from_basis, declaration.to_basis) != (a.basis, b.basis):
            raise DeclarationMismatchError(f"declaration names {declaration.from_basis} -> {declaration.to_basis}, valuations are {a.basis} -> {b.basis}")
        if (declaration.from_purpose, declaration.to_purpose) != (a.purpose_label, b.purpose_label):
            raise DeclarationMismatchError("declaration purposes do not match the valuations' purpose labels")
    if a.valuation_date != b.valuation_date:
        raise ValuationDateMismatchError(f"{a.valuation_date} vs {b.valuation_date}: a crosswalk compares bases on one date; use a roll-forward bridge")
    if a.data_digest != b.data_digest:
        raise CashFlowReconciliationError(f"data digests differ ({a.data_digest} vs {b.data_digest}): reconcile cash-flow data before changing assumptions")
    if a.plan != b.plan:
        raise CashFlowReconciliationError("different plans")
    with localcontext(CTX):
        out = {"status": "COMPARED", "label": label_text(a, b) if a.basis != b.basis else "SAME BASIS",
               "category": CATEGORY if a.basis != b.basis else "NONE",
               "liability_change": b.liability - a.liability, "surplus_change": b.surplus - a.surplus,
               "ratio_change_points": b.funding_ratio - a.funding_ratio, "experience": ZERO, "investment": ZERO}
        if ctx is not None and a.basis != b.basis:
            out["bridge"] = bridge(ctx, a.plan, a.basis, b.basis)
        return out


def compare_or_block(a: Valuation, b: Valuation, declaration: BasisChangeDeclaration | None = None, ctx: Ctx | None = None) -> dict:
    try:
        return compare(a, b, declaration, ctx)
    except MeasurementError as e:
        return {"status": "BLOCKED", "error": type(e).__name__, "reason": str(e), "from": a.basis, "to": b.basis}


def acceptance_challenge(ctx: Ctx, vals: list[Valuation] | None = None) -> dict:
    vals = vals or crosswalk(ctx, "PLAN_A", risk=False)
    by = {v.basis: v for v in vals}
    pairs = [(x, y) for x in ctx.fx["order"] for y in ctx.fx["order"] if x != y]
    blocked = [compare_or_block(by[x], by[y]) for x, y in pairs]
    allowed = [compare_or_block(by[x], by[y], declaration_for(by[x], by[y])) for x, y in pairs]
    a, t = by["ACCOUNTING_IAS19"], by["TECHNICAL_PROVISIONS"]
    wrong = BasisChangeDeclaration(a.basis, by["BUYOUT_SYN"].basis, a.purpose_label, "SETTLEMENT", "Scheme Actuary", "x")
    stripped = copy.copy(t)
    stripped.purpose_label = None
    later = copy.copy(t)
    later.valuation_date = "2026-06-30"
    other_data = copy.copy(t)
    other_data.data_digest = "0" * 16
    probes = {
        "wrong_declaration": compare_or_block(a, t, wrong),
        "missing_purpose_label": compare_or_block(a, stripped, declaration_for(a, t)),
        "different_date": compare_or_block(a, later, declaration_for(a, later)),
        "different_data": compare_or_block(a, other_data, declaration_for(a, other_data)),
    }
    labelled = compare(a, t, declaration_for(a, t), ctx)
    return {"pairs": len(pairs), "blocked_without_declaration": sum(r["status"] == "BLOCKED" for r in blocked),
            "allowed_with_declaration": sum(r["status"] == "COMPARED" for r in allowed), "probes": probes,
            "headline": labelled, "accounting_surplus": a.surplus, "tp_surplus": t.surplus}


# ------------------------------------------------------------------ planted bugs
def bug_mixed_basis_ratio(ctx: Ctx, vals: list[Valuation] | None = None) -> dict:
    """Planted bug (a): a tile labelled 'technical provisions funding level' computed on the accounting liability,
    and a 'net position' that adds the IAS 19 surplus to the TP deficit."""
    vals = vals or crosswalk(ctx, "PLAN_A", risk=False)
    by = {v.basis: v for v in vals}
    a, t = by["ACCOUNTING_IAS19"], by["TECHNICAL_PROVISIONS"]
    with localcontext(CTX):
        shown = a.assets / a.liability * 100
        return {"displayed_ratio": shown, "correct_ratio": t.funding_ratio, "error_points": shown - t.funding_ratio,
                "displayed_label": "Technical provisions funding level", "true_basis_of_figure": a.basis,
                "netted_position": a.surplus + t.surplus, "accounting_surplus": a.surplus, "tp_surplus": t.surplus,
                "netted_is_meaningless": True}


def bug_basis_change_as_experience(ctx: Ctx, vals: list[Valuation] | None = None) -> dict:
    """Planted bug (b): a reconciliation from the accounting position to the funding position on the same date
    books the whole gap as 'experience and investment loss'."""
    vals = vals or crosswalk(ctx, "PLAN_A", risk=False)
    by = {v.basis: v for v in vals}
    a, t = by["ACCOUNTING_IAS19"], by["TECHNICAL_PROVISIONS"]
    br = bridge(ctx, "PLAN_A", a.basis, t.basis)
    with localcontext(CTX):
        gap = t.surplus - a.surplus
        return {"buggy": {"investment_loss": ZERO, "experience_loss": gap, "basis_change": ZERO},
                "correct": {"investment_loss": ZERO, "experience_loss": ZERO, "basis_change": gap},
                "misattributed": gap, "bridge": br}


def bug_flat_scalar(ctx: Ctx) -> dict:
    """Planted bug (c): buyout approximated as k x IAS 19 with k calibrated on Plan A, reused on other member mixes."""
    sb = ctx.fx["scalar_bug"]
    pa = plan_members(ctx, "PLAN_A")
    ia, ba = (liability(ctx, "PLAN_A", spec_of(ctx, x), members=pa)["total"] for x in (sb["from"], sb["to"]))
    with localcontext(CTX):
        k = ba / ia
    cases = {}
    subsets = {"MLDB": ("MLDB", None),
               "PLAN_A_PENSIONERS": ("PLAN_A", [m for m in pa if m["status"] == "RETIRED"]),
               "PLAN_A_ACTIVES": ("PLAN_A", [m for m in pa if m["status"] == "ACTIVE"]),
               "PLAN_A_DEFERREDS": ("PLAN_A", [m for m in pa if m["status"] == "DEFERRED"])}
    for name, (plan, ms) in subsets.items():
        ms = ms if ms is not None else plan_members(ctx, plan)
        i = liability(ctx, plan, spec_of(ctx, sb["from"]), members=ms)["total"]
        b = liability(ctx, plan, spec_of(ctx, sb["to"]), members=ms)["total"]
        with localcontext(CTX):
            est = k * i
            cases[name] = {"ias19": i, "buyout": b, "true_ratio": b / i, "estimate": est, "error": est - b, "error_pct": (est / b - 1) * 100}
    return {"k": k, "plan_a_ias19": ia, "plan_a_buyout": ba, "cases": cases}


# ------------------------------------------------------------------ institutions
def mercia_mldb(ctx: Ctx) -> dict:
    ms = plan_members(ctx, "MLDB")
    if any(m["status"] == "ACTIVE" for m in ms):
        raise MeasurementError("MLDB is closed to accrual and must have no active members")
    vals = crosswalk(ctx, "MLDB")
    return {"rows": vals, "bridge": bridge(ctx, "MLDB", "ACCOUNTING_IAS19", "BUYOUT_SYN")}


UK_STATUTORY = ("TECHNICAL_PROVISIONS", "LOW_DEPENDENCY", "PPF_S179_SYN")


def aurelia(ctx: Ctx, plan: str, basis: str) -> dict:
    """AUK (GBP, UK trust): accounting and curve-only UK comparisons; ACE (EUR): accounting only."""
    sp = ctx.fx9["aurelia"][plan]
    if plan == "ACE" and basis != "ACCOUNTING_IAS19":
        raise InapplicableBasisError(f"INAPPLICABLE_JURISDICTION: {basis} is a UK statutory or UK-market basis; ACE is a EUR plan outside Pensions Act 2004 Part 3 and the PPF")
    cs = cg.curves(ctx.fx9)
    if plan == "ACE":
        curve, infl = cs["EUR_AA"], cg.Inflation(cs["EUR_HICP_BREAKEVEN"], None, "EUR_HICP")
    else:
        curve, infl = curve_for(ctx, basis), cg.cpi(ctx.fx9)
    cf = cg._unit_annuity(sp, curve, infl)
    p = cg.pv(cf, curve)
    return {"plan": plan, "basis": basis, "currency": sp["currency"], "pv_per_1000": p,
            "note": "curve-only comparison: Aurelia handoff carries best-estimate survival only; mortality margins not applied (declared)"}


def aurelia_group(ctx: Ctx, basis: str = "ACCOUNTING_IAS19") -> D:
    a, e = aurelia(ctx, "AUK", basis), aurelia(ctx, "ACE", basis)
    if a["currency"] != e["currency"]:
        raise CurrencyMismatchError(f"group total refused: {a['currency']} + {e['currency']} with no declared translation rate and date")
    return a["pv_per_1000"] + e["pv_per_1000"]


def northbridge(ctx: Ctx, basis: str) -> dict:
    plan_members(ctx, "NB-DC")  # raises InapplicableBasisError
    return {}


def credit_spread_widening(ctx: Ctx, bp: int = 50, plan: str = "PLAN_A") -> dict:
    """A credit-spread move: only bases whose curve contains the AA spread move; gilt-based bases are unchanged."""
    s = BP * bp
    out = {}
    for b in ctx.fx["order"]:
        base = liability(ctx, plan, spec_of(ctx, b))["total"]
        if "GBP_AA_SPREAD" in ctx.fx["bases"][b]["curve"]:
            moved = liability(ctx, plan, spec_of(ctx, b), nominal_shift=cg.parallel(s))["total"]
        else:
            moved = base
        with localcontext(CTX):
            out[b] = {"before": base, "after": moved, "change": moved - base}
    return out


def tp_margin_sensitivity(ctx: Ctx, margins=("3/500", "3/400", "1/100"), plan: str = "PLAN_A") -> list[dict]:
    """The technical provisions under alternative SYNTHETIC trustee margins: a change inside the FUNDING purpose,
    which regulation 5(4)(d) requires to be justified and the dashboard requires to be declared."""
    rows = []
    for mg in margins:
        fx = copy.deepcopy(ctx.fx)
        fx["bases"]["TECHNICAL_PROVISIONS"]["margin"] = mg
        v = value(Ctx(fx, ctx.fx9), plan, "TECHNICAL_PROVISIONS", risk=False)
        rows.append({"margin": cg.dec(mg), "liability": v.liability, "surplus": v.surplus, "funding_ratio": v.funding_ratio})
    return rows


def data_mismatch_example(ctx: Ctx, token: str = "M-1033") -> dict:
    """Late data: an accounting run that omitted one pensioner (a late-notified death not yet confirmed) compared with
    a funding run on the full data. The comparison is refused until the data are reconciled."""
    full = plan_members(ctx, "PLAN_A")
    short = [m for m in full if m["member_token"] != token]
    a = value(ctx, "PLAN_A", "ACCOUNTING_IAS19", risk=False, members=short)
    a_full = value(ctx, "PLAN_A", "ACCOUNTING_IAS19", risk=False, members=full)
    t = value(ctx, "PLAN_A", "TECHNICAL_PROVISIONS", risk=False, members=full)
    rec = compare_or_block(a, t, declaration_for(a, t))
    with localcontext(CTX):
        return {"token": token, "accounting_short": a.liability, "accounting_full": a_full.liability,
                "data_effect": a_full.liability - a.liability, "digest_short": a.data_digest, "digest_full": t.data_digest,
                "record": rec, "hidden_in_naive_gap": t.liability - a.liability, "true_basis_gap": t.liability - a_full.liability}


def averaged_bridge(ctx: Ctx, plan: str = "PLAN_A", from_basis: str = "ACCOUNTING_IAS19", to_basis: str = "BUYOUT_SYN") -> dict:
    """Order-independent attribution: each component's step averaged over all 24 substitution orders
    (a Shapley-style allocation). Shown beside, never instead of, the declared-order bridge."""
    import itertools
    ms = plan_members(ctx, plan)
    cache: dict = {}

    def val(changed: frozenset) -> D:
        if changed not in cache:
            spec = {c: (to_basis if c in changed else from_basis) for c in COMPONENTS}
            cache[changed] = liability(ctx, plan, spec, members=ms)["total"]
        return cache[changed]

    perms = list(itertools.permutations(COMPONENTS))
    tot = {c: ZERO for c in COMPONENTS}
    lo = {c: None for c in COMPONENTS}
    hi = {c: None for c in COMPONENTS}
    with localcontext(CTX):
        for p in perms:
            done = frozenset()
            for c in p:
                step = val(done | {c}) - val(done)
                tot[c] += step
                lo[c] = step if lo[c] is None or step < lo[c] else lo[c]
                hi[c] = step if hi[c] is None or step > hi[c] else hi[c]
                done = done | {c}
        avg = {c: tot[c] / D(len(perms)) for c in COMPONENTS}
        gap = val(frozenset(COMPONENTS)) - val(frozenset())
        return {"from": from_basis, "to": to_basis, "orders": len(perms), "average": avg, "min": lo, "max": hi,
                "gap": gap, "residual": gap - sum(avg.values(), ZERO), "valuations": len(cache)}


# ------------------------------------------------------------------ summary
def summary(ctx: Ctx | None = None) -> dict:
    ctx = ctx or load()
    vals = crosswalk(ctx)
    return {"rows": vals, "bridges": bridge_matrix(ctx), "acceptance": acceptance_challenge(ctx, vals)}


def main(argv=None) -> int:
    ctx = load()
    vals = crosswalk(ctx)
    print(f"Basis crosswalk - Plan A - {ctx.date} - fixture {ctx.fx['fixture_id']} (all margins SYNTHETIC)")
    for v in vals:
        print(f"  {v.basis:<22}{v.purpose_label:<18} L {cg.money(v.liability):>14}  A {cg.money(v.assets):>14}  S {cg.money(v.surplus):>14}"
              f"  FR {v.funding_ratio:7.2f}%  SEDR {v.sedr * 100:6.4f}%  D {v.duration:6.2f}  PV01 {cg.money(v.pv01):>10}  IE01 {cg.money(v.ie01):>10}")
    ac = acceptance_challenge(ctx, vals)
    print(f"Acceptance: {ac['blocked_without_declaration']}/{ac['pairs']} unlabelled comparisons blocked; {ac['allowed_with_declaration']} allowed when declared")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
