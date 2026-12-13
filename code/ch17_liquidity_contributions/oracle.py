#!/usr/bin/env python3
"""Independent oracle for Chapter 17 (liquidity and contributions).

Reads fixture_ch17.json as raw JSON and imports nothing from the Chapter 17 lab. Arithmetic differs on purpose:
  * business days come from a precomputed ordinal list rather than day-by-day stepping;
  * instrument values, fund NAV and headroom come from the Chapter 14 *oracle* (Illinois root-finding), not the lab;
  * the intraday ledger is solved in closed form: with first-in-first-out cures, the unpaid amount at any instant is
    max(0, obligations due so far - opening cash - inflows so far), and each obligation's shortfall is the jump in that
    quantity at its cut-off;
  * present values use Decimal exp/ln at 60 digits rather than the power operator;
  * the acceptance gate is restated as an ordered list of (code, predicate) pairs.
"""
from __future__ import annotations

import calendar as _cal
import importlib.util
import json
from datetime import date, timedelta
from decimal import Decimal as D, Context, ROUND_HALF_EVEN, ROUND_HALF_UP, ROUND_CEILING, localcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FX = json.loads((HERE / "fixture_ch17.json").read_text(encoding="utf-8"))
C60 = Context(prec=60, rounding=ROUND_HALF_EVEN)
Z = D(0)


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


O14 = _load("ch14_oracle_for_ch17", ROOT / "code/ch14_hedge_effectiveness/oracle.py")


def p2(x) -> D:
    return D(str(x)).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def iso(s) -> date:
    return date.fromisoformat(s)


# ------------------------------------------------------------------ calendar (ordinal list)
def bdays(cals=("GB",)) -> list[date]:
    hol = set()
    for c in cals:
        hol |= {iso(x) for x in FX["calendars"][c]}
    start, end = date(2026, 1, 1), date(2027, 12, 31)
    return [date.fromordinal(o) for o in range(start.toordinal(), end.toordinal() + 1)
            if date.fromordinal(o).weekday() < 5 and date.fromordinal(o) not in hol]


_BD = {}


def bd_list(cals=("GB",)) -> list[date]:
    k = tuple(cals)
    if k not in _BD:
        _BD[k] = bdays(k)
    return _BD[k]


def shift(day: date, n: int, cals=("GB",)) -> date:
    L = bd_list(cals)
    i = next(j for j, x in enumerate(L) if x >= day)
    if n == 0:
        return L[i]
    if L[i] == day:
        return L[i + n]
    return L[i + n - 1]


def roll(day: date, back: bool, cals=("GB",)) -> date:
    L = bd_list(cals)
    if back:
        return max(x for x in L if x <= day)
    return min(x for x in L if x >= day)


def lag(kind: str) -> int:
    c = FX["conventions"]
    return c["decision_lag_days"][kind] + c["settlement_days"][kind]


# ------------------------------------------------------------------ Chapter 14 oracle reuse
def calls(path=None) -> list[dict]:
    pol = FX_14()["plan_a"]["ldi_fund"]
    mn = D(pol["operational_buffer_bp"] + pol["market_stress_buffer_bp"])
    tg = D(pol["rebalance_target_bp"])
    path = path or FX["plan_a"]["stress_week"]["path"]
    called, out = Z, []
    for p in path:
        bp = D(p["cum_bp"])
        h = O14.headroom("parallel", bp, called)
        c = Z
        if h < mn:
            c = max(Z, -O14.nav_at(bp + tg, "parallel", called))
        c = p2(c)
        called += c
        out.append({"date": iso(p["date"]), "bp": bp, "call": c, "headroom": h})
    return out


def FX_14() -> dict:
    return O14.FX


def tiers(bp) -> dict:
    t = FX["plan_a"]["tiers"]
    byid = {i["id"]: i for i in O14.plan_a()}
    v = lambda ids: sum((O14.price(byid[i], nom=D(bp)) for i in ids), Z)  # noqa: E731
    with localcontext(C60):
        cr, eq = t["T3"]["parts"]
        return {"t1": sum((D(i["amount"]) for i in t["T1"]["items"]), Z), "t2": v(t["T2"]["ids"]),
                "credit": v(cr["ids"]) * (1 - D(cr["haircut"])), "equity": v(eq["ids"]) * (1 - D(eq["haircut"])),
                "t4": D(t["T4"]["value"]), "enc": v(t["encumbered"]["ids"])}


def available(bp, days: int, gated=False, enc=False) -> D:
    t = tiers(bp)
    tot = t["t1"]
    if days >= lag("GILT"):
        tot += t["t2"]
    if days >= lag("CREDIT"):
        tot += t["credit"]
    if days >= lag("EQUITY"):
        tot += t["equity"]
    return tot + (t["t4"] if gated else Z) + (t["enc"] if enc else Z)


def funded(bp) -> dict:
    pin = FX["plan_a"]["pinned"]
    out = {}
    with localcontext(C60):
        A = O14.port(O14.plan_a(), nom=D(bp))
        A0 = O14.port(O14.plan_a())
        for basis, L0 in (("ACCOUNTING_IAS19", D(pin["ias19_dbo"])), ("TECHNICAL_PROVISIONS", D(pin["tp_liability"]))):
            dL = O14.L("PLAN_A", basis, nom=D(bp)) - O14.L("PLAN_A", basis)
            A1 = D(pin["ias19_assets"]) + (A - A0)
            out[basis] = {"surplus": A1 - (L0 + dL), "ratio": A1 / (L0 + dL) * 100}
    return out


# ------------------------------------------------------------------ closed-form ledger
def solve(opening: D, inflows: list[tuple], obligations: list[tuple]) -> dict:
    """inflows: (date, time, amount, id); obligations: (date, cutoff, amount, id). Returns shortfalls, cures, closing."""
    ev = sorted([(x[0], x[1], 0, x[2], x[3]) for x in inflows] + [(x[0], x[1], 1, x[2], x[3]) for x in obligations],
                key=lambda e: (e[0], e[1], e[2], e[4]))
    I = O = Z
    misses, cures, unpaid_prev = [], [], Z
    owed = []
    for dte, tm, k, amt, i in ev:
        if k == 0:
            I += amt
        else:
            O += amt
        unpaid = max(Z, O - opening - I)
        if k == 1:
            short = unpaid - unpaid_prev
            if short > 0:
                misses.append((i, dte, short))
                owed.append([i, short])
        else:
            paid = unpaid_prev - unpaid
            while paid > 0 and owed:
                take = min(paid, owed[0][1])
                owed[0][1] -= take
                paid -= take
                if owed[0][1] == 0:
                    cures.append((owed[0][0], dte, tm))
                    owed.pop(0)
        unpaid_prev = unpaid
    return {"misses": misses, "cures": cures, "closing": max(Z, opening + I - O), "net": opening + I - O}


def week(variant: str = "TRUE", facility: D = Z) -> dict:
    sw = FX["plan_a"]["stress_week"]
    cs = calls()
    start, end = iso(sw["window"][0]), iso(sw["window"][1])
    obl = []
    for c in cs:
        if c["call"] > 0:
            due = shift(c["date"], sw["normal_terms_days"]) if variant == "NORMAL_TERMS" else c["date"]
            obl.append((due, sw["call_cutoff"], c["call"], f"CALL-{c['date'].isoformat()}", c["date"]))
    py = sw["payroll"]
    obl.append((iso(py["date"]), py["cutoff"], D(py["amount"]), "PAYROLL-2026-10", start))
    s = sw["sponsor"]
    if variant == "BUG_C":
        spon = (iso(s["promised_date"]), s["promised_time"], D(s["amount"]), s["id"])
        plan_spon = [spon]
    else:
        spon = (iso(s["actual_date"]), s["actual_time"], D(s["amount"]), s["id"])
        plan_spon = [(iso(s["promised_date"]), s["promised_time"], D(s["amount"]), s["id"])] if variant == "BUG_C_REALISED" else []
    bp_at, cur = {}, Z
    pts = {c["date"]: c["bp"] for c in cs}
    sales, sold = [], {"GILT": Z, "CREDIT": Z, "EQUITY": Z}
    dt = sw["decision_time"]
    for day in [x for x in bd_list() if start <= x <= end]:
        cur = pts.get(day, cur)
        bp_at[day] = cur
        conf_in = [(x[0], x[1], x[2]) for x in sales] + ([] if variant != "BUG_C" else [spon[:3]])
        if variant not in ("BUG_C",):
            conf_in_actual_past = [spon[:3]] if (spon[0], spon[1]) < (day, dt) else []
        else:
            conf_in_actual_past = []
        # position at the decision time: opening + inflows before it - obligations due before it
        before = lambda t: (t[0], t[1]) < (day, dt)  # noqa: E731
        pos = D(sw["opening_tier1"]) + sum((x[2] for x in conf_in + conf_in_actual_past if before(x)), Z) \
            - sum((o[2] for o in obl if before(o)), Z)
        fut = [(x[0], x[1], 0, x[2]) for x in conf_in if not before(x) and x[0] <= end]
        fut += [(x[0], x[1], 0, x[2]) for x in plan_spon if x[0] >= day and not before(x)]
        fut += [(o[0], o[1], 1, -o[2]) for o in obl if o[4] <= day and not before(o) and o[0] <= end]
        fut.sort()
        if fut:
            run, worst = pos, None
            for f in fut:
                run += f[3]
                worst = run if worst is None else min(worst, run)
        else:
            worst = pos
        need = Z if worst >= 0 else (-worst / 1000).to_integral_value(rounding=ROUND_CEILING) * 1000
        t = tiers(bp_at[day])
        caps = {"GILT": t["t2"], "CREDIT": t["credit"], "EQUITY": t["equity"]}
        for kind in ("GILT", "CREDIT", "EQUITY"):
            if need <= 0:
                break
            take = min(need, caps[kind] - sold[kind])
            if take <= 0:
                continue
            sold[kind] += take
            need -= take
            if variant == "BUG_A":
                sales.append((day, dt, take, f"S{len(sales) + 1}"))
            else:
                sales.append((shift(day, lag(kind)), FX["conventions"]["settlement_time"], take, f"S{len(sales) + 1}"))
    ins = [s_ for s_ in sales] + [spon]
    res = solve(D(sw["opening_tier1"]), [x for x in ins if x[0] <= end], [o[:4] for o in obl if o[0] <= end])
    if facility > 0:
        biggest = max((m[2] for m in res["misses"]), default=Z)
        res["facility_needed"] = biggest
    res["first"] = next((m[2] for m in res["misses"] if m[0] == f"CALL-{start.isoformat()}"), Z)
    res["total"] = sum((m[2] for m in res["misses"]), Z)
    res["sold"] = sold
    res["calls"] = cs
    res["end_naive"] = D(sw["opening_tier1"]) + sum((x[2] for x in ins if x[0] <= end), Z) - sum((o[2] for o in obl if o[0] <= end), Z)
    return res


# ------------------------------------------------------------------ profile, contributions, institutions
def _mday(y, m, k):
    return date(y, m, min(k, _cal.monthrange(y, m)[1]))


def profile() -> dict:
    pa = FX["plan_a"]
    months = [(2026, m) for m in range(4, 13)] + [(2027, m) for m in range(1, 4)]
    sch = pa["schedule"]
    contrib = (D(sch["employer_regular_monthly"]) + D(sch["members_monthly"])) * len(months)
    rp = sum((D(i["amount"]) for i in pa["recovery_plan"]["instalments"] if iso(pa["fy"]["start"]) <= roll(iso(i["date"]), True) <= iso(pa["fy"]["end"])), Z)
    income = sum((D(i["amount"]) * len(i["dates"]) for i in pa["income"]), Z)
    pens = D(pa["payroll"]["monthly"]) * len(months)
    admin = D(pa["admin"]["monthly"]) * len(months)
    cc = D(pa["private_capital_call"]["amount"])
    nbi = contrib + rp - pens - admin - cc
    sw0 = iso(pa["stress_week"]["window"][0])
    pre = (D(sch["employer_regular_monthly"]) + D(sch["members_monthly"])) - D(pa["admin"]["monthly"])
    return {"contributions": contrib + rp, "income": income, "pensions": pens, "admin": admin, "capital_call": cc,
            "net_before_income": nbi, "net": nbi + income, "tier1_morning": D(pa["opening_tier1"]) + pre,
            "closing": D(pa["opening_tier1"]) + nbi + income}


def fy2526() -> dict:
    f = FX["plan_a"]["fy2025_26_cash"]
    v = {k: D(x) for k, x in f.items() if k != "source"}
    net = v["employer_regular"] + v["employer_deficit"] + v["members"] - v["pensions"] - v["transfer_out"] - v["admin"]
    return {"net": net, "ex_deficit": net - v["employer_deficit"], "ex_both": net - v["employer_deficit"] + v["transfer_out"]}


def pv(insts, rate, base) -> D:
    with localcontext(C60):
        lnv = (1 + D(rate)).ln()
        return sum((D(i["amount"]) * (-(D((iso(i["date"]) - base).days) / 365) * lnv).exp() for i in insts), Z)


def recovery() -> dict:
    pa, ml = FX["plan_a"], FX["mldb"]
    a = pv(pa["recovery_plan"]["instalments"], pa["recovery_plan"]["discount_rate"], iso(pa["recovery_plan"]["valuation_date"]))
    rp = ml["recovery_plan"]
    base = pv(rp["instalments"], rp["discount_rate"], iso(rp["agreed_at"]))
    prop = ml["covenant"]["stress_proposal"]
    moved = [dict(i, date=prop["to"]) if i["date"] == prop["defer"] else i for i in rp["instalments"]]
    stress = pv(moved, rp["discount_rate"], iso(rp["agreed_at"]))
    req_base = D(96000) + D(48500) + D(32000)
    req_stress = D(96000) + D(48500)
    with localcontext(C60):
        return {"plan_a_pv": a, "plan_a_cover": a / D(pa["recovery_plan"]["deficit"]), "mldb_base": base, "mldb_stress": stress,
                "loss": base - stress, "ratio_base": req_base / D(ml["covenant"]["budget_base"]),
                "ratio_unrevised": req_base / D(ml["covenant"]["budget_stress"]), "ratio_stress": req_stress / D(ml["covenant"]["budget_stress"])}


def aurelia() -> dict:
    a = FX["aurelia"]
    t = iso(a["trade_date"])
    wk = [date.fromordinal(o) for o in range(t.toordinal() + 1, t.toordinal() + 10) if date.fromordinal(o).weekday() < 5]
    return {"weekdays": wk[1], "gb": shift(t, 2, ("GB",)), "joint": shift(t, 2, ("GB", "TARGET")),
            "eur": p2(D(a["monthly_gbp"]) * D(a["eur_per_gbp"])), "due": iso(a["due_date"])}


def northbridge() -> dict:
    nb = FX["northbridge"]
    out = {}
    for y, m in [(2026, 3)] + [(2026, k) for k in range(4, 13)] + [(2027, k) for k in range(1, 4)]:
        eom = date(y, m, _cal.monthrange(y, m)[1])
        dl = eom + timedelta(days=22 if nb["electronic"] else 19)
        out[f"{y}-{m:02d}"] = dl
    inc = nb["incident"]
    return {"deadlines": out, "incident_late": (iso(inc["paid"]) - out[inc["month"]]).days,
            "member_part": p2(D(nb["monthly_total"]) * D(nb["member_share"])), "annual": D(nb["monthly_total"]) * 12}


def advanced() -> dict:
    a = FX["advanced_case"]
    r = solve(D(a["cash"]), [(date(2026, 10, 27), "10:00", D(a["sale"]), "S")], [(date(2026, 10, 26), "14:00", D(a["call"]), "C")])
    with localcontext(C60):
        return {"before": D(a["assets"][0]) / D(a["liabilities"][0]) * 100, "after": D(a["assets"][1]) / D(a["liabilities"][1]) * 100,
                "shortfall": r["misses"][0][2], "closing": r["closing"]}


RULES = [
    ("INAPPLICABLE_DC_PLAN", lambda p: p["plan"] == "NB-DC"),
    ("BASIS_UNLABELLED", lambda p: not p["basis"]),
    ("NOT_POSITIVE_FUNDED", lambda p: p["funded"] is None or p["funded"] <= 0),
    ("UNSETTLED_AS_CASH", lambda p: p["evidence"].get("sales_on_trade_date", False)),
    ("GATED_IN_BUFFER", lambda p: p["evidence"].get("gated_counted", False)),
    ("ENCUMBERED_IN_BUFFER", lambda p: p["evidence"].get("encumbered_counted", False)),
    ("CONTRIBUTION_TIMING_ASSUMED", lambda p: p["evidence"].get("sponsor_on_promise", False)),
    ("CUTOFF_IGNORED", lambda p: p["evidence"].get("granularity") != "INTRADAY"),
    ("NO_NEAR_TERM_SHORTFALL", lambda p: not (p["shortfall"] > 0 and p["evidence"].get("horizon_bd", 99) <= 5)),
]


def classify(p: dict):
    for code, pred in RULES:
        if pred(p):
            return code
    return None


def expected() -> dict:
    t = week()
    return {"calls": [c["call"] for c in t["calls"]], "first": t["first"], "total": t["total"], "closing": t["closing"],
            "misses": t["misses"], "cures": t["cures"], "sold": t["sold"], "end_naive": t["end_naive"],
            "bug_a": week("BUG_A"), "bug_c": week("BUG_C"), "bug_c_realised": week("BUG_C_REALISED"), "normal": week("NORMAL_TERMS"),
            "funded100": funded(100), "funded250": funded(250), "funded0": funded(0),
            "avail250": {n: available(250, n) for n in (0, 1, 2, 3, 5)}, "buffer_bug_b": available(250, 5, True, True),
            "profile": profile(), "fy2526": fy2526(), "recovery": recovery(), "aurelia": aurelia(), "northbridge": northbridge(),
            "advanced": advanced(), "call250": p2(O14.recap(250)), "call100": p2(O14.recap(100))}


if __name__ == "__main__":
    e = expected()
    print({k: str(v)[:80] for k, v in e.items() if k not in ("bug_a", "bug_c", "bug_c_realised", "normal")})
