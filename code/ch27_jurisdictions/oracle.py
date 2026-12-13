#!/usr/bin/env python3
"""Independent oracle for the Chapter 27 lab (fixture CH27-1.0.0).

Recomputes from the fixture and the CH10 cash flows, with exact Fractions and its own rule table, everything the
chapter quotes: stabilised segment rates, the US measures and ratios, the AFTAP rule, the minimum required
contribution, stress results, reconciliation steps, the Aurelia group aggregation, the verdict for every claim,
the naive benchmark, the legitimate-discrepancy search and the effect of each planted bug. It shares no
computation with jurisdictions.py beyond reading the fixture, the CH10 cash flows and CH10 discount factors.
"""
from __future__ import annotations

import json
import sys
from fractions import Fraction as F
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch10_measurement_bases import basis_crosswalk as bc  # noqa: E402
from ch27_jurisdictions import jurisdictions as j  # noqa: E402  (only to compare results, never to compute them)

FX = json.loads(Path(__file__).with_name("fixture_ch27.json").read_text(encoding="utf-8"))
TOL = F(1, 10 ** 20)


def fr(x):
    return F(str(x))


def close(a, b, tol=TOL):
    a, b = fr(a), fr(b)
    return abs(a - b) <= tol * max(1, abs(b))


class O:
    def __init__(self):
        self.b = bc.load()
        self.cf = {}
        for k, s in FX["cash_flow_sets"].items():
            lia = bc.liability(self.b, "PLAN_A", bc.spec_of(self.b, s["ch10_basis"]))
            self.cf[k] = {int(y): fr(a) for y, a in lia["cf"]["total"].items()}
            self.cf[k + "_RET"] = {int(y): fr(a) for y, a in lia["cf"]["by_cohort"]["RETIRED"].items()}
        self.scale = fr(FX["design_scale"]["value"])
        self.tw = {k: (fr(v) if isinstance(v, str) and v.replace(".", "").isdigit() else v) for k, v in FX["us_twin"].items()}
        self.M = {m["id"]: m for m in FX["measures"]}

    # rates
    def stab(self, shift=0):
        r = FX["us_rates"]
        out = []
        for m24, a25 in zip(r["segment_24m_average"], r["segment_25y_average"]):
            m = fr(m24) + F(shift, 10000)
            avg = a25 and max(fr(a25), fr(r["floor_25y_average"]))
            lo, hi = fr(r["corridor_2026"][0]) * avg, fr(r["corridor_2026"][1]) * avg
            out.append(lo if m < lo else hi if m > hi else m)
        return out

    def rates(self, key, shift=0):
        if key == "IRC430_STABILISED":
            return self.stab(shift)
        src = {"PBGC_MONTHLY": "pbgc_monthly_segment", "USD_AA": "usd_aa_bands", "LDROM": "ldrom_treasury_bands",
               "IRC430_UNSTABILISED": "segment_24m_average"}[key]
        return [fr(x) + F(shift, 10000) for x in FX["us_rates"][src]]

    @staticmethod
    def seg(y):
        t = y - 1
        return 0 if t < 5 else 1 if t < 20 else 2

    def pv(self, cf, rates):
        return sum(a / (1 + rates[self.seg(y)]) ** (y - 1) for y, a in cf.items())

    def pv_curve(self, cf, basis):
        c = bc.curve_for(self.b, basis)
        return sum(a * fr(c.df(y - 1)) for y, a in cf.items())

    def us_L(self, rates_key, shift=0, vested=False, cfk="BE"):
        L = self.pv(self.cf[cfk], self.rates(rates_key, shift)) * self.scale
        return L * self.tw["vested_share"] if vested else L

    def ava(self, shock=F(0)):
        fmv0, ava0 = self.tw["fmv_assets"], self.tw["ava_assets"]
        fmv = fmv0 * (1 + shock)
        a = ava0 + (fmv - fmv0) / 3
        return min(max(a, F(9, 10) * fmv), F(11, 10) * fmv)

    def bal(self):
        return self.tw["prefunding_balance"] + self.tw["carryover_balance"]

    def ratios(self):
        L_tp = self.pv_curve(self.cf["PRUDENT"], "TECHNICAL_PROVISIONS")
        L_ia = self.pv_curve(self.cf["BE"], "ACCOUNTING_IAS19")
        A_uk = fr(FX["uk_plan_a"]["assets"])
        ft = self.us_L("IRC430_STABILISED")
        ava = self.ava()
        out = {"PA.UK.TP": A_uk / L_tp * 100, "PA.UK.IAS19": A_uk / L_ia * 100,
               "TW.US.FT": (ava - self.bal()) / ft * 100,
               "TW.US.AFTAP": (ava if ava >= ft else ava - self.bal()) / ft * 100,
               "TW.US.UVB": self.tw["fmv_assets"] / self.us_L("PBGC_MONTHLY", vested=True) * 100,
               "TW.US.ASC715": self.tw["fmv_assets"] / self.us_L("USD_AA") * 100,
               "TW.US.LDROM": self.tw["fmv_assets"] / self.us_L("LDROM") * 100}
        for mid in ("PA.UK.LOWDEP", "PA.UK.S179", "PA.UK.BUYOUT"):
            v = bc.value(self.b, "PLAN_A", self.M[mid]["ch10_basis"], risk=False)
            out[mid] = fr(v.assets) / fr(v.liability) * 100
        au = FX["aurelia"]
        out["AU.AUK.IAS19"] = fr(au["AUK"]["ias19_assets"]) / fr(au["AUK"]["ias19_dbo"]) * 100
        out["AU.ACE.IAS19"] = fr(au["ACE"]["ias19_assets"]) / fr(au["ACE"]["ias19_dbo"]) * 100
        out["AU.ACE.IORP"] = fr(au["ACE"]["iorp_assets"]) / fr(au["ACE"]["iorp_tp"]) * 100
        return out

    # own verdict rules
    def inst(self, s):
        for eq in FX["instant_equivalences"]:
            if s in eq["instants"]:
                return eq["instants"][0]
        return s

    def verdict(self, c, bugs=()):
        M = self.M
        k = c["kind"]
        dc = lambda *ids: "c" not in bugs and any(M[i]["plan_type"] == "DC" for i in ids)  # noqa: E731
        date_diff = lambda a, b: "b" not in bugs and self.inst(M[a]["instant"]) != self.inst(M[b]["instant"])  # noqa: E731
        if k in ("EQUATE", "RANK"):
            a, b = c["a"], c["b"]
            if dc(a, b):
                return ("REFUSE", "INAPPLICABLE_DC_PLAN")
            if date_diff(a, b):
                return ("REFUSE", "DATE_MISMATCH")
            if "a" not in bugs:
                for fld, code in (("regime", "REGIME_MISMATCH"), ("benefit_scope", "BENEFIT_SCOPE_MISMATCH"), ("asset_measure", "ASSET_MEASURE_MISMATCH")):
                    if M[a][fld] != M[b][fld]:
                        return ("REFUSE", code)
            return ("COMPARABLE" if k == "EQUATE" else "RANKABLE", None)
        if k == "EXPLAIN":
            a, b = c["a"], c["b"]
            if dc(a, b):
                return ("REFUSE", "INAPPLICABLE_DC_PLAN")
            if date_diff(a, b):
                return ("REFUSE", "DATE_MISMATCH")
            if M[a]["design"] != M[b]["design"]:
                return ("REFUSE", "NO_COMMON_DESIGN")
            if M[a]["regime"] == M[b]["regime"] and M[a]["purpose"] == M[b]["purpose"]:
                return ("COMPARABLE", None)
            computable = lambda m: "spec" in m or "ch10_basis" in m  # noqa: E731
            both_spec = "spec" in M[a] and "spec" in M[b]
            both_uk = all(m.get("ch10_basis") or (m.get("spec", {}).get("scale") == "1") for m in (M[a], M[b]))
            if computable(M[a]) and computable(M[b]) and (both_spec or both_uk):
                return ("LEGITIMATE_DIFFERENCE", None)
            return ("REFUSE", "UNRECONCILED_DIFFERENCE")
        if k == "AGGREGATE":
            a, b = M[c["a"]], M[c["b"]]
            if a["regime"] != b["regime"]:
                return ("REFUSE", "REGIME_MISMATCH")
            if a["currency"] != b["currency"]:
                if not c.get("fx_date"):
                    return ("REFUSE", "CURRENCY_MISMATCH")
                if c["fx_date"] != FX["aurelia"]["group_reporting_instant"][:10]:
                    return ("REFUSE", "FX_RATE_MISMATCH")
            return ("AGGREGATE_TRANSLATED" if a["currency"] != b["currency"] else "AGGREGATE_OK", None)
        if k == "THRESHOLD":
            m = M[c["a"]]
            if m["plan_type"] == "DC" and "c" not in bugs:
                return ("REFUSE", "INAPPLICABLE_DC_PLAN")
            return ("APPLICABLE", None) if (m["regime"] == "US_IRC436" or "a" in bugs) else ("REFUSE", "REGIME_MISMATCH")
        if k == "RATIO":
            return ("REFUSE", "INAPPLICABLE_DC_PLAN") if (M[c["a"]]["plan_type"] == "DC" and "c" not in bugs) else ("RATIO_OK", None)
        if k == "TRANSFER":
            p = next(x for x in FX["procedures"] if x["id"] == c["a"])
            an = p["analogues"].get(c["to"])
            if an is None:
                return ("REFUSE", "UNIDENTIFIED_LEGAL_ACTOR")
            return {"NONE": ("REFUSE", "LEGAL_ACTOR_MISMATCH"), "MAPPED": ("TRANSFER_MAPPED", None),
                    "PRACTICE_ONLY": ("TRANSFER_AS_PRACTICE", None)}[an["status"]]
        raise ValueError(k)


def run() -> list[tuple[str, bool, str]]:
    o = O()
    ctx = j.load()
    checks = []

    def chk(cid, ok, note=""):
        checks.append((cid, bool(ok), note))

    R = o.ratios()
    E = {r["id"]: r for r in j.measure_table(ctx)}
    chk("O01 UK TP and IAS 19 PVs reproduce the CH10 crosswalk", close(o.pv_curve(o.cf["PRUDENT"], "TECHNICAL_PROVISIONS"), bc.value(o.b, "PLAN_A", "TECHNICAL_PROVISIONS", risk=False).liability)
        and close(o.pv_curve(o.cf["BE"], "ACCOUNTING_IAS19"), bc.value(o.b, "PLAN_A", "ACCOUNTING_IAS19", risk=False).liability))
    st = o.stab()
    chk("O02 stabilised segment rates 4.75/5.32/5.89 (all at the corridor minimum)", st == [F(475, 10000), F(532, 10000), F(589, 10000)], str(st))
    chk("O03 every measure ratio matches the engine", all(close(R[k], E[k]["ratio"]) for k in R))
    ft = o.us_L("IRC430_STABILISED")
    e = j.evaluate(ctx, "TW.US.FT")
    chk("O04 funding target", close(ft, e["liability"]))
    chk("O05 FTAP below 100% only because balances are subtracted", R["TW.US.FT"] < 100 <= o.ava() / ft * 100)
    chk("O06 AFTAP uses unreduced assets when unreduced FTAP >= 100% (s436(j)(3))", close(R["TW.US.AFTAP"], o.ava() / ft * 100))
    u = j.us_risk_communication(ctx)
    chk("O07 FT unchanged by a 100bp fall in market rates (corridor binds)", o.stab(-100) == st and close(u["sensitivities"][0]["TW.US.FT"]["liability"], ft))
    chk("O08 PBO, UVB and LDROM move under -100bp", all(close(o.us_L(k, -100, vested=(m == "TW.US.UVB")), u["sensitivities"][0][m]["liability"]) for k, m in
                                                     (("USD_AA", "TW.US.ASC715"), ("PBGC_MONTHLY", "TW.US.UVB"), ("LDROM", "TW.US.LDROM"))))
    shock = fr(FX["shocks"]["assets_pct"])
    a2 = o.ava(shock)
    chk("O09 stressed AFTAP (assets -15%)", close((a2 if a2 >= ft else a2 - o.bal()) / ft * 100, u["sensitivities"][1]["TW.US.AFTAP"]["ratio"]))
    rates = o.stab()
    ann = sum(1 / (1 + rates[o.seg(k + 1)]) ** k for k in range(15))
    short = ft - (o.tw["ava_assets"] - o.bal())
    chk("O10 shortfall and 15-year installment; MRC = TNC + installment", close(short, u["shortfall"]) and close(short / ann, u["shortfall_installment"])
        and close(o.tw["target_normal_cost"] + short / ann, u["minimum_required_contribution"]))
    d = j.uk_trustee_decision(ctx)
    deficit = o.pv_curve(o.cf["PRUDENT"], "TECHNICAL_PROVISIONS") - fr(FX["uk_plan_a"]["assets"])
    chk("O11 illustrative US-style installment on the UK deficit", close(deficit / ann, d["us_style_installment_illustrative"]))
    chk("O12 agreed recovery plan total covers the deficit nominally", sum(fr(x) for x in FX["uk_plan_a"]["recovery_plan_agreed"]["instalments"]) >= deficit)
    rec = j.reconcile(ctx, "PA.UK.TP", "TW.US.FT")
    chk("O13 design scale is ratio-neutral", abs(fr(rec["steps"][0]["d_ratio_pp"])) < TOL)
    A = fr(FX["uk_plan_a"]["assets"])
    mid = A / o.pv_curve(o.cf["BE"], "TECHNICAL_PROVISIONS") * 100
    r1 = j.reconcile(ctx, "PA.UK.TP", "PA.UK.IAS19")
    chk("O14 TP -> IAS 19: demographic then discount steps", close(fr(r1["steps"][0]["ratio"]), mid) and close(fr(r1["steps"][1]["ratio"]), R["PA.UK.IAS19"]))
    mid2 = A * o.scale / (o.pv(o.cf["BE"], o.stab()) * o.scale) * 100
    chk("O15 TP -> FT: discount step ends on the FMV ratio of the funding target", close(fr(rec["steps"][2]["ratio"]), mid2))
    chk("O16 every same-design reconciliation in the claims is exact", all(r["result"].get("residual_pp", 0) == 0 or abs(fr(r["result"]["residual_pp"])) < TOL
                                                                     for r in j.acceptance_challenge(ctx)["rows"] if r["verdict"] == "LEGITIMATE_DIFFERENCE"))
    au = FX["aurelia"]
    r = fr(au["eur_per_gbp"]["2026-03-31"])
    ga = fr(au["AUK"]["ias19_assets"]) + (fr(au["ACE"]["ias19_assets"]) / r).limit_denominator(10 ** 6)
    g = j.judge(ctx, next(c for c in FX["claims"] if c["id"] == "C13"))
    chk("O17 group aggregation at the 31 Mar 2026 closing rate", abs(ga - fr(g["assets"])) < F(1, 100) and
        abs(fr(au["AUK"]["ias19_dbo"]) + fr(au["ACE"]["ias19_dbo"]) / r - fr(g["liability"])) < F(1, 100))
    acc = j.acceptance_challenge(ctx)
    ov = {c["id"]: o.verdict(c) for c in FX["claims"]}
    chk("O18 oracle verdicts equal engine verdicts for all 32 claims", all((r["verdict"], r["code"]) == ov[r["id"]] for r in acc["rows"]))
    chk("O19 oracle verdicts equal the author's expected verdicts", all(ov[c["id"]] == (c["expected"]["verdict"], c["expected"].get("code")) for c in FX["claims"]))
    tol = fr(FX["thresholds"]["naive_tolerance_pp"])
    nfa, nal = [], []
    for c in FX["claims"]:
        if c["kind"] in ("EQUATE", "RANK", "EXPLAIN"):
            ra = R.get(c["a"], F(100))
            rb = R.get(c["b"], F(100))
            n = "ACCEPT" if abs(ra - rb) <= tol else "FLAG"
        else:
            n = "ACCEPT"
        refuse = c["expected"]["verdict"] == "REFUSE"
        if n == "ACCEPT" and refuse:
            nfa.append(c["id"])
        if n == "FLAG" and not refuse:
            nal.append(c["id"])
    nb = j.naive_benchmark(ctx)
    chk("O20 naive benchmark false accepts and false alarms", nfa == nb["false_accepts"] and nal == nb["false_alarms"], f"{len(nfa)} / {len(nal)}")
    pairs = []
    ids = [m for m in o.M if o.M[m]["plan_type"] != "DC" and m in R]
    for x, y in combinations(ids, 2):
        a, b = o.M[x], o.M[y]
        if a["design"] != b["design"] or o.inst(a["instant"]) != o.inst(b["instant"]):
            continue
        if a["regime"] == b["regime"] and a["purpose"] == b["purpose"]:
            continue
        if abs(R[y] - R[x]) >= fr(FX["thresholds"]["apparent_discrepancy_pp"]):
            pairs.append((x, y))
    shown = [p for p in pairs if o.verdict({"kind": "EXPLAIN", "a": p[0], "b": p[1]})[0] == "LEGITIMATE_DIFFERENCE"]
    fl = j.find_legitimate(ctx)
    ad = j.apparent_discrepancies(ctx)
    chk("O21 legitimate-discrepancy search: same apparent pairs and same demonstrated subset",
        sorted(shown) == sorted((r["a"], r["b"]) for r in fl) and sorted(pairs) == sorted((r["a"], r["b"]) for r in ad),
        f"{len(pairs)} apparent, {len(shown)} demonstrated")
    for bug in ("a", "b", "c"):
        rows = j.acceptance_challenge(ctx, frozenset({bug}))["rows"]
        caught = [r["id"] for r in rows if (r["verdict"], r["code"]) != ov[r["id"]]]
        own = [c["id"] for c in FX["claims"] if o.verdict(c, (bug,)) != ov[c["id"]]]
        chk(f"O2{ {'a': 2, 'b': 3, 'c': 4}[bug] } planted bug ({bug}) caught on {caught}", caught and caught == own, str(caught))
    mat = u["maturity"]
    ret = o.pv(o.cf["BE_RET"], o.stab()) * o.scale / ft
    chk("O25 ASOP 51 maturity measures", close(ret, mat["retired_share_of_ft"]) and close(o.cf["BE"][1] * o.scale / o.tw["expected_contributions_year"], mat["benefits_to_contributions"]))
    return checks


def main() -> int:
    res = run()
    for cid, ok, note in res:
        print("PASS" if ok else "FAIL", cid, note)
    print(f"{sum(ok for _, ok, _ in res)}/{len(res)}")
    return 0 if all(ok for _, ok, _ in res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
