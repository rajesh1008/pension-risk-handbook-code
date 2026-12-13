"""Independent oracle for Chapter 29 (SYNTHETIC): exact rational arithmetic from the fixture alone.

Written separately from the engine. Uses fractions.Fraction for every quantity, integer square roots for the
root-sum-square range (to the penny) and exact rational powers for annuity factors. Each check compares one engine
figure, rounded half-up, with the oracle's own figure.
"""
from __future__ import annotations

import json
from fractions import Fraction as F
from math import isqrt
from pathlib import Path

from . import independent_challenge as ic

FIX = Path(__file__).resolve().parent / "fixture_ch29.json"


def fx() -> dict:
    return json.loads(FIX.read_text(encoding="utf-8"))


def fr(s) -> F:
    return F(str(s))


def r2(x: F) -> F:
    """Round half away from zero to 2 dp, returned as an exact Fraction."""
    s = 1 if x >= 0 else -1
    y = abs(x) * 100
    n = y.numerator // y.denominator
    if (y - n) * 2 >= 1:
        n += 1
    return F(s * n, 100)


def r4(x: F) -> F:
    s = 1 if x >= 0 else -1
    y = abs(x) * 10000
    n = y.numerator // y.denominator
    if (y - n) * 2 >= 1:
        n += 1
    return F(s * n, 10000)


def dec(x) -> F:
    return F(str(x))


def sqrt_money(x: F) -> F:
    """Square root to the nearest penny of a non-negative Fraction."""
    scaled = x * 10000          # pennies squared
    n = scaled.numerator // scaled.denominator
    root = isqrt(n)
    # nearest penny
    if (F(root) + F(1, 2)) ** 2 <= scaled:
        root += 1
    return F(root, 100)


class Model:
    def __init__(self, f: dict):
        self.f = f
        self.A = fr(f["anchor"]["assets"])
        self.L = fr(f["anchor"]["liabilities"])
        b = f["basis"]
        self.p, self.floor = fr(b["prudence_fraction"]), fr(b["floor_margin"])
        self.Dur, self.Cx, self.h = fr(b["duration"]), fr(b["convexity"]), fr(b["hedge_ratio"])
        self.lon, self.idur, self.ilink = fr(b["longevity_sensitivity_per_year"]), fr(b["inflation_duration"]), fr(b["inflation_linkage"])
        self.w = {k: fr(v) for k, v in f["strategy"]["weights"].items()}
        self.e = {k: fr(v) for k, v in f["strategy"]["premia_preliminary"].items()}
        self.g = fr(f["market"]["gilt_yield"])

    def E(self, growth=None) -> F:
        e = dict(self.e)
        if growth is not None:
            e["GROWTH"] = fr(growth)
        return sum(self.w[k] * e[k] for k in self.w)

    def m(self, method, growth=None) -> F:
        if method == "M2" or growth is None:
            return self.p * self.E()
        x = self.p * self.E(growth)
        return x if method == "M1" else max(x, self.floor)

    def dL_rate(self, dy: F, order=1) -> F:
        out = -self.Dur * dy * self.L
        if order == 2:
            out += self.Cx / 2 * dy * dy * self.L
        return out

    def deficit(self, method="M1", growth=None, gilt=F(0), shock=F(0), lon=F(0), infl=F(0), data=F(0), price=F(0)) -> F:
        dm = self.m(method, growth) - self.m(method) if growth is not None else F(0)
        L = self.L + self.dL_rate(dm) + self.dL_rate(gilt) + self.L * self.lon * lon + self.L * self.idur * self.ilink * infl + self.L * data
        A = self.A + self.h * (-self.Dur * gilt * self.L) + self.A * self.w["GROWTH"] * shock + self.A * price
        return L - A, A, L

    def annuity(self, d: F, n: int, i: F) -> F:
        if d <= 0:
            return F(0)
        v = F(1) / (1 + i) ** n
        return d * i / (1 - v)

    def drc(self, method, growth, n, phi) -> F:
        d = self.deficit(method, growth)[0]
        disc = self.g + self.m(method, growth)
        credit = fr(phi) * max(self.E(growth) - self.m(method, growth), F(0)) * self.A
        return max(self.annuity(d, n, disc) - credit, F(0)), d, disc


def run(bugs=()) -> dict:
    f = fx()
    M = Model(f)
    ctx = ic.load()
    sc = f["scenarios"]
    checks = []

    def chk(name, engine, oracle):
        checks.append((name, engine == oracle, engine, oracle))

    # 1 base
    d0, A, L = M.deficit()
    chk("base_deficit", dec(ic.q2(ic.base(ctx)["deficit"])), r2(d0))
    chk("base_ratio", dec(ic.q4(ic.base(ctx)["ratio_pct"])), r4(A / L * 100))
    # 2 margins under the sponsor view
    for meth in ("M1", "M2", "M3"):
        chk(f"margin_{meth}", dec(ic.margin(ctx, meth, sc["SPONSOR"])), M.m(meth, sc["SPONSOR"]))
    # 3 scenario deficits
    for meth, lab in (("M1", "SPONSOR"), ("M3", "SPONSOR"), ("M1", "REVIEWER_LOW"), ("M1", "REVIEWER_CENTRAL")):
        chk(f"deficit_{meth}_{lab}", dec(ic.q2(ic.scenario(ctx, meth, growth=sc[lab], bugs=bugs)["deficit"])), r2(M.deficit(meth, sc[lab])[0]))
    # 4 evidence range
    views = sorted(fr(v["growth_premium"]) for v in f["cma_evidence"])
    cr = ic.cma_range(ctx)
    chk("cma_trimmed", (dec(cr["low"]), dec(cr["high"])), (views[1], views[-2]))
    chk("cma_median", dec(cr["median"]), (views[2] + views[3]) / 2)
    # 5 components and range
    rc = f["range_components"]
    comp = {
        "DATA": [M.deficit(data=fr(rc["DATA"][s]))[0] - d0 for s in ("down", "up")],
        "LONGEVITY": [M.deficit(lon=fr(rc["LONGEVITY"][s]))[0] - d0 for s in ("down", "up")],
        "RETURN_PREMIUM": [M.deficit("M1", rc["RETURN_PREMIUM"][s])[0] - d0 for s in ("down", "up")],
        "INFLATION": [M.deficit(infl=fr(rc["INFLATION"][s]))[0] - d0 for s in ("down", "up")],
        "ASSET_PRICING": [M.deficit(price=fr(rc["ASSET_PRICING"][s]))[0] - d0 for s in ("down", "up")]}
    ups = [max(max(v), F(0)) for v in comp.values()]
    downs = [-min(min(v), F(0)) for v in comp.values()]
    up, down = sqrt_money(sum(u * u for u in ups)), sqrt_money(sum(x * x for x in downs))
    rv = ic.reviewer_range(ctx, bugs=bugs)
    chk("range_up", dec(ic.q2(rv["up"])), up)
    chk("range_down", dec(ic.q2(rv["down"])), down)
    chk("range_high", dec(ic.q2(rv["high"])), r2(d0) + up)
    chk("range_low", dec(ic.q2(rv["low"])), r2(d0) - down)
    chk("outer", (dec(ic.q2(rv["outer_low"])), dec(ic.q2(rv["outer_high"]))), (r2(d0 - sum(downs)), r2(d0 + sum(ups))))
    me = f["management_estimate"]
    mlow, mhigh = fr(me["point"]) - fr(me["half_width"]), fr(me["point"]) + fr(me["half_width"])
    chk("management_covers", ic.range_comparison(ctx)["covers"], mlow <= r2(d0) - down and mhigh >= r2(d0) + up)
    # 6 stresses
    s2, A2, L2 = M.deficit(gilt=F(-5, 1000))
    chk("S2_change", dec(ic.q2(ic.stress(ctx, "S2_GILTS_DOWN_50", bugs=bugs)["change"])), r2(s2 - d0))
    chk("S2_share", dec(ic.q4(ic.hedge_share_gilts(ctx))), r4((s2 - d0) / (L2 - M.L)))
    chk("S1_change", dec(ic.q2(ic.stress(ctx, "S1_SPONSOR_RETURN", bugs=bugs)["change"])), r2(M.deficit("M1", sc["SPONSOR"])[0] - d0))
    chk("S3_change", dec(ic.q2(ic.stress(ctx, "S3_GROWTH_FALL_20", bugs=bugs)["change"])), r2(M.deficit(shock=F(-1, 5))[0] - d0))
    chk("S5_change", dec(ic.q2(ic.stress(ctx, "S5_COMBINED", bugs=bugs)["change"])), r2(M.deficit("M1", sc["SPONSOR"], gilt=F(-5, 1000), shock=F(-1, 5))[0] - d0))
    # 7 convexity
    dm = M.m("M1", sc["SPONSOR"]) - M.m("M1")
    chk("convexity_sponsor", dec(ic.q2(ic.convexity_check(ctx, ic.margin_change(ctx, "M1", sc["SPONSOR"]))["second_term"])), r2(M.Cx / 2 * dm * dm * M.L))
    chk("convexity_100bp", dec(ic.q2(ic.convexity_check(ctx, "-0.0100")["second_term"])), r2(M.Cx / 2 * F(1, 10000) * M.L))
    # 8 reverse stresses (exact)
    w_g = M.w["GROWTH"]
    target = M.A * 100 / fr(f["recovery"]["funding_trigger_pct"])
    g95 = M.e["GROWTH"] - (target - M.L) / (M.Dur * M.L) / (M.p * w_g)
    chk("reverse_95", dec(ic.reverse_growth_for_ratio(ctx, "95")).limit_denominator(10 ** 12), g95.limit_denominator(10 ** 12))
    gmat = M.e["GROWTH"] - fr(f["recovery"]["materiality_deficit"]) / (M.Dur * M.L) / (M.p * w_g)
    chk("reverse_materiality", r4(dec(ic.reverse_growth_for_deficit_change(ctx, "50000")) * 100), r4(gmat * 100))
    # 9 contributions
    row = ic.grid_row(ctx, "M1", 6, "0")
    chk("drc_M1_6_0", (dec(ic.q2(row["base"])), dec(ic.q2(row["low"]))), (r2(M.drc("M1", None, 6, "0")[0]), r2(M.drc("M1", sc["SPONSOR"], 6, "0")[0])))
    row2 = ic.grid_row(ctx, "M2", 6, "0.5")
    chk("drc_M2_6_half_increase", dec(ic.q2(row2["increase"])), r2(M.drc("M2", sc["SPONSOR"], 6, "0.5")[0] - M.drc("M2", None, 6, "0.5")[0]))
    inc_half = M.drc("M1", sc["SPONSOR"], 6, "0.5")[0] - M.drc("M1", None, 6, "0.5")[0]
    inc_zero = M.drc("M1", sc["SPONSOR"], 6, "0")[0] - M.drc("M1", None, 6, "0")[0]
    chk("outperformance_ratio", r4(dec(ic.measure(ctx, "OUTPERF_RATIO_M1_6"))), r4(inc_half / inc_zero))

    def min_n(growth, cap):
        for n in range(1, 31):
            if M.drc("M1", growth, n, "0")[0] <= fr(cap):
                return n
        return None
    chk("caps", [a["min_n"] for a in ic.affordability_table(ctx)],
        [min_n(g, cap) for cap in f["recovery"]["hypothetical_caps"] for g in (None, sc["SPONSOR"], sc["REVIEWER_LOW"])])
    # 10 attribution
    _, d1, i1 = M.drc("M1", sc["SPONSOR"], 6, "0")
    _, dd0, i0 = M.drc("M1", None, 6, "0")
    a = lambda d, i: M.annuity(d, 6, i)  # noqa: E731
    shap_def = ((a(d1, i0) - a(dd0, i0)) + (a(d1, i1) - a(dd0, i1))) / 2
    at = ic.attribution(ctx)
    chk("attribution_shapley_deficit", dec(ic.q2(at["shapley"]["DEFICIT"])), r2(shap_def))
    chk("attribution_total", dec(ic.q2(at["total"])), r2(a(d1, i1) - a(dd0, i0)))
    # 11 data threshold and refusal rule
    ev = {e["id"]: e for e in ic.evidence_to_change(ctx)}
    chk("data_threshold", r4(dec(ev["EV3"]["threshold"]) * 100), r4(fr(f["recovery"]["materiality_deficit"]) / M.L * 100))
    q15 = next(q for q in f["claims"] if q["id"] == "Q15")
    plan_type = f["other_plans"][q15["params"]["plan"]]["type"]
    chk("dc_refusal", ic.evaluate_claim(ctx, q15, bugs)["verdict"], "REFUSED_INAPPLICABLE_DC_PLAN" if plan_type == "DC" else "SUPPORTED")
    failed = [c[0] for c in checks if not c[1]]
    return {"total": len(checks), "passed": len(checks) - len(failed), "failed": failed, "checks": checks}


def bug_catch() -> dict:
    return {b: run(bugs=(b,))["failed"] for b in ("a", "b", "c")}
