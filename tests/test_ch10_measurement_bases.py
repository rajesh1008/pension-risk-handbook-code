"""Tests for the Chapter 10 basis-crosswalk lab (fixture CH10-1.0.0, consuming CH9-1.0.0)."""
import copy
import dataclasses
import decimal
import json
import random
import subprocess
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from ch09_curves import curve_grid as cg  # noqa: E402
from ch10_measurement_bases import basis_crosswalk as bx  # noqa: E402
from ch10_measurement_bases import oracle  # noqa: E402

CTX = bx.load()
VALS = bx.crosswalk(CTX)
BY = {v.basis: v for v in VALS}
EX = oracle.expected()
MLDB = bx.mercia_mldb(CTX)
MBY = {v.basis: v for v in MLDB["rows"]}
AC = bx.acceptance_challenge(CTX, VALS)
TOL = D("1e-30")
ORDER = CTX.fx["order"]


def meta(v):
    return {"basis": v.basis, "purpose_label": v.purpose_label, "valuation_date": v.valuation_date, "data_digest": v.data_digest, "plan": v.plan}


def dmeta(x):
    return None if x is None else dataclasses.asdict(x)


class Base(unittest.TestCase):
    def setUp(self):
        decimal.setcontext(decimal.Context(prec=50))


class OracleAgreement(Base):
    def test_liabilities(self):
        for b in ORDER:
            self.assertLess(abs(BY[b].liability - EX["rows"][b]["liability"]), TOL, b)

    def test_pv_benefits_and_expenses(self):
        for b in ORDER:
            self.assertLess(abs(BY[b].pv_benefits - EX["rows"][b]["pv_benefits"]), TOL, b)
            self.assertLess(abs(BY[b].expenses - EX["rows"][b]["expenses"]), TOL, b)

    def test_funding_ratios(self):
        for b in ORDER:
            self.assertLess(abs(BY[b].funding_ratio - EX["rows"][b]["funding_ratio"]), D("1e-28"), b)

    def test_surplus(self):
        for b in ORDER:
            self.assertLess(abs(BY[b].surplus - EX["rows"][b]["surplus"]), TOL, b)

    def test_pv01_ie01(self):
        for b in ORDER:
            self.assertLess(abs(BY[b].pv01 - EX["rows"][b]["pv01"]), D("1e-25"), b)
            self.assertLess(abs(BY[b].ie01 - EX["rows"][b]["ie01"]), D("1e-25"), b)

    def test_duration(self):
        for b in ORDER:
            self.assertLess(abs(BY[b].duration - EX["rows"][b]["duration"]), D("1e-25"), b)

    def test_sedr(self):
        for b in ORDER:
            self.assertLess(abs(BY[b].sedr - EX["rows"][b]["sedr"]), D("1e-40"), b)

    def test_mldb_rows(self):
        for b in ORDER:
            self.assertLess(abs(MBY[b].liability - EX["mldb"][b]["liability"]), TOL, b)
            self.assertLess(abs(MBY[b].pv01 - EX["mldb"][b]["pv01"]), D("1e-25"), b)

    def test_all_twenty_bridges(self):
        for (a, b), e in EX["bridges"].items():
            br = bx.bridge(CTX, "PLAN_A", a, b)
            for s in br["steps"]:
                self.assertLess(abs(s["delta"] - e["steps"][s["component"]]), TOL, (a, b, s["component"]))

    def test_reverse_order_bridge(self):
        br = bx.bridge(CTX, "PLAN_A", "ACCOUNTING_IAS19", "BUYOUT_SYN", order=tuple(reversed(CTX.fx["bridge_order"])))
        for s in br["steps"]:
            self.assertLess(abs(s["delta"] - EX["reverse_bridge"]["steps"][s["component"]]), TOL)


class Crosswalk(Base):
    def test_headline_figures(self):
        exp = {"ACCOUNTING_IAS19": "4309847.59", "TECHNICAL_PROVISIONS": "4784238.86", "LOW_DEPENDENCY": "5025436.00",
               "PPF_S179_SYN": "5052660.94", "BUYOUT_SYN": "6105112.00"}
        for b, x in exp.items():
            self.assertEqual(BY[b].liability.quantize(D("0.01")), D(x), b)

    def test_ratios_two_dp(self):
        exp = {"ACCOUNTING_IAS19": "107.89", "TECHNICAL_PROVISIONS": "97.19", "LOW_DEPENDENCY": "92.53", "PPF_S179_SYN": "92.03", "BUYOUT_SYN": "76.17"}
        for b, x in exp.items():
            self.assertEqual(BY[b].funding_ratio.quantize(D("0.01")), D(x), b)

    def test_order_of_bases_by_liability(self):
        ls = [BY[b].liability for b in ORDER]
        self.assertEqual(ls, sorted(ls))

    def test_same_assets_every_basis(self):
        self.assertEqual({v.assets for v in VALS}, {D("4650000")})

    def test_surplus_sign_flip(self):
        self.assertGreater(BY["ACCOUNTING_IAS19"].surplus, 0)
        for b in ORDER[1:]:
            self.assertLess(BY[b].surplus, 0, b)

    def test_one_date_one_data_digest(self):
        self.assertEqual({v.valuation_date for v in VALS}, {"2026-03-31"})
        self.assertEqual(len({v.data_digest for v in VALS}), 1)

    def test_every_row_synthetic_and_labelled(self):
        for v in VALS:
            self.assertTrue(v.synthetic)
            self.assertTrue(v.purpose_label)
        for b in ORDER:
            self.assertTrue(CTX.fx["bases"][b]["label"])
        self.assertIn("SYNTHETIC", CTX.fx["synthetic_label"])

    def test_accounting_reproduces_ch9_headline(self):
        ref = CTX.fx["consumes"]["reference"]
        self.assertLess(abs(BY["ACCOUNTING_IAS19"].liability - D(ref["plan_a_pv_aa"])), D("1e-40"))
        self.assertLess(abs(BY["ACCOUNTING_IAS19"].pv01 - D(ref["plan_a_pv01_aa"])), D("1e-30"))

    def test_curve_step_lands_on_ch9_gilts_plus_50(self):
        br = bx.bridge(CTX, "PLAN_A", "ACCOUNTING_IAS19", "LOW_DEPENDENCY")
        self.assertLess(abs(br["steps"][0]["value_after"] - D(CTX.fx["consumes"]["reference"]["plan_a_pv_gilts_plus_50"])), D("1e-40"))

    def test_expenses_only_where_declared(self):
        self.assertEqual(BY["ACCOUNTING_IAS19"].expenses, 0)
        self.assertEqual(BY["TECHNICAL_PROVISIONS"].expenses, 0)
        self.assertEqual(BY["BUYOUT_SYN"].expenses, BY["BUYOUT_SYN"].pv_benefits * D("0.025"))

    def test_ppf_expense_scale(self):
        v = BY["PPF_S179_SYN"]
        wind = D("200000") + (v.pv_benefits - D("4000000")) * D("0.015")
        inst = 15 * D(750) + 5 * D(550) + 3 * D(500)
        self.assertLess(abs(v.expenses - wind - inst), TOL)

    def test_ppf_wind_up_bands_and_cap(self):
        self.assertEqual(bx.ppf_expenses(CTX, D("1000000"), []), D("50000"))
        self.assertEqual(bx.ppf_expenses(CTX, D("20000000"), []), D("440000"))
        self.assertEqual(bx.ppf_expenses(CTX, D("500000000"), []), D("3000000"))
        self.assertEqual(oracle.wind_up(D("20000000")), D("440000"))

    def test_sedr_ordering(self):
        s = [BY[b].sedr for b in ORDER if b != "PPF_S179_SYN"]
        self.assertEqual(s, sorted(s, reverse=True))


class PurposeCards(Base):
    def test_every_basis_has_card(self):
        for b in ORDER:
            c = CTX.fx["purpose_cards"][b]
            for k in ("purpose_label", "question", "owner", "assumption_setter", "method", "frame", "audience", "not_for"):
                self.assertTrue(c[k], (b, k))

    def test_purpose_labels_distinct(self):
        labs = [CTX.fx["purpose_cards"][b]["purpose_label"] for b in ORDER]
        self.assertEqual(len(set(labs)), 5)

    def test_frames_cite_statute(self):
        self.assertIn("s.222", CTX.fx["purpose_cards"]["TECHNICAL_PROVISIONS"]["frame"])
        self.assertIn("s.179", CTX.fx["purpose_cards"]["PPF_S179_SYN"]["frame"])
        self.assertIn("IAS 19", CTX.fx["purpose_cards"]["ACCOUNTING_IAS19"]["frame"])

    def test_synthetic_bases_say_so(self):
        for b in ("PPF_S179_SYN", "BUYOUT_SYN"):
            self.assertIn("SYNTHETIC", CTX.fx["bases"][b]["label"])

    def test_a12_template_label(self):
        self.assertIn("would not apply", CTX.fx["ppf_a12_scale"]["label"])


class Bridges(Base):
    def test_zero_residual_everywhere(self):
        for a in ORDER:
            for b in ORDER:
                if a != b:
                    self.assertEqual(bx.bridge(CTX, "PLAN_A", a, b)["residual"], 0, (a, b))

    def test_steps_are_basis_change(self):
        br = bx.bridge(CTX, "PLAN_A", "ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS")
        self.assertEqual({s["category"] for s in br["steps"]}, {"BASIS_CHANGE"})
        self.assertEqual(br["experience"], 0)
        self.assertEqual(br["investment"], 0)

    def test_acc_to_tp_components(self):
        br = bx.bridge(CTX, "PLAN_A", "ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS")
        d_ = {s["component"]: s["delta"].quantize(D("0.01")) for s in br["steps"]}
        self.assertEqual(d_, {"curve": D("358289.88"), "mortality": D("116101.39"), "benefits": D("0.00"), "expenses": D("0.00")})

    def test_acc_to_buyout_components(self):
        br = bx.bridge(CTX, "PLAN_A", "ACCOUNTING_IAS19", "BUYOUT_SYN")
        d_ = {s["component"]: s["delta"].quantize(D("0.01")) for s in br["steps"]}
        self.assertEqual(d_, {"curve": D("1335156.33"), "mortality": D("311202.90"), "benefits": D("0.00"), "expenses": D("148905.17")})

    def test_ppf_benefit_step_negative(self):
        br = bx.bridge(CTX, "PLAN_A", "ACCOUNTING_IAS19", "PPF_S179_SYN")
        d_ = {s["component"]: s["delta"] for s in br["steps"]}
        self.assertLess(d_["benefits"], 0)
        self.assertGreater(d_["expenses"], 0)

    def test_tp_to_ldf_curve_only(self):
        br = bx.bridge(CTX, "PLAN_A", "TECHNICAL_PROVISIONS", "LOW_DEPENDENCY")
        self.assertEqual(br["steps"][1]["delta"], 0)
        self.assertEqual(br["steps"][0]["delta"].quantize(D("0.01")), D("241197.13"))

    def test_antisymmetry_of_gap(self):
        f = bx.bridge(CTX, "PLAN_A", "ACCOUNTING_IAS19", "BUYOUT_SYN")
        r = bx.bridge(CTX, "PLAN_A", "BUYOUT_SYN", "ACCOUNTING_IAS19")
        self.assertEqual(f["gap"], -r["gap"])

    def test_order_dependence_visible_but_total_fixed(self):
        od = bx.order_dependence(CTX)
        self.assertNotEqual(od["forward"]["curve"], od["reversed"]["curve"])
        self.assertLess(abs(sum(od["forward"].values()) - sum(od["reversed"].values())), TOL)
        self.assertEqual(od["residual_forward"], 0)

    def test_bad_order_refused(self):
        with self.assertRaises(bx.MeasurementError):
            bx.bridge(CTX, "PLAN_A", "ACCOUNTING_IAS19", "BUYOUT_SYN", order=("curve", "curve", "benefits", "expenses"))

    def test_mldb_bridge_residual(self):
        self.assertEqual(MLDB["bridge"]["residual"], 0)

    def test_matrix(self):
        m = bx.bridge_matrix(CTX)
        self.assertEqual([b["to"] for b in m], ORDER[1:])


class AcceptanceChallenge(Base):
    def test_all_unlabelled_pairs_blocked(self):
        self.assertEqual(AC["pairs"], 20)
        self.assertEqual(AC["blocked_without_declaration"], 20)

    def test_all_declared_pairs_allowed(self):
        self.assertEqual(AC["allowed_with_declaration"], 20)

    def test_compare_raises(self):
        with self.assertRaises(bx.UnlabelledBasisComparisonError):
            bx.compare(BY["ACCOUNTING_IAS19"], BY["TECHNICAL_PROVISIONS"])

    def test_blocked_record_shape(self):
        r = bx.compare_or_block(BY["BUYOUT_SYN"], BY["ACCOUNTING_IAS19"])
        self.assertEqual(r["status"], "BLOCKED")
        self.assertEqual(r["error"], "UnlabelledBasisComparisonError")
        self.assertNotIn("liability_change", r)

    def test_probes(self):
        p = AC["probes"]
        self.assertEqual(p["wrong_declaration"]["error"], "DeclarationMismatchError")
        self.assertEqual(p["missing_purpose_label"]["error"], "UnlabelledBasisComparisonError")
        self.assertEqual(p["different_date"]["error"], "ValuationDateMismatchError")
        self.assertEqual(p["different_data"]["error"], "CashFlowReconciliationError")

    def test_declared_comparison_labelled(self):
        h = AC["headline"]
        self.assertTrue(h["label"].startswith("BASIS CHANGE, not a gain or loss"))
        self.assertEqual(h["category"], "BASIS_CHANGE")
        self.assertEqual(h["experience"], 0)
        self.assertEqual(h["surplus_change"].quantize(D("0.01")), D("-474391.27"))
        self.assertEqual(h["bridge"]["residual"], 0)

    def test_same_basis_needs_no_declaration(self):
        r = bx.compare(BY["ACCOUNTING_IAS19"], BY["ACCOUNTING_IAS19"])
        self.assertEqual(r["category"], "NONE")
        self.assertEqual(r["liability_change"], 0)

    def test_empty_declarer_refused(self):
        a, b = BY["ACCOUNTING_IAS19"], BY["BUYOUT_SYN"]
        d_ = bx.BasisChangeDeclaration(a.basis, b.basis, a.purpose_label, b.purpose_label, " ", "reason")
        with self.assertRaises(bx.UnlabelledBasisComparisonError):
            bx.compare(a, b, d_)

    def test_swapped_purposes_refused(self):
        a, b = BY["ACCOUNTING_IAS19"], BY["TECHNICAL_PROVISIONS"]
        d_ = bx.BasisChangeDeclaration(a.basis, b.basis, b.purpose_label, a.purpose_label, "Scheme Actuary", "r")
        with self.assertRaises(bx.DeclarationMismatchError):
            bx.compare(a, b, d_)

    def test_cross_plan_refused(self):
        a, m = BY["ACCOUNTING_IAS19"], MBY["ACCOUNTING_IAS19"]
        with self.assertRaises(bx.CashFlowReconciliationError):
            bx.compare(a, m)

    def test_lab_agrees_with_oracle_policy(self):
        rng = random.Random(1010)
        cases = 0
        for x in ORDER:
            for y in ORDER:
                a, b = BY[x], copy.copy(BY[y])
                for variant in range(4):
                    bb = copy.copy(b)
                    if variant == 1:
                        bb.valuation_date = "2026-06-30"
                    if variant == 2:
                        bb.data_digest = "f" * 16
                    if variant == 3:
                        bb.purpose_label = None
                    for decl in (None, bx.declaration_for(a, bb) if bb.purpose_label else None,
                                 bx.BasisChangeDeclaration(a.basis, ORDER[rng.randrange(5)], a.purpose_label, "X", "Scheme Actuary", "r")):
                        lab = bx.compare_or_block(a, bb, decl)
                        ok, why = oracle.comparison_allowed(meta(a), meta(bb), dmeta(decl))
                        self.assertEqual(lab["status"] == "COMPARED", ok, (x, y, variant, decl))
                        if not ok:
                            self.assertEqual(lab["error"], why, (x, y, variant))
                        cases += 1
        self.assertEqual(cases, 300)


class PlantedBugs(Base):
    def test_bug_a_mixed_ratio(self):
        a = bx.bug_mixed_basis_ratio(CTX, VALS)
        self.assertLess(abs(a["displayed_ratio"] - EX["bugs"]["a_displayed"]), D("1e-28"))
        self.assertEqual(a["error_points"].quantize(D("0.01")), D("10.70"))
        self.assertEqual(a["true_basis_of_figure"], "ACCOUNTING_IAS19")

    def test_bug_a_netting(self):
        a = bx.bug_mixed_basis_ratio(CTX, VALS)
        self.assertLess(abs(a["netted_position"] - EX["bugs"]["a_netted"]), TOL)
        self.assertEqual(a["netted_position"].quantize(D("0.01")), D("205913.55"))

    def test_bug_b_misattribution(self):
        b = bx.bug_basis_change_as_experience(CTX, VALS)
        self.assertLess(abs(b["misattributed"] - EX["bugs"]["b_misattributed"]), TOL)
        self.assertEqual(b["correct"]["experience_loss"], 0)
        self.assertEqual(b["buggy"]["basis_change"], 0)
        self.assertEqual(b["misattributed"], b["bridge"]["gap"] * -1)

    def test_bug_c_scalar(self):
        c = bx.bug_flat_scalar(CTX)
        self.assertLess(abs(c["k"] - EX["bugs"]["c"]["k"]), D("1e-40"))
        self.assertLess(abs(c["cases"]["MLDB"]["error"] - EX["bugs"]["c"]["mldb_error"]), TOL)
        self.assertEqual(c["k"].quantize(D("0.000001")), D("1.416549"))

    def test_bug_c_sign_depends_on_mix(self):
        c = bx.bug_flat_scalar(CTX)["cases"]
        self.assertGreater(c["PLAN_A_PENSIONERS"]["error"], 0)
        self.assertLess(c["PLAN_A_ACTIVES"]["error"], 0)
        self.assertGreater(c["MLDB"]["error_pct"], 9)

    def test_bug_c_subsets_sum(self):
        c = bx.bug_flat_scalar(CTX)
        s = sum(c["cases"][k]["buyout"] for k in ("PLAN_A_PENSIONERS", "PLAN_A_ACTIVES", "PLAN_A_DEFERREDS"))
        self.assertLess(abs(s - c["plan_a_buyout"]), D("1e-35"))


class Institutions(Base):
    def test_mldb_has_no_actives(self):
        ms = bx.plan_members(CTX, "MLDB")
        self.assertFalse(any(m["status"] == "ACTIVE" for m in ms))

    def test_mldb_accounting_matches_ch9(self):
        self.assertEqual(MBY["ACCOUNTING_IAS19"].liability.quantize(D("0.01")), D("846647.12"))

    def test_mldb_buyout(self):
        self.assertEqual(MBY["BUYOUT_SYN"].liability.quantize(D("0.01")), D("1091950.07"))
        self.assertEqual(MBY["BUYOUT_SYN"].funding_ratio.quantize(D("0.01")), D("75.10"))

    def test_mldb_shorter_duration(self):
        for b in ORDER:
            self.assertLess(MBY[b].duration, BY[b].duration, b)

    def test_aurelia_auk_bases(self):
        self.assertEqual(bx.aurelia(CTX, "AUK", "ACCOUNTING_IAS19")["pv_per_1000"].quantize(D("0.01")), D("2881.22"))
        self.assertEqual(bx.aurelia(CTX, "AUK", "BUYOUT_SYN")["pv_per_1000"].quantize(D("0.01")), D("5182.04"))

    def test_aurelia_ace_uk_basis_refused(self):
        for b in ("TECHNICAL_PROVISIONS", "LOW_DEPENDENCY", "PPF_S179_SYN", "BUYOUT_SYN"):
            with self.assertRaises(bx.InapplicableBasisError):
                bx.aurelia(CTX, "ACE", b)

    def test_aurelia_group_refused(self):
        with self.assertRaises(bx.CurrencyMismatchError):
            bx.aurelia_group(CTX)

    def test_northbridge_refused(self):
        for b in ORDER:
            with self.assertRaises(bx.InapplicableBasisError):
                bx.northbridge(CTX, b)


class RiskMeasures(Base):
    def test_ppf_ie01_damped_by_caps(self):
        self.assertLess(BY["PPF_S179_SYN"].ie01, BY["ACCOUNTING_IAS19"].ie01 / 3)

    def test_buyout_highest_pv01(self):
        self.assertEqual(max(VALS, key=lambda v: v.pv01).basis, "BUYOUT_SYN")

    def test_duration_definition(self):
        for v in VALS:
            self.assertLess(abs(v.duration - v.pv01 / (v.liability * bx.BP)), D("1e-40"))

    def test_pv01_positive(self):
        for v in VALS:
            self.assertGreater(v.pv01, 0)
            self.assertGreater(v.ie01, 0)


class DeterminismAndFixture(Base):
    def test_fixture_identity(self):
        self.assertEqual(CTX.fx["fixture_id"], "CH10-1.0.0")
        self.assertEqual(CTX.fx["consumes"]["fixture"], "CH9-1.0.0")
        self.assertEqual(CTX.fx["valuation_date"], "2026-03-31")

    def test_shuffled_members_same_result(self):
        for seed in (1010, 2026, 31):
            ms = bx.plan_members(CTX, "PLAN_A")
            random.Random(seed).shuffle(ms)
            v = bx.value(CTX, "PLAN_A", "PPF_S179_SYN", risk=False, members=ms)
            self.assertEqual(v.liability, BY["PPF_S179_SYN"].liability)
            self.assertEqual(v.data_digest, BY["PPF_S179_SYN"].data_digest)

    def test_repeat_run_identical(self):
        again = bx.crosswalk(CTX, risk=False)
        self.assertEqual([v.liability for v in again], [v.liability for v in VALS])

    def test_floats_refused(self):
        with self.assertRaises(TypeError):
            cg.dec(1.5)

    def test_digest_sensitive_to_data(self):
        ms = bx.plan_members(CTX, "PLAN_A")
        ms[0]["segments"]["S1"] = "1"
        self.assertNotEqual(bx.data_digest(ms), BY["ACCOUNTING_IAS19"].data_digest)

    def test_sb2_weights_present_and_lower_mortality(self):
        ms = bx.plan_members(CTX, "PLAN_A")
        m = ms[0]
        y = sorted(m["weights"]["DASHBOARD"], key=int)[-20]
        self.assertGreater(D(m["weights"]["SB2"][y]), D(m["weights"]["SB1"][y]))
        self.assertGreater(D(m["weights"]["SB1"][y]), D(m["weights"]["DASHBOARD"][y]))

    def test_unknown_basis_and_plan(self):
        with self.assertRaises(bx.MeasurementError):
            bx.spec_of(CTX, "SOLVENCY_II")
        with self.assertRaises(bx.MeasurementError):
            bx.plan_members(CTX, "PLAN_Z")

    def test_cli_runs(self):
        out = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch10_measurement_bases/basis_crosswalk.py")],
                             capture_output=True, text=True, check=True).stdout
        self.assertIn("20/20 unlabelled comparisons blocked", out)
        self.assertIn("4,309,847.59", out)

    def test_fixture_json_round_trip(self):
        txt = (ROOT / "code/ch10_measurement_bases/fixture_ch10.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(txt)["order"], ORDER)


class Extensions(Base):
    def test_credit_spread_moves_only_accounting(self):
        r = bx.credit_spread_widening(CTX, 50)
        self.assertLess(abs(r["ACCOUNTING_IAS19"]["change"] - oracle.spread_move(50)), D("1e-30"))
        self.assertEqual(r["ACCOUNTING_IAS19"]["change"].quantize(D("0.01")), D("-370533.34"))
        for b in ORDER[1:]:
            self.assertEqual(r[b]["change"], 0, b)

    def test_spread_tightening_flips_accounting_surplus(self):
        r = bx.credit_spread_widening(CTX, -50)
        self.assertEqual(r["ACCOUNTING_IAS19"]["change"].quantize(D("0.01")), D("424621.97"))
        self.assertLess(D("4650000") - r["ACCOUNTING_IAS19"]["after"], 0)

    def test_tp_margin_sensitivity(self):
        rows = bx.tp_margin_sensitivity(CTX)
        got = [r["liability"].quantize(D("0.01")) for r in rows]
        self.assertEqual(got, [D("4926881.76"), D("4784238.86"), D("4559565.73")])
        self.assertLess(rows[0]["surplus"], 0)
        self.assertGreater(rows[2]["surplus"], 0)

    def test_data_mismatch_blocked(self):
        r = bx.data_mismatch_example(CTX)
        self.assertEqual(r["record"]["status"], "BLOCKED")
        self.assertEqual(r["record"]["error"], "CashFlowReconciliationError")
        self.assertLess(abs(r["data_effect"] - oracle.member_value("M-1033")), D("1e-30"))
        self.assertLess(abs(r["hidden_in_naive_gap"] - r["true_basis_gap"] - r["data_effect"]), D("1e-35"))
        self.assertEqual(r["true_basis_gap"].quantize(D("0.01")), D("474391.27"))

    def test_averaged_bridge_matches_oracle(self):
        for to in ("BUYOUT_SYN", "PPF_S179_SYN"):
            r = bx.averaged_bridge(CTX, to_basis=to)
            ex = oracle.averaged("ACCOUNTING_IAS19", to)
            for c in bx.COMPONENTS:
                self.assertLess(abs(r["average"][c] - ex[c]), D("1e-30"), (to, c))
            self.assertLess(abs(r["residual"]), D("1e-40"))
            self.assertEqual(r["valuations"], 16)

    def test_averaged_bridge_within_range(self):
        r = bx.averaged_bridge(CTX)
        for c in bx.COMPONENTS:
            self.assertLessEqual(r["min"][c], r["average"][c])
            self.assertLessEqual(r["average"][c], r["max"][c])
        self.assertEqual(r["average"]["curve"].quantize(D("0.01")), D("1408395.05"))


if __name__ == "__main__":
    unittest.main()
