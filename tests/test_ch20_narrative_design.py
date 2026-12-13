"""Chapter 20 tests: narrative design -- epistemic tags, the committee-paragraph composer, the narrative-claim linter,
planted bugs, institutional cases, Investigation I5, tie-outs to Chapters 12-19 and the acceptance challenge."""
import json
import subprocess
import sys
import unittest
from decimal import Decimal as D
from fractions import Fraction as Fr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch20_narrative_design import narrative_design as nd  # noqa: E402
from ch20_narrative_design import oracle as o  # noqa: E402

CTX = nd.load()
FX = o.load()
AC = nd.acceptance_challenge(CTX)
ACR = {r["id"]: r for r in AC["rows"]}
GOV = {p: nd.compose(CTX, p) for p in nd.COMPOSERS}


def lint(text, para="PLAN_A", removed=()):
    return nd.lint(CTX, text, para, removed)


def fd(x):
    return D(x.numerator) / D(x.denominator)


class TestFixture(unittest.TestCase):
    def test_identity(self):
        self.assertEqual(CTX["fixture_id"], "CH20-1.0.0")
        self.assertIn("SYNTHETIC", CTX["synthetic_label"])
        self.assertEqual(CTX["reviewer"], "Committee chair")
        self.assertEqual(CTX["as_at"], "2026-03-31")

    def test_consumes_chapters_12_to_19(self):
        self.assertEqual(CTX["consumes"], [f"CH{n}-1.0.0" for n in range(12, 20)])

    def test_rebuild_is_deterministic(self):
        path = ROOT / "code/ch20_narrative_design/fixture_ch20.json"
        before = path.read_bytes()
        subprocess.run([sys.executable, "-W", "error", str(ROOT / "planning/_make_fixture_ch20.py")], check=True, capture_output=True)
        self.assertEqual(before, path.read_bytes())

    def test_every_row_has_a_known_tag(self):
        for r in CTX["rows"]:
            self.assertIn(r["tag"], CTX["tags"][:5], r["id"])

    def test_estimated_rows_carry_method_and_uncertainty(self):
        for r in CTX["rows"]:
            if r["tag"] == "ESTIMATED_CONTRIBUTION":
                self.assertTrue(r["method_phrases"], r["id"])
                has_band = any(a["role"] == "uncertainty" for a in r["aux"].values())
                self.assertTrue(has_band or r["uncertainty_phrases"], r["id"])

    def test_row_ids_unique_and_rows_count(self):
        ids = [r["id"] for r in CTX["rows"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 57)

    def test_every_red_dimension_has_an_action(self):
        for p, plan in CTX["plans"].items():
            for d in plan["dimensions"]:
                if d["rag"] == "RED":
                    a = CTX["_actions"][d["action"]]
                    self.assertEqual(a["paragraph"], p)
                    self.assertTrue(a["owner"] and a["deadline"])

    def test_candidate_count_and_expectations(self):
        self.assertEqual(len(CTX["candidates"]), 26)
        self.assertEqual(sum(c["expect"] == "ACCEPT" for c in CTX["candidates"]), 7)
        for c in CTX["candidates"]:
            if c["expect"] == "REFUSE":
                self.assertIn(c["primary"], nd.CODES)


class TestKeyFigures(unittest.TestCase):
    def test_observed_rate_move_and_estimated_contribution(self):
        self.assertEqual(nd.value(CTX, "PA.MKT.NOMINAL_BP"), D("40.00"))
        self.assertEqual(nd.value(CTX, "PA.MKT.INFLATION_BP"), D("-10.00"))
        self.assertEqual(nd.value(CTX, "PA.EST.DISCOUNT_GBP"), D("396033.21"))
        self.assertEqual(nd.row(CTX, "PA.MKT.NOMINAL_BP")["tag"] if hasattr(nd, "row") else CTX["_rows"]["PA.MKT.NOMINAL_BP"]["tag"], "OBSERVED_MARKET")
        self.assertEqual(CTX["_rows"]["PA.EST.DISCOUNT_GBP"]["tag"], "ESTIMATED_CONTRIBUTION")

    def test_straight_line_gap(self):
        self.assertEqual(nd.aux(CTX, "PA.EST.DISCOUNT_GBP", "linear_financial"), D("436339.80"))
        self.assertEqual(nd.aux(CTX, "PA.EST.DISCOUNT_GBP", "exact_financial"), D("411738.03"))
        self.assertEqual(nd.aux(CTX, "PA.EST.DISCOUNT_GBP", "linear_gap"), D("24601.77"))

    def test_shapley_shares_and_ranges(self):
        self.assertEqual(nd.q2(nd.value(CTX, "PA.EST.DISCOUNT_PP")), D("7.22"))
        self.assertEqual(nd.q2(nd.aux(CTX, "PA.EST.DISCOUNT_PP", "min")), D("6.30"))
        self.assertEqual(nd.q2(nd.aux(CTX, "PA.EST.DISCOUNT_PP", "max")), D("8.34"))
        self.assertEqual(nd.q2(nd.value(CTX, "PA.EST.CONTRIB_PP")), D("9.69"))
        self.assertEqual(nd.q2(nd.aux(CTX, "PA.EST.CONTRIB_PP", "min")), D("8.74"))
        self.assertEqual(nd.q2(nd.aux(CTX, "PA.EST.CONTRIB_PP", "max")), D("10.81"))

    def test_basis_facts(self):
        self.assertEqual(nd.value(CTX, "PA.IAS19.NET"), D("340152.41"))
        self.assertEqual(nd.q2(nd.value(CTX, "PA.IAS19.RATIO")), D("107.89"))
        self.assertEqual(nd.value(CTX, "PA.IAS19.PL"), D("108879.96"))
        self.assertEqual(nd.value(CTX, "PA.TP.NET"), D("-134238.86"))
        self.assertEqual(nd.q2(nd.value(CTX, "PA.TP.RATIO")), D("97.19"))
        self.assertEqual(nd.q2(nd.value(CTX, "PA.TP.RATIO_CHANGE")), D("14.75"))

    def test_observed_cash(self):
        self.assertEqual(nd.value(CTX, "PA.CASH.EMPLOYER"), D("446000.00"))
        self.assertEqual(nd.value(CTX, "PA.CASH.BENEFITS"), D("216300.00"))
        self.assertEqual(nd.aux(CTX, "PA.CASH.BENEFITS", "pensions") + nd.aux(CTX, "PA.CASH.BENEFITS", "transfer"), D("216300.00"))

    def test_liquidity_scenario_rows(self):
        self.assertEqual(nd.value(CTX, "PA.LIQ.T0_100_GAP"), D("-44627.41"))
        self.assertEqual(nd.q2(nd.value(CTX, "PA.LIQ.T0_100_COV")), D("0.74"))
        self.assertEqual(nd.value(CTX, "PA.LIQ.T0_250_GAP"), D("-150176.46"))
        self.assertEqual(CTX["stress_week"]["closing"], "48.54")
        for k in ("PA.LIQ.T0_100_COV", "PA.LIQ.T0_100_GAP", "PA.SCN.SHOCK_100"):
            self.assertEqual(CTX["_rows"][k]["tag"], "SCENARIO_RESULT")

    def test_hedge_and_curve_shape(self):
        self.assertEqual(nd.q2(nd.value(CTX, "PA.HEDGE.RATIO")), D("73.31"))
        self.assertEqual(nd.q2(nd.aux(CTX, "PA.HEDGE.RATIO", "short_gap")), D("12.17"))
        self.assertEqual(nd.aux(CTX, "PA.HEDGE.RATIO", "masked"), D("227.59"))

    def test_private_markets_proxy(self):
        self.assertEqual(nd.value(CTX, "PA.PM.PROXY"), D("531431.00"))
        self.assertEqual(nd.aux(CTX, "PA.PM.PROXY", "half_width"), D("17831.80"))
        self.assertEqual(nd.value(CTX, "PA.PM.FINAL"), D("529700.00"))

    def test_institutional_rows(self):
        self.assertEqual(nd.q2(nd.value(CTX, "MLDB.TP.RATIO")), D("89.93"))
        self.assertEqual(nd.q2(nd.value(CTX, "MLDB.TP.RATIO_OPEN")), D("90.42"))
        self.assertEqual(nd.value(CTX, "AUK.IAS19.NET"), D("-2150000.00"))
        self.assertEqual(nd.q2(nd.value(CTX, "AUK.DEFICIT_PCT")), D("5.20"))
        self.assertEqual(nd.value(CTX, "ACE.IAS19.NET"), D("2952695.65"))
        self.assertEqual(nd.value(CTX, "AURELIA.NET_MEMO"), D("802695.65"))
        self.assertEqual(nd.value(CTX, "NB.REMIT.SHORT"), D("5350.00"))
        self.assertEqual(nd.value(CTX, "NB.UNIT.MOVE_BP"), D("380.00"))


class TestExtraction(unittest.TestCase):
    def test_significant_numbers_only(self):
        got = [n["raw"] for n in nd.extract("On 31 March 2026 at 14:00, under IAS 19 and T+0, two plans paid £1,000.00 and 40 basis points; ratio 0.74.")]
        self.assertEqual(got, ["£1,000.00", "40 basis points", "0.74"])

    def test_unit_classes(self):
        cls = [n["cls"] for n in nd.extract("£5.00, 5.00%, 5 basis points, 5 percentage points, 5.00 per cent, 5.00")]
        self.assertEqual(cls, ["GBP", "PCT", "BP", "PP", "PCT", None])

    def test_rounding_rule(self):
        self.assertTrue(nd.matches(D("396033.21"), D("396000"), 0))
        self.assertTrue(nd.matches(D("97.194144"), D("97.19"), 2))
        self.assertFalse(nd.matches(D("97.194144"), D("97.20"), 2))
        self.assertTrue(nd.matches(D("-134238.86"), D("134238.86"), 2))

    def test_unit_mismatch_refuses_a_collision(self):
        # 9.69 pp rounds to 10, but "10 basis points" must not tie to a percentage-point row
        r = lint("Over the year to 31 March 2026 the estimate moved by 10 basis points.", removed=["PA_CURVE"])
        self.assertIn("EVIDENCE_REMOVED", r["codes"])
        self.assertNotIn("PA.EST.CONTRIB_PP", r["rows_used"])

    def test_sentence_split_keeps_decimals(self):
        s = nd.sentences("The ratio was 97.19%. Cash was £446,000.00 in the year. Done.")
        self.assertEqual(len(s), 3)

    def test_oracle_scanner_agrees_on_governed_text(self):
        for p, c in GOV.items():
            mod = [(n["q"], n["dp"], n["cls"]) for s in nd.sentences(c["text"]) for n in nd.extract(s)]
            orc = [(fd(n["q"]), n["dp"], n["cls"]) for s in o.split_sentences(c["text"]) for n in o.scan_numbers(s)]
            self.assertEqual(mod, orc, p)

    def test_claims_table_tags(self):
        rows = nd.claims(CTX, GOV["PLAN_A"]["text"], "PLAN_A")
        tags = {r["raw"]: r["tag"] for r in rows}
        self.assertEqual(tags["40 basis points"], "OBSERVED_MARKET")
        self.assertEqual(tags["£396,033.21"], "ESTIMATED_CONTRIBUTION")
        self.assertEqual(tags["£446,000.00"], "OBSERVED_CASH")
        self.assertEqual(tags["£340,152.41"], "ACCOUNTING_BASIS_FACT")
        self.assertEqual(tags["0.74"], "SCENARIO_RESULT")
        self.assertTrue(all(r["row"] for r in rows))


class TestComposer(unittest.TestCase):
    def test_governed_paragraphs_accepted(self):
        for p, c in GOV.items():
            self.assertEqual(lint(c["text"], p)["codes"], [], p)

    def test_governed_paragraphs_pass_naive_too(self):
        for c in GOV.values():
            self.assertTrue(nd.naive_check(CTX, c["text"]))

    def test_plan_a_paragraph_mentions_every_red_with_owner(self):
        t = GOV["PLAN_A"]["text"]
        for s in ("£44,627.41", "£150,176.46", "Treasury ALCO", "20 April 2026", "stale 31 December 2025"):
            self.assertIn(s, t)

    def test_plan_a_separates_observed_and_estimated_sentences(self):
        sents = nd.sentences(GOV["PLAN_A"]["text"])
        mkt = [i for i, s in enumerate(sents) if "40 basis points" in s]
        est = [i for i, s in enumerate(sents) if "£396,033.21" in s]
        self.assertEqual(len(mkt), 1)
        self.assertEqual(len(est), 1)
        self.assertNotEqual(mkt, est)

    def test_word_counts_reasonable(self):
        w = {p: len(c["text"].split()) for p, c in GOV.items()}
        self.assertLess(w["NB_DC"], w["PLAN_A"])
        self.assertTrue(all(100 <= x <= 500 for x in w.values()), w)

    def test_curve_removed_composition_withholds_attribution(self):
        c = nd.compose(CTX, "PLAN_A", removed=["PA_CURVE"])
        self.assertNotIn("396,033.21", c["text"])
        self.assertIn("no cause is attributed", c["text"])
        self.assertEqual(lint(c["text"], removed=["PA_CURVE"])["codes"], [])

    def test_mldb_case(self):
        t = GOV["MLDB"]["text"]
        self.assertIn("89.93%", t)
        self.assertIn("schedule revision", t)
        self.assertIn("30 September 2026", t)

    def test_aurelia_case_shows_plans_separately(self):
        t = GOV["AURELIA"]["text"]
        self.assertIn("memo item only", t)
        self.assertIn("£2,150,000.00", t)
        self.assertIn("£2,952,695.65", t)

    def test_northbridge_case_refuses_db_measures(self):
        t = GOV["NB_DC"]["text"]
        self.assertIn("do not apply to a defined contribution plan", t)
        r = lint("Northbridge's funding ratio is stable in the quarter to 31 March 2026.", "NB_DC")
        self.assertIn("INAPPLICABLE_DC_PLAN", r["codes"])


class TestRules(unittest.TestCase):
    def base(self, para="PLAN_A", **kw):
        return nd.compose(CTX, para, **kw)["text"]

    def test_mixed_sentence_with_direct_verb(self):
        s = ("Gilt yields rose by 40 basis points over the year to 31 March 2026, which added an estimated 7.22 percentage points to the "
             "technical provisions funding level by the Shapley method, between 6.30 and 8.34 percentage points across attribution orders.")
        self.assertIn("MIXED_EPISTEMIC_SENTENCE", lint(self.base(replace={"S2": s}))["codes"])

    def test_mixed_sentence_allowed_when_contribution_named(self):
        self.assertEqual(ACR["C26"]["codes"], [])

    def test_scenario_markers(self):
        self.assertEqual(ACR["C08"]["codes"], ["SCENARIO_AS_OBSERVED"])

    def test_estimate_without_band(self):
        self.assertEqual(ACR["C07"]["codes"], ["ESTIMATE_WITHOUT_UNCERTAINTY"])

    def test_basis_mislabelled(self):
        self.assertEqual(ACR["C13"]["codes"], ["BASIS_MISLABELLED"])

    def test_missing_basis(self):
        s = "The hedge ratio is estimated at 73.31% on a parallel-shift PV01 measure, with a 12.17 percentage-point short-bucket gap."
        self.assertIn("MISSING_BASIS", lint(self.base(replace={"S7": s}))["codes"])

    def test_missing_period_paragraph_level(self):
        r = lint("Plan A shows a deficit of £134,238.86 on the technical provisions basis.")
        self.assertIn("MISSING_PERIOD", r["codes"])

    def test_stale_not_disclosed(self):
        self.assertEqual(ACR["C11"]["codes"], ["STALE_NOT_DISCLOSED"])

    def test_red_without_owner(self):
        self.assertEqual(ACR["C12"]["codes"], ["RED_WITHOUT_OWNER"])

    def test_rounding_hides_boundary_both_directions(self):
        self.assertEqual(ACR["C16"]["codes"], ["ROUNDING_HIDES_BOUNDARY"])
        s1 = nd.compose(CTX, "AURELIA")["slots"]["S1"].replace("5.20%", "5%")
        t = nd.compose(CTX, "AURELIA", replace={"S1": s1})["text"]
        self.assertIn("ROUNDING_HIDES_BOUNDARY", lint(t, "AURELIA")["codes"])

    def test_netted_across_plans(self):
        self.assertEqual(ACR["C17"]["codes"], ["NETTED_ACROSS_PLANS"])

    def test_untested_causal_claim_and_direct_verb_with_observed(self):
        self.assertEqual(ACR["C24"]["codes"], ["UNTESTED_CAUSAL_CLAIM"])
        s = "In the year to 31 March 2026 the employer's £446,000.00 of contributions drove the improvement."
        self.assertIn("UNTESTED_CAUSAL_CLAIM", lint(self.base(replace={"S4": s}))["codes"])

    def test_hypothesis_marker_allows_connector(self):
        s = "Our hypothesis is that the improvement is consistent with the contributions, to be tested because the order matters."
        self.assertEqual(lint(self.base(replace={"S8": s}))["codes"], [])

    def test_open_residual_blocks_protection_claims(self):
        s = "The hedge ratio on the technical provisions is estimated at 73.31% by PV01, a 12.17 percentage-point gap aside; it protected the plan."
        self.assertIn("OPEN_RESIDUAL_IGNORED", lint(self.base(replace={"S7": s}))["codes"])

    def test_certainty_words_use_word_boundaries(self):
        self.assertNotIn("CAUSAL_CERTAINTY", lint(GOV["PLAN_A"]["text"])["codes"])  # contains "improved"
        self.assertIn("improved", GOV["PLAN_A"]["text"])

    def test_number_not_in_ledger(self):
        self.assertEqual(ACR["C14"]["codes"], ["NUMBER_NOT_IN_LEDGER"])
        self.assertFalse(ACR["C14"]["naive_accepts"])


class TestPlantedBugs(unittest.TestCase):
    def test_bug_a(self):
        t = nd.bug_a_estimate_as_observed(CTX)
        self.assertTrue(nd.naive_check(CTX, t))
        self.assertEqual(lint(t)["codes"], ["ESTIMATE_PRESENTED_AS_OBSERVED", "ESTIMATE_WITHOUT_METHOD", "ESTIMATE_WITHOUT_UNCERTAINTY"])

    def test_bug_b(self):
        t = nd.bug_b_cherry_pick(CTX)
        self.assertTrue(nd.naive_check(CTX, t))
        r = lint(t)
        self.assertEqual(r["codes"], ["CHERRY_PICKED_GREEN", "RED_ITEM_OMITTED", "SELECTIVE_BASIS", "STALE_NOT_DISCLOSED"])
        self.assertEqual(r["omitted_red"], ["LIQUIDITY_T0_100", "LIQUIDITY_T0_250"])
        self.assertIn("£340,152.41", t)
        self.assertNotIn("134,238.86", t)

    def test_bug_c(self):
        t = nd.bug_c_causal_certainty(CTX)
        self.assertTrue(nd.naive_check(CTX, t))
        r = lint(t)
        self.assertIn("CAUSAL_CERTAINTY", r["codes"])
        self.assertIn("OPEN_RESIDUAL_IGNORED", r["codes"])

    def test_bugs_never_used_by_composer(self):
        for c in GOV.values():
            self.assertNotIn("fully protected", c["text"])
            self.assertNotIn("Higher gilt yields reduced", c["text"])


class TestInvestigationI5(unittest.TestCase):
    def test_deficit_grew_despite_positive_returns(self):
        self.assertEqual(nd.value(CTX, "AUK.Q1.DEFICIT_GROWTH"), D("120000.00"))
        self.assertEqual(nd.value(CTX, "AUK.Q1.RETURN"), D("410000.00"))

    def test_withheld_composition_accepted(self):
        self.assertEqual(ACR["C19"]["codes"], [])
        t = nd.compose(CTX, "AURELIA", removed=["AUK_LIABILITY"])["text"]
        self.assertIn("no reason for the rise is given", t)
        self.assertNotIn("280,000", t)

    def test_causal_claim_after_removal_refused(self):
        self.assertIn("CAUSAL_CLAIM_WITHOUT_EVIDENCE", ACR["C20"]["codes"])

    def test_removed_numbers_refused(self):
        self.assertEqual(ACR["C21"]["codes"], ["EVIDENCE_REMOVED"])
        self.assertEqual(ACR["C22"]["codes"], ["EVIDENCE_REMOVED"])


class TestAcceptanceChallenge(unittest.TestCase):
    def test_passes(self):
        self.assertTrue(AC["passed"])
        self.assertEqual((AC["n"], AC["accepted"], AC["refused"]), (26, 7, 19))

    def test_naive_accepts_the_conflations(self):
        self.assertEqual(AC["naive_false_accepts"], 18)
        self.assertEqual(AC["naive_rejects"], ["C14"])
        for cid in ("C05", "C06", "C25"):
            self.assertTrue(ACR[cid]["naive_accepts"])
            self.assertEqual(ACR[cid]["status"], "REFUSE")

    def test_primary_codes(self):
        for c in CTX["candidates"]:
            if c["expect"] == "REFUSE":
                self.assertIn(c["primary"], ACR[c["id"]]["codes"], c["id"])

    def test_observed_move_vs_estimated_contribution_core_pair(self):
        self.assertIn("MIXED_EPISTEMIC_SENTENCE", ACR["C05"]["codes"])
        self.assertIn("MIXED_EPISTEMIC_SENTENCE", ACR["C25"]["codes"])
        self.assertEqual(ACR["C26"]["status"], "ACCEPT")


class TestOracle(unittest.TestCase):
    def test_first_principles(self):
        s = o.summary(FX)
        self.assertTrue(s["all_ok"], [n for n, ok in s["checks"] if not ok])
        self.assertEqual(len(s["checks"]), 29)

    def test_oracle_agrees_on_every_candidate(self):
        for c in CTX["candidates"]:
            t, p, rem = nd.candidate_text(CTX, c)
            self.assertEqual(o.verify(FX, t, p, rem), ACR[c["id"]]["codes"], c["id"])
            self.assertEqual(o.naive(FX, t), ACR[c["id"]]["naive_accepts"], c["id"])

    def test_oracle_agrees_on_bugs_and_removals(self):
        for k, f in nd.BUGS.items():
            t = f(CTX)
            self.assertEqual(o.verify(FX, t, "PLAN_A"), lint(t)["codes"], k)
        for p in nd.COMPOSERS:
            for rem in ([], ["PA_CURVE"], ["AUK_LIABILITY"]):
                t = nd.compose(CTX, p, removed=rem)["text"]
                self.assertEqual(o.verify(FX, t, p, rem), lint(t, p, rem)["codes"])

    def test_shapley_two_ways(self):
        b = nd.plan_a_bridge(CTX)
        sh = nd.shapley_ratio(b["A0"], b["L0"], b["items"])
        om, tot = o.shapley_masks(b["A0"], b["L0"], b["items"])
        for k, (e, lo, hi) in om.items():
            self.assertEqual((sh["effects"][k], sh["min"][k], sh["max"][k]), (e, lo, hi))
        self.assertEqual(sh["residual"], 0)
        self.assertEqual(sh["total"], tot)


class TestHypotheses(unittest.TestCase):
    def test_contributions_dominate_in_every_order(self):
        h = nd.competing_hypotheses(CTX)
        self.assertEqual(h["verdict"], "CONTRIBUTIONS_DOMINATES")
        self.assertEqual(nd.q2(fd(h["margin_pp"])), D("0.40"))

    def test_hold_when_ranges_overlap(self):
        h = nd.competing_hypotheses(CTX, {"CONTRIBUTIONS": {"a": "330000.00"}})
        self.assertEqual(h["verdict"], "HOLD_RANKING")


class TestTieouts(unittest.TestCase):
    def test_all_tieouts(self):
        t = nd.tieouts(CTX)
        self.assertEqual(len(t), 25)
        self.assertTrue(all(x["ok"] for x in t), [x for x in t if not x["ok"]])


class TestCli(unittest.TestCase):
    def test_main_exit_zero(self):
        r = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch20_narrative_design/narrative_design.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("acceptance True", r.stdout)

    def test_fingerprint_stable(self):
        self.assertEqual(nd.fingerprint(CTX), nd.fingerprint(nd.load()))
        self.assertEqual(len(nd.fingerprint(CTX)), 16)


if __name__ == "__main__":
    unittest.main()
