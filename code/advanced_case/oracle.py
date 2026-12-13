#!/usr/bin/env python3
"""Independent exact-arithmetic oracle for the advanced executable case (fixtures ADV-1.0.0 and ADV-2.0.0).

Nothing here is computed by the engine. The oracle reads the fixtures itself, prices with fractions.Fraction, keeps
its own business-day calendar and settlement rules, sizes the LDI calls from the leverage policy, and finds every
missed cut-off from the closed-form identity of a first-in first-out ledger:

    unpaid(t) = max(0, O(t) - B - I(t) - F)

where B is the opening cash, I(t) the inflows credited at or before t (an inflow is credited before an obligation at
the same time), O(t) the obligations whose cut-offs fall at or before t and F a committed facility. The engine is
imported only to compare its outputs with the oracle's. run(bugs=...) re-runs the comparison against an engine
with a planted bug switched on; each bug must fail at least one check.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, datetime, timedelta
from fractions import Fraction as Fr
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT / "code") not in sys.path:
    sys.path.insert(0, str(ROOT / "code"))

from advanced_case import cash_call as cc  # noqa: E402  (compared against, never used to compute)


def fx_load(name: str) -> dict:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def fr(s) -> Fr:
    return Fr(str(s))


def rnd(x: Fr, dp: int) -> str:
    """ROUND_HALF_UP of an exact fraction, as a plain string."""
    scale = 10 ** dp
    n = x * scale
    sign = -1 if n < 0 else 1
    n = abs(n)
    q, r = divmod(n.numerator, n.denominator)
    if 2 * r >= n.denominator:
        q += 1
    q *= sign
    s = f"{abs(q) // scale}.{abs(q) % scale:0{dp}d}" if dp else str(abs(q))
    return ("-" if q < 0 else "") + s


def r2(x) -> str:
    return rnd(fr(x) if not isinstance(x, Fr) else x, 2)


def r4(x) -> str:
    return rnd(fr(x) if not isinstance(x, Fr) else x, 4)


def day(s: str) -> date:
    return date.fromisoformat(s)


def stamp(dd: date, hhmm: str) -> datetime:
    h, m = hhmm.split(":")
    return datetime(dd.year, dd.month, dd.day, int(h), int(m))


# ------------------------------------------------------------------ calendar and settlement (own rules)
def business(dd: date, hol: set) -> bool:
    return dd.isoweekday() <= 5 and dd.isoformat() not in hol


def plus_bd(dd: date, n: int, hol: set) -> date:
    k = 0
    while k < n:
        dd = dd + timedelta(days=1)
        if business(dd, hol):
            k += 1
    return dd


def credited(F: dict, t: dict, hol: set) -> tuple[date, str]:
    src = t["source"]
    dd = day(t["decided"])
    if src == "MMF":
        m = F.get("holdings", {}).get("MMF", {"dealing_cutoff": "11:00", "value_time": "14:00"})
        return (dd if t["time"] <= m["dealing_cutoff"] else plus_bd(dd, 1, hol)), m["value_time"]
    c = F["conventions"]
    return plus_bd(plus_bd(dd, c["decision_lag"][src], hol), c["settlement"][src], hol), c["settlement_time"]


# ------------------------------------------------------------------ pricing
def disc(amount, y: Fr, t: int) -> Fr:
    return fr(amount) / (1 + y) ** t


def balance_sheet(F: dict, bp) -> dict:
    h = F["holdings"]
    y = fr(F["market"]["gilt_yield"]) + Fr(int(bp), 10000)
    cash = sum(fr(x["amount"]) for x in h["T1"])
    gilt = disc(h["GILT"]["face"], y, h["GILT"]["t"])
    credit = disc(h["CREDIT"]["face"], y + fr(h["CREDIT"]["spread"]), h["CREDIT"]["t"])
    pv = disc(h["LDI"]["face"], y, h["LDI"]["t"])
    nav = pv - fr(h["LDI"]["repo"])
    assets = cash + fr(h["MMF"]["amount"]) + gilt + credit + fr(h["EQUITY"]["value"]) + fr(h["PROPERTY"]["value"]) + nav
    L = {b["id"]: sum(disc(x["amount"], y + fr(b["spread"]), x["t"]) for x in F["liabilities"]) for b in F["bases"]}
    usable = {"MMF": fr(h["MMF"]["amount"]), "GILT": gilt * (1 - fr(h["GILT"]["haircut"])),
              "CREDIT": credit * (1 - fr(h["CREDIT"]["haircut"])), "EQUITY": fr(h["EQUITY"]["value"]) * (1 - fr(h["EQUITY"]["haircut"]))}
    return {"assets": assets, "L": L, "pv": pv, "nav": nav, "cash": cash, "usable": usable, "gilt": gilt, "credit": credit}


def ldi_calls(F: dict) -> list[tuple[str, Fr, str, Fr]]:
    pol = F["holdings"]["LDI"]["policy"]
    mx, tg = fr(pol["max_leverage"]), fr(pol["target_leverage"])
    paid, out = Fr(0), []
    for s in F["stress_path"]:
        b = balance_sheet(F, s["cum_bp"])
        nav = b["nav"] + paid
        if nav <= 0 or b["pv"] / nav > mx:
            call = fr(r2(b["pv"] / tg - nav))
            paid += call
            out.append((s["date"], call, pol["cutoff"], b["pv"] / (nav + call)))
    return out


# ------------------------------------------------------------------ cash identity
def flows(F: dict, priced: bool, hol: set, sponsor_on="actual") -> tuple[list, list]:
    ins = []
    for t in F["trades"]:
        dd, tm = credited(F, t, hol)
        ins.append((stamp(dd, tm), fr(t["proceeds"]), t["id"]))
    s = F.get("sponsor")
    if s:
        k = "promised" if sponsor_on == "promised" else "actual"
        ins.append((stamp(day(s[k + "_date"]), s[k + "_time"]), fr(s["amount"]), s["id"]))
    outs = []
    if priced:
        terms = int(F["holdings"]["LDI"]["policy"].get("terms_days", 0) or 0)
        for dstr, call, cut, _ in ldi_calls(F):
            outs.append((stamp(plus_bd(day(dstr), terms, hol), cut), call, "CALL-" + dstr))
    else:
        for c in F["calls"]:
            outs.append((stamp(day(c["date"]), c["cutoff"]), fr(c["amount"]), c["id"]))
    for o in F["obligations"]:
        outs.append((stamp(day(o["date"]), o["cutoff"]), fr(o["amount"]), o["id"]))
    lo, hi = day(F["window"][0]), day(F["window"][1])
    keep = lambda x: lo <= x[0].date() <= hi and business(x[0].date(), hol)  # noqa: E731
    return sorted(filter(keep, ins)), sorted(filter(keep, outs))


def identity(B: Fr, ins: list, outs: list, facility: Fr = Fr(0)) -> dict:
    def I(t):
        return sum((a for tt, a, _ in ins if tt <= t), Fr(0))

    misses, peak, O = [], Fr(0), Fr(0)
    for t, a, oid in outs:
        before = max(Fr(0), O - B - I(t) - facility)
        O += a
        after = max(Fr(0), O - B - I(t) - facility)
        peak = max(peak, O - B - I(t))
        if after > before:
            cure = next((tt for tt, _, _ in ins if tt > t and B + I(tt) + facility >= O), None)
            misses.append((oid, after - before, t, cure))
    closing = B + sum(a for _, a, _ in ins) - sum(a for _, a, _ in outs) + (min(facility, max(Fr(0), peak)) if facility else 0)
    return {"misses": misses, "bridge": max(Fr(0), peak), "total": sum((m[1] for m in misses), Fr(0)), "closing": closing}


# ------------------------------------------------------------------ checks
def run(bugs=()) -> dict:
    F = fx_load("fixture_adv_2.json")
    T = fx_load("fixture_adv_1_teaching.json")
    E = cc.load()
    ET = cc.load_teaching()
    m = cc.method_for(bugs)
    hol = set(F["calendar"]["holidays"])
    checks = []

    def chk(name, got, want):
        checks.append((name, got == want, got, want))

    # O01-O02 teaching case, tied to Chapter 17's fixture
    src = json.loads((ROOT / "code/ch17_liquidity_contributions/fixture_ch17.json").read_text(encoding="utf-8"))["advanced_case"]
    tie = (fr(src["assets"][0]), fr(src["liabilities"][0]), fr(src["assets"][1]), fr(src["liabilities"][1]), fr(src["cash"]), fr(src["call"]), fr(src["sale"]))
    mine = (fr(T["direct"]["before"]["assets"]), fr(T["direct"]["before"]["liabilities"]), fr(T["direct"]["after"]["assets"]),
            fr(T["direct"]["after"]["liabilities"]), fr(T["direct"]["cash"]), fr(T["calls"][0]["amount"]), fr(T["trades"][0]["proceeds"]))
    fsT = cc.funded_status(ET)
    chk("O01 teaching tie to CH17 and ratios 95.00% -> 97.87%", (mine, rnd(fr(fsT["rows"][0]["ratio"]), 2), rnd(fr(fsT["rows"][1]["ratio"]), 2)),
        (tie, rnd(tie[0] / tie[1] * 100, 2), rnd(tie[2] / tie[3] * 100, 2)))
    holT = set(T["calendar"]["holidays"])
    insT, outsT = flows(T, False, holT)
    idT = identity(fr(T["direct"]["cash"]), insT, outsT)
    ledT = cc.run_ledger(ET, m)
    chk("O02 teaching ledger: short 3 at 14:00, bridge 3, closing 1",
        ([(x["id"], r2(x["shortfall"])) for x in ledT["misses"]], r2(cc.bridge(ET, m)["required"]), r2(ledT["closing"])),
        ([(o, r2(s)) for o, s, _, _ in idT["misses"]], r2(idT["bridge"]), r2(idT["closing"])))

    # O03-O06 valuation and funded status
    b0 = balance_sheet(F, 0)
    v0 = cc.valuation(E, 0)
    chk("O03 base assets", r2(v0["assets"]), r2(b0["assets"]))
    chk("O04 base liabilities on both bases", {k: r2(v) for k, v in v0["liabilities"].items()}, {k: r2(v) for k, v in b0["L"].items()})
    fs = cc.funded_status(E)
    want = []
    for label, bp in [("base", 0)] + [(s["date"], s["cum_bp"]) for s in F["stress_path"]]:
        b = balance_sheet(F, bp)
        for bs in F["bases"]:
            want.append((label, bs["id"], r4(b["assets"] / b["L"][bs["id"]] * 100)))
    chk("O05 funded ratios at every path point on both bases", [(r["point"], r["basis"], r4(fr(r["ratio"]))) for r in fs["rows"]], want)
    b1 = balance_sheet(F, 1)
    h = ((b0["pv"] - b1["pv"]) + (b0["gilt"] - b1["gilt"]) + (b0["credit"] - b1["credit"])) / (b0["L"]["TECHNICAL_PROVISIONS"] - b1["L"]["TECHNICAL_PROVISIONS"])
    chk("O06 hedge ratio (PV01, technical provisions)", r4(fr(cc.hedge_ratio(E))), r4(h))

    # O07-O09 calls, value dates and capacity
    oc = ldi_calls(F)
    chk("O07 LDI calls along the path (leverage policy)", [(c["date"].isoformat(), r2(c["amount"])) for c in cc.calls(E)], [(dd, r2(a)) for dd, a, _, _ in oc])
    chk("O08 credited date and time of every trade",
        [(t["id"], cc.value_point(E, t, m)[0].isoformat(), cc.value_point(E, t, m)[1]) for t in E["trades"]],
        [(t["id"], credited(F, t, hol)[0].isoformat(), credited(F, t, hol)[1]) for t in F["trades"]])
    sold, ok = {}, True
    for t in F["trades"]:
        sold[t["source"]] = sold.get(t["source"], Fr(0)) + fr(t["proceeds"])
        bp = max([0] + [s["cum_bp"] for s in F["stress_path"] if s["date"] <= t["decided"]])
        ok = ok and sold[t["source"]] <= balance_sheet(F, bp)["usable"][t["source"]]
    chk("O09 trades within each source's capacity", cc.capacity_check(E) == [], ok)

    # O10-O15 the ledger by identity
    B = b0["cash"]
    ins, outs = flows(F, True, hol)
    idn = identity(B, ins, outs)
    led = cc.run_ledger(E, m)
    br = cc.bridge(E, m)
    chk("O10 missed cut-offs and shortfalls", [(x["id"], r2(x["shortfall"])) for x in led["misses"]], [(o, r2(s)) for o, s, _, _ in idn["misses"]])
    chk("O11 total shortfall", r2(led["total_shortfall"]), r2(idn["total"]))
    chk("O12 bridge and minimum opening cash", (r2(br["required"]), r2(br["min_opening_cash"])), (r2(idn["bridge"]), r2(B + idn["bridge"])))
    chk("O13 closing balance", r2(led["closing"]), r2(idn["closing"]))
    chk("O14 cure time of each miss (hours)", [(c["id"], c["cured"].isoformat(sep=" "), r2(c["hours"])) for c in led["cures"]],
        [(o, cu.isoformat(sep=" "), r2(Fr(int((cu - t).total_seconds()), 3600))) for o, _, t, cu in idn["misses"] if cu])
    worst = max(s["cum_bp"] for s in F["stress_path"])
    bw = balance_sheet(F, worst)
    start = F["window"][0]
    srcs = [(stamp(day(start), "00:00"), B)]
    for s in ("MMF", "GILT", "CREDIT", "EQUITY"):
        dd, tm = credited(F, {"source": s, "decided": start, "time": "09:30"}, hol)
        srcs.append((stamp(dd, tm), bw["usable"][s]))
    best = max([Fr(0)] + [sum(a for tt, a, _ in outs if tt <= t) - sum(a for ts, a in srcs if ts <= t) for t, _, _ in outs])
    lad = cc.ladder(E, m)
    chk("O15 best-achievable bridge (fastest usable sources at 09:30 on day one)", r2(lad["best_case_bridge"]), r2(best))
    chk("O16 usable buffer excludes the gated fund and the LDI fund's gilts", r2(lad["buffer"]), r2(sum(a for _, a in srcs)))

    # O17-O20 counterfactuals and twists
    cf = cc.counterfactuals(E)
    insP, outsP = flows(F, True, hol, sponsor_on="promised")
    chk("O17 sponsor paid on its promise", [(a, r2(b)) for a, b in cf["SPONSOR_ON_PROMISE"]["misses"]], [(o, r2(s)) for o, s, _, _ in identity(B, insP, outsP)["misses"]])
    F2 = json.loads(json.dumps(F))
    for t in F2["trades"]:
        if t["source"] == "MMF":
            t["time"] = "09:30"
    i2, o2 = flows(F2, True, hol)
    chk("O18 MMF instructed before its dealing cut-off still misses the first call",
        [(a, r2(b)) for a, b in cf["MMF_BEFORE_DEALING_CUTOFF"]["misses"]], [(o, r2(s)) for o, s, _, _ in identity(B, i2, o2)["misses"]])
    chk("O19 a facility equal to the bridge clears every cut-off", (cf["FACILITY_EQUAL_TO_BRIDGE"]["status"], r2(cf["FACILITY_EQUAL_TO_BRIDGE"]["drawn"])),
        ("MET" if not identity(B, ins, outs, fr(r2(idn["bridge"])))["misses"] else "MISSED_CUTOFF", r2(idn["bridge"])))
    tw = cc.twists(E)
    Z = {}
    F3 = json.loads(json.dumps(F)); F3["conventions"]["settlement"]["GILT"] = 2
    Z["Z1_GILT_T_PLUS_2"] = identity(B, *flows(F3, True, hol))
    F4 = json.loads(json.dumps(F)); F4["holdings"]["LDI"]["policy"]["cutoff"] = "09:45"
    Z["Z2_CUTOFF_0945"] = identity(B, *flows(F4, True, hol))
    F5 = json.loads(json.dumps(F)); F5["trades"] = [t for t in F5["trades"] if t["source"] != "MMF"]
    Z["Z3_MMF_SUSPENDED"] = identity(B, *flows(F5, True, hol))
    chk("O20 examiner twists Z1-Z3: misses and bridge", {k: ([(a, r2(b)) for a, b in v["misses"]], r2(v["bridge"])) for k, v in tw.items()},
        {k: ([(o, r2(s)) for o, s, _, _ in v["misses"]], r2(v["bridge"])) for k, v in Z.items()})

    # O21-O23 the case's claims and the evidence chain
    tg = fr(F["holdings"]["LDI"]["policy"]["target_leverage"])
    chk("O21 each call restores the target leverage (to within 1e-6)", all(abs(lev - tg) < Fr(1, 10 ** 6) for _, _, _, lev in oc) and len(oc) == len(cc.calls(E)), True)
    first = {bs["id"]: balance_sheet(F, 0)["assets"] / balance_sheet(F, 0)["L"][bs["id"]] for bs in F["bases"]}
    last = {bs["id"]: bw["assets"] / bw["L"][bs["id"]] for bs in F["bases"]}
    chk("O22 better funded on every basis and a cut-off missed", (all(fs["improved"].values()), led["status"]),
        (all(last[k] > first[k] for k in first), "MISSED_CUTOFF" if idn["misses"] else "MET"))
    prev, good = "0" * 64, True
    for e in led["log"]:
        body = {k: v for k, v in e.items() if k != "hash"}
        good = good and body["prev"] == prev and hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest() == e["hash"]
        prev = e["hash"]
    chk("O23 ledger evidence chain recomputes", (good, prev == led["head"]), (True, True))
    failed = [c[0] for c in checks if not c[1]]
    return {"total": len(checks), "passed": len(checks) - len(failed), "failed": failed, "checks": checks}


def bug_catch() -> dict:
    return {b: run(bugs=(b,))["failed"] for b in cc.BUGS}


def main() -> int:
    r = run()
    for name, ok, got, want in r["checks"]:
        print("PASS" if ok else "FAIL", name)
    print(f"oracle {r['passed']}/{r['total']}")
    for b, f in bug_catch().items():
        print("bug", b, len(f), f)
    return 0 if r["passed"] == r["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
