#!/usr/bin/env python3
"""Chapter 27 lab: comparing jurisdictions (fixture CH27-1.0.0).

One benefit design, several legal regimes. Plan A's members and benefits are measured on the UK bases of the live
Chapter 10 crosswalk (technical provisions, IAS 19, low dependency, s179-style, buy-out) and, for a hypothetical US
twin with the same members and benefits, on the US measures a sponsor, an enrolled actuary, the PBGC and an auditor
would use (IRC s430 funding target with segment-rate stabilisation, the s436 AFTAP, the PBGC vested-benefit measure,
ASC 715 and the ASOP No. 4 low-default-risk measure). Aurelia's AUK (GBP, 31 Mar 2026) and ACE (EUR, 31 Dec 2025)
and Northbridge's DC plan supply the cross-border and DC boundaries.

Invariants: never treat two funding ratios as the same measure across regimes, dates, currencies, benefit scopes,
asset measures or the DB/DC boundary; never transfer a procedure without naming the legal actor who performs it in
the target jurisdiction. A difference between two measures of the same design at the same instant is LEGITIMATE only
when a reconciliation reproduces it with a zero residual.

Planted bugs (flags): 'a' regime-blind equate (regime, scope and asset-measure checks dropped); 'b' dates collapsed to
the reporting instant; 'c' DC plan given a 100% funding ratio and treated as DB.

All figures SYNTHETIC. Nothing here is legal, actuarial, tax or accounting advice. Decimal arithmetic, 50 digits.
"""
from __future__ import annotations

import hashlib
import json
import sys
from decimal import Decimal as D, localcontext, Context, ROUND_HALF_EVEN
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch10_measurement_bases import basis_crosswalk as bc  # noqa: E402

FIXTURE = Path(__file__).with_name("fixture_ch27.json")
ROOT = Path(__file__).resolve().parents[2]
CTX = Context(prec=50, rounding=ROUND_HALF_EVEN)
ZERO, ONE, HUNDRED = D(0), D(1), D(100)
BP = D("0.0001")
STEP_ORDER = ("SCALE", "DEMOGRAPHIC", "SCOPE", "DISCOUNT", "ASSETS")
CHECK_ORDER = ("INAPPLICABLE_DC_PLAN", "DATE_MISMATCH", "REGIME_MISMATCH", "BENEFIT_SCOPE_MISMATCH", "ASSET_MEASURE_MISMATCH")
REFUSAL_CODES = CHECK_ORDER + ("CURRENCY_MISMATCH", "FX_RATE_MISMATCH", "NO_COMMON_DESIGN", "UNRECONCILED_DIFFERENCE",
                               "LEGAL_ACTOR_MISMATCH", "UNIDENTIFIED_LEGAL_ACTOR")


class JurisdictionError(Exception):
    """Base class for refusals raised by the lab."""


class InapplicableDCPlanError(JurisdictionError):
    """A DB measure (funding ratio, liability) was requested for a DC plan."""


def q(x, places="0.01"):
    with localcontext(CTX):
        return D(x).quantize(D(places))


class Ctx:
    def __init__(self, fx, bctx):
        self.fx, self.b = fx, bctx
        self.cfs = {}
        for key, spec in fx["cash_flow_sets"].items():
            lia = bc.liability(bctx, "PLAN_A", bc.spec_of(bctx, spec["ch10_basis"]))
            self.cfs[key] = {int(y): D(a) for y, a in lia["cf"]["total"].items()}
            self.cfs[key + "_RETIRED"] = {int(y): D(a) for y, a in lia["cf"]["by_cohort"]["RETIRED"].items()}
        self.measures = {m["id"]: m for m in fx["measures"]}
        self.actors = {a["id"]: a for a in fx["legal_actors"]}
        self.procedures = {p["id"]: p for p in fx["procedures"]}
        self._cache = {}


def load(path: Path | None = None) -> Ctx:
    fx = json.loads((path or FIXTURE).read_text(encoding="utf-8"))
    if fx["fixture_id"] != "CH27-1.0.0":
        raise JurisdictionError("fixture id mismatch")
    bctx = bc.load()
    digest = bc.data_digest(bc.plan_members(bctx, "PLAN_A"))
    if digest != fx["consumes"]["CH10-1.0.0"]["plan_a_data_digest"]:
        raise JurisdictionError("CH10 Plan A data digest changed: regenerate CH27")
    if D(fx["uk_plan_a"]["assets"]) != D(bctx.fx["assets"]["PLAN_A"]["value"]):
        raise JurisdictionError("Plan A assets differ from CH10")
    return Ctx(fx, bctx)


# ------------------------------------------------------------------ instants
def instant_key(ctx: Ctx, inst: str) -> str:
    for eq in ctx.fx["instant_equivalences"]:
        if inst in eq["instants"]:
            return eq["instants"][0]
    return inst


def same_instant(ctx: Ctx, a: str, b: str, bugs=frozenset()) -> bool:
    if "b" in bugs:
        return True
    return instant_key(ctx, a) == instant_key(ctx, b)


def months_between(a: str, b: str) -> int:
    ya, ma = int(a[:4]), int(a[5:7])
    yb, mb = int(b[:4]), int(b[5:7])
    return abs((yb - ya) * 12 + (mb - ma))


# ------------------------------------------------------------------ US rates
def stabilise(ctx: Ctx, shift_bp: int = 0) -> dict:
    r = ctx.fx["us_rates"]
    lo, hi = (D(x) for x in r["corridor_2026"])
    floor = D(r["floor_25y_average"])
    out = []
    with localcontext(CTX):
        for s24, s25 in zip(r["segment_24m_average"], r["segment_25y_average"]):
            m = D(s24) + shift_bp * BP
            avg = max(D(s25), floor)
            low, high = lo * avg, hi * avg
            used = min(max(m, low), high)
            out.append({"market": m, "avg25": D(s25), "avg25_floored": avg, "min": low, "max": high, "used": used,
                        "bound": "MIN" if used == low and m < low else ("MAX" if used == high and m > high else "NONE")})
    return {"segments": out, "rates": tuple(x["used"] for x in out)}


def rate_set(ctx: Ctx, key: str, shift_bp: int = 0) -> tuple:
    r = ctx.fx["us_rates"]
    if key == "IRC430_STABILISED":
        return stabilise(ctx, shift_bp)["rates"]
    if key == "IRC430_UNSTABILISED":
        return tuple(D(x) + shift_bp * BP for x in r["segment_24m_average"])
    src = {"PBGC_MONTHLY": "pbgc_monthly_segment", "USD_AA": "usd_aa_bands", "LDROM": "ldrom_treasury_bands"}[key]
    return tuple(D(x) + shift_bp * BP for x in r[src])


def segment(y: int) -> int:
    t = y - 1  # annuity-due payment time
    return 0 if t <= 4 else (1 if t <= 19 else 2)


def pv_bands(cf: dict, rates: tuple) -> D:
    with localcontext(CTX):
        return sum((a / (ONE + rates[segment(y)]) ** (y - 1) for y, a in cf.items()), ZERO)


def pv_ch10(ctx: Ctx, cf: dict, basis: str) -> D:
    curve = bc.curve_for(ctx.b, basis)
    with localcontext(CTX):
        return sum((a * curve.df(y - 1) for y, a in cf.items()), ZERO)


# ------------------------------------------------------------------ measures
def _scale(ctx, spec):
    return ONE if spec["scale"] == "1" else D(ctx.fx["design_scale"]["value"])


def _scope(ctx, spec):
    return ONE if spec["scope"] == "1" else D(ctx.fx["us_twin"]["vested_share"])


def spec_liability(ctx: Ctx, spec: dict, shift_bp: int = 0, cf_key: str | None = None) -> D:
    cf = ctx.cfs[cf_key or spec["cf"]]
    d = spec["disc"]
    with localcontext(CTX):
        if d["type"] == "CH10":
            if shift_bp:
                raise JurisdictionError("CH10 curve shifts are taken from the CH10 crosswalk (PV01), not here")
            base = pv_ch10(ctx, cf, d["basis"])
        else:
            base = pv_bands(cf, rate_set(ctx, d["rates"], shift_bp))
        return base * _scale(ctx, spec) * _scope(ctx, spec)


def spec_assets(ctx: Ctx, key: str, liability: D | None = None, asset_shock: D = ZERO) -> D:
    tw = ctx.fx["us_twin"]
    with localcontext(CTX):
        if key == "UK_FV":
            return D(ctx.fx["uk_plan_a"]["assets"])
        fmv = D(tw["fmv_assets"]) * (ONE + asset_shock)
        if key == "US_FMV":
            return fmv
        ava = stressed_ava(ctx, asset_shock)
        bal = D(tw["prefunding_balance"]) + D(tw["carryover_balance"])
        if key == "US_AVA":
            return ava
        if key == "US_AVA_LESS_BALANCES":
            return ava - bal
        if key == "US_AFTAP":
            if liability is None:
                raise JurisdictionError("AFTAP assets need the funding target (s436(j)(3) test)")
            return ava if ava >= liability else ava - bal
    raise JurisdictionError(f"unknown asset key {key}")


def stressed_ava(ctx: Ctx, asset_shock: D = ZERO) -> D:
    """Declared rule (SYNTHETIC): the AVA recognises one third of an FMV shock in the year, then the 90%-110% corridor."""
    tw = ctx.fx["us_twin"]
    with localcontext(CTX):
        fmv0, ava0 = D(tw["fmv_assets"]), D(tw["ava_assets"])
        fmv = fmv0 * (ONE + asset_shock)
        ava = ava0 + (fmv - fmv0) / 3
        return min(max(ava, D("0.9") * fmv), D("1.1") * fmv)


def ch10_basis_of(m: dict) -> str | None:
    if "ch10_basis" in m:
        return m["ch10_basis"]
    s = m.get("spec")
    if s and s["disc"]["type"] == "CH10" and s["scale"] == "1" and s["scope"] == "1":
        if (s["cf"], s["disc"]["basis"]) in (("PRUDENT", "TECHNICAL_PROVISIONS"), ("BE", "ACCOUNTING_IAS19")):
            return s["disc"]["basis"]
    return None


def evaluate(ctx: Ctx, mid: str, bugs=frozenset(), shift_bp: int = 0, asset_shock: D = ZERO) -> dict:
    key = (mid, tuple(sorted(bugs)), shift_bp, str(asset_shock))
    if key in ctx._cache:
        return ctx._cache[key]
    m = ctx.measures[mid]
    out = {"id": mid, "plan": m["plan"], "regime": m["regime"], "purpose": m["purpose"], "instant": m["instant"],
           "currency": m["currency"], "plan_type": m["plan_type"], "label": m["label"]}
    with localcontext(CTX):
        if m["plan_type"] == "DC":
            if "c" not in bugs:
                raise InapplicableDCPlanError(f"INAPPLICABLE_DC_PLAN: {mid} is a DC arrangement; it has account values, not a funding ratio")
            v = D(ctx.fx["northbridge"]["account_value"])
            out.update(liability=v, assets=v)
        elif "spec" in m:
            s = m["spec"]
            L = spec_liability(ctx, s, shift_bp)
            A = assets_in_spec_units(ctx, s, L, asset_shock)
            out.update(liability=L, assets=A)
        elif "ch10_basis" in m:
            if shift_bp or asset_shock:
                raise JurisdictionError("stress not defined for pinned CH10 measures")
            v = bc.value(ctx.b, "PLAN_A", m["ch10_basis"], risk=False)
            out.update(liability=v.liability, assets=v.assets)
        else:
            plan, fld = m["pinned"]["liability"].split(".")
            src = ctx.fx["aurelia"][plan]
            out.update(liability=D(src[fld]), assets=D(src[m["pinned"]["assets"].split(".")[1]]))
        out["surplus"] = out["assets"] - out["liability"]
        out["ratio"] = out["assets"] / out["liability"] * HUNDRED
    ctx._cache[key] = out
    return out


def measure_table(ctx: Ctx) -> list[dict]:
    rows = []
    for mid in ctx.measures:
        try:
            e = evaluate(ctx, mid)
            rows.append({**e, "ratio_pct": q(e["ratio"], "0.0001")})
        except InapplicableDCPlanError as exc:
            rows.append({"id": mid, "refused": str(exc).split(":")[0]})
    return rows


# ------------------------------------------------------------------ reconciliation
def native_scale(ctx: Ctx, asset_key: str) -> D:
    return ONE if asset_key.startswith("UK_") else D(ctx.fx["design_scale"]["value"])


def assets_in_spec_units(ctx: Ctx, spec: dict, L: D, asset_shock: D = ZERO) -> D:
    """Assets restated in the spec's units: a change of design scale restates assets and liabilities together (ratio-neutral)."""
    with localcontext(CTX):
        f = _scale(ctx, spec) / native_scale(ctx, spec["assets"])
        return spec_assets(ctx, spec["assets"], L / f, asset_shock) * f


def _spec_ratio(ctx: Ctx, spec: dict) -> tuple:
    L = spec_liability(ctx, spec)
    A = assets_in_spec_units(ctx, spec, L)
    with localcontext(CTX):
        return L, A, A / L * HUNDRED


def reconcile(ctx: Ctx, a_id: str, b_id: str) -> dict | None:
    """Sequential substitution from measure a to measure b. None when no common computable path exists."""
    a, b = ctx.measures[a_id], ctx.measures[b_id]
    if a["design"] != b["design"] or a["plan_type"] == "DC" or b["plan_type"] == "DC":
        return None
    ea, eb = evaluate(ctx, a_id), evaluate(ctx, b_id)
    with localcontext(CTX):
        if "spec" in a and "spec" in b:
            spec = dict(a["spec"])
            prev = _spec_ratio(ctx, spec)
            steps = []
            comp = {"SCALE": ("scale",), "DEMOGRAPHIC": ("cf",), "SCOPE": ("scope",), "DISCOUNT": ("disc",), "ASSETS": ("assets",)}
            for st in STEP_ORDER:
                keys = comp[st]
                if all(spec[k] == b["spec"][k] for k in keys):
                    continue
                spec = dict(spec)
                for k in keys:
                    spec[k] = b["spec"][k]
                cur = _spec_ratio(ctx, spec)
                steps.append({"step": st, "liability": cur[0], "assets": cur[1], "ratio": cur[2],
                              "d_liability": cur[0] - prev[0], "d_assets": cur[1] - prev[1], "d_ratio_pp": cur[2] - prev[2]})
                prev = cur
            method = "sequential substitution (CH27 order " + " > ".join(STEP_ORDER) + ")"
        else:
            ba, bb = ch10_basis_of(a), ch10_basis_of(b)
            if not ba or not bb:
                return None
            br = bc.bridge(ctx.b, "PLAN_A", ba, bb)
            A = ea["assets"]
            prevL = ea["liability"]
            steps = []
            for s in br["steps"]:
                L = s["value_after"]
                steps.append({"step": "CH10_" + s["component"].upper(), "liability": L, "assets": A, "ratio": A / L * HUNDRED,
                              "d_liability": L - prevL, "d_assets": ZERO, "d_ratio_pp": A / L * HUNDRED - A / prevL * HUNDRED})
                prevL = L
            method = "CH10 bridge (curve > mortality > benefits > expenses)"
        end_ratio = steps[-1]["ratio"] if steps else ea["ratio"]
        residual = eb["ratio"] - end_ratio
        return {"a": a_id, "b": b_id, "method": method, "start_ratio": ea["ratio"], "end_ratio": eb["ratio"], "steps": steps,
                "residual_pp": residual, "exact": residual == ZERO or abs(residual) < D("1e-30")}


# ------------------------------------------------------------------ pair checks and verdicts
def pair_codes(ctx: Ctx, a_id: str, b_id: str, bugs=frozenset()) -> list[str]:
    a, b = ctx.measures[a_id], ctx.measures[b_id]
    codes = []
    if "c" not in bugs and "DC" in (a["plan_type"], b["plan_type"]):
        codes.append("INAPPLICABLE_DC_PLAN")
    if not same_instant(ctx, a["instant"], b["instant"], bugs):
        codes.append("DATE_MISMATCH")
    if "a" not in bugs:
        if a["regime"] != b["regime"]:
            codes.append("REGIME_MISMATCH")
        if a["benefit_scope"] != b["benefit_scope"]:
            codes.append("BENEFIT_SCOPE_MISMATCH")
        if a["asset_measure"] != b["asset_measure"]:
            codes.append("ASSET_MEASURE_MISMATCH")
    return codes


def _ratio_or_none(ctx, mid, bugs):
    try:
        return evaluate(ctx, mid, bugs)["ratio"]
    except InapplicableDCPlanError:
        return None


def judge(ctx: Ctx, c: dict, bugs=frozenset()) -> dict:
    kind = c["kind"]
    res = {"id": c["id"], "kind": kind, "codes": []}
    if kind in ("EQUATE", "RANK"):
        codes = pair_codes(ctx, c["a"], c["b"], bugs)
        res["codes"] = codes
        if codes:
            res.update(verdict="REFUSE", code=codes[0])
        else:
            ra, rb = _ratio_or_none(ctx, c["a"], bugs), _ratio_or_none(ctx, c["b"], bugs)
            res.update(verdict="COMPARABLE" if kind == "EQUATE" else "RANKABLE", d_ratio_pp=rb - ra)
        return res
    if kind == "EXPLAIN":
        a, b = ctx.measures[c["a"]], ctx.measures[c["b"]]
        codes = []
        if "c" not in bugs and "DC" in (a["plan_type"], b["plan_type"]):
            codes.append("INAPPLICABLE_DC_PLAN")
        if not same_instant(ctx, a["instant"], b["instant"], bugs):
            codes.append("DATE_MISMATCH")
        if a["design"] != b["design"]:
            codes.append("NO_COMMON_DESIGN")
        if a["currency"] != b["currency"] and a["design"] != b["design"]:
            codes.append("CURRENCY_MISMATCH")
        if codes:
            res.update(verdict="REFUSE", code=codes[0], codes=codes)
            return res
        if a["regime"] == b["regime"] and a["purpose"] == b["purpose"]:
            res.update(verdict="COMPARABLE")
            return res
        rec = reconcile(ctx, c["a"], c["b"])
        if rec is None or not rec["exact"]:
            res.update(verdict="REFUSE", code="UNRECONCILED_DIFFERENCE", codes=["UNRECONCILED_DIFFERENCE"])
            return res
        res.update(verdict="LEGITIMATE_DIFFERENCE", d_ratio_pp=rec["end_ratio"] - rec["start_ratio"],
                   steps=[(s["step"], s["d_ratio_pp"]) for s in rec["steps"]], residual_pp=rec["residual_pp"])
        return res
    if kind == "AGGREGATE":
        return aggregate(ctx, c, bugs)
    if kind == "THRESHOLD":
        m = ctx.measures[c["a"]]
        if m["plan_type"] == "DC" and "c" not in bugs:
            res.update(verdict="REFUSE", code="INAPPLICABLE_DC_PLAN", codes=["INAPPLICABLE_DC_PLAN"])
            return res
        if m["regime"] != "US_IRC436" and "a" not in bugs:
            res.update(verdict="REFUSE", code="REGIME_MISMATCH", codes=["REGIME_MISMATCH"])
            return res
        r = evaluate(ctx, c["a"], bugs)["ratio"]
        t = D(ctx.fx["thresholds"][c["rule"]]) * HUNDRED
        res.update(verdict="APPLICABLE", ratio=r, threshold=t, restricted=r < t)
        return res
    if kind == "RATIO":
        try:
            e = evaluate(ctx, c["a"], bugs)
        except InapplicableDCPlanError:
            res.update(verdict="REFUSE", code="INAPPLICABLE_DC_PLAN", codes=["INAPPLICABLE_DC_PLAN"])
            return res
        res.update(verdict="RATIO_OK", ratio=e["ratio"])
        return res
    if kind == "TRANSFER":
        return transfer(ctx, c["a"], c["to"]) | {"id": c["id"], "kind": kind}
    raise JurisdictionError(f"unknown claim kind {kind}")


def aggregate(ctx: Ctx, c: dict, bugs=frozenset()) -> dict:
    a, b = ctx.measures[c["a"]], ctx.measures[c["b"]]
    res = {"id": c["id"], "kind": "AGGREGATE", "codes": []}
    codes = []
    if "c" not in bugs and "DC" in (a["plan_type"], b["plan_type"]):
        codes.append("INAPPLICABLE_DC_PLAN")
    if a["regime"] != b["regime"]:
        codes.append("REGIME_MISMATCH")
    ea, eb = evaluate(ctx, c["a"], bugs), evaluate(ctx, c["b"], bugs)
    au = ctx.fx["aurelia"]
    group_inst = au["group_reporting_instant"]
    fx_date = c.get("fx_date")
    if a["currency"] != b["currency"]:
        if not fx_date:
            codes.append("CURRENCY_MISMATCH")
        elif fx_date != group_inst.split("/")[0]:
            codes.append("FX_RATE_MISMATCH")
    if not same_instant(ctx, a["instant"], b["instant"], bugs):
        gap = months_between(a["instant"], b["instant"])
        if c.get("declaration") != "IFRS10_B92_B93" or gap > 3:
            codes.append("DATE_MISMATCH")
    if codes:
        res.update(verdict="REFUSE", code=codes[0], codes=codes)
        return res
    with localcontext(CTX):
        def to_group(m, e):
            if m["currency"] == "GBP":
                return e["assets"], e["liability"]
            r = D(au["eur_per_gbp"][fx_date])
            return e["assets"] / r, e["liability"] / r
        aa, al = to_group(a, ea)
        ba, bl = to_group(b, eb)
        A, L = q(aa) + q(ba), q(al) + q(bl)
        res.update(verdict="AGGREGATE_TRANSLATED" if a["currency"] != b["currency"] else "AGGREGATE_OK",
                   assets=A, liability=L, surplus=A - L, ratio=A / L * HUNDRED,
                   components={c["a"]: (q(aa), q(al)), c["b"]: (q(ba), q(bl))},
                   disclosure=None if same_instant(ctx, a["instant"], b["instant"]) else
                   f"{b['id'] if b['instant'] != group_inst else a['id']} obligation measured at {min(a['instant'], b['instant'])} (IFRS 10 B92-B93); translated at the {fx_date} closing rate")
    return res


def transfer(ctx: Ctx, pid: str, to: str) -> dict:
    p = ctx.procedures[pid]
    an = p["analogues"].get(to)
    base = {"procedure": pid, "from": p["home"], "to": to, "home_actors": p["actors"]}
    if an is None:
        return base | {"verdict": "REFUSE", "code": "UNIDENTIFIED_LEGAL_ACTOR", "codes": ["UNIDENTIFIED_LEGAL_ACTOR"],
                       "note": f"no actor register for {to}: identify who performs the procedure there before transferring it"}
    if an["status"] == "NONE":
        return base | {"verdict": "REFUSE", "code": "LEGAL_ACTOR_MISMATCH", "codes": ["LEGAL_ACTOR_MISMATCH"], "note": an["note"]}
    missing = [x for x in an.get("actors", []) if x not in ctx.actors]
    if missing:
        return base | {"verdict": "REFUSE", "code": "UNIDENTIFIED_LEGAL_ACTOR", "codes": ["UNIDENTIFIED_LEGAL_ACTOR"], "note": f"actors not in register: {missing}"}
    return base | {"verdict": "TRANSFER_MAPPED" if an["status"] == "MAPPED" else "TRANSFER_AS_PRACTICE", "codes": [],
                   "target_actors": an["actors"], "note": an["note"]}


def acceptance_challenge(ctx: Ctx, bugs=frozenset()) -> dict:
    rows, mism = [], []
    for c in ctx.fx["claims"]:
        r = judge(ctx, c, bugs)
        exp = c["expected"]
        ok = r["verdict"] == exp["verdict"] and (exp.get("code") is None or r.get("code") == exp["code"])
        rows.append({"id": c["id"], "kind": c["kind"], "verdict": r["verdict"], "code": r.get("code"), "codes": r.get("codes", []),
                     "expected": exp, "match": ok, "result": r})
        if not ok:
            mism.append(c["id"])
    tally = {}
    for r in rows:
        tally[r["verdict"]] = tally.get(r["verdict"], 0) + 1
    accepted = [r["id"] for r in rows if r["verdict"] != "REFUSE"]
    return {"rows": rows, "mismatches": mism, "tally": tally, "accepted": accepted,
            "refused": [r["id"] for r in rows if r["verdict"] == "REFUSE"]}


# ------------------------------------------------------------------ naive comparator
def naive_judge(ctx: Ctx, c: dict) -> str:
    """A dashboard comparator that knows only numbers: equal within 2 pp = same, larger gaps = error; sums, thresholds and transfers accepted."""
    tol = D(ctx.fx["thresholds"]["naive_tolerance_pp"])
    k = c["kind"]
    if k in ("EQUATE", "RANK", "EXPLAIN"):
        ra, rb = evaluate(ctx, c["a"], {"c"})["ratio"], evaluate(ctx, c["b"], {"c"})["ratio"]
        return "ACCEPT" if abs(ra - rb) <= tol else "FLAG_ERROR"
    return "ACCEPT"


def naive_benchmark(ctx: Ctx) -> dict:
    fa, falarm, rows = [], [], []
    for c in ctx.fx["claims"]:
        n = naive_judge(ctx, c)
        exp_refuse = c["expected"]["verdict"] == "REFUSE"
        rows.append((c["id"], n))
        if n == "ACCEPT" and exp_refuse:
            fa.append(c["id"])
        if n == "FLAG_ERROR" and not exp_refuse:
            falarm.append(c["id"])
    return {"rows": rows, "false_accepts": fa, "false_alarms": falarm}


# ------------------------------------------------------------------ the search for legitimate discrepancies
def find_legitimate(ctx: Ctx, bugs=frozenset()) -> list[dict]:
    thr = D(ctx.fx["thresholds"]["apparent_discrepancy_pp"])
    out = []
    ids = [m for m in ctx.measures if ctx.measures[m]["plan_type"] != "DC"]
    for x, y in combinations(ids, 2):
        a, b = ctx.measures[x], ctx.measures[y]
        if a["design"] != b["design"] or not same_instant(ctx, a["instant"], b["instant"], bugs):
            continue
        if a["regime"] == b["regime"] and a["purpose"] == b["purpose"]:
            continue
        rec = reconcile(ctx, x, y)
        if rec is None or not rec["exact"]:
            continue
        d = rec["end_ratio"] - rec["start_ratio"]
        if abs(d) >= thr:
            out.append({"a": x, "b": y, "d_ratio_pp": d, "ratio_a": rec["start_ratio"], "ratio_b": rec["end_ratio"],
                        "purposes": (a["purpose"], b["purpose"]), "steps": len(rec["steps"])})
    out.sort(key=lambda r: (-abs(r["d_ratio_pp"]), r["a"], r["b"]))
    return out


def apparent_discrepancies(ctx: Ctx) -> list[dict]:
    """Every pair of same-design measures at one instant whose ratios differ by at least the threshold, demonstrated or not."""
    thr = D(ctx.fx["thresholds"]["apparent_discrepancy_pp"])
    out = []
    ids = [m for m in ctx.measures if ctx.measures[m]["plan_type"] != "DC"]
    for x, y in combinations(ids, 2):
        a, b = ctx.measures[x], ctx.measures[y]
        if a["design"] != b["design"] or not same_instant(ctx, a["instant"], b["instant"]):
            continue
        if a["regime"] == b["regime"] and a["purpose"] == b["purpose"]:
            continue
        d = evaluate(ctx, y)["ratio"] - evaluate(ctx, x)["ratio"]
        if abs(d) >= thr:
            rec = reconcile(ctx, x, y)
            out.append({"a": x, "b": y, "d_ratio_pp": d, "demonstrated": bool(rec and rec["exact"])})
    return out


# ------------------------------------------------------------------ the three views
def us_risk_communication(ctx: Ctx) -> dict:
    tw = ctx.fx["us_twin"]
    with localcontext(CTX):
        ft = evaluate(ctx, "TW.US.FT")
        L = ft["liability"]
        ava = D(tw["ava_assets"])
        bal = D(tw["prefunding_balance"]) + D(tw["carryover_balance"])
        reduced = ava - bal
        shortfall = max(L - reduced, ZERO)
        excess = max(reduced - L, ZERO)
        tnc = D(tw["target_normal_cost"])
        installment = illustrative_amortisation(ctx, shortfall) if shortfall > ZERO else ZERO
        mrc = tnc + installment if shortfall > ZERO else max(tnc - excess, ZERO)
        aftap = evaluate(ctx, "TW.US.AFTAP")["ratio"]
        stab = stabilise(ctx)
        out = {"funding_target": L, "ava": ava, "balances": bal, "ftap": ft["ratio"], "ftap_unreduced": ava / L * HUNDRED,
               "aftap": aftap, "shortfall": shortfall, "excess": excess, "target_normal_cost": tnc, "shortfall_installment": installment, "minimum_required_contribution": mrc,
               "s436": status_436(ctx, aftap), "stabilisation": stab,
               "ft_unstabilised": spec_liability(ctx, {**ctx.measures["TW.US.FT"]["spec"], "disc": {"type": "BANDS", "rates": "IRC430_UNSTABILISED"}}),
               "uvb": evaluate(ctx, "TW.US.UVB"), "pbo": evaluate(ctx, "TW.US.ASC715"), "ldrom": evaluate(ctx, "TW.US.LDROM")}
        sh = ctx.fx["shocks"]
        sens = []
        for label, bp, ash in (("rates -100bp", sh["rates_bp"], ZERO), ("assets -15%", 0, D(sh["assets_pct"])),
                               ("both", sh["rates_bp"], D(sh["assets_pct"]))):
            row = {"scenario": label}
            for mid in ("TW.US.FT", "TW.US.AFTAP", "TW.US.UVB", "TW.US.ASC715", "TW.US.LDROM"):
                e = evaluate(ctx, mid, shift_bp=bp, asset_shock=ash)
                row[mid] = {"liability": e["liability"], "assets": e["assets"], "ratio": e["ratio"]}
            row["s436"] = status_436(ctx, row["TW.US.AFTAP"]["ratio"])
            sens.append(row)
        ft_u = out["ft_unstabilised"]
        out["ftap_unstabilised"] = (ava - bal) / ft_u * HUNDRED
        out["aftap_unstabilised"] = (ava if ava >= ft_u else ava - bal) / ft_u * HUNDRED
        out["sensitivities"] = sens
        ret = pv_bands(ctx.cfs["BE_RETIRED"], stab["rates"]) * D(ctx.fx["design_scale"]["value"])
        y1 = ctx.cfs["BE"][1] * D(ctx.fx["design_scale"]["value"])
        contrib = D(tw["expected_contributions_year"])
        fmv = D(tw["fmv_assets"])
        out["maturity"] = {"retired_share_of_ft": ret / L, "net_cash_flow_to_assets": (contrib - y1) / fmv,
                           "benefits_to_contributions": y1 / contrib, "year1_benefits": y1}
    return out


def status_436(ctx: Ctx, aftap: D) -> str:
    t = ctx.fx["thresholds"]
    if aftap < D(t["irc436_prohibit"]) * HUNDRED:
        return "PROHIBITED_BELOW_60"
    if aftap < D(t["irc436_partial"]) * HUNDRED:
        return "PARTIAL_BELOW_80"
    return "NO_RESTRICTION"


def illustrative_amortisation(ctx: Ctx, amount: D, years: int = 15) -> D:
    """US-style level installment for an amount at stabilised segment rates (annuity due). ILLUSTRATIVE: refused as a UK procedure."""
    rates = stabilise(ctx)["rates"]
    with localcontext(CTX):
        ann = sum((ONE / (ONE + rates[segment(k + 1)]) ** k for k in range(years)), ZERO)
        return amount / ann


def uk_trustee_decision(ctx: Ctx) -> dict:
    tp = evaluate(ctx, "PA.UK.TP")
    rp = ctx.fx["uk_plan_a"]["recovery_plan_agreed"]
    with localcontext(CTX):
        total = sum((D(x) for x in rp["instalments"]), ZERO)
        deficit = -tp["surplus"]
        return {"tp": tp["liability"], "assets": tp["assets"], "ratio": tp["ratio"], "deficit": deficit,
                "recovery_plan_total": total, "recovery_plan_covers_nominal": total >= deficit,
                "actors": [ctx.actors[a]["name"] for a in ctx.measures["PA.UK.TP"]["actors"]],
                "us_style_installment_illustrative": illustrative_amortisation(ctx, deficit),
                "transfer_check": transfer(ctx, "US_SHORTFALL_AMORTISATION_15Y", "UK")}


def ifrs_sponsor_view(ctx: Ctx) -> dict:
    pa = evaluate(ctx, "PA.UK.IAS19")
    auk, ace = evaluate(ctx, "AU.AUK.IAS19"), evaluate(ctx, "AU.ACE.IAS19")
    grp = judge(ctx, next(c for c in ctx.fx["claims"] if c["id"] == "C13"))
    with localcontext(CTX):
        r = D(ctx.fx["aurelia"]["eur_per_gbp"]["2025-12-31"])
        wrong = {"assets": q(ace["assets"] / r), "liability": q(ace["liability"] / r)}
        wrong["surplus"] = wrong["assets"] - wrong["liability"]
        right_surplus = grp["components"]["AU.ACE.IAS19"][0] - grp["components"]["AU.ACE.IAS19"][1]
        wrong["understatement_vs_closing_rate"] = right_surplus - wrong["surplus"]
    return {"plan_a": pa, "auk": auk, "ace": ace, "group": grp, "twin_asc715": evaluate(ctx, "TW.US.ASC715"),
            "ace_at_local_year_end_rate_refused": wrong}


def bug_effects(ctx: Ctx) -> dict:
    base = {r["id"]: (r["verdict"], r["code"]) for r in acceptance_challenge(ctx)["rows"]}
    out = {}
    for bug in ("a", "b", "c"):
        rows = acceptance_challenge(ctx, frozenset({bug}))["rows"]
        out[bug] = sorted(r["id"] for r in rows if (r["verdict"], r["code"]) != base[r["id"]])
    return out


def fingerprint(ctx: Ctx) -> str:
    rows = [(r["id"], str(q(r["ratio"], "0.000001")) if "ratio" in r else r.get("refused")) for r in measure_table(ctx)]
    acc = [(r["id"], r["verdict"], r["code"]) for r in acceptance_challenge(ctx)["rows"]]
    return hashlib.sha256(json.dumps([rows, acc]).encode()).hexdigest()[:16]


def summary(ctx: Ctx | None = None) -> dict:
    ctx = ctx or load()
    acc = acceptance_challenge(ctx)
    return {"measures": [(r["id"], str(r.get("ratio_pct", r.get("refused")))) for r in measure_table(ctx)],
            "tally": acc["tally"], "mismatches": acc["mismatches"], "naive": naive_benchmark(ctx),
            "legitimate": [(r["a"], r["b"], str(q(r["d_ratio_pp"], "0.0001"))) for r in find_legitimate(ctx)],
            "bugs": bug_effects(ctx), "fingerprint": fingerprint(ctx)}


def main(argv=None) -> int:
    print(json.dumps(summary(), indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
