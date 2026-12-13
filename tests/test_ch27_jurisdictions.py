"""Chapter 27 (comparing jurisdictions): Plan A on five UK bases from the live CH10 crosswalk, a hypothetical US twin with the
same members and benefits on the IRC s430/s436, PBGC, ASC 715 and ASOP No. 4 measures, Aurelia AUK/ACE across currencies and
dates, Northbridge DC; reconciliation of legitimate discrepancies, the legal-actor register and procedure transfer, the
acceptance challenge, the naive comparator, planted bugs and the independent oracle."""
import json
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch27_jurisdictions import jurisdictions as jx  # noqa: E402
from ch27_jurisdictions import oracle  # noqa: E402

CTX = jx.load()
FX = CTX.fx
AC = jx.acceptance_challenge(CTX)
ROWS = {r["id"]: r for r in AC["rows"]}
MT = {r["id"]: r for r in jx.measure_table(CTX)}
US = jx.us_risk_communication(CTX)
UK = jx.uk_trustee_decision(CTX)
IF = jx.ifrs_sponsor_view(CTX)
NB = jx.naive_benchmark(CTX)
LEG = jx.find_legitimate(CTX)
APP = jx.apparent_discrepancies(CTX)
BUGS = jx.bug_effects(CTX)
ORA = oracle.run()
q = jx.q

PINNED_RATIOS = {"PA.UK.TP": "97.1941", "PA.UK.IAS19": "107.8924", "PA.UK.LOWDEP": "92.5293", "PA.UK.S179": "92.0307",
                 "PA.UK.BUYOUT": "76.1657", "TW.US.FT": "98.8029", "TW.US.AFTAP": "101.4743", "TW.US.UVB": "102.8488",
                 "TW.US.ASC715": "100.5950", "TW.US.LDROM": "84.0788", "AU.AUK.IAS19": "94.8005", "AU.ACE.IAS19": "104.9283",
                 "AU.ACE.IORP": "108.6825"}


class TestFixture(unittest.TestCase):
    def test_fixture_id_and_labels(self):
        self.assertEqual(FX["fixture_id"], "CH27-1.0.0")
        self.assertIn("SYNTHETIC", FX["synthetic_label"])
        self.assertTrue(FX["not_legal_advice"].startswith("Nothing in this fixture or the lab is legal"))

    def test_consumes_ch10_digest(self):
        self.assertEqual(FX["consumes"]["CH10-1.0.0"]["plan_a_data_digest"], "3f3fd68cc6ca1b7e")

    def test_counts(self):
        self.assertEqual(len(FX["measures"]), 14)
        self.assertEqual(len(FX["claims"]), 32)
        self.assertEqual(len(FX["legal_actors"]), 17)
        self.assertEqual(len(FX["procedures"]), 7)

    def test_every_measure_actor_is_registered(self):
        for m in FX["measures"]:
            for a in m["actors"]:
                self.assertIn(a, CTX.actors, m["id"])

    def test_every_procedure_actor_is_registered(self):
        for p in FX["procedures"]:
            for a in p["actors"]:
                self.assertIn(a, CTX.actors)

    def test_design_scale_not_a_market_rate(self):
        self.assertIn("not a market exchange rate", FX["design_scale"]["nature"])

    def test_twin_fmv_equals_uk_assets_times_scale(self):
        self.assertEqual(D(FX["us_twin"]["fmv_assets"]), D(FX["uk_plan_a"]["assets"]) * D(FX["design_scale"]["value"]))

    def test_ava_within_corridor(self):
        f, a = D(FX["us_twin"]["fmv_assets"]), D(FX["us_twin"]["ava_assets"])
        self.assertTrue(D("0.9") * f <= a <= D("1.1") * f)

    def test_instant_equivalence_declared(self):
        self.assertTrue(jx.same_instant(CTX, "2026-03-31/close", "2026-04-01/open"))
        self.assertFalse(jx.same_instant(CTX, "2026-03-31/close", "2025-12-31/close"))

    def test_ace_dates_and_rates(self):
        self.assertEqual(FX["aurelia"]["ACE"]["instant"], "2025-12-31/close")
        self.assertEqual(FX["aurelia"]["eur_per_gbp"], {"2025-12-31": "1.1600", "2026-03-31": "1.1500"})


class TestMeasures(unittest.TestCase):
    def test_pinned_ratios(self):
        for k, v in PINNED_RATIOS.items():
            with self.subTest(k=k):
                self.assertEqual(str(MT[k]["ratio_pct"]), v)

    def test_northbridge_refused(self):
        self.assertEqual(MT["NB.DC"]["refused"], "INAPPLICABLE_DC_PLAN")
        with self.assertRaises(jx.InapplicableDCPlanError):
            jx.evaluate(CTX, "NB.DC")

    def test_uk_figures_match_ch10(self):
        self.assertEqual(q(jx.evaluate(CTX, "PA.UK.TP")["liability"]), D("4784238.86"))
        self.assertEqual(q(jx.evaluate(CTX, "PA.UK.IAS19")["liability"]), D("4309847.59"))
        self.assertEqual(q(jx.evaluate(CTX, "PA.UK.IAS19")["surplus"]), D("340152.41"))
        self.assertEqual(q(jx.evaluate(CTX, "PA.UK.TP")["surplus"]), D("-134238.86"))

    def test_us_liabilities(self):
        self.assertEqual(q(US["funding_target"]), D("5615217.53"))
        self.assertEqual(q(US["uvb"]["liability"]), D("5651499.61"))
        self.assertEqual(q(US["pbo"]["liability"]), D("5778122.97"))
        self.assertEqual(q(US["ldrom"]["liability"]), D("6913154.56"))
        self.assertEqual(q(US["ft_unstabilised"]), D("5847983.25"))

    def test_aurelia(self):
        self.assertEqual(q(IF["auk"]["surplus"]), D("-2150000.00"))
        self.assertEqual(q(IF["ace"]["surplus"]), D("3395600.00"))

    def test_ordering_of_plan_a_measures(self):
        r = {k: MT[k]["ratio"] for k in PINNED_RATIOS if k.startswith("PA.")}
        self.assertEqual(sorted(r, key=r.get), ["PA.UK.BUYOUT", "PA.UK.S179", "PA.UK.LOWDEP", "PA.UK.TP", "PA.UK.IAS19"])

    def test_us_ordering(self):
        r = {k: MT[k]["ratio"] for k in PINNED_RATIOS if k.startswith("TW.")}
        self.assertEqual(sorted(r, key=r.get), ["TW.US.LDROM", "TW.US.FT", "TW.US.ASC715", "TW.US.AFTAP", "TW.US.UVB"])


class TestUSRules(unittest.TestCase):
    def test_stabilised_rates(self):
        self.assertEqual(list(jx.stabilise(CTX)["rates"]), [D("0.0475"), D("0.0532"), D("0.0589")])

    def test_floor_on_first_segment_average(self):
        s = jx.stabilise(CTX)["segments"][0]
        self.assertEqual(s["avg25"], D("0.0490"))
        self.assertEqual(s["avg25_floored"], D("0.05"))

    def test_all_segments_at_minimum(self):
        self.assertEqual([s["bound"] for s in jx.stabilise(CTX)["segments"]], ["MIN", "MIN", "MIN"])

    def test_corridor_binds_after_shock(self):
        self.assertEqual(jx.stabilise(CTX, -100)["rates"], jx.stabilise(CTX)["rates"])

    def test_corridor_upper_bound(self):
        self.assertEqual([s["bound"] for s in jx.stabilise(CTX, 60)["segments"]], ["MAX", "MAX", "NONE"])

    def test_segment_assignment(self):
        self.assertEqual([jx.segment(y) for y in (1, 5, 6, 20, 21, 84)], [0, 0, 1, 1, 2, 2])

    def test_ftap_and_aftap(self):
        self.assertEqual(q(US["ftap"], "0.0001"), D("98.8029"))
        self.assertEqual(q(US["aftap"], "0.0001"), D("101.4743"))
        self.assertEqual(US["aftap"], US["ftap_unreduced"])

    def test_aftap_reduced_when_unreduced_below_100(self):
        e = jx.evaluate(CTX, "TW.US.AFTAP", asset_shock=D("-0.15"))
        self.assertEqual(q(e["assets"]), D("5257375.00"))

    def test_stressed_ava(self):
        self.assertEqual(q(jx.stressed_ava(CTX, D("-0.15"))), D("5407375.00"))
        self.assertEqual(q(jx.stressed_ava(CTX, D("-0.60"))), D("2557500.00"))

    def test_shortfall_and_mrc(self):
        self.assertEqual(q(US["shortfall"]), D("67217.53"))
        self.assertEqual(q(US["shortfall_installment"]), D("6255.07"))
        self.assertEqual(q(US["minimum_required_contribution"]), D("125005.07"))

    def test_unstabilised_percentages(self):
        self.assertEqual(q(US["ftap_unstabilised"], "0.0001"), D("94.8703"))
        self.assertEqual(q(US["aftap_unstabilised"], "0.0001"), D("94.8703"))

    def test_s436_status(self):
        self.assertEqual(US["s436"], "NO_RESTRICTION")
        self.assertEqual(jx.status_436(CTX, D("79.99")), "PARTIAL_BELOW_80")
        self.assertEqual(jx.status_436(CTX, D("59.99")), "PROHIBITED_BELOW_60")
        self.assertEqual(jx.status_436(CTX, D("80")), "NO_RESTRICTION")

    def test_sensitivities(self):
        s = {r["scenario"]: r for r in US["sensitivities"]}
        self.assertEqual(q(s["rates -100bp"]["TW.US.FT"]["ratio"], "0.0001"), D("98.8029"))
        self.assertEqual(q(s["rates -100bp"]["TW.US.ASC715"]["ratio"], "0.0001"), D("82.5258"))
        self.assertEqual(q(s["rates -100bp"]["TW.US.LDROM"]["ratio"], "0.0001"), D("67.9055"))
        self.assertEqual(q(s["both"]["TW.US.AFTAP"]["ratio"], "0.0001"), D("93.6273"))
        self.assertEqual(q(s["both"]["TW.US.LDROM"]["ratio"], "0.0001"), D("57.7197"))
        self.assertEqual(s["both"]["s436"], "NO_RESTRICTION")

    def test_maturity(self):
        m = US["maturity"]
        self.assertEqual(q(m["retired_share_of_ft"], "0.0001"), D("0.3852"))
        self.assertEqual(q(m["benefits_to_contributions"], "0.0001"), D("1.1876"))
        self.assertEqual(q(m["year1_benefits"]), D("141022.84"))


class TestUKAndIFRSViews(unittest.TestCase):
    def test_uk_decision(self):
        self.assertEqual(q(UK["deficit"]), D("134238.86"))
        self.assertEqual(UK["recovery_plan_total"], D("140000.00"))
        self.assertTrue(UK["recovery_plan_covers_nominal"])
        self.assertEqual(q(UK["us_style_installment_illustrative"]), D("12491.89"))

    def test_uk_transfer_refused(self):
        self.assertEqual(UK["transfer_check"]["code"], "LEGAL_ACTOR_MISMATCH")

    def test_uk_actors(self):
        self.assertEqual(UK["actors"], ["Trustees of the scheme", "Employer (Mercia Clearing Bank plc)", "Scheme Actuary"])

    def test_group_aggregation(self):
        g = IF["group"]
        self.assertEqual(g["verdict"], "AGGREGATE_TRANSLATED")
        self.assertEqual(g["assets"], D("102065739.13"))
        self.assertEqual(g["liability"], D("101263043.48"))
        self.assertEqual(g["surplus"], D("802695.65"))
        self.assertIn("2025-12-31", g["disclosure"])

    def test_wrong_rate_illustration(self):
        w = IF["ace_at_local_year_end_rate_refused"]
        self.assertEqual(w["assets"], D("62323793.10"))
        self.assertEqual(w["liability"], D("59396551.72"))
        self.assertEqual(w["surplus"], D("2927241.38"))
        self.assertEqual(w["understatement_vs_closing_rate"], D("25454.27"))

    def test_group_components_match_ch16(self):
        f16 = json.loads((ROOT / "code/ch16_accounting_presentation/fixture_ch16.json").read_text(encoding="utf-8"))
        comp = IF["group"]["components"]["AU.ACE.IAS19"]
        self.assertEqual(comp, (D(f16["aurelia"]["ACE_GBP"]["assets_closing"]), D(f16["aurelia"]["ACE_GBP"]["dbo_closing"])))


class TestReconciliation(unittest.TestCase):
    def rec(self, a, b):
        return jx.reconcile(CTX, a, b)

    def test_tp_to_ias19(self):
        r = self.rec("PA.UK.TP", "PA.UK.IAS19")
        self.assertEqual([s["step"] for s in r["steps"]], ["DEMOGRAPHIC", "DISCOUNT"])
        self.assertEqual([str(q(s["d_ratio_pp"], "0.0001")) for s in r["steps"]], ["2.4173", "8.2810"])
        self.assertTrue(r["exact"])

    def test_tp_to_ft_offsetting(self):
        r = self.rec("PA.UK.TP", "TW.US.FT")
        self.assertEqual([s["step"] for s in r["steps"]], ["SCALE", "DEMOGRAPHIC", "DISCOUNT", "ASSETS"])
        self.assertEqual([str(q(s["d_ratio_pp"], "0.0001")) for s in r["steps"]][1:], ["2.4173", "3.9019", "-4.7104"])
        self.assertEqual(q(r["steps"][0]["d_ratio_pp"], "0.0001").copy_abs(), D("0.0000"))

    def test_ft_to_ldrom(self):
        r = self.rec("TW.US.FT", "TW.US.LDROM")
        self.assertEqual([str(q(s["d_ratio_pp"], "0.0001")) for s in r["steps"]], ["-18.5501", "3.8260"])

    def test_ft_to_aftap(self):
        r = self.rec("TW.US.FT", "TW.US.AFTAP")
        self.assertEqual([(s["step"], str(q(s["d_ratio_pp"], "0.0001"))) for s in r["steps"]], [("ASSETS", "2.6713")])

    def test_asc715_to_ias19(self):
        r = self.rec("TW.US.ASC715", "PA.UK.IAS19")
        self.assertEqual(str(q(r["steps"][1]["d_ratio_pp"], "0.0001")), "7.2975")

    def test_ch10_bridge_buyout(self):
        r = self.rec("PA.UK.TP", "PA.UK.BUYOUT")
        self.assertEqual([s["step"] for s in r["steps"]], ["CH10_CURVE", "CH10_MORTALITY", "CH10_BENEFITS", "CH10_EXPENSES"])
        self.assertEqual(str(q(r["steps"][0]["d_ratio_pp"], "0.0001")), "-17.0501")

    def test_ch10_bridge_s179_benefits_step(self):
        r = self.rec("PA.UK.TP", "PA.UK.S179")
        self.assertEqual(q(r["steps"][2]["d_liability"]), D("-406502.96"))
        self.assertEqual(str(q(r["steps"][2]["d_ratio_pp"], "0.0001")), "7.4891")

    def test_uvb_scope_step(self):
        r = self.rec("TW.US.UVB", "TW.US.FT")
        self.assertEqual(r["steps"][0]["step"], "SCOPE")
        self.assertEqual(q(r["steps"][0]["d_liability"]), D("86063.45"))

    def test_no_path_for_unlike_sources(self):
        self.assertIsNone(self.rec("PA.UK.S179", "TW.US.FT"))
        self.assertIsNone(self.rec("AU.ACE.IORP", "AU.ACE.IAS19"))
        self.assertIsNone(self.rec("PA.UK.TP", "AU.AUK.IAS19"))

    def test_dc_has_no_reconciliation(self):
        self.assertIsNone(self.rec("NB.DC", "PA.UK.TP"))

    def test_all_reconciliations_sum(self):
        for r in LEG:
            rec = self.rec(r["a"], r["b"])
            with self.subTest(a=r["a"], b=r["b"]):
                tot = sum((s["d_ratio_pp"] for s in rec["steps"]), D(0))
                self.assertLess(abs(tot - (rec["end_ratio"] - rec["start_ratio"])), D("1e-20"))


class TestSearch(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(len(APP), 44)
        self.assertEqual(len(LEG), 28)
        self.assertEqual(sum(1 for r in APP if not r["demonstrated"]), 16)

    def test_largest(self):
        self.assertEqual((LEG[0]["a"], LEG[0]["b"]), ("PA.UK.IAS19", "PA.UK.BUYOUT"))
        self.assertEqual(q(LEG[0]["d_ratio_pp"], "0.0001"), D("-31.7268"))

    def test_headline_pair_present(self):
        self.assertIn(("PA.UK.TP", "PA.UK.IAS19"), [(r["a"], r["b"]) for r in LEG])

    def test_undemonstrated_are_cross_source(self):
        for r in APP:
            if not r["demonstrated"] and r["a"] != "AU.ACE.IAS19":
                self.assertEqual({r["a"][:5], r["b"][:5]}, {"PA.UK", "TW.US"})
                self.assertTrue(any("ch10_basis" in CTX.measures[x] for x in (r["a"], r["b"])))
        self.assertIn(("AU.ACE.IAS19", "AU.ACE.IORP", False), [(r["a"], r["b"], r["demonstrated"]) for r in APP])


class TestClaims(unittest.TestCase):
    def test_no_mismatches(self):
        self.assertEqual(AC["mismatches"], [])

    def test_tally(self):
        self.assertEqual(AC["tally"], {"LEGITIMATE_DIFFERENCE": 7, "REFUSE": 19, "APPLICABLE": 1, "AGGREGATE_TRANSLATED": 1,
                                       "TRANSFER_MAPPED": 2, "TRANSFER_AS_PRACTICE": 1, "COMPARABLE": 1})

    def test_accepted_count(self):
        self.assertEqual(len(AC["accepted"]), 13)
        self.assertEqual(len(AC["refused"]), 19)

    def test_c16_secondary_codes(self):
        self.assertEqual(ROWS["C16"]["codes"], ["DATE_MISMATCH", "REGIME_MISMATCH"])

    def test_c09_all_codes(self):
        self.assertEqual(ROWS["C09"]["codes"], ["REGIME_MISMATCH", "BENEFIT_SCOPE_MISMATCH", "ASSET_MEASURE_MISMATCH"])

    def test_c31_codes(self):
        self.assertEqual(ROWS["C31"]["codes"], ["DATE_MISMATCH", "NO_COMMON_DESIGN", "CURRENCY_MISMATCH"])

    def test_c06_threshold_result(self):
        self.assertFalse(ROWS["C06"]["result"]["restricted"])

    def test_c30_zero_difference(self):
        self.assertEqual(ROWS["C30"]["result"]["d_ratio_pp"], D(0))

    def test_c14_fx(self):
        self.assertEqual(ROWS["C14"]["codes"], ["FX_RATE_MISMATCH"])

    def test_refusal_codes_known(self):
        for r in AC["rows"]:
            for c in r["codes"]:
                self.assertIn(c, jx.REFUSAL_CODES)


def _make_claim_test(cid):
    def t(self):
        c = next(x for x in FX["claims"] if x["id"] == cid)
        r = ROWS[cid]
        self.assertEqual(r["verdict"], c["expected"]["verdict"])
        if "code" in c["expected"]:
            self.assertEqual(r["code"], c["expected"]["code"])
    return t


for _c in FX["claims"]:
    setattr(TestClaims, f"test_claim_{_c['id']}", _make_claim_test(_c["id"]))


class TestTransfers(unittest.TestCase):
    def test_unknown_jurisdiction(self):
        self.assertEqual(jx.transfer(CTX, "UK_RECOVERY_PLAN", "NL")["code"], "UNIDENTIFIED_LEGAL_ACTOR")

    def test_eu_mapping_names_actors(self):
        self.assertEqual(jx.transfer(CTX, "UK_RECOVERY_PLAN", "EU")["target_actors"], ["EU_IORP_BOARD", "EU_COMPETENT_AUTHORITY"])

    def test_assumption_setting_us_refused(self):
        self.assertEqual(jx.transfer(CTX, "UK_TP_ASSUMPTION_SETTING", "US")["code"], "LEGAL_ACTOR_MISMATCH")

    def test_assumption_setting_eu_mapped(self):
        self.assertEqual(jx.transfer(CTX, "UK_TP_ASSUMPTION_SETTING", "EU")["verdict"], "TRANSFER_MAPPED")

    def test_436_to_uk_refused(self):
        self.assertEqual(jx.transfer(CTX, "US_436_LUMP_SUM_RESTRICTION", "UK")["code"], "LEGAL_ACTOR_MISMATCH")

    def test_recovery_plan_de(self):
        self.assertEqual(jx.transfer(CTX, "UK_RECOVERY_PLAN", "DE")["code"], "LEGAL_ACTOR_MISMATCH")

    def test_practice_only(self):
        self.assertEqual(jx.transfer(CTX, "ASOP51_RISK_DISCLOSURE", "UK")["target_actors"], ["UK_SCHEME_ACTUARY"])


class TestNaive(unittest.TestCase):
    def test_false_accepts(self):
        self.assertEqual(NB["false_accepts"], ["C04", "C05", "C12", "C14", "C18", "C20", "C22", "C25", "C26"])

    def test_false_alarms(self):
        self.assertEqual(NB["false_alarms"], ["C01", "C07", "C08", "C11", "C27", "C29"])

    def test_naive_accepts_coincidence(self):
        self.assertIn(("C03", "ACCEPT"), NB["rows"])


class TestBugs(unittest.TestCase):
    def test_bug_a(self):
        self.assertEqual(BUGS["a"], ["C02", "C04", "C05", "C09", "C10", "C28"])

    def test_bug_b(self):
        self.assertEqual(BUGS["b"], ["C15", "C16", "C31"])

    def test_bug_c(self):
        self.assertEqual(BUGS["c"], ["C18", "C19"])

    def test_bug_a_equates_tp_and_ias19(self):
        r = jx.judge(CTX, next(c for c in FX["claims"] if c["id"] == "C02"), frozenset({"a"}))
        self.assertEqual(r["verdict"], "COMPARABLE")

    def test_bug_b_accepts_aurelia_two_dates(self):
        r = jx.judge(CTX, next(c for c in FX["claims"] if c["id"] == "C15"), frozenset({"b"}))
        self.assertEqual(r["verdict"], "COMPARABLE")

    def test_bug_c_gives_dc_100(self):
        r = jx.judge(CTX, next(c for c in FX["claims"] if c["id"] == "C18"), frozenset({"c"}))
        self.assertEqual((r["verdict"], r["ratio"]), ("RATIO_OK", D(100)))

    def test_bugs_do_not_change_legitimate_count(self):
        self.assertEqual(len(jx.find_legitimate(CTX, frozenset({"a"}))), 28)


class TestOracle(unittest.TestCase):
    def test_oracle_count(self):
        self.assertEqual(len(ORA), 25)

    def test_fingerprint_stable(self):
        self.assertEqual(jx.fingerprint(CTX), jx.fingerprint(jx.load()))


def _make_oracle_test(i):
    def t(self):
        cid, ok, note = ORA[i]
        self.assertTrue(ok, f"{cid} {note}")
    return t


for _i in range(25):
    setattr(TestOracle, f"test_oracle_{_i + 1:02d}", _make_oracle_test(_i))


if __name__ == "__main__":
    unittest.main()
