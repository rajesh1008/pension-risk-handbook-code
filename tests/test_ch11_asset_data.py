"""Tests for the Chapter 11 asset-bridge lab (fixture CH11-1.0.0, consuming CH10-1.0.0 asset anchors)."""
import copy
import decimal
import json
import random
import subprocess
import sys
import unittest
from decimal import Decimal as D
from fractions import Fraction as Q
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from ch11_asset_data import asset_performance as ap  # noqa: E402
from ch11_asset_data import oracle  # noqa: E402

CTX = ap.load()
EX = oracle.expected()
PERF = ap.performance(CTX)
BR = ap.asset_bridge(CTX)
AC = ap.acceptance_challenge(CTX)
TOL = D("1e-35")


def dq(x: Q) -> D:
    with decimal.localcontext(decimal.Context(prec=60)):
        return D(x.numerator) / D(x.denominator)


def close(a: D, b, tol=TOL) -> bool:
    b = dq(b) if isinstance(b, Q) else D(b)
    return abs(a - b) <= tol


def ctx_with(mutator):
    fx = copy.deepcopy(CTX.fx)
    mutator(fx)
    return ap.Ctx(fx=fx, a=fx["plan_a"], path=CTX.path)


class Fixture(unittest.TestCase):
    def test_id_and_consumes(self):
        self.assertEqual(CTX.fx["fixture_id"], "CH11-1.0.0")
        self.assertEqual(CTX.fx["consumes"]["fixture"], "CH10-1.0.0")

    def test_anchor_plan_a(self):
        self.assertEqual(ap.valuations(CTX)[-1], ("2026-03-31", D("4650000")))

    def test_anchor_mldb(self):
        self.assertTrue(ap.mldb(CTX)["ties_to_anchor"])

    def test_synthetic_labels(self):
        self.assertIn("SYNTHETIC", CTX.fx["synthetic_label"])
        for k in ("plan_a", "mldb", "aurelia", "northbridge"):
            self.assertIn("SYNTHETIC", CTX.fx[k]["label"])

    def test_valuation_dates_increasing(self):
        ds = [d for d, _ in ap.valuations(CTX)]
        self.assertEqual(ds, sorted(ds)); self.assertEqual(len(ds), len(set(ds))); self.assertEqual(len(ds), 14)

    def test_ledger_ids_unique(self):
        ids = [e["id"] for e in CTX.a["ledger"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_flow_on_a_valuation_date(self):
        vd = {d for d, _ in ap.valuations(CTX)}
        self.assertTrue(set(ap.external_flows(CTX).by_date) <= vd)

    def test_changed_anchor_refused(self):
        fx = copy.deepcopy(CTX.fx); fx["consumes"]["assets"]["PLAN_A"] = "4600000"
        p = ROOT / "code" / "ch11_asset_data" / "_tmp_fixture_test.json"
        p.write_text(json.dumps(fx))
        try:
            with self.assertRaises(ap.AssetDataError):
                ap.load(p)
        finally:
            p.unlink()


class Classification(unittest.TestCase):
    S, O = CTX.a["sponsor_register"], CTX.a["own_accounts"]

    def c(self, code, cp="MERCIA-CB", account="CUSTODIAN"):
        return ap.classify({"id": "x", "code": code, "counterparty": cp, "account": account, "amount": "1"}, self.S, self.O)

    def test_regular_and_deficit_are_employer(self):
        for code in ("CONTRIB_ER", "CONTRIB_DEFICIT", "CONTRIB_ER_ACCRUED"):
            self.assertEqual(self.c(code), "EMPLOYER_CONTRIBUTION")

    def test_member(self):
        self.assertEqual(self.c("CONTRIB_EE", "MERCIA-PAYROLL"), "MEMBER_CONTRIBUTION")

    def test_benefits_transfers_expenses(self):
        self.assertEqual(self.c("PENSION", "MEMBERS-PAYROLL"), "BENEFIT")
        self.assertEqual(self.c("LUMPSUM", "M"), "BENEFIT")
        self.assertEqual(self.c("TRANSFER_OUT", "R"), "TRANSFER_OUT")
        self.assertEqual(self.c("ADMIN_EXP", "ADMINISTRATOR"), "ADMIN_EXPENSE")

    def test_investment_items_are_not_external(self):
        for code in ("MGMT_FEE", "CAPITAL_CALL", "DISTRIBUTION", "INCOME_SUMMARY"):
            self.assertNotIn(self.c(code, "PM-FUND-I"), ap.EXTERNAL)

    def test_sundry_from_sponsor_is_contribution(self):
        for code in ap.AMBIGUOUS:
            self.assertEqual(self.c(code), "EMPLOYER_CONTRIBUTION")

    def test_contribution_from_own_account_is_internal(self):
        self.assertEqual(self.c("CONTRIB_DEFICIT", "TRUSTEE_BANK"), "INTERNAL")

    def test_unknown_counterparty_refused(self):
        with self.assertRaises(ap.UnclassifiedCashFlowError):
            self.c("SUNDRY_CREDIT", "UNKNOWN")

    def test_unknown_code_refused(self):
        with self.assertRaises(ap.UnclassifiedCashFlowError):
            self.c("MYSTERY")

    def test_sponsor_dividend_refused(self):
        with self.assertRaises(ap.ContributionInReturnError):
            self.c("DIVIDEND")

    def test_memo_excluded(self):
        self.assertEqual(self.c("SPONSOR_PAID_EXPENSE", account="MEMO"), "MEMO")


class Flows(unittest.TestCase):
    F = ap.external_flows(CTX)

    def test_net(self):
        self.assertEqual(sum(self.F.by_date.values()), D("241700"))
        self.assertEqual(EX["net_flows"], 241700)

    def test_by_category(self):
        bc = self.F.by_category
        self.assertEqual(bc["EMPLOYER_CONTRIBUTION"], D("446000")); self.assertEqual(bc["MEMBER_CONTRIBUTION"], D("30000"))
        self.assertEqual(bc["BENEFIT"], D("-171300")); self.assertEqual(bc["TRANSFER_OUT"], D("-45000"))
        self.assertEqual(bc["ADMIN_EXPENSE"], D("-18000"))

    def test_internal_nets_to_zero(self):
        self.assertTrue(all(v == 0 for v in self.F.internal_by_date.values()))
        self.assertIn("2025-12-15", self.F.internal_by_date)

    def test_oracle_categories(self):
        self.assertEqual(EX["employer"], 446000); self.assertEqual(EX["member"], 30000)


class Bridge(unittest.TestCase):
    def test_zero_residual(self):
        self.assertEqual(BR["residual"], 0)

    def test_rows(self):
        rows = dict(BR["rows"])
        self.assertEqual(rows["Opening net assets (1 April 2025)"], D("4176894"))
        self.assertEqual(rows["Employer contributions — deficit"], D("350000"))
        self.assertEqual(rows["Net additions from dealings with members"], D("241700"))
        self.assertEqual(rows["Change in market value"], D("149606"))
        self.assertEqual(rows["Net return on investments"], D("231406"))
        self.assertEqual(rows["Closing net assets (31 March 2026)"], D("4650000"))

    def test_oracle_agrees(self):
        self.assertEqual(BR["net_return"], dq(EX["gain"])); self.assertEqual(BR["cmv"], dq(EX["cmv"]))
        self.assertEqual(BR["contributions"], dq(EX["contributions"]))

    def test_gate(self):
        self.assertTrue(ap.assert_return_excludes_contributions(BR, ap.external_flows(CTX)))

    def test_gate_catches_tampered_bridge(self):
        b = dict(BR); b["net_return"] = BR["net_return"] + D("350000")
        with self.assertRaises(ap.ContributionInReturnError):
            ap.assert_return_excludes_contributions(b, ap.external_flows(CTX))

    def test_investment_reconciliation_ties(self):
        ir = ap.investment_reconciliation(CTX)
        self.assertTrue(ir["ties_to_fund_account"])
        self.assertEqual(ir["total"]["closing"] + ir["cash_other_close"], D("4650000"))
        self.assertEqual(ir["total"]["opening"] + ir["cash_other_open"], D("4176894"))

    def test_investment_reconciliation_classes(self):
        r = {x["class"]: x["cmv"] for x in ap.investment_reconciliation(CTX)["rows"]}
        self.assertEqual(r, {"EQUITIES": D("50000"), "GILTS": D("30000"), "LDI": D("25900"), "CREDIT": D("28706"), "PRIVATE": D("15000")})


class Returns(unittest.TestCase):
    def test_twr_net_matches_oracle(self):
        self.assertTrue(close(PERF.twr_net, EX["twr_net"]))

    def test_twr_gross_matches_oracle(self):
        self.assertTrue(close(PERF.twr_gross, EX["twr_gross"]))

    def test_twr_display(self):
        self.assertEqual(ap.pct(PERF.twr_net), "5.6379%"); self.assertEqual(ap.pct(PERF.twr_gross), "5.9869%")

    def test_thirteen_subperiods(self):
        self.assertEqual(len(PERF.subperiods), 13)

    def test_contribution_subperiod_return(self):
        s = [x for x in PERF.subperiods if x.end == "2025-12-15"][0]
        self.assertEqual(ap.pct(s.ret), "0.7000%"); self.assertEqual(s.flow, D("350000"))

    def test_fee_drag_positive(self):
        self.assertGreater(PERF.fee_drag, 0); self.assertEqual(ap.pct(PERF.fee_drag), "0.3490%")

    def test_dietz(self):
        self.assertTrue(close(PERF.dietz, EX["dietz"])); self.assertEqual(ap.pct(PERF.dietz), "5.5000%")

    def test_mwr_matches_oracle(self):
        self.assertTrue(close(PERF.mwr, EX["mwr"], D("1e-30"))); self.assertEqual(ap.pct(PERF.mwr), "5.5018%")

    def test_mwr_equation_holds(self):
        fl = ap.external_flows(CTX).by_date
        with decimal.localcontext(ap.CTXD):
            g = 1 + PERF.mwr
            lhs = PERF.v0 * g + sum(a * g ** (D(365 - ap.days("2025-03-31", d)) / 365) for d, a in fl.items())
            self.assertLess(abs(lhs - PERF.v1), D("1e-30"))

    def test_mwr_below_twr(self):
        self.assertLess(PERF.mwr, PERF.twr_net)

    def test_timing_effect(self):
        self.assertTrue(close(PERF.timing_effect, EX["timing_effect"], D("1e-30")))
        self.assertEqual(ap.money(PERF.timing_effect), "-5,801.87")

    def test_monthly_dietz_approximation(self):
        self.assertEqual(ap.pct(PERF.monthly_dietz), "5.6210%")
        self.assertNotEqual(PERF.monthly_dietz, PERF.twr_net)

    def test_irr_no_flows_is_simple_return(self):
        r = ap.irr(D(100), D(107), {}, "2025-03-31", "2026-03-31")
        self.assertLess(abs(r - D("0.07")), D("1e-40"))

    def test_irr_textbook(self):
        # 1000 at start, 1000 added at mid-year (182 days), 2100 at end of a 365-day year
        r = ap.irr(D(1000), D(2100), {"2025-09-29": D(1000)}, "2025-03-31", "2026-03-31")
        with decimal.localcontext(ap.CTXD):
            lhs = 1000 * (1 + r) + 1000 * (1 + r) ** (D(183) / 365)   # flow on day 182 earns for 183 days
            self.assertLess(abs(lhs - 2100), D("1e-30"))

    def test_large_flow_without_valuation_refused(self):
        vals = [("2025-03-31", D(100)), ("2025-04-30", D(120))]
        with self.assertRaises(ap.MissingValuationAtFlowError):
            ap.twr(vals, {"2025-04-15": D(10)})

    def test_small_flow_inside_subperiod_uses_dietz(self):
        vals = [("2025-03-31", D(1000)), ("2025-04-30", D(1030))]
        t, _ = ap.twr(vals, {"2025-04-15": D(10)})
        md = ap.modified_dietz(D(1000), D(1030), {"2025-04-15": D(10)}, "2025-03-31", "2025-04-30")
        self.assertLess(abs(t - md), D("1e-45"))


class Reconciliation(unittest.TestCase):
    R = ap.reconcile_to_net_assets(CTX)

    def test_custodian_total(self):
        self.assertEqual(self.R["custodian_total"], D("4570600")); self.assertEqual(EX["custodian_total"], 4570600)

    def test_ties_to_anchor(self):
        self.assertTrue(self.R["ties_to_anchor"]); self.assertEqual(self.R["net_assets"], dq(EX["net_assets"]))

    def test_trade_date_steps_net_zero(self):
        self.assertEqual(sum(v for n, v in self.R["steps"] if n.startswith("Trade date")), 0)

    def test_steps(self):
        s = dict(self.R["steps"])
        self.assertEqual(s["Accrued income (coupon accrual and dividends receivable)"], D("13050"))
        self.assertEqual(s["Level 3 roll-forward (capital calls less distributions since the last NAV)"], D("22000"))

    def test_categories_sum(self):
        cb = ap.category_breakdown(CTX)
        self.assertEqual(cb["total"], D("4650000"))
        self.assertEqual(cb["levels"], {1: D("2220000"), 2: D("1765600"), 3: D("542000")})
        self.assertEqual(cb["levels"][3], dq(EX["level3"]))

    def test_custodian_vs_manager_all_ok(self):
        res = ap.custodian_vs_manager(CTX)
        self.assertEqual([r["status"] for r in res], ["OK"] * 4)
        self.assertTrue(all(r["residual"] == 0 for r in res))

    def test_fx_and_price_breaks(self):
        res = {r["mandate"]: dict(r["explained"]) for r in ap.custodian_vs_manager(CTX)}
        self.assertEqual(res["EQ"]["FX_SOURCE: manager noon rate vs custodian 4pm rate"], dq(EX["fx_break"]))
        self.assertEqual(res["FI"]["PRICE_BASIS: manager mid vs custodian bid on gilts"], dq(EX["price_basis_break"]))

    def test_unexplained_break_detected(self):
        def m(fx):
            fx["plan_a"]["closing_holdings"]["manager_statements"]["LDI"]["lines"][0]["value"] = "820075"
        res = {r["mandate"]: r for r in ap.custodian_vs_manager(ctx_with(m))}
        self.assertEqual(res["LDI"]["status"], "BREAK"); self.assertEqual(res["LDI"]["residual"], D("75"))

    def test_within_tolerance_is_ok(self):
        def m(fx):
            fx["plan_a"]["closing_holdings"]["manager_statements"]["LDI"]["lines"][0]["value"] = "820050"
        res = {r["mandate"]: r for r in ap.custodian_vs_manager(ctx_with(m))}
        self.assertEqual(res["LDI"]["status"], "OK")


class Freshness(unittest.TestCase):
    F = ap.freshness(CTX)

    def test_private_markets_stale(self):
        pm = [r for r in self.F["rows"] if r["id"] == "C-PM"][0]
        self.assertEqual((pm["lag_days"], pm["status"]), (90, "STALE"))

    def test_others_fresh(self):
        self.assertTrue(all(r["status"] == "FRESH" for r in self.F["rows"] if r["id"] != "C-PM"))

    def test_stale_share(self):
        self.assertEqual(ap.pct(self.F["stale_share"], 2), "11.66%")

    def test_publish_refused_without_flags(self):
        with self.assertRaises(ap.StaleValuationUndisclosedError):
            ap.publish_total(CTX, {})
        with self.assertRaises(ap.StaleValuationUndisclosedError):
            ap.publish_total(CTX, {"stale_flag": True})

    def test_publish_allowed_with_flags(self):
        self.assertEqual(ap.publish_total(CTX, {"stale_flag": True, "smoothing_disclosure": True}), D("4650000"))

    def test_late_nav(self):
        ln = ap.late_nav_impact(CTX)
        self.assertEqual(ln["delta"], D("-12300")); self.assertEqual(ln["delta"], dq(EX["late_delta"]))
        self.assertTrue(close(ln["twr_revised"], EX["twr_revised"]))
        self.assertEqual(ap.pct(ln["twr_revised"]), "5.3587%")


class PlantedBugs(unittest.TestCase):
    def test_bug_a_naive_return(self):
        self.assertEqual(ap.pct(PERF.naive), "11.3267%")
        with decimal.localcontext(ap.CTXD):
            self.assertTrue(close(PERF.naive - PERF.twr_net, EX["bug_a_delta"]))

    def test_bug_a_counts_net_flows_as_gain(self):
        self.assertEqual((PERF.v1 - PERF.v0) - PERF.gain, D("241700"))

    def test_bug_b_mixed_total(self):
        b = ap.bug_b_mixed_total(CTX)
        self.assertEqual(b["total"], D("4720362.82")); self.assertEqual(b["delta"], dq(EX["bug_b_delta"]))
        self.assertEqual(sum(b["components"].values()), b["delta"])

    def test_bug_c_stale(self):
        c = ap.bug_c_stale_unflagged(CTX)
        self.assertEqual(c["delta"], D("-22000")); self.assertEqual(c["total"], dq(EX["bug_c_total"]))
        self.assertIsNone(c["flag"]); self.assertEqual(c["vs_final"], D("-9700")); self.assertEqual(c["rolled_vs_final"], D("12300"))

    def test_ratio_effects(self):
        r = ap.ratio_effects(CTX)
        self.assertEqual(ap.pct(r["correct_tp"], 2), "97.19%"); self.assertEqual(ap.pct(r["bug_b_tp"], 2), "98.66%")
        self.assertEqual(ap.pct(r["bug_c_tp"], 2), "96.73%"); self.assertEqual(ap.pct(r["correct_acc"], 2), "107.89%")


class AcceptanceChallenge(unittest.TestCase):
    def test_all_presentations_pass(self):
        self.assertEqual((AC["passed"], AC["n"]), (10, 10)); self.assertEqual(EX["acceptance_passed"], 10)

    def test_return_identical(self):
        self.assertEqual({r["return"] for r in AC["rows"]}, {D("231406")})
        self.assertEqual({r["contributions"] for r in AC["rows"]}, {D("476000")})

    def test_naive_failures(self):
        bad = {r["id"]: r["contamination"] for r in AC["rows"] if r["contamination"] != 0}
        self.assertEqual(bad, {"A03": D("350000"), "A04": D("-350000"), "A05": D("350000"), "A07": D("350000"),
                               "A08": D("-12000"), "A09": D("10500")})

    def test_naive_twr_error(self):
        r = {x["id"]: x for x in AC["rows"]}
        self.assertEqual(ap.pct(r["A03"]["naive_twr"]), "14.2102%")
        self.assertEqual(ap.pct(r["A04"]["naive_twr_error"]), "-8.5723%")

    def test_probes_blocked(self):
        self.assertEqual(AC["blocked_ok"], 4)
        self.assertEqual({b["id"]: b["error"] for b in AC["blocked"]},
                         {"B01": "UnclassifiedCashFlowError", "B02": "ContributionInReturnError",
                          "B03": "MissingValuationAtFlowError", "B04": "InternalTransferMismatchError"})

    def test_oracle_probe_policy(self):
        self.assertEqual(EX["probes"], {"B01": "BLOCK_UNCLASSIFIED", "B02": "BLOCK_CONTRIBUTION_IN_RETURN",
                                        "B03": "BLOCK_MISSING_VALUATION", "B04": "BLOCK_INTERNAL_MISMATCH"})

    def test_random_tranches_invariant(self):
        rng = random.Random(1111)
        base = PERF.twr_net
        for _ in range(25):
            n = rng.randint(2, 7)
            cuts = sorted(rng.sample(range(1, 350000), n - 1))
            parts = [b - a for a, b in zip([0] + cuts, cuts + [350000])]
            led = [e for e in CTX.a["ledger"] if e["id"] not in ("A-DC01", "A-DC01-T1", "A-DC01-T2")]
            for i, p in enumerate(parts):
                code = rng.choice(["CONTRIB_DEFICIT", "SUNDRY_CREDIT", "CAPITAL_ADDITION", "SUBSCRIPTION"])
                led.append({"id": f"R{i}", "date": "2025-12-15", "account": "CUSTODIAN", "code": code, "counterparty": "MERCIA-CB", "amount": str(p), "narrative": ""})
            p_ = ap.performance(CTX, led)
            self.assertEqual(p_.twr_net, base); self.assertEqual(p_.gain, D("231406"))

    def test_internal_transfer_pairs_invariant(self):
        led = copy.deepcopy(CTX.a["ledger"])
        led += [{"id": "IT1", "date": "2025-07-31", "account": "CUSTODIAN", "code": "INTERNAL_TFR", "counterparty": "TRUSTEE_BANK", "amount": "-25000", "narrative": ""},
                {"id": "IT2", "date": "2025-07-31", "account": "TRUSTEE_BANK", "code": "INTERNAL_TFR", "counterparty": "CUSTODIAN", "amount": "25000", "narrative": ""}]
        self.assertEqual(ap.performance(CTX, led).twr_net, PERF.twr_net)


class Institutions(unittest.TestCase):
    def test_mldb(self):
        m = ap.mldb(CTX); e = EX["mldb"]
        self.assertTrue(close(m["twr"], e["twr"])); self.assertTrue(close(m["mwr"], e["mwr"], D("1e-30")))
        self.assertEqual(m["gain"], dq(e["gain"])); self.assertGreater(m["mwr"], m["twr"])
        self.assertEqual((m["contributions"], m["benefits"]), (D("25000"), D("-28500")))

    def test_aurelia_local(self):
        au = ap.aurelia(CTX)
        self.assertTrue(close(au["AUK"]["twr"], EX["auk"]["twr"])); self.assertTrue(close(au["ACE_EUR"]["twr"], EX["ace_eur"]["twr"]))
        self.assertTrue(close(au["ACE_GBP"]["twr"], EX["ace_gbp"]["twr"]))

    def test_aurelia_currency_effect_is_fx_ratio(self):
        au = ap.aurelia(CTX)
        with decimal.localcontext(ap.CTXD):
            self.assertLess(abs(au["currency_effect"] - (D("1.1950") / D("1.1500") - 1)), D("1e-40"))

    def test_closing_rate_trap_hides_currency(self):
        au = ap.aurelia(CTX)
        self.assertLess(abs(au["closing_rate_trap_twr"] - au["ACE_EUR"]["twr"]), D("1e-40"))

    def test_ace_pinned_to_ch4(self):
        self.assertEqual(ap.aurelia(CTX)["ace_31dec"], D("72800000"))

    def test_group_refused_without_declaration(self):
        with self.assertRaises(ap.CurrencyMismatchError):
            ap.aurelia_group_assets(CTX)
        with self.assertRaises(ap.CurrencyMismatchError):
            ap.aurelia_group_assets(CTX, ap.FxDeclaration(D("1.15"), "x", "2026-03-30"))

    def test_group_with_declaration(self):
        g = ap.aurelia_group_assets(CTX, ap.FxDeclaration(D("1.15"), "SYNTHETIC treasury", "2026-03-31"))
        self.assertTrue(close(g, EX["group_assets"])); self.assertEqual(ap.money(g), "102,065,739.13")

    def test_northbridge_pots(self):
        nb = ap.northbridge(CTX)
        self.assertEqual({m["id"]: m["pot"] for m in nb["members"]}, {k: dq(v) for k, v in EX["nb_pots"].items()})

    def test_northbridge_fund_returns(self):
        nb = ap.northbridge(CTX)
        self.assertEqual(nb["fund_returns"]["GEF"], D("0.05")); self.assertEqual(ap.pct(nb["fund_returns"]["PRF"]), "-0.3333%")

    def test_single_fund_member_twr_equals_unit_price_return(self):
        nb = ap.northbridge(CTX)
        for m in nb["members"][:2]:
            self.assertLess(abs(m["twr"] - D("0.05")), D("1e-40"))

    def test_bonus_member_mwr_below_twr(self):
        m4 = ap.northbridge(CTX)["members"][3]
        self.assertLess(m4["mwr"], m4["twr"])

    def test_northbridge_totals(self):
        nb = ap.northbridge(CTX)
        self.assertEqual(nb["in_transit"], D("450")); self.assertEqual(nb["pots_total"], D("215719.55"))
        self.assertEqual(nb["scheme_total"], D("216169.55"))

    def test_northbridge_funding_ratio_refused(self):
        with self.assertRaises(ap.InapplicableMeasureError):
            ap.northbridge_funding_ratio(CTX)


class Determinism(unittest.TestCase):
    def test_repeatable(self):
        a = ap.performance(ap.load()); b = ap.performance(ap.load())
        self.assertEqual((a.twr_net, a.mwr, a.dietz), (b.twr_net, b.mwr, b.dietz))

    def test_cli_stable(self):
        cmd = [sys.executable, "-W", "error", str(ROOT / "code/ch11_asset_data/asset_performance.py")]
        o1 = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
        o2 = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
        self.assertEqual(o1, o2); self.assertIn("acceptance 10/10", o1)

    def test_oracle_independent(self):
        src = (ROOT / "code/ch11_asset_data/oracle.py").read_text()
        self.assertNotIn("import asset_performance", src); self.assertNotIn("from ch1", src)
        self.assertNotIn("asset_performance as", src)

    def test_fixture_regenerates_identically(self):
        before = (ROOT / "code/ch11_asset_data/fixture_ch11.json").read_text()
        subprocess.run([sys.executable, "-W", "error", str(ROOT / "planning/_make_fixture_ch11.py")], capture_output=True, check=True)
        self.assertEqual((ROOT / "code/ch11_asset_data/fixture_ch11.json").read_text(), before)


class ManuscriptFigures(unittest.TestCase):
    """Figures quoted in Sessions 11.6-11.7 that are derived rather than reported by performance()."""

    def setUp(self):
        self._c = decimal.localcontext(ap.CTXD); self._c.__enter__()
        self.fl = ap.external_flows(CTX).by_date
        self.vals = dict(ap.valuations(CTX))

    def tearDown(self):
        self._c.__exit__(None, None, None)

    def test_toy_fund(self):
        vals = [("2025-03-31", D(100)), ("2025-09-30", D(210)), ("2026-03-31", D(189))]
        f = {"2025-09-30": D(100)}
        t, _ = ap.twr(vals, f)
        self.assertEqual(ap.pct(t), "-1.0000%")
        self.assertEqual(ap.pct(ap.irr(D(100), D(189), f, "2025-03-31", "2026-03-31")), "-7.2940%")
        self.assertEqual(ap.pct(ap.modified_dietz(D(100), D(189), f, "2025-03-31", "2026-03-31")), "-7.3400%")

    def test_timing_identity(self):
        self.assertEqual(PERF.twr_net * PERF.dietz_capital + PERF.timing_effect, PERF.gain)
        self.assertEqual(ap.money(PERF.twr_net * PERF.dietz_capital), "237,207.87")
        self.assertEqual(ap.money(PERF.mwr * PERF.dietz_capital), "231,478.52")
        self.assertEqual(ap.money(PERF.dietz_capital - PERF.v0), "30,453.29")

    def test_split_and_quarters(self):
        subs = PERF.subperiods
        g1 = D(1)
        for s in subs[:9]: g1 *= 1 + s.ret
        g2 = D(1)
        for s in subs[9:]: g2 *= 1 + s.ret
        self.assertEqual((ap.pct(g1 - 1), ap.pct(g2 - 1)), ("5.8443%", "-0.1949%"))
        q, g, out = ["2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31"], D(1), []
        for s in subs:
            g *= 1 + s.ret
            if s.end in q: out.append(ap.pct(g - 1)); g = D(1)
        self.assertEqual(out, ["1.4122%", "1.1017%", "3.5651%", "-0.5150%"])
        dec_true = (1 + subs[8].ret) * (1 + subs[9].ret) - 1
        self.assertEqual(ap.pct(dec_true), "1.0240%")
        v30, v31 = self.vals["2025-11-30"], self.vals["2025-12-31"]
        md = ap.modified_dietz(v30, v31, {"2025-12-15": D(350000), "2025-12-31": D(-3275)}, "2025-11-30", "2025-12-31")
        self.assertEqual(ap.pct(md), "1.0078%")

    def test_misdated_contribution(self):
        exp = {"2025-12-31": ("5.5217%", "5.5202%"), "2025-12-01": ("5.4844%", "5.4826%"), "2026-01-15": ("5.5404%", "5.5392%")}
        for nd, (m, d) in exp.items():
            f = dict(self.fl); a = f.pop("2025-12-15"); f[nd] = f.get(nd, D(0)) + a
            self.assertEqual(ap.pct(ap.irr(PERF.v0, PERF.v1, f, "2025-03-31", "2026-03-31")), m)
            self.assertEqual(ap.pct(ap.modified_dietz(PERF.v0, PERF.v1, f, "2025-03-31", "2026-03-31")), d)

    def test_quarterly_irr_is_annual_rate(self):
        res = []
        for s, e in [("2025-09-30", "2025-12-31"), ("2025-12-31", "2026-03-31")]:
            f = {d_: a_ for d_, a_ in self.fl.items() if s < d_ <= e}
            res.append((ap.pct(ap.irr(self.vals[s], self.vals[e], f, s, e)), ap.pct(ap.modified_dietz(self.vals[s], self.vals[e], f, s, e))))
        self.assertEqual(res, [("14.8048%", "3.5405%"), ("-2.0684%", "-0.5140%")])

    def test_newton_step(self):
        items = [(D(365 - ap.days("2025-03-31", d_)) / 365, a_) for d_, a_ in self.fl.items()]
        r = D("0.055")
        f = PERF.v0 * (1 + r) + sum(a_ * (1 + r) ** e_ for e_, a_ in items) - PERF.v1
        fp = PERF.v0 + sum(a_ * e_ * (1 + r) ** (e_ - 1) for e_, a_ in items)
        self.assertEqual((ap.money(f), ap.money(fp)), ("-74.38", "4,204,755.27"))
        self.assertEqual(ap.pct(r - f / fp), "5.5018%")

    def test_gain_on_opening_and_naive_gap(self):
        self.assertEqual(ap.pct(PERF.gain / PERF.v0), "5.5401%")
        self.assertEqual(ap.pct(PERF.naive - PERF.twr_net), "5.6888%")


if __name__ == "__main__":
    unittest.main()
