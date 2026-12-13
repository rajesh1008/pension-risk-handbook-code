"""Tests for the Chapter 7 benefit cash-flow schedule lab (fixture CH7-1.0.0)."""
import copy
import json
import random
import subprocess
import sys
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from ch07_benefit_schedule import benefit_schedule as bs  # noqa: E402
from ch07_benefit_schedule import oracle  # noqa: E402

FX = bs.load_fixture()
EX = oracle.expected()
EARNED = bs.build_schedule(FX, "EARNED")
PROJ = bs.build_schedule(FX, "PROJECTED")


class OracleAgreement(unittest.TestCase):
    def _cmp(self, sched, ex):
        r = sched["reconciliation"]
        for c in bs.COHORTS:
            e = ex["cohorts"][c]
            self.assertEqual(r["counts"][c], e["members"])
            self.assertEqual(r["accrued_pa"][c], e["accrued_pa"])
            self.assertEqual(r["pension_at_commencement"][c], e["p0"])
            self.assertEqual(r["cohort_totals"][c], e["total"])
            self.assertEqual(r["member_years"][c], e["member_years"])
        self.assertEqual(r["grand_total"], ex["grand_total"])
        self.assertEqual(sched["horizon"], ex["horizon"])

    def test_earned_basis(self):
        self._cmp(EARNED, EX["earned"])

    def test_projected_basis(self):
        self._cmp(PROJ, EX["projected"])

    def test_per_member_commencement_and_totals(self):
        for sched, ex in ((EARNED, EX["earned"]), (PROJ, EX["projected"])):
            for tok, c in sched["commencement"].items():
                e = ex["per_member"][tok]
                self.assertEqual(c["first_plan_year"], e["first_plan_year"], tok)
                self.assertEqual(c["pension_at_commencement"], e["p0"], tok)
                self.assertEqual(sum(sched["member_rows"][tok].values()), e["total"], tok)
                self.assertEqual(len(sched["member_rows"][tok]), e["payments"], tok)

    def test_segments_match(self):
        for tok, c in EARNED["commencement"].items():
            e = EX["earned"]["per_member"][tok]["segs"]
            self.assertEqual({k: v for k, v in c["segments"].items() if v}, {k: v for k, v in e.items() if v}, tok)

    def test_year_one_retired(self):
        self.assertEqual(EARNED["by_cohort"]["RETIRED"][1], EX["earned"]["cohorts"]["RETIRED"]["year1"])

    def test_mldb(self):
        m = bs.mercia_mldb(FX)
        self.assertEqual(m["reconciliation"]["grand_total"], EX["mldb"]["grand_total"])
        for c in bs.COHORTS:
            self.assertEqual(m["reconciliation"]["pension_at_commencement"][c], EX["mldb"]["cohorts"][c]["p0"])

    def test_auk_panel(self):
        b = bs.vesting_boundary_report(FX)
        for r in b["rows"]:
            e = EX["auk_panel"][r["member_token"]]
            self.assertEqual((r["vested"], r["vested_inclusive"], r["days_after_valuation"], r["vesting_date"]),
                             (e["vested"], e["vested_inclusive"], e["days_after"], e["vesting_date"]))
            self.assertEqual((r["accrued_pa"], r["refund"]), (e["accrued_pa"], e["refund"]))


class Ch06Reconciliation(unittest.TestCase):
    def test_snapshot_matches_live_chapter_6(self):
        r = bs.reconcile_with_ch06(FX)
        self.assertTrue(r["matches"])
        self.assertEqual(r["counts"], {"ACTIVE": 9, "DEFERRED": 6, "RETIRED": 8})
        self.assertEqual({k: int(v) for k, v in r["accrued_pa"].items()},
                         {"ACTIVE": 171300, "DEFERRED": 51300, "RETIRED": 111300, "TOTAL": 333900})
        self.assertEqual(r["live_fixture"], "CH6-1.0.0")

    def test_tampered_snapshot_is_refused(self):
        fx = copy.deepcopy(FX)
        fx["census_snapshot"][0]["own_pension_pa"] += 100
        with self.assertRaises(bs.ReconciliationError):
            bs.reconcile_with_ch06(fx)

    def test_dropped_member_is_refused(self):
        fx = copy.deepcopy(FX)
        fx["census_snapshot"].pop()
        with self.assertRaises(bs.ReconciliationError):
            bs.build_schedule(fx)

    def test_quarantined_members_absent(self):
        toks = set(EARNED["commencement"])
        for q in ("M-1009", "M-1011", "M-1012", "M-1013", "M-1020", "M-1021", "M-1022", "M-1023", "M-1031", "M-1032"):
            self.assertNotIn(q, toks)
        self.assertEqual(len(toks), 23)


class VestingAcceptance(unittest.TestCase):
    """Acceptance challenge: a member whose vesting date falls immediately after the valuation date."""

    def setUp(self):
        self.b = bs.vesting_boundary_report(FX)
        self.rows = {r["member_token"]: r for r in self.b["rows"]}

    def test_day_after_member_not_vested(self):
        r = self.rows["M-3102"]
        self.assertEqual(r["vesting_date"], "2026-04-01")
        self.assertFalse(r["vested"])
        self.assertEqual(r["days_after_valuation"], 1)
        self.assertEqual(r["flag"], "VESTS_DAY_AFTER_VALUATION")
        self.assertEqual(self.b["vests_day_after"], ["M-3102"])

    def test_day_after_member_flagged_convention_sensitive(self):
        self.assertTrue(self.rows["M-3102"]["vested_inclusive"])
        self.assertEqual(self.b["convention_sensitive"], ["M-3102"])

    def test_on_valuation_date_member_vested(self):
        r = self.rows["M-3101"]
        self.assertTrue(r["vested"])
        self.assertEqual(r["flag"], "VESTED_ON_VALUATION_DATE")
        self.assertEqual(r["service_at_valuation"], 2)

    def test_two_days_after_member_not_sensitive(self):
        r = self.rows["M-3103"]
        self.assertFalse(r["vested"])
        self.assertFalse(r["vested_inclusive"])
        self.assertEqual(r["flag"], "NOT_VESTED")

    def test_counts_reconcile_no_silent_miscount(self):
        self.assertEqual((self.b["active_members"], self.b["vested"], self.b["not_vested"]), (4, 2, 2))

    def test_measures(self):
        r = self.rows["M-3102"]
        self.assertEqual(r["service_at_valuation"], Fraction(729, 365))
        self.assertEqual(bs.money(r["accrued_pa"]), "898.77")
        self.assertEqual(bs.money(r["refund"]), "3,595.07")
        self.assertEqual(r["vested_measure_pension_pa"], 0)
        self.assertEqual(bs.money(self.b["ongoing_accrued_pa"]), "3,934.93")
        self.assertEqual(bs.money(self.b["vested_pension_pa"]), "1,989.04")
        self.assertEqual(bs.money(self.b["refunds_if_left"]), "7,783.56")

    def test_ongoing_includes_vested_measure_excludes(self):
        self.assertEqual(self.b["ongoing_accrued_pa"] - self.b["vested_pension_pa"],
                         self.rows["M-3102"]["accrued_pa"] + self.rows["M-3103"]["accrued_pa"])

    def test_leap_day_joiner(self):
        r = self.rows["M-3104"]
        self.assertEqual(r["vesting_date"], "2026-03-01")
        self.assertTrue(r["vested"])
        self.assertEqual(bs.add_years(bs._d("2024-02-29"), 2, "FEB_28").isoformat(), "2026-02-28")

    def test_valuation_date_moved_one_day(self):
        v = bs.vesting_status("2024-04-01", "2026-04-01", 2)
        self.assertTrue(v["vested"])
        self.assertEqual(v["flag"], "VESTED_ON_VALUATION_DATE")

    def test_mspa_actives_all_vested_no_flags(self):
        self.assertEqual(len(EARNED["vesting"]), 9)
        self.assertTrue(all(v["vested"] for v in EARNED["vesting"].values()))
        self.assertEqual(EARNED["flags"], [])

    def test_engine_flags_panel_members(self):
        fx = copy.deepcopy(FX)
        ms = []
        for m in fx["aurelia_uk_vesting_panel"]["members"]:
            ms.append({**m, "status_date": None, "own_pension_pa": m["pensionable_salary"] * bs.service_years(bs._d(m["service_start"]), bs._d("2026-03-31")) / 80,
                       "transfer_credit_pa": 0, "transfer_credits": []})
        s = bs.build_schedule(fx, "EARNED", members=ms, plan_id="AUK")
        self.assertEqual({f["member_token"]: f["flag"] for f in s["flags"]},
                         {"M-3101": "VESTED_ON_VALUATION_DATE", "M-3102": "VESTS_DAY_AFTER_VALUATION", "M-3103": "NOT_VESTED"})
        self.assertEqual(s["reconciliation"]["counts"]["ACTIVE"], 4)


class RevaluationAndIndexation(unittest.TestCase):
    def test_deferred_split_at_2009(self):
        c = EARNED["commencement"]["M-1014"]
        self.assertEqual(c["first_plan_year"], 5)
        self.assertEqual(bs.money(c["pension_at_commencement"]), "16,744.11")

    def test_pre_2009_leaver_all_higher(self):
        m = next(x for x in FX["mldb_snapshot"] if x["member_token"] == "M-2001")
        f = bs.revaluation_factors(FX, bs._d(m["status_date"]), bs.npa_date(1964, 65), Fraction(3, 100))
        self.assertEqual(f["S4"], f["S1"])
        f2 = bs.revaluation_factors(FX, bs._d("2009-04-06"), bs.npa_date(1964, 65), Fraction(3, 100))
        self.assertLess(f2["S4"], f2["S1"])

    def test_caps_bite_only_when_cpi_exceeds(self):
        f = bs.revaluation_factors(FX, bs._d("2020-03-31"), bs._d("2030-03-31"), Fraction(2, 100))
        self.assertEqual(f["S4"], f["S1"])
        self.assertEqual(f["S1"], Fraction(102, 100) ** 10)

    def test_complete_years_only(self):
        f = bs.revaluation_factors(FX, bs._d("2010-06-30"), bs._d("2030-03-31"), Fraction(3, 100))
        self.assertEqual(f["_years"], 19)

    def test_pre_1997_segment_never_increases(self):
        rows = EARNED["member_rows"]["M-1024"]
        s1 = EARNED["commencement"]["M-1024"]["segments"]["S1"]
        self.assertGreater(s1, 0)
        c = copy.deepcopy(EARNED["commencement"]["M-1024"])
        c["segments"] = {"S1": s1}
        sched = bs.member_schedule(c, FX)
        self.assertEqual(set(sched.values()), {s1})
        self.assertEqual(len(rows), 14)

    def test_first_increase_prorated(self):
        self.assertEqual(bs.first_increase_months("2026-03-01", bs._d("2026-03-31")), 1)
        self.assertEqual(bs.first_increase_months("2021-12-31", bs._d("2026-03-31")), 12)
        self.assertEqual(bs.first_increase_months("2026-03-02", bs._d("2026-03-31")), 0)

    def test_year_one_bridge(self):
        y = bs.year_one_bridge(EARNED, FX)
        self.assertEqual(y["in_payment_pa"], 111300)
        self.assertEqual(bs.money(y["increase"]), "1,518.27")
        self.assertEqual(bs.money(y["year_1"]), "112,818.27")
        self.assertEqual(y["increase_by_segment"]["S1"], 0)

    def test_transfer_credit_segment_by_received_date(self):
        c = bs._credits_by_segment(next(m for m in FX["census_snapshot"] if m["member_token"] == "M-1003"), bs.segment_table(FX))
        self.assertEqual(c, {"S4": Fraction(1800)})

    def test_segment_days_cover_service(self):
        for m in FX["census_snapshot"]:
            end = m["status_date"] or FX["valuation_date"]
            d = bs.segment_days(bs._d(m["service_start"]), bs._d(end), bs.segment_table(FX))
            self.assertEqual(sum(d.values()), (bs._d(end) - bs._d(m["service_start"])).days)

    def test_six_day_s2_slice(self):
        d = bs.segment_days(bs._d("2005-03-31"), bs._d("2026-03-31"), bs.segment_table(FX))
        self.assertEqual(d["S2"], 6)


class ScheduleReconciliation(unittest.TestCase):
    def test_identities(self):
        r = EARNED["reconciliation"]
        self.assertEqual(r["members"], 23)
        self.assertEqual(sum(EARNED["total"].values()), r["grand_total"])
        self.assertEqual(sum(r["cohort_totals"].values()), r["grand_total"])

    def test_headline_figures(self):
        r = EARNED["reconciliation"]
        self.assertEqual([bs.money(r["pension_at_commencement"][c], 0) for c in bs.COHORTS], ["262,704", "85,458", "111,300"])
        self.assertEqual(bs.money(r["grand_total"], 0), "14,786,232")
        self.assertEqual(bs.money(PROJ["reconciliation"]["grand_total"], 0), "25,051,999")
        self.assertEqual(r["member_years"], {"ACTIVE": 225, "DEFERRED": 150, "RETIRED": 167})

    def test_bands_sum_to_total(self):
        for s in (EARNED, PROJ):
            self.assertEqual(sum(b["TOTAL"] for b in bs.five_year_bands(s)), s["reconciliation"]["grand_total"])

    def test_no_active_payments_before_first_npa(self):
        self.assertTrue(all(EARNED["by_cohort"]["ACTIVE"][y] == 0 for y in range(1, 10)))
        self.assertGreater(EARNED["by_cohort"]["ACTIVE"][10], 0)

    def test_retired_end_after_year_25(self):
        self.assertEqual(max(y for y, a in EARNED["by_cohort"]["RETIRED"].items() if a), 25)

    def test_peak(self):
        self.assertEqual(bs.peak_year(EARNED)[0], 32)
        self.assertEqual(bs.peak_year(PROJ)[0], 34)

    def test_uplift_identity(self):
        r = EARNED["reconciliation"]
        for c in bs.COHORTS:
            self.assertEqual(r["accrued_pa"][c] + r["uplift_to_commencement"][c], r["pension_at_commencement"][c])
        self.assertEqual(r["uplift_to_commencement"]["RETIRED"], 0)


class EarnedVersusFuture(unittest.TestCase):
    def test_layers_sum(self):
        for tok, c in PROJ["commencement"].items():
            if c["status"] == "ACTIVE":
                L = c["layers"]
                self.assertEqual(L["accrued_at_current_salary"] + L["salary_growth_on_past_service"] + L["future_service"]
                                 + L["transfer_credit_revalued"], c["pension_at_commencement"], tok)

    def test_future_accrual_change_touches_actives_only(self):
        x = bs.rule_change_impact(FX, "future_accrual_80ths")
        self.assertLess(x["delta"]["ACTIVE"], 0)
        self.assertEqual((x["delta"]["DEFERRED"], x["delta"]["RETIRED"]), (0, 0))

    def test_salary_growth_change_touches_actives_only(self):
        x = bs.rule_change_impact(FX, "salary_growth_zero")
        self.assertEqual((x["delta"]["DEFERRED"], x["delta"]["RETIRED"]), (0, 0))
        self.assertEqual(bs.money(x["delta"]["ACTIVE"], 0), "-8,908,556")

    def test_cpi_change_touches_everyone(self):
        x = bs.rule_change_impact(FX, "cpi_plus_half")
        self.assertTrue(all(v > 0 for v in x["delta"].values()))

    def test_bases_agree_outside_actives(self):
        for c in ("DEFERRED", "RETIRED"):
            self.assertEqual(EARNED["reconciliation"]["cohort_totals"][c], PROJ["reconciliation"]["cohort_totals"][c])

    def test_early_retirement(self):
        e = bs.early_retirement_option(FX, "M-1014", 62)
        self.assertEqual(e["reduction"], Fraction(22, 25))
        self.assertEqual(bs.money(e["early"]), "13,495.40")
        self.assertEqual((e["payments_npa"], e["payments_early"]), (25, 28))


class EdgeCases(unittest.TestCase):
    def test_floats_refused(self):
        with self.assertRaises(TypeError):
            bs._f(0.03)

    def test_deferred_past_npa_raises(self):
        m = copy.deepcopy(next(x for x in FX["census_snapshot"] if x["member_token"] == "M-1014"))
        m["birth_year"] = 1960
        with self.assertRaises(bs.DataBoundaryError):
            bs.commencement(m, FX, FX["plans"]["MSPA"])

    def test_early_retirement_below_minimum(self):
        with self.assertRaises(bs.DataBoundaryError):
            bs.early_retirement_option(FX, "M-1007", 50)

    def test_zero_service_refused(self):
        with self.assertRaises(bs.DataBoundaryError):
            bs.apportion(Fraction(100), {"S1": 0, "S4": 0})

    def test_unknown_basis(self):
        m = next(x for x in FX["census_snapshot"] if x["status"] == "ACTIVE")
        with self.assertRaises(bs.ScheduleError):
            bs.commencement(m, FX, FX["plans"]["MSPA"], "BUYOUT")

    def test_census_own_pension_mismatch(self):
        m = copy.deepcopy(next(x for x in FX["census_snapshot"] if x["member_token"] == "M-1001"))
        m["pensionable_salary"] = 61000
        with self.assertRaises(bs.ReconciliationError):
            bs.commencement(m, FX, FX["plans"]["MSPA"])

    def test_money_rounding(self):
        self.assertEqual(bs.money(Fraction(5, 1000)), "0.01")
        self.assertEqual(bs.money(Fraction(-5, 1000)), "-0.01")
        self.assertEqual(bs.money(Fraction(1234567, 2), 0), "617,284")


class Institutions(unittest.TestCase):
    def test_mldb_no_actives_and_totals(self):
        m = bs.mercia_mldb(FX)
        self.assertEqual(m["reconciliation"]["counts"], {"ACTIVE": 0, "DEFERRED": 3, "RETIRED": 2})
        self.assertEqual(bs.money(m["reconciliation"]["grand_total"], 0), "1,821,605")

    def test_ace_restatement(self):
        a = bs.aurelia_continental(FX)
        r = a["rows"][0]
        self.assertFalse(r["at_plan_valuation"]["vested"])
        self.assertTrue(r["at_group_date"]["vested"])
        self.assertTrue(r["restatement_needed"])

    def test_ace_cap(self):
        fx = copy.deepcopy(FX)
        fx["aurelia_continental_panel"]["vesting_years"] = 5
        with self.assertRaises(bs.VestingRuleError):
            bs.aurelia_continental(fx)

    def test_northbridge_refuses_schedule(self):
        with self.assertRaises(bs.InapplicableMeasureError):
            bs.northbridge(FX)

    def test_northbridge_thirty_days(self):
        rows = {r["member_token"]: r for r in bs.northbridge(FX, "qualifying_service")["rows"]}
        self.assertFalse(rows["M-5101"]["qualified"])
        self.assertTrue(rows["M-5101"]["convention_sensitive"])
        self.assertTrue(rows["M-5102"]["qualified"])


class PlantedBugs(unittest.TestCase):
    def test_calendar_year_vesting_miscounts(self):
        panel = FX["aurelia_uk_vesting_panel"]["members"]
        naive = sum(bs.vested_by_calendar_year(m["service_start"], "2026-03-31", 2) for m in panel)
        self.assertEqual(naive, 4)
        self.assertEqual(bs.vesting_boundary_report(FX)["vested"], 2)

    def test_single_cap_overstates(self):
        sc = sum(bs.revalue_single_cap(FX).values())
        self.assertEqual(sc, EX["bug_single_cap_deferred_p0"])
        self.assertEqual(bs.money(sc - EARNED["reconciliation"]["pension_at_commencement"]["DEFERRED"]), "3,197.50")

    def test_full_first_increase_overstates(self):
        diff = bs.first_increase_full(FX) - EARNED["by_cohort"]["RETIRED"][1]
        self.assertEqual(diff, EX["bug_first_increase_excess"])
        self.assertEqual(bs.money(diff), "269.40")


class DeterminismAndAudit(unittest.TestCase):
    def test_same_digest_twice(self):
        self.assertEqual(bs.build_schedule(FX)["trail"].digest(), EARNED["trail"].digest())

    def test_member_order_irrelevant(self):
        for seed in (707, 2026, 31):
            fx = copy.deepcopy(FX)
            random.Random(seed).shuffle(fx["census_snapshot"])
            s = bs.build_schedule(fx)
            self.assertEqual(s["trail"].digest(), EARNED["trail"].digest())
            self.assertEqual(s["total"], EARNED["total"])

    def test_trail_verifies_and_detects_tamper(self):
        t = bs.build_schedule(FX)["trail"]
        self.assertTrue(t.verify())
        t._e[3]["detail"] = {"tampered": True}
        self.assertFalse(t.verify())

    def test_trail_has_every_member(self):
        steps = {(e["member"], e["step"].split("_")[0]) for e in EARNED["trail"].entries}
        for tok in EARNED["commencement"]:
            self.assertIn((tok, "SCHEDULE"), steps)
            self.assertIn((tok, "COMMENCEMENT"), steps)
        self.assertEqual(len(EARNED["trail"].entries), 23 * 2 + 9)

    def test_fixture_not_mutated(self):
        before = json.dumps(FX, sort_keys=True)
        bs.build_schedule(FX, "PROJECTED")
        bs.rule_change_impact(FX, "cpi_plus_half")
        self.assertEqual(json.dumps(FX, sort_keys=True), before)


class MonthlyPayroll(unittest.TestCase):
    """The monthly schedule promised in ch01-s02: Priya's instalments, payroll dates and timing value."""

    def test_moved_dates_match_oracle(self):
        got = {x["nominal"]: x["paid"] for x in bs.payroll_dates(FX) if x["moved"]}
        self.assertEqual(got, EX["priya"]["moved"])
        self.assertEqual(len(got), 13)

    def test_named_dates(self):
        p = {x["nominal"]: x for x in bs.payroll_dates(FX)}
        self.assertEqual(p["2026-08-01"]["paid"], "2026-07-31")
        self.assertEqual(p["2027-01-01"]["paid"], "2026-12-31")
        self.assertEqual(p["2029-04-01"]["paid"], "2029-03-29")
        self.assertEqual(p["2026-09-01"]["paid"], "2026-09-01")
        self.assertEqual(sum(x["amount"] for x in p.values()), 36000)

    def test_timing_value(self):
        m = bs.monthly_vs_annual(FX)
        self.assertEqual((m["annual_pv"], m["monthly_pv"]), (EX["priya"]["annual_pv"], EX["priya"]["monthly_pv"]))
        self.assertEqual(str(m["annual_pv"]), "32678.98")
        self.assertEqual(str(m["monthly_pv"]), "33421.27")
        self.assertEqual(m["undiscounted_annual"], m["undiscounted_monthly"])


class FixtureAndCLI(unittest.TestCase):
    def test_fixture_identity(self):
        self.assertEqual(FX["fixture_id"], "CH7-1.0.0")
        self.assertEqual(FX["consumes"]["fixture"], "CH6-1.0.0")
        self.assertEqual(len(FX["census_snapshot"]), 23)

    def test_no_pii_fields(self):
        banned = {"name", "date_of_birth", "ni_number", "postcode", "email", "address"}
        for m in FX["census_snapshot"] + FX["mldb_snapshot"]:
            self.assertFalse(banned & set(m))

    def test_cli(self):
        out = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch07_benefit_schedule/benefit_schedule.py")],
                             capture_output=True, text=True, check=True).stdout
        self.assertIn("members 23 = 9 active + 6 deferred + 8 retired", out)
        self.assertIn("14,786,232", out)
        self.assertIn("vests day after: ['M-3102']", out)


if __name__ == "__main__":
    unittest.main()
