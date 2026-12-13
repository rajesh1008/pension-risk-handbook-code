#!/usr/bin/env python3
"""Chapter 17 lab: liquidity and contributions (fixture CH17-1.0.0, consuming CH11, CH13, CH14 and CH16).

The work product is a liquidity ladder: dated cash obligations set against the cash each liquidity tier can deliver
by its value date, tested against three frictions that a balance-sheet view ignores.

  1. calendar      business days on the GB and TARGET calendars; trade date, value (settlement) date and intraday
                   cut-off kept distinct; FX spot value on a joint calendar.
  2. tiers         Tier 1 same-day cash, Tier 2 unencumbered gilts (T+1), Tier 3 credit (T+2) and equities (decision
                   1 day + T+2), Tier 4 gated private markets; gilts inside the leveraged LDI fund are encumbered.
                   Every source is revalued with the Chapter 14 engine in the same shock.
  3. calls         a multi-day gilt-yield path; each day's recapitalisation call uses the Chapter 14 fund NAV and
                   headroom functions with the cash already called (day 1 equals Chapter 14 recap_call exactly).
  4. ledger        an intraday cash ledger: inflows at their value time, obligations at their cut-off, partial
                   payment, overdue amounts cured first from later inflows; a prudent settlement-aware planner
                   sells Tier 2/Tier 3 assets at a fixed decision time and never counts unconfirmed sponsor cash.
  5. profile       Plan A's FY2026/27 net cash-flow maturity profile (contributions + income - benefits - expenses)
                   reconciled to the FY2025/26 cash in the Chapter 16 worksheet.
  6. contributions recovery-plan present values and a covenant-affordability tracker (Plan A pending plan; Mercia
                   Legacy DB Plan under a capital-stress deferral), Aurelia's cross-border sweep, Northbridge DC
                   remittance deadlines (Pensions Act 1995 s.49(8), SI 1996/1715 reg. 16).
  7. acceptance    a positive funded-status case with a near-term cash shortfall, with a gate that refuses ladders
                   built on the planted bugs.
  8. planted bugs  (a) unsettled sale proceeds counted as same-day cash, (b) gated private markets and encumbered
                   LDI gilts counted in the usable buffer, (c) sponsor cash assumed to arrive when promised.

All amounts, dates, times, calendars and policies are SYNTHETIC.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_CEILING, ROUND_HALF_UP, localcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURE = HERE / "fixture_ch17.json"
if str(ROOT / "code") not in sys.path:
    sys.path.insert(0, str(ROOT / "code"))

from ch14_hedge_effectiveness import hedge_effectiveness as he  # noqa: E402
from ch16_accounting_presentation import accounting_worksheet as aw  # noqa: E402

CTX = he.CTX
ZERO, ONE = D(0), D(1)
THOUSAND = D(1000)


class LiquidityError(Exception):
    code = "LIQUIDITY_ERROR"


class InapplicableDCPlanError(LiquidityError):
    code = "INAPPLICABLE_DC_PLAN"


class FixtureTieError(LiquidityError):
    code = "FIXTURE_TIE"


REFUSAL_CODES = ("INAPPLICABLE_DC_PLAN", "BASIS_UNLABELLED", "NOT_POSITIVE_FUNDED", "UNSETTLED_AS_CASH",
                 "GATED_IN_BUFFER", "ENCUMBERED_IN_BUFFER", "CONTRIBUTION_TIMING_ASSUMED", "CUTOFF_IGNORED",
                 "NO_NEAR_TERM_SHORTFALL")


def dec(x) -> D:
    return x if isinstance(x, D) else D(str(x))


def q2(x: D) -> D:
    return dec(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def money(x) -> str:
    return f"{q2(x):,.2f}"


def ceil_k(x: D) -> D:
    """Round a sale up to whole thousands of pounds."""
    if x <= 0:
        return ZERO
    return (dec(x) / THOUSAND).to_integral_value(rounding=ROUND_CEILING) * THOUSAND


def d(s: str) -> date:
    return date.fromisoformat(s)


# ------------------------------------------------------------------ context
def load(path: Path | None = None) -> dict:
    fx = json.loads((path or FIXTURE).read_text(encoding="utf-8"))
    ctx = dict(fx)
    ctx["c14"] = he.load()
    ctx["c16"] = aw.load()
    check_ties(ctx)
    return ctx


def check_ties(ctx: dict) -> dict:
    """Re-derive the pinned Chapter 11/13/14/16 figures from the live engines; raise if any has drifted."""
    c14, pin = ctx["c14"], ctx["plan_a"]["pinned"]
    got = {
        "ias19_assets": q2(he.assets_total(c14)),
        "ch14_call_100bp": q2(he.recap_call(c14, 100)["call"]),
        "ch14_call_250bp": q2(he.recap_call(c14, 250)["call"]),
        "ch14_available_250bp_5d": q2(he.waterfall(c14, 250)["available"]),
        "tier1": sum((dec(i["amount"]) for i in ctx["plan_a"]["tiers"]["T1"]["items"]), ZERO),
        "mldb_pv": q2(aw.pv_committed(ctx["c16"])),
    }
    want = {"ias19_assets": dec(pin["ias19_assets"]), "ch14_call_100bp": dec(pin["ch14_call_100bp"]),
            "ch14_call_250bp": dec(pin["ch14_call_250bp"]), "ch14_available_250bp_5d": dec(pin["ch14_available_250bp_5d"]),
            "tier1": dec(he.load().fx["plan_a"]["waterfall"][0]["amount"]), "mldb_pv": dec(ctx["mldb"]["pinned"]["pv_recovery_plan"])}
    for k, v in want.items():
        if got[k] != v:
            raise FixtureTieError(f"{k}: live {got[k]} != pinned {v}")
    fy = ctx["plan_a"]["fy2025_26_cash"]
    if dec(fy["pensions"]) + dec(fy["transfer_out"]) != D("216300"):
        raise FixtureTieError("benefits paid do not reconcile to 216,300.00")
    if dec(fy["employer_regular"]) + dec(fy["employer_deficit"]) != D("446000"):
        raise FixtureTieError("employer contributions do not reconcile to 446,000.00")
    if dec(ctx["plan_a"]["payroll"]["monthly"]) * 12 != dec(fy["pensions"]):
        raise FixtureTieError("monthly payroll does not reconcile to the annual pensions paid")
    return {k: str(v) for k, v in got.items()}


# ------------------------------------------------------------------ calendars and settlement
def holidays(ctx: dict, cal: str) -> frozenset:
    return frozenset(d(x) for x in ctx["calendars"][cal])


def is_bd(ctx: dict, day: date, cals=("GB",)) -> bool:
    return day.weekday() < 5 and all(day not in holidays(ctx, c) for c in cals)


def add_bd(ctx: dict, day: date, n: int, cals=("GB",)) -> date:
    """n business days after day; n = 0 rolls a non-business day forward."""
    cur = day
    if n == 0:
        while not is_bd(ctx, cur, cals):
            cur += timedelta(days=1)
        return cur
    k = 0
    while k < n:
        cur += timedelta(days=1)
        if is_bd(ctx, cur, cals):
            k += 1
    return cur


def adjust(ctx: dict, day: date, rule: str, cals=("GB",)) -> date:
    step = -1 if rule == "preceding" else 1
    cur = day
    while not is_bd(ctx, cur, cals):
        cur += timedelta(days=step)
    return cur


def bd_between(ctx: dict, a: date, b: date, cals=("GB",)) -> int:
    """Business days after a up to and including b (negative if b is before a)."""
    if b == a:
        return 0
    lo, hi, sign = (a, b, 1) if b > a else (b, a, -1)
    n, cur = 0, lo
    while cur < hi:
        cur += timedelta(days=1)
        if is_bd(ctx, cur, cals):
            n += 1
    return sign * n


def lag_days(ctx: dict, kind: str) -> int:
    c = ctx["conventions"]
    return c["decision_lag_days"][kind] + c["settlement_days"][kind]


def value_date(ctx: dict, trade: date, kind: str, cals=("GB",)) -> date:
    return add_bd(ctx, trade, lag_days(ctx, kind), cals)


def fx_spot(ctx: dict, trade: date, view: str = "JOINT") -> date:
    """Value date of a GBP/EUR spot trade under three calendar views."""
    n = ctx["conventions"]["settlement_days"]["FX_SPOT"]
    if view == "WEEKDAYS":
        cur, k = trade, 0
        while k < n:
            cur += timedelta(days=1)
            if cur.weekday() < 5:
                k += 1
        return cur
    if view == "GB_ONLY":
        return add_bd(ctx, trade, n, ("GB",))
    return add_bd(ctx, trade, n, ("GB", "TARGET"))


# ------------------------------------------------------------------ tiers
def _scen(ctx: dict, bp):
    c14 = ctx["c14"]
    return he.base(c14) if dec(bp) == 0 else he._shift_scen(c14, "parallel", dec(bp))


def tier_values(ctx: dict, bp=0) -> dict:
    """Liquidity tiers revalued in the same parallel gilt shock (Chapter 14 valuation)."""
    c14, t = ctx["c14"], ctx["plan_a"]["tiers"]
    sc = _scen(ctx, bp)
    byid = {i["id"]: i for i in he.instruments(c14)}
    val = lambda ids: sum((he.value(c14, byid[i], sc) for i in ids), ZERO)  # noqa: E731
    with localcontext(CTX):
        t1 = sum((dec(i["amount"]) for i in t["T1"]["items"]), ZERO)
        t2 = val(t["T2"]["ids"]) * (ONE - dec(t["T2"]["haircut"]))
        cr, eq = t["T3"]["parts"]
        credit = val(cr["ids"]) * (ONE - dec(cr["haircut"]))
        equity = val(eq["ids"]) * (ONE - dec(eq["haircut"]))
        enc = val(t["encumbered"]["ids"])
        t4 = dec(t["T4"]["value"])
    rows = [
        {"tier": "T1", "source": "same-day cash", "kind": "CASH", "days": lag_days(ctx, "CASH"), "value": t1, "usable": True},
        {"tier": "T2", "source": "unencumbered gilts", "kind": "GILT", "days": lag_days(ctx, "GILT"), "value": t2, "usable": True},
        {"tier": "T3", "source": "credit", "kind": "CREDIT", "days": lag_days(ctx, "CREDIT"), "value": credit, "usable": True},
        {"tier": "T3", "source": "equities", "kind": "EQUITY", "days": lag_days(ctx, "EQUITY"), "value": equity, "usable": True},
        {"tier": "T4", "source": "private markets (gated)", "kind": "PRIVATE", "days": None, "value": t4, "usable": False},
        {"tier": "ENC", "source": "LDI-fund gilts (repo-encumbered)", "kind": "ENCUMBERED", "days": None, "value": enc, "usable": False},
    ]
    usable = sum((r["value"] for r in rows if r["usable"]), ZERO)
    return {"bp": dec(bp), "rows": rows, "t1": t1, "t2": t2, "credit": credit, "equity": equity, "t4": t4,
            "encumbered": enc, "usable": usable}


def usable_by(ctx: dict, bp, days: int, include_gated: bool = False, include_encumbered: bool = False) -> D:
    tv = tier_values(ctx, bp)
    tot = ZERO
    for r in tv["rows"]:
        if r["usable"] and r["days"] <= days:
            tot += r["value"]
        elif r["kind"] == "PRIVATE" and include_gated:
            tot += r["value"]
        elif r["kind"] == "ENCUMBERED" and include_encumbered:
            tot += r["value"]
    return tot


# ------------------------------------------------------------------ calls on a multi-day path (Chapter 14 reuse)
def policy(ctx: dict) -> dict:
    p = ctx["c14"].fx["plan_a"]["ldi_fund"]
    return {"min": D(p["operational_buffer_bp"] + p["market_stress_buffer_bp"]), "target": D(p["rebalance_target_bp"])}


def path_calls(ctx: dict, path: list[dict] | None = None) -> list[dict]:
    """Each day's call restores the rebalance target given the cash already called (paid or owed)."""
    c14 = ctx["c14"]
    pol = policy(ctx)
    path = path if path is not None else ctx["plan_a"]["stress_week"]["path"]
    called, out = ZERO, []
    with localcontext(CTX):
        for p in path:
            bp = dec(p["cum_bp"])
            nav = he.fund_nav(c14, _scen(ctx, bp)) + called
            h = he.headroom(c14, "parallel", after_bp=bp, cash=called)
            call = ZERO
            if h < pol["min"]:
                call = max(ZERO, -(he.fund_nav(c14, _scen(ctx, bp + pol["target"])) + called))
            call = q2(call)
            called += call
            out.append({"date": d(p["date"]), "cum_bp": bp, "nav_with_cash": nav, "headroom_before": h, "call": call,
                        "called_to_date": called,
                        "headroom_after": he.headroom(c14, "parallel", after_bp=bp, cash=called) if call > 0 else h})
    return out


PATH_VARIANTS = {
    "STRESS_WEEK": None,
    "ALL_AT_ONCE": [("2026-10-26", 250)],
    "TWO_DAYS": [("2026-10-26", 100), ("2026-10-27", 250)],
    "FIFTY_A_DAY": [("2026-10-26", 50), ("2026-10-27", 100), ("2026-10-28", 150), ("2026-10-29", 200), ("2026-10-30", 250)],
    "STOPS_AT_175": [("2026-10-26", 100), ("2026-10-27", 175)],
}


def path_variants(ctx: dict) -> dict:
    """Table 17.6: the calls on alternative yield paths, and the single-shock call at each path's endpoint."""
    out = {}
    for k, p in PATH_VARIANTS.items():
        path = None if p is None else [{"date": a, "cum_bp": b} for a, b in p]
        cs = path_calls(ctx, path)
        end = cs[-1]["cum_bp"]
        out[k] = {"calls": [(c["date"], c["call"]) for c in cs if c["call"] > 0], "total": sum((c["call"] for c in cs), ZERO),
                  "single_shock": q2(he.recap_call(ctx["c14"], end)["call"]), "final_day_calls": cs[-1]["call"] > 0}
    return out


def funded(ctx: dict, bp) -> dict:
    """Plan A funded status on both bases after a parallel shock (full revaluation, Chapter 14 shock_pnl)."""
    c14, pin = ctx["c14"], ctx["plan_a"]["pinned"]
    out = {}
    with localcontext(CTX):
        for basis, L0 in (("ACCOUNTING_IAS19", dec(pin["ias19_dbo"])), ("TECHNICAL_PROVISIONS", dec(pin["tp_liability"]))):
            A0 = dec(pin["ias19_assets"])
            if dec(bp) == 0:
                dA = dL = ZERO
            else:
                r = he.shock_pnl(c14, _scen(ctx, bp), basis)
                dA, dL = r["dA"], r["dL"]
            A1, L1 = A0 + dA, L0 + dL
            out[basis] = {"assets": A1, "liability": L1, "surplus": A1 - L1, "ratio": A1 / L1 * 100}
    return out


# ------------------------------------------------------------------ intraday ledger
def run_ledger(ctx: dict, start: date, end: date, opening: D, inflows: list[dict], obligations: list[dict],
               planner=None, decision_time: str = "09:30", facility: D = ZERO, cals=("GB",)) -> dict:
    """Process business days start..end. Inflows: {id, amount, date, time}. Obligations: {id, amount, date, cutoff}.
    At each cut-off the obligation is paid as far as cash allows; the remainder is overdue and is paid first from
    later inflows. The planner (if any) is called at the decision time each day and returns new inflows (sales)."""
    inflows = [dict(x) for x in inflows]
    bal, drawn = dec(opening), ZERO
    overdue: list[dict] = []
    log, misses, cures = [], [], []
    day = start
    days = []
    while day <= end:
        if not is_bd(ctx, day, cals):
            day += timedelta(days=1)
            continue
        days.append(day)
        open_bal = bal
        decided = planner is None

        def items_now():
            ev = [("IN", x["time"], 0, x) for x in inflows if x["date"] == day and not x.get("_done")]
            ev += [("OUT", x["cutoff"], 1, x) for x in obligations if x["date"] == day and not x.get("_done")]
            return sorted(ev, key=lambda e: (e[1], e[2], e[3]["id"]))

        while True:
            pending = items_now()
            if not decided and (not pending or pending[0][1] >= decision_time):
                new = planner(day, bal, [dict(o) for o in overdue], inflows, obligations) or []
                inflows.extend(new)
                for n in new:
                    log.append({"date": day, "time": decision_time, "id": n["id"], "amount": ZERO, "balance": bal,
                                "note": f"trade {money(n['amount'])} for value {n['date'].isoformat()}"})
                decided = True
                continue
            if not pending:
                break
            kind, t, _, x = pending[0]
            x["_done"] = True
            amt = dec(x["amount"])
            if kind == "IN":
                bal += amt
                log.append({"date": day, "time": t, "id": x["id"], "amount": amt, "balance": bal, "note": "credit"})
                while overdue and bal > 0:
                    o = overdue[0]
                    pay = min(bal, o["remaining"])
                    bal -= pay
                    o["remaining"] -= pay
                    log.append({"date": day, "time": t, "id": o["id"], "amount": -pay, "balance": bal, "note": "overdue paid"})
                    if o["remaining"] == 0:
                        cures.append({"id": o["id"], "date": day, "time": t})
                        overdue.pop(0)
            else:
                pay = min(max(bal, ZERO), amt)
                bal -= pay
                short = amt - pay
                if short > 0 and facility - drawn > 0:
                    draw = min(short, facility - drawn)
                    drawn += draw
                    short -= draw
                    log.append({"date": day, "time": t, "id": "FACILITY", "amount": draw, "balance": bal, "note": "facility drawn"})
                log.append({"date": day, "time": t, "id": x["id"], "amount": -pay, "balance": bal,
                            "note": "paid in full" if short == 0 else f"short {money(short)} at cut-off"})
                if short > 0:
                    misses.append({"id": x["id"], "date": day, "cutoff": t, "amount": amt, "shortfall": short})
                    overdue.append({"id": x["id"], "remaining": short})
        days[-1] = {"date": day, "opening": open_bal, "closing": bal,
                    "overdue": sum((o["remaining"] for o in overdue), ZERO)}
        day += timedelta(days=1)
    tot_in = sum((dec(x["amount"]) for x in inflows if start <= x["date"] <= end), ZERO)
    tot_out = sum((dec(x["amount"]) for x in obligations if start <= x["date"] <= end), ZERO)
    for x in inflows + obligations:
        x.pop("_done", None)
    return {"days": days, "log": log, "misses": misses, "cures": cures, "closing": bal, "drawn": drawn,
            "overdue": sum((o["remaining"] for o in overdue), ZERO), "inflows": inflows,
            "net_flow": tot_in - tot_out, "end_balance_naive": dec(opening) + tot_in - tot_out}


def make_planner(ctx: dict, bp_by_day: dict, horizon_end: date, count_promised: list[dict] | None = None,
                 sales_as_cash: bool = False, decision_time: str = "09:30"):
    """Prudent settlement-aware planner: projects confirmed cash against known obligations to horizon_end and sells
    the deficit (whole thousands) from Tier 2, then credit, then equities, each for value on its own settlement date.
    count_promised: sponsor items the planner treats as confirmed (bug c). sales_as_cash: proceeds valued on the trade
    date (bug a)."""
    sold = {"GILT": ZERO, "CREDIT": ZERO, "EQUITY": ZERO}
    seq = [0]
    known_promised = count_promised or []

    def planner(day, bal, overdue, inflows, obligations):
        bp = bp_by_day.get(day, ZERO)
        tv = tier_values(ctx, bp)
        cap = {"GILT": tv["t2"], "CREDIT": tv["credit"], "EQUITY": tv["equity"]}
        future_in = [x for x in inflows if (x["date"] > day or (x["date"] == day and x["time"] >= decision_time))
                     and x.get("confirmed", True)]
        future_in += [x for x in known_promised if x["date"] >= day]
        known_out = [x for x in obligations if x.get("known", x["date"]) <= day and x["date"] >= day
                     and not x.get("_done")]
        ev = [(x["date"], x["time"], 0, dec(x["amount"])) for x in future_in]
        ev += [(x["date"], x["cutoff"], 1, -dec(x["amount"])) for x in known_out]
        ev.sort(key=lambda e: (e[0], e[1], e[2]))
        pos = bal - sum((o["remaining"] for o in overdue), ZERO)
        ev = [e for e in ev if e[0] <= horizon_end]
        worst = pos if not ev else None
        for e in ev:
            pos += e[3]
            worst = pos if worst is None else min(worst, pos)
        need = ceil_k(-min(worst, ZERO))
        new = []
        for kind in ("GILT", "CREDIT", "EQUITY"):
            if need <= 0:
                break
            avail = cap[kind] - sold[kind]
            if avail <= 0:
                continue
            take = min(need, avail)
            sold[kind] += take
            need -= take
            seq[0] += 1
            vd = day if sales_as_cash else value_date(ctx, day, kind)
            tm = decision_time if sales_as_cash else ctx["conventions"]["settlement_time"]
            new.append({"id": f"SALE-{seq[0]}-{kind}", "amount": take, "date": vd, "time": tm, "trade_date": day,
                        "kind": kind, "confirmed": True})
        return new

    planner.sold = sold
    return planner


# ------------------------------------------------------------------ Plan A stress week
def stress_inputs(ctx: dict, normal_terms: bool = False) -> dict:
    sw = ctx["plan_a"]["stress_week"]
    calls = path_calls(ctx)
    start, end = d(sw["window"][0]), d(sw["window"][1])
    obligations = []
    for c in calls:
        if c["call"] > 0:
            due = add_bd(ctx, c["date"], sw["normal_terms_days"]) if normal_terms else c["date"]
            obligations.append({"id": f"CALL-{c['date'].isoformat()}", "amount": c["call"], "date": due,
                                "cutoff": sw["call_cutoff"], "known": c["date"], "kind": "CALL"})
    p = sw["payroll"]
    obligations.append({"id": "PAYROLL-2026-10", "amount": dec(p["amount"]), "date": d(p["date"]), "cutoff": p["cutoff"],
                        "known": start, "kind": "PAYROLL"})
    s = sw["sponsor"]
    sponsor_actual = {"id": s["id"], "amount": dec(s["amount"]), "date": d(s["actual_date"]), "time": s["actual_time"],
                      "confirmed": False, "kind": "SPONSOR"}
    sponsor_promised = dict(sponsor_actual, date=d(s["promised_date"]), time=s["promised_time"], confirmed=True)
    bp_by_day, last = {}, ZERO
    cur = start
    pts = {c["date"]: c["cum_bp"] for c in calls}
    while cur <= end:
        last = pts.get(cur, last)
        bp_by_day[cur] = last
        cur += timedelta(days=1)
    return {"calls": calls, "start": start, "end": end, "obligations": obligations, "sponsor_actual": sponsor_actual,
            "sponsor_promised": sponsor_promised, "bp_by_day": bp_by_day, "opening": dec(sw["opening_tier1"]),
            "decision_time": sw["decision_time"]}


def stress_week(ctx: dict, variant: str = "TRUE", facility: D | None = None, opening: D | None = None,
                payroll_date: date | None = None) -> dict:
    """variant: TRUE | BUG_A (sale proceeds valued on trade date) | BUG_C (sponsor cash on promise) |
    BUG_C_REALISED (the planner counts the promise, the cash arrives when it actually does) | NORMAL_TERMS
    (calls due within the Chapter 14 five-day deadline)."""
    si = stress_inputs(ctx, normal_terms=(variant == "NORMAL_TERMS"))
    if payroll_date is not None:  # Exercise 17.6: the same payroll moved to another day of the window
        si["obligations"] = [dict(o, date=payroll_date) if o["kind"] == "PAYROLL" else o for o in si["obligations"]]
    sponsor = si["sponsor_promised"] if variant == "BUG_C" else si["sponsor_actual"]
    promised = [si["sponsor_promised"]] if variant == "BUG_C_REALISED" else None
    planner = make_planner(ctx, si["bp_by_day"], si["end"], count_promised=promised, sales_as_cash=(variant == "BUG_A"),
                           decision_time=si["decision_time"])
    led = run_ledger(ctx, si["start"], si["end"], si["opening"] if opening is None else dec(opening), [sponsor],
                     si["obligations"], planner, si["decision_time"], facility=dec(facility or ZERO))
    led.update({"variant": variant, "calls": si["calls"], "sold": dict(planner.sold),
                "same_day_shortfall": next((m["shortfall"] for m in led["misses"] if m["id"] == f"CALL-{si['start'].isoformat()}"), ZERO),
                "total_shortfall": sum((m["shortfall"] for m in led["misses"]), ZERO),
                "missed": [m for m in led["misses"]], "solvent_end_of_week": led["end_balance_naive"] >= 0})
    led["status"] = "MISSED_CUTOFF" if led["misses"] else "MET"
    return led


def bridge_required(ctx: dict) -> dict:
    sw = stress_week(ctx)
    need = max((m["shortfall"] for m in sw["misses"]), default=ZERO)
    lim = dec(ctx["plan_a"]["stress_week"]["bridge_facility"]["limit"])
    with_fac = stress_week(ctx, facility=lim)
    return {"required": need, "limit": lim, "covered": need <= lim, "drawn": with_fac["drawn"],
            "status_with_facility": with_fac["status"]}


def min_tier1(ctx: dict, step: D = THOUSAND) -> dict:
    """Smallest opening Tier 1 (in whole thousands) for which the stress week misses no cut-off, with and without the
    sponsor's late instalment counted."""
    lo = dec(ctx["plan_a"]["stress_week"]["opening_tier1"])
    x = lo
    while stress_week(ctx, opening=x)["misses"]:
        x += step
    first_call = path_calls(ctx)[0]["call"]
    return {"current": lo, "required": x, "extra": x - lo, "first_call": first_call, "first_call_gap": first_call - lo}


def ladder(ctx: dict, bp=None) -> dict:
    """The work product: cumulative usable liquidity by value date against cumulative stress obligations,
    with sources revalued at the path's worst shock (as the Chapter 14 waterfall does)."""
    si = stress_inputs(ctx)
    bp = dec(bp) if bp is not None else max(c["cum_bp"] for c in si["calls"])
    tv = tier_values(ctx, bp)
    start = si["start"]
    labels = [("T+0 (by 14:00 Monday)", 0), ("T+1", 1), ("T+2", 2), ("T+3", 3), ("T+4", 4), ("T+5 (Ch 14 deadline)", 5)]
    rows = []
    for lab, n in labels:
        vd = add_bd(ctx, start, n)
        avail = sum((r["value"] for r in tv["rows"] if r["usable"] and r["days"] <= n), ZERO)
        req = sum((dec(o["amount"]) for o in si["obligations"] if o["date"] <= vd), ZERO)
        with localcontext(CTX):
            rows.append({"bucket": lab, "value_date": vd, "available": avail, "required": req, "gap": avail - req,
                         "coverage": (avail / req if req > 0 else None)})
    memo = {"promised_sponsor": si["sponsor_actual"]["amount"], "gated_private": tv["t4"], "encumbered": tv["encumbered"]}
    return {"bp": bp, "rows": rows, "memo": memo, "tiers": tv}


def ch14_reconciliation(ctx: dict, bp: int = 250) -> dict:
    """Single-day Chapter 14 stress: five-day deadline versus same-day cut-off."""
    wf = he.waterfall(ctx["c14"], bp)
    call = q2(wf["call"]["call"])
    avail5 = usable_by(ctx, bp, ctx["plan_a"]["stress_week"]["normal_terms_days"])
    avail0 = usable_by(ctx, bp, 0)
    with localcontext(CTX):
        return {"bp": D(bp), "call": call, "ch14_available": wf["available"], "ch17_available_5d": avail5,
                "ties": q2(avail5) == q2(wf["available"]), "coverage_5d": avail5 / call, "available_same_day": avail0,
                "same_day_shortfall": max(ZERO, call - avail0), "coverage_same_day": avail0 / call}


# ------------------------------------------------------------------ Plan A FY2026/27 maturity profile
def _month_day(y: int, m: int, day: int) -> date:
    import calendar
    return date(y, m, min(day, calendar.monthrange(y, m)[1]))


def plan_a_events(ctx: dict, include_recovery: bool = True) -> tuple[list, list]:
    pa = ctx["plan_a"]
    fy0, fy1 = d(pa["fy"]["start"]), d(pa["fy"]["end"])
    months = []
    y, m = fy0.year, fy0.month
    while date(y, m, 1) <= fy1:
        months.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    ins, outs = [], []
    sch = pa["schedule"]
    for y, m in months:
        pay = adjust(ctx, _month_day(y, m, sch["sponsor_pays_on_day"]), "preceding")
        ins.append({"id": f"CONTRIB-ER-{y}-{m:02d}", "amount": dec(sch["employer_regular_monthly"]), "date": pay, "time": "11:00", "kind": "EMPLOYER_REGULAR"})
        ins.append({"id": f"CONTRIB-EE-{y}-{m:02d}", "amount": dec(sch["members_monthly"]), "date": pay, "time": "11:00", "kind": "MEMBERS"})
        outs.append({"id": f"PAYROLL-{y}-{m:02d}", "amount": dec(pa["payroll"]["monthly"]), "date": adjust(ctx, _month_day(y, m, pa["payroll"]["day"]), "preceding"),
                     "cutoff": pa["payroll"]["cutoff"], "kind": "PENSIONS"})
        outs.append({"id": f"ADMIN-{y}-{m:02d}", "amount": dec(pa["admin"]["monthly"]), "date": adjust(ctx, _month_day(y, m, pa["admin"]["day"]), "preceding"),
                     "cutoff": "16:00", "kind": "ADMIN"})
    for inc in pa["income"]:
        for x in inc["dates"]:
            ins.append({"id": f"INCOME-{inc['id']}-{x}", "amount": dec(inc["amount"]), "date": adjust(ctx, d(x), "following"), "time": "10:00", "kind": "INCOME"})
    if include_recovery:
        for i in pa["recovery_plan"]["instalments"]:
            dd = adjust(ctx, d(i["date"]), "preceding")
            if fy0 <= dd <= fy1:
                ins.append({"id": f"RP-{i['date']}", "amount": dec(i["amount"]), "date": dd, "time": "11:00", "kind": "RECOVERY_PLAN"})
    cc = pa["private_capital_call"]
    outs.append({"id": "PM-CAPITAL-CALL", "amount": dec(cc["amount"]), "date": adjust(ctx, d(cc["date"]), "following"), "cutoff": "16:00", "kind": "CAPITAL_CALL"})
    return ins, outs


def maturity_profile(ctx: dict, include_recovery: bool = True) -> dict:
    pa = ctx["plan_a"]
    ins, outs = plan_a_events(ctx, include_recovery)
    fy0, fy1 = d(pa["fy"]["start"]), d(pa["fy"]["end"])
    led = run_ledger(ctx, fy0, fy1, dec(pa["opening_tier1"]), ins, outs)
    months = {}
    for x in ins:
        k = (x["date"].year, x["date"].month)
        months.setdefault(k, {"in": {}, "out": {}})["in"][x["kind"]] = months.setdefault(k, {"in": {}, "out": {}})["in"].get(x["kind"], ZERO) + x["amount"]
    for x in outs:
        k = (x["date"].year, x["date"].month)
        months.setdefault(k, {"in": {}, "out": {}})["out"][x["kind"]] = months[k]["out"].get(x["kind"], ZERO) + x["amount"]
    target = dec(pa["opening_tier1"])
    rows, cum = [], target
    for k in sorted(months):
        i = sum(months[k]["in"].values(), ZERO)
        o = sum(months[k]["out"].values(), ZERO)
        cum += i - o
        rows.append({"sweep": i - o, "month": f"{k[0]}-{k[1]:02d}", "contributions": sum((v for kk, v in months[k]["in"].items() if kk in ("EMPLOYER_REGULAR", "MEMBERS", "RECOVERY_PLAN")), ZERO),
                     "income": months[k]["in"].get("INCOME", ZERO), "benefits": months[k]["out"].get("PENSIONS", ZERO),
                     "expenses": months[k]["out"].get("ADMIN", ZERO), "other_out": months[k]["out"].get("CAPITAL_CALL", ZERO),
                     "net": i - o, "closing": cum})
    tot = lambda kind, lst: sum((x["amount"] for x in lst if x["kind"] == kind), ZERO)  # noqa: E731
    totals = {"employer_regular": tot("EMPLOYER_REGULAR", ins), "members": tot("MEMBERS", ins), "recovery_plan": tot("RECOVERY_PLAN", ins),
              "income": tot("INCOME", ins), "pensions": tot("PENSIONS", outs), "admin": tot("ADMIN", outs),
              "capital_call": tot("CAPITAL_CALL", outs)}
    totals["contributions"] = totals["employer_regular"] + totals["members"] + totals["recovery_plan"]
    totals["net_before_income"] = totals["contributions"] - totals["pensions"] - totals["admin"] - totals["capital_call"]
    totals["net"] = totals["net_before_income"] + totals["income"]
    low = min(led["days"], key=lambda r: (r["closing"], r["date"]))
    sw0 = d(pa["stress_week"]["window"][0])
    t1_morning = target + sum((x["amount"] for x in ins if x["date"].year == sw0.year and x["date"].month == sw0.month and x["date"] < sw0), ZERO)         - sum((x["amount"] for x in outs if x["date"].year == sw0.year and x["date"].month == sw0.month and x["date"] < sw0), ZERO)
    return {"rows": rows, "totals": totals, "closing": led["closing"], "min_balance": low["closing"], "min_date": low["date"],
            "misses": led["misses"], "tier1_target": target, "tier1_stress_morning_base": t1_morning,
            "sweep_policy": "month-end: Tier 1 restored to the target; the month's net flow is swept to (or raised from) Tier 2"}


def fy2025_26_reconciliation(ctx: dict) -> dict:
    f = {k: dec(v) for k, v in ctx["plan_a"]["fy2025_26_cash"].items() if k != "source"}
    benefits = f["pensions"] + f["transfer_out"]
    net = f["employer_regular"] + f["employer_deficit"] + f["members"] - benefits - f["admin"]
    return {"employer": f["employer_regular"] + f["employer_deficit"], "members": f["members"], "benefits": benefits,
            "admin": f["admin"], "net": net, "net_excl_deficit": net - f["employer_deficit"],
            "net_excl_deficit_and_transfer": net - f["employer_deficit"] + f["transfer_out"]}


# ------------------------------------------------------------------ recovery plans and covenant
def pv_instalments(instalments: list[dict], rate, base: date) -> D:
    """Chapter 16 convention: discount on actual days / 365 from the valuation date."""
    r = dec(rate)
    tot = ZERO
    with localcontext(CTX):
        for i in instalments:
            t = D((d(i["date"]) - base).days) / D(365)
            tot += dec(i["amount"]) / (ONE + r) ** t
    return tot


def recovery_tracker(ctx: dict, stress: bool = False) -> dict:
    pa, ml = ctx["plan_a"], ctx["mldb"]
    rp_a = pa["recovery_plan"]
    pv_a = pv_instalments(rp_a["instalments"], rp_a["discount_rate"], d(rp_a["valuation_date"]))
    rp_m = ml["recovery_plan"]
    inst_m = [dict(i) for i in rp_m["instalments"]]
    cov = ml["covenant"]
    if stress:
        for i in inst_m:
            if i["date"] == cov["stress_proposal"]["defer"]:
                i["date"] = cov["stress_proposal"]["to"]
    pv_m = pv_instalments(inst_m, rp_m["discount_rate"], d(rp_m["agreed_at"]))
    fy0, fy1 = d(pa["fy"]["start"]), d(pa["fy"]["end"])
    due_a = sum((dec(i["amount"]) for i in rp_a["instalments"] if fy0 <= d(i["date"]) <= fy1), ZERO)
    due_m = sum((dec(i["amount"]) for i in inst_m if fy0 <= d(i["date"]) <= fy1), ZERO)
    regular = dec(pa["schedule"]["employer_regular_monthly"]) * 12
    required = regular + due_a + due_m
    budget = dec(cov["budget_stress"] if stress else cov["budget_base"])
    with localcontext(CTX):
        ratio = required / budget
    # the deferral is assessed against the unrevised demand: had nothing been moved, would it be affordable?
    unrevised = regular + due_a + sum((dec(i["amount"]) for i in rp_m["instalments"] if fy0 <= d(i["date"]) <= fy1), ZERO)
    with localcontext(CTX):
        unrevised_ratio = unrevised / budget
    status = "AFFORDABLE"
    if unrevised_ratio > dec(cov["threshold"]):
        status = "SCHEDULE_REVISION_REQUIRED" if ratio <= dec(cov["threshold"]) else "UNAFFORDABLE"
    return {"plan_a_pv": pv_a, "plan_a_deficit": dec(rp_a["deficit"]), "plan_a_cover": pv_a / dec(rp_a["deficit"]),
            "plan_a_status": rp_a["status"], "mldb_pv": pv_m, "mldb_deficit": dec(ml["pinned"]["tp_deficit"]),
            "mldb_instalments": inst_m, "fy_regular": regular, "fy_plan_a_rp": due_a, "fy_mldb_rp": due_m,
            "required": required, "budget": budget, "ratio": ratio, "unrevised_required": unrevised,
            "unrevised_ratio": unrevised_ratio, "status": status, "stress": stress}


def deferral_consequences(ctx: dict) -> dict:
    base, st = recovery_tracker(ctx), recovery_tracker(ctx, stress=True)
    due = d(ctx["mldb"]["covenant"]["stress_proposal"]["defer"])
    return {"pv_base": base["mldb_pv"], "pv_stress": st["mldb_pv"], "pv_loss": base["mldb_pv"] - st["mldb_pv"],
            "revise_by": due, "if_not_revised": "S228_FAILURE: contribution not paid on or before the due date",
            "revision_requires": "revised schedule certified by the Scheme Actuary (PA 2004 s.227(5)) before the due date",
            "ratio_base": base["ratio"], "ratio_stress_unrevised": st["unrevised_ratio"], "ratio_stress": st["ratio"],
            "status_stress": st["status"]}


def mldb_ladder(ctx: dict, stress: bool = False) -> dict:
    ml, pa = ctx["mldb"], ctx["plan_a"]
    fy0, fy1 = d(pa["fy"]["start"]), d(pa["fy"]["end"])
    ins, outs = [], []
    for inst in ml["instruments"]:
        for x in inst["dates"]:
            ins.append({"id": f"COUPON-{inst['id']}-{x}", "amount": dec(inst["coupon"]), "date": adjust(ctx, d(x), "following"), "time": "10:00", "kind": "INCOME"})
    rt = recovery_tracker(ctx, stress)
    for i in rt["mldb_instalments"]:
        dd = adjust(ctx, d(i["date"]), "preceding")
        if fy0 <= dd <= fy1:
            ins.append({"id": f"RP-{i['date']}", "amount": dec(i["amount"]), "date": dd, "time": "11:00", "kind": "RECOVERY_PLAN"})
    y, m = fy0.year, fy0.month
    while date(y, m, 1) <= fy1:
        outs.append({"id": f"PAYROLL-{y}-{m:02d}", "amount": dec(ml["payroll"]["monthly"]),
                     "date": adjust(ctx, _month_day(y, m, ml["payroll"]["day"]), "preceding"), "cutoff": ml["payroll"]["cutoff"], "kind": "PENSIONS", "known": fy0})
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    sales = []

    def planner(day, bal, overdue, inflows, obligations):
        # look one settlement cycle ahead: sell gilts today for value on the next business day if that day's payroll
        # would otherwise be short (MLDB holds no cash buffer)
        vd = value_date(ctx, day, "GILT")
        pos = bal - sum((o["remaining"] for o in overdue), ZERO)
        ev = [(x["date"], x["time"], 0, dec(x["amount"])) for x in inflows if (x["date"] > day or (x["date"] == day and x["time"] >= "09:30")) and x["date"] <= vd]
        ev += [(x["date"], x["cutoff"], 1, -dec(x["amount"])) for x in obligations if day <= x["date"] <= vd and not x.get("_done")]
        worst = pos if not ev else None
        for e in sorted(ev, key=lambda e: (e[0], e[1], e[2])):
            pos += e[3]
            worst = pos if worst is None else min(worst, pos)
        need = ceil_k(-min(worst, ZERO))
        if need <= 0:
            return []
        s = {"id": f"MLDB-SALE-{len(sales) + 1}", "amount": need, "date": vd, "time": ctx["conventions"]["settlement_time"], "trade_date": day, "kind": "GILT"}
        sales.append(s)
        return [s]

    led = run_ledger(ctx, fy0, fy1, dec(ml["opening_cash"]), ins, outs, planner)
    tot_in = sum((x["amount"] for x in ins if x["kind"] == "INCOME"), ZERO)
    rp = sum((x["amount"] for x in ins if x["kind"] == "RECOVERY_PLAN"), ZERO)
    ben = sum((x["amount"] for x in outs), ZERO)
    return {"stress": stress, "sales": sales, "sold": sum((s["amount"] for s in sales), ZERO), "misses": led["misses"],
            "closing": led["closing"], "income": tot_in, "recovery": rp, "benefits": ben,
            "net_before_income": rp - ben, "net": rp + tot_in - ben}


# ------------------------------------------------------------------ Aurelia and Northbridge
def aurelia_sweep(ctx: dict) -> dict:
    a = ctx["aurelia"]
    trade, due = d(a["trade_date"]), d(a["due_date"])
    views = {v: fx_spot(ctx, trade, v) for v in ("WEEKDAYS", "GB_ONLY", "JOINT")}
    eur = q2(dec(a["monthly_gbp"]) * dec(a["eur_per_gbp"]))
    late = bd_between(ctx, due, views["JOINT"])
    latest_trade = trade
    while fx_spot(ctx, latest_trade, "JOINT") > due:
        latest_trade -= timedelta(days=1)
    return {"trade": trade, "due": due, "views": views, "eur": eur, "gbp": dec(a["monthly_gbp"]),
            "late_bd": late, "status": "LATE" if views["JOINT"] > due else "ON_TIME",
            "naive_status": "ON_TIME" if views["WEEKDAYS"] <= due else "LATE", "latest_trade": latest_trade,
            "consequence": "PA 2004 s.228(1) failure to pay on or before the due date; trustees assess s.228(2) material significance"}


def nb_deadline(ctx: dict, y: int, m: int) -> date:
    """SI 1996/1715 reg. 16(1): 22 days (electronic) or 19 days commencing the day after the month of deduction."""
    import calendar
    last = date(y, m, calendar.monthrange(y, m)[1])
    n = 22 if ctx["northbridge"]["electronic"] else 19
    return last + timedelta(days=n)


def northbridge_schedule(ctx: dict) -> dict:
    nb = ctx["northbridge"]
    if nb["kind"] != "DC":
        raise LiquidityError("Northbridge expected DC")
    rows = []
    months = [(2026, 3)] + [(2026, m) for m in range(4, 13)] + [(2027, m) for m in range(1, 4)]
    for y, m in months:
        dl = nb_deadline(ctx, y, m)
        practical = adjust(ctx, dl, "preceding")
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        planned = adjust(ctx, _month_day(ny, nm, nb["remit_day"]), "preceding")
        key = f"{y}-{m:02d}"
        paid = planned
        if key == "2026-03":
            paid = d(nb["march_2026"]["paid"])
        if key == nb["incident"]["month"]:
            paid = d(nb["incident"]["paid"])
        total = dec(nb["monthly_total"])
        rows.append({"month": key, "deadline": dl, "practical": practical, "paid": paid, "total": total,
                     "member_part": q2(total * dec(nb["member_share"])), "late_days": max(0, (paid - dl).days),
                     "status": "LATE" if paid > dl else "ON_TIME"})
    return {"rows": rows, "late": [r for r in rows if r["status"] == "LATE"],
            "annual_fy2026_27": sum((r["total"] for r in rows if r["month"] != "2026-03"), ZERO)}


def refuse_dc(ctx: dict, plan: str, module: str):
    if plan == "NB-DC":
        raise InapplicableDCPlanError(f"INAPPLICABLE_DC_PLAN: {module} applies to defined benefit plans; Northbridge NB-DC "
                                      "has no collateral waterfall, recovery plan or schedule of contributions")
    return True


def collateral_for(ctx: dict, plan: str):
    refuse_dc(ctx, plan, "collateral waterfall")
    return stress_week(ctx)


def recovery_for(ctx: dict, plan: str):
    refuse_dc(ctx, plan, "recovery plan tracker")
    return recovery_tracker(ctx)


# ------------------------------------------------------------------ advanced case (toc ledger)
def advanced_case(ctx: dict) -> dict:
    a = ctx["advanced_case"]
    A0, A1 = (dec(x) for x in a["assets"])
    L0, L1 = (dec(x) for x in a["liabilities"])
    day0 = date(2026, 10, 26)
    sale = {"id": "SALE", "amount": dec(a["sale"]), "date": add_bd(ctx, day0, 1), "time": "10:00"}
    call = {"id": "CALL", "amount": dec(a["call"]), "date": day0, "cutoff": "14:00"}
    led = run_ledger(ctx, day0, add_bd(ctx, day0, 1), dec(a["cash"]), [sale], [call])
    with localcontext(CTX):
        return {"ratio_before": A0 / L0 * 100, "ratio_after": A1 / L1 * 100, "shortfall": led["misses"][0]["shortfall"] if led["misses"] else ZERO,
                "closing_next_day": led["closing"], "bridge": led["misses"][0]["shortfall"] if led["misses"] else ZERO}


# ------------------------------------------------------------------ planted bugs
def bug_a_unsettled_as_cash(ctx: dict) -> dict:
    t, b = stress_week(ctx), stress_week(ctx, "BUG_A")
    return {"true_shortfall": t["same_day_shortfall"], "reported_shortfall": b["same_day_shortfall"],
            "hidden": t["same_day_shortfall"] - b["same_day_shortfall"], "true_status": t["status"], "reported_status": b["status"],
            "true_total": t["total_shortfall"], "reported_total": b["total_shortfall"],
            "true_misses": len(t["misses"]), "reported_misses": len(b["misses"]), "caught_by": "UNSETTLED_AS_CASH"}


def bug_b_buffer(ctx: dict, bp: int = 250, days: int = 5) -> dict:
    good = usable_by(ctx, bp, days)
    bad = usable_by(ctx, bp, days, include_gated=True, include_encumbered=True)
    call = q2(he.recap_call(ctx["c14"], bp)["call"])
    with localcontext(CTX):
        return {"correct_buffer": good, "reported_buffer": bad, "overstatement": bad - good,
                "gated": tier_values(ctx, bp)["t4"], "encumbered": tier_values(ctx, bp)["encumbered"],
                "correct_coverage": good / call, "reported_coverage": bad / call, "same_day_correct": usable_by(ctx, bp, 0),
                "same_day_reported": usable_by(ctx, bp, 0, True, True), "caught_by": ("GATED_IN_BUFFER", "ENCUMBERED_IN_BUFFER")}


def bug_c_contributions_on_time(ctx: dict) -> dict:
    t, b, rz = stress_week(ctx), stress_week(ctx, "BUG_C"), stress_week(ctx, "BUG_C_REALISED")
    au = aurelia_sweep(ctx)
    dc = deferral_consequences(ctx)
    return {"true_shortfall": t["same_day_shortfall"], "reported_shortfall": b["same_day_shortfall"],
            "hidden": t["same_day_shortfall"] - b["same_day_shortfall"], "true_total": t["total_shortfall"],
            "reported_total": b["total_shortfall"], "realised_total": rz["total_shortfall"],
            "realised_misses": [(m["id"], m["shortfall"]) for m in rz["misses"]], "aurelia_true": au["status"], "aurelia_reported": au["naive_status"],
            "mldb_pv_true": dc["pv_stress"], "mldb_pv_reported": dc["pv_base"], "mldb_pv_hidden": dc["pv_loss"],
            "caught_by": "CONTRIBUTION_TIMING_ASSUMED"}


# ------------------------------------------------------------------ acceptance challenge
def _panel(pid, desc, plan, basis, funded_value, shortfall, evidence, naive_shortfall=None, ratio=None):
    return {"id": pid, "description": desc, "plan": plan, "basis": basis, "funded": funded_value, "ratio": ratio,
            "shortfall": shortfall, "reported_shortfall": shortfall if naive_shortfall is None else naive_shortfall,
            "evidence": evidence}


def gate(p: dict) -> tuple[bool, str | None]:
    """Order matters: applicability, labelling and sign, then evidence quality, then the shortfall itself."""
    ev = p["evidence"]
    if p["plan"] == "NB-DC":
        return False, "INAPPLICABLE_DC_PLAN"
    if not p["basis"]:
        return False, "BASIS_UNLABELLED"
    if p["funded"] is None or p["funded"] <= 0:
        return False, "NOT_POSITIVE_FUNDED"
    if ev.get("sales_on_trade_date"):
        return False, "UNSETTLED_AS_CASH"
    if ev.get("gated_counted"):
        return False, "GATED_IN_BUFFER"
    if ev.get("encumbered_counted"):
        return False, "ENCUMBERED_IN_BUFFER"
    if ev.get("sponsor_on_promise"):
        return False, "CONTRIBUTION_TIMING_ASSUMED"
    if ev.get("granularity") != "INTRADAY":
        return False, "CUTOFF_IGNORED"
    if p["shortfall"] <= 0 or ev.get("horizon_bd", 99) > 5:
        return False, "NO_NEAR_TERM_SHORTFALL"
    return True, None


def naive_check(p: dict) -> bool:
    """What a reviewer accepts who looks only at the two headline numbers."""
    return p["funded"] is not None and p["funded"] > 0 and p["reported_shortfall"] > 0


def acceptance_challenge(ctx: dict) -> dict:
    intr = {"granularity": "INTRADAY", "horizon_bd": 0}
    t = stress_week(ctx)
    f100 = funded(ctx, 100)
    f0 = funded(ctx, 0)
    ias = lambda f: f["ACCOUNTING_IAS19"]["surplus"]  # noqa: E731
    tp = lambda f: f["TECHNICAL_PROVISIONS"]["surplus"]  # noqa: E731
    r14 = ch14_reconciliation(ctx, 250)
    f250 = funded(ctx, 250)
    nt = stress_week(ctx, "NORMAL_TERMS")
    ba, bc_ = stress_week(ctx, "BUG_A"), stress_week(ctx, "BUG_C")
    b = bug_b_buffer(ctx)
    adv = advanced_case(ctx)
    dc = deferral_consequences(ctx)
    au = aurelia_sweep(ctx)
    panels = [
        _panel("P01", "Plan A, no stress: IAS 19 surplus and a quiet week", "PLAN_A", "ACCOUNTING_IAS19", ias(f0), ZERO, intr, ratio=f0["ACCOUNTING_IAS19"]["ratio"]),
        _panel("P02", "Plan A stress week, intraday ledger: IAS 19 surplus after +100 bp, Monday call short at 14:00", "PLAN_A", "ACCOUNTING_IAS19", ias(f100), t["same_day_shortfall"], intr, ratio=f100["ACCOUNTING_IAS19"]["ratio"]),
        _panel("P03", "Plan A stress week on the technical-provisions basis: the funding deficit turns into a surplus the same morning", "PLAN_A", "TECHNICAL_PROVISIONS", tp(f100), t["same_day_shortfall"], intr, ratio=f100["TECHNICAL_PROVISIONS"]["ratio"]),
        _panel("P04", "Plan A stress week under the Chapter 14 five-day terms", "PLAN_A", "ACCOUNTING_IAS19", ias(f100), nt["same_day_shortfall"], {"granularity": "INTRADAY", "horizon_bd": 5}),
        _panel("P05", "Plan A single-day +250 bp Chapter 14 stress with a same-day cut-off", "PLAN_A", "ACCOUNTING_IAS19", ias(f250), r14["same_day_shortfall"], intr, ratio=f250["ACCOUNTING_IAS19"]["ratio"]),
        _panel("P06", "Bug (a): sale proceeds counted on the trade date", "PLAN_A", "ACCOUNTING_IAS19", ias(f100), t["same_day_shortfall"], dict(intr, sales_on_trade_date=True), naive_shortfall=ba["same_day_shortfall"]),
        _panel("P07", "Bug (b): private-markets fund counted in the buffer", "PLAN_A", "ACCOUNTING_IAS19", ias(f250), r14["same_day_shortfall"], dict(intr, gated_counted=True), naive_shortfall=max(ZERO, r14["call"] - b["same_day_reported"])),
        _panel("P08", "Bug (b): repo-encumbered LDI gilts counted in the buffer", "PLAN_A", "ACCOUNTING_IAS19", ias(f250), r14["same_day_shortfall"], dict(intr, encumbered_counted=True), naive_shortfall=max(ZERO, r14["call"] - b["same_day_reported"])),
        _panel("P09", "Bug (c): sponsor instalment assumed at the promised time", "PLAN_A", "ACCOUNTING_IAS19", ias(f100), t["same_day_shortfall"], dict(intr, sponsor_on_promise=True), naive_shortfall=bc_["same_day_shortfall"]),
        _panel("P10", "End-of-week netting: the week's flows summed with no cut-off", "PLAN_A", "ACCOUNTING_IAS19", ias(f100), t["same_day_shortfall"], {"granularity": "WEEKLY", "horizon_bd": 4}, naive_shortfall=max(ZERO, -t["end_balance_naive"])),
        _panel("P11", "Funded status quoted without its basis", "PLAN_A", None, ias(f100), t["same_day_shortfall"], intr),
        _panel("P12", "Advanced case: 95/100 to 92/94, cash 2, call 5 today, sale 4 tomorrow", "ADVANCED", "TOY", dec(adv["ratio_after"]) - 100, adv["shortfall"], intr, ratio=adv["ratio_after"]),
        _panel("P13", "MLDB under covenant stress: deficit with a deferred instalment", "MLDB", "TECHNICAL_PROVISIONS", -dec(ctx["mldb"]["pinned"]["tp_deficit"]), dec(ctx["mldb"]["recovery_plan"]["instalments"][0]["amount"]), {"granularity": "DAILY", "horizon_bd": 0}),
        _panel("P14", "Aurelia AUK: contribution value date misses the due date", "AUK", "ACCOUNTING_IAS19", D("-2150000.00"), au["gbp"], {"granularity": "DAILY", "horizon_bd": 1}),
        _panel("P15", "Northbridge DC pushed through the DB ladder", "NB-DC", "DC", None, ZERO, intr),
    ]
    rows = []
    for p in panels:
        ok, code = gate(p)
        rows.append({**p, "accepted": ok, "code": code, "naive": naive_check(p)})
    acc = [r for r in rows if r["accepted"]]
    bad_naive = [r for r in rows if not r["accepted"] and r["naive"]]
    missed = [r for r in rows if r["shortfall"] > 0 and r["reported_shortfall"] == 0]
    return {"rows": rows, "accepted": [r["id"] for r in acc], "refused": [r["id"] for r in rows if not r["accepted"]],
            "naive_accepts_bad": [r["id"] for r in bad_naive], "hidden_by_view": [r["id"] for r in missed], "passed": bool(acc) and all(r["funded"] > 0 and r["shortfall"] > 0 for r in acc),
            "codes": sorted({r["code"] for r in rows if r["code"]})}


# ------------------------------------------------------------------ summary
def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    sw = stress_week(ctx)
    ac = acceptance_challenge(ctx)
    return {"calls": [str(c["call"]) for c in sw["calls"]], "shortfall": str(sw["same_day_shortfall"]),
            "closing": str(sw["closing"]), "sold": {k: str(v) for k, v in sw["sold"].items()},
            "accepted": ac["accepted"], "refused": ac["refused"], "naive_bad": ac["naive_accepts_bad"],
            "profile_net": str(maturity_profile(ctx)["totals"]["net"]), "mldb_pv_stress": str(q2(recovery_tracker(ctx, True)["mldb_pv"])),
            "aurelia": aurelia_sweep(ctx)["views"]["JOINT"].isoformat(), "nb_late": [r["month"] for r in northbridge_schedule(ctx)["late"]]}


def fingerprint(ctx: dict | None = None) -> str:
    return hashlib.sha256(json.dumps(summary(ctx), sort_keys=True).encode()).hexdigest()[:16]


def main(argv=None) -> int:
    ctx = load()
    sw = stress_week(ctx)
    for c in sw["calls"]:
        print(f"{c['date']} +{c['cum_bp']}bp call {money(c['call'])} headroom {c['headroom_before']:.2f} -> {c['headroom_after']:.2f}")
    for r in sw["log"]:
        print(" ", r["date"], r["time"], r["id"], money(r["amount"]), money(r["balance"]), r["note"])
    print("misses", [(m["id"], money(m["shortfall"])) for m in sw["misses"]], "closing", money(sw["closing"]),
          "end-of-week naive", money(sw["end_balance_naive"]))
    ac = acceptance_challenge(ctx)
    print(f"Acceptance: {len(ac['rows'])} panels ({len(ac['accepted'])} accepted: {', '.join(ac['accepted'])}; "
          f"{len(ac['refused'])} refused); naive check accepts {len(ac["naive_accepts_bad"])} bad panel(s); headline views hide {len(ac["hidden_by_view"])} real shortfalls")
    print("fingerprint", fingerprint(ctx))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
