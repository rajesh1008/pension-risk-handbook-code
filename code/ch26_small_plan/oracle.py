#!/usr/bin/env python3
"""Independent oracle for Chapter 26 (small plan adaptation). Recomputes from the raw fixture, with exact fractions, its own
business-day calendar and its own suppression logic, the figures and decisions the engine reports, and runs the engine with
planted bugs (a), (b) and (c) to show each is caught. Python 3.13 standard library only."""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from fractions import Fraction as Fr
from math import isqrt
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ch26_small_plan import small_plan as sp  # noqa: E402


def F(x) -> Fr:
    return Fr(str(x))


def r2(x: Fr) -> str:
    n = (abs(x) * 100 + Fr(1, 2)).__floor__()
    return f"{'-' if x < 0 else ''}{n // 100}.{n % 100:02d}"


def r4(x: Fr) -> str:
    n = (abs(x) * 10000 + Fr(1, 2)).__floor__()
    return f"{'-' if x < 0 else ''}{n // 10000}.{n % 10000:04d}"


def fsqrt(x: Fr, places: int = 8) -> Fr:
    s = 10 ** places
    return Fr(isqrt((x * s * s).__floor__()), s)


def raw() -> dict:
    return json.loads(sp.FIXTURE.read_text(encoding="utf-8"))


class O:
    def __init__(self):
        self.x = raw()
        self.hol = set(self.x["holidays"])
        self.mk = {r["date"]: r for r in self.x["market"]}
        self.base = {b["id"]: b for b in self.x["liability_bases"]}

    def bday(self, d: date) -> bool:
        return d.weekday() < 5 and d.isoformat() not in self.hol

    def nbd(self, a: str, b: str) -> int:
        n, d = 0, date.fromisoformat(a)
        end = date.fromisoformat(b)
        while d < end:
            d += timedelta(days=1)
            n += self.bday(d)
        return n

    def m(self, t: str) -> dict:
        d = date.fromisoformat(t)
        while d.isoformat() not in self.mk:
            d -= timedelta(days=1)
        return self.mk[d.isoformat()]

    def members(self, bid: str) -> list[tuple]:
        out = []
        for r in self.x["members_r1"]:
            if r["insured"]:
                continue
            if bid == "R1":
                out.append((F(r["reserve_r1"]), F(r["release_on_death"]), F(r["q_r1"])))
            elif r["reserve_v0"] is not None:
                out.append((F(r["reserve_v0"]), F(r["release_on_death"]), F(r["q_v0"])))
        if bid == "V0":
            out += [(F(e["reserve_v0"]), F(e["release_on_death"]), F(e["q_v0"])) for e in self.x["exits_before_r1"]]
        return out

    def which_base(self, t):
        return max((b for b in self.x["liability_bases"] if b["received"] <= t), key=lambda b: b["effective"])["id"]

    def which_stmt(self, t):
        return max((s for s in self.x["statements"] if s["received"] <= t), key=lambda s: s["as_at"])

    def L(self, t: str, bid: str | None = None, events=True, skip=()):
        bid = bid or self.which_base(t)
        b = self.base[bid]
        L0 = sum(r for r, _, _ in self.members(bid))
        tt = Fr((date.fromisoformat(t) - date.fromisoformat(b["effective"])).days, 365)
        i = (F(b["gilt_at_effective"]) + F(b["discount_margin"])) / 100
        mk = self.m(t)
        dy = (F(mk["gilt_15y"]) - F(b["gilt_at_effective"])) / 100
        dpi = (F(mk["breakeven_15y"]) - F(b["breakeven_at_effective"])) / 100
        Li = L0 * (1 + i * tt) - F(b["outgo_uninsured_pa"]) * tt
        fac = 1 - F(b["duration_disclosed"]) * dy + F(b["inflation_duration_disclosed"]) * F(b["inflation_linked_share"]) * dpi
        sc = Li * fac / L0
        rel = Fr(0)
        if events:
            if bid == "V0":
                for e in self.x["exits_before_r1"]:
                    if b["effective"] < e["date"] and e["known"] <= t:
                        rel += F(e["reserve_v0"]) * (F(e["release_on_death"]) if e["event"] == "DEATH" else 1)
            for e in self.x["events"]:
                if b["effective"] < e["date"] and e["known"] <= t and e["event_id"] not in skip:
                    mm = next(r for r in self.x["members_r1"] if r["member"] == e["member"])
                    rel += F(mm["reserve_r1"] if bid == "R1" else mm["reserve_v0"])
        Lu = Li * fac - rel * sc
        var = {"dur": (Li * abs(dy) * F(b["duration_rounding"])) ** 2 / 3,
               "inf": (Li * F(b["inflation_linked_share"]) * abs(dpi) * F(b["inflation_duration_rounding"])) ** 2 / 3,
               "exp": tt * sum(q * (1 - q) * (f * r * sc) ** 2 for r, f, q in self.members(bid)),
               "meth": (F(self.x["policy"]["method_error_pa"]) * tt * Lu) ** 2}
        return {"Lu": Lu, "ins": F(b["tp_insured"]), "var": var, "tau": tt, "base": bid}

    def A(self, t: str, sid: str | None = None, from_receipt=False, skip=()):
        s = next(x for x in self.x["statements"] if x["statement_id"] == sid) if sid else self.which_stmt(t)
        mt, ms = self.m(t), self.mk[s["as_at"]]
        n = Fr(self.nbd(s["received"] if from_receipt else s["as_at"], t))
        funds = {f["fund"]: f for f in self.x["funds"]}
        tot, var = Fr(0), Fr(0)
        for k, h in s["holdings"].items():
            f = funds[k]
            v = F(h) * F(mt[f["proxy"]]) / F(ms[f["proxy"]]) if f["proxy"] else F(h)
            if k == "CASH":
                v += sum(F(c["amount"]) for c in self.x["cashflows"] if s["as_at"] < c["date"] <= t)
                v -= sum(F(e["cetv"]) for e in self.x["events"] if s["as_at"] < e["date"] <= t and e["known"] <= t and e["event_id"] not in skip)
            sig = F(f["tracking_error_pa"]) if f["proxy"] else F(f["volatility_pa"])
            var += (v * sig) ** 2 * n / 252
            tot += v
        return {"Au": tot, "var": var, "n": int(n), "stmt": s}

    def band(self, t, a_bug=False, b_bug=False, bid=None, sid=None):
        l = self.L(t, bid)
        a = self.A(t, sid, b_bug)
        A, L = a["Au"] + l["ins"], l["Lu"] + l["ins"]
        vL = l["var"]["dur"] + l["var"]["inf"] + (0 if a_bug else l["var"]["exp"] + l["var"]["meth"])
        r = A / L
        h = 2 * r * fsqrt(a["var"] / A ** 2 + vL / L ** 2) * 100
        return {"r": r * 100, "h": h, "A": A, "L": L, "lo": r * 100 - h, "hi": r * 100 + h}

    def cad(self, h: Fr) -> str:
        if h < Fr(5, 100):
            return "DAILY_POINT_2DP"
        if h < Fr(1, 2):
            return "DAILY_POINT_1DP"
        if h <= Fr(5, 2):
            return "DAILY_RANGE"
        if h <= 5:
            return "MONTHLY_RANGE"
        return "QUARTERLY_ONLY"


def checks(bugs=()) -> list[dict]:
    o, ctx = O(), sp.load()
    res = []

    def add(cid, name, ok, detail=""):
        res.append({"id": cid, "name": name, "ok": bool(ok), "detail": str(detail)})

    st = {}
    for r in o.x["members_r1"]:
        st[r["status"]] = st.get(r["status"], 0) + 1
    add("O01", "membership 4/58/71/9 = 142, 11 insured", st == {"ACTIVE": 4, "DEFERRED": 58, "PENSIONER": 71, "DEPENDANT": 9}
        and sum(r["insured"] for r in o.x["members_r1"]) == 11, st)
    tp = {b: sum(r for r, _, _ in o.members(b)) + F(o.base[b]["tp_insured"]) for b in ("V0", "R1")}
    add("O02", "technical provisions V0 and R1", all(r2(tp[b]) == r2(F(sp.tp_uninsured(ctx, b) + sp.tp_insured(ctx, b))) for b in tp), {b: r2(v) for b, v in tp.items()})
    ok = True
    for t in ("2026-07-31", "2026-09-14", "2026-10-15", "2026-10-30"):
        ok &= r2(o.L(t)["Lu"]) == str(sp.q2(sp.liabilities(ctx, t)["L_uninsured"]))
    add("O03", "liability roll-forward at four dates", ok)
    ok = True
    for t in ("2026-07-23", "2026-07-31", "2026-09-14", "2026-10-15", "2026-10-30"):
        a, e = o.A(t), sp.assets(ctx, t, bugs=bugs)
        ok &= r2(a["Au"]) == str(sp.q2(e["A_uninsured"])) and a["n"] == e["bdays_since"]
    add("O04", "asset roll-forward and business days since the statement as-at date", ok)
    hs = {}
    ok = True
    for t in ("2026-07-01", "2026-08-28", "2026-09-14", "2026-09-25", "2026-10-15", "2026-10-23"):
        hb = o.band(t)
        he = sp.cadence(ctx, t, bugs)["half_width_pp"]
        hs[t] = r4(hb["h"])
        ok &= abs(hb["h"] - F(he)) < Fr(1, 10000)
    add("O05", "half-width at six dates", ok, hs)
    days = sp.window_days(ctx)
    own = [o.cad(o.band(t)["h"]) for t in days]
    eng = [sp.cadence(ctx, t, bugs)["cadence"] for t in days]
    cnt = {}
    for c in own:
        cnt[c] = cnt.get(c, 0) + 1
    change = [days[k] for k in range(1, len(days)) if own[k] != own[k - 1]]
    add("O06", "cadence on every window day (independent ladder)", own == eng, {"counts": cnt, "changes": change})
    bt = {}
    act = sum(r for r, _, _ in o.members("R1"))
    for name, ev, abug in (("naive", False, False), ("events", True, False), ("market_only", True, True)):
        l = o.L("2026-03-31", "V0", ev)
        v = l["var"]["dur"] + l["var"]["inf"] + (0 if abug else l["var"]["exp"] + l["var"]["meth"])
        bt[name] = (act - l["Lu"]) / fsqrt(v)
    eb = sp.backtest_liabilities(ctx)
    add("O07", "liability backtest z-scores (naive, event-adjusted, market-only)",
        all(abs(bt[k] - F(eb[e]["z"])) < Fr(2, 10000) for k, e in (("naive", "naive_no_events"), ("events", "event_adjusted"), ("market_only", "event_adjusted_market_only")))
        and abs(bt["events"]) <= 2 < abs(bt["market_only"]), {k: r4(v) for k, v in bt.items()})
    ok, zz = True, []
    stm = sorted(o.x["statements"], key=lambda s: s["as_at"])
    eng_a = sp.backtest_assets(ctx, bugs)
    for (a, b), e in zip(zip(stm, stm[1:]), eng_a):
        est = o.A(b["as_at"], a["statement_id"])
        actual = sum(F(v) for v in b["holdings"].values())
        z = (actual - est["Au"]) / fsqrt(est["var"])
        zz.append(r4(z))
        ok &= abs(z - F(e["z"])) < Fr(2, 10000) and abs(z) <= 2
    add("O08", "statement-to-estimate reconciliation inside the asset band", ok, zz)
    ok = True
    for rc in sp.rebase_check(ctx):
        b1 = o.band(rc["date"], bid="R1")
        ok &= F(rc["published"][0]) <= b1["r"] <= F(rc["published"][1]) and r4(b1["r"]) == str(rc["rebased"])
    add("O09", "month-end ranges on the 2025 base contain the rebased 2026 estimate", ok and len(sp.rebase_check(ctx)) == 2)
    oc_ = sp.one_cheque(ctx)
    lb, la = o.L("2026-09-09", skip=("EV-01",)), o.L("2026-09-09")
    ab, aa = o.A("2026-09-09", skip=("EV-01",)), o.A("2026-09-09")
    reserve = lb["Lu"] - la["Lu"]
    dchg = (aa["Au"] - la["Lu"]) - (ab["Au"] - lb["Lu"])
    add("O10", "one cheque: deficit improves by reserve less CETV; equal cheque leaves deficit unchanged",
        r2(dchg) == str(oc_["deficit_change"]) and r2(reserve - F("586400")) == str(oc_["deficit_change"]) and oc_["equal_cheque"]["deficit_change"] == sp.D("0.00"),
        {"reserve": r2(reserve), "deficit_change": r2(dchg)})
    A0, L0 = ab["Au"] + lb["ins"], lb["Lu"] + lb["ins"]
    add("O11", "ratio unchanged only if CETV / reserve equals A / L", (F("586400") / reserve > A0 / L0) == (oc_["ratio_change_pp"] < 0) and
        r4((A0 - reserve) / (L0 - reserve) * 100) == str(oc_["equal_cheque"]["ratio"]), {"cetv_over_reserve": r4(F("586400") / reserve * 100), "A_over_L": r4(A0 / L0 * 100)})
    P = o.x["consumes"]["CH22_policy"]
    cells = {s: n for s, n in st.items()}
    small = {s for s, n in cells.items() if 0 < n < P["k"]}
    sec = min((n, s) for s, n in cells.items() if s not in small)[1] if len(small) == 1 else None
    hidden = small | ({sec} if sec else set())
    prot = sp.protect(ctx, sp.tables(ctx)["T-STATUS"], bugs)
    vis = {s: n for s, n in cells.items() if s not in set(prot["suppressed"])}
    recover = 142 - sum(vis.values()) if len(prot["suppressed"]) == 1 else None
    add("O12", "T-STATUS: ACTIVE small, DEPENDANT secondary; nothing recoverable by differencing",
        set(prot["suppressed"]) == hidden == {"ACTIVE", "DEPENDANT"} and recover is None, {"suppressed": sorted(prot["suppressed"]), "recover": recover})
    deaths = [F(e["reserve_v0"]) * F(e["release_on_death"]) for e in o.x["exits_before_r1"] if e["event"] == "DEATH"]
    q = [F(x["amount"]) for x in o.x["cetv_quotes"] if "2025-10-01" <= x["issued"] <= "2026-09-30"]
    add("O13", "dominance: chief executive's release and the D-017 quotation each exceed 80% of their cell",
        max(deaths) / sum(deaths) > Fr(4, 5) and max(q) / sum(q) > Fr(4, 5) and len(deaths) >= 5 and len(q) >= 5,
        {"deaths_share": r4(max(deaths) / sum(deaths) * 100), "quotes_share": r4(max(q) / sum(q) * 100)})
    add("O14", "the same tables for a membership ten times larger need no suppression",
        all(not sp.protect(ctx, t)["codes"] for t in sp.tables(ctx, 10).values()))
    mi = {m["dropped"]: m for m in sp.min_info_effects(ctx)}
    add("O15", "minimum information: base, discount, duration, statement each withhold; member data fallback widens",
        all(mi[k]["cadence"] == "WITHHELD" for k in ("BASE_TP", "DISCOUNT_REFERENCE", "DURATION", "CUSTODIAN_STATEMENT"))
        and mi["MEMBER_DATA"]["h"] > mi[None]["h"] and all(mi[k]["cadence"] == "QUARTERLY_ONLY" for k in ("FUND_PROXIES", "CASHFLOW_LOG", "MARKET_INDICES")))
    nb = o.x["northbridge"]
    add("O16", "Northbridge: pot value units x price dated 14 Oct; funding refused",
        r2(F(nb["units_in_default_fund"]) * F("2.4231")) == str(sp.northbridge(ctx)["pot_value"]["value"]) and sp.northbridge(ctx)["funding_request"]["code"] == "DC_NOT_APPLICABLE")
    ac = sp.acceptance_challenge(ctx, bugs)
    add("O17", "acceptance: 25 candidates, engine matches expected, naive publishes 21 that should not be published",
        not ac["mismatches"] and ac["naive"]["false_accepts"] == 21 and len(ac["rows"]) == 25, {"counts": ac["counts"], "mismatches": ac["mismatches"]})
    ok = True
    for p in sp.publications(ctx, bugs):
        if p["kind"] == "RANGE":
            ok &= p["lo"] == p["lo"].to_integral_value() and p["hi"] == p["hi"].to_integral_value()
        else:
            ok = False
    add("O18", "no publication finer than a whole percentage point in the window", ok)
    ps = sp.projected_stop(ctx, bugs=bugs)
    add("O19", "projected stop of the daily range without a new statement", ps["date"] == "2027-01-29" and o.cad(o.band(ps["date"])["h"]) == "MONTHLY_RANGE"
        and o.cad(o.band("2027-01-28")["h"]) == "DAILY_RANGE", ps)
    s10 = o.band("2026-10-15")
    lv = o.L("2026-10-15")
    a10 = o.A("2026-10-15")
    A, L = a10["Au"] + lv["ins"], lv["Lu"] + lv["ins"]
    h10 = 2 * (A / L) * fsqrt(a10["var"] / A ** 2 + (lv["var"]["dur"] + lv["var"]["inf"] + lv["var"]["exp"] / 10 + lv["var"]["meth"]) / L ** 2) * 100
    add("O20", "a membership ten times larger (experience variance / 10) narrows the band", abs(h10 - F(sp.scaled_half_width(ctx, "2026-10-15", 10))) < Fr(1, 10000) and h10 < s10["h"], r4(h10))
    live = json.loads((sp.HERE.parent / "ch22_data_permissions/fixture_ch22.json").read_text(encoding="utf-8"))
    add("O21", "consumes the live Chapter 22 policy and Chapter 25 fingerprint",
        live["policy"] == o.x["consumes"]["CH22_policy"] and o.x["consumes"]["CH25"] == __import__("ch25_operating_controls.operating_controls", fromlist=["x"]).fingerprint())
    ea = sp.bug_effects(ctx)
    ob = o.band("2026-09-25")
    add("O22", "bug (a) caught: backtest outside 2 sd, every window day daily, C03 C04 C15 C17 published",
        ea["a"]["mismatches"] == ["C03", "C04", "C15", "C17"] and ea["a"]["timeline"] == {"DAILY_RANGE": len(days)} and abs(bt["market_only"]) > 2)
    add("O23", "bug (b) caught: receipt-date staleness narrows the band; C15 published",
        ea["b"]["mismatches"] == ["C15"] and abs(o.band("2026-09-25", b_bug=True)["h"] - F(ea["b"]["h_2026_09_25"][1])) < Fr(1, 10000) and ob["h"] > o.band("2026-09-25", b_bug=True)["h"])
    add("O24", "bug (c) caught: ACTIVE recovered as 142 - 58 - 9 - 71 = 4; C22 published", ea["c"]["recovered"] == {"ACTIVE": 4} and "C22" in ea["c"]["mismatches"])
    tl = sp.timeline_summary(ctx, bugs)
    add("O25", "the daily range starts with the 2026 report on 14 September and never earlier", tl["changes"] == [("2026-09-14", "MONTHLY_RANGE", "DAILY_RANGE")]
        and change == ["2026-09-14"])
    return res


def run(bugs=()) -> dict:
    r = checks(bugs)
    return {"checks": r, "passed": sum(c["ok"] for c in r), "total": len(r), "failed": [c["id"] for c in r if not c["ok"]]}


def main() -> int:
    r = run()
    for c in r["checks"]:
        print(c["id"], "PASS" if c["ok"] else "FAIL", c["name"], c["detail"][:160])
    print(f"oracle {r['passed']}/{r['total']}")
    for b in ("a", "b", "c"):
        print("bug", b, "failed checks", run((b,))["failed"])
    return 0 if not r["failed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
