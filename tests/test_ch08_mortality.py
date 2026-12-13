"""Tests for the Chapter 8 mortality and longevity lab (fixture CH8-1.0.0)."""
import copy
import json
import random
import subprocess
import sys
import unittest
import decimal
from decimal import Decimal as D
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from ch08_mortality import mortality_engine as me  # noqa: E402
from ch08_mortality import oracle  # noqa: E402

FX = me.load_fixture()
EX = oracle.expected()
BASE = me.survival_weighted_schedule(FX, reconcile=True)
B = me.basis(FX)
TOL = D("1e-20")


class Base(unittest.TestCase):
    def setUp(self):
        decimal.setcontext(decimal.Context(prec=50))  # the lab's working precision, for test-side arithmetic


def c2(x):
    return x.quantize(D("0.01"))


class OracleAgreement(Base):
    def test_pv_by_cohort(self):
        for k in me.COHORTS + ("SPOUSE",):
            self.assertLess(abs(BASE["pv"][k] - EX["base"]["pv"][k]), TOL, k)

    def test_pv_total_and_undiscounted(self):
        self.assertEqual(c2(BASE["pv_total"]), c2(EX["base"]["pv_total"]))
        self.assertEqual(c2(BASE["undiscounted_total"]), c2(EX["base"]["undiscounted_total"]))
        self.assertEqual(me.money(BASE["pv_total"]), "5,185,701.13")
        self.assertEqual(me.money(BASE["undiscounted_total"]), "18,081,004.00")

    def test_survival_curve_matches_life_table_ratio(self):
        s = me.survival_curve(B, 65)
        o = oracle.tpx(65)
        for t in range(len(s)):
            self.assertLess(abs(s[t] - o[t]), D("1e-25"))

    def test_life_expectancy_period_and_cohort(self):
        for t in ("SYN-M26", "SYN-F26", "SYN-U26"):
            per = me.life_expectancy(me.basis(FX, table=t, generational=False), 65)["complete"]
            coh = me.life_expectancy(me.basis(FX, table=t), 65)["complete"]
            self.assertLess(abs(per - EX["e65"][t]["period"]), D("1e-25"))
            self.assertLess(abs(coh - EX["e65"][t]["cohort"]), D("1e-25"))

    def test_shocks_agree(self):
        for r in me.shock_table(FX, BASE):
            self.assertEqual(c2(r["pv"]), c2(EX["shocks"][r["id"]]["pv_total"]), r["id"])
            self.assertLess(abs(r["e65"] - EX["shocks"][r["id"]]["e65"]), D("1e-25"))

    def test_no_spouse_and_mldb_agree(self):
        ns = me.survival_weighted_schedule(FX, with_spouse=False)
        self.assertEqual(c2(ns["pv_total"]), c2(EX["no_spouse"]["pv_total"]))
        self.assertEqual(c2(me.mercia_mldb(FX)["pv"]), c2(EX["mldb"]["pv_total"]))

    def test_pv_distribution_mean_identity(self):
        h = next(m for m in FX["handoff"] if m["member_token"] == "M-1024")
        r = me.member_pv_distribution(h, FX, B, D("0.05"))
        o = oracle.pv_distribution(h, D("0.05"))
        self.assertLess(abs(r["mean"] - o["mean"]), D("1e-20"))
        self.assertLess(abs(o["mean"] - o["mean_direct"]), D("1e-20"))
        self.assertLess(abs(r["var"] - o["var"]), D("1e-12"))


class TableRules(Base):
    def test_tables_valid_and_capped(self):
        for t in ("SYN-M26", "SYN-F26", "SYN-U26", "SYN-EU26"):
            q = me.validate_table(FX["tables"][t], 120)
            self.assertEqual(q[119], D(1))
            self.assertEqual(min(q), 16)

    def test_missing_cap_refused(self):
        bad = copy.deepcopy(FX["tables"]["SYN-U26"])
        del bad["q"]["119"]
        with self.assertRaises(me.MortalityTableError):
            me.validate_table(bad, 120)

    def test_cap_not_one_refused(self):
        bad = copy.deepcopy(FX["tables"]["SYN-U26"])
        bad["q"]["119"] = "0.9"
        with self.assertRaises(me.MortalityTableError):
            me.validate_table(bad, 120)

    def test_gap_and_bounds_refused(self):
        bad = copy.deepcopy(FX["tables"]["SYN-U26"])
        del bad["q"]["70"]
        with self.assertRaises(me.MortalityTableError):
            me.validate_table(bad, 120)
        bad = copy.deepcopy(FX["tables"]["SYN-U26"])
        bad["q"]["70"] = "0"
        with self.assertRaises(me.MortalityTableError):
            me.validate_table(bad, 120)

    def test_floats_refused(self):
        with self.assertRaises(TypeError):
            me.dec(0.5)

    def test_female_lighter_than_male_everywhere(self):
        m, f = FX["tables"]["SYN-M26"]["q"], FX["tables"]["SYN-F26"]["q"]
        for a in range(16, 119):
            self.assertLess(D(f[str(a)]), D(m[str(a)]), a)

    def test_tables_labelled_synthetic(self):
        self.assertIn("SYNTHETIC", FX["tables"]["label"])
        self.assertIn("not S4", FX["tables"]["label"])
        self.assertIn("SYNTHETIC", FX["improvements"]["label"])


class SurvivalArithmetic(Base):
    def test_p_is_one_minus_q(self):
        for a in (35, 65, 90, 118):
            for k in (0, 1, 10):
                self.assertEqual(B.p_rate(a, k), 1 - B.q_rate(a, k))

    def test_tpx_is_product_of_conditional(self):
        s = me.survival_curve(B, 65)
        prod = D(1)
        for t in range(20):
            prod = prod * B.p_rate(65 + t, t)
        self.assertLess(abs(s[20] - prod), D("1e-40"))

    def test_survival_reaches_zero_at_omega(self):
        s = me.survival_curve(B, 65)
        self.assertEqual(len(s), 56)
        self.assertEqual(s[-1], D(0))
        self.assertGreater(s[-2], D(0)) if s[-2] else None

    def test_generational_rate_falls_over_time(self):
        self.assertEqual(f"{B.q_rate(65, 0):.6f}", "0.007343")
        self.assertEqual(f"{B.q_rate(65, 1):.6f}", "0.007233")
        self.assertEqual(f"{B.q_rate(65, 20):.6f}", "0.005427")
        self.assertEqual(B.q_rate(110, 30), B.q_rate(110, 0))

    def test_improvement_taper(self):
        self.assertEqual(B.improvement(85), D("0.015"))
        self.assertEqual(B.improvement(90), D("0.012"))
        self.assertEqual(B.improvement(110), D(0))

    def test_demo_life_values(self):
        s = me.survival_curve(B, 65)
        self.assertEqual(f"{s[10]:.6f}", "0.891706")
        self.assertEqual(f"{s[25]:.6f}", "0.502015")
        self.assertEqual(f"{s[35]:.6f}", "0.126243")

    def test_life_expectancy_values(self):
        rows = {(r["table"], r["age"]): r for r in me.life_expectancy_table(FX)}
        self.assertEqual(f"{rows[('SYN-U26', 65)]['period']:.2f}", "22.11")
        self.assertEqual(f"{rows[('SYN-U26', 65)]['cohort']:.2f}", "23.86")
        self.assertEqual(f"{rows[('SYN-M26', 65)]['period']:.2f}", "20.38")
        self.assertEqual(f"{rows[('SYN-F26', 65)]['cohort']:.2f}", "26.21")
        self.assertEqual(f"{me.cohort_e65_at_retirement(FX, 45):.2f}", "26.07")

    def test_cohort_exceeds_period_with_positive_improvement(self):
        for r in me.life_expectancy_table(FX):
            self.assertGreater(r["cohort"], r["period"])


class AcceptanceChallenge(Base):
    AC = me.acceptance_challenge(FX)

    def test_one_year_equals_cumulative_only_at_t1(self):
        r = {x["t"]: x for x in self.AC["rows"]}
        self.assertEqual(r[1]["one_year_p"], r[1]["cumulative_tpx"])
        for t in (5, 10, 20, 30, 40, 50):
            self.assertGreater(r[t]["one_year_p"], r[t]["cumulative_tpx"])

    def test_late_horizon_overstatement_is_catastrophic(self):
        r = {x["t"]: x for x in self.AC["rows"]}
        self.assertEqual(f"{r[30]['ratio_one_to_cum']:.2f}", "2.90")
        self.assertEqual(f"{r[40]['ratio_one_to_cum']:.2f}", "26.51")
        self.assertGreater(r[50]["ratio_one_to_cum"], 60000)

    def test_pv_and_undiscounted_effects(self):
        self.assertEqual(me.money(self.AC["pv_correct"]), "137,806.58")
        self.assertEqual(me.money(self.AC["pv_one_year"]), "179,053.52")
        self.assertEqual(f"{self.AC['pv_overstatement_pct']:.2f}", "29.93")
        self.assertEqual(me.money(self.AC["undisc_one_year"]), "426,410.76")
        self.assertEqual(f"{self.AC['pv_understatement_pct']:.2f}", "-36.16")

    def test_oracle_agrees(self):
        o = EX["acceptance"]
        self.assertEqual(c2(self.AC["pv_correct"]), c2(o["pv_correct"]))
        self.assertEqual(c2(self.AC["pv_one_year"]), c2(o["pv_one_year"]))
        for r in self.AC["rows"]:
            self.assertLess(abs(r["cumulative_tpx"] - o["tpx"][r["t"]]), D("1e-25"))
            self.assertLess(abs(r["one_year_p"] - o["one"][r["t"]]), D("1e-25"))

    def test_identity_check_catches_the_bug(self):
        self.assertTrue(self.AC["identities_correct"]["passes"])
        self.assertFalse(self.AC["identities_one_year"]["passes"])
        self.assertEqual(f"{self.AC['identities_one_year']['implied_curtate_e']:.2f}", "41.64")
        self.assertEqual(f"{self.AC['identities_correct']['implied_curtate_e']:.2f}", "23.36")

    def test_plan_level_bug(self):
        bug = me.bug_one_year_as_cumulative(FX)
        self.assertEqual(c2(bug["pv_total"]), c2(EX["bug_one_year"]["pv_total"]))
        self.assertEqual(me.money(bug["pv_total"]), "7,515,688.62")
        self.assertEqual(f"{(bug['pv_total'] / BASE['pv_total'] - 1) * 100:.2f}", "44.93")
        self.assertEqual(me.money(bug["total"][50]), "750,737.56")
        self.assertEqual(me.money(BASE["total"][50]), "244,168.05")
        with self.assertRaises(AssertionError):
            self.assertLessEqual(bug["undiscounted"]["RETIRED"], BASE["undiscounted"]["RETIRED"])

    def test_reverse_error_understates(self):
        dg = me.diag_cumulative_as_conditional(FX)
        self.assertEqual(me.money(dg["pv_total"]), "2,500,363.91")
        self.assertLess(dg["pv_total"], BASE["pv_total"])

    def test_priya_table_1_3_and_30_year_error(self):
        p = me.priya_check(FX)
        self.assertEqual([me.money(r["expected"]) for r in p["table_1_3"]], ["11,880.00", "11,737.44", "11,573.12"])
        self.assertEqual(me.money(p["correct_30"]), "283,245.97")
        self.assertEqual(me.money(p["flat_shortcut_30"]), "357,999.48")
        self.assertEqual(me.money(p["flat_error"]), "74,753.51")
        o = EX["priya"]
        self.assertEqual(c2(p["correct_30"]), c2(o["correct_30"]))
        self.assertEqual(c2(p["flat_shortcut_30"]), c2(o["flat_30"]))
        self.assertEqual([c2(x) for x in o["table_1_3"]], [D("11880.00"), D("11737.44"), D("11573.12")])


class ScheduleReconciliation(Base):
    def test_ch07_handoff_reconciles(self):
        r = BASE["ch07_reconciliation"]
        self.assertEqual(r["members"], 23)
        self.assertEqual(r["counts"], {"ACTIVE": 9, "DEFERRED": 6, "RETIRED": 8})

    def test_truncated_total_identity(self):
        t = Fraction(FX["consumes"]["mspa"]["grand_total_to_age_89"])
        self.assertEqual(me.money(me.scheduled_to_89(FX)), me.money(me.dec(t)))
        self.assertEqual(me.money(me.scheduled_to_89(FX)), "14,786,232.02")

    def test_tampered_handoff_refused(self):
        bad = copy.deepcopy(FX)
        bad["handoff"][0]["segments"]["S4"] = "1"
        with self.assertRaises(me.ReconciliationError):
            me.reconcile_with_ch07(bad)

    def test_year_one_unchanged_by_survival(self):
        b1 = me.year_one_bridge(BASE)
        self.assertEqual(me.money(b1["retired_year1"]), "112,818.27")
        self.assertEqual(b1["retired_year1"], b1["scheduled_year1"])
        self.assertEqual(b1["spouse_year1"], D(0))

    def test_expected_never_exceeds_scheduled(self):
        for cf in BASE["per_member"].values():
            for r in cf["rows"].values():
                self.assertLessEqual(r["member"], r["scheduled"])

    def test_cohort_values(self):
        u = {k: me.money(v) for k, v in BASE["undiscounted"].items()}
        self.assertEqual(u["ACTIVE"], "9,764,806.89")
        self.assertEqual(u["DEFERRED"], "3,028,660.30")
        self.assertEqual(u["RETIRED"], "2,980,682.99")
        self.assertEqual(u["SPOUSE"], "2,306,853.81")
        self.assertEqual(u["SCHEDULED"], "50,334,223.04")
        self.assertEqual(f"{BASE['duration']:.2f}", "21.14")
        self.assertEqual(BASE["horizon"], 84)

    def test_peak_year_and_bands(self):
        pk = max(BASE["total"], key=lambda y: BASE["total"][y])
        self.assertEqual(pk, 30)
        self.assertEqual(me.money(BASE["total"][30]), "468,991.77")
        bands = me.five_year_bands(BASE)
        self.assertEqual(me.money(bands[0]["RETIRED"]), "567,229.14")
        tot = sum((sum((r[k] for k in me.COHORTS + ("SPOUSE",)), D(0)) for r in bands), D(0))
        self.assertLess(abs(tot - BASE["undiscounted_total"]), D("1e-30"))

    def test_member_examples(self):
        p = BASE["per_member"]
        self.assertEqual(me.money(p["M-1014"]["rows"][5]["member"]), "16,374.47")
        self.assertEqual(me.money(p["M-1014"]["rows"][5]["scheduled"]), "16,744.11")
        self.assertEqual(f"{p['M-1001']['survival'][9]:.6f}", "0.962486")
        self.assertEqual(me.money(p["M-1024"]["rows"][2]["member"]), "14,359.09")
        self.assertEqual(me.money(p["M-1024"]["rows"][2]["spouse"]), "135.72")


class SpouseReversion(Base):
    def test_spouse_value(self):
        self.assertEqual(me.money(BASE["pv"]["SPOUSE"]), "418,942.13")
        ns = me.survival_weighted_schedule(FX, with_spouse=False)
        self.assertEqual(me.money(ns["pv_total"]), "4,766,759.00")
        self.assertLess(abs(ns["pv_total"] + BASE["pv"]["SPOUSE"] - BASE["pv_total"]), D("1e-30"))

    def test_no_reversion_before_commencement(self):
        cf = BASE["per_member"]["M-1001"]
        self.assertEqual(cf["rows"][10]["spouse"], D(0))
        self.assertGreater(cf["rows"][11]["spouse"], D(0))

    def test_zero_married_removes_spouse(self):
        fx = copy.deepcopy(FX)
        fx["dependants"]["proportion_married"] = "0"
        s = me.survival_weighted_schedule(fx)
        self.assertEqual(s["pv"]["SPOUSE"], D(0))

    def test_sex_bracket(self):
        sb = me.sex_bracket(FX)
        self.assertEqual(me.money(sb["ALL_MALE"]["pv"]), "5,032,140.56")
        self.assertEqual(me.money(sb["ALL_FEMALE"]["pv"]), "5,425,462.16")
        self.assertLess(sb["ALL_MALE"]["pv"], sb["UNISEX"]["pv"])
        self.assertLess(sb["UNISEX"]["pv"], sb["ALL_FEMALE"]["pv"])
        self.assertGreater(sb["ALL_MALE"]["pv_spouse"], sb["ALL_FEMALE"]["pv_spouse"])


class LongevityShocks(Base):
    SH = {r["id"]: r for r in me.shock_table(FX, BASE)}

    def test_shock_values(self):
        self.assertEqual(f"{self.SH['Q90']['pv_change_pct']:.2f}", "2.70")
        self.assertEqual(f"{self.SH['Q80']['pv_change_pct']:.2f}", "5.66")
        self.assertEqual(f"{self.SH['SB1']['pv_change_pct']:.2f}", "2.63")
        self.assertEqual(f"{self.SH['SB2']['pv_change_pct']:.2f}", "5.19")
        self.assertEqual(f"{self.SH['LTR20']['pv_change_pct']:.2f}", "2.47")
        self.assertEqual(f"{self.SH['STATIC']['pv_change_pct']:.2f}", "-7.73")

    def test_life_expectancy_changes(self):
        self.assertEqual(f"{self.SH['SB1']['e65_change']:.2f}", "0.89")
        self.assertEqual(f"{self.SH['Q80']['e65_change']:.2f}", "1.94")

    def test_longer_life_lengthens_duration(self):
        for k in ("Q90", "Q80", "SB1", "SB2", "LTR20"):
            self.assertGreater(self.SH[k]["duration"], BASE["duration"])
        self.assertLess(self.SH["STATIC"]["duration"], BASE["duration"])

    def test_spouse_value_falls_when_members_live_longer(self):
        self.assertLess(self.SH["Q90"]["by_cohort_pct"]["SPOUSE"], 0)

    def test_monotone_in_multiplier(self):
        self.assertLess(BASE["pv_total"], self.SH["Q90"]["pv"])
        self.assertLess(self.SH["Q90"]["pv"], self.SH["Q80"]["pv"])

    def test_rate_interaction(self):
        ri = me.rate_interaction(FX)
        self.assertEqual(f"{ri['5%']['pct']:.2f}", "2.63")
        self.assertEqual(f"{ri['3%']['pct']:.2f}", "3.30")
        self.assertEqual(f"{ri['0%']['pct']:.2f}", "4.68")
        self.assertLess(abs(ri["0%"]["pv"] - BASE["undiscounted_total"]), D("1e-30"))

    def test_bring_forward_omission(self):
        bf = me.bring_forward_omission(FX)
        self.assertEqual(me.money(bf["pv"]), "5,000,679.18")
        self.assertEqual(f"{bf['pv_change_pct']:.2f}", "-3.57")
        self.assertEqual(f"{bf['multiplier']:.4f}", "1.1457")

    def test_ch06_prediction_answer(self):
        pd = me.pensioner_setback_vs_duplication(FX)
        self.assertEqual(f"{pd['change_pct']:.2f}", "0.93")
        self.assertEqual(f"{pd['e70_base']:.2f}", "19.30")


class PlantedBugs(Base):
    def test_static_period(self):
        bug = me.bug_static_period(FX)
        self.assertEqual(c2(bug["pv_total"]), c2(EX["bug_static"]["pv_total"]))
        self.assertEqual(me.money(bug["pv_total"] - BASE["pv_total"]), "-400,960.10")
        self.assertNotEqual(c2(bug["pv_total"]), c2(BASE["pv_total"]))

    def test_off_by_one_age(self):
        bug = me.bug_off_by_one_age(FX)
        self.assertEqual(c2(bug["pv_total"]), c2(EX["bug_offby1"]["pv_total"]))
        self.assertEqual(me.money(bug["pv_total"] - BASE["pv_total"]), "-139,326.05")

    def test_one_year_bug_overstates_every_cohort(self):
        bug = me.bug_one_year_as_cumulative(FX)
        for k in me.COHORTS:
            self.assertGreater(bug["pv"][k], BASE["pv"][k])


class PortfolioUncertainty(Base):
    PU = me.portfolio_uncertainty(FX)

    def test_member_cv_large(self):
        for r in self.PU["members"]:
            self.assertGreater(r["cv"], D("0.30"))

    def test_portfolio_values(self):
        self.assertEqual(me.money(self.PU["portfolio_mean"]), "4,766,759.00")
        self.assertEqual(me.money(self.PU["portfolio_sd"]), "403,634.54")
        self.assertEqual(me.money(self.PU["systematic_q90"]), "142,135.84")

    def test_idiosyncratic_diversifies_systematic_does_not(self):
        sc = self.PU["scaling"]
        self.assertEqual([f"{r['sd_pct']:.2f}" for r in sc], ["8.47", "0.85", "0.08"])
        self.assertTrue(all(f"{r['systematic_pct']:.2f}" == "2.98" for r in sc))


class Institutions(Base):
    def test_mldb(self):
        ml = me.mercia_mldb(FX)
        self.assertEqual(me.money(ml["pv"]), "946,729.25")
        self.assertEqual(f"{ml['sb1_pct']:.2f}", "2.66")
        self.assertEqual(me.money(me.scheduled_to_89(FX, FX["mldb_handoff"])), "1,821,605.34")

    def test_mldb_refuses_actives(self):
        fx = copy.deepcopy(FX)
        fx["mldb_handoff"][0]["status"] = "ACTIVE"
        with self.assertRaises(me.MortalityError):
            me.mercia_mldb(fx)

    def test_aurelia_two_bases(self):
        a = me.aurelia_comparison(FX)["plans"]
        self.assertEqual(f"{a['AUK']['period_e65']:.2f}", "22.11")
        self.assertEqual(f"{a['ACE']['period_e65']:.2f}", "21.34")
        self.assertEqual(f"{a['AUK']['deferred_annuity_65']:.4f}", "3.1144")
        self.assertEqual(f"{a['ACE']['deferred_annuity_65']:.4f}", "2.9292")
        with self.assertRaises(me.BasisMismatchError):
            me.aurelia_group_single_table(FX)

    def test_northbridge(self):
        with self.assertRaises(me.InapplicableMeasureError) as cm:
            me.northbridge(FX)
        self.assertIn("INAPPLICABLE_DC_PLAN", str(cm.exception))
        nb = me.northbridge(FX, "member_longevity_illustration")
        self.assertEqual(f"{nb['survive_to'][90]:.4f}", "0.5020")

    def test_early_retirement_neutrality(self):
        er = me.early_retirement_neutrality(FX)
        self.assertEqual(f"{er['neutral_factor']:.4f}", "0.7076")
        self.assertEqual(er["plan_factor"], D("0.8"))
        self.assertGreater(er["plan_factor"], er["neutral_factor"])


class DeterminismAndAudit(Base):
    def test_member_order_irrelevant(self):
        for seed in (808, 2026, 31):
            ms = copy.deepcopy(FX["handoff"])
            random.Random(seed).shuffle(ms)
            s = me.survival_weighted_schedule(FX, members=ms)
            self.assertEqual(s["pv_total"], BASE["pv_total"])
            self.assertEqual(s["trail"].digest, BASE["trail"].digest)

    def test_digest(self):
        self.assertEqual(BASE["trail"].digest, "0d28ebf52d431bb4")
        self.assertEqual(len(BASE["trail"].entries), 23)

    def test_repeat_runs_identical(self):
        a = me.survival_weighted_schedule(FX)
        self.assertEqual(a["pv_total"], BASE["pv_total"])
        self.assertEqual(a["total"], BASE["total"])


class FixtureAndCLI(Base):
    def test_fixture_version_and_handoff(self):
        self.assertEqual(FX["fixture_id"], "CH8-1.0.0")
        self.assertEqual(FX["consumes"]["fixture"], "CH7-1.0.0")
        self.assertEqual(len(FX["handoff"]), 23)

    def test_no_personal_identifiers(self):
        text = json.dumps(FX)
        for bad in ("date_of_birth", "national_insurance", "postcode", "name\""):
            self.assertNotIn(bad, text)

    def test_cli(self):
        out = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch08_mortality/mortality_engine.py")],
                             capture_output=True, text=True, check=True)
        j = json.loads(out.stdout)
        self.assertEqual(j["pv_total"], "5,185,701.13")
        self.assertEqual(j["members"], 23)


if __name__ == "__main__":
    unittest.main()
