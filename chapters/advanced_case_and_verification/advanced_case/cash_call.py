#!/usr/bin/env python3
"""Advanced executable case: "A better funded plan still misses a cash call" (production-style solution).

The case was taught in Chapter 17 in a form small enough to do by hand (95/100 -> 92/94, cash 2, call 5 today,
sale 4 settles tomorrow, bridge 3). This module is the production-style solution the planning ledger asks for
(planning/toc_and_ledger.md section F). It runs on two fixtures in one schema:

  ADV-1.0.0  the Chapter 17 teaching case restated (DIRECT mode: balance-sheet values given), tied to CH17-1.0.0;
  ADV-2.0.0  a second, independent fixture (PRICED mode): the Calder Valley Staff Pension Scheme over a gilt-yield
             stress that straddles the May 2026 bank holiday, with exact zero-coupon pricing, a leverage-policy LDI
             fund whose recapitalisation calls fall due at a same-day cut-off, a money-market fund with a dealing
             cut-off, settlement lags on a holiday calendar, a late sponsor contribution and the trustees'
             instructions as executed.

What it produces
  funded status   on each declared basis, labelled, at the base date and at every point of the stress path;
  calls           the LDI fund's calls along the path (leverage policy, calls already paid count towards NAV);
  ledger          an intraday cash ledger: inflows at their value date and time, obligations at their cut-off,
                  partial payment, overdue items cured first-in first-out from later inflows, optional facility;
                  every event is hash-chained;
  bridge          the bridge required (closed form, cross-checked against the simulation), the minimum opening
                  cash, the length of each miss, and the best-achievable ladder (fastest sources, usable only);
  counterfactuals and examiner variants by declared overrides of the fixture;
  acceptance      a gate that classifies analyses submitted by a dashboard team, with refusal codes, and a naive
                  headline tie-out for comparison;
  planted bugs    (a) sale proceeds valued on the trade date, (b) gated and encumbered assets in the buffer,
                  (c) sponsor cash counted when promised, (d) settlement counted on weekdays, ignoring holidays.

Python 3.13 standard library only. Every amount, date, time, rate and policy is SYNTHETIC.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from dataclasses import dataclass, replace, asdict
from datetime import date, datetime, timedelta
from decimal import Decimal as D, ROUND_HALF_UP, Context, localcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURE = HERE / "fixture_adv_2.json"
TEACHING = HERE / "fixture_adv_1_teaching.json"
CTX = Context(prec=40)
ZERO, ONE, BP = D(0), D(1), D("0.0001")
HUNDRED = D(100)

REFUSAL_CODES = {
    "UNSETTLED_AS_CASH": "sale proceeds counted before their settlement date and time",
    "GATED_IN_BUFFER": "a gated fund counted as usable liquidity",
    "ENCUMBERED_IN_BUFFER": "assets inside the leveraged LDI fund counted as usable liquidity",
    "CONTRIBUTION_TIMING_ASSUMED": "sponsor cash counted when promised rather than when received",
    "CALENDAR_IGNORED": "settlement counted on weekdays, ignoring the holiday calendar",
    "CUTOFF_IGNORED": "obligations netted at the end of the day instead of paid at their cut-off",
    "VALUE_TIME_IGNORED": "same-day inflows counted from the start of the day, before their value time",
    "BASIS_UNLABELLED": "a funding ratio shown without its measurement basis",
    "MEASUREMENT_DATE_MISMATCH": "assets and liabilities taken from different dates",
    "INAPPLICABLE_DC_PLAN": "a funding ratio requested for a defined contribution plan",
    "FUNDING_AS_LIQUIDITY": "an improvement in funded status offered as evidence that cash calls can be met",
    "BRIDGE_UNDERSIZED": "bridge sized below the largest shortfall at any cut-off",
    "ARITHMETIC_MISMATCH": "a claimed figure does not equal the recomputation under the analysis's own method",
}


class AdvancedCaseError(Exception):
    """Base error."""


class FixtureError(AdvancedCaseError):
    """The fixture fails validation; .problems lists every problem found."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


class InvariantError(AdvancedCaseError):
    """An internal cross-check failed (closed form against simulation)."""


# ------------------------------------------------------------------ method and planted bugs
@dataclass(frozen=True)
class Method:
    settlement: str = "VALUE_DATE"      # VALUE_DATE | TRADE_DATE            (bug a)
    buffer: str = "USABLE"              # USABLE | INCLUDES_GATED_ENCUMBERED (bug b)
    sponsor: str = "RECEIPT"            # RECEIPT | PROMISE                  (bug c)
    calendar: str = "HOLIDAYS"          # HOLIDAYS | WEEKDAYS                (bug d)
    timing: str = "CUTOFF"              # CUTOFF | END_OF_DAY
    value_time: str = "TIMED"           # TIMED | START_OF_DAY


CORRECT = Method()
BUGS = {"a": {"settlement": "TRADE_DATE"}, "b": {"buffer": "INCLUDES_GATED_ENCUMBERED"},
        "c": {"sponsor": "PROMISE"}, "d": {"calendar": "WEEKDAYS"}}
METHOD_CODES = {("settlement", "TRADE_DATE"): "UNSETTLED_AS_CASH", ("sponsor", "PROMISE"): "CONTRIBUTION_TIMING_ASSUMED",
                ("calendar", "WEEKDAYS"): "CALENDAR_IGNORED", ("timing", "END_OF_DAY"): "CUTOFF_IGNORED",
                ("value_time", "START_OF_DAY"): "VALUE_TIME_IGNORED"}


def method_for(bugs=(), **kw) -> Method:
    m = CORRECT
    for b in bugs:
        m = replace(m, **BUGS[b])
    return replace(m, **kw) if kw else m


# ------------------------------------------------------------------ small helpers
def dec(x) -> D:
    return x if isinstance(x, D) else D(str(x))


def q2(x) -> D:
    return dec(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def q4(x) -> D:
    return dec(x).quantize(D("0.0001"), rounding=ROUND_HALF_UP)


def money(x) -> str:
    return f"{q2(x):,.2f}"


def pct(x, dp: int = 4) -> str:
    return f"{dec(x).quantize(D(1).scaleb(-dp), rounding=ROUND_HALF_UP)}%"


def d(s: str) -> date:
    return date.fromisoformat(s)


def dt(day: date, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m)


def canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


# ------------------------------------------------------------------ fixture
def _is_amount(x) -> bool:
    try:
        return isinstance(x, str) and dec(x) >= 0
    except Exception:  # noqa: BLE001
        return False


def _is_time(x) -> bool:
    try:
        h, m = x.split(":")
        return len(h) == 2 and len(m) == 2 and 0 <= int(h) < 24 and 0 <= int(m) < 60
    except Exception:  # noqa: BLE001
        return False


def _is_date(x) -> bool:
    try:
        d(x)
        return True
    except Exception:  # noqa: BLE001
        return False


def validate(fx: dict) -> list[str]:
    """Return every problem found; an empty list means the fixture may be used."""
    p = []
    for k in ("fixture_id", "plan", "calendar", "conventions", "window", "trades", "obligations"):
        if k not in fx:
            p.append(f"missing key {k}")
    if p:
        return p
    if fx["plan"].get("kind") != "DB":
        p.append("plan kind must be DB for a funded-status case (DC plans are refused by the gate)")
    for h in fx["calendar"].get("holidays", []):
        if not _is_date(h):
            p.append(f"bad holiday {h}")
    w = fx["window"]
    if not (len(w) == 2 and all(_is_date(x) for x in w) and d(w[0]) <= d(w[1])):
        p.append("window must be two ISO dates in order")
    mode = "DIRECT" if "direct" in fx else "PRICED"
    if mode == "DIRECT":
        dr = fx["direct"]
        for side in ("before", "after"):
            for k in ("assets", "liabilities"):
                if not _is_amount(dr.get(side, {}).get(k)):
                    p.append(f"direct.{side}.{k} must be a non-negative amount string")
        for c in fx.get("calls", []):
            if not (_is_amount(c.get("amount")) and _is_date(c.get("date", "")) and _is_time(c.get("cutoff", ""))):
                p.append(f"bad call {c.get('id')}")
    else:
        for k in ("market", "bases", "liabilities", "holdings", "stress_path"):
            if k not in fx:
                p.append(f"missing key {k}")
        if p:
            return p
        for b in fx["liabilities"]:
            if not (isinstance(b.get("t"), int) and b["t"] > 0 and _is_amount(b.get("amount"))):
                p.append(f"bad liability bucket {b}")
        ids = [b["id"] for b in fx["bases"]]
        if len(set(ids)) != len(ids):
            p.append("duplicate basis id")
        pol = fx["holdings"]["LDI"]["policy"]
        if not dec(pol["target_leverage"]) < dec(pol["max_leverage"]):
            p.append("LDI target leverage must be below the maximum")
        last = None
        for s in fx["stress_path"]:
            if not _is_date(s.get("date", "")):
                p.append(f"bad path date {s}")
            elif last is not None and d(s["date"]) <= last:
                p.append("stress path dates must increase")
            else:
                last = d(s["date"])
        mmf = fx["holdings"]["MMF"]
        if not (_is_time(mmf["dealing_cutoff"]) and _is_time(mmf["value_time"])):
            p.append("MMF times must be HH:MM")
    seen = set()
    for t in fx["trades"]:
        if t["id"] in seen:
            p.append(f"duplicate trade id {t['id']}")
        seen.add(t["id"])
        if t.get("source") not in ("MMF", "GILT", "CREDIT", "EQUITY"):
            p.append(f"trade {t['id']}: source {t.get('source')} cannot be sold (gated or encumbered assets are not tradeable)")
        if not (_is_amount(t.get("proceeds")) and _is_date(t.get("decided", "")) and _is_time(t.get("time", ""))):
            p.append(f"trade {t['id']}: bad proceeds, date or time")
    for o in fx["obligations"]:
        if not (_is_amount(o.get("amount")) and _is_date(o.get("date", "")) and _is_time(o.get("cutoff", ""))):
            p.append(f"obligation {o.get('id')}: bad amount, date or cut-off")
    s = fx.get("sponsor")
    if s:
        for k in ("promised_date", "actual_date"):
            if not _is_date(s.get(k, "")):
                p.append(f"sponsor.{k} must be a date")
        if not _is_amount(s.get("amount")):
            p.append("sponsor.amount must be an amount")
    return p


def load(path: Path | str | None = None) -> dict:
    fx = json.loads(Path(path or FIXTURE).read_text(encoding="utf-8"))
    probs = validate(fx)
    if probs:
        raise FixtureError(probs)
    fx["_mode"] = "DIRECT" if "direct" in fx else "PRICED"
    return fx


def load_teaching() -> dict:
    return load(TEACHING)


def teaching_tie(ctx: dict) -> dict:
    """ADV-1.0.0 must restate CH17-1.0.0 advanced_case exactly."""
    t = ctx["tie_to"]
    src = json.loads((ROOT / t["path"]).read_text(encoding="utf-8"))[t["key"]]
    dr = ctx["direct"]
    pairs = {"assets_before": (src["assets"][0], dr["before"]["assets"]), "assets_after": (src["assets"][1], dr["after"]["assets"]),
             "liabilities_before": (src["liabilities"][0], dr["before"]["liabilities"]),
             "liabilities_after": (src["liabilities"][1], dr["after"]["liabilities"]), "cash": (src["cash"], dr["cash"]),
             "call": (src["call"], ctx["calls"][0]["amount"]), "sale": (src["sale"], ctx["trades"][0]["proceeds"])}
    bad = {k: v for k, v in pairs.items() if dec(v[0]) != dec(v[1])}
    return {"ok": not bad, "mismatches": bad, "fields": len(pairs)}


# ------------------------------------------------------------------ calendar
class Calendar:
    def __init__(self, holidays, weekdays_only: bool = False):
        self.holidays = frozenset(d(h) for h in holidays) if not weekdays_only else frozenset()

    def is_bd(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays

    def add_bd(self, day: date, n: int) -> date:
        cur = day
        while n > 0:
            cur += timedelta(days=1)
            if self.is_bd(cur):
                n -= 1
        return cur

    def next_bd(self, day: date) -> date:
        return self.add_bd(day, 1)

    def days(self, a: date, b: date) -> list[date]:
        out, cur = [], a
        while cur <= b:
            if self.is_bd(cur):
                out.append(cur)
            cur += timedelta(days=1)
        return out


def calendar(ctx: dict, method: Method = CORRECT) -> Calendar:
    return Calendar(ctx["calendar"]["holidays"], weekdays_only=(method.calendar == "WEEKDAYS"))


# ------------------------------------------------------------------ valuation (PRICED mode)
def zcb(amount, y, t: int) -> D:
    with localcontext(CTX):
        return dec(amount) / (ONE + dec(y)) ** t


def shock_on(ctx: dict, day: date) -> D:
    """Cumulative basis-point rise in force on a date (the last path point on or before it)."""
    bp = ZERO
    for s in ctx.get("stress_path", []):
        if d(s["date"]) <= day:
            bp = dec(s["cum_bp"])
    return bp


def valuation(ctx: dict, bp=0) -> dict:
    if ctx["_mode"] == "DIRECT":
        raise AdvancedCaseError("valuation() is for PRICED fixtures; DIRECT fixtures carry their balance sheet")
    h = ctx["holdings"]
    with localcontext(CTX):
        y = dec(ctx["market"]["gilt_yield"]) + dec(bp) * BP
        t1 = sum((dec(x["amount"]) for x in h["T1"]), ZERO)
        mmf = dec(h["MMF"]["amount"])
        gilt = zcb(h["GILT"]["face"], y, h["GILT"]["t"])
        credit = zcb(h["CREDIT"]["face"], y + dec(h["CREDIT"]["spread"]), h["CREDIT"]["t"])
        equity = dec(h["EQUITY"]["value"])
        prop = dec(h["PROPERTY"]["value"])
        ldi_pv = zcb(h["LDI"]["face"], y, h["LDI"]["t"])
        ldi_nav = ldi_pv - dec(h["LDI"]["repo"])
        assets = t1 + mmf + gilt + credit + equity + prop + ldi_nav
        liab = {b["id"]: sum((zcb(x["amount"], y + dec(b["spread"]), x["t"]) for x in ctx["liabilities"]), ZERO) for b in ctx["bases"]}
        tradeable = {"MMF": mmf, "GILT": gilt * (ONE - dec(h["GILT"]["haircut"])),
                     "CREDIT": credit * (ONE - dec(h["CREDIT"]["haircut"])), "EQUITY": equity * (ONE - dec(h["EQUITY"]["haircut"]))}
    return {"bp": dec(bp), "gilt_yield": y, "t1": t1, "mmf": mmf, "gilt": gilt, "credit": credit, "equity": equity, "property": prop,
            "ldi_pv": ldi_pv, "ldi_nav": ldi_nav, "assets": assets, "liabilities": liab, "tradeable": tradeable}


def funded_status(ctx: dict) -> dict:
    """Funded status on every basis: base, each stress-path point; labelled by basis and date."""
    if ctx["_mode"] == "DIRECT":
        dr = ctx["direct"]
        rows = []
        for when in ("before", "after"):
            a, l = dec(dr[when]["assets"]), dec(dr[when]["liabilities"])
            with localcontext(CTX):
                rows.append({"point": when, "basis": dr["basis"], "assets": a, "liabilities": l, "surplus": a - l, "ratio": a / l * HUNDRED})
        return {"rows": rows, "improved": {dr["basis"]: rows[1]["ratio"] > rows[0]["ratio"]},
                "change_pp": {dr["basis"]: rows[1]["ratio"] - rows[0]["ratio"]}}
    pts = [("base", ctx["market"]["base_date"], ZERO)] + [(s["date"], s["date"], dec(s["cum_bp"])) for s in ctx["stress_path"]]
    rows = []
    for label, when, bp in pts:
        v = valuation(ctx, bp)
        for b in ctx["bases"]:
            l = v["liabilities"][b["id"]]
            with localcontext(CTX):
                rows.append({"point": label, "date": when, "bp": bp, "basis": b["id"], "assets": v["assets"], "liabilities": l,
                             "surplus": v["assets"] - l, "ratio": v["assets"] / l * HUNDRED})
    first = {r["basis"]: r for r in rows if r["point"] == "base"}
    last = {r["basis"]: r for r in rows if r["point"] == pts[-1][0]}
    return {"rows": rows, "improved": {b: last[b]["ratio"] > first[b]["ratio"] for b in first},
            "change_pp": {b: last[b]["ratio"] - first[b]["ratio"] for b in first}}


def hedge_ratio(ctx: dict, basis: str = "TECHNICAL_PROVISIONS") -> D:
    """PV01 of the hedge assets (LDI fund and unencumbered gilts) over the PV01 of the liabilities, base date, +1 bp."""
    v0, v1 = valuation(ctx, 0), valuation(ctx, 1)
    with localcontext(CTX):
        da = (v0["ldi_pv"] - v1["ldi_pv"]) + (v0["gilt"] - v1["gilt"]) + (v0["credit"] - v1["credit"])
        dl = v0["liabilities"][basis] - v1["liabilities"][basis]
        return da / dl


# ------------------------------------------------------------------ calls
def calls(ctx: dict, overrides: dict | None = None) -> list[dict]:
    """The LDI fund's recapitalisation calls along the path. NAV includes the calls already made; a call is made when
    leverage (PV / NAV) exceeds the maximum, and restores the target leverage."""
    if ctx["_mode"] == "DIRECT":
        return [{"id": c["id"], "date": d(c["date"]), "cutoff": c["cutoff"], "amount": dec(c["amount"]), "bp": None} for c in ctx["calls"]]
    pol = ctx["holdings"]["LDI"]["policy"]
    mx, tg = dec(pol["max_leverage"]), dec(pol["target_leverage"])
    called, out = ZERO, []
    for s in ctx["stress_path"]:
        v = valuation(ctx, s["cum_bp"])
        with localcontext(CTX):
            nav = v["ldi_nav"] + called
            lev = v["ldi_pv"] / nav if nav > 0 else None
            call = ZERO
            if lev is None or lev > mx:
                call = q2(v["ldi_pv"] / tg - nav)
            called += call
        out.append({"id": f"CALL-{s['date']}", "date": d(s["date"]), "issue": pol["issue_time"], "cutoff": pol["cutoff"],
                    "amount": call, "bp": dec(s["cum_bp"]), "pv": v["ldi_pv"], "nav_before": nav, "leverage_before": lev,
                    "nav_after": nav + call, "leverage_after": (v["ldi_pv"] / (nav + call)) if call > 0 else lev,
                    "called_to_date": called})
    return [c for c in out if c["amount"] > 0] if not (overrides or {}).get("keep_zero") else out


# ------------------------------------------------------------------ events
def value_point(ctx: dict, trade: dict, method: Method = CORRECT) -> tuple[date, str]:
    """When the proceeds of a trade are credited, under a method."""
    cal = calendar(ctx, method)
    dec_day, t = d(trade["decided"]), trade["time"]
    if method.settlement == "TRADE_DATE":
        return dec_day, t
    src = trade["source"]
    if src == "MMF":
        mmf = ctx["holdings"]["MMF"] if ctx["_mode"] == "PRICED" else {"dealing_cutoff": "11:00", "value_time": "14:00"}
        day = dec_day if t <= mmf["dealing_cutoff"] else cal.next_bd(dec_day)
        return day, mmf["value_time"]
    conv = ctx["conventions"]
    trade_day = cal.add_bd(dec_day, conv["decision_lag"][src])
    return cal.add_bd(trade_day, conv["settlement"][src]), conv["settlement_time"]


def capacity_check(ctx: dict) -> list[str]:
    """Trades may not exceed what each source can deliver at the shock in force on the decision date."""
    if ctx["_mode"] == "DIRECT":
        return []
    sold, problems = {}, []
    for t in ctx["trades"]:
        cap = valuation(ctx, shock_on(ctx, d(t["decided"])))["tradeable"][t["source"]]
        sold[t["source"]] = sold.get(t["source"], ZERO) + dec(t["proceeds"])
        if sold[t["source"]] > cap:
            problems.append(f"OVERSOLD {t['source']} at {t['id']}: {money(sold[t['source']])} > {money(cap)}")
    return problems


def events(ctx: dict, method: Method = CORRECT) -> dict:
    inflows, obligations = [], []
    for t in ctx["trades"]:
        day, tm = value_point(ctx, t, method)
        inflows.append({"id": t["id"], "kind": "SALE:" + t["source"], "amount": dec(t["proceeds"]), "date": day, "time": tm})
    s = ctx.get("sponsor")
    if s:
        if method.sponsor == "PROMISE":
            inflows.append({"id": s["id"], "kind": "SPONSOR", "amount": dec(s["amount"]), "date": d(s["promised_date"]), "time": s["promised_time"]})
        else:
            inflows.append({"id": s["id"], "kind": "SPONSOR", "amount": dec(s["amount"]), "date": d(s["actual_date"]), "time": s["actual_time"]})
    for c in calls(ctx):
        due = c["date"]
        terms = int(ctx.get("holdings", {}).get("LDI", {}).get("policy", {}).get("terms_days", 0) or 0)
        if terms:
            due = calendar(ctx, method).add_bd(due, terms)
        obligations.append({"id": c["id"], "kind": "CALL", "amount": c["amount"], "date": due, "cutoff": c["cutoff"]})
    for o in ctx["obligations"]:
        obligations.append({"id": o["id"], "kind": o["kind"], "amount": dec(o["amount"]), "date": d(o["date"]), "cutoff": o["cutoff"]})
    if method.timing == "END_OF_DAY":
        inflows = [dict(x, time="23:59") for x in inflows]
        obligations = [dict(x, cutoff="23:59") for x in obligations]
    if method.value_time == "START_OF_DAY":
        inflows = [dict(x, time="00:00") for x in inflows]
    return {"inflows": inflows, "obligations": obligations}


def opening_cash(ctx: dict) -> D:
    if ctx["_mode"] == "DIRECT":
        return dec(ctx["direct"]["cash"])
    return sum((dec(x["amount"]) for x in ctx["holdings"]["T1"]), ZERO)


# ------------------------------------------------------------------ ledger
def run_ledger(ctx: dict, method: Method = CORRECT, opening=None, facility=None) -> dict:
    """Intraday ledger over the window. Inflows are credited at their value time; obligations are paid at their
    cut-off as far as cash allows, the facility is drawn for any remainder up to its limit, and what is still unpaid
    becomes overdue and is cured first from later inflows. Every event is appended to a SHA-256 chain."""
    ev = events(ctx, method)
    cal = calendar(ctx, method)
    start, end = d(ctx["window"][0]), d(ctx["window"][1])
    bal = dec(opening_cash(ctx) if opening is None else opening)
    limit = dec(ctx.get("facility", {}).get("limit", "0") if facility is None else facility)
    drawn = ZERO
    stream = [(x["date"], x["time"], 0, x["id"], "IN", x) for x in ev["inflows"]]
    stream += [(x["date"], x["cutoff"], 1, x["id"], "OUT", x) for x in ev["obligations"]]
    outside = [s for s in stream if not (start <= s[0] <= end) or not cal.is_bd(s[0])]
    stream = sorted(s for s in stream if s not in outside)
    overdue, log, misses, cures, head = [], [], [], [], "0" * 64

    def rec(day, tm, eid, amount, note):
        nonlocal head
        e = {"seq": len(log) + 1, "date": day.isoformat(), "time": tm, "id": eid, "amount": str(q2(amount)), "balance": str(q2(bal)),
             "drawn": str(q2(drawn)), "note": note, "prev": head}
        head = hashlib.sha256(canon(e).encode()).hexdigest()
        e["hash"] = head
        log.append(e)

    for day, tm, _, eid, kind, x in stream:
        amt = x["amount"]
        if kind == "IN":
            bal += amt
            rec(day, tm, eid, amt, "credit")
            while overdue and bal > 0:
                o = overdue[0]
                pay = min(bal, o["remaining"])
                bal -= pay
                o["remaining"] -= pay
                rec(day, tm, o["id"], -pay, "overdue paid")
                if o["remaining"] == 0:
                    cures.append({"id": o["id"], "cured": dt(day, tm), "missed": o["missed"]})
                    overdue.pop(0)
        else:
            pay = min(max(bal, ZERO), amt)
            bal -= pay
            short = amt - pay
            if short > 0 and limit - drawn > 0:
                draw = min(short, limit - drawn)
                drawn += draw
                short -= draw
                rec(day, tm, "FACILITY", draw, "facility drawn")
            rec(day, tm, eid, -(amt - short), "paid in full" if short == 0 else f"short {money(short)} at cut-off")
            if short > 0:
                m = {"id": eid, "kind": x["kind"], "date": day, "cutoff": tm, "amount": amt, "shortfall": short}
                misses.append(m)
                overdue.append({"id": eid, "remaining": short, "missed": dt(day, tm)})
    for c in cures:
        c["hours"] = D((c["cured"] - c["missed"]).total_seconds()) / D(3600)
    return {"method": asdict(method), "opening": dec(opening_cash(ctx) if opening is None else opening), "closing": bal, "drawn": drawn,
            "limit": limit, "misses": misses, "cures": cures, "overdue": sum((o["remaining"] for o in overdue), ZERO),
            "log": log, "head": head, "events": ev, "excluded": [s[3] for s in outside],
            "status": "MISSED_CUTOFF" if misses else "MET",
            "total_shortfall": sum((m["shortfall"] for m in misses), ZERO),
            "max_shortfall": max((m["shortfall"] for m in misses), default=ZERO)}


def cumulative_gap(ctx: dict, method: Method = CORRECT) -> list[dict]:
    """Closed form: at each obligation's cut-off, O(t) - B - I(t), inflows at or before t (inflow first on a tie)."""
    ev = events(ctx, method)
    cal = calendar(ctx, method)
    start, end = d(ctx["window"][0]), d(ctx["window"][1])
    ins = [(dt(x["date"], x["time"]), x["amount"]) for x in ev["inflows"] if start <= x["date"] <= end and cal.is_bd(x["date"])]
    outs = sorted((dt(x["date"], x["cutoff"]), x["amount"], x["id"]) for x in ev["obligations"] if start <= x["date"] <= end and cal.is_bd(x["date"]))
    b = dec(opening_cash(ctx))
    rows = []
    for t, _, oid in outs:
        o_t = sum((a for tt, a, _ in outs if tt <= t), ZERO)
        i_t = sum((a for tt, a in ins if tt <= t), ZERO)
        rows.append({"id": oid, "at": t, "O": o_t, "I": i_t, "gap": o_t - b - i_t})
    return rows


def bridge(ctx: dict, method: Method = CORRECT) -> dict:
    """Bridge required = the largest O(t) - B - I(t) over cut-offs (nil if none positive), cross-checked against the
    ledger: with a facility of exactly that size no cut-off is missed, and with one penny less one is."""
    rows = cumulative_gap(ctx, method)
    req = max([ZERO] + [r["gap"] for r in rows])
    led = run_ledger(ctx, method, facility=0)
    if q2(req) != q2(max_unpaid(led)):
        raise InvariantError(f"closed-form bridge {req} differs from simulated peak unpaid {max_unpaid(led)}")
    ok = run_ledger(ctx, method, facility=req)
    if ok["misses"]:
        raise InvariantError("a facility equal to the bridge still misses a cut-off")
    if req > 0 and not run_ledger(ctx, method, facility=req - D("0.01"))["misses"]:
        raise InvariantError("the bridge is not minimal")
    at = max(rows, key=lambda r: r["gap"]) if rows else None
    return {"required": req, "at": at["at"] if at and req > 0 else None, "id": at["id"] if at and req > 0 else None,
            "min_opening_cash": dec(opening_cash(ctx)) + req, "gaps": rows}


def max_unpaid(led: dict) -> D:
    """Peak total unpaid across the ledger (sum of overdue after each event)."""
    peak, owed = ZERO, {}
    for e in led["log"]:
        if e["note"].startswith("short"):
            owed[e["id"]] = owed.get(e["id"], ZERO) + dec(e["note"].split()[1].replace(",", ""))
        elif e["note"] == "overdue paid":
            owed[e["id"]] = owed.get(e["id"], ZERO) + dec(e["amount"])
        peak = max(peak, sum(owed.values(), ZERO))
    return peak


# ------------------------------------------------------------------ the best-achievable ladder
def ladder(ctx: dict, method: Method = CORRECT) -> dict:
    """If every usable source were instructed at 09:30 on the first day of the window, how much cash could be in the
    account by each obligation's cut-off, against the cumulative obligations by then? Sources valued at the worst
    shock on the path (prudent). Under bug (b) the gated fund and the LDI fund's NAV are counted as same-day cash."""
    cal = calendar(ctx, method)
    start = d(ctx["window"][0])
    srcs = [("T1", opening_cash(ctx), start, "00:00")]
    if ctx["_mode"] == "PRICED":
        worst = max((dec(s["cum_bp"]) for s in ctx["stress_path"]), default=ZERO)
        v = valuation(ctx, worst)
        for src in ("MMF", "GILT", "CREDIT", "EQUITY"):
            day, tm = value_point(ctx, {"source": src, "decided": start.isoformat(), "time": "09:30"}, method)
            srcs.append((src, v["tradeable"][src], day, tm))
        if method.buffer == "INCLUDES_GATED_ENCUMBERED":
            srcs.append(("PROPERTY", v["property"], start, "00:00"))
            srcs.append(("LDI_GILTS", v["ldi_pv"], start, "00:00"))
    else:
        for t in ctx["trades"]:
            day, tm = value_point(ctx, t, method)
            srcs.append((t["source"], dec(t["proceeds"]), day, tm))
    ev = events(ctx, method)
    outs = sorted((dt(x["date"], x["cutoff"]), x["amount"], x["id"]) for x in ev["obligations"])
    rows = []
    for t, _, oid in outs:
        avail = sum((a for _, a, dd, tm in srcs if dt(dd, tm) <= t), ZERO)
        req = sum((a for tt, a, _ in outs if tt <= t), ZERO)
        rows.append({"id": oid, "at": t, "available": avail, "required": req, "gap": avail - req})
    best = max([ZERO] + [-r["gap"] for r in rows])
    return {"sources": [{"source": s, "value": a, "date": dd, "time": tm} for s, a, dd, tm in srcs], "rows": rows,
            "best_case_bridge": best, "buffer": sum((a for _, a, _, _ in srcs), ZERO)}


# ------------------------------------------------------------------ variants and counterfactuals
def variant(ctx: dict, **ov) -> dict:
    """A copy of the fixture with declared overrides: sponsor_date/time, call_cutoff, settlement {source: days},
    terms_days, ldi_policy {field: value}, mmf_suspended, facility, trade_time {id: HH:MM}, extra_t1 (pre-positioned cash)."""
    c = copy.deepcopy(ctx)
    if "sponsor_date" in ov:
        c["sponsor"]["actual_date"] = ov["sponsor_date"]
    if "sponsor_time" in ov:
        c["sponsor"]["actual_time"] = ov["sponsor_time"]
    if "call_cutoff" in ov:
        if c["_mode"] == "PRICED":
            c["holdings"]["LDI"]["policy"]["cutoff"] = ov["call_cutoff"]
        else:
            for x in c["calls"]:
                x["cutoff"] = ov["call_cutoff"]
    for k, v in (ov.get("settlement") or {}).items():
        c["conventions"]["settlement"][k] = v
    if "terms_days" in ov:
        c["holdings"]["LDI"]["policy"]["terms_days"] = ov["terms_days"]
    for k, v in (ov.get("ldi_policy") or {}).items():
        c["holdings"]["LDI"]["policy"][k] = v
    if ov.get("mmf_suspended"):
        c["trades"] = [t for t in c["trades"] if t["source"] != "MMF"]
        c["holdings"]["MMF"]["amount"] = "0.00"
    if "facility" in ov:
        c["facility"] = dict(c.get("facility", {}), limit=str(ov["facility"]))
    for tid, tm in (ov.get("trade_time") or {}).items():
        for t in c["trades"]:
            if t["id"] == tid:
                t["time"] = tm
    if "extra_t1" in ov:
        c["holdings"]["T1"] = c["holdings"]["T1"] + [{"id": "PREPOSITIONED", "label": "pre-positioned collateral cash", "amount": str(ov["extra_t1"])}]
    return c


def outcome(ctx: dict, method: Method = CORRECT) -> dict:
    led = run_ledger(ctx, method)
    br = bridge(ctx, method)
    return {"status": led["status"], "misses": [(m["id"], q2(m["shortfall"])) for m in led["misses"]],
            "total_shortfall": q2(led["total_shortfall"]), "bridge": q2(br["required"]), "closing": q2(led["closing"]),
            "drawn": q2(led["drawn"]), "head": led["head"][:16]}


def counterfactuals(ctx: dict) -> dict:
    br = bridge(ctx)["required"]
    cases = {
        "AS_EXECUTED": ctx,
        "MMF_BEFORE_DEALING_CUTOFF": variant(ctx, trade_time={"T-02": "09:30"}),
        "SPONSOR_ON_PROMISE": variant(ctx, sponsor_date=ctx["sponsor"]["promised_date"], sponsor_time=ctx["sponsor"]["promised_time"]),
        "FACILITY_EQUAL_TO_BRIDGE": variant(ctx, facility=q2(br)),
        "PREPOSITIONED_CASH": variant(ctx, extra_t1=q2(br)),
        "CALL_TERMS_T_PLUS_2": variant(ctx, terms_days=2),
    }
    return {k: outcome(v) for k, v in cases.items()}


def twists(ctx: dict) -> dict:
    """Examiner twists used by the expert case conference."""
    cases = {
        "Z1_GILT_T_PLUS_2": variant(ctx, settlement={"GILT": 2}),
        "Z2_CUTOFF_0945": variant(ctx, call_cutoff="09:45"),
        "Z3_MMF_SUSPENDED": variant(ctx, mmf_suspended=True),
    }
    return {k: outcome(v) for k, v in cases.items()}


# ------------------------------------------------------------------ acceptance gate
def _method_of(c: dict) -> Method:
    return replace(CORRECT, **{k: v for k, v in c.get("method", {}).items() if k in Method.__dataclass_fields__})


def recompute(ctx: dict, c: dict) -> dict:
    """What the candidate's own method produces for the figures it claims."""
    m = _method_of(c)
    out = {}
    claim = c.get("claim", {})
    if "first_call_shortfall" in claim or "total_shortfall" in claim or "status" in claim:
        led = run_ledger(ctx, m)
        out["first_call_shortfall"] = q2(next((x["shortfall"] for x in led["misses"] if x["kind"] == "CALL"), ZERO))
        out["total_shortfall"] = q2(led["total_shortfall"])
        out["status"] = led["status"]
    if "bridge" in claim:
        if c.get("bridge_rule") == "END_OF_WINDOW_NET":
            ev = events(ctx, m)
            net = sum((x["amount"] for x in ev["inflows"]), ZERO) + opening_cash(ctx) - sum((x["amount"] for x in ev["obligations"]), ZERO)
            out["bridge"] = q2(max(ZERO, -net))
        else:
            out["bridge"] = q2(bridge(ctx, m)["required"])
    if "buffer" in claim:
        out["buffer"] = q2(ladder(ctx, m)["buffer"])
    if "ratio" in claim:
        fs = funded_status(ctx)
        a_pt, l_pt = c.get("assets_point", "last"), c.get("liabilities_point", "last")
        basis = c.get("basis") or "TECHNICAL_PROVISIONS"
        rows = [r for r in fs["rows"] if r["basis"] == basis]
        pick = lambda p: rows[-1] if p == "last" else rows[0]  # noqa: E731
        with localcontext(CTX):
            out["ratio"] = q4(pick(a_pt)["assets"] / pick(l_pt)["liabilities"] * HUNDRED)
    return out


def gate(ctx: dict, c: dict) -> dict:
    codes = []
    if c.get("plan_kind") == "DC" and "ratio" in c.get("claim", {}):
        codes.append("INAPPLICABLE_DC_PLAN")
    m = _method_of(c)
    for (f, v), code in METHOD_CODES.items():
        if getattr(m, f) == v:
            codes.append(code)
    if m.buffer == "INCLUDES_GATED_ENCUMBERED":
        codes += ["GATED_IN_BUFFER", "ENCUMBERED_IN_BUFFER"]
    claim = c.get("claim", {})
    if "ratio" in claim and not c.get("basis"):
        codes.append("BASIS_UNLABELLED")
    if "ratio" in claim and c.get("assets_point", "last") != c.get("liabilities_point", "last"):
        codes.append("MEASUREMENT_DATE_MISMATCH")
    if c.get("conclusion") == "NO_LIQUIDITY_ACTION_NEEDED":
        codes.append("FUNDING_AS_LIQUIDITY")
    if "INAPPLICABLE_DC_PLAN" not in codes:
        rc = recompute(ctx, c)
        for k, v in claim.items():
            got = rc.get(k)
            if got is None:
                continue
            same = (str(got) == str(v)) if k == "status" else (dec(got) == dec(v))
            if not same:
                codes.append("ARITHMETIC_MISMATCH")
                break
        if "bridge" in claim:
            true_b = q2(bridge(ctx)["required"])
            if dec(claim["bridge"]) < true_b and "BRIDGE_UNDERSIZED" not in codes:
                codes.append("BRIDGE_UNDERSIZED")
    seen = []
    for x in codes:
        if x not in seen:
            seen.append(x)
    return {"id": c["id"], "verdict": "ACCEPTED" if not seen else "REFUSED", "codes": seen}


def naive_check(ctx: dict, c: dict) -> bool:
    """Headline tie-out: accept if each claimed figure equals the recomputation under the candidate's own method."""
    if c.get("plan_kind") == "DC":
        return True
    rc = recompute(ctx, c)
    for k, v in c.get("claim", {}).items():
        got = rc.get(k)
        if got is None:
            continue
        if (str(got) != str(v)) if k == "status" else (dec(got) != dec(v)):
            return False
    return True


def acceptance_challenge(ctx: dict) -> dict:
    rows = []
    for c in ctx.get("candidates", []):
        g = gate(ctx, c)
        n = naive_check(ctx, c)
        exp = c.get("expected")
        rows.append({"id": c["id"], "verdict": g["verdict"], "codes": g["codes"], "naive": "ACCEPTED" if n else "REFUSED",
                     "as_expected": exp is None or (g["verdict"] == exp["verdict"] and g["codes"] == exp["codes"])})
    acc = [r["id"] for r in rows if r["verdict"] == "ACCEPTED"]
    fa = [r["id"] for r in rows if r["naive"] == "ACCEPTED" and r["verdict"] == "REFUSED"]
    fr = [r["id"] for r in rows if r["naive"] == "REFUSED" and r["verdict"] == "ACCEPTED"]
    codes = sorted({x for r in rows for x in r["codes"]})
    return {"rows": rows, "accepted": acc, "refused": [r["id"] for r in rows if r["verdict"] == "REFUSED"], "naive_false_accepts": fa,
            "naive_false_rejects": fr, "codes_raised": codes, "all_as_expected": all(r["as_expected"] for r in rows)}


# ------------------------------------------------------------------ planted bugs
def bug_effects(ctx: dict) -> dict:
    out = {}
    true = outcome(ctx)
    for b in BUGS:
        m = method_for((b,))
        o = outcome(ctx, m)
        out[b] = {"method": asdict(m), "status": o["status"], "misses": o["misses"], "bridge": o["bridge"],
                  "buffer": q2(ladder(ctx, m)["buffer"]), "total_shortfall": o["total_shortfall"],
                  "hidden_shortfall": q2(dec(true["total_shortfall"]) - dec(o["total_shortfall"])),
                  "buffer_overstatement": q2(ladder(ctx, m)["buffer"] - ladder(ctx)["buffer"])}
    return out


# ------------------------------------------------------------------ summary
def summary(ctx: dict | None = None, method: Method = CORRECT) -> dict:
    ctx = ctx or load()
    fs = funded_status(ctx)
    led = run_ledger(ctx, method)
    br = bridge(ctx, method)
    lad = ladder(ctx, method)
    out = {"fixture": ctx["fixture_id"], "plan": ctx["plan"]["name"], "mode": ctx["_mode"],
           "ratios": [(r["point"], r["basis"], pct(r["ratio"])) for r in fs["rows"]],
           "improved": fs["improved"], "change_pp": {k: str(q4(v)) for k, v in fs["change_pp"].items()},
           "calls": [(c["id"], money(c["amount"])) for c in calls(ctx)],
           "status": led["status"], "misses": [(m["id"], money(m["shortfall"])) for m in led["misses"]],
           "cures": [(c["id"], c["cured"].isoformat(sep=" "), str(q2(c["hours"]))) for c in led["cures"]],
           "bridge": money(br["required"]), "min_opening_cash": money(br["min_opening_cash"]), "closing": money(led["closing"]),
           "best_case_bridge": money(lad["best_case_bridge"]), "chain_head": led["head"][:16], "events": len(led["log"])}
    if ctx["_mode"] == "PRICED":
        out["hedge_ratio"] = str(q4(hedge_ratio(ctx)))
        out["capacity"] = capacity_check(ctx) or "OK"
    return out


def fingerprint(ctx: dict | None = None) -> str:
    return hashlib.sha256(canon(summary(ctx)).encode()).hexdigest()[:16]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fixture", default=None, help="fixture path (default: the second fixture ADV-2.0.0)")
    ap.add_argument("--teaching", action="store_true", help="run the Chapter 17 teaching fixture ADV-1.0.0")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    ctx = load_teaching() if a.teaching else load(a.fixture)
    s = summary(ctx)
    if a.json:
        print(json.dumps(s, indent=1, default=str))
        return 0
    print(f"{s['fixture']} {s['plan']} ({s['mode']})")
    for p, b, r in s["ratios"]:
        print(f"  funded {p:<11} {b:<21} {r}")
    print("  calls   ", s["calls"])
    print("  status  ", s["status"], s["misses"])
    print("  cures   ", s["cures"])
    print("  bridge  ", s["bridge"], "| min opening cash", s["min_opening_cash"], "| best-case bridge", s["best_case_bridge"])
    print("  closing ", s["closing"], "| chain head", s["chain_head"], "| events", s["events"])
    if ctx.get("candidates"):
        ac = acceptance_challenge(ctx)
        print("  acceptance", len(ac["accepted"]), "accepted,", len(ac["refused"]), "refused; naive false accepts", len(ac["naive_false_accepts"]))
    print("  fingerprint", fingerprint(ctx))
    return 0


if __name__ == "__main__":
    sys.exit(main())
