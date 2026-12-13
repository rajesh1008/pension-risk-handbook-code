"""Tests for Book 03 Developmental Edit findings and all 7 Additional Acceptance Tests."""
from __future__ import annotations

from fractions import Fraction
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

import editorial_verification as ev
from ch25_operating_controls import operating_controls as oc


class TestAcceptanceTest1CaseKey(unittest.TestCase):
    def test_mldb_whole_plan_and_five_member_extract_cannot_silently_aggregate(self):
        whole = ev.CROSS_CHAPTER_POPULATION_MAP["MLDB_WHOLE_PLAN_OPENING"]
        extract = ev.CROSS_CHAPTER_POPULATION_MAP["MLDB_FIVE_MEMBER_EXTRACT"]
        cmp_res = ev.compare_case_keys(whole, extract)
        self.assertFalse(cmp_res["compatible_for_direct_aggregation"])
        self.assertFalse(cmp_res["labelled_comparison_valid"])
        self.assertIn("population_or_extract", cmp_res["undeclared_differences"])

    def test_scope_strip_contains_all_required_fields(self):
        strip = ev.CROSS_CHAPTER_POPULATION_MAP["MLDB_FIVE_MEMBER_EXTRACT"].scope_strip()
        for token in ("Plan:", "Population:", "Period:", "Currency/Unit:", "Basis:", "As-of:", "Known-at:", "Version:", "Status:"):
            self.assertIn(token, strip)
        self.assertIn("5-member teaching extract", strip)


class TestAcceptanceTest2BenefitPaymentAlgebra(unittest.TestCase):
    def test_underfunded_93_106_b5(self):
        res = ev.equal_benefit_payment_check(93, 106, 5)
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["regime"], "UNDERFUNDED")
        self.assertEqual(res["ratio_after"], Fraction(88, 101))
        self.assertEqual(res["ratio_after_pct_2dp"], "87.13")
        self.assertEqual(res["deficit_before"], 13)
        self.assertEqual(res["deficit_after"], 13)
        self.assertTrue(res["identity_exact"])
        self.assertLess(res["delta_direct"], 0)

    def test_exact_funded_surplus_and_denominator_zero(self):
        exact = ev.equal_benefit_payment_check(100, 100, 5)
        self.assertEqual(exact["regime"], "EXACTLY_FUNDED")
        self.assertEqual(exact["delta_direct"], 0)

        surplus = ev.equal_benefit_payment_check(110, 100, 5)
        self.assertEqual(surplus["regime"], "SURPLUS")
        self.assertGreater(surplus["delta_direct"], 0)

        denom_zero = ev.equal_benefit_payment_check(10, 10, 10)
        self.assertEqual(denom_zero["status"], "INVALID_OR_ZERO_POST_DENOMINATOR")

        zero_l = ev.equal_benefit_payment_check(5, 0, 0)
        self.assertEqual(zero_l["status"], "UNAVAILABLE_ZERO_OR_NEGATIVE_DENOMINATOR")


class TestAcceptanceTest3GroupRatioIdentity(unittest.TestCase):
    def test_three_required_examples_and_method_audit(self):
        # 1. Book example: 90/100 and 5/10 -> 70.00% vs 86.36%
        c1 = ev.group_ratio_covariance_identity([(90, 100), (5, 10)])
        self.assertEqual(c1["r_simple"], Fraction(7, 10))
        self.assertEqual(c1["r_group"], Fraction(95, 110))
        self.assertEqual(c1["r_simple_pct"], "70.00%")
        self.assertEqual(c1["r_group_pct"], "86.36%")
        self.assertFalse(c1["coincident_match"])
        self.assertFalse(ev.method_audit_group_ratio("SIMPLE_AVERAGE", [(90, 100), (5, 10)])["audit_passed"])

        # 2. Unequal obligations, equal ratios: 90/100 and 9/10 -> 90.00% vs 90.00%
        c2 = ev.group_ratio_covariance_identity([(90, 100), (9, 10)])
        self.assertEqual(c2["r_simple"], Fraction(9, 10))
        self.assertEqual(c2["r_group"], Fraction(99, 110))
        self.assertTrue(c2["coincident_match"])
        self.assertFalse(c2["obligations_equal"])
        a2 = ev.method_audit_group_ratio("SIMPLE_AVERAGE", [(90, 100), (9, 10)])
        self.assertFalse(a2["audit_passed"])
        self.assertEqual(a2["code"], "INVALID_METHOD_COINCIDENTAL_MATCH")

        # 3. Three unequal plans, different ratios, zero covariance: 8/10, 20/20, 24/30 -> 86.67% vs 52/60
        c3 = ev.group_ratio_covariance_identity([(8, 10), (20, 20), (24, 30)])
        self.assertEqual(c3["r_simple"], Fraction(13, 15))
        self.assertEqual(c3["r_group"], Fraction(52, 60))
        self.assertEqual(c3["cov_pop_l_r"], 0)
        self.assertTrue(c3["coincident_match"])
        a3 = ev.method_audit_group_ratio("SIMPLE_AVERAGE", [(8, 10), (20, 20), (24, 30)])
        self.assertFalse(a3["audit_passed"])
        self.assertEqual(a3["code"], "INVALID_METHOD_COINCIDENTAL_MATCH")

        # Valid method passes
        self.assertTrue(ev.method_audit_group_ratio("SUM_AMOUNTS_THEN_DIVIDE", [(8, 10), (20, 20), (24, 30)])["audit_passed"])


class TestFinding2OpeningTwoBridges(unittest.TestCase):
    def test_two_bridges_same_endpoints_and_receivable(self):
        b = ev.opening_asset_bridges()
        self.assertEqual(b["bridge_no_flow"]["implied_investment_gain"], 3)
        self.assertEqual(b["bridge_with_4m_end_contrib"]["implied_investment_gain"], -1)
        self.assertEqual(b["valuation_assets_open"], Fraction(904, 10))


class TestFinding4StrictPACurveAndLateValuation(unittest.TestCase):
    def test_pa_curve_strict_suppression(self):
        sup = ev.strict_pa_curve_dependency_check(["PA_CURVE"], "PA.EST.CONTRIB_PP")
        self.assertEqual(sup["status"], "SUPPRESS_DEPENDENT_ATTRIBUTION")
        rec = ev.strict_pa_curve_dependency_check(["PA_CURVE"], "PA.EST.CONTRIB_PP", recomputed_without_curve=True)
        self.assertEqual(rec["status"], "ALLOW_SEPARATELY_LABELLED_RECOMPUTATION")
        hist = ev.strict_pa_curve_dependency_check(["PA_CURVE"], "PA.EST.CONTRIB_PP", historical_signed_date="2026-04-02")
        self.assertEqual(hist["status"], "ALLOW_HISTORICAL_WITH_DATE")

    def test_late_valuation_four_facts(self):
        lv = ev.verify_late_valuation_chain()
        self.assertEqual(lv["fact_1_original_reduction"], "755176.74")
        self.assertEqual(lv["fact_2_revised_reduction"], "742876.74")
        self.assertEqual(lv["fact_3_nav_change"], "-12300.00")
        self.assertEqual(lv["fact_4_rev05_discount_pp"], "7.212293")
        self.assertEqual(lv["fact_4_rev05_contributions_pp"], "9.685193")
        self.assertEqual(lv["fact_4_rev05_total_improvement_pp"], "14.492542")
        self.assertEqual(lv["fact_4_rev05_remaining_drivers_pp"], "-2.404944")
        self.assertFalse(lv["two_named_shares_equal_total"])


class TestAcceptanceTest5StrictPeriodChecker(unittest.TestCase):
    def test_rev08_historical_blind_spot_and_ngs11_fix(self):
        ctx25 = oc.load()
        rev08 = ctx25["_rev"]["REV-08"]
        orig_text = rev08["original"]["text"]
        corr_text = rev08["corrected"]["text"]

        # Historical quarter wording fails NGS-1.1 against annual 2025-04-01..2026-03-31
        r_orig = ev.check_period_boundaries_ngs11(orig_text, "2025-04-01", "2026-03-31", "YEAR")
        self.assertEqual(r_orig["verdict"], "FAIL")
        self.assertEqual(r_orig["code"], "PERIOD_TYPE_MISMATCH")

        # Corrected year wording passes NGS-1.1
        r_corr = ev.check_period_boundaries_ngs11(corr_text, "2025-04-01", "2026-03-31", "YEAR")
        self.assertEqual(r_corr["verdict"], "PASS")

    def test_quarter_stub_53week_ambiguous_future_and_citation(self):
        # Valid quarter with citation containing a year and a future review date
        q_txt = (
            "In the quarter to 31 March 2026 (under IAS 19, issued 2022), the deficit grew by £120,000. "
            "The next annual review is scheduled for Q3 2026."
        )
        self.assertEqual(
            ev.check_period_boundaries_ngs11(q_txt, "2026-01-01", "2026-03-31", "QUARTER")["verdict"],
            "PASS",
        )
        # Stub period
        self.assertEqual(
            ev.check_period_boundaries_ngs11("Over the 7-month stub period to 31 October 2026, assets fell.", "2026-04-01", "2026-10-31", "STUB")["verdict"],
            "PASS",
        )
        # 53-week fiscal year
        self.assertEqual(
            ev.check_period_boundaries_ngs11("In the 53-week fiscal year to 4 April 2026, funding rose.", "2025-03-31", "2026-04-04", "WEEK_53")["verdict"],
            "PASS",
        )
        # Ambiguous wording abstains
        self.assertEqual(
            ev.check_period_boundaries_ngs11("Over the recent period, funding improved.", "2025-04-01", "2026-03-31", "YEAR")["verdict"],
            "ABSTAIN",
        )
        # Future quarter review language inside an annual note must NOT trigger failure
        y_txt = "In the year to 31 March 2026, funding improved. The next quarterly review will examine the hedge."
        self.assertEqual(
            ev.check_period_boundaries_ngs11(y_txt, "2025-04-01", "2026-03-31", "YEAR")["verdict"],
            "PASS",
        )


if __name__ == "__main__":
    unittest.main()
