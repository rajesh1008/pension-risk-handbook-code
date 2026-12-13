"""Chapter 24 tests: the committee pack -- statuses (STATUS-1.0), cross-plan derivation, the four renderings and their
extraction, the validator's codes, the Chapter 22 disclosure rules, the Chapter 23 commentary gate, the Northbridge
refusal, the false-premise check, the late private-markets file and its addendum, the acceptance challenge against the
naive tie-out, the planted bugs and the independent oracle."""
import copy
import hashlib
import json
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch24_committee_pack import committee_pack as cp  # noqa: E402
from ch24_committee_pack import oracle as o  # noqa: E402

CTX = cp.load()
CUT = "2026-06-12"
LATE = "2026-06-20"
PACKS = {p["pack_id"]: p for p in cp.all_packs(CTX)}
MER = PACKS["PACK-MERCIA-2026-06"]
AUR = PACKS["PACK-AURELIA-2026-06"]
NB = PACKS["PACK-NORTHBRIDGE-2026-06"]
ADD = PACKS["ADDENDUM-MERCIA-2026-06"]
AC = cp.acceptance_challenge(CTX)
ROWS = {r["id"]: r for r in AC["rows"]}
LF = cp.late_file_impact(CTX)
BUGS = cp.bug_effects(CTX)
ORACLE = o.checks()


def panel(pack, pid):
    return next(p for p in pack["panels"] if p["panel"] == pid)


def row(pack, pid, src):
    return next(r for r in panel(pack, pid)["rows"] if r["source"] == src)


def st(rid, k=CUT):
    return cp.status_at(CTX, cp.effective(CTX, k)[rid], k)


def codes(p, k=CUT, sec="MAIN"):
    return sorted({f["code"] for f in cp.validate_panel(CTX, p, k, sec)})


class TestFixture(unittest.TestCase):
    def test_fixture_id_and_counts(self):
        fx = CTX["fx"]
        self.assertEqual(fx["fixture_id"], "CH24-1.0.0")
        self.assertEqual(len(fx["records"]), 80)
        self.assertEqual(len(fx["candidates"]), 28)
        self.assertEqual(len(fx["gradings"]), 7)

    def test_status_vocabulary(self):
        self.assertEqual(CTX["fx"]["status_vocabulary"], ["AUDITED", "FINAL", "PROVISIONAL", "ESTIMATE", "ILLUSTRATIVE", "SUPERSEDED", "REFUSED"])

    def test_markers_follow_analysis_function_shorthand(self):
        m = CTX["fx"]["markers"]
        self.assertEqual((m["PROVISIONAL"], m["ESTIMATE"], m["CONFIDENTIAL"], m["REVISED"], m["REFUSED"]), ("[p]", "[e]", "[c]", "[r]", "[z]"))

    def test_superseded_overlays(self):
        v1 = CTX["_rec"]["PA.L.TECHNICAL_PROVISIONS.V1"]
        self.assertEqual(v1["value"], "4801512.30")
        self.assertEqual(v1["superseded_by"], "PA-TECHNICAL_PROVISIONS-2026-03-31-v2")
        self.assertEqual(CTX["_rec"]["MLDB.L.TECHNICAL_PROVISIONS.V1"]["value"], "915402.18")

    def test_rolled_nav_dated_by_what_it_estimates(self):
        r = CTX["_rec"]["PA.PM.ROLLED"]
        self.assertEqual((r["period_end"], r["source_status"]), ("2026-03-31", "ROLLED_ESTIMATE"))

    def test_audit_register(self):
        a = CTX["_audit"]
        self.assertEqual(a["MLDB-ASSETS-2026-03-31"]["opinion_date"], "2026-06-10")
        self.assertIsNone(a["PA-ASSETS-2026-03-31"]["opinion_date"])

    def test_three_packs_dates(self):
        for p in CTX["fx"]["packs"]:
            self.assertEqual((p["as_at"], p["cutoff"], p["issued"]), ("2026-03-31", CUT, "2026-06-15"))

    def test_late_file_spec(self):
        lf = CTX["fx"]["late_file"]
        self.assertEqual((lf["record"], lf["replaces"], lf["received"]), ("PA.PM.NAV_MAR_FINAL", "PA.PM.ROLLED", LATE))


class TestStatus(unittest.TestCase):
    def test_signed_liability_final(self):
        self.assertEqual(st("PA.L.TECHNICAL_PROVISIONS"), "FINAL")

    def test_stale_assets_provisional(self):
        self.assertEqual(st("PA.ASSETS"), "PROVISIONAL")
        self.assertEqual(st("PA.TP.RATIO"), "PROVISIONAL")

    def test_indicative_estimate(self):
        self.assertEqual(st("PA.L.BUYOUT"), "ESTIMATE")
        self.assertEqual(st("PA.L.PPF_S179"), "ESTIMATE")

    def test_unreviewed_proxy_estimate(self):
        self.assertEqual(st("PA.PM.PROXY"), "ESTIMATE")

    def test_attribution_estimate(self):
        self.assertEqual(st("PA.EST.DISCOUNT_GBP"), "ESTIMATE")
        self.assertEqual(st("PA.EST.CONTRIB_PP"), "ESTIMATE")

    def test_scenario_illustrative(self):
        self.assertEqual(st("PA.SCN.TP_SURPLUS_100"), "ILLUSTRATIVE")

    def test_audited_mldb_assets(self):
        self.assertEqual(st("MLDB.A.TECHNICAL_PROVISIONS"), "AUDITED")

    def test_audit_needs_opinion_by_knowledge_date(self):
        self.assertEqual(st("MLDB.A.TECHNICAL_PROVISIONS", "2026-06-09"), "FINAL")

    def test_audited_december_euro_figures(self):
        self.assertEqual(st("ACE.A.IAS_19.DEC2025"), "AUDITED")

    def test_historical_observation_final(self):
        self.assertEqual(st("PA.PM.NAV_DEC"), "FINAL")

    def test_superseded(self):
        self.assertEqual(st("PA.L.TECHNICAL_PROVISIONS.V1"), "SUPERSEDED")

    def test_worst_status(self):
        self.assertEqual(cp.worst(["FINAL", "PROVISIONAL", "AUDITED"]), "PROVISIONAL")
        self.assertEqual(cp.worst(["FINAL", "ESTIMATE"]), "ESTIMATE")

    def test_worst_refuses_superseded(self):
        with self.assertRaises(cp.Refusal):
            cp.worst(["FINAL", "SUPERSEDED"])


class TestDerive(unittest.TestCase):
    def test_mercia_sum(self):
        r = row(MER, "P01", "SUM(PA.TP.NET,MLDB.TP.NET)")
        self.assertEqual((r["value"], r["status"], r["marker"], r["basis"]), ("-226,072.62", "PROVISIONAL", "[p]", "TECHNICAL_PROVISIONS"))

    def test_refuse_unlike_bases(self):
        with self.assertRaises(cp.Refusal) as e:
            cp.derive(CTX, "SUM", ["PA.TP.NET", "MLDB.IAS19.NET"], CUT, "x", "MERCIA", "NET_POSITION")
        self.assertEqual(e.exception.code, "BASIS_CONFLATION")

    def test_refuse_unlike_dates(self):
        with self.assertRaises(cp.Refusal) as e:
            cp.derive(CTX, "DIFF", ["ACE.A.IAS_19.DEC2025", "ACE.L.IAS_19"], CUT, "x", "ACE", "NET_POSITION")
        self.assertEqual(e.exception.code, "PERIOD_CONFLATION")

    def test_refuse_unlike_units(self):
        with self.assertRaises(cp.Refusal) as e:
            cp.derive(CTX, "SUM", ["AUK.IAS19.NET", "ACE.A.IAS_19"], CUT, "x", "AURELIA", "NET_POSITION")
        self.assertEqual(e.exception.code, "UNIT_MISMATCH")

    def test_refuse_db_measure_for_dc(self):
        with self.assertRaises(cp.Refusal) as e:
            cp.derive(CTX, "RATIO", ["NB.FUNDS", "NB.DC.MEMBER_FUNDS"], CUT, "x", "NB_DC", "FUNDING_LEVEL")
        self.assertEqual(e.exception.code, "DB_MEASURE_FOR_DC")

    def test_refuse_superseded_input(self):
        with self.assertRaises(cp.Refusal):
            cp.derive(CTX, "DIFF", ["PA.A.TECHNICAL_PROVISIONS", "PA.L.TECHNICAL_PROVISIONS.V1"], CUT, "x", "PLAN_A", "NET_POSITION")

    def test_resolve_requires_basis(self):
        q = {"plan": "PLAN_A", "measure": "NET_POSITION", "basis": "TECHNICAL_PROVISIONS", "date": "2026-03-31"}
        self.assertEqual(cp.resolve(CTX, q), "PA.TP.NET")
        self.assertEqual(cp.resolve(CTX, q, bugs=("c",)), "PA.IAS19.NET")

    def test_resolve_unknown(self):
        with self.assertRaises(cp.Refusal):
            cp.resolve(CTX, {"plan": "NB_DC", "measure": "FUNDING_LEVEL", "basis": "TECHNICAL_PROVISIONS", "date": "2026-03-31"})


class TestPacks(unittest.TestCase):
    def test_pack_sizes(self):
        c = cp.pack_counts(CTX)
        self.assertEqual((c["PACK-MERCIA-2026-06"]["panels"], c["PACK-MERCIA-2026-06"]["cells"]), (12, 44))
        self.assertEqual((c["PACK-AURELIA-2026-06"]["cells"], c["PACK-NORTHBRIDGE-2026-06"]["cells"], c["ADDENDUM-MERCIA-2026-06"]["cells"]), (14, 8, 8))

    def test_mercia_status_mix(self):
        self.assertEqual(cp.pack_counts(CTX)["PACK-MERCIA-2026-06"]["status"], {"AUDITED": 1, "ESTIMATE": 10, "FINAL": 25, "PROVISIONAL": 8})

    def test_governed_packs_validate(self):
        for p in PACKS.values():
            self.assertTrue(cp.validate_pack(CTX, p)["ok"], p["pack_id"])

    def test_governed_extracted_tables_validate(self):
        for p in PACKS.values():
            self.assertEqual(cp.validate_extracted(CTX, p), {}, p["pack_id"])

    def test_every_panel_has_question_and_cutoff(self):
        for p in PACKS.values():
            for q in p["panels"]:
                self.assertTrue(q["question"])
                self.assertEqual(q["cutoff"], p["knowledge"])

    def test_p01_figures(self):
        self.assertEqual(row(MER, "P01", "PA.TP.RATIO")["value"], "97.19")
        self.assertEqual(row(MER, "P01", "MLDB.TP.RATIO")["value"], "89.93")
        self.assertEqual(row(MER, "P01", "PA.TP.NET")["value"], "-134,238.86")

    def test_p05_five_bases_labelled_per_row(self):
        bases = [r["basis"] for r in panel(MER, "P05")["rows"]]
        self.assertEqual(bases, ["MARKET_VALUE", "IAS_19", "TECHNICAL_PROVISIONS", "LOW_DEPENDENCY", "PPF_S179", "BUYOUT"])

    def test_p03_periods_mixed_and_labelled(self):
        ps = {(r["period_start"], r["period_end"]) for r in panel(MER, "P03")["rows"]}
        self.assertEqual(ps, {(None, "2025-03-31"), (None, "2026-03-31"), ("2025-04-01", "2026-03-31")})

    def test_p04_exceptions(self):
        sts = [r["status"] for r in panel(MER, "P04")["rows"]]
        self.assertEqual(sts, ["FINAL", "ESTIMATE", "ESTIMATE", "ESTIMATE", "ESTIMATE"])

    def test_aurelia_separate_and_memo(self):
        u = {r["source"]: r for r in panel(AUR, "U01")["rows"]}
        self.assertEqual(u["AUK.IAS19.NET"]["value"], "-2,150,000.00")
        self.assertEqual(u["ACE.IAS19.NET"]["value"], "2,952,695.65")
        self.assertTrue(u["AURELIA.NET_MEMO"]["label"].startswith("Memo"))
        self.assertEqual(u["ACE.A.IAS_19.DEC2025"]["unit"], "EUR")

    def test_northbridge_refusal_panel(self):
        n = panel(NB, "N02")
        self.assertEqual([r["value"] for r in n["rows"]], ["[z]"] * 4)
        self.assertTrue(all(r["source"] == "REFUSED:INAPPLICABLE_DC_PLAN" for r in n["rows"]))

    def test_annex_fields(self):
        a = {x["panel"]: x for x in MER["annex"]}
        self.assertEqual((a["C-PA"]["chain"], a["C-PA"]["verdict"], a["C-PA"]["rubric"]), ("PLAN_A seq 52", "PASS", "NGS-1.0"))
        self.assertEqual(a["C-MLDB"]["chain"], "MLDB seq 15")

    def test_annex_incomplete_detected(self):
        p = copy.deepcopy(MER)
        p["annex"][0]["reviewer"] = None
        self.assertIn("ANNEX_INCOMPLETE", cp.validate_pack(CTX, p)["findings"]["C-PA"])


class TestRendering(unittest.TestCase):
    def test_round_trip_all_formats(self):
        for p in PACKS.values():
            for f in ("markdown", "csv", "html", "dashboard"):
                self.assertEqual(cp.round_trip(CTX, p, f), [], (p["pack_id"], f))

    def test_markdown_has_legend(self):
        self.assertIn("[p] = provisional", cp.render_markdown(CTX, MER))

    def test_markdown_status_column(self):
        md = cp.render_markdown(CTX, MER)
        self.assertIn("| 97.19 [p] | per cent | at 31 March 2026 | Technical provisions | Provisional | PA.TP.RATIO |", md)

    def test_no_score_printed(self):
        for p in PACKS.values():
            self.assertNotIn("Quality score", cp.render_markdown(CTX, p))

    def test_html_header_scope(self):
        h = cp.render_html(CTX, MER)
        self.assertIn('<th scope="col">Status</th>', h)
        self.assertIn('<th scope="row">Plan A funding level</th>', h)

    def test_csv_columns(self):
        first = cp.render_csv(CTX, MER).split("\n")[0].split(",")
        for c in ("period_start", "period_end", "basis", "status", "marker", "release", "suppressed", "source", "hash"):
            self.assertIn(c, first)

    def test_dashboard_tooltips(self):
        d = json.loads(cp.dashboard_spec(CTX, MER))
        self.assertTrue(all(m["tooltip"]["status"] for p in d["panels"] for m in p["marks"]))

    def test_alt_text_carries_metadata(self):
        a = panel(MER, "P01")["alt_text"]
        self.assertIn("97.19 per cent, Technical provisions, at 31 March 2026, Provisional", a)

    def test_period_text(self):
        self.assertEqual(cp.period_text("2025-04-01", "2026-03-31"), "1 April 2025 to 31 March 2026")
        self.assertEqual(cp.parse_period("at 31 December 2025"), (None, "2025-12-31"))

    def test_fmt_value(self):
        self.assertEqual(cp.fmt_value("GBP", "-134238.86"), "-134,238.86")
        self.assertEqual(cp.fmt_value("RATE", "1.15"), "1.1500")
        self.assertEqual(cp.fmt_value("PCT", "97.194144"), "97.19")

    def test_withdrawn_commentary_in_addendum(self):
        self.assertIn("Withdrawn pending a new grading: C-PA", cp.render_markdown(CTX, ADD))


class TestReleases(unittest.TestCase):
    def test_release_ids(self):
        ids = [r["release_id"][:14] for r in CTX["fx"]["ch22"]["releases"]]
        self.assertEqual(ids, ["REL-T-STATUS-0", "REL-T-AGE-06-c", "REL-T-RETTYPE-"])

    def test_age_table_suppression(self):
        p = panel(MER, "P08")
        self.assertEqual([r["value"] for r in p["rows"]], ["90,300.00", "[c]", "[c]", "831,646.80"])
        self.assertEqual(p["release"]["suppressed"], ["50-59", "60 and over"])

    def test_retirement_type_collapsed(self):
        self.assertEqual([r["value"] for r in panel(MER, "P09")["rows"]], ["[c]", "[c]", "126,162.50"])

    def test_disclosure_breach(self):
        p = copy.deepcopy(panel(MER, "P08"))
        p["rows"][2]["value"] = "169,096.80"
        self.assertIn("DISCLOSURE_BREACH", codes(p))

    def test_recomputed_release(self):
        self.assertIn("RECOMPUTED_RELEASE", ROWS["C15"]["codes"])

    def test_suppression_unmarked(self):
        self.assertEqual(ROWS["C16"]["codes"], ["SUPPRESSION_UNMARKED"])


class TestCommentaryGate(unittest.TestCase):
    def test_cases_pass_with_reviewers(self):
        for case in ("PLAN_A", "MLDB", "AURELIA", "NB_DC"):
            g = CTX["_gid"][f"GR-{case}"]
            self.assertEqual((g["verdict"], g["score"]), ("PASS", "100"))
            self.assertTrue(g["reviewer"])

    def test_failed_item(self):
        self.assertEqual(ROWS["C17"]["codes"], ["COMMENTARY_FAILED"])

    def test_revise_uncured(self):
        self.assertEqual(ROWS["C18"]["codes"], ["COMMENTARY_REVISE_UNCURED"])

    def test_ungraded(self):
        self.assertEqual(ROWS["C19"]["codes"], ["COMMENTARY_UNGRADED"])

    def test_stale_grade(self):
        self.assertEqual(ROWS["C20"]["codes"], ["COMMENTARY_STALE_GRADE"])

    def test_reviewer_missing(self):
        self.assertEqual(ROWS["C21"]["codes"], ["REVIEWER_MISSING"])

    def test_score_shown(self):
        self.assertEqual(ROWS["C22"]["codes"], ["SCORE_SHOWN"])

    def test_mldb_commentary_not_stale_after_late_file(self):
        p = panel(MER, "C-MLDB")
        self.assertEqual(codes(p, LATE, "ADDENDUM"), [])

    def test_evidence_fingerprint_changes_for_plan_a(self):
        g = CTX["_gid"]["GR-PLAN_A"]
        self.assertNotEqual(cp.evidence_fp(CTX, g["cites"], CUT), cp.evidence_fp(CTX, g["cites"], LATE))

    def test_plan_a_cites(self):
        self.assertIn("PA.TP.RATIO", CTX["_gid"]["GR-PLAN_A"]["cites"])
        self.assertIn("PA.IAS19.NET", CTX["_gid"]["GR-PLAN_A"]["cites"])


class TestQuestions(unittest.TestCase):
    def test_q1_false_premise(self):
        q = cp.question_check(CTX, "Q1")
        self.assertFalse(q["premise_true"])
        self.assertEqual(q["actual"], "DOWN")

    def test_q2_true_premise(self):
        q = cp.question_check(CTX, "Q2")
        self.assertTrue(q["premise_true"])
        self.assertEqual(q["change"], "755176.74")

    def test_q3_dc(self):
        self.assertEqual(cp.question_check(CTX, "Q3")["actual"], "INAPPLICABLE_DC_PLAN")

    def test_uncorrected_answer(self):
        self.assertEqual(ROWS["C28"]["codes"], ["FALSE_PREMISE_UNCORRECTED"])

    def test_governed_answers_correct_premise(self):
        self.assertEqual(codes(panel(MER, "QA")), [])
        self.assertEqual(codes(panel(NB, "QA-NB")), [])


class TestLateFile(unittest.TestCase):
    def test_delta_assets(self):
        self.assertEqual(LF["delta_assets"], "-12300.00")

    def test_restated_values(self):
        r = {x["id"]: x for x in LF["rows"]}
        self.assertEqual(r["PA.TP.RATIO"]["after"], "96.937050")
        self.assertEqual(r["PA.TP.NET"]["after"], "-146538.86")
        self.assertEqual(r["PA.IAS19.NET"]["after"], "327852.41")
        self.assertEqual(r["PA.IAS19.RATIO"]["after"], "107.607053")
        self.assertEqual(r["PA.TP.RATIO_CHANGE"]["after"], "14.492542")

    def test_status_changes(self):
        r = {x["id"]: x for x in LF["rows"]}
        self.assertEqual((r["PA.ASSETS"]["status_before"], r["PA.ASSETS"]["status_after"]), ("PROVISIONAL", "FINAL"))
        self.assertEqual(r["PA.PM.ROLLED"]["status_after"], "SUPERSEDED")

    def test_affected_panels(self):
        self.assertEqual(LF["affected_panels"], ["P01", "P02", "P03", "P04", "P05"])
        self.assertEqual(LF["unaffected_panels"], ["P06", "P07", "P08", "P09"])

    def test_regrade(self):
        self.assertEqual((LF["commentary_regrade"], LF["commentary_kept"], LF["other_packs_affected"]), (["C-PA"], ["C-MLDB"], []))

    def test_addendum_rows_marked_revised(self):
        a = panel(ADD, "A01")
        self.assertTrue(all("[r]" in r["marker"] for r in a["rows"][1:]))
        self.assertEqual(a["rows"][0]["marker"], "")

    def test_addendum_combined(self):
        self.assertEqual(panel(ADD, "A01")["rows"][-1]["value"], "-238,372.62")

    def test_revision_unmarked(self):
        p = copy.deepcopy(panel(ADD, "A01"))
        p["rows"][2]["marker"] = ""
        self.assertIn("REVISION_UNMARKED", codes(p, LATE, "ADDENDUM"))

    def test_main_pack_at_cutoff_unchanged(self):
        self.assertEqual(cp.effective(CTX, CUT)["PA.ASSETS"]["value"], "4650000.00")


class TestValidator(unittest.TestCase):
    def test_header_stripped(self):
        self.assertIn("HEADER_STRIPPED", ROWS["C07"]["codes"])

    def test_status_promoted_board_version(self):
        self.assertEqual(ROWS["C08"]["codes"], ["STATUS_PROMOTED"])

    def test_basis_collapsed(self):
        self.assertEqual(ROWS["C09"]["codes"], ["BASIS_CONFLATION"])

    def test_cross_plan_unlike_bases(self):
        self.assertIn("BASIS_CONFLATION", ROWS["C10"]["codes"])

    def test_december_relabelled_march(self):
        self.assertIn("PERIOD_CONFLATION", ROWS["C11"]["codes"])

    def test_assets_over_old_liability(self):
        self.assertIn("PERIOD_CONFLATION", ROWS["C12"]["codes"])

    def test_superseded_source(self):
        self.assertIn("SUPERSEDED_SOURCE", ROWS["C13"]["codes"])

    def test_late_source(self):
        self.assertIn("LATE_SOURCE", ROWS["C14"]["codes"])

    def test_dc_funding_level(self):
        self.assertEqual(ROWS["C23"]["codes"], ["DB_MEASURE_FOR_DC"])

    def test_untranslated_euros(self):
        self.assertIn("UNIT_MISMATCH", ROWS["C24"]["codes"])

    def test_buyout_promoted(self):
        self.assertEqual(ROWS["C25"]["codes"], ["STATUS_PROMOTED"])

    def test_cutoff_and_question_missing(self):
        self.assertEqual(ROWS["C26"]["codes"], ["CUTOFF_MISSING", "QUESTION_MISSING"])

    def test_alt_text_incomplete(self):
        self.assertEqual(ROWS["C27"]["codes"], ["ALT_TEXT_INCOMPLETE"])

    def test_value_mismatch(self):
        p = copy.deepcopy(panel(MER, "P02"))
        p["rows"][0]["value"] = "340,152.00"
        self.assertEqual(codes(p), ["VALUE_MISMATCH"])

    def test_marker_missing_is_promotion(self):
        p = copy.deepcopy(panel(MER, "P02"))
        p["rows"][0]["marker"] = ""
        self.assertEqual(codes(p), ["STATUS_PROMOTED"])

    def test_demotion_is_mismatch(self):
        p = copy.deepcopy(panel(MER, "P02"))
        p["rows"][1]["status"] = "PROVISIONAL"
        p["rows"][1]["marker"] = "[p]"
        self.assertEqual(codes(p), ["STATUS_MISMATCH"])

    def test_unknown_source(self):
        p = copy.deepcopy(panel(MER, "P02"))
        p["rows"][0]["source"] = "PA.NOWHERE"
        self.assertEqual(codes(p), ["UNKNOWN_SOURCE"])

    def test_refusal_malformed(self):
        p = copy.deepcopy(panel(NB, "N02"))
        p["rows"][0]["value"] = "100.00"
        self.assertIn("REFUSAL_MALFORMED", codes(p))


class TestAcceptance(unittest.TestCase):
    def test_passed(self):
        self.assertTrue(AC["passed"])
        self.assertEqual(AC["mismatches"], [])

    def test_counts(self):
        self.assertEqual((AC["n"], AC["accepted"], AC["rejected"]), (28, 6, 22))

    def test_governed_accepted(self):
        self.assertEqual([r["id"] for r in AC["rows"] if r["decision"] == "ACCEPT"], ["C01", "C02", "C03", "C04", "C05", "C06"])

    def test_naive_false_accepts_every_broken_candidate(self):
        self.assertEqual(len(AC["naive_false_accepts"]), 22)

    def test_naive_false_rejects_addendum(self):
        self.assertEqual(AC["naive_false_rejects"], ["C06"])

    def test_naive_accepts_conflations(self):
        for c in ("C10", "C11", "C12", "C23", "C24"):
            self.assertEqual(ROWS[c]["naive"], "ACCEPT")


class TestBugs(unittest.TestCase):
    def test_bug_a_round_trip(self):
        rt = BUGS["a"]["round_trip"]
        self.assertEqual(rt["PACK-MERCIA-2026-06"]["markdown"], 25)
        self.assertEqual(rt["PACK-MERCIA-2026-06"]["csv"], 0)
        self.assertEqual(rt["PACK-NORTHBRIDGE-2026-06"]["html"], 4)

    def test_bug_a_extracted(self):
        ex = BUGS["a"]["extracted"]["PACK-MERCIA-2026-06"]
        self.assertEqual(sorted(ex), ["P01", "P02", "P06", "P07", "P08", "P09"])
        self.assertTrue(all("HEADER_STRIPPED" in v for v in ex.values()))

    def test_bug_a_objects_still_validate(self):
        self.assertEqual(BUGS["a"]["validation"], {})

    def test_bug_b(self):
        self.assertEqual(BUGS["b"]["validation"], {"PACK-MERCIA-2026-06": {"P01": ["STATUS_PROMOTED"]}})

    def test_bug_c(self):
        self.assertEqual(BUGS["c"]["validation"], {"PACK-MERCIA-2026-06": {"P01": ["BASIS_CONFLATION"]}})

    def test_all_bugs_fail_governed_state(self):
        self.assertTrue(all(not BUGS[b]["ok"] for b in "abc"))

    def test_governed_state_ok(self):
        self.assertTrue(cp.governed_state(CTX)["ok"])


class TestOracle(unittest.TestCase):
    def test_all_checks_pass(self):
        bad = [n for n, ok in ORACLE if not ok]
        self.assertEqual(bad, [])

    def test_check_count(self):
        self.assertEqual(len(ORACLE), 23)

    def test_oracle_status_independent(self):
        for rid, r in o.R.items():
            self.assertEqual(o.status(r, CUT), cp.status_at(CTX, CTX["_rec"][rid], CUT), rid)

    def test_oracle_money(self):
        from fractions import Fraction as Fr
        self.assertEqual(o.money(Fr("-226072.62")), "-226,072.62")

    def test_fingerprint_stable(self):
        self.assertEqual(cp.fingerprint(CTX), cp.fingerprint(cp.load()))


if __name__ == "__main__":
    unittest.main()
