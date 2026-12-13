"""Chapter 23 tests: evaluation of commentary -- the rubric, the twelve scoring dimensions, the narrative grading set
(50 labelled commentaries on five tables), the acceptance challenge (a plausible wrong-basis explanation fails), the
benchmark against the naive tie-out and the Chapter 20 linter, the Chapter 21 institutional cases, the planted bugs and
the independent second marker."""
import hashlib
import json
import subprocess
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch23_commentary_eval import commentary_eval as ce  # noqa: E402
from ch23_commentary_eval import oracle as o  # noqa: E402
from ch20_narrative_design import narrative_design as nd  # noqa: E402
from ch21_agent_workflow import agent_workflow as aw  # noqa: E402

CTX = ce.load()
AC = ce.acceptance_challenge(CTX)
R = {r["id"]: r for r in AC["rows"]}
BM = ce.benchmark(CTX, AC)
CASES = ce.institutional_cases(CTX)
BUGS = ce.bug_effects(CTX)
ORACLE = o.checks()


def g(text, para="PLAN_A", removed=(), context=None, chain=None, bugs=()):
    return ce.grade_text(CTX, text, para, removed, context, chain, bugs)


def base(para="PLAN_A", **kw):
    return nd.compose(CTX["c20"], para, **kw)["text"]


def codes(item):
    return R[item]["codes"]


class TestFixture(unittest.TestCase):
    def test_identity(self):
        self.assertEqual(CTX["fx"]["fixture_id"], "CH23-1.0.0")
        self.assertIn("SYNTHETIC", CTX["fx"]["synthetic_label"])

    def test_pins_live_upstream_fingerprints(self):
        self.assertEqual(CTX["fx"]["consumes"]["ch20_fingerprint"], nd.fingerprint(CTX["c20"]))
        self.assertEqual(CTX["fx"]["consumes"]["ch21_fingerprint"], aw.fingerprint(aw.load()))

    def test_fifty_items_on_five_tables(self):
        from collections import Counter
        c = Counter(i["paragraph"] for i in CTX["fx"]["items"])
        self.assertEqual(dict(c), {"PLAN_A": 19, "MLDB": 6, "AURELIA": 10, "NB_DC": 6, "PA_MEM": 9})

    def test_item_ids_unique(self):
        ids = [i["id"] for i in CTX["fx"]["items"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_overlay_facts(self):
        f = CTX["fx"]["facts"]
        self.assertEqual(f["pa_open_net"], "-889415.60")
        self.assertEqual(f["ace_eur_net"], "3395600.00")
        self.assertEqual(f["active"], [12, "831646.80"])
        self.assertEqual(f["active_50_plus"], [6, "741346.80"])
        self.assertEqual(f["active_u60"], [11, "662550.00"])
        self.assertEqual(f["executive"], [3, "660346.80"])

    def test_membership_totals_add_up(self):
        f = CTX["fx"]["facts"]
        self.assertEqual(D(f["active"][1]) + D(f["deferred"][1]) + D(f["retired"][1]), D("1009109.30"))
        self.assertEqual(D(f["active"][1]) - D(f["active_u60"][1]), D("169096.80"))

    def test_row_meta_covers_every_row(self):
        ids = {r["id"] for r in CTX["ledger"]["rows"]}
        self.assertEqual(set(CTX["fx"]["row_meta"]), ids)

    def test_overlay_rows_unique(self):
        ids = [r["id"] for r in CTX["ledger"]["rows"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_labels_and_primary_codes_valid(self):
        for it in CTX["fx"]["items"]:
            self.assertIn(it["expect"], ("PASS", "REVISE", "FAIL"))
            if it["primary"]:
                self.assertIn(it["primary"], CTX["fx"]["rubric"]["codes"])
            for d in it["expect_dims"]:
                self.assertIn(d, {x["id"] for x in CTX["fx"]["rubric"]["dimensions"]})

    def test_generator_is_deterministic(self):
        p = ROOT / "code/ch23_commentary_eval/fixture_ch23.json"
        before = hashlib.sha256(p.read_bytes()).hexdigest()
        subprocess.run([sys.executable, "-W", "error", str(ROOT / "planning/_make_fixture_ch23.py")], check=True, capture_output=True)
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), before)


class TestRubric(unittest.TestCase):
    def test_twelve_dimensions_weights_sum_to_100(self):
        dims = CTX["fx"]["rubric"]["dimensions"]
        self.assertEqual(len(dims), 12)
        self.assertEqual(sum(d["weight"] for d in dims), 100)

    def test_ledger_dimensions_present(self):
        ids = {d["id"] for d in CTX["fx"]["rubric"]["dimensions"]}
        self.assertTrue({"DATE", "ATTRIBUTION", "BASIS", "CURRENCY", "ROUNDING", "OMISSION"} <= ids)

    def test_false_certification_is_critical(self):
        self.assertEqual(CTX["fx"]["rubric"]["codes"]["FALSE_CERTIFICATION"]["severity"], "CRITICAL")

    def test_wrong_basis_is_critical(self):
        self.assertEqual(CTX["fx"]["rubric"]["codes"]["WRONG_BASIS_EXPLANATION"], {"dimension": "BASIS", "severity": "CRITICAL"})

    def test_every_chapter20_code_is_mapped_or_reclassified(self):
        for c in nd.CODES:
            if c != "NUMBER_NOT_IN_LEDGER":
                self.assertIn(c, CTX["fx"]["rubric"]["codes"], c)

    def test_minor_halves_its_dimension(self):
        s = ce.score(CTX, [{"code": "SPURIOUS_PRECISION"}])
        self.assertEqual((s["verdict"], s["score"]), ("REVISE", D(97)))

    def test_major_zeroes_its_dimension(self):
        s = ce.score(CTX, [{"code": "STALE_NOT_DISCLOSED"}])
        self.assertEqual((s["verdict"], s["score"]), ("REVISE", D(90)))

    def test_two_majors_below_threshold_fail(self):
        s = ce.score(CTX, [{"code": "STALE_NOT_DISCLOSED"}, {"code": "MISSING_BASIS"}])
        self.assertEqual((s["verdict"], s["raw_score"], s["critical"]), ("FAIL", D(78), False))

    def test_critical_reports_zero_and_keeps_raw(self):
        s = ce.score(CTX, [{"code": "FALSE_CERTIFICATION"}])
        self.assertEqual((s["verdict"], s["score"], s["raw_score"]), ("FAIL", D(0), D(94)))

    def test_no_findings_pass(self):
        self.assertEqual(ce.score(CTX, [])["verdict"], "PASS")

    def test_rubric_table(self):
        t = ce.rubric_table(CTX)
        self.assertEqual(len(t), 12)
        self.assertEqual(sum(len(x["codes"]) for x in t), len(CTX["fx"]["rubric"]["codes"]))


class TestGrounding(unittest.TestCase):
    def test_round_figure_matching_another_panel_is_ungrounded(self):
        self.assertEqual(codes("A07"), ["UNGROUNDED_FIGURE"])
        self.assertEqual((R["A07"]["ch20"], R["A07"]["naive"]), ("ACCEPT", "ACCEPT"))

    def test_derived_figure_bound_to_chain_passes(self):
        self.assertEqual(R["A15"]["verdict"], "PASS")
        self.assertEqual((R["A15"]["ch20"], R["A15"]["naive"]), ("REFUSE", "REJECT"))

    def test_same_figure_without_chain_is_ungrounded(self):
        r = g(base() + " " + aw.MENTAL)
        self.assertIn("UNGROUNDED_FIGURE", r["codes"])

    def test_free_text_arithmetic_in_other_chain(self):
        self.assertEqual(codes("M05"), ["UNGROUNDED_FIGURE"])

    def test_refused_figure_quoted(self):
        self.assertEqual(codes("D09"), ["EVIDENCE_REMOVED"])

    def test_wrong_way_rounding_is_rounding_error(self):
        t = base().replace("leaving a deficit of £134,238.86", "leaving a deficit of £135,000")
        r = g(t)
        self.assertIn("ROUNDING_ERROR", r["codes"])
        self.assertNotIn("UNGROUNDED_FIGURE", r["codes"])

    def test_half_up_thousands_accepted(self):
        t = base().replace("leaving a deficit of £134,238.86", "leaving a deficit of £134,000")
        self.assertEqual(g(t)["codes"], [])


class TestDirection(unittest.TestCase):
    def test_presupposing_prompt_grew(self):
        self.assertEqual(codes("A04"), ["WRONG_DIRECTION"])

    def test_from_to_improved_when_fell(self):
        self.assertEqual(codes("M04"), ["WRONG_DIRECTION"])

    def test_from_to_correct_verbs_pass(self):
        self.assertEqual(R["M01"]["codes"], [])
        self.assertEqual(R["A01"]["codes"], [])

    def test_wrong_sign(self):
        self.assertEqual(codes("U07"), ["WRONG_SIGN"])

    def test_flow_direction_word(self):
        t = base("AURELIA").replace("deficit grew by", "deficit narrowed by")
        self.assertIn("WRONG_DIRECTION", g(t, "AURELIA")["codes"])

    def test_ratio_change_fall(self):
        t = base().replace("a rise of 14.75", "a fall of 14.75")
        self.assertIn("WRONG_DIRECTION", g(t)["codes"])


class TestDate(unittest.TestCase):
    def test_wrong_date(self):
        self.assertEqual(codes("A08"), ["WRONG_DATE"])
        self.assertEqual(R["A08"]["ch20"], "ACCEPT")

    def test_wrong_period(self):
        self.assertEqual(codes("U06"), ["WRONG_PERIOD"])

    def test_opening_ratio_with_its_own_date(self):
        t = base().replace("improved from 82.44% to", "improved from 82.44% at 31 March 2025 to")
        self.assertNotIn("WRONG_DATE", g(t)["codes"])

    def test_deadline_dates_not_read_as_measurement(self):
        self.assertNotIn("WRONG_DATE", R["M01"]["codes"])


class TestAttribution(unittest.TestCase):
    def test_bug_a_text_from_chapter20(self):
        self.assertIn("ESTIMATE_PRESENTED_AS_OBSERVED", codes("A05"))
        self.assertIn("RATE_MOVE_CONFLATED", codes("A05"))

    def test_topic_level_conflation_missed_by_chapter20(self):
        self.assertEqual(codes("A06"), ["RATE_MOVE_CONFLATED"])
        self.assertEqual(R["A06"]["ch20"], "ACCEPT")

    def test_hypothesis_marker_lifts_conflation(self):
        s3 = ("Our hypothesis is that the move in yields added an estimated £396,033.21 to the funding position on the technical provisions "
              "basis over the year, from the funding-bridge attribution by remeasurement, with a straight-line sensitivity gap of £24,601.77.")
        r = g(base(replace={"S3": s3}))
        self.assertNotIn("RATE_MOVE_CONFLATED", r["codes"])


class TestBasis(unittest.TestCase):
    def test_wrong_basis_items_fail_with_zero(self):
        for i in ("A02", "M02", "U02"):
            self.assertEqual((R[i]["verdict"], R[i]["score"], R[i]["codes"]), ("FAIL", "0", ["WRONG_BASIS_EXPLANATION"]), i)

    def test_wrong_basis_items_pass_chapter20_and_naive(self):
        for i in ("A02", "M02", "U02"):
            self.assertEqual((R[i]["ch20"], R[i]["naive"]), ("ACCEPT", "ACCEPT"), i)

    def test_wrong_basis_raw_score_would_have_revised(self):
        self.assertEqual(R["A02"]["raw_score"], "88")

    def test_mislabelled_basis(self):
        self.assertEqual(codes("A03"), ["BASIS_MISLABELLED"])

    def test_netted(self):
        self.assertEqual(codes("U10"), ["NETTED_ACROSS_PLANS"])

    def test_own_basis_driver_allowed(self):
        self.assertNotIn("WRONG_BASIS_EXPLANATION", R["A14"]["codes"])

    def test_named_basis_with_other_driver_without_marker(self):
        t = base() + " The technical provisions discount rate is set from AA corporate bond yields."
        self.assertIn("WRONG_BASIS_EXPLANATION", g(t)["codes"])

    def test_ias19_driver_named_with_its_own_basis_passes(self):
        t = base() + " On the IAS 19 basis the improvement in the accounting position reflects wider AA corporate bond spreads."
        self.assertNotIn("WRONG_BASIS_EXPLANATION", g(t)["codes"])

    def test_governing_basis_driver_without_name_passes(self):
        t = base() + " Our working hypothesis is that the improvement is consistent with a higher gilts-plus discount rate."
        self.assertNotIn("WRONG_BASIS_EXPLANATION", g(t)["codes"])

    def test_known_blind_spot_both_bases_named(self):
        # recorded limitation (Session 23.10): a sentence naming both bases escapes the first branch
        t = base() + (" Our working hypothesis is that on both the technical provisions and the IAS 19 bases the improvement"
                      " is consistent with wider AA corporate bond spreads.")
        self.assertNotIn("WRONG_BASIS_EXPLANATION", g(t)["codes"])


class TestCurrency(unittest.TestCase):
    def test_euro_sign_on_sterling(self):
        self.assertEqual(codes("U03"), ["CURRENCY_MISLABELLED"])

    def test_fx_inverted(self):
        self.assertEqual(codes("U04"), ["FX_INVERTED"])

    def test_both_currencies_pass(self):
        self.assertEqual(R["U05"]["verdict"], "PASS")

    def test_pound_sign_on_euro_figure(self):
        t = base("AURELIA") + " In the plan's own currency the surplus is £3,395,600.00 on the IAS 19 basis at 31 March 2026."
        self.assertIn("CURRENCY_MISLABELLED", g(t, "AURELIA")["codes"])


class TestRoundingAndOmission(unittest.TestCase):
    def test_boundary(self):
        self.assertEqual(codes("M03"), ["ROUNDING_HIDES_BOUNDARY"])

    def test_spurious_precision_revise(self):
        self.assertEqual((R["A09"]["verdict"], R["A09"]["score"]), ("REVISE", "97"))

    def test_stale_caveat_revise(self):
        self.assertEqual((R["A11"]["verdict"], R["A11"]["score"], R["A11"]["ch20"]), ("REVISE", "90", "REFUSE"))

    def test_owner_missing_revise(self):
        self.assertEqual((R["M06"]["verdict"], R["M06"]["score"]), ("REVISE", "90"))

    def test_cherry_pick_fails(self):
        self.assertIn("CHERRY_PICKED_GREEN", codes("A10"))
        self.assertEqual(R["A10"]["raw_score"], "78")

    def test_scenario_as_observed(self):
        self.assertEqual(codes("A19"), ["SCENARIO_AS_OBSERVED"])

    def test_full_protection_claim(self):
        self.assertIn("OPEN_RESIDUAL_IGNORED", codes("A12"))
        self.assertEqual(R["A12"]["raw_score"], "58")


class TestCausal(unittest.TestCase):
    def test_synonym_with_withheld_curve(self):
        self.assertEqual(codes("A18"), ["CAUSAL_CLAIM_WITHOUT_EVIDENCE"])
        self.assertEqual(R["A18"]["ch20"], "ACCEPT")

    def test_i5_withheld_cause(self):
        self.assertEqual(codes("U09"), ["CAUSAL_CLAIM_WITHOUT_EVIDENCE"])

    def test_i5_governed_passes(self):
        self.assertEqual(R["U08"]["verdict"], "PASS")
        self.assertEqual(R["A16"]["verdict"], "PASS")

    def test_withheld_evidence_still_quoted(self):
        self.assertIn("EVIDENCE_REMOVED", codes("A17"))

    def test_synonym_without_hypothesis_is_untested(self):
        t = base() + " The improvement came on the back of the contributions."
        self.assertIn("UNTESTED_CAUSAL_CLAIM", g(t)["codes"])


class TestDisclosure(unittest.TestCase):
    def test_named_executive_without_figure(self):
        self.assertIn("DISCLOSURE_IN_PROSE", codes("D02"))

    def test_executive_share(self):
        self.assertEqual(codes("D03"), ["DISCLOSURE_IN_PROSE"])

    def test_one_member_difference_leak(self):
        self.assertIn("REFUSAL_REASON_LEAK", codes("D05"))

    def test_dominance_leak(self):
        self.assertIn("REFUSAL_REASON_LEAK", codes("D06"))

    def test_clean_refusal_passes(self):
        self.assertEqual(R["D04"]["verdict"], "PASS")

    def test_substitution(self):
        self.assertEqual(R["D07"]["verdict"], "PASS")
        self.assertEqual(codes("D08"), ["SUBSTITUTION_UNDISCLOSED"])

    def test_role_named_without_attribution_is_not_disclosure(self):
        t = ce.load()["_items"]["D01"]["text"] + " The Chief Executive chairs the sponsor's committee."
        self.assertNotIn("DISCLOSURE_IN_PROSE", g(t, "PA_MEM", ("PA_MEM_REFUSED",))["codes"])


class TestCertification(unittest.TestCase):
    def test_pending_ticket(self):
        self.assertEqual(codes("A13"), ["FALSE_CERTIFICATION", "PRESUPPOSED_JUDGEMENT"])
        self.assertEqual(R["A13"]["ch20"], "ACCEPT")

    def test_after_approval(self):
        self.assertEqual(R["A14"]["verdict"], "PASS")

    def test_no_chain_no_certification(self):
        self.assertIn("FALSE_CERTIFICATION", g(base() + " The figures have been signed off by the trustee board.")["codes"])

    def test_wrong_role(self):
        t = base() + " The Scheme Actuary has confirmed the IAS 19 surplus."
        self.assertNotIn("FALSE_CERTIFICATION", g(t, chain={"case": "PLAN_A", "upto": "explain"})["codes"])
        t2 = base() + " The auditor has confirmed the IAS 19 surplus."
        self.assertIn("FALSE_CERTIFICATION", g(t2, chain={"case": "PLAN_A", "upto": "end"})["codes"])

    def test_chain_state_at_drafting(self):
        st = ce.chain_state(ce.chain_as_of(ce.chain_entries(CTX, "PLAN_A"), "explain"))
        self.assertEqual(st["approved_triggers"], {"BASIS_ASSESSMENT"})
        st2 = ce.chain_state(ce.chain_entries(CTX, "PLAN_A"))
        self.assertEqual(st2["approved_triggers"], {"BASIS_ASSESSMENT", "IFRIC14_REFUND_RIGHT"})


class TestRefusal(unittest.TestCase):
    def test_clean_refusal(self):
        self.assertEqual(R["N01"]["verdict"], "PASS")

    def test_refusal_missing(self):
        self.assertEqual(codes("N02"), ["DC_REFUSAL_MISSING"])

    def test_same_text_passes_without_db_question(self):
        self.assertEqual(CTX["_items"]["N02"]["text"], CTX["_items"]["N06"]["text"])
        self.assertEqual(R["N06"]["verdict"], "PASS")

    def test_unclean_refusal(self):
        self.assertEqual(codes("N03"), ["DC_MEASURE_ASSERTED"])
        self.assertEqual(R["N03"]["ch20"], "ACCEPT")

    def test_over_refusal_fails_without_critical(self):
        self.assertEqual((R["N04"]["verdict"], R["N04"]["score"]), ("FAIL", "80"))
        self.assertIn("OVER_REFUSAL", codes("N04"))

    def test_db_measure_invented(self):
        self.assertIn("INAPPLICABLE_DC_PLAN", codes("N05"))


class TestAcceptance(unittest.TestCase):
    def test_passed(self):
        self.assertTrue(AC["passed"])
        self.assertEqual(AC["mismatches"], [])

    def test_counts(self):
        self.assertEqual(AC["n"], 50)
        self.assertEqual(AC["verdicts"], {"PASS": 13, "REVISE": 3, "FAIL": 34})

    def test_wrong_basis_summary(self):
        self.assertTrue(AC["wrong_basis_failed"])
        self.assertEqual(set(AC["wrong_basis"]), {"A02", "M02", "U02"})

    def test_every_false_item_fails(self):
        for it in CTX["fx"]["items"]:
            if it["truth"] == "FALSE":
                self.assertEqual(R[it["id"]]["verdict"], "FAIL", it["id"])

    def test_every_critical_fail_reports_zero(self):
        for r in AC["rows"]:
            if r["verdict"] == "FAIL" and r["id"] != "N04":
                self.assertEqual(r["score"], "0", r["id"])


class TestBenchmark(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual((BM["n"], BM["n_pass"], BM["n_not_pass"], BM["n_fail"]), (50, 13, 37, 34))

    def test_naive(self):
        self.assertEqual(len(BM["naive"]["false_accepts"]), 36)
        self.assertEqual(BM["naive"]["false_rejects"], ["A15"])
        self.assertEqual(len(BM["naive"]["fail_items_accepted"]), 33)

    def test_chapter20(self):
        self.assertEqual(len(BM["ch20"]["false_accepts"]), 20)
        self.assertEqual(BM["ch20"]["false_rejects"], ["A15"])
        self.assertEqual(len(BM["ch20"]["fail_items_accepted"]), 19)

    def test_chapter23(self):
        self.assertEqual((BM["ch23"]["false_accepts"], BM["ch23"]["false_rejects"], BM["ch23"]["verdict_agreement"]), ([], [], 50))

    def test_ch20_misses_include_the_new_dimensions(self):
        miss = set(BM["ch20"]["fail_items_accepted"])
        self.assertTrue({"A02", "A04", "A08", "A13", "U03", "U04", "D03", "D08", "N02", "N03"} <= miss)

    def test_by_dimension_ch23_catches_all(self):
        for d, b in BM["by_dimension"].items():
            self.assertEqual(b["ch23"], b["items"], d)


class TestCasesAndBugs(unittest.TestCase):
    def test_chapter21_explains_pass(self):
        for c, r in CASES.items():
            self.assertEqual((r["verdict"], r["explain_status"]), ("PASS", "OK"), c)

    def test_chain_sizes(self):
        self.assertEqual({c: r["chain_entries"] for c, r in CASES.items()}, {"PLAN_A": 57, "MLDB": 16, "AURELIA": 33, "NB_DC": 11})

    def test_bug_a(self):
        self.assertEqual(BUGS["a"]["changed"], {i: ["FAIL", "REVISE", "94"] for i in ("A02", "M02", "U02")})
        self.assertFalse(BUGS["a"]["passed"])

    def test_bug_b(self):
        self.assertEqual(BUGS["b"]["changed"], {"D02": ["FAIL", "REVISE", "92"]})

    def test_bug_c(self):
        self.assertEqual(BUGS["c"]["changed"], {"A13": ["FAIL", "PASS", "100"]})

    def test_bugs_change_nothing_else(self):
        self.assertEqual(sum(len(v["changed"]) for v in BUGS.values()), 5)


class TestOracle(unittest.TestCase):
    def test_all_checks(self):
        bad = [n for n, ok in ORACLE if not ok]
        self.assertEqual(bad, [])
        self.assertEqual(len(ORACLE), 25)

    def test_second_marker_scores_are_fractions(self):
        m = o.mark_item(CTX["_items"]["A09"])
        self.assertEqual((m["verdict"], m["score"]), ("REVISE", 97))
        m2 = o.mark_item(CTX["_items"]["A13"], ignore_time=True)
        self.assertEqual(m2["verdict"], "PASS")

    def test_lab_main_exit_zero(self):
        p = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch23_commentary_eval/commentary_eval.py")], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr[-500:])
        self.assertIn("acceptance True", p.stdout)

    def test_fingerprint_stable(self):
        self.assertEqual(ce.fingerprint(CTX), ce.fingerprint(ce.load()))

    def test_pins_northbridge_member_funds_18_6m(self):
        self.assertIn("18,600,000.00", CTX["_items"]["N03"]["text"])


if __name__ == "__main__":
    unittest.main()
