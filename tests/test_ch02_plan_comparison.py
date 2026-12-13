"""Tests for the Chapter 2 plan comparison lab (fixture CH2-1.0.0)."""
import json
import random
import subprocess
import sys
import unittest
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from ch02_plan_comparison import oracle  # noqa: E402
from ch02_plan_comparison import plan_comparison as pc  # noqa: E402

FX = pc.load_fixture()


def p(x) -> str:
    return str(pc.money(x))


class HandTrace(unittest.TestCase):
    """Numbers quoted in Sessions 2.1-2.3."""

    def test_contributions_and_baseline_path(self):
        emp = pc.employee_from(FX)
        c = pc.contributions(emp, Decimal("0.10"))
        self.assertEqual([p(x) for x in c], ["4000.00", "4200.00", "4400.00", "4600.00", "4800.00"])
        path = pc.accumulate(c, [Decimal("0.05")] * 5)
        self.assertEqual([p(x) for x in path], ["4000.00", "8400.00", "13220.00", "18481.00", "24205.05"])

    def test_db_pension_and_cost(self):
        s = pc.run_scenario(FX, "baseline")
        self.assertEqual(p(s.db_pension), "1200.00")
        self.assertEqual(p(s.db_cost), "24000.00")
        self.assertEqual(p(s.db_surplus), "205.05")
        self.assertEqual(p(s.dc_pension), "1210.25")

    def test_shocks(self):
        exp = {"up": ("25632.91", "1632.91"), "down": ("21176.24", "-2823.76"),
               "early_good": ("21027.00", "-2973.00"), "late_good": ("25602.10", "1602.10"),
               "volatile": ("21693.75", "-2306.25")}
        for name, (pot, surplus) in exp.items():
            s = pc.run_scenario(FX, name)
            self.assertEqual((p(s.dc_balance), p(s.db_surplus)), (pot, surplus), name)

    def test_sequence_risk_same_product_different_pot(self):
        a = [Decimal(x) for x in FX["return_scenarios"]["early_good"]]
        b = [Decimal(x) for x in FX["return_scenarios"]["late_good"]]
        prod = lambda rs: Fraction(1).__mul__(1) if not rs else eval("*".join(f"(1+Fraction('{r}'))" for r in rs))
        self.assertEqual(prod(a), prod(b))
        self.assertEqual(p(pc.run_scenario(FX, "late_good").dc_balance - pc.run_scenario(FX, "early_good").dc_balance),
                         "4575.10")


class OracleAgreement(unittest.TestCase):
    def test_every_scenario_to_the_penny(self):
        for name in FX["return_scenarios"]:
            s, o = pc.run_scenario(FX, name), oracle.tiny(FX, name)
            self.assertEqual(p(s.dc_balance), oracle.pence(o["pot"]), name)
            self.assertEqual(p(s.db_surplus), oracle.pence(o["surplus"]), name)
            self.assertEqual(p(s.dc_pension), oracle.pence(o["dc_pension"]), name)

    def test_annuity_factors(self):
        for n in (0, 1, 20, 25):
            for i in ("0", "0.03", "0.05"):
                self.assertAlmostEqual(float(pc.annuity_factor(n, Decimal(i))), float(oracle.af(n, Fraction(i))), places=10)

    def test_longevity_costs(self):
        for i in ("0", "0.03"):
            for n in (20, 25):
                s = pc.run_scenario(FX, "baseline", payment_years=n, annuity_rate=Decimal(i))
                self.assertEqual(p(s.db_cost), oracle.pence(oracle.tiny(FX, "baseline", n, Fraction(i))["db_cost"]))

    def test_hybrid_both_readings(self):
        emp = pc.employee_from(FX)
        c = pc.contributions(emp, Decimal("0.10"))
        for name in FX["return_scenarios"]:
            r = [Decimal(x) for x in FX["return_scenarios"][name]]
            for rd in ("ANNUAL_RATCHET", "MATURITY_UNDERPIN"):
                h, o = pc.cash_balance(c, r, Decimal("0.02"), rd), oracle.hybrid(FX, name, rd)
                self.assertEqual(p(h.sponsor_shortfall), oracle.pence(o["shortfall"]), (name, rd))
                self.assertEqual(p(h.guaranteed_balance), oracle.pence(o["guaranteed"]), (name, rd))

    def test_northbridge_all_dates(self):
        for d in FX["northbridge"]["as_of_dates"]:
            rep, o = pc.contribution_timeliness(FX["northbridge"], d), oracle.northbridge(FX, d)
            self.assertEqual({m.member_id: m.status for m in rep.members}, o["status"], d)
            self.assertEqual(p(rep.suspense_balance), oracle.pence(o["suspense"]))
            self.assertEqual(p(rep.total_received_allocated), oracle.pence(o["allocated"]))
            self.assertEqual(p(rep.total_only_difference), oracle.pence(o["total_only_difference"]))

    def test_random_sequences_agree(self):
        rng = random.Random(20261212)
        for _ in range(200):
            r = [Decimal(rng.randint(-30, 35)) / 100 for _ in range(5)]
            s = pc.run_scenario(FX, "baseline", returns=r)
            emp = pc.employee_from(FX)
            c = [Fraction(str(x)) for x in pc.contributions(emp, Decimal("0.10"))]
            self.assertEqual(p(s.dc_balance), oracle.pence(oracle.fv(c, [Fraction(str(x)) for x in r])))


class VarianceAbsorption(unittest.TestCase):
    def test_named_scenarios(self):
        base = pc.run_scenario(FX, "baseline")
        for name in FX["return_scenarios"]:
            a = pc.absorption(base, pc.run_scenario(FX, name))
            self.assertEqual(a.dc_member, a.shock_value)     # DC: member takes all of it
            self.assertEqual(a.db_sponsor, a.shock_value)    # DB: sponsor takes all of it
            self.assertEqual((a.db_member, a.dc_sponsor), (0, 0))

    def test_property_random_returns(self):
        rng = random.Random(7)
        base = pc.run_scenario(FX, "baseline")
        for _ in range(300):
            r = [Decimal(rng.randint(-40, 40)) / 100 for _ in range(5)]
            a = pc.absorption(base, pc.run_scenario(FX, "x", returns=r))
            self.assertEqual(a.dc_member + a.dc_sponsor, a.shock_value)
            self.assertEqual(a.db_member + a.db_sponsor, a.shock_value)
            self.assertEqual(a.db_member, 0)

    def test_absorption_refuses_longevity_mix(self):
        base = pc.run_scenario(FX, "baseline")
        with self.assertRaises(ValueError):
            pc.absorption(base, pc.run_scenario(FX, "baseline", payment_years=25))

    def test_longevity_zero_rate(self):
        a = pc.longevity_absorption(FX)
        self.assertEqual(p(a.db_sponsor), "-6000.00")
        self.assertEqual(p(a.dc_member), "-6051.26")
        self.assertEqual(a.db_member, 0)
        d = pc.drawdown(pc.run_scenario(FX, "baseline").dc_balance, 20, 25)
        self.assertEqual((d.years_funded, d.unfunded_years), (20, 5))
        self.assertEqual(p(pc.run_scenario(FX, "baseline").dc_balance / 25), "968.20")

    def test_discounting_softens_longevity(self):
        a0, a3 = pc.longevity_absorption(FX), pc.longevity_absorption(FX, Decimal("0.03"))
        self.assertEqual(p(a3.db_sponsor), "-3134.09")
        self.assertLess(abs(a3.db_sponsor), abs(a0.db_sponsor))

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            pc.accumulate([Decimal(1)], [Decimal(0), Decimal(0)])
        with self.assertRaises(ValueError):
            pc.accumulate([Decimal(1)], [Decimal(-1)])
        with self.assertRaises(ValueError):
            pc.annuity_factor(-1, Decimal(0))


class HybridGuaranteeBoundary(unittest.TestCase):
    def setUp(self):
        self.c = pc.contributions(pc.employee_from(FX), Decimal("0.10"))

    def test_returns_at_floor_give_zero_shortfall(self):
        for rd in ("ANNUAL_RATCHET", "MATURITY_UNDERPIN"):
            h = pc.cash_balance(self.c, [Decimal("0.02")] * 5, Decimal("0.02"), rd)
            self.assertEqual(h.sponsor_shortfall, 0)
            self.assertEqual(h.guarantee_coverage, 1)

    def test_just_below_floor_gives_positive_shortfall(self):
        h = pc.cash_balance(self.c, [Decimal("0.0199")] * 5, Decimal("0.02"), "ANNUAL_RATCHET")
        self.assertGreater(h.sponsor_shortfall, 0)
        self.assertLess(h.sponsor_shortfall, Decimal("10"))

    def test_ratchet_never_below_underpin_property(self):
        rng = random.Random(11)
        for _ in range(300):
            r = [Decimal(rng.randint(-30, 30)) / 100 for _ in range(5)]
            ra = pc.cash_balance(self.c, r, Decimal("0.02"), "ANNUAL_RATCHET")
            un = pc.cash_balance(self.c, r, Decimal("0.02"), "MATURITY_UNDERPIN")
            self.assertGreaterEqual(ra.guaranteed_balance, un.guaranteed_balance)
            self.assertGreaterEqual(un.sponsor_shortfall, 0)
            if all(x >= Decimal("0.02") for x in r[1:]):
                self.assertEqual(ra.sponsor_shortfall, 0)

    def test_readings_diverge_in_early_good(self):
        r = [Decimal(x) for x in FX["return_scenarios"]["early_good"]]
        ra = pc.cash_balance(self.c, r, Decimal("0.02"), "ANNUAL_RATCHET")
        un = pc.cash_balance(self.c, r, Decimal("0.02"), "MATURITY_UNDERPIN")
        self.assertEqual((p(ra.sponsor_shortfall), p(un.sponsor_shortfall)), ("2437.57", "1829.56"))

    def test_unknown_reading_requires_interpretation(self):
        with self.assertRaises(pc.InterpretationRequired):
            pc.cash_balance(self.c, [Decimal("0.05")] * 5, Decimal("0.02"), "WHATEVER_THE_BOOKLET_SAYS")


class Classification(unittest.TestCase):
    def test_categories(self):
        T = pc.PlanTerms
        self.assertEqual(pc.classify(T("TINY-DB", "formula")).category, "DB")
        self.assertEqual(pc.classify(T("TINY-DC", "account_actual_returns", sponsor_must_fund_shortfall=False,
                                       contribution_rate=Decimal("0.10"))).category, "DC")
        cb = T("TINY-CB", "account_credited", sponsor_return_guarantee=Decimal("0.02"), contribution_rate=Decimal("0.10"))
        self.assertEqual(pc.classify(cb).category, "HYBRID_SPONSOR_RISK")
        self.assertTrue(pc.classify(cb).funded_ratio_applicable)
        self.assertEqual(pc.classify(T("X", "account_credited")).category, "INTERPRETATION_REQUIRED")
        self.assertEqual(pc.classify(T("CDC", "account_actual_returns",
                                       collective_pooling_with_benefit_adjustment=True)).category,
                         "INTERPRETATION_REQUIRED")

    def test_planted_failure_is_caught(self):
        cb = pc.PlanTerms("TINY-CB", "account_credited", sponsor_return_guarantee=Decimal("0.02"),
                          contribution_rate=Decimal("0.10"))
        naive, good = pc.classify_naive(cb), pc.classify(cb)
        self.assertEqual(naive.category, "DC")           # the defect
        self.assertNotEqual(naive.category, good.category)
        # consequence: naive pack would report zero sponsor exposure in the 'down' scenario
        h = pc.cash_balance(pc.contributions(pc.employee_from(FX), Decimal("0.10")),
                            [Decimal(x) for x in FX["return_scenarios"]["down"]], Decimal("0.02"), "ANNUAL_RATCHET")
        self.assertEqual(p(h.sponsor_shortfall), "1680.32")

    def test_oracle_measure_table_matches_classifier(self):
        for cat in ("DB", "HYBRID_SPONSOR_RISK", "DC"):
            plan = {"DB": pc.PlanTerms("a", "formula"),
                    "HYBRID_SPONSOR_RISK": pc.PlanTerms("b", "account_credited", sponsor_return_guarantee=Decimal("0.02")),
                    "DC": pc.PlanTerms("c", "account_actual_returns", sponsor_must_fund_shortfall=False)}[cat]
            self.assertEqual(pc.classify(plan).funded_ratio_applicable, oracle.funded_ratio_allowed(cat))


class NorthbridgeAcceptance(unittest.TestCase):
    nb = FX["northbridge"]

    def test_funded_ratio_rejected_with_code(self):
        with self.assertRaises(pc.FundedRatioInapplicableError) as cm:
            pc.funded_ratio("NB-DC", "DC", Decimal("462000"), Decimal("462000"))
        self.assertEqual(cm.exception.code, "DB_MEASURE_ON_DC_PLAN")

    def test_structured_rejection_names_replacements(self):
        r = pc.northbridge_pack(FX)["funded_ratio"]
        self.assertEqual((r["status"], r["code"]), ("REJECTED", "DB_MEASURE_ON_DC_PLAN"))
        self.assertEqual(len(r["replacement_measures"]), 3)
        self.assertNotIn("funded_ratio", r)

    def test_db_ratio_still_works_for_mercia(self):
        self.assertEqual(pc.funded_ratio_request("MLDB", "DB", Decimal(93), Decimal(106))["funded_ratio"], "87.74")
        self.assertEqual(pc.funded_ratio_request("MLDB", "DB", Decimal(93), None)["status"], "HELD")

    def test_member_statuses_31_july(self):
        rep = pc.contribution_timeliness(self.nb, "2026-07-31")
        st = {m.member_id: m.status for m in rep.members}
        self.assertEqual(st["M002"], "OVERPAID")
        self.assertEqual(st["M005"], "UNDERPAID")
        self.assertEqual(st["M004"], "MISSING")
        self.assertEqual(st["M007"], "MISSING")
        self.assertEqual(rep.on_time_count, 6)
        self.assertEqual((p(rep.total_due), p(rep.suspense_balance)), ("4200.00", "384.00"))

    def test_total_only_check_is_fooled_on_5_august(self):
        self.assertEqual(pc.reconcile_total_only(self.nb, "2026-08-05"), "RECONCILED")   # planted failure
        rep = pc.contribution_timeliness(self.nb, "2026-08-05")
        bad = [m.member_id for m in rep.members if m.status not in ("ON_TIME", "LATE_PAID")]
        self.assertEqual(bad, ["M002", "M005", "M007"])
        self.assertEqual([m.days_late for m in rep.members if m.member_id == "M004"], [14])

    def test_ninety_day_review_flags(self):
        rep = pc.contribution_timeliness(self.nb, "2026-10-20")
        flagged = sorted(f.split(":")[0] for f in rep.flags if "outstanding" in f)
        self.assertEqual(flagged, ["M005", "M007"])
        early = pc.contribution_timeliness(self.nb, "2026-10-19")
        self.assertFalse([f for f in early.flags if "outstanding" in f])

    def test_not_yet_due_before_due_date(self):
        rep = pc.contribution_timeliness(self.nb, "2026-07-21")
        self.assertIn("NOT_YET_DUE", {m.status for m in rep.members})
        self.assertEqual(rep.suspense_balance, 0)

    def test_investment_report_suppresses_small_cells(self):
        rows = {r["fund"]: r for r in pc.investment_report(self.nb)}
        self.assertEqual(rows["DEF"]["members"], 7)
        self.assertEqual(rows["DEF"]["assets"], "276800.00")
        self.assertEqual(rows["DEF"]["net_return_q_pct"], "2.025")
        self.assertEqual(rows["DEF"]["net_minus_objective_bp"], "22.5")
        self.assertEqual((rows["EQ"]["members"], rows["EQ"]["assets"]), ("<5", "suppressed"))
        self.assertEqual(rows["CASH"]["assets"], "suppressed")


class InstitutionalTransfer(unittest.TestCase):
    def test_three_settings(self):
        t = pc.institutional_transfer(FX)
        self.assertEqual(t["Mercia Clearing Bank"]["measure"]["funded_ratio"], "87.74")
        self.assertEqual(t["Aurelia Holdings"]["per_member_shortfall_eur"], "1680.32")
        self.assertEqual(t["Aurelia Holdings"]["cohort_400_shortfall_eur"], "672129.28")
        self.assertEqual(t["Aurelia Holdings"]["guarantee_coverage_pct"], "92.65")
        self.assertEqual(t["Northbridge Retail Bank"]["measure"]["code"], "DB_MEASURE_ON_DC_PLAN")


class CommandLine(unittest.TestCase):
    def test_cli_runs_without_warnings(self):
        for script in ("plan_comparison.py", "oracle.py"):
            out = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code" / "ch02_plan_comparison" / script)],
                                 capture_output=True, text=True, check=True)
            self.assertEqual(out.stderr, "")
        js = subprocess.run([sys.executable, str(ROOT / "code" / "ch02_plan_comparison" / "plan_comparison.py"), "--json"],
                            capture_output=True, text=True, check=True)
        data = json.loads(js.stdout)
        self.assertEqual(data["fixture_version"], "CH2-1.0.0")

    def test_pins_ch02_headline_figures(self):
        out_lab = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code" / "ch02_plan_comparison" / "plan_comparison.py")],
                                 capture_output=True, text=True, check=True).stdout
        self.assertIn("cover 100.00%", out_lab)
        self.assertIn("shortfall 101.64", out_lab)
        out_orc = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code" / "ch02_plan_comparison" / "oracle.py")],
                                 capture_output=True, text=True, check=True).stdout
        self.assertIn("-420.00", out_orc)


if __name__ == "__main__":
    unittest.main()
