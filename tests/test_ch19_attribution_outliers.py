"""Chapter 19 tests: movement scorecard -- attribution residuals, materiality, freshness, robust outliers,
governance triggers, institutional cases, planted bugs and the acceptance challenge."""
import json
import subprocess
import sys
import unittest
from decimal import Decimal as D
from fractions import Fraction as Fr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch19_attribution_outliers import attribution_outliers as ao  # noqa: E402
from ch19_attribution_outliers import oracle as o  # noqa: E402

CTX = ao.load()
SC = {x["id"]: x for x in ao.scorecard(CTX)["rows"]}
OR = o.summary(CTX)["rows"]
q = ao.q2


def S(rid):
    return SC[rid]


class TestFixture(unittest.TestCase):
    def test_identity(self):
        self.assertEqual(CTX["fixture_id"], "CH19-1.0.0")
        self.assertIn("SYNTHETIC", CTX["synthetic_label"])
        self.assertEqual(CTX["reviewer"], "Risk committee")
        self.assertEqual(CTX["as_at"], "2026-03-31")

    def test_rebuild_is_deterministic(self):
        path = ROOT / "code/ch19_attribution_outliers/fixture_ch19.json"
        before = path.read_bytes()
        subprocess.run([sys.executable, "-W", "error", str(ROOT / "planning/_make_fixture_ch19.py")], check=True, capture_output=True)
        self.assertEqual(before, path.read_bytes())

    def test_consumes_dependencies(self):
        self.assertEqual(set(CTX["consumes"]), {"CH13-1.0.0", "CH15-1.0.0", "CH18-1.0.0"})

    def test_movement_count_and_unique_ids(self):
        ids = [m["id"] for m in CTX["movements"]]
        self.assertEqual(len(ids), 23)
        self.assertEqual(len(set(ids)), 23)

    def test_institutions_present(self):
        self.assertEqual({m["institution"] for m in CTX["movements"]}, {"MERCIA", "AURELIA", "NORTHBRIDGE"})
        self.assertEqual({m["plan"] for m in CTX["movements"]}, {"PLAN_A", "MLDB", "AUK", "ACE", "NB_DC"})

    def test_policy_thresholds(self):
        p = CTX["policy"]
        self.assertEqual(p["materiality"]["MERCIA"]["abs"], "50000.00")
        self.assertEqual(p["materiality"]["MERCIA"]["pct_of_liability"], "0.010")
        self.assertEqual(p["robust"]["threshold"], "3.5")
        self.assertEqual(p["robust"]["constant"], "0.6745")


class TestTieOuts(unittest.TestCase):
    def test_all_tieouts_pass(self):
        t = ao.tieouts(CTX)
        self.assertEqual(len(t), 14)
        for x in t:
            with self.subTest(x["id"]):
                self.assertTrue(x["ok"], x)

    def test_ch13_bridge_items(self):
        from ch13_funding_bridge import funding_bridge as fb
        tp = fb.build(fb.load(), "PLAN_A", "TECHNICAL_PROVISIONS")
        m = ao.row(CTX, "PA-FY-TP")
        self.assertEqual(sum(D(v) for v in m["explained_assets"].values()), tp.A1 - tp.A0)
        self.assertEqual(q(sum(D(v) for v in m["explained_liability"].values())), q(tp.L1 - tp.L0))


class TestStatistics(unittest.TestCase):
    def test_median_even_and_odd(self):
        self.assertEqual(ao.median([3, 1, 2]), D(2))
        self.assertEqual(ao.median([4, 1, 2, 3]), D("2.5"))

    def test_mad(self):
        self.assertEqual(ao.mad([1, 2, 3, 4, 100]), D(1))

    def test_robust_z_ignores_one_extreme(self):
        xs = [1, 2, 3, 4, 100]
        self.assertEqual(ao.robust_z(xs, 100), D("0.6745") * 97)

    def test_robust_z_zero_mad(self):
        self.assertIsNone(ao.robust_z([5, 5, 5, 9], 9))

    def test_classical_z_bound(self):
        self.assertEqual(q(ao.max_classical_z(22)), D("4.48"))
        r = ao.outlier_review(CTX, "PA_DAILY_RESIDUAL")
        self.assertTrue(all(abs(p["classical_z"]) <= r["max_classical_z"] for p in r["points"]))

    def test_sample_sd_matches_oracle(self):
        xs = [D(v) for v in CTX["series"]["PA_DAILY_RESIDUAL"]["values"].values()]
        fx = [Fr(str(v)) for v in xs]
        n = len(fx)
        mu = sum(fx) / n
        var = sum((v - mu) ** 2 for v in fx) / (n - 1)
        self.assertAlmostEqual(float(ao.sample_sd(xs) ** 2), float(var), places=4)

    def test_daily_series_summary(self):
        r = ao.outlier_review(CTX, "PA_DAILY_RESIDUAL")
        self.assertEqual(r["n"], 22)
        self.assertEqual(r["median"], D("550.00"))
        self.assertEqual(r["mad"], D("1600.00"))
        self.assertEqual(q(r["mean"]), D("-7906.82"))
        self.assertEqual(q(r["sd"]), D("46368.07"))

    def test_robust_vs_classical_flags(self):
        r = ao.outlier_review(CTX, "PA_DAILY_RESIDUAL")
        self.assertEqual(r["robust_flags"], ["2026-03-10", "2026-03-19"])
        self.assertEqual(r["classical_flags"], ["2026-03-10"])
        self.assertEqual(o.outlier_flags(CTX, "PA_DAILY_RESIDUAL"), (r["robust_flags"], r["classical_flags"]))

    def test_masking_demo(self):
        md = ao.masking_demo(CTX)
        self.assertEqual(q(md["classical_with_shock"]), D("0.96"))
        self.assertEqual(q(md["classical_without_shock"]), D("4.27"))
        self.assertEqual(q(md["robust_with_shock"]), D("15.28"))
        self.assertEqual(q(md["robust_without_shock"]), D("16.23"))
        self.assertEqual(q(md["sd_without_shock"]), D("8188.96"))
        self.assertEqual(md["mad_without_shock"], D("1500.00"))

    def test_point_scores(self):
        r = {p["date"]: p for p in ao.outlier_review(CTX, "PA_DAILY_RESIDUAL")["points"]}
        self.assertEqual(q(r["2026-03-10"]["robust_z"]), D("-89.77"))
        self.assertEqual(q(r["2026-03-10"]["classical_z"]), D("-4.41"))
        self.assertEqual(q(r["2026-03-19"]["robust_z"]), D("15.28"))

    def test_nb_single_outlier_both_methods(self):
        r = ao.outlier_review(CTX, "NB_DEFAULT_TD_BP")
        self.assertEqual(r["robust_flags"], ["2026-03-17"])
        self.assertEqual(r["classical_flags"], ["2026-03-17"])
        self.assertEqual(r["mad"], D(2))

    def test_robust_matches_oracle_everywhere(self):
        for sid in ("PA_DAILY_RESIDUAL", "NB_DEFAULT_TD_BP"):
            xs = [Fr(v) for v in CTX["series"][sid]["values"].values()]
            for p in ao.outlier_review(CTX, sid)["points"]:
                with self.subTest(sid=sid, d=p["date"]):
                    self.assertAlmostEqual(float(p["robust_z"]), float(o.robust(xs, Fr(str(p["value"])))), places=9)


class TestDecomposition(unittest.TestCase):
    def test_identity_every_db_row(self):
        for m in CTX["movements"]:
            if m["kind"] != "DB_MOVEMENT":
                continue
            d = ao.decompose(CTX, m)
            with self.subTest(m["id"]):
                self.assertEqual(d["dS"], d["E"] + d["R"])
                self.assertEqual(d["R"], d["RA"] - d["RL"])

    def test_pa_fy_three_measures(self):
        t = ao.three_measures(CTX)
        self.assertEqual(q(t["absolute_dS"]), D("755176.74"))
        self.assertEqual(q(t["pp_change"]), D("14.75"))
        self.assertEqual(q(t["rf_deviation_pct"]), D("-0.43"))
        self.assertEqual(q(t["residual"]), D("0.00"))
        self.assertEqual(q(t["T"]), D("47842.39"))

    def test_pa_q1_base(self):
        d = S("PA-Q1-TP")["dc"]
        self.assertEqual(q(d["dS"]), D("52530.62"))
        self.assertEqual(q(d["ratio0"]), D("95.75"))
        self.assertEqual(q(d["ratio1"]), D("96.77"))
        self.assertEqual(q(S("PA-Q1-TP")["T"]), D("48050.44"))

    def test_q1_explained_lines(self):
        e = CTX["plan_a_q1_explained"]
        self.assertEqual(e["assets"], {"CASH_FLOWS": "-825.00", "RETURN_ON_ASSETS": "-24036.39"})
        self.assertEqual(e["liability"], {"EXPECTED_ACCRUAL": "37672.45", "MARKET_CURVES": "-115064.46"})

    def test_residuals_match_oracle(self):
        for rid, v in OR.items():
            if "R" in v and "dc" in SC[rid]:
                with self.subTest(rid):
                    self.assertEqual(q(SC[rid]["R"]), q(D(str(float(o.r2(v["R"]))))))


class TestRoutesAgainstOracle(unittest.TestCase):
    def test_every_route_and_reason_set(self):
        for rid, v in OR.items():
            with self.subTest(rid):
                self.assertEqual(SC[rid]["route"], v["route"])
                self.assertEqual(set(SC[rid]["reasons"]), v["reasons"])

    def test_counts(self):
        c = ao.scorecard(CTX)["counts"]
        self.assertEqual(c, {"AUTO_CLEAR": 1, "REPORT": 4, "INVESTIGATE": 5, "RISK_COMMITTEE_REVIEW": 12, "REFUSED": 1})

    def test_route_is_max_of_reasons(self):
        for x in SC.values():
            if x["route"] == "REFUSED":
                continue
            exp = max((ao.REASONS[r][0] for r in x["reasons"]), key=ao.ROUTES.index, default="AUTO_CLEAR")
            self.assertEqual(x["route"], exp)

    def test_every_reason_code_registered(self):
        for x in SC.values():
            for r in x["reasons"]:
                self.assertIn(r, ao.REASONS)

    def test_review_rows_have_presenter(self):
        for x in SC.values():
            if x["route"] in ("RISK_COMMITTEE_REVIEW", "INVESTIGATE"):
                self.assertIsNotNone(x["presenter"], x["id"])


class TestMaterialityAndFreshness(unittest.TestCase):
    def test_explained_large_is_report(self):
        for rid in ("PA-FY-TP", "PA-Q1-TP"):
            self.assertEqual(S(rid)["route"], "REPORT")
            self.assertIn("EXPLAINED_LARGE", S(rid)["reasons"])

    def test_stale_disclosed_withholds_market_call(self):
        self.assertIn("STALE_DISCLOSED", S("PA-FY-TP")["reasons"])
        self.assertEqual(S("PA-FY-TP")["market_call"], "WITHHELD_STALE")
        self.assertEqual(S("PA-FY-TP")["exposure"], D("27100.0000"))

    def test_vintage_feed_ignored(self):
        self.assertEqual([x["id"] for x in S("PA-Q1-TP")["stale"]], ["F-PM"])

    def test_stale_mask(self):
        x = S("AC-PA-STALE-MASK")
        self.assertEqual(x["route"], "RISK_COMMITTEE_REVIEW")
        self.assertEqual(x["reasons"], ["STALE_FEED_MASK"])
        self.assertEqual(q(abs(x["R"]) + x["exposure"]), D("51100.00"))
        self.assertGreaterEqual(abs(x["R"]) + x["exposure"], x["T"])
        self.assertLess(abs(x["R"]), x["T"])

    def test_stale_material_feed_on_large_residual(self):
        self.assertIn("STALE_MATERIAL_FEED", S("AC-PA-LARGE")["reasons"])
        self.assertIn("STALE_MATERIAL_FEED", S("PA-D-0310")["reasons"])

    def test_normal_only_when_fresh(self):
        self.assertEqual(S("AC-AUK-CONTROL")["market_call"], "NORMAL")
        self.assertEqual(S("ACE-Q1-GBP")["market_call"], "NORMAL")
        for x in SC.values():
            if x.get("stale"):
                self.assertNotEqual(x["market_call"], "NORMAL", x["id"])

    def test_large_unexplained_control(self):
        x = S("AC-PA-LARGE")
        self.assertEqual(x["route"], "INVESTIGATE")
        self.assertEqual(q(x["R"]), D("-61300.00"))
        self.assertEqual(q(x["unexplained_pp"]), D("-1.22"))
        self.assertEqual(q(x["dc"]["rf_dev"] * 100), D("1.28"))

    def test_rollforward_deviation_catches_liability_error(self):
        self.assertIn("ROLLFORWARD_DEVIATION", S("PA-Q1-GROSS")["reasons"])
        self.assertEqual(q(S("PA-Q1-GROSS")["dc"]["rf_dev"] * 100), D("2.37"))

    def test_threshold_lower_of_two(self):
        th = ao.threshold(CTX, ao.row(CTX, "AUK-Q1-IAS19"), D("41350000"))
        self.assertEqual(th["T"], D("250000.00"))
        th = ao.threshold(CTX, ao.row(CTX, "MLDB-Q1-TP"), D("911833.76"))
        self.assertEqual(q(th["T"]), D("9118.34"))


class TestGovernanceTriggers(unittest.TestCase):
    def test_membership_correction(self):
        x = S("PA-Q1-MEMBER")
        self.assertEqual(x["route"], "RISK_COMMITTEE_REVIEW")
        self.assertEqual(x["priority"], "HIGH")
        self.assertEqual(x["presenter"], "ADMINISTRATOR")
        self.assertEqual(q(x["R"]), D("0.00"))

    def test_mldb_boundary(self):
        x = S("MLDB-Q1-TP")
        self.assertEqual(x["reasons"], ["BOUNDARY_CROSSING"])
        self.assertEqual(q(x["dc"]["ratio0"]), D("90.42"))
        self.assertEqual(q(x["dc"]["ratio1"]), D("89.93"))
        self.assertEqual(q(x["R"]), D("-433.76"))

    def test_auk_boundary(self):
        x = S("AUK-Q1-IAS19")
        self.assertEqual(x["reasons"], ["BOUNDARY_CROSSING"])
        self.assertEqual(q(x["dc"]["deficit_pct0"]), D("4.95"))
        self.assertEqual(q(x["dc"]["deficit_pct1"]), D("5.20"))

    def test_far_crossing_not_fragile(self):
        b = S("PA-FY-TP")["boundary"]
        self.assertEqual(len(b["crossed"]), 1)
        self.assertFalse(b["fragile"])

    def test_basis_switch_detected_from_metadata(self):
        x = S("AC-PA-MORT")
        self.assertEqual(x["basis_diff"]["unexplained"], ["mortality_table"])
        self.assertEqual(q(x["switch_impact"]), D("4100.00"))

    def test_documented_change_reports(self):
        x = S("AC-PA-APPROVED")
        self.assertEqual(x["route"], "REPORT")
        self.assertIn("DOCUMENTED_BASIS_CHANGE", x["reasons"])
        self.assertEqual(q(x["R"]), D("0.00"))

    def test_method_change(self):
        x = S("AC-PA-METHOD")
        self.assertIn("UNEXPLAINED_METHOD_CHANGE", x["reasons"])
        self.assertEqual(x["method_diff"]["unexplained"], ["attribution_order"])

    def test_mldb_switch_changes_colour(self):
        x = S("AC-MLDB-CURVE")
        self.assertEqual(x["colour_change"], ("RED", "AMBER"))
        self.assertEqual(q(x["switch_impact"]), D("2350.00"))
        self.assertEqual(q(x["dc"]["ratio1"]), D("90.16"))

    def test_review_agenda_order(self):
        ag = ao.review_agenda(CTX)
        self.assertEqual(len(ag), 12)
        self.assertEqual(ag[0]["id"], "AC-ACE-FXDATE")
        self.assertEqual([x["priority"] for x in ag][-2:], ["MEDIUM", "MEDIUM"])


class TestInstitutions(unittest.TestCase):
    def test_ace_fx_triage(self):
        x = S("ACE-Q1-GBP")
        t = x["triage"]
        self.assertEqual(q(t["pre_residual"]), D("25454.27"))
        self.assertTrue(t["pre_flag"])
        self.assertEqual(q(t["pre_robust_z"]), D("9.33"))
        self.assertFalse(t["post_flag"])
        self.assertEqual(x["reasons"], ["FX_TRANSLATION_RECLASSIFIED"])
        self.assertEqual(q(x["dc"]["dS"]), D("-228338.83"))

    def test_ace_fx_components(self):
        d = S("ACE-Q1-GBP")["dc"]
        self.assertEqual(q(d["fxA"]), D("541946.03"))
        self.assertEqual(q(d["fxL"]), D("516491.75"))
        self.assertEqual(q(d["E"]), D("-253793.10"))

    def test_ace_fx_date_switch(self):
        x = S("AC-ACE-FXDATE")
        self.assertEqual(q(x["switch_impact"]), D("-25454.27"))
        self.assertEqual(x["route"], "RISK_COMMITTEE_REVIEW")
        self.assertEqual(q(x["dc"]["S1"]), D("2927241.38"))

    def test_northbridge_refusal(self):
        x = S("NB-DB-ATTRIB")
        self.assertEqual(x["route"], "REFUSED")
        self.assertEqual(x["refusal"], "INAPPLICABLE_DC_PLAN")

    def test_northbridge_remittance(self):
        x = S("NB-DC-REMIT")
        self.assertEqual(x["shortfall"], D("5350.00"))
        self.assertTrue(x["late"])
        self.assertEqual(x["days_late"], 2)
        self.assertEqual(q(x["shortfall_pct"]), D("5.00"))
        self.assertEqual(x["presenter"], "DC_GOVERNANCE_COMMITTEE")

    def test_northbridge_unit_price(self):
        x = S("NB-DC-UNITPRICE")
        self.assertEqual(x["route"], "INVESTIGATE")
        self.assertEqual(q(x["robust_z"]), D("-128.16"))

    def test_auk_control_clears(self):
        x = S("AC-AUK-CONTROL")
        self.assertEqual(x["route"], "AUTO_CLEAR")
        self.assertEqual(q(x["R"]), D("200.00"))

    def test_daily_rows(self):
        self.assertEqual(S("PA-D-0319")["reasons"], ["ROBUST_OUTLIER"])
        self.assertFalse(S("PA-D-0319")["classical_flag"])
        self.assertEqual(q(S("PA-D-0310")["exposure"]), D("209665.80"))


class TestPlantedBugs(unittest.TestCase):
    def test_bug_a_misses_offsetting(self):
        m = ao.row(CTX, "PA-Q1-GROSS")
        self.assertFalse(ao.bug_a_net_only(CTX, m))
        x = S("PA-Q1-GROSS")
        self.assertIn("OFFSETTING_RESIDUALS", x["reasons"])
        self.assertEqual(q(x["RA"]), D("118400.00"))
        self.assertEqual(q(x["RL"]), D("113900.00"))
        self.assertEqual(q(x["R"]), D("4500.00"))

    def test_bug_a_agrees_on_large(self):
        self.assertTrue(ao.bug_a_net_only(CTX, ao.row(CTX, "AC-PA-LARGE")))

    def test_bug_b_masks_second_outlier(self):
        self.assertEqual(ao.bug_b_classical_z(CTX), ["2026-03-10"])
        self.assertNotIn("2026-03-19", ao.bug_b_classical_z(CTX))

    def test_bug_c_suppresses_small_switches(self):
        for rid in ("AC-PA-INTERP", "AC-PA-WEDGE", "AC-PA-TWO-SWITCH", "AC-PA-MORT", "AC-PA-METHOD", "AC-ACE-FXDATE"):
            with self.subTest(rid):
                self.assertNotEqual(ao.bug_c_quant_only(CTX, ao.row(CTX, rid)), "RISK_COMMITTEE_REVIEW")
                self.assertEqual(S(rid)["route"], "RISK_COMMITTEE_REVIEW")

    def test_bug_c_also_drops_mask_and_boundary(self):
        self.assertEqual(ao.bug_c_quant_only(CTX, ao.row(CTX, "AC-PA-STALE-MASK")), "AUTO_CLEAR")
        self.assertEqual(ao.bug_c_quant_only(CTX, ao.row(CTX, "MLDB-Q1-TP")), "AUTO_CLEAR")

    def test_naive_check(self):
        nc = ao.naive_check(CTX)
        self.assertEqual(nc["n_missed"], 16)
        self.assertEqual(nc["agree"], 3)
        self.assertEqual(nc["missed"], o.summary(CTX)["naive_missed"])


class TestAcceptanceChallenge(unittest.TestCase):
    def test_passes(self):
        ac = ao.acceptance_challenge(CTX)
        self.assertTrue(ac["passed"])
        self.assertEqual(ac["n"], 11)

    def test_small_switches_all_below_threshold_and_reviewed(self):
        ac = ao.acceptance_challenge(CTX)
        self.assertEqual(ac["n_small_switch"], 7)
        self.assertTrue(ac["small_switches_below_T"])
        self.assertTrue(ac["small_switches_all_reviewed"])

    def test_quant_filter_auto_approves_eight(self):
        ac = ao.acceptance_challenge(CTX)
        self.assertEqual(ac["quant_cleared_but_reviewed"], ["AC-PA-INTERP", "AC-PA-WEDGE", "AC-PA-TWO-SWITCH", "AC-PA-MORT",
                                                            "AC-PA-METHOD", "AC-PA-STALE-MASK", "AC-MLDB-CURVE", "AC-ACE-FXDATE"])

    def test_headline_switch(self):
        x = S("AC-PA-INTERP")
        self.assertEqual(q(x["switch_impact"]), D("8500.00"))
        self.assertEqual(q(abs(x["switch_impact"]) / x["dc"]["L1"] * 100), D("0.18"))
        self.assertEqual(ao.quant_only_filter(CTX, ao.row(CTX, "AC-PA-INTERP")), "AUTO_CLEAR")
        self.assertEqual(x["route"], "RISK_COMMITTEE_REVIEW")
        self.assertIn("UNEXPLAINED_BASIS_SWITCH", x["reasons"])

    def test_two_switch_near_zero_net(self):
        x = S("AC-PA-TWO-SWITCH")
        self.assertEqual(q(x["switch_impact"]), D("580.00"))
        self.assertEqual(sorted(x["basis_diff"]["unexplained"]), ["curve_interpolation", "inflation_wedge_bp"])

    def test_oracle_agrees_on_panels(self):
        for p in ao.acceptance_challenge(CTX)["panels"]:
            with self.subTest(p["id"]):
                self.assertEqual(p["route"], OR[p["id"]]["route"])
                self.assertEqual(p["quant_filter"], o.quant_filter(CTX, ao.row(CTX, p["id"])))


class TestMonthlySeries(unittest.TestCase):
    def test_raw_flags_december_only(self):
        mo = ao.plan_a_monthly(CTX)
        self.assertEqual(mo["raw_flags"], ["2025-12-31"])
        self.assertEqual(mo["ex_cash_flags"], [])

    def test_monthly_total_and_december(self):
        mo = ao.plan_a_monthly(CTX)
        dec_ = next(r for r in mo["rows"] if r["month_end"] == "2025-12-31")
        self.assertEqual(q(dec_["dS"]), D("460567.92"))
        self.assertEqual(q(dec_["cash"]), D("346725.00"))
        self.assertEqual(q(mo["total_dS"]), D("734372.01"))

    def test_monthly_assets_from_ch15(self):
        from ch15_stale_observations import stale_observations as st
        ame = st.load()["plan_a"]["asset_month_ends"]
        for r in CTX["plan_a_monthly"]:
            self.assertEqual(D(r["assets"]), D(ame[r["month_end"]]))


class TestSummary(unittest.TestCase):
    def test_fingerprint_stable(self):
        self.assertEqual(ao.fingerprint(CTX), ao.fingerprint(ao.load()))
        self.assertEqual(len(ao.fingerprint(CTX)), 16)

    def test_main_runs(self):
        r = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch19_attribution_outliers/attribution_outliers.py")],
                           capture_output=True, text=True, check=True)
        self.assertIn("acceptance True", r.stdout)

    def test_summary_json_serialisable(self):
        json.dumps(ao.summary(CTX), default=str)


if __name__ == "__main__":
    unittest.main()
