#!/usr/bin/env python3
"""Chapter 11 lab: the asset bridge and performance pack (fixture CH11-1.0.0, consuming CH10-1.0.0 asset anchors).

Work product: Asset bridge. Acceptance challenge: exclude sponsor contributions from investment return.

The module
  - classifies every ledger line (trustee bank, custodian, manager, accrual, memo) into external flows, internal
    transfers and investment items, refusing what it cannot classify;
  - builds the scheme-year asset bridge (opening, contributions, benefits, transfers, expenses, income, change in
    market value, fees, closing) with zero residual, and the per-class investment reconciliation table;
  - reconciles the custodian statement to the trustees' net assets (trade date, accrued income, Level 3 roll-forward,
    assets and liabilities outside custody) and the custodian to each manager (timing, FX source, price basis, NAV);
  - measures performance: true time-weighted return linked at every external flow, Modified Dietz, money-weighted
    return (IRR), gross and net of segregated fees, monthly-Dietz approximation and the cash-flow timing effect;
  - flags freshness (FRESH / LAGGED / STALE) and the late-NAV impact;
  - carries three planted bugs, the acceptance challenge, and the MLDB, Aurelia and Northbridge cases.

Every holding, price, rate, flow and return is SYNTHETIC. Decimal arithmetic, 50 significant digits, ROUND_HALF_UP.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal as D, Context, ROUND_HALF_UP, ROUND_DOWN, localcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CTXD = Context(prec=50, rounding=ROUND_HALF_UP)
PENNY = D("0.01")
FIXTURE_ID = "CH11-1.0.0"

EXTERNAL = ("EMPLOYER_CONTRIBUTION", "MEMBER_CONTRIBUTION", "BENEFIT", "TRANSFER_OUT", "ADMIN_EXPENSE")
CONTRIBUTIONS = ("EMPLOYER_CONTRIBUTION", "MEMBER_CONTRIBUTION")


# ------------------------------------------------------------------ errors
class AssetDataError(Exception):
    """Base class for refusals raised by the asset bridge."""

class UnclassifiedCashFlowError(AssetDataError): pass
class ContributionInReturnError(AssetDataError): pass
class MissingValuationAtFlowError(AssetDataError): pass
class InternalTransferMismatchError(AssetDataError): pass
class CurrencyMismatchError(AssetDataError): pass
class InapplicableMeasureError(AssetDataError): pass
class StaleValuationUndisclosedError(AssetDataError): pass
class BridgeResidualError(AssetDataError): pass


# ------------------------------------------------------------------ helpers
def dec(x) -> D:
    with localcontext(CTXD):
        return D(str(x)) if not isinstance(x, D) else +x

def money(x: D) -> str:
    return f"{x.quantize(PENNY, ROUND_HALF_UP):,.2f}"

def pct(x: D, dp: int = 4) -> str:
    return f"{(x * 100).quantize(D(1).scaleb(-dp), ROUND_HALF_UP)}%"

def r2(x: D) -> D:
    return x.quantize(PENNY, ROUND_HALF_UP)

def dt(s: str) -> date:
    return date.fromisoformat(s)

def days(a: str, b: str) -> int:
    return (dt(b) - dt(a)).days


@dataclass
class Ctx:
    fx: dict
    a: dict
    path: Path


def load(path: Path | None = None) -> Ctx:
    p = path or HERE / "fixture_ch11.json"
    fx = json.loads(p.read_text(encoding="utf-8"))
    if fx["fixture_id"] != FIXTURE_ID:
        raise AssetDataError(f"expected {FIXTURE_ID}, got {fx['fixture_id']}")
    f10 = json.loads((ROOT / fx["consumes"]["path"]).read_text(encoding="utf-8"))
    for k in ("PLAN_A", "MLDB"):
        if dec(f10["assets"][k]["value"]) != dec(fx["consumes"]["assets"][k]):
            raise AssetDataError(f"CH10 asset anchor for {k} has changed")
    return Ctx(fx=fx, a=fx["plan_a"], path=p)


# ------------------------------------------------------------------ classification
CODE_MAP = {
    "CONTRIB_ER": "EMPLOYER_CONTRIBUTION", "CONTRIB_ER_ACCRUED": "EMPLOYER_CONTRIBUTION",
    "CONTRIB_DEFICIT": "EMPLOYER_CONTRIBUTION",
    "CONTRIB_EE": "MEMBER_CONTRIBUTION", "CONTRIB_EE_ACCRUED": "MEMBER_CONTRIBUTION",
    "PENSION": "BENEFIT", "LUMPSUM": "BENEFIT", "TRANSFER_OUT": "TRANSFER_OUT",
    "ADMIN_EXP": "ADMIN_EXPENSE", "ADMIN_EXP_ACCRUED": "ADMIN_EXPENSE",
    "INTERNAL_TFR": "INTERNAL",
    "MGMT_FEE": "INVESTMENT_FEE", "MGMT_FEE_ACCRUED": "INVESTMENT_FEE",
    "CAPITAL_CALL": "INVESTMENT_TRADE", "DISTRIBUTION": "INVESTMENT_TRADE", "PURCHASE": "INVESTMENT_TRADE", "SALE": "INVESTMENT_TRADE",
    "INCOME_SUMMARY": "INVESTMENT_INCOME", "DIVIDEND": "INVESTMENT_INCOME", "COUPON": "INVESTMENT_INCOME",
}
AMBIGUOUS = ("SUNDRY_CREDIT", "CAPITAL_ADDITION", "SUBSCRIPTION")


def classify(e: dict, sponsors, own_accounts) -> str:
    """Category of one ledger line. Refuses rather than guesses."""
    code, cp = e["code"], e["counterparty"]
    if e["account"] == "MEMO" or code == "SPONSOR_PAID_EXPENSE":
        return "MEMO"
    if code in CODE_MAP:
        cat = CODE_MAP[code]
        if cat in CONTRIBUTIONS and cp in own_accounts:
            return "INTERNAL"            # money moving between the scheme's own accounts is not a contribution
        if cat == "INVESTMENT_INCOME" and cp in sponsors:
            raise ContributionInReturnError(f"{e['id']}: sponsor money coded as investment income ({code})")
        return cat
    if code in AMBIGUOUS:
        if cp in sponsors:
            return "EMPLOYER_CONTRIBUTION"
        if cp in own_accounts:
            return "INTERNAL"
        raise UnclassifiedCashFlowError(f"{e['id']}: {code} from {cp} cannot be classified; hold for confirmation")
    raise UnclassifiedCashFlowError(f"{e['id']}: unknown code {code}")


def classify_naive(e: dict) -> str:
    """Planted-bug classifier used in the acceptance challenge: code only, cash basis, no counterparty test."""
    code = e["code"]
    if e["account"] == "MEMO":
        return "EMPLOYER_CONTRIBUTION" if e["counterparty"].startswith("MERCIA") else "MEMO"
    if code in ("SUNDRY_CREDIT", "CAPITAL_ADDITION"):
        return "INVESTMENT_INCOME"
    if code == "SUBSCRIPTION":
        return "INVESTMENT_TRADE"
    return CODE_MAP.get(code, "INVESTMENT_INCOME")


def apply_scenario(ledger: list, steps: list) -> list:
    out = copy.deepcopy(ledger)
    for st in steps:
        if "remove" in st:
            out = [e for e in out if e["id"] not in st["remove"]]
        if "remove_codes" in st:
            out = [e for e in out if e["code"] not in st["remove_codes"]]
        if "add" in st:
            out.append(copy.deepcopy(st["add"]))
        if "recode" in st:
            r = st["recode"]
            for e in out:
                if e["code"] == r["from"]:
                    e["code"] = r["to"]; e["narrative"] += r.get("narrative_suffix", "")
    return out


@dataclass
class Flows:
    by_date: dict            # date -> net external amount
    by_category: dict        # category -> amount
    detail: list             # (date, category, amount, id)
    internal_by_date: dict
    excluded: list           # ids of memo lines and out-of-period cash without accrual link


def external_flows(ctx: Ctx, ledger: list | None = None, naive: bool = False) -> Flows:
    a = ctx.a
    led = a["ledger"] if ledger is None else ledger
    start, end = a["period_start"], a["period_end"]
    by_date, by_cat, detail, internal, excluded = {}, {}, [], {}, []
    for e in led:
        amt = dec(e["amount"])
        when = e["date"]
        if naive:
            cat = classify_naive(e)
            if not (start < when <= end):
                excluded.append(e["id"]); continue
        else:
            cat = classify(e, a["sponsor_register"], a["own_accounts"])
            if not (start < when <= end):
                rel = e.get("relates_to")
                if rel and start < rel <= end and cat in EXTERNAL:
                    when = rel                       # accrual basis: the amount belongs to the period it relates to
                else:
                    excluded.append(e["id"]); continue
        if cat == "INTERNAL":
            internal[when] = internal.get(when, D(0)) + amt
            continue
        if cat == "MEMO":
            excluded.append(e["id"]); continue
        if cat in EXTERNAL:
            by_date[when] = by_date.get(when, D(0)) + amt
            by_cat[cat] = by_cat.get(cat, D(0)) + amt
            detail.append((when, cat, amt, e["id"]))
    if not naive:
        for d_, s_ in internal.items():
            if s_ != 0:
                raise InternalTransferMismatchError(f"internal transfers on {d_} net to {s_}, not zero")
    return Flows(by_date, by_cat, sorted(detail), internal, excluded)


# ------------------------------------------------------------------ performance
def valuations(ctx: Ctx) -> list:
    return [(v["date"], dec(v["value"])) for v in ctx.a["valuations"]]


def fees_by_date(ctx: Ctx) -> dict:
    return {f["date"]: dec(f["amount"]) for f in ctx.a["segregated_fees"]}


@dataclass
class SubPeriod:
    start: str
    end: str
    v0: D
    v1: D
    flow: D
    fee: D
    ret: D


def twr(vals: list, flows: dict, fees: dict | None = None, gross: bool = False,
        threshold: D | None = D("0.05")) -> tuple:
    """True time-weighted return linked at valuation dates (Modified Dietz inside a sub-period for small flows only).

    Flow timing END_OF_DAY: a flow dated on a valuation date has weight zero in the sub-period that ends there.
    A flow at or above threshold x opening value that falls strictly inside a sub-period is refused."""
    fees = fees or {}
    vdates = [d_ for d_, _ in vals]
    subs, link = [], D(1)
    for k in range(1, len(vals)):
        (s0, v0), (s1, v1) = vals[k - 1], vals[k]
        T = days(s0, s1)
        inside = {d_: a_ for d_, a_ in flows.items() if s0 < d_ <= s1}
        num_flow, w_flow = D(0), D(0)
        for d_, a_ in inside.items():
            if d_ != s1 and threshold is not None and abs(a_) >= threshold * v0:
                raise MissingValuationAtFlowError(f"flow {a_} on {d_} is large ({abs(a_) / v0:.2%} of {v0}) and has no valuation")
            num_flow += a_
            w_flow += dec(T - days(s0, d_)) / T * a_
        fee = fees.get(s1, D(0)) if s1 in vdates else D(0)
        num = v1 - v0 - num_flow + (fee if gross else D(0))
        r = num / (v0 + w_flow)
        subs.append(SubPeriod(s0, s1, v0, v1, num_flow, fee, r))
        link *= (1 + r)
    return link - 1, subs


def modified_dietz(v0: D, v1: D, flows: dict, start: str, end: str) -> D:
    T = days(start, end)
    cf = sum(flows.values(), D(0))
    w = sum((dec(T - days(start, d_)) / T * a_ for d_, a_ in flows.items()), D(0))
    return (v1 - v0 - cf) / (v0 + w)


def irr(v0: D, v1: D, flows: dict, start: str, end: str) -> D:
    """Money-weighted return: the effective annual rate r with v0(1+r)^(T/365) + sum cf(1+r)^((T-t)/365) = v1.
    Newton's method from the Modified Dietz estimate; bisection fallback."""
    T = days(start, end)
    items = [(dec(T - days(start, d_)) / 365, a_) for d_, a_ in flows.items()]
    e0 = dec(T) / 365

    def f(r):
        g = 1 + r
        return v0 * g ** e0 + sum((a_ * g ** t for t, a_ in items), D(0)) - v1

    def fp(r):
        g = 1 + r
        return v0 * e0 * g ** (e0 - 1) + sum((a_ * t * g ** (t - 1) for t, a_ in items if t != 0), D(0))

    r = modified_dietz(v0, v1, flows, start, end)
    for _ in range(100):
        step = f(r) / fp(r)
        r -= step
        if abs(step) < D("1e-40"):
            return r
    lo, hi = D("-0.99"), D("10")
    for _ in range(400):
        mid = (lo + hi) / 2
        if f(mid) > 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def naive_return(v0: D, v1: D) -> D:
    """PLANTED BUG (a): simple arithmetic return that treats every pound of net cash flow as investment return."""
    return (v1 - v0) / v0


def monthly_dietz_linked(vals: list, flows: dict) -> D:
    """Approximation: Modified Dietz in each calendar month, linked; ignores the extra valuation on 15 December."""
    month_vals = [(d_, v) for d_, v in vals if d_ != "2025-12-15"]
    link = D(1)
    for k in range(1, len(month_vals)):
        (s0, v0), (s1, v1) = month_vals[k - 1], month_vals[k]
        inside = {d_: a_ for d_, a_ in flows.items() if s0 < d_ <= s1}
        link *= 1 + modified_dietz(v0, v1, inside, s0, s1)
    return link - 1


@dataclass
class Performance:
    v0: D
    v1: D
    net_flows: D
    gain: D
    twr_net: D
    twr_gross: D
    dietz: D
    mwr: D
    naive: D
    monthly_dietz: D
    dietz_capital: D
    timing_effect: D
    fee_drag: D
    subperiods: list


def performance(ctx: Ctx, ledger: list | None = None, vals: list | None = None) -> Performance:
    a = ctx.a
    vals = vals or valuations(ctx)
    fl = external_flows(ctx, ledger)
    fees = fees_by_date(ctx)
    thr = dec(a["policy"]["large_cash_flow_threshold"])
    t_net, subs = twr(vals, fl.by_date, fees, gross=False, threshold=thr)
    t_gross, _ = twr(vals, fl.by_date, fees, gross=True, threshold=thr)
    v0, v1 = vals[0][1], vals[-1][1]
    s, e = vals[0][0], vals[-1][0]
    md = modified_dietz(v0, v1, fl.by_date, s, e)
    T = days(s, e)
    cap = v0 + sum((dec(T - days(s, d_)) / T * a_ for d_, a_ in fl.by_date.items()), D(0))
    net = sum(fl.by_date.values(), D(0))
    gain = v1 - v0 - net
    return Performance(v0, v1, net, gain, t_net, t_gross, md, irr(v0, v1, fl.by_date, s, e), naive_return(v0, v1),
                       monthly_dietz_linked(vals, fl.by_date), cap, gain - t_net * cap, t_gross - t_net, subs)


# ------------------------------------------------------------------ asset bridge
def asset_bridge(ctx: Ctx, ledger: list | None = None) -> dict:
    a = ctx.a
    fl = external_flows(ctx, ledger)
    vals = valuations(ctx)
    v0, v1 = vals[0][1], vals[-1][1]
    income = dec(a["fund_account"]["investment_income"])
    fees = dec(a["fund_account"]["segregated_fees"])
    det = fl.detail
    def tot(pred):
        return sum((amt for _, cat, amt, i in det if pred(cat, i)), D(0))
    led = {e["id"]: e for e in (a["ledger"] if ledger is None else ledger)}
    def code(i):
        return led[i]["code"] if i in led else ""
    rows = [
        ("Opening net assets (1 April 2025)", v0),
        ("Employer contributions — regular", tot(lambda c, i: c == "EMPLOYER_CONTRIBUTION" and code(i) != "CONTRIB_DEFICIT")),
        ("Employer contributions — deficit", tot(lambda c, i: c == "EMPLOYER_CONTRIBUTION" and code(i) == "CONTRIB_DEFICIT")),
        ("Member contributions", tot(lambda c, i: c == "MEMBER_CONTRIBUTION")),
        ("Pensions paid", tot(lambda c, i: c == "BENEFIT" and code(i) == "PENSION")),
        ("Lump sums paid", tot(lambda c, i: c == "BENEFIT" and code(i) == "LUMPSUM")),
        ("Transfers out", tot(lambda c, i: c == "TRANSFER_OUT")),
        ("Administration expenses", tot(lambda c, i: c == "ADMIN_EXPENSE")),
    ]
    dealings = sum((r[1] for r in rows[1:]), D(0))
    net_return = v1 - v0 - dealings
    cmv = net_return - income + fees
    rows += [("Net additions from dealings with members", dealings),
             ("Investment income", income), ("Change in market value", cmv),
             ("Segregated investment management fees", -fees),
             ("Net return on investments", net_return),
             ("Closing net assets (31 March 2026)", v1)]
    residual = v0 + dealings + income + cmv - fees - v1
    if residual != 0:
        raise BridgeResidualError(f"asset bridge residual {residual}")
    contributions = sum((fl.by_category.get(c, D(0)) for c in CONTRIBUTIONS), D(0))
    return {"rows": rows, "dealings": dealings, "contributions": contributions, "net_return": net_return,
            "cmv": cmv, "income": income, "fees": fees, "residual": residual, "v0": v0, "v1": v1}


def assert_return_excludes_contributions(bridge: dict, flows: Flows) -> bool:
    """Acceptance gate: the investment return equals the movement less every external flow, and every
    contribution sits in dealings with members, never in income or market value."""
    if bridge["net_return"] != bridge["v1"] - bridge["v0"] - sum(flows.by_date.values(), D(0)):
        raise ContributionInReturnError("net return does not equal the movement less external flows")
    if bridge["contributions"] != sum((flows.by_category.get(c, D(0)) for c in CONTRIBUTIONS), D(0)):
        raise ContributionInReturnError("contributions in the bridge differ from classified contributions")
    return True


def investment_reconciliation(ctx: Ctx) -> dict:
    a = ctx.a
    rows, tot = [], {"opening": D(0), "purchases": D(0), "sales": D(0), "cmv": D(0), "closing": D(0)}
    for r in a["investment_reconciliation"]:
        o, p, s, c = (dec(r[k]) for k in ("opening", "purchases", "sales", "closing"))
        cmv = c - o - p + s
        rows.append({"class": r["class"], "opening": o, "purchases": p, "sales": s, "cmv": cmv, "closing": c})
        for k, v in zip(("opening", "purchases", "sales", "cmv", "closing"), (o, p, s, cmv, c)):
            tot[k] += v
    b = asset_bridge(ctx)
    return {"rows": rows, "total": tot, "ties_to_fund_account": tot["cmv"] == b["cmv"],
            "cash_other_open": dec(a["cash_other"]["opening"]), "cash_other_close": dec(a["cash_other"]["closing"])}


# ------------------------------------------------------------------ custodian reconciliation
def _ch(ctx):
    return ctx.a["closing_holdings"]


def custodian_gbp(line: dict, rate: D) -> D:
    v = dec(line["value"])
    return r2(v / rate) if line["currency"] == "USD" else v


def custodian_total(ctx: Ctx) -> D:
    h = _ch(ctx); rate = dec(h["fx"]["custodian_rate"])
    return sum((custodian_gbp(l, rate) for l in h["custodian_statement"]), D(0))


def pm_rolled(ctx: Ctx) -> dict:
    pm = _ch(ctx)["private_markets"]
    last = [n for n in pm["nav_statements"] if not n.get("late")][-1]
    adj = sum((dec(c["amount"]) if c["kind"] == "CAPITAL_CALL" else -dec(c["amount"]) for c in pm["cash_since_last_nav"]), D(0))
    return {"nav": dec(last["nav"]), "nav_date": last["nav_date"], "adjustment": adj, "rolled": dec(last["nav"]) + adj}


def reconcile_to_net_assets(ctx: Ctx) -> dict:
    """Custodian statement (settlement date, clean, last NAV) -> trustees' net assets (trade date, accrued, rolled)."""
    h = _ch(ctx)
    steps = []
    cust = custodian_total(ctx)
    for t in h["pending_trades"]:
        c = dec(t["consideration"])
        if t["side"] == "BUY":
            steps.append((f"Trade date: {t['label']} — security added", c))
            steps.append(("Trade date: amount due to broker", -c))
        else:
            steps.append((f"Trade date: {t['label']} — security removed", -c))
            steps.append(("Trade date: amount due from broker", c))
    acc = sum((dec(x["value"]) for x in h["accruals"]), D(0))
    steps.append(("Accrued income (coupon accrual and dividends receivable)", acc))
    pm = pm_rolled(ctx)
    steps.append(("Level 3 roll-forward (capital calls less distributions since the last NAV)", pm["adjustment"]))
    for o in h["outside_custodian"]:
        steps.append((o["label"], dec(o["value"])))
    total = cust + sum((s for _, s in steps), D(0))
    return {"custodian_total": cust, "steps": steps, "net_assets": total,
            "ties_to_anchor": total == dec(ctx.fx["consumes"]["assets"]["PLAN_A"])}


def category_breakdown(ctx: Ctx) -> dict:
    """Reconciled net assets by category and by fair-value level (trade date)."""
    h = _ch(ctx); rate = dec(h["fx"]["custodian_rate"])
    cs = {l["id"]: custodian_gbp(l, rate) for l in h["custodian_statement"]}
    buy = sum((dec(t["consideration"]) for t in h["pending_trades"] if t["side"] == "BUY"), D(0))
    sell = sum((dec(t["consideration"]) for t in h["pending_trades"] if t["side"] == "SELL"), D(0))
    acc = {x["id"]: dec(x["value"]) for x in h["accruals"]}
    oc = {o["id"]: dec(o["value"]) for o in h["outside_custodian"]}
    pm = pm_rolled(ctx)
    cat = {
        "Liquid equities (Level 1)": cs["C-EQ-UK"] + cs["C-EQ-US"] + buy,
        "Gilts (Level 1)": cs["C-GILT"] - sell,
        "LDI pooled fund (Level 2)": cs["C-LDI"],
        "Investment-grade credit, clean (Level 2)": cs["C-CRED"],
        "Private markets, rolled-forward NAV (Level 3)": pm["rolled"],
        "Cash and accrued income": cs["C-CASH"] + oc["O-BANK"] + acc["AC-CRED"] + acc["AC-DIV"],
        "Pending settlements (due from less due to brokers)": sell - buy,
        "Contributions receivable less current liabilities": oc["O-CONTRIB-REC"] + oc["O-ACCR-EXP"],
    }
    levels = {1: cat["Liquid equities (Level 1)"] + cat["Gilts (Level 1)"],
              2: cat["LDI pooled fund (Level 2)"] + cat["Investment-grade credit, clean (Level 2)"],
              3: cat["Private markets, rolled-forward NAV (Level 3)"]}
    total = sum(cat.values(), D(0))
    return {"categories": cat, "levels": levels, "total": total, "level3_share": levels[3] / total}


def custodian_vs_manager(ctx: Ctx) -> list:
    h = _ch(ctx)
    cr, mr = dec(h["fx"]["custodian_rate"]), dec(h["fx"]["manager_rate"])
    cs = {l["id"]: l for l in h["custodian_statement"]}
    ms = h["manager_statements"]
    tol = dec(h["tolerance"]["absolute"])
    buy = sum((dec(t["consideration"]) for t in h["pending_trades"] if t["side"] == "BUY"), D(0))
    sell = sum((dec(t["consideration"]) for t in h["pending_trades"] if t["side"] == "SELL"), D(0))
    acc = {x["id"]: dec(x["value"]) for x in h["accruals"]}
    out = []
    # equity mandate
    c_eq = custodian_gbp(cs["C-EQ-UK"], cr) + custodian_gbp(cs["C-EQ-US"], cr)
    m_eq = dec(ms["EQ"]["lines"][0]["value"]) + r2(dec(ms["EQ"]["lines"][1]["value"]) / mr)
    fx_diff = r2(dec(ms["EQ"]["lines"][1]["value"]) / mr) - custodian_gbp(cs["C-EQ-US"], cr)
    out.append(("EQ", c_eq, m_eq, [("TIMING: purchase traded 30 March, settles 1 April", buy), ("FX_SOURCE: manager noon rate vs custodian 4pm rate", fx_diff)]))
    # bond mandate (custodian accrual included so the dirty manager price compares like with like)
    c_fi = dec(cs["C-GILT"]["value"]) + dec(cs["C-CRED"]["value"]) + acc["AC-CRED"]
    m_fi = dec(ms["FI"]["lines"][0]["value"]) + dec(ms["FI"]["lines"][1]["value"])
    bid_gilts = dec(cs["C-GILT"]["value"]) - sell
    out.append(("FI", c_fi, m_fi, [("TIMING: gilt sale traded 31 March, settles 1 April", -sell),
                                   ("PRICE_BASIS: manager mid vs custodian bid on gilts", dec(ms["FI"]["lines"][0]["value"]) - bid_gilts),
                                   ("ACCRUED_PRESENTATION: manager dirty vs custodian clean plus accrual", D(0))]))
    out.append(("LDI", dec(cs["C-LDI"]["value"]), dec(ms["LDI"]["lines"][0]["value"]), []))
    out.append(("PM", dec(cs["C-PM"]["value"]), dec(ms["PM"]["lines"][0]["value"]), []))
    res = []
    for mandate, c, m, items in out:
        diff = m - c
        explained = sum((v for _, v in items), D(0))
        resid = diff - explained
        res.append({"mandate": mandate, "custodian": c, "manager": m, "difference": diff, "explained": items,
                    "residual": resid, "status": "OK" if abs(resid) <= tol else "BREAK"})
    return res


# ------------------------------------------------------------------ freshness
def freshness(ctx: Ctx) -> dict:
    h = _ch(ctx); pol = h["freshness"]; vd = h["valuation_date"]
    rate = dec(h["fx"]["custodian_rate"])
    rows = []
    for l in h["custodian_statement"]:
        lag = days(l["price_date"], vd)
        st = "FRESH" if lag <= pol["fresh_max_days"] else ("LAGGED" if lag <= pol["lagged_max_days"] else "STALE")
        val = pm_rolled(ctx)["rolled"] if l["id"] == "C-PM" else custodian_gbp(l, rate)
        rows.append({"id": l["id"], "price_date": l["price_date"], "lag_days": lag, "status": st, "value": val})
    stale = sum((r["value"] for r in rows if r["status"] == "STALE"), D(0))
    total = dec(ctx.fx["consumes"]["assets"]["PLAN_A"])
    return {"rows": rows, "stale_value": stale, "stale_share": stale / total, "disclosure_required": stale > 0,
            "received": {n["nav_date"]: n["received"] for n in h["private_markets"]["nav_statements"]}}


def publish_total(ctx: Ctx, flags: dict) -> D:
    """Refuses to publish a total that contains a STALE value without its flag and smoothing disclosure."""
    f = freshness(ctx)
    if f["disclosure_required"] and not (flags.get("stale_flag") and flags.get("smoothing_disclosure")):
        raise StaleValuationUndisclosedError(f"{pct(f['stale_share'], 2)} of net assets is valued at a NAV {f['rows'][5]['lag_days']} days old")
    return reconcile_to_net_assets(ctx)["net_assets"]


def late_nav_impact(ctx: Ctx) -> dict:
    pm = _ch(ctx)["private_markets"]
    final = dec([n for n in pm["nav_statements"] if n.get("late")][0]["nav"])
    rolled = pm_rolled(ctx)["rolled"]
    delta = final - rolled
    vals = valuations(ctx)
    revised = vals[:-1] + [(vals[-1][0], vals[-1][1] + delta)]
    p0, p1 = performance(ctx), performance(ctx, vals=revised)
    q0 = [s for s in p0.subperiods if s.start >= "2025-12-31"]
    q1 = [s for s in p1.subperiods if s.start >= "2025-12-31"]
    def link(ss):
        g = D(1)
        for s_ in ss:
            g *= 1 + s_.ret
        return g - 1
    return {"final_nav": final, "rolled": rolled, "delta": delta, "delta_share": delta / vals[-1][1],
            "revised_assets": vals[-1][1] + delta, "twr_reported": p0.twr_net, "twr_revised": p1.twr_net,
            "q1_reported": link(q0), "q1_revised": link(q1), "mwr_revised": p1.mwr}


# ------------------------------------------------------------------ planted bugs
def bug_b_mixed_total(ctx: Ctx) -> dict:
    """PLANTED BUG (b): manager equities (trade date, manager FX) + custodian gilts (settlement date) + manager dirty
    credit + custodian accrual, with both broker balances omitted."""
    h = _ch(ctx); ms = h["manager_statements"]; mr = dec(h["fx"]["manager_rate"])
    cs = {l["id"]: dec(l["value"]) for l in h["custodian_statement"]}
    acc = {x["id"]: dec(x["value"]) for x in h["accruals"]}
    oc = {o["id"]: dec(o["value"]) for o in h["outside_custodian"]}
    eq = dec(ms["EQ"]["lines"][0]["value"]) + r2(dec(ms["EQ"]["lines"][1]["value"]) / mr)
    total = (eq + cs["C-GILT"] + dec(ms["FI"]["lines"][1]["value"]) + acc["AC-CRED"] + cs["C-LDI"] + pm_rolled(ctx)["rolled"]
             + cs["C-CASH"] + oc["O-BANK"] + acc["AC-DIV"] + oc["O-CONTRIB-REC"] + oc["O-ACCR-EXP"])
    correct = reconcile_to_net_assets(ctx)["net_assets"]
    buy = sum((dec(t["consideration"]) for t in h["pending_trades"] if t["side"] == "BUY"), D(0))
    fxd = r2(dec(ms["EQ"]["lines"][1]["value"]) / mr) - r2(dec(h["custodian_statement"][1]["value"]) / dec(h["fx"]["custodian_rate"]))
    return {"total": total, "correct": correct, "delta": total - correct,
            "components": {"purchase without payable": buy, "accrued interest counted twice": acc["AC-CRED"], "manager FX rate": fxd,
                           "gilt sale without receivable (offsets)": D(0)}}


def bug_c_stale_unflagged(ctx: Ctx) -> dict:
    """PLANTED BUG (c): Q4 NAV reported at the Q1 date, not rolled forward, with no staleness flag or disclosure."""
    pm = pm_rolled(ctx)
    correct = reconcile_to_net_assets(ctx)["net_assets"]
    total = correct - pm["adjustment"]
    final = late_nav_impact(ctx)["final_nav"]
    return {"total": total, "correct": correct, "delta": total - correct, "flag": None, "disclosure": None,
            "vs_final": pm["nav"] - final, "rolled_vs_final": pm["rolled"] - final}


def ratio_effects(ctx: Ctx) -> dict:
    lr = ctx.a["liability_reference"]
    tp, acc = dec(lr["TECHNICAL_PROVISIONS"]), dec(lr["ACCOUNTING_IAS19"])
    c = reconcile_to_net_assets(ctx)["net_assets"]
    b, s = bug_b_mixed_total(ctx)["total"], bug_c_stale_unflagged(ctx)["total"]
    return {"tp": tp, "acc": acc, "correct_tp": c / tp, "bug_b_tp": b / tp, "bug_c_tp": s / tp,
            "correct_acc": c / acc, "bug_b_acc": b / acc, "bug_c_acc": s / acc}


# ------------------------------------------------------------------ acceptance challenge
def acceptance_challenge(ctx: Ctx) -> dict:
    a = ctx.a
    base = performance(ctx)
    base_b = asset_bridge(ctx)
    rows = []
    for sc in a["acceptance_scenarios"]:
        led = apply_scenario(a["ledger"], sc["replace"])
        fl = external_flows(ctx, led)
        p = performance(ctx, led)
        b = asset_bridge(ctx, led)
        assert_return_excludes_contributions(b, fl)
        nfl = external_flows(ctx, led, naive=True)
        thr = dec(a["policy"]["large_cash_flow_threshold"])
        n_ret = base.v1 - base.v0 - sum(nfl.by_date.values(), D(0))
        n_twr, _ = twr(valuations(ctx), nfl.by_date, fees_by_date(ctx), threshold=None)
        rows.append({"id": sc["id"], "label": sc["label"], "return": b["net_return"], "twr": p.twr_net, "mwr": p.mwr,
                     "contributions": b["contributions"], "passed": b["net_return"] == base_b["net_return"] and p.twr_net == base.twr_net,
                     "naive_return": n_ret, "contamination": n_ret - base_b["net_return"], "naive_twr": n_twr,
                     "naive_twr_error": n_twr - base.twr_net})
    blocked = []
    for pr in a["blocked_probes"]:
        led = [e for e in a["ledger"] if e["id"] not in pr.get("remove", [])] + [copy.deepcopy(pr["add"])]
        try:
            performance(ctx, led)
            blocked.append({"id": pr["id"], "blocked": False, "error": None, "expected": pr["expect"]})
        except AssetDataError as ex:
            blocked.append({"id": pr["id"], "blocked": True, "error": type(ex).__name__, "expected": pr["expect"], "message": str(ex)})
    return {"rows": rows, "passed": sum(r["passed"] for r in rows), "n": len(rows),
            "naive_failures": sum(r["contamination"] != 0 for r in rows),
            "blocked": blocked, "blocked_ok": sum(b["blocked"] and b["error"] == b["expected"] for b in blocked)}


# ------------------------------------------------------------------ institutions
def _series(block: dict) -> tuple:
    vals = [(v["date"], dec(v["value"])) for v in block["valuations"]]
    flows = {}
    for f in block["flows"]:
        flows[f["date"]] = flows.get(f["date"], D(0)) + dec(f["amount"])
    return vals, flows


def simple_pack(vals: list, flows: dict) -> dict:
    t, subs = twr(vals, flows, threshold=None)
    s, e = vals[0][0], vals[-1][0]
    v0, v1 = vals[0][1], vals[-1][1]
    net = sum(flows.values(), D(0))
    return {"v0": v0, "v1": v1, "net_flows": net, "gain": v1 - v0 - net, "twr": t,
            "dietz": modified_dietz(v0, v1, flows, s, e), "mwr": irr(v0, v1, flows, s, e), "naive": naive_return(v0, v1),
            "subs": [(x.start, x.end, x.ret) for x in subs]}


def mldb(ctx: Ctx) -> dict:
    b = ctx.fx["mldb"]
    vals, flows = _series(b)
    out = simple_pack(vals, flows)
    out["contributions"] = sum((dec(f["amount"]) for f in b["flows"] if f["category"] == "SPONSOR_CONTRIBUTION"), D(0))
    out["benefits"] = sum((dec(f["amount"]) for f in b["flows"] if f["category"] == "BENEFIT"), D(0))
    out["ties_to_anchor"] = vals[-1][1] == dec(ctx.fx["consumes"]["assets"]["MLDB"])
    return out


@dataclass
class FxDeclaration:
    rate: D
    source: str
    as_at: str


def aurelia(ctx: Ctx) -> dict:
    au = ctx.fx["aurelia"]
    rates = {k: dec(v) for k, v in au["fx"]["rates"].items()}
    auk = simple_pack(*_series(au["AUK"]))
    ace_vals, ace_flows = _series(au["ACE"])
    ace = simple_pack(ace_vals, ace_flows)
    g_vals = [(d_, v / rates[d_]) for d_, v in ace_vals]
    g_flows = {d_: a_ / rates[d_] for d_, a_ in ace_flows.items()}
    ace_gbp = simple_pack(g_vals, g_flows)
    cur = (1 + ace_gbp["twr"]) / (1 + ace["twr"]) - 1
    # trap: translating every value and flow at the closing rate hides the currency effect
    close = rates[ace_vals[-1][0]]
    wrong = simple_pack([(d_, v / close) for d_, v in ace_vals], {d_: a_ / close for d_, a_ in ace_flows.items()})
    return {"AUK": auk, "ACE_EUR": ace, "ACE_GBP": ace_gbp, "currency_effect": cur,
            "closing_rate_trap_twr": wrong["twr"], "rates": rates,
            "ace_31dec": dict(ace_vals)["2025-12-31"], "ace_close_gbp": ace_vals[-1][1] / close}


def aurelia_group_assets(ctx: Ctx, decl: FxDeclaration | None = None) -> D:
    au = ctx.fx["aurelia"]
    if decl is None:
        raise CurrencyMismatchError("group asset total refused: GBP and EUR without a declared rate, source and date")
    auk = dec(au["AUK"]["valuations"][-1]["value"]); ace = dec(au["ACE"]["valuations"][-1]["value"])
    if decl.as_at != au["AUK"]["valuations"][-1]["date"]:
        raise CurrencyMismatchError("declared rate is not at the valuation date")
    return auk + ace / decl.rate


def northbridge(ctx: Ctx) -> dict:
    nb = ctx.fx["northbridge"]
    funds = nb["funds"]
    dates = ["2025-03-31"] + nb["contribution_dates"]
    price = {f: {d_: dec(p) for d_, p in funds[f]["prices"].items()} for f in funds}
    transit = {(t["member"], t["replaces_dealing"]): t for t in nb["in_transit"]}
    q4 = D("0.0001")
    members, residue, transit_cash = [], D(0), D(0)
    for m in nb["members"]:
        units = {f: dec(u) for f, u in m["opening_units"].items()}
        vals, flows = [], {}
        for d_ in dates:
            if d_ != "2025-03-31":
                amts = [dec(m["contrib"])] + [dec(x["amount"]) for x in m.get("extra", []) if x["date"] == d_]
                for amt in amts:
                    if (m["id"], d_) in transit and amt == dec(m["contrib"]):
                        transit_cash += amt
                        continue
                    for f, w in m["alloc"].items():
                        part = amt * dec(w)
                        u = (part / price[f][d_]).quantize(q4, ROUND_DOWN)
                        units[f] = units.get(f, D(0)) + u
                        invested = u * price[f][d_]
                        residue += part - invested
                        flows[d_] = flows.get(d_, D(0)) + invested
            pot = sum((u * price[f][d_] for f, u in units.items()), D(0))
            vals.append((d_, pot))
        pk = simple_pack(vals, flows)
        members.append({"id": m["id"], "age": m["age"], "units": units, "pot": r2(vals[-1][1]),
                        "twr": pk["twr"], "mwr": pk["mwr"], "naive": pk["naive"], "flows": sum(flows.values(), D(0)),
                        "opening": r2(vals[0][1])})
    fund_ret = {f: price[f]["2026-03-31"] / price[f]["2025-03-31"] - 1 for f in funds}
    pots = sum((m["pot"] for m in members), D(0))
    return {"members": members, "fund_returns": fund_ret, "pots_total": pots, "in_transit": transit_cash,
            "rounding_residue": residue, "scheme_total": pots + transit_cash + r2(residue)}


def northbridge_funding_ratio(ctx: Ctx):
    raise InapplicableMeasureError("NO_PROMISE_DC: Northbridge has no defined benefit liability; there is no funding ratio and no surplus")


# ------------------------------------------------------------------ precision: every public calculation runs at 50 digits
def _prec50(fn):
    import functools

    @functools.wraps(fn)
    def wrapped(*args, **kwargs):
        with localcontext(CTXD):
            return fn(*args, **kwargs)
    return wrapped


for _name in ("twr", "modified_dietz", "irr", "naive_return", "monthly_dietz_linked", "performance", "asset_bridge",
              "investment_reconciliation", "custodian_total", "reconcile_to_net_assets", "category_breakdown",
              "custodian_vs_manager", "freshness", "publish_total", "late_nav_impact", "bug_b_mixed_total",
              "bug_c_stale_unflagged", "ratio_effects", "acceptance_challenge", "simple_pack", "mldb", "aurelia",
              "aurelia_group_assets", "northbridge", "external_flows", "pm_rolled"):
    globals()[_name] = _prec50(globals()[_name])


# ------------------------------------------------------------------ report
def report(ctx: Ctx | None = None) -> str:
    ctx = ctx or load()
    p = performance(ctx); b = asset_bridge(ctx); r = reconcile_to_net_assets(ctx)
    ac = acceptance_challenge(ctx)
    L_ = [f"Chapter 11 asset bridge — {FIXTURE_ID} (SYNTHETIC)"]
    for name, v in b["rows"]:
        L_.append(f"  {name:<46}{money(v):>16}")
    L_.append(f"  custodian {money(r['custodian_total'])} -> net assets {money(r['net_assets'])} (ties {r['ties_to_anchor']})")
    L_.append(f"  TWR net {pct(p.twr_net)} gross {pct(p.twr_gross)} | Dietz {pct(p.dietz)} | MWR {pct(p.mwr)} | naive {pct(p.naive)}")
    L_.append(f"  acceptance {ac['passed']}/{ac['n']} | naive failures {ac['naive_failures']} | probes blocked {ac['blocked_ok']}/{len(ac['blocked'])}")
    return "\n".join(L_)


if __name__ == "__main__":
    print(report())
