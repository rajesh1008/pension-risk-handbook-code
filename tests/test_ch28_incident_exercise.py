"""Chapter 28 (incident exercise): Mercia Staff Plan A's false funding improvement around the Halden bulk transfer —
custodian path and TWR, liability roll-forwards, in-transit tranche, governed positions, reconciliation, funding bridge,
manager credit, acceptance challenge (contribution posted next period v return surprise), regulatory-reporting
assessments, containment and addendum discipline, disclosure control, tabletop exercise, investigation trace, internal
audit findings, planted bugs and the independent oracle."""
import copy
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch28_incident_exercise import incident_exercise as ie  # noqa: E402
from ch28_incident_exercise import oracle  # noqa: E402

CTX = ie.load()
CP = ie.custodian_path(CTX)
TR = ie.transit(CTX)
LA = ie.plan_a_liabilities(CTX)
LH = ie.halden_liabilities(CTX)
POS = ie.positions(CTX)
REC = ie.reconcile_reported(CTX)
FB = ie.funding_bridge(CTX)
FI = ie.false_improvement(CTX)
MC = ie.manager_credit(CTX)
AC = ie.acceptance_challenge(CTX)
ROWS = {r["id"]: r for r in AC["rows"]}
TA = ie.tpr_assessment(CTX)
EX = ie.evaluate_exercise(CTX)
IT = ie.investigation_trace(CTX)
BUGS = ie.bug_effects(CTX)
ORA = oracle.run()

EXPECTED = {"M01": "TRANSFER_IN_FLOW", "M02": "TRANSFER_IN_TRANSIT", "M03": "FX_TRANSLATION", "M04": "TRANSFER_IN_TRANSIT", "M05": "BENEFIT_TIMING",
            "M06": "BENEFIT_TIMING", "M07": "CONTRIBUTION_NEXT_PERIOD", "M08": "CONTRIBUTION_NEXT_PERIOD", "M09": "RETURN_SURPRISE", "M10": "MEMBERSHIP_EXPERIENCE",
            "M11": "INCONSISTENT_DENOMINATOR", "M12": "INCONSISTENT_DENOMINATOR", "M13": "ASSET_MEASURE_MISMATCH", "M14": "BASIS_MISMATCH",
            "M15": "INAPPLICABLE_DC_PLAN", "M16": "CONTRIBUTION_NEXT_PERIOD", "M17": "RETURN_SURPRISE", "M18": "TRANSFER_IN_FLOW", "M19": "CONTRIBUTION_NEXT_PERIOD",
            "M20": "UNEXPLAINED_HOLD", "M21": "PERIOD_MISMATCH", "M22": "CONTRIBUTION_IN_PERIOD", "M23": "FX_TRANSLATION", "M24": "UNEXPLAINED_HOLD"}


class TestFixture(unittest.TestCase):
    def test_id_and_labels(self):
        self.assertEqual(CTX["fixture_id"], "CH28-1.0.0")
        self.assertIn("SYNTHETIC", CTX["synthetic_label"])
        self.assertTrue(CTX["not_legal_advice"].startswith("Nothing in this fixture or the lab is legal"))

    def test_consumes_ch25_roll_forward(self):
        self.assertEqual(CTX["consumes"]["CH25-1.0.0"]["pa_tp_30jun_as_known_2026_07_10"], "4741312.86")
        self.assertEqual(CTX["plan_a"]["liabilities_open"], "4741312.86")

    def test_consumes_ch22_policy(self):
        self.assertEqual(CTX["disclosure_policy"]["k"], 5)
        self.assertEqual(CTX["consumes"]["CH22-1.0.0"]["dominance_k_pct"], 80)

    def test_counts(self):
        self.assertEqual(len(CTX["items"]), 24)
        self.assertEqual(len(CTX["injects"]), 12)
        self.assertEqual(len(CTX["halden"]["members"]), 13)
        self.assertEqual(len(CTX["evidence"]), 25)
        self.assertEqual(len(CTX["findings"]), 6)

    def test_people_include_reviewer(self):
        self.assertEqual(CTX["people"]["F. Castellano"], "HEAD_OF_INTERNAL_AUDIT")
        self.assertEqual(CTX["people"]["R. Iyer"], "HEAD_OF_PENSIONS_FINANCE")

    def test_tv_and_tp_totals(self):
        self.assertEqual(ie.tv_total(CTX), D("206000.00"))
        self.assertEqual(LH["at_completion"], D("224300.00"))

    def test_holidays_include_summer_bank_holiday(self):
        self.assertIn("2026-08-31", CTX["holidays"])


class TestAssets(unittest.TestCase):
    def test_custodian_close(self):
        self.assertEqual(CP["close"], D("4837260.32"))

    def test_eight_segments(self):
        self.assertEqual(len(CP["rows"]), 8)

    def test_flows_total(self):
        self.assertEqual(CP["flows"], D("31500.00") - D("61200.00") + D("123610.39"))

    def test_return_money(self):
        self.assertEqual(CP["return_money"], D("120999.93"))

    def test_twr(self):
        self.assertEqual(MC["twr"], D("2.6184"))

    def test_benchmark(self):
        self.assertEqual(MC["benchmark"], D("2.4855"))

    def test_active(self):
        self.assertEqual(MC["active_pp"], D("0.1328"))

    def test_naive_twr_includes_transfer(self):
        self.assertEqual(MC["naive_twr"], D("5.3037"))
        self.assertEqual(MC["naive_active_pp"], D("2.8181"))

    def test_value_added(self):
        self.assertEqual(MC["value_added"], D("6090.11"))

    def test_credit_label(self):
        self.assertEqual(MC["credit"], "MODEST_OUTPERFORMANCE")

    def test_transfer_segment_coded_income(self):
        seg = next(r for r in CP["rows"] if r["flow_type"] == "TRANSFER_IN")
        self.assertEqual(seg["coded_as"], "INCOME")
        self.assertEqual(seg["end"], "2026-09-24")


class TestTransit(unittest.TestCase):
    def test_agreed(self):
        self.assertEqual(TR["agreed_gbp"], D("82389.61"))

    def test_close(self):
        self.assertEqual(TR["close_gbp"], D("81985.04"))

    def test_price_leg(self):
        self.assertEqual(TR["price_effect"], D("660.17"))

    def test_rate_leg(self):
        self.assertEqual(TR["fx_effect"], D("-1064.74"))

    def test_legs_sum(self):
        self.assertEqual(TR["price_effect"] + TR["fx_effect"], TR["change"])
        self.assertEqual(TR["change"], D("-404.57"))

    def test_cash_plus_agreed_units_equals_tv(self):
        self.assertEqual(TR["agreed_gbp"] + D(CTX["halden"]["tranches"]["cash"]["amount"]), D("206000.00"))

    def test_credit_day(self):
        self.assertEqual(TR["credit_gbp"], D("81510.86"))
        self.assertEqual(TR["oct_rate_effect"], D("-279.33"))
        self.assertEqual(TR["oct_price_effect"], D("-194.85"))


class TestLiabilities(unittest.TestCase):
    def test_plan_a_interest(self):
        self.assertEqual(LA["interest"], D("60922.56"))

    def test_plan_a_yield(self):
        self.assertEqual(LA["yield"], D("128364.02"))
        self.assertEqual(LA["yield_change"], D("-0.0016"))

    def test_plan_a_close(self):
        self.assertEqual(LA["close"], D("4847629.44"))

    def test_membership(self):
        self.assertEqual(LA["membership"], D("-31570.00"))

    def test_benefits(self):
        self.assertEqual(LA["benefits"], D("-61200.00"))

    def test_halden_close(self):
        self.assertEqual(LH["close"], D("227908.45"))
        self.assertEqual(LH["roll"], D("3608.45"))

    def test_halden_fourteen_rows_overstates(self):
        h14 = ie.halden_liabilities(CTX, CTX["halden"]["members"] + CTX["halden"]["excluded"])
        self.assertEqual(h14["at_completion"] - LH["at_completion"], D("10650.00"))
        self.assertEqual(h14["members"], 14)


class TestPositions(unittest.TestCase):
    def test_published_open(self):
        self.assertEqual(POS["published_open"]["ratio"], D("97.4909"))

    def test_governed_open(self):
        self.assertEqual(POS["governed_open"]["ratio"], D("98.0583"))
        self.assertEqual(POS["governed_open"]["assets"], D("4649250.00"))

    def test_reported_close(self):
        self.assertEqual(POS["reported_close"]["ratio"], D("101.4857"))

    def test_governed_close(self):
        self.assertEqual(POS["governed_close"]["ratio"], D("97.8112"))
        self.assertEqual(POS["governed_close"]["assets"], D("4964445.36"))
        self.assertEqual(POS["governed_close"]["liabilities"], D("5075537.89"))

    def test_measures_labelled(self):
        self.assertEqual(POS["published_open"]["measure"], "CUSTODIAN")
        self.assertEqual(POS["governed_close"]["measure"], "GOVERNED")

    def test_false_improvement(self):
        self.assertEqual(FI["reported_change"], D("3.9948"))
        self.assertEqual(FI["true_change"], D("-0.2471"))
        self.assertEqual(FI["false_part"], D("4.2419"))

    def test_false_part_split(self):
        self.assertEqual(FI["closing_overstatement"] + FI["opening_understatement"], FI["false_part"])

    def test_opening_restatement(self):
        o = ie.opening_restatement(CTX)
        self.assertEqual(o["pp"], D("0.5674"))


class TestReconciliation(unittest.TestCase):
    def test_zero_residual(self):
        self.assertEqual(REC["residual"], D("0.0000"))

    def test_order(self):
        self.assertEqual([s["step"] for s in REC["steps"]], list(ie.REC_ORDER))

    def test_denominator_step(self):
        self.assertEqual(REC["steps"][0]["pp"], D("-4.5570"))
        self.assertEqual(REC["steps"][0]["liabilities"], D("227908.45"))

    def test_other_steps(self):
        self.assertEqual([s["pp"] for s in REC["steps"][1:]], [D("-0.0080"), D("0.5674"), D("0.3231")])

    def test_sum(self):
        self.assertEqual(REC["sum_pp"], D("-3.6745"))


class TestBridge(unittest.TestCase):
    def test_residuals(self):
        self.assertEqual(FB["money_residual"], D("0.00"))
        self.assertEqual(FB["pp_residual"], D("0.0000"))
        self.assertEqual(FB["asset_residual"], D("0.00"))
        self.assertEqual(FB["liability_residual"], D("0.00"))

    def test_pp_sum_is_true_change(self):
        self.assertEqual(FB["pp_sum"], FI["true_change"])

    def test_order(self):
        self.assertEqual([r["item"] for r in FB["rows"]], list(ie.BRIDGE_ORDER))

    def test_benefits_cost_points_not_money(self):
        b = next(r for r in FB["rows"] if r["item"] == "BENEFITS")
        self.assertEqual(b["surplus"], D("0.00"))
        self.assertEqual(b["pp"], D("-0.0167"))

    def test_transfer_strain(self):
        t = next(r for r in FB["rows"] if r["item"] == "TRANSFER_IN")
        self.assertEqual(t["surplus"], D("-18300.00"))
        self.assertEqual(t["pp"], D("-0.2631"))

    def test_strain_contribution(self):
        self.assertEqual(next(r for r in FB["rows"] if r["item"] == "STRAIN_CONTRIBUTION")["pp"], D("0.3608"))

    def test_return_and_yield(self):
        self.assertEqual(next(r for r in FB["rows"] if r["item"] == "INVESTMENT_RETURN")["pp"], D("2.5854"))
        self.assertEqual(next(r for r in FB["rows"] if r["item"] == "YIELD")["pp"], D("-2.6599"))

    def test_surplus_change(self):
        self.assertEqual(FB["surplus_close"] - FB["surplus_open"], D("-19029.67"))


class TestAcceptance(unittest.TestCase):
    def test_no_mismatches(self):
        self.assertEqual(AC["mismatches"], [])

    def test_counts(self):
        self.assertEqual(AC["counts"]["CONTRIBUTION_NEXT_PERIOD"], 4)
        self.assertEqual(AC["counts"]["RETURN_SURPRISE"], 2)
        self.assertEqual(sum(AC["counts"].values()), 24)

    def test_headline_pair(self):
        self.assertEqual(AC["headline_pair"], {"M16": "CONTRIBUTION_NEXT_PERIOD", "M17": "RETURN_SURPRISE"})

    def test_credited_only_return_surprises(self):
        self.assertEqual(AC["credited"], ["M09", "M17"])

    def test_naive_false_credits(self):
        self.assertEqual(AC["naive_false_credits"], ["M01", "M04", "M16", "M20", "M21", "M24"])

    def test_naive_false_accepts(self):
        self.assertEqual(AC["naive_false_accepts"], ["M11", "M12", "M13", "M14", "M15"])

    def test_m09_amount_is_value_added(self):
        self.assertEqual(ROWS["M09"]["amount"], D("6090.11"))

    def test_m12_ratio_gap(self):
        self.assertEqual(ROWS["M12"]["amount"], D("4.5571"))

    def test_mirror_missing_holds(self):
        c = copy.deepcopy(CTX)
        c["_items"]["M16"]["ev"]["mirror"] = None
        self.assertEqual(ie.classify(c, c["_items"]["M16"]), "UNEXPLAINED_HOLD")

    def test_mirror_amount_must_match(self):
        c = copy.deepcopy(CTX)
        c["_items"]["M08"]["amount"] = "-18450.00"
        c["items"] = [c["_items"][k] for k in c["_items"]]
        self.assertEqual(ie.classify(c, c["_items"]["M16"]), "UNEXPLAINED_HOLD")

    def test_return_needs_independent_price(self):
        c = copy.deepcopy(CTX)
        c["_items"]["M17"]["ev"]["valuation"]["independent"] = False
        self.assertEqual(ie.classify(c, c["_items"]["M17"]), "UNEXPLAINED_HOLD")

    def test_return_amount_must_be_explained(self):
        c = copy.deepcopy(CTX)
        c["_items"]["M17"]["ev"]["valuation"]["explains"] = "12250.00"
        self.assertEqual(ie.classify(c, c["_items"]["M17"]), "UNEXPLAINED_HOLD")

    def test_units_credit_in_october_is_flow(self):
        self.assertEqual(ROWS["M18"]["amount"], D("81510.86"))


def _mk_item(iid):
    def t(self):
        self.assertEqual(ROWS[iid]["verdict"], EXPECTED[iid])
    return t


for _iid in EXPECTED:
    setattr(TestAcceptance, f"test_item_{_iid}", _mk_item(_iid))


class TestRegulatory(unittest.TestCase):
    def test_three_payment_failures(self):
        self.assertEqual(TA["failures"], 3)

    def test_member_parts_on_time_electronic(self):
        mem = [r for r in ie.contribution_checks(CTX) if r["part"] == "MEMBER"]
        self.assertTrue(all(r["status"] == "ON_TIME" for r in mem))

    def test_naive_false_alarms(self):
        self.assertEqual(TA["naive_false_alarms"], 2)

    def test_first_two_recorded_not_reported(self):
        self.assertEqual([x["decision"] for x in TA["decisions"]], ["RECORD_NOT_REPORT", "RECORD_NOT_REPORT", "REPORT_TPR_AND_MEMBERS"])

    def test_report_deadline_ten_working_days(self):
        self.assertEqual(TA["report"]["identified"], "2026-10-22")
        self.assertEqual(TA["report"]["deadline"], "2026-11-05")
        self.assertTrue(TA["on_time"])

    def test_first_identification_skips_weekend(self):
        self.assertEqual(TA["decisions"][0]["identified"], "2026-08-24")

    def test_data_base(self):
        x = ie.data_incident(CTX)
        self.assertEqual(x["decision"], "RECORD_NOT_NOTIFY")
        self.assertEqual(x["deadline"], "2026-10-10T17:20")
        self.assertEqual(x["processor_to_controller_min"], 45)
        self.assertTrue(x["record_in_breach_log"])

    def test_data_variant(self):
        x = ie.data_incident(CTX, "UNENCRYPTED_OPENED")
        self.assertEqual(x["decision"], "NOTIFY_AND_COMMUNICATE")
        self.assertTrue(x["notify"] and x["communicate"])

    def test_authority_name_after_30_september(self):
        self.assertEqual(ie.data_incident(CTX)["authority"], "Information Commission")

    def test_reg12_base(self):
        r = ie.reg12_check(CTX)
        self.assertEqual((r["window_end"], r["margin_days"], r["decision"]), ("2026-10-03", 1, "CONDITIONS_EVIDENCED"))
        self.assertTrue(r["letters_one_month_before"])

    def test_reg12_variant(self):
        self.assertEqual(ie.reg12_check(CTX, "2026-10-06")["decision"], "ESCALATE_TO_LEGAL_ADVISERS")

    def test_pra(self):
        self.assertEqual(ie.pra_assessment(CTX)["decision"], "RECORD_NOT_REPORTABLE")

    def test_dashboard_not_breach(self):
        self.assertTrue(TA["dashboard_misstatement"].startswith("NO_BREACH_IDENTIFIED"))


class TestContainment(unittest.TestCase):
    def test_severity(self):
        self.assertEqual(ie.severity(CTX), "S1")

    def test_drift(self):
        self.assertEqual(ie.drift(CTX), {"move_pct": D("4.0976"), "rag": "RED"})

    def test_escalation(self):
        e = ie.escalation(CTX)
        self.assertEqual((e["owner_min"], e["ops_risk_min"], e["status"]), (15, 160, "LATE"))
        self.assertEqual(e["chair_deadline"], "2026-10-07T09:10")

    def test_breaker(self):
        b = ie.breaker(CTX)
        self.assertEqual(b["final"], "CLOSED")
        self.assertTrue(all(x["valid"] for x in b["log"]))
        self.assertEqual(b["held_hours"], D("410.25"))
        self.assertEqual(b["opened_after_detection_min"], 35)

    def test_breaker_invalid_transition(self):
        c = copy.deepcopy(CTX)
        c["breaker_actions"] = [c["breaker_actions"][0], c["breaker_actions"][2]]
        self.assertFalse(ie.breaker(c)["log"][1]["valid"])

    def test_reissue_refused(self):
        self.assertEqual(ie.pack_action(CTX, "REISSUE"), {"outcome": "REFUSED", "code": "ISSUED_PACK_IMMUTABLE", "remedy": "ADDENDUM"})

    def test_addendum(self):
        a = ie.pack_action(CTX, "ADDENDUM")
        self.assertEqual(a["retracts"], ["P3"])
        self.assertEqual(a["panel"]["closing"], D("97.8112"))
        self.assertEqual(len(a["original_hash"]), 16)

    def test_commentary_text(self):
        self.assertIn("97.49% to 101.49%", ie.commentary_p3(CTX))
        self.assertIn("returned 5.30% against a benchmark of 2.49%", ie.commentary_p3(CTX))

    def test_disclosure(self):
        t = ie.disclosure_table(CTX)
        self.assertEqual(t["suppressed_cells"], 4)
        self.assertTrue(all(m["publishable"] for m in t["margins"]))

    def test_disclosure_dominance(self):
        c = copy.deepcopy(CTX)
        c["halden"]["members"][8]["pa_tp"] = "900000.00"
        dm = next(m for m in ie.disclosure_table(c)["margins"] if m["value"] == "DEFERRED")
        self.assertFalse(dm["publishable"])


class TestExercise(unittest.TestCase):
    def test_score(self):
        self.assertEqual((EX["correct"], EX["on_time"], EX["both"], EX["n"]), (10, 10, 8, 12))

    def test_wrong_and_late(self):
        self.assertEqual(EX["wrong"], ["I04", "I08"])
        self.assertEqual(EX["late"], ["I06", "I12"])

    def test_expected_decisions(self):
        e = ie.expected_decisions(CTX)
        self.assertEqual(e["I04"], "LOAD_13")
        self.assertEqual(e["I11"], "REFUSE_INAPPLICABLE_DC_PLAN")
        self.assertEqual(e["I10"], "ADDENDUM")

    def test_objectives(self):
        self.assertEqual(EX["objectives"]["O5"], {"injects": 5, "met": 2})


class TestTrace(unittest.TestCase):
    def test_chain(self):
        self.assertTrue(IT["verify"]["ok"])
        self.assertEqual(IT["verify"]["length"], 25)
        self.assertEqual(IT["verify"]["head"], "eb86432e54459126")

    def test_tamper(self):
        self.assertEqual(IT["tamper"]["first_bad"], 13)

    def test_hypotheses(self):
        self.assertIn("H1_REJECTED", IT["hypotheses"])
        self.assertIn("H2_CONFIRMED", IT["hypotheses"])
        self.assertIn("H6_CONFIRMED", IT["hypotheses"])

    def test_every_step_cites_known_evidence(self):
        for x in IT["chain"]:
            for e in x["step"]["evidence"]:
                self.assertIn(e, CTX["_ev"])


class TestFindings(unittest.TestCase):
    def test_all_accepted(self):
        self.assertTrue(all(f["accepted"] for f in ie.findings_check(CTX)))

    def test_single_evidence_rejected(self):
        bad = copy.deepcopy(CTX["findings"])
        bad[3]["evidence"] = ["E18"]
        self.assertEqual(ie.findings_check(CTX, bad)[3]["codes"], ["INSUFFICIENT_EVIDENCE"])

    def test_management_only_rejected(self):
        bad = copy.deepcopy(CTX["findings"])
        bad[0]["evidence"] = ["E04", "E17"]
        self.assertIn("NO_INDEPENDENT_EVIDENCE", ie.findings_check(CTX, bad)[0]["codes"])

    def test_unknown_owner_rejected(self):
        bad = copy.deepcopy(CTX["findings"])
        bad[1]["owner"] = "Nobody"
        self.assertIn("OWNER_UNKNOWN", ie.findings_check(CTX, bad)[1]["codes"])

    def test_missing_trace_step(self):
        bad = copy.deepcopy(CTX["findings"])
        bad[2]["trace"] = ["T99"]
        self.assertIn("TRACE_STEP_MISSING", ie.findings_check(CTX, bad)[2]["codes"])


class TestBugs(unittest.TestCase):
    def test_bug_a(self):
        self.assertEqual(BUGS["a"]["changed_items"], ["M01", "M16", "M20", "M24"])
        self.assertEqual(BUGS["a"]["twr"], D("5.3037"))

    def test_bug_b(self):
        self.assertEqual(BUGS["b"]["changed_items"], ["M11", "M12"])
        self.assertEqual(BUGS["b"]["governed_close"], D("102.4098"))

    def test_bug_c(self):
        self.assertEqual(BUGS["c"]["changed_items"], ["M03", "M04"])
        self.assertEqual(BUGS["c"]["governed_close"], D("97.8192"))

    def test_bugs_leave_bridge_balanced_but_wrong(self):
        fb = ie.funding_bridge(CTX, bugs=("b",))
        self.assertEqual(fb["money_residual"], D("0.00"))
        self.assertNotEqual(fb["ratio_close"], FB["ratio_close"])


class TestOracle(unittest.TestCase):
    def test_all_pass(self):
        self.assertEqual(sum(ok for _, ok, _ in ORA), len(ORA))
        self.assertEqual(len(ORA), 26)


def _mk_oracle(i):
    def t(self):
        name, ok, msg = ORA[i]
        self.assertTrue(ok, f"{name}: {msg}")
    return t


for _i, (_n, _ok, _m) in enumerate(ORA):
    setattr(TestOracle, f"test_oracle_{_i:02d}_{_n}", _mk_oracle(_i))


class TestSummary(unittest.TestCase):
    def test_fingerprint_stable(self):
        self.assertEqual(ie.fingerprint(CTX), ie.fingerprint(ie.load()))

    def test_northbridge_refused(self):
        self.assertEqual(ROWS["M15"]["verdict"], "INAPPLICABLE_DC_PLAN")


if __name__ == "__main__":
    unittest.main()
