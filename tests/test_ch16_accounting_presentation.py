"""Chapter 16 tests: accounting presentation and the accounting worksheet (fixture CH16-1.0.0)."""
import json
import subprocess
import sys
import unittest
from dataclasses import replace
from decimal import Decimal as D
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from ch16_accounting_presentation import accounting_worksheet as aw  # noqa: E402
from ch16_accounting_presentation import oracle as orc  # noqa: E402

CTX = aw.load()
EXP = orc.expected()
WS = aw.ias19_worksheet(CTX)
VIEW = aw.statement_view(WS)
AC = aw.acceptance_challenge(CTX)
ROWS = {r["id"]: r for r in AC["rows"]}


def q(x: F) -> D:
    return D(x.numerator) / D(x.denominator)


class FixtureTests(unittest.TestCase):
    def test_fixture_id_and_labels(self):
        self.assertEqual(CTX["fixture_id"], "CH16-1.0.0")
        self.assertIn("SYNTHETIC", CTX["synthetic_label"])
        for k in ("CH10-1.0.0", "CH11-1.0.0", "CH12-1.0.0", "CH13-1.0.0", "CH14-1.0.0", "CH15-1.0.0"):
            self.assertIn(k, CTX["consumes"])

    def test_fixture_regenerates_identically(self):
        p = ROOT / "code/ch16_accounting_presentation/fixture_ch16.json"
        before = p.read_bytes()
        subprocess.run([sys.executable, str(ROOT / "planning/_make_fixture_ch16.py")], check=True, capture_output=True)
        self.assertEqual(before, p.read_bytes())

    def test_pinned_bridges_tie_to_live_ch13(self):
        self.assertTrue(all(aw.tie_check(CTX).values()))

    def test_reporting_period(self):
        rp = CTX["reporting_period"]
        self.assertEqual((rp["start"], rp["end"], rp["opening_measurement_date"]), ("2025-04-01", "2026-03-31", "2025-03-31"))
        self.assertEqual(aw.day_before(rp["start"]), rp["opening_measurement_date"])

    def test_ifrs18_not_applied(self):
        self.assertIn("1 January 2027", CTX["standards_in_force"]["IAS_19"])

    def test_oracle_identities(self):
        self.assertTrue(all(EXP["identities"].values()))


class PlanAIAS19Tests(unittest.TestCase):
    def test_endpoints_reconcile_to_chapters_10_to_13(self):
        c = aw.components(CTX, "PLAN_A")
        self.assertEqual(c["opening_dbo"], D("4647598.62"))
        self.assertEqual(c["closing_dbo"], D("4309847.59"))
        self.assertEqual(c["opening_assets"], D("4176894.00"))
        self.assertEqual(c["closing_assets"], D("4650000.00"))
        self.assertEqual(VIEW["opening"], D("-470704.62"))
        self.assertEqual(VIEW["closing"], D("340152.41"))

    def test_profit_or_loss(self):
        self.assertEqual(VIEW["pl_charge"], {"CURRENT_SERVICE_COST_NET": D("74860.00"), "PAST_SERVICE_COST_AND_SETTLEMENT": D("-7360.00"),
                                             "ADMINISTRATION_COSTS": D("18000.00"), "NET_INTEREST": D("23379.96")})
        self.assertEqual(VIEW["pl_total_charge"], D("108879.96"))
        self.assertEqual(VIEW["operating_charge"], D("85500.00"))
        self.assertEqual(VIEW["finance_charge"], D("23379.96"))
        self.assertEqual(q(EXP["plan_a"]["pl_charge"]), VIEW["pl_total_charge"])
        self.assertEqual(q(EXP["plan_a"]["operating"]), VIEW["operating_charge"])

    def test_net_interest_components(self):
        c = aw.components(CTX, "PLAN_A")
        self.assertEqual((c["interest_income"], c["interest_cost"]), (D("233434.00"), D("256813.96")))
        self.assertEqual(c["interest_cost"] - c["interest_income"], D("23379.96"))

    def test_oci(self):
        self.assertEqual(VIEW["oci"]["RETURN_ON_ASSETS_EXCL_INTEREST"], D("-2028.00"))
        self.assertEqual(VIEW["oci"]["ACTUARIAL_DEMOGRAPHIC"], D("115261.53"))
        self.assertEqual(VIEW["oci"]["ACTUARIAL_FINANCIAL"], D("349726.88"))
        self.assertEqual(VIEW["oci"]["ACTUARIAL_EXPERIENCE"], D("10776.58"))
        self.assertEqual(VIEW["oci_total"], D("473736.99"))
        self.assertEqual(q(EXP["plan_a"]["oci"]), VIEW["oci_total"])

    def test_oci_equals_ch13_gain(self):
        self.assertEqual(VIEW["oci_total"], D("473736.99"))  # CH13 expected-vs-actual gain

    def test_contributions_split(self):
        self.assertEqual(VIEW["contributions"], D("446000.00"))
        self.assertEqual(aw.components(CTX, "PLAN_A")["member_contributions"], D("30000"))

    def test_movement_identity(self):
        self.assertEqual(VIEW["opening"] - VIEW["pl_total_charge"] + VIEW["oci_total"] + VIEW["contributions"], VIEW["closing"])
        self.assertEqual(VIEW["total_comprehensive_charge"], D("-364857.03"))

    def test_worksheet_lines_labelled(self):
        for l in WS.lines:
            self.assertEqual((l.basis, l.currency, l.period_start, l.period_end), ("IAS_19", "GBP", "2025-04-01", "2026-03-31"))
        self.assertEqual(next(l for l in WS.lines if l.code == "OPENING_NET").measurement_date, "2025-03-31")

    def test_gate_accepts_base(self):
        r = aw.gate(WS)
        self.assertTrue(r["accepted"])
        self.assertEqual(r["closing"], D("340152.41"))

    def test_reconciliations_para_141(self):
        rc = aw.reconciliations(CTX)
        self.assertEqual(rc["assets_closing"], D("4650000.00"))
        self.assertEqual(rc["dbo_closing"], D("4309847.59"))
        self.assertEqual(rc["ceiling_closing"], D("0"))
        self.assertIn(("Plan participants' contributions", D("30000")), rc["assets"])
        self.assertIn(("Gain on settlement", D("-7360.00")), rc["dbo"])

    def test_journals_balance(self):
        j = {e["id"]: e for e in aw.journals(CTX)}
        self.assertEqual(j["J1"]["total"], D("108879.96"))
        self.assertEqual(j["J2"]["total"], D("473736.99"))
        self.assertEqual(j["J3"]["total"], D("446000.00"))
        self.assertIn(("Cr", "Cash", D("438000.00")), j["J3"]["lines"])

    def test_para114_view(self):
        p = aw.para114_view(CTX)
        self.assertEqual(p["strict_net"], D("329652.41"))
        self.assertEqual(p["unpaid"], D("10500"))
        self.assertEqual(p["equity_effect"], D("0"))
        self.assertEqual(q(EXP["para114_strict_net"]), p["strict_net"])

    def test_frs102_matches(self):
        fw = aw.frs102_worksheet(CTX)
        self.assertEqual(aw.statement_view(fw)["pl_total_charge"], VIEW["pl_total_charge"])
        self.assertTrue(aw.check(fw)["accepted"])
        self.assertTrue(all(l.basis == "FRS_102_S28" for l in fw.lines))


class CeilingTests(unittest.TestCase):
    def test_base_refund_no_effect(self):
        c = aw.ceiling(CTX, "PLAN_A", "BASE_UNCONDITIONAL_REFUND")
        self.assertEqual((c["effect_closing"], c["recognised_net"]), (D("0"), D("340152.41")))

    def test_no_refund_sensitivity(self):
        c = aw.ceiling(CTX, "PLAN_A", "SENSITIVITY_NO_REFUND")
        self.assertEqual(c["effect_closing"], D("340152.41"))
        self.assertEqual(c["recognised_net"], D("0"))
        self.assertEqual(c["remeasurement_of_effect"], D("-340152.41"))
        self.assertEqual(q(EXP["ceiling_nr"]["effect"]), c["effect_closing"])
        v = aw.statement_view(aw.ias19_worksheet(CTX, "PLAN_A", "SENSITIVITY_NO_REFUND"))
        self.assertEqual(v["oci_total"], D("133584.58"))
        self.assertEqual(v["pl_total_charge"], D("108879.96"))

    def test_interest_on_effect_nil_this_year(self):
        self.assertEqual(aw.ceiling(CTX, "PLAN_A", "SENSITIVITY_NO_REFUND")["interest_on_effect"], D("0"))

    def test_next_year_interest_variants(self):
        self.assertEqual(aw.ceiling_interest(CTX, "CORRECT").total("PL"), D("0"))
        self.assertEqual(aw.ceiling_interest(CTX, "DOUBLE_COUNT").total("PL"), D("-20239.07"))
        self.assertEqual(aw.ceiling_interest(CTX, "GROSS_SURPLUS").total("PL"), D("20239.07"))
        self.assertEqual(q(EXP["ceiling_interest"]["gross"]), D("20239.07"))
        self.assertEqual(aw.check(aw.ceiling_interest(CTX, "GROSS_SURPLUS"))["code"], "CEILING_INTEREST_OMITTED")

    def test_mldb_p24(self):
        c = aw.ceiling(CTX, "MLDB", "NO_REFUND")
        self.assertEqual(c["pv_committed"], D("88175.38"))
        self.assertEqual(c["p24_liability"], D("61528.26"))
        self.assertEqual(c["recognised_net"], D("-88175.38"))
        self.assertEqual(q(EXP["mldb_p24"]["p24"]), c["p24_liability"])
        self.assertEqual(aw.ceiling(CTX, "MLDB", "UNCONDITIONAL_REFUND")["p24_liability"], D("0"))

    def test_mldb_statements(self):
        v = aw.statement_view(aw.ias19_worksheet(CTX, "MLDB", "UNCONDITIONAL_REFUND"))
        self.assertEqual(v["pl_charge"]["CURRENT_SERVICE_COST_NET"], D("0"))
        self.assertEqual(v["pl_total_charge"], D("8151.36"))
        self.assertEqual(v["oci_total"], D("57922.66"))
        vn = aw.statement_view(aw.ias19_worksheet(CTX, "MLDB", "NO_REFUND"))
        self.assertEqual(vn["oci_total"], D("-3605.60"))
        self.assertEqual(vn["closing"], D("-88175.38"))


class ASC715Tests(unittest.TestCase):
    U = aw.asc715(CTX)

    def test_expected_return(self):
        self.assertEqual(self.U["expected_return"], D("273376.95"))
        self.assertEqual(q(EXP["asc715"]["er"]), self.U["expected_return"])
        e = aw.expected_return(CTX)
        self.assertEqual(aw.r2(e["on_opening"]), D("271498.11"))

    def test_expected_return_at_discount_rate_equals_interest_income(self):
        self.assertEqual(aw.expected_return(CTX, D("0.0555"))["total"], D("233434.00"))

    def test_corridor(self):
        self.assertEqual(self.U["corridor"], D("464759.86"))
        self.assertEqual(self.U["amortisation"], D("12270.01"))
        self.assertEqual(q(EXP["asc715"]["amort"]), self.U["amortisation"])

    def test_npbc_and_split(self):
        self.assertEqual(self.U["npbc"], D("70567.02"))
        self.assertEqual(self.U["operating"], D("74860.00"))
        self.assertEqual(self.U["non_operating"], D("-4292.98"))
        self.assertEqual(q(EXP["asc715"]["npbc"]), self.U["npbc"])

    def test_gains_and_aoci(self):
        self.assertEqual(self.U["actual_return"], D("213406.00"))
        self.assertEqual(self.U["asset_gain_loss"], D("-59970.95"))
        self.assertEqual(self.U["liability_gain_loss"], D("483124.99"))
        self.assertEqual(self.U["aoci_closing_loss"], D("176575.95"))
        self.assertEqual(q(EXP["asc715"]["aoci1"]), self.U["aoci_closing_loss"])

    def test_same_funded_status(self):
        self.assertEqual(self.U["funded_status_closing"], D("340152.41"))
        self.assertEqual(q(EXP["asc715"]["fs1"]), D("340152.41"))

    def test_bridge(self):
        b = aw.gaap_bridge(CTX)
        self.assertEqual(b["difference"], D("-38312.94"))
        self.assertEqual(b["tci_ias19"], b["tci_asc715"])
        self.assertEqual(b["tci_ias19"], D("364857.03"))
        self.assertEqual(b["no_refund_ias19_closing"], D("0"))
        self.assertEqual([s for _, s in b["steps"]][1:], [D("-39942.95"), D("-18000.00"), D("7360.00"), D("12270.01")])

    def test_worksheet_accepted(self):
        self.assertTrue(aw.check(aw.asc715_worksheet(CTX))["accepted"])


class AureliaTests(unittest.TestCase):
    def test_translation_sources(self):
        t = aw.aurelia_translation(CTX)
        self.assertEqual(t["ctr"], D("119356.00"))
        self.assertEqual(t["sources"], {"opening_net_assets_retranslated": D("120601.68"), "profit_or_loss_average_vs_closing": D("-16238.18"),
                                        "contributions_payment_date_vs_closing": D("14992.50"), "oci_items_at_closing": D("0.00")})
        self.assertEqual(t["rounding"], D("0"))
        self.assertTrue(t["check_closing"])
        self.assertEqual([q(x) for x in EXP["aurelia"]["sources"]], list(t["sources"].values()))
        self.assertEqual(orc.pence(EXP["aurelia"]["exact_total"]), F(119356))

    def test_group(self):
        s = aw.aurelia_summary(CTX)
        self.assertEqual(s["group"]["pl_charge"], D("1684700.87"))
        self.assertEqual(s["group"]["oci"], D("-570667.34"))
        self.assertEqual(s["group"]["contributions"], D("3224137.93"))
        self.assertEqual(s["group"]["closing"], D("802695.65"))
        self.assertEqual((s["presented_asset"], s["presented_liability"]), (D("2952695.65"), D("-2150000.00")))
        self.assertEqual(q(EXP["aurelia"]["group_pl"]), s["group"]["pl_charge"])

    def test_entities(self):
        s = aw.aurelia_summary(CTX)
        self.assertEqual(s["AUK"]["pl_charge"], D("795466.95"))
        self.assertEqual(s["ACE"]["pl_charge"], D("889233.92"))
        self.assertEqual(s["ACE"]["oci"], D("-1083607.12"))

    def test_group_accepted_and_gross(self):
        self.assertTrue(aw.check(aw.aurelia_group(CTX))["accepted"])
        self.assertEqual(aw.check(aw.aurelia_group(CTX, offset=True))["code"], "OFFSET_WITHOUT_RIGHT")

    def test_wrong_period(self):
        w = aw.ace_wrong_period(CTX)
        self.assertEqual(w.get("CLOSING_NET", "ACE"), D("3181034.48"))
        self.assertEqual(q(EXP["aurelia"]["dec_closing"]), D("3181034.48"))
        self.assertEqual(aw.check(w)["code"], "PERIOD_MISMATCH")


class NorthbridgeTests(unittest.TestCase):
    def test_db_refused(self):
        with self.assertRaises(aw.InapplicableDCPlanError) as cm:
            aw.northbridge_db(CTX)
        self.assertEqual(cm.exception.code, "INAPPLICABLE_DC_PLAN")

    def test_dc_expense(self):
        w = aw.northbridge_dc(CTX)
        self.assertEqual(w.get("DC_EXPENSE"), D("-1284000"))
        self.assertEqual(w.get("CLOSING_NET"), D("-107000"))
        self.assertEqual(q(EXP["northbridge"]["closing_accrual"]), D("107000"))
        self.assertTrue(aw.check(w)["accepted"])


class DisclosureTests(unittest.TestCase):
    def test_sensitivities_against_oracle(self):
        s = {x["key"]: x for x in aw.sensitivity(CTX)}
        sens = orc.sensitivities()
        for k in ("DISCOUNT_MINUS_50BP", "DISCOUNT_PLUS_50BP", "INFLATION_MINUS_50BP", "INFLATION_PLUS_50BP", "LONGEVITY_ONE_YEAR_SETBACK"):
            self.assertLessEqual(abs(s[k]["change"] - sens[k]), D("0.01"), k)
        self.assertEqual(s["DISCOUNT_MINUS_50BP"]["change"], D("424621.97"))
        self.assertEqual(s["DISCOUNT_PLUS_50BP"]["change"], D("-370533.34"))
        self.assertEqual(s["INFLATION_PLUS_50BP"]["change"], D("65767.12"))
        self.assertEqual(s["INFLATION_MINUS_50BP"]["change"], D("-96141.77"))
        self.assertEqual(s["LONGEVITY_ONE_YEAR_SETBACK"]["change"], D("101420.95"))

    def test_maturity_profile(self):
        m = aw.maturity_profile(CTX)
        self.assertEqual(m["pv_total"], D("4309847.59"))
        self.assertEqual(m["weighted_average_duration"], D("19.67"))
        self.assertEqual(m["effective_duration_50bp"], D("18.45"))
        self.assertEqual({b["bucket"]: b["undiscounted"] for b in m["buckets"]}, {k: q(v) for k, v in EXP["maturity"]["buckets"].items()})
        self.assertLess(abs(D(str(float(EXP["maturity"]["duration"]))) - D("19.6748")), D("0.0001"))


class GateTests(unittest.TestCase):
    def test_all_refusal_codes_known(self):
        for r in AC["rows"]:
            self.assertTrue(r["got"] is None or r["got"] in aw.REFUSAL_CODES)

    def test_missing_measurement_date(self):
        bad = replace(WS, lines=[(replace(l, measurement_date=None) if l.code == "NET_INTEREST" else l) for l in WS.lines])
        self.assertEqual(aw.check(bad)["code"], "MISSING_LABEL")

    def test_opening_measured_on_wrong_date(self):
        bad = replace(WS, lines=[(replace(l, measurement_date="2025-04-01") if l.code == "OPENING_NET" else l) for l in WS.lines])
        self.assertEqual(aw.check(bad)["code"], "PERIOD_MISMATCH")

    def test_comparative_on_other_basis(self):
        bad = replace(WS, comparatives=[dict(WS.comparatives[0], basis="ASC_715")])
        self.assertEqual(aw.check(bad)["code"], "MIXED_BASIS")

    def test_comparative_not_prior(self):
        bad = replace(WS, comparatives=[dict(WS.comparatives[0], period_end="2026-03-31")])
        self.assertEqual(aw.check(bad)["code"], "PERIOD_MISMATCH")

    def test_tp_basis_worksheet_refused(self):
        bad = replace(WS, basis="TECHNICAL_PROVISIONS")
        self.assertEqual(aw.check(bad)["code"], "MIXED_BASIS")

    def test_statement_mismatch(self):
        bad = replace(WS, lines=[(replace(l, statement="OCI") if l.code == "NET_INTEREST" else l) for l in WS.lines])
        self.assertEqual(aw.check(bad)["code"], "STATEMENT_MISMATCH")

    def test_reconciliation_break(self):
        bad = replace(WS, lines=[(replace(l, amount=l.amount + 1) if l.code == "EMPLOYER_CONTRIBUTIONS" else l) for l in WS.lines])
        self.assertEqual(aw.check(bad)["code"], "RECONCILIATION_BREAK")

    def test_dc_basis_on_db_plan(self):
        self.assertEqual(aw.check(replace(WS, basis="IAS_19_DC"))["code"], "MIXED_BASIS")


class BugTests(unittest.TestCase):
    def test_bug_a(self):
        b = aw.bug_a(CTX)
        self.assertEqual(b["tp_deficit"], D("-134238.86"))
        self.assertEqual(b["misstatement"], D("474391.27"))
        self.assertEqual(q(EXP["bug_a_misstatement"]), b["misstatement"])
        self.assertEqual(b["labelled"]["code"], "MIXED_BASIS")
        self.assertEqual(b["relabelled"]["code"], "RECONCILIATION_BREAK")

    def test_bug_b(self):
        b = aw.bug_b(CTX)
        self.assertEqual(b["buggy_pl_charge"], D("-364857.03"))
        self.assertEqual(b["swing"], D("473736.99"))
        self.assertEqual(q(EXP["bug_b_buggy_pl"]), b["buggy_pl_charge"])
        self.assertTrue(b["tci_unchanged"])
        self.assertTrue(b["naive"])
        self.assertEqual(b["result"]["code"], "REMEASUREMENT_IN_PROFIT_OR_LOSS")
        self.assertEqual(b["only_return"]["code"], "REMEASUREMENT_IN_PROFIT_OR_LOSS")
        self.assertEqual(b["actual_return_in_pl"], D("231406.00"))

    def test_bug_c(self):
        b = aw.bug_c(CTX)
        self.assertEqual(b["ctr"], D("119356.00"))
        self.assertEqual(b["ace_oci_buggy"], D("-964251.12"))
        self.assertTrue(b["naive"])
        self.assertEqual(b["result"]["code"], "MISSING_TRANSLATION_RESERVE")


class AcceptanceTests(unittest.TestCase):
    def test_all_as_expected(self):
        self.assertTrue(AC["passed"])
        self.assertEqual((AC["n"], AC["as_expected"], AC["accepted"], AC["refused"]), (22, 22, 8, 14))

    def test_naive_check_misses(self):
        self.assertEqual(AC["naive_accepts_bad"], 11)
        self.assertFalse(ROWS["P07"]["naive_passes"])
        self.assertFalse(ROWS["P08"]["naive_passes"])
        self.assertFalse(ROWS["P13"]["naive_passes"])

    def test_oracle_agrees_panel_by_panel(self):
        for pid, code in EXP["panels"].items():
            self.assertEqual(ROWS[pid]["got"], code, pid)

    def test_expected_codes(self):
        self.assertEqual({k: r["expect"] for k, r in ROWS.items() if r["expect"]}, {
            "P07": "MIXED_BASIS", "P08": "RECONCILIATION_BREAK", "P09": "REMEASUREMENT_IN_PROFIT_OR_LOSS", "P10": "MIXED_BASIS",
            "P11": "MISSING_TRANSLATION_RESERVE", "P12": "UNLABELLED_COMPARATIVE", "P13": "PERIOD_MISMATCH",
            "P14": "ASSET_CEILING_BREACH", "P15": "CEILING_INTEREST_DOUBLE_COUNT", "P16": "OFFSET_WITHOUT_RIGHT",
            "P17": "ESTIMATE_AS_MEASUREMENT", "P18": "INAPPLICABLE_DC_PLAN", "P20": "MISSING_LABEL", "P21": "CURRENCY_MISMATCH"})


class SummaryTests(unittest.TestCase):
    def test_summary_and_fingerprint(self):
        s = aw.summary(CTX)
        self.assertEqual(s["plan_a"]["pl_charge"], D("108879.96"))
        self.assertEqual(s["asc715"]["npbc"], D("70567.02"))
        self.assertEqual(len(aw.fingerprint(CTX)), 16)
        self.assertEqual(aw.fingerprint(CTX), aw.fingerprint(CTX))

    def test_main_runs(self):
        r = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch16_accounting_presentation/accounting_worksheet.py")],
                           capture_output=True, text=True, check=True)
        self.assertIn("22/22 as expected", r.stdout)



class RefusalCoverageTests(unittest.TestCase):
    def test_every_refusal_code_is_raised(self):
        got = {r["got"] for r in AC["rows"] if r["got"]}
        got.add(aw.check(aw.ceiling_interest(CTX, "GROSS_SURPLUS"))["code"])
        got.add(aw.check(replace(WS, lines=[(replace(l, statement="OCI") if l.code == "NET_INTEREST" else l) for l in WS.lines]))["code"])
        got.add(aw.check(replace(WS, basis="IAS_19_DC"))["code"])
        self.assertEqual(got, set(aw.REFUSAL_CODES))
        self.assertEqual(len(aw.REFUSAL_CODES), 15)

if __name__ == "__main__":
    unittest.main()
