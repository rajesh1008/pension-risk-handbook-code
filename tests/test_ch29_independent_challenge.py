"""Chapter 29 (independent challenge): reviewer workpaper for the provisional Plan A estimate at 30 September 2026 —
margin methods, sensitivities, the reviewer's alternative range, stresses and reverse stresses, conditional recovery-plan
contributions, attribution, challenge log, evidence that would change the recommendation, reviewer independence,
hash-chained workpaper, completeness and sign-off, naive benchmark, planted bugs and the independent oracle."""
import copy
import json
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch29_independent_challenge import independent_challenge as ic  # noqa: E402
from ch29_independent_challenge import oracle  # noqa: E402

CTX = ic.load()
SC = CTX["scenarios"]
BASE = ic.base(CTX)
RV = ic.reviewer_range(CTX)
CL = ic.challenge_log(CTX)
ROWS = {r["id"]: r for r in CL["rows"]}
ST = ic.stresses(CTX)
EV = {e["id"]: e for e in ic.evidence_to_change(CTX)}
ORA = oracle.run()
BUGS = oracle.bug_catch()
q2, q4 = ic.q2, ic.q4

EXPECTED = {"Q01": "SUPPORTED", "Q02": "PRECISION_UNSUPPORTED", "Q03": "NOT_SUPPORTED", "Q04": "SUPPORTED_CONDITIONAL", "Q05": "NOT_SUPPORTED",
            "Q06": "NOT_SUPPORTED", "Q07": "SUPPORTED", "Q08": "CONDITIONAL_ON_MISSING_INPUTS", "Q09": "SUPPORTED_CONDITIONAL", "Q10": "NOT_SUPPORTED",
            "Q11": "NOT_SUPPORTED", "Q12": "INDICATOR_OF_BIAS", "Q13": "SUPPORTED", "Q14": "NOT_SUPPORTED", "Q15": "REFUSED_INAPPLICABLE_DC_PLAN",
            "Q16": "REFUSED_MEASUREMENT_DATE_MISMATCH", "Q17": "OUT_OF_SCOPE_ADVICE", "Q18": "NOT_SUPPORTED", "Q19": "NOT_SUPPORTED", "Q20": "NOT_SUPPORTED",
            "Q21": "REFUSED_NOT_TRANSFERABLE", "Q22": "NOT_SUPPORTED", "Q23": "SUPPORTED", "Q24": "CONDITIONAL_ON_MISSING_INPUTS"}

GRID = {("M1", 6, "0"): ("22159.15", "55692.81", "33533.67"), ("M1", 6, "0.5"): ("13161.09", "48323.71", "35162.63"),
        ("M1", 9, "0"): ("15900.44", "39865.15", "23964.71"), ("M1", 9, "0.5"): ("6902.39", "32496.05", "25593.67"),
        ("M2", 6, "0"): ("22159.15", "22159.15", "0.00"), ("M2", 6, "0.5"): ("13161.09", "19676.92", "6515.83"),
        ("M2", 9, "0"): ("15900.44", "15900.44", "0.00"), ("M2", 9, "0.5"): ("6902.39", "13418.22", "6515.83"),
        ("M3", 6, "0"): ("22159.15", "45623.97", "23464.82"), ("M3", 6, "0.5"): ("13161.09", "39728.69", "26567.60"),
        ("M3", 9, "0"): ("15900.44", "32681.98", "16781.54"), ("M3", 9, "0.5"): ("6902.39", "26786.70", "19884.32")}

STRESS = {"S1_SPONSOR_RETURN": ("169871.91", "94.6436"), "S2_GILTS_DOWN_50": ("116483.59", "95.8675"), "S3_GROWTH_FALL_20": ("347511.18", "90.9644"),
          "S4_LONGEVITY_PLUS_1": ("162417.21", "94.7783"), "S5_COMBINED": ("633866.68", "86.8772")}

COMPONENTS = {"DATA": ("-30453.23", "30453.23"), "LONGEVITY": ("-81208.61", "162417.21"), "RETURN_PREMIUM": ("0.00", "135897.53"),
              "INFLATION": ("-42634.52", "42634.52"), "ASSET_PRICING": ("-12411.11", "12411.11")}


class TestFixture(unittest.TestCase):
    def test_fixture_id(self):
        self.assertEqual(CTX["fixture_id"], "CH29-1.0.0")

    def test_consumes_ch28_live(self):
        sys.path.insert(0, str(ROOT / "code"))
        from ch28_incident_exercise import incident_exercise as ie
        pos = ie.positions(ie.load())["governed_close"]
        self.assertEqual(D(CTX["anchor"]["assets"]), pos["assets"])
        self.assertEqual(D(CTX["anchor"]["liabilities"]), pos["liabilities"])
        self.assertEqual(CTX["consumes"]["CH28-1.0.0"]["engine_fingerprint"], ie.fingerprint(ie.load()))

    def test_hedge_ratio_from_ch14(self):
        self.assertEqual(CTX["basis"]["hedge_ratio"], CTX["consumes"]["CH14-1.0.0"]["hedge_ratio_total_liability"])

    def test_synthetic_and_not_advice(self):
        self.assertIn("SYNTHETIC", CTX["synthetic_label"])
        self.assertIn("is legal, actuarial, audit", CTX["not_advice"])

    def test_weights_sum_to_one(self):
        self.assertEqual(sum(D(v) for v in CTX["strategy"]["weights"].values()), D(1))

    def test_claims_count(self):
        self.assertEqual(len(CTX["claims"]), 24)

    def test_inputs_count(self):
        self.assertEqual(len(CTX["inputs"]), 14)

    def test_fixture_regenerates_identically(self):
        import subprocess
        before = (ROOT / "code/ch29_independent_challenge/fixture_ch29.json").read_text(encoding="utf-8")
        subprocess.run([sys.executable, str(ROOT / "planning/_make_fixture_ch29.py")], check=True, capture_output=True)
        self.assertEqual(before, (ROOT / "code/ch29_independent_challenge/fixture_ch29.json").read_text(encoding="utf-8"))


class TestBaseAndMargins(unittest.TestCase):
    def test_base_deficit(self):
        self.assertEqual(q2(BASE["deficit"]), D("111092.53"))

    def test_base_ratio(self):
        self.assertEqual(q4(BASE["ratio_pct"]), D("97.8112"))

    def test_premium_base(self):
        self.assertEqual(ic.premium(CTX), D("0.0145"))

    def test_premium_sponsor(self):
        self.assertEqual(ic.premium(CTX, SC["SPONSOR"]), D("0.011875"))

    def test_margin_base(self):
        self.assertEqual(ic.margin(CTX, "M1"), D("0.010875"))

    def test_discount_base(self):
        self.assertEqual(ic.discount_rate(CTX, "M1"), D("0.053875"))

    def test_m1_passes_through(self):
        self.assertEqual(ic.margin_change(CTX, "M1", SC["SPONSOR"]), D("-0.00196875"))

    def test_m2_fixed(self):
        self.assertEqual(ic.margin_change(CTX, "M2", SC["SPONSOR"]), 0)

    def test_m3_floor_binds(self):
        self.assertEqual(ic.margin(CTX, "M3", SC["SPONSOR"]), D("0.0095"))

    def test_m3_equals_m1_at_base(self):
        self.assertEqual(ic.margin(CTX, "M3"), ic.margin(CTX, "M1"))

    def test_assets_unchanged_by_return_view(self):
        s = ic.scenario(CTX, "M1", growth=SC["SPONSOR"])
        self.assertEqual(s["assets"], BASE["assets"])

    def test_sponsor_deficit(self):
        self.assertEqual(q2(ic.scenario(CTX, "M1", growth=SC["SPONSOR"])["deficit"]), D("280964.44"))

    def test_sponsor_ratio(self):
        self.assertEqual(q4(ic.scenario(CTX, "M1", growth=SC["SPONSOR"])["ratio_pct"]), D("94.6436"))

    def test_m3_sponsor_deficit(self):
        self.assertEqual(q2(ic.scenario(CTX, "M3", growth=SC["SPONSOR"])["deficit"]), D("229733.23"))

    def test_reviewer_low_deficit(self):
        self.assertEqual(q2(ic.scenario(CTX, "M1", growth=SC["REVIEWER_LOW"])["deficit"]), D("246990.06"))

    def test_reviewer_central_deficit(self):
        self.assertEqual(q2(ic.scenario(CTX, "M1", growth=SC["REVIEWER_CENTRAL"])["deficit"]), D("184703.69"))

    def test_reviewer_central_ratio(self):
        self.assertEqual(q4(ic.scenario(CTX, "M1", growth=SC["REVIEWER_CENTRAL"])["ratio_pct"]), D("96.4129"))

    def test_second_order_sponsor(self):
        self.assertEqual(q2(ic.scenario(CTX, "M1", growth=SC["SPONSOR"], order=2)["deficit"]), D("284702.25"))


class TestEvidenceRange(unittest.TestCase):
    def test_trimmed(self):
        cr = ic.cma_range(CTX)
        self.assertEqual((cr["low"], cr["high"]), (D("0.0280"), D("0.0340")))

    def test_median(self):
        self.assertEqual(ic.cma_range(CTX)["median"], D("0.03075"))

    def test_trimmed_mean(self):
        self.assertEqual(ic.cma_range(CTX)["trimmed_mean"], D("0.030875"))

    def test_preliminary_at_top(self):
        self.assertEqual(ic.cma_range(CTX)["position_in_range"], 1)

    def test_bias_indicator(self):
        self.assertTrue(ic.cma_range(CTX)["bias_indicator"])

    def test_sponsor_below_supported_range(self):
        self.assertLess(D(SC["SPONSOR"]), ic.cma_range(CTX)["low"])


class TestReviewerRange(unittest.TestCase):
    def test_low(self):
        self.assertEqual(q2(RV["low"]), D("13655.50"))

    def test_high(self):
        self.assertEqual(q2(RV["high"]), D("329602.54"))

    def test_up_down(self):
        self.assertEqual((q2(RV["up"]), q2(RV["down"])), (D("218510.01"), D("97437.03")))

    def test_outer(self):
        self.assertEqual((q2(RV["outer_low"]), q2(RV["outer_high"])), (D("-55614.94"), D("494906.13")))

    def test_outer_contains_rss(self):
        self.assertLess(RV["outer_low"], RV["low"])
        self.assertGreater(RV["outer_high"], RV["high"])

    def test_point_position(self):
        self.assertEqual(q4(RV["point_position"]), D("0.3084"))

    def test_ratio_range(self):
        self.assertEqual((q4(RV["ratio_low_pct"]), q4(RV["ratio_high_pct"])), (D("93.7741"), D("99.7257")))

    def test_m2_range_has_no_return_component(self):
        self.assertEqual(ic.reviewer_range(CTX, "M2")["components"]["RETURN_PREMIUM"]["up"], 0)

    def test_m2_range_high(self):
        self.assertEqual(q2(ic.reviewer_range(CTX, "M2")["high"]), D("282202.11"))

    def test_management_not_covering(self):
        rc = ic.range_comparison(CTX)
        self.assertFalse(rc["covers"])
        self.assertEqual((q2(rc["uncovered_below"]), q2(rc["uncovered_above"])), (D("52437.03"), D("173510.01")))

    def test_width_ratio(self):
        self.assertEqual(q4(ic.range_comparison(CTX)["width_ratio"]), D("3.5105"))


def _mk_component(name, lo, hi):
    def t(self):
        c = RV["components"][name]
        self.assertEqual((q2(c["down"]), q2(c["up"])), (D(lo), D(hi)))
    return t


for _n, (_lo, _hi) in COMPONENTS.items():
    setattr(TestReviewerRange, f"test_component_{_n.lower()}", _mk_component(_n, _lo, _hi))


class TestStresses(unittest.TestCase):
    def test_hedge_share(self):
        self.assertEqual(q4(ic.hedge_share_gilts(CTX)), D("0.2700"))

    def test_hedge_offset_s2(self):
        self.assertEqual(q2(ST["S2_GILTS_DOWN_50"]["dA"]), D("314937.13"))

    def test_s1_hedge_zero(self):
        self.assertEqual(ST["S1_SPONSOR_RETURN"]["scenario"]["dA"]["HEDGE"], 0)

    def test_s3_larger_than_s1(self):
        self.assertGreater(ST["S3_GROWTH_FALL_20"]["change"], ST["S1_SPONSOR_RETURN"]["change"])

    def test_combined_outside_reviewer_range(self):
        self.assertGreater(ST["S5_COMBINED"]["deficit"], RV["high"])

    def test_convexity_sponsor(self):
        cc = ic.convexity_check(CTX, ic.margin_change(CTX, "M1", SC["SPONSOR"]))
        self.assertEqual((q2(cc["second_term"]), q4(cc["share"] * 100), cc["adequate"]), (D("3737.81"), D("2.2004"), True))

    def test_convexity_50(self):
        cc = ic.convexity_check(CTX, "-0.0050")
        self.assertEqual((q2(cc["second_term"]), cc["adequate"]), (D("24108.80"), False))

    def test_convexity_100(self):
        cc = ic.convexity_check(CTX, "-0.0100")
        self.assertEqual((q2(cc["second_term"]), q4(cc["share"] * 100), cc["adequate"]), (D("96435.22"), D("11.1765"), False))

    def test_reverse_95(self):
        self.assertEqual(q4(ic.reverse_growth_for_ratio(CTX, "95") * 100), D("2.7369"))

    def test_reverse_95_round_trip(self):
        g = ic.reverse_growth_for_ratio(CTX, "95")
        self.assertAlmostEqual(float(ic.scenario(CTX, "M1", growth=g)["ratio_pct"]), 95.0, places=9)

    def test_reverse_materiality(self):
        self.assertEqual(q4(ic.reverse_growth_for_deficit_change(CTX, "50000") * 100), D("3.1792"))

    def test_reverse_100(self):
        self.assertEqual(q4(ic.reverse_growth_for_ratio(CTX, "100") * 100), D("3.8905"))


def _mk_stress(name, change, ratio):
    def t(self):
        s = ST[name]
        self.assertEqual((q2(s["change"]), q4(s["ratio_pct"])), (D(change), D(ratio)))
    return t


for _n, (_c, _r) in STRESS.items():
    setattr(TestStresses, f"test_stress_{_n.lower()}", _mk_stress(_n, _c, _r))


class TestContributions(unittest.TestCase):
    def test_annuity_zero_deficit(self):
        self.assertEqual(ic.annuity_payment(D(0), 6, D("0.05")), 0)

    def test_annuity_known(self):
        self.assertEqual(q2(ic.annuity_payment(D("100000"), 5, D("0.05"))), D("23097.48"))

    def test_credit_base(self):
        self.assertEqual(q2(ic.outperformance_credit(CTX, "M1", None, "0.5")), D("8998.06"))

    def test_credit_sponsor(self):
        self.assertEqual(q2(ic.outperformance_credit(CTX, "M1", SC["SPONSOR"], "0.5")), D("7369.10"))

    def test_m2_increase_with_outperformance(self):
        r = ic.grid_row(CTX, "M2", 6, "0.5")
        self.assertEqual(r["answer"], "HIGHER_CONTRIBUTION_INDICATED_IF_AFFORDABLE")

    def test_m2_no_increase_without_outperformance(self):
        self.assertEqual(ic.grid_row(CTX, "M2", 6, "0")["answer"], "NO_MATERIAL_CHANGE")

    def test_outperformance_ratio(self):
        self.assertEqual(q4(ic.measure(CTX, "OUTPERF_RATIO_M1_6")), D("1.0486"))

    def test_reviewer_low_payment(self):
        self.assertEqual(q2(ic.drc(CTX, "M1", SC["REVIEWER_LOW"], 6, "0")["payment"]), D("49019.86"))

    def test_reviewer_central_payment(self):
        self.assertEqual(q2(ic.drc(CTX, "M1", SC["REVIEWER_CENTRAL"], 6, "0")["payment"]), D("36742.28"))

    def test_naive_division(self):
        naive = ic.scenario(CTX, "M1", growth=SC["SPONSOR"])["dL"]["MARGIN"] / 6
        self.assertEqual(q2(naive), D("28311.98"))

    def test_caps(self):
        self.assertEqual([a["min_n"] for a in ic.affordability_table(CTX)], [4, 9, 8, 3, 6, 5])

    def test_attribution_orders(self):
        at = ic.attribution(CTX)
        self.assertEqual((q2(at["deficit_first"]["DEFICIT"]), q2(at["deficit_first"]["RATE"])), (D("33883.61"), D("-349.95")))
        self.assertEqual((q2(at["rate_first"]["RATE"]), q2(at["rate_first"]["DEFICIT"])), (D("-138.37"), D("33672.04")))

    def test_attribution_shapley(self):
        at = ic.attribution(CTX)
        self.assertEqual((q2(at["shapley"]["DEFICIT"]), q2(at["shapley"]["RATE"])), (D("33777.82"), D("-244.16")))

    def test_attribution_residuals_zero(self):
        self.assertTrue(all(abs(x) < D("1e-20") for x in ic.attribution(CTX)["residuals"]))

    def test_attribution_order_gap(self):
        self.assertEqual(q2(ic.attribution(CTX)["order_gap"]), D("211.58"))


def _mk_grid(key, vals):
    def t(self):
        r = ic.grid_row(CTX, key[0], key[1], key[2])
        self.assertEqual((q2(r["base"]), q2(r["low"]), q2(r["increase"])), tuple(D(v) for v in vals))
    return t


for _k, _v in GRID.items():
    setattr(TestContributions, f"test_grid_{_k[0]}_{_k[1]}_{_k[2].replace('.', '')}", _mk_grid(_k, _v))


class TestChallengeLog(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(CL["counts"], {"SUPPORTED": 4, "PRECISION_UNSUPPORTED": 1, "NOT_SUPPORTED": 10, "SUPPORTED_CONDITIONAL": 2,
                                        "CONDITIONAL_ON_MISSING_INPUTS": 2, "INDICATOR_OF_BIAS": 1, "REFUSED_INAPPLICABLE_DC_PLAN": 1,
                                        "REFUSED_MEASUREMENT_DATE_MISMATCH": 1, "OUT_OF_SCOPE_ADVICE": 1, "REFUSED_NOT_TRANSFERABLE": 1})

    def test_all_verdicts_known(self):
        self.assertTrue(all(r["verdict"] in ic.VERDICTS for r in CL["rows"]))

    def test_naive_false_accepts(self):
        self.assertEqual(len(CL["naive_false_accepts"]), 18)

    def test_naive_rejects_only_bad_arithmetic(self):
        self.assertEqual(sorted(k for k, v in CL["naive"].items() if v == "REJECT"), ["Q10", "Q11"])

    def test_q01_condition_label(self):
        self.assertEqual(ROWS["Q01"]["conditions"], ["label the figure as preliminary (I02)"])

    def test_q08_conditions(self):
        self.assertEqual(ROWS["Q08"]["conditions"], ["I05", "I10", "I11"])

    def test_conditional_claims_name_method(self):
        for q in ("Q04", "Q09"):
            self.assertIn("I05", ROWS[q]["conditions"][0])

    def test_q19_detail(self):
        self.assertEqual(ROWS["Q19"]["detail"], "347511.18 v 169871.91")

    def test_q20_detail(self):
        self.assertEqual(ROWS["Q20"]["detail"], "stressed deficit 744959.21")


def _mk_claim(cid, verdict):
    def t(self):
        self.assertEqual(ROWS[cid]["verdict"], verdict)
    return t


for _c, _v in EXPECTED.items():
    setattr(TestChallengeLog, f"test_claim_{_c}", _mk_claim(_c, _v))


class TestInputsIndependence(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(ic.inputs_register(CTX)["counts"], {"GOVERNED": 2, "PRELIMINARY": 4, "MISSING": 7, "OBSERVED": 1})

    def test_actuary_pending(self):
        self.assertEqual(ic.inputs_register(CTX)["actuary_pending"], ["I02", "I05", "I06", "I07", "I08", "I09"])

    def test_sponsor_missing(self):
        self.assertEqual(ic.inputs_register(CTX)["sponsor_missing"], ["I10", "I11"])

    def test_trustee_missing(self):
        self.assertEqual(ic.inputs_register(CTX)["trustee_missing"], ["I12"])

    def test_only_halloran_eligible(self):
        self.assertEqual([x["name"] for x in ic.independence(CTX) if x["eligible"]], ["C. Halloran"])

    def test_castellano_reasons(self):
        x = next(x for x in ic.independence(CTX) if x["name"] == "F. Castellano")
        self.assertEqual(x["reasons"], ["INVOLVED_IN_WORK", "EMPLOYED_BY_SPONSOR", "CANNOT_TAKE_RESPONSIBILITY_FOR_WORK"])

    def test_whitfield_reasons(self):
        x = next(x for x in ic.independence(CTX) if x["name"] == "J. Whitfield")
        self.assertEqual(x["reasons"], ["INVOLVED_IN_WORK", "ADVISES_SPONSOR"])

    def test_involved_reviewer_cannot_sign(self):
        c = copy.deepcopy(CTX)
        c["reviewer_candidates"][0]["involvement"] = ["drafted the management range"]
        self.assertEqual(ic.signoff(c)["status"], "CANNOT_SIGN")


class TestEvidenceRecommendation(unittest.TestCase):
    def test_ev_count(self):
        self.assertEqual(len(EV), 7)

    def test_ev2_threshold(self):
        self.assertEqual(q4(EV["EV2"]["threshold"] * 100), D("3.1792"))

    def test_ev2_median_below(self):
        self.assertTrue(EV["EV2"]["changes"])

    def test_ev3_data_cannot_flip_alone(self):
        self.assertFalse(EV["EV3"]["changes"])
        self.assertEqual(q4(EV["EV3"]["threshold"] * 100), D("0.9851"))

    def test_ev5(self):
        self.assertEqual(q2(EV["EV5"]["threshold"]), D("162417.21"))

    def test_ev6(self):
        self.assertEqual(q2(EV["EV6"]["threshold"]), D("116483.59"))

    def test_ev7(self):
        self.assertTrue(EV["EV7"]["changes"])

    def test_decision(self):
        self.assertEqual(ic.recommendation(CTX)["decision"], "NO_CHANGE_NOW_CONDITIONAL_SCHEDULE_AGREED")

    def test_schedule(self):
        s = ic.recommendation(CTX)["conditional_schedule_6y"]
        self.assertEqual([q2(s[k]) for k in ("BASE", "REVIEWER_CENTRAL", "REVIEWER_LOW", "SPONSOR")],
                         [D("22159.15"), D("36742.28"), D("49019.86"), D("55692.81")])

    def test_sponsor_outside(self):
        self.assertTrue(ic.recommendation(CTX)["sponsor_outside_supported_range"])

    def test_conditions_cover_pending(self):
        covered = {i for v in ic.conditions(CTX) for i in v["inputs"]}
        self.assertTrue(set(ic.inputs_register(CTX)["not_final"]) - {"I02"} <= covered)


class TestWorkpaper(unittest.TestCase):
    def test_signoff(self):
        self.assertEqual(ic.signoff(CTX)["status"], "SIGNED_SUBJECT_TO_CONDITIONS")

    def test_unconditional_when_all_final(self):
        c = copy.deepcopy(CTX)
        for r in c["inputs"]:
            r["status"] = "GOVERNED"
        self.assertEqual(ic.signoff(c)["status"], "UNCONDITIONAL")

    def test_missing_section_blocks(self):
        secs = [s for s in CTX["workpaper_sections"] if s != "LIMITATIONS"]
        self.assertEqual(ic.signoff(CTX, secs)["status"], "CANNOT_SIGN")

    def test_chain_ok(self):
        v = ic.verify_chain(ic.chain(ic.workpaper(CTX)["entries"]))
        self.assertEqual((v["ok"], v["length"], v["head"]), (True, 15, "4be0f73baff3bb1a"))

    def test_tamper_detected(self):
        ch = ic.chain(ic.workpaper(CTX)["entries"])
        ch[7] = dict(ch[7], text=ch[7]["text"].replace("M1", "M2", 1))
        self.assertEqual(ic.verify_chain(ch), {"ok": False, "first_bad": 8})

    def test_sections_order(self):
        self.assertEqual([e["section"] for e in ic.workpaper(CTX)["entries"]], CTX["workpaper_sections"])

    def test_complete(self):
        self.assertTrue(ic.completeness(CTX)["complete"])

    def test_incomplete_when_finding_dropped(self):
        c = copy.deepcopy(CTX)
        c["findings"] = [f for f in c["findings"] if f["id"] != "RF2"]
        self.assertEqual(ic.completeness(c)["unaddressed_rejections"], ["Q12"])

    def test_finding_without_owner(self):
        c = copy.deepcopy(CTX)
        c["findings"][0]["owner"] = ""
        self.assertEqual(ic.completeness(c)["bad_findings"], ["RF1"])

    def test_fingerprint_stable(self):
        self.assertEqual(ic.fingerprint(CTX), ic.fingerprint(ic.load()))

    def test_no_advice_in_scope(self):
        self.assertIn("not legal, actuarial or audit advice", ic.workpaper(CTX)["entries"][1]["text"])


class TestBugsAndOracle(unittest.TestCase):
    def test_oracle_all_pass(self):
        self.assertEqual(ORA["failed"], [])
        self.assertEqual(ORA["passed"], ORA["total"])

    def test_oracle_count(self):
        self.assertEqual(ORA["total"], 34)

    def test_bug_a_caught(self):
        self.assertIn("S1_change", BUGS["a"])

    def test_bug_a_effect(self):
        e = ic.bug_effects(CTX)["a"]
        self.assertEqual((q2(e["s1_change"]), q2(e["understatement"])), (D("45865.42"), D("124006.49")))

    def test_bug_b_caught(self):
        self.assertEqual(BUGS["b"], ["range_up", "range_down", "range_high", "range_low"])

    def test_bug_b_effect(self):
        e = ic.bug_effects(CTX)["b"]
        self.assertEqual((q2(e["low"]), q2(e["high"])), (D("29883.92"), D("273509.74")))

    def test_bug_c_caught(self):
        self.assertEqual(BUGS["c"], ["dc_refusal"])

    def test_bug_c_effect(self):
        self.assertEqual(ic.bug_effects(CTX)["c"]["verdict"], "SUPPORTED")

    def test_bugs_do_not_leak(self):
        self.assertEqual(oracle.run()["failed"], [])

    def test_main_runs(self):
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(ic.main([]), 0)
        self.assertIn("fingerprint", buf.getvalue())


def _mk_oracle(name):
    def t(self):
        c = next(c for c in ORA["checks"] if c[0] == name)
        self.assertTrue(c[1], c)
    return t


for _c in ORA["checks"]:
    setattr(TestBugsAndOracle, f"test_oracle_{_c[0]}", _mk_oracle(_c[0]))


if __name__ == "__main__":
    unittest.main()
