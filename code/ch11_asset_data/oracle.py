#!/usr/bin/env python3
"""Independent oracle for the Chapter 11 asset bridge (fixture CH11-1.0.0).

Never imports the lab or any earlier chapter's code; reads only fixture_ch11.json (and the CH10 fixture for the anchors).
Different arithmetic on purpose:
  - exact rational arithmetic (fractions.Fraction) for every total, bridge, return, FX translation and unit count;
  - the time-weighted return as a product of growth factors (V_end - flow_end) / V_start, written without the
    Modified Dietz formula (valid because every flow in the fixture falls on a valuation date — checked);
  - the money-weighted return by bisection on Decimal(60, ROUND_HALF_EVEN) using exp/ln, not Newton or **;
  - the ledger classification restated as a table of (code, counterparty kind) -> category, built independently;
  - the reconciliation bridge rebuilt from the manager side (trade date) rather than the custodian side.
"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal as D, Context, ROUND_HALF_EVEN, localcontext
from fractions import Fraction as Q
from pathlib import Path
import math

HERE = Path(__file__).resolve().parent
FX = json.loads((HERE / "fixture_ch11.json").read_text(encoding="utf-8"))
F10 = json.loads((HERE.parents[1] / FX["consumes"]["path"]).read_text(encoding="utf-8"))
A = FX["plan_a"]
C60 = Context(prec=60, rounding=ROUND_HALF_EVEN)


def q(s) -> Q:
    return Q(str(s))


def nd(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def to_dec(x: Q) -> D:
    with localcontext(C60):
        return D(x.numerator) / D(x.denominator)


def pence(x: Q) -> Q:
    # half-up to the penny, exact
    n = x * 100
    f = math.floor(n)
    return Q(f + (1 if n - f >= Q(1, 2) else 0), 100) if n >= 0 else -pence(-x)


# ------------------------------------------------------------------ classification table
SPONSOR, OWN, OTHER = "SPONSOR", "OWN", "OTHER"
EXT = {"ER", "EE", "BEN", "TO", "ADM"}


def kind(cp: str) -> str:
    if cp in A["sponsor_register"]:
        return SPONSOR
    if cp in A["own_accounts"]:
        return OWN
    return OTHER


def category(e: dict) -> str:
    code, k = e["code"], kind(e["counterparty"])
    if e["account"] == "MEMO":
        return "MEMO"
    table = {
        "CONTRIB_ER": "ER", "CONTRIB_ER_ACCRUED": "ER", "CONTRIB_DEFICIT": "ER", "CONTRIB_EE": "EE", "CONTRIB_EE_ACCRUED": "EE",
        "PENSION": "BEN", "LUMPSUM": "BEN", "TRANSFER_OUT": "TO", "ADMIN_EXP": "ADM", "ADMIN_EXP_ACCRUED": "ADM",
        "INTERNAL_TFR": "INT", "MGMT_FEE": "INV", "MGMT_FEE_ACCRUED": "INV", "CAPITAL_CALL": "INV", "DISTRIBUTION": "INV",
        "INCOME_SUMMARY": "INC", "DIVIDEND": "INC", "COUPON": "INC"}
    if code in ("SUNDRY_CREDIT", "CAPITAL_ADDITION", "SUBSCRIPTION"):
        return {SPONSOR: "ER", OWN: "INT", OTHER: "BLOCK_UNCLASSIFIED"}[k]
    c = table.get(code, "BLOCK_UNCLASSIFIED")
    if c in ("ER", "EE") and k == OWN:
        return "INT"
    if c == "INC" and k == SPONSOR:
        return "BLOCK_CONTRIBUTION_IN_RETURN"
    return c


def flows_of(ledger: list) -> tuple:
    s, e = A["period_start"], A["period_end"]
    out, internal, by_cat = {}, {}, {}
    for x in ledger:
        c = category(x)
        if c.startswith("BLOCK"):
            return None, c
        d_ = x["date"]
        if not (s < d_ <= e):
            r = x.get("relates_to")
            if c in EXT and r and s < r <= e:
                d_ = r
            else:
                continue
        if c == "INT":
            internal[d_] = internal.get(d_, Q(0)) + q(x["amount"]); continue
        if c in EXT:
            out[d_] = out.get(d_, Q(0)) + q(x["amount"])
            by_cat[c] = by_cat.get(c, Q(0)) + q(x["amount"])
    if any(v != 0 for v in internal.values()):
        return None, "BLOCK_INTERNAL_MISMATCH"
    vdates = {v["date"] for v in A["valuations"]}
    thr = q(A["policy"]["large_cash_flow_threshold"])
    vals = [(v["date"], q(v["value"])) for v in A["valuations"]]
    for d_, a_ in out.items():
        if d_ not in vdates:
            v0 = [v for dd, v in vals if dd < d_][-1]
            if abs(a_) >= thr * v0:
                return None, "BLOCK_MISSING_VALUATION"
    return (out, by_cat), "OK"


# ------------------------------------------------------------------ returns
def twr_exact(vals: list, flows: dict, fees: dict | None = None, gross: bool = False) -> Q:
    g = Q(1)
    for k in range(1, len(vals)):
        (s0, v0), (s1, v1) = vals[k - 1], vals[k]
        assert all(not (s0 < d_ < s1) for d_ in flows), "oracle assumes every flow is on a valuation date"
        add = (fees or {}).get(s1, Q(0)) if gross else Q(0)
        g *= (v1 - flows.get(s1, Q(0)) + add) / v0
    return g - 1


def dietz_exact(v0: Q, v1: Q, flows: dict, s: str, e: str) -> Q:
    T = nd(s, e)
    return (v1 - v0 - sum(flows.values(), Q(0))) / (v0 + sum((Q(T - nd(s, d_), T) * a_ for d_, a_ in flows.items()), Q(0)))


def mwr_bisect(v0: Q, v1: Q, flows: dict, s: str, e: str) -> D:
    T = nd(s, e)
    with localcontext(C60):
        V0, V1 = to_dec(v0), to_dec(v1)
        items = [(D(T - nd(s, d_)) / D(365), to_dec(a_)) for d_, a_ in flows.items()]
        eT = D(T) / D(365)

        def grow(r, t):
            return (t * (1 + r).ln()).exp() if t != 0 else D(1)

        def f(r):
            return V0 * grow(r, eT) + sum((a_ * grow(r, t) for t, a_ in items), D(0)) - V1
        lo, hi = D("-0.5"), D("1")
        for _ in range(230):
            mid = (lo + hi) / 2
            if f(mid) > 0:
                hi = mid
            else:
                lo = mid
        return (lo + hi) / 2


def pack(vals, flows):
    s, e = vals[0][0], vals[-1][0]
    v0, v1 = vals[0][1], vals[-1][1]
    return {"twr": twr_exact(vals, flows), "dietz": dietz_exact(v0, v1, flows, s, e), "mwr": mwr_bisect(v0, v1, flows, s, e),
            "naive": (v1 - v0) / v0, "gain": v1 - v0 - sum(flows.values(), Q(0))}


def series(block):
    vals = [(v["date"], q(v["value"])) for v in block["valuations"]]
    fl = {}
    for f in block["flows"]:
        fl[f["date"]] = fl.get(f["date"], Q(0)) + q(f["amount"])
    return vals, fl


def scenario(ledger, steps):
    import copy
    out = copy.deepcopy(ledger)
    for st in steps:
        if "remove" in st:
            out = [e for e in out if e["id"] not in st["remove"]]
        if "remove_codes" in st:
            out = [e for e in out if e["code"] not in st["remove_codes"]]
        if "add" in st:
            out.append(dict(st["add"]))
        if "recode" in st:
            for e in out:
                if e["code"] == st["recode"]["from"]:
                    e["code"] = st["recode"]["to"]
    return out


# ------------------------------------------------------------------ expected values
def expected() -> dict:
    h = A["closing_holdings"]
    vals = [(v["date"], q(v["value"])) for v in A["valuations"]]
    (fl, cats), st = flows_of(A["ledger"])
    assert st == "OK"
    fees = {f["date"]: q(f["amount"]) for f in A["segregated_fees"]}
    v0, v1 = vals[0][1], vals[-1][1]
    net = sum(fl.values(), Q(0))
    gain = v1 - v0 - net
    income, sf = q(A["fund_account"]["investment_income"]), q(A["fund_account"]["segregated_fees"])
    tw = twr_exact(vals, fl); twg = twr_exact(vals, fl, fees, gross=True)
    T = nd(vals[0][0], vals[-1][0])
    cap = v0 + sum((Q(T - nd(vals[0][0], d_), T) * a_ for d_, a_ in fl.items()), Q(0))
    md = dietz_exact(v0, v1, fl, vals[0][0], vals[-1][0])
    out = {"v0": v0, "v1": v1, "net_flows": net, "gain": gain, "cmv": gain - income + sf, "contributions": cats["ER"] + cats["EE"],
           "employer": cats["ER"], "member": cats["EE"], "twr_net": tw, "twr_gross": twg, "dietz": md,
           "mwr": mwr_bisect(v0, v1, fl, vals[0][0], vals[-1][0]), "naive": (v1 - v0) / v0, "dietz_capital": cap,
           "timing_effect": gain - tw * cap}
    # reconciliation rebuilt from the manager side (trade date), then compared with the custodian side
    mr, cr = q(h["fx"]["manager_rate"]), q(h["fx"]["custodian_rate"])
    ms = {l["id"]: l for m in h["manager_statements"].values() for l in m["lines"]}
    cs = {l["id"]: l for l in h["custodian_statement"]}
    usd = q(ms["M-EQ-US"]["value"])
    eq_trade = q(ms["M-EQ-UK"]["value"]) + pence(usd / cr)              # manager trade-date UK; US at the custodian rate
    gilts_bid_trade = q(cs["C-GILT"]["value"]) - sum(q(t["consideration"]) for t in h["pending_trades"] if t["side"] == "SELL")
    credit_clean = q(ms["M-CRED"]["value"]) - sum(q(x["value"]) for x in h["accruals"] if x["kind"] == "ACCRUED_INTEREST")
    pm = h["private_markets"]
    last = [n for n in pm["nav_statements"] if not n.get("late")][-1]
    rolled = q(last["nav"]) + sum((q(c["amount"]) if c["kind"] == "CAPITAL_CALL" else -q(c["amount"])) for c in pm["cash_since_last_nav"])
    brokers = sum((q(t["consideration"]) if t["side"] == "SELL" else -q(t["consideration"])) for t in h["pending_trades"])
    accr = sum(q(x["value"]) for x in h["accruals"])
    outside = sum(q(o["value"]) for o in h["outside_custodian"])
    net_assets = eq_trade + gilts_bid_trade + q(ms["M-LDI"]["value"]) + credit_clean + rolled + q(cs["C-CASH"]["value"]) + brokers + accr + outside
    cust_total = sum((pence(q(l["value"]) / cr) if l["currency"] == "USD" else q(l["value"])) for l in h["custodian_statement"])
    out.update({"net_assets": net_assets, "custodian_total": cust_total, "rolled_pm": rolled, "pm_adjustment": rolled - q(last["nav"]),
                "level3": rolled, "level1": eq_trade + gilts_bid_trade, "level2": q(ms["M-LDI"]["value"]) + credit_clean,
                "fx_break": pence(usd / mr) - pence(usd / cr),
                "price_basis_break": q(ms["M-GILT"]["value"]) - gilts_bid_trade})
    # planted bugs
    bug_b = (q(ms["M-EQ-UK"]["value"]) + pence(usd / mr) + q(cs["C-GILT"]["value"]) + q(ms["M-CRED"]["value"]) + accr
             + q(ms["M-LDI"]["value"]) + rolled + q(cs["C-CASH"]["value"]) + outside)
    final = q([n for n in pm["nav_statements"] if n.get("late")][0]["nav"])
    out.update({"bug_a_delta": out["naive"] - tw, "bug_b_total": bug_b, "bug_b_delta": bug_b - net_assets,
                "bug_c_total": net_assets - (rolled - q(last["nav"])), "bug_c_delta": -(rolled - q(last["nav"])),
                "late_delta": final - rolled})
    rv = vals[:-1] + [(vals[-1][0], vals[-1][1] + final - rolled)]
    out["twr_revised"] = twr_exact(rv, fl)
    # acceptance challenge: identical return in every re-presentation; probes blocked
    res = []
    for sc in A["acceptance_scenarios"]:
        r, stt = flows_of(scenario(A["ledger"], sc["replace"]))
        res.append(stt == "OK" and v1 - v0 - sum(r[0].values(), Q(0)) == gain and twr_exact(vals, r[0]) == tw)
    out["acceptance_passed"] = sum(res)
    probes = {}
    for pr in A["blocked_probes"]:
        led = [e for e in A["ledger"] if e["id"] not in pr.get("remove", [])] + [dict(pr["add"])]
        probes[pr["id"]] = flows_of(led)[1]
    out["probes"] = probes
    # institutions
    out["mldb"] = pack(*series(FX["mldb"]))
    au = FX["aurelia"]; rates = {k: q(v) for k, v in au["fx"]["rates"].items()}
    out["auk"] = pack(*series(au["AUK"]))
    ev, ef = series(au["ACE"])
    out["ace_eur"] = pack(ev, ef)
    out["ace_gbp"] = pack([(d_, v / rates[d_]) for d_, v in ev], {d_: a_ / rates[d_] for d_, a_ in ef.items()})
    out["group_assets"] = q(au["AUK"]["valuations"][-1]["value"]) + ev[-1][1] / rates[ev[-1][0]]
    # Northbridge: units by exact floor to 1/10000
    nb = FX["northbridge"]
    pr_ = {f: {d_: q(p) for d_, p in v["prices"].items()} for f, v in nb["funds"].items()}
    transit = {(t["member"], t["replaces_dealing"]) for t in nb["in_transit"]}
    pots = {}
    for m in nb["members"]:
        units = {f: q(u) for f, u in m["opening_units"].items()}
        for d_ in nb["contribution_dates"]:
            amts = [] if (m["id"], d_) in transit else [q(m["contrib"])]
            amts += [q(x["amount"]) for x in m.get("extra", []) if x["date"] == d_]
            for amt in amts:
                for f, w in m["alloc"].items():
                    units[f] = units.get(f, Q(0)) + Q(math.floor(amt * q(w) / pr_[f][d_] * 10000), 10000)
        pots[m["id"]] = pence(sum((u * pr_[f]["2026-03-31"] for f, u in units.items()), Q(0)))
    out["nb_pots"] = pots
    out["nb_fund_returns"] = {f: pr_[f]["2026-03-31"] / pr_[f]["2025-03-31"] - 1 for f in pr_}
    return out


if __name__ == "__main__":
    ex = expected()
    for k in ("v0", "net_flows", "gain", "net_assets", "custodian_total", "twr_net", "twr_gross", "dietz", "naive", "bug_b_delta", "late_delta"):
        print(k, float(ex[k]))
    print("mwr", ex["mwr"], "acceptance", ex["acceptance_passed"], ex["probes"])
