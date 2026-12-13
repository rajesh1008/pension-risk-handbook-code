"""Tests for the Chapter 9 curve-grid lab (fixture CH9-1.0.0)."""
import copy
import decimal
import random
import subprocess
import sys
import unittest
from decimal import Decimal as D
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from ch09_curves import curve_grid as cg  # noqa: E402
from ch09_curves import oracle  # noqa: E402

FX = cg.load_fixture()
EX = oracle.expected()
H = cg.headline(FX)
AC = cg.acceptance_challenge(FX)
TOL = D("1e-30")


def rel(a, b):
    return abs(a - b) / abs(b)


class Base(unittest.TestCase):
    def setUp(self):
        decimal.setcontext(decimal.Context(prec=50))


class OracleAgreement(Base):
    def test_pv(self):
        self.assertLess(abs(H["pv"] - EX["pv"]), TOL)

    def test_cash_flows_each_year(self):
        cf = cg.cash_flows(FX)["total"]
        self.assertEqual(set(cf), set(EX["flows"]))
        for y, a in cf.items():
            self.assertLess(abs(a - EX["flows"][y]), D("1e-35"), y)

    def test_sedr(self):
        self.assertLess(abs(H["sedr"] - EX["sedr"]), D("1e-40"))

    def test_pv01_and_convexity(self):
        self.assertLess(abs(H["pv01"] - EX["pv01"]), D("1e-28"))
        self.assertLess(abs(H["convexity_1bp"] - EX["convexity"]), D("1e-20"))

    def test_key_rate_pv01(self):
        for n, v in H["kr_pv01"].items():
            self.assertLess(abs(v - EX["kr_pv01"][n]), D("1e-28"), n)

    def test_ie01_and_buckets(self):
        self.assertLess(abs(H["ie01"] - EX["ie01"]), D("1e-28"))
        for n, v in H["kr_ie01"].items():
            self.assertLess(abs(v - EX["kr_ie01"][n]), D("1e-28"), n)

    def test_regional_shift_deltas(self):
        for k, v in EX["scenarios"].items():
            self.assertLess(abs(AC["rows"][k]["change"] - v), D("1e-28"), k)

    def test_parallel_table(self):
        for r in cg.parallel_table(FX):
            self.assertLess(abs(r["change"] - EX["parallel"][r["bp"]]), D("1e-28"), r["bp"])

    def test_mldb_against_oracle(self):
        e = oracle.expected(members=FX["mldb"])
        m = cg.mercia_mldb(FX)
        self.assertLess(abs(m["pv"] - e["pv"]), TOL)
        self.assertLess(abs(m["pv01"] - e["pv01"]), D("1e-28"))


class CurveConstruction(Base):
    def setUp(self):
        super().setUp()
        self.g = cg.nominal_basis(FX, "GILT")

    def test_nodes_exact(self):
        for t, z in FX["curves"]["GBP_GILT_NOMINAL"]["spot"].items():
            self.assertEqual(self.g.spot(int(t)), cg.dec(z))

    def test_linear_interpolation(self):
        self.assertEqual(self.g.spot(12), D("0.0435") + D(2) / D(5) * (D("0.0475") - D("0.0435")))
        self.assertEqual(self.g.spot(D("7.5")), (D("0.0405") * 5 + D("0.0435")) / 6)

    def test_flat_extrapolation(self):
        self.assertEqual(self.g.spot(D("0.25")), D("0.038"))
        self.assertEqual(self.g.spot(83), D("0.0455"))
        self.assertEqual(self.g.forward(70), D("0.0455").quantize(D("1e-40")) + (self.g.forward(70) - D("0.0455").quantize(D("1e-40"))))
        self.assertLess(abs(self.g.forward(70) - D("0.0455")), D("1e-40"))

    def test_discount_factors(self):
        self.assertEqual(self.g.df(0), 1)
        self.assertLess(abs(self.g.df(10) - 1 / D("1.0435") ** 10), D("1e-45"))
        self.assertLess(abs(self.g.df(D(10)) - self.g.df(10)), D("1e-45"))
        self.assertEqual(f"{self.g.df(10):.6f}", "0.653244")

    def test_forward_identity(self):
        for k in range(1, 84):
            self.assertLess(abs(self.g.df(k - 1) / (1 + self.g.forward(k)) - self.g.df(k)), D("1e-45"))

    def test_fractional_df_consistent(self):
        a = self.g.df(D("9.999999999"))
        self.assertLess(abs(a - self.g.df(10)), D("1e-8"))

    def test_floats_refused(self):
        with self.assertRaises(TypeError):
            cg.dec(0.05)

    def test_spread_guards(self):
        cs = cg.curves(FX)
        with self.assertRaises(cg.CurrencyMismatchError):
            cs["GBP_GILT_NOMINAL"].plus(cs["EUR_AA"])
        short = cg.Curve("X", {1: D("0.01"), 2: D("0.01")}, "GBP")
        with self.assertRaises(cg.CurveError):
            cs["GBP_GILT_NOMINAL"].plus(short)

    def test_aa_is_gilt_plus_spread(self):
        aa = cg.nominal_basis(FX, "ACCOUNTING_AA")
        sp = cg.curves(FX)["GBP_AA_SPREAD"]
        for t in (1, 4, 12, 33, 50, 70):
            self.assertLess(abs(aa.spot(t) - self.g.spot(t) - sp.spot(t)), D("1e-45"))

    def test_grid_shape(self):
        rows = cg.grid(FX)
        self.assertEqual([r["t"] for r in rows], list(cg.GRID_TENORS))
        self.assertTrue(all(rows[i]["aa_df"] > rows[i + 1]["aa_df"] for i in range(len(rows) - 1)))
        self.assertTrue(all(r["aa_spot"] > r["gilt_spot"] for r in rows))


class FisherAndInflation(Base):
    def test_exact_fisher_identity(self):
        nom, real = oracle.exact_fisher()
        self.assertEqual(nom, real)
        fi = cg.fisher_identity(FX)
        self.assertLess(fi["max_df_gap"], D("1e-40"))
        self.assertLess(abs(fi["pv_nominal_projected"] - fi["pv_real_unprojected"]), D("1e-40"))

    def test_additive_approximation_refused(self):
        fi = cg.fisher_identity(FX)
        self.assertLess(fi["additive_error_pct"], D("-1"))

    def test_wedge_pre_and_post_2030(self):
        inf = cg.cpi(FX)
        self.assertEqual(inf.wedge_for(4), D("0.01"))
        self.assertEqual(inf.wedge_for(5), D("0.001"))
        r = cg.rpi(FX)
        for k in (1, 4, 5, 30):
            self.assertLess(abs((1 + inf.forward(k)) * (1 + inf.wedge_for(k)) - (1 + r.forward(k))), D("1e-45"))

    def test_lpi_effective(self):
        self.assertEqual(cg.effective(D("0.03"), D("0.025"), D(0)), D("0.025"))
        self.assertEqual(cg.effective(D("-0.01"), D("0.05"), D(0)), D(0))
        self.assertEqual(cg.effective(D("0.02"), None, None), D("0.02"))
        self.assertEqual(cg.effective(D("0.07"), D("0"), D("0")), D(0))

    def test_flat_curve_reproduces_ch08(self):
        rec = cg.flat_reconciliation(FX)
        self.assertEqual(cg.money(rec["DASHBOARD"]["pv"]), "5,185,701.13")
        self.assertEqual(cg.money(rec["SB1"]["pv"]), "5,321,867.61")
        self.assertEqual(cg.money(rec["MLDB"]["pv"]), "946,729.25")

    def test_flat_reconciliation_exact_rational(self):
        x = oracle.exact_flat_reconciliation()
        self.assertLess(abs(cg.dec(x) - cg.dec(FX["consumes"]["reference"]["plan_a_pv_flat_5pc"])), D("1e-40"))

    def test_reconciliation_guard_fires(self):
        bad = copy.deepcopy(FX)
        bad["consumes"]["reference"]["plan_a_pv_flat_5pc"] = "5185701.14"
        with self.assertRaises(cg.ReconciliationError):
            cg.flat_reconciliation(bad)

    def test_floor_binds_in_deflation(self):
        inf = cg.cpi(FX, cg.parallel(D("-0.05")))
        self.assertTrue(any(inf.forward(k) < 0 for k in range(1, 10)))
        cf = cg.cash_flows(FX, inf)
        p = cg.pv(cf, cg.nominal_basis(FX))
        nof = cg.pv(cg.cash_flows(FX, cg.NoInflation()), cg.nominal_basis(FX))
        self.assertGreaterEqual(p, nof)


class Valuation(Base):
    def test_sedr_reproduces_pv(self):
        self.assertLess(abs(cg.flat_pv(cg.cash_flows(FX)["total"], H["sedr"]) - H["pv"]), D("1e-35"))
        self.assertEqual(f"{H['sedr'] * 100:.4f}", "5.9493")

    def test_sedr_is_cash_flow_specific(self):
        s = H["sedr_by_cohort"]
        self.assertGreater(s["ACTIVE"], s["DEFERRED"])
        self.assertGreater(s["DEFERRED"], s["RETIRED"])

    def test_cohort_and_class_sums(self):
        self.assertLess(abs(sum(H["pv_by_cohort"].values()) - H["pv"]), D("1e-35"))
        self.assertLess(abs(sum(H["pv_by_class"].values()) - H["pv"]), D("1e-35"))

    def test_bases_ordering(self):
        b = {r["basis"]: r["pv"] for r in cg.bases_table(FX)}
        self.assertGreater(b["GILT"], b["GILTS_PLUS_50"])
        self.assertGreater(b["GILTS_PLUS_50"], b["ACCOUNTING_AA"])
        self.assertEqual(cg.money(b["ACCOUNTING_AA"]), "4,309,847.59")

    def test_monthly_timing_lowers_pv(self):
        t = cg.timing_refinement(FX)
        self.assertLess(t["monthly"], t["annuity_due"])
        self.assertEqual(f"{t['pct']:.2f}", "-2.62")

    def test_modified_duration_relation(self):
        self.assertLess(abs(H["effective_duration"] - H["macaulay"] / (1 + H["sedr"])), D("0.1"))

    def test_currency_guard_on_pv(self):
        with self.assertRaises(cg.CurrencyMismatchError):
            cg.pv({"total": {1: D(1)}, "currency": "EUR"}, cg.nominal_basis(FX))


class KeyRates(Base):
    def test_key_rates_sum_to_parallel(self):
        self.assertLess(rel(H["kr_sum"], H["pv01"]), D("1e-5"))

    def test_all_key_rate_pv01_positive(self):
        self.assertTrue(all(v > 0 for v in H["kr_pv01"].values()))

    def test_long_end_dominates(self):
        self.assertGreater(H["kr_shares"]["long_pct"], 75)
        self.assertLess(H["kr_shares"]["short_pct"], 12)

    def test_ie_buckets_reconcile_within_cap_kinks(self):
        self.assertLess(rel(H["ie_sum"], H["ie01"]), D("0.001"))

    def test_fixed_segment_has_no_ie01(self):
        isc = cg.inflation_scenarios(FX)
        self.assertEqual(isc["ie01_by_class"]["FIXED"], 0)
        self.assertGreater(isc["ie01_by_class"]["LPI5"], isc["ie01_by_class"]["LPI25"])

    def test_negative_inflation_buckets_exist(self):
        self.assertTrue(any(v < 0 for v in H["kr_ie01"].values()))
        self.assertGreater(H["kr_ie01"][50], 0)

    def test_key_rate_figures(self):
        self.assertEqual(cg.money(H["pv01"]), "7,921.56")
        self.assertEqual(cg.money(H["ie01"]), "1,372.66")
        self.assertEqual(cg.money(H["kr_pv01"][30]), "1,550.92")


class AcceptanceChallenge(Base):
    def test_long_end_dwarfs_short_end(self):
        self.assertGreater(AC["long_to_short_ratio"], 6)
        self.assertEqual(cg.money(AC["rows"]["long_end+"]["change"]), "-284,468.77")
        self.assertEqual(cg.money(AC["rows"]["short_end+"]["change"]), "-43,190.12")

    def test_signs_and_asymmetry(self):
        for k in ("short_end", "long_end", "parallel", "belly"):
            self.assertLess(AC["rows"][k + "+"]["change"], 0)
            self.assertGreater(AC["rows"][k + "-"]["change"], 0)
            self.assertGreater(AC["rows"][k + "-"]["change"], -AC["rows"][k + "+"]["change"])

    def test_regions_almost_add_to_parallel(self):
        self.assertLess(rel(AC["sum_of_regions"], AC["parallel"]), D("0.005"))
        self.assertNotEqual(AC["sum_of_regions"], AC["parallel"])

    def test_flat_shock_hides_curve_shape(self):
        st = AC["rows"]["steepener+"]
        self.assertLess(st["node_average_bp"], 0)
        self.assertGreater(st["flat_shock_estimate"], 0)
        self.assertLess(st["change"], 0)

    def test_sedr_moves_by_cash_flow_weight(self):
        r = AC["rows"]
        self.assertGreater(r["long_end+"]["sedr_change_bp"], r["long_end+"]["node_average_bp"])
        self.assertLess(r["short_end+"]["sedr_change_bp"], r["short_end+"]["node_average_bp"])

    def test_pv01_matched_hedge_parallel(self):
        hg = AC["hedge"]["scenarios"]
        self.assertLess(abs(hg["parallel+"]["surplus"]), abs(hg["parallel+"]["liability"]) * D("0.05"))

    def test_pv01_matched_hedge_fails_on_long_end(self):
        hg = AC["hedge"]["scenarios"]
        self.assertEqual(hg["long_end-"]["asset"], 0)
        self.assertEqual(hg["long_end-"]["surplus"], -hg["long_end-"]["liability"])
        self.assertLess(hg["steepener-"]["surplus"], hg["long_end-"]["surplus"])

    def test_mldb_less_long_dominated(self):
        m = cg.mercia_mldb(FX)["acceptance"]
        self.assertLess(m["long_to_short_ratio"], AC["long_to_short_ratio"])
        self.assertLess(m["kr_shares"]["long_pct"], AC["kr_shares"]["long_pct"])
        self.assertGreater(m["rows"]["long_end+"]["change"] / m["rows"]["short_end+"]["change"], 1)


class ShiftsAndConvexity(Base):
    def test_parallel_monotone(self):
        rows = cg.parallel_table(FX)
        pvs = [r["pv"] for r in rows]
        self.assertEqual(pvs, sorted(pvs, reverse=True))

    def test_positive_convexity(self):
        self.assertGreater(H["convexity_1bp"], 0)
        self.assertLess(rel(H["convexity_100bp"], H["convexity_1bp"]), D("0.02"))

    def test_second_order_beats_first_order(self):
        for r in cg.parallel_table(FX):
            self.assertLess(abs(r["with_convexity_error"]), abs(r["duration_only_error"]))
            self.assertLess(abs(r["with_convexity_error"]), abs(r["change"]) * D("0.02"))

    def test_effective_duration_figure(self):
        self.assertEqual(f"{H['effective_duration']:.2f}", "18.38")
        self.assertEqual(f"{H['convexity_1bp']:.1f}", "500.7")

    def test_nominal_and_inflation_together(self):
        s = cg.inflation_scenarios(FX)
        cross = s["both_up_1bp"] - (s["nominal_up_1bp"] + s["inflation_up_1bp"])
        self.assertLess(abs(cross), H["pv01"] * D("0.001"))


class InflationCaps(Base):
    def setUp(self):
        super().setUp()
        self.s = cg.inflation_scenarios(FX)

    def test_caps_make_inflation_response_asymmetric(self):
        r = {x["bp"]: x for x in self.s["cap_rows"]}
        self.assertGreater(-r[-100]["capped"], D("1.5") * r[100]["capped"])
        self.assertLess(abs(-r[-100]["uncapped"] / r[100]["uncapped"] - 1), D("0.2"))

    def test_caps_reduce_sensitivity(self):
        for x in self.s["cap_rows"]:
            self.assertLess(abs(x["capped_pct"]), abs(x["uncapped_pct"]))

    def test_lpi5_never_binds_lpi25_mostly(self):
        self.assertEqual(self.s["binding_lpi5_years"], [])
        self.assertEqual(len(self.s["binding_lpi25_years"]), 75)

    def test_uncapped_pv_higher(self):
        self.assertGreater(self.s["pv_uncapped"], H["pv"])


class PlantedBugs(Base):
    def test_bug_a_real_flows_on_nominal(self):
        b = cg.bug_real_flows_on_nominal_curve(FX)
        self.assertLess(b["error_pct"], -20)
        self.assertGreater(abs(b["pv"] - EX["pv"]), 1000)

    def test_bug_a_mirror_double_count(self):
        b = cg.diag_double_counted_inflation(FX)
        self.assertGreater(b["error_pct"], 90)

    def test_bug_b_unweighted_average(self):
        b = cg.bug_unweighted_average_rate(FX)
        self.assertLess(b["average_rate"], b["sedr"])
        self.assertEqual(f"{b['error_pct']:.2f}", "11.55")
        self.assertLess(abs(b["sedr"] - EX["sedr"]), D("1e-40"))

    def test_bug_c_duration_only(self):
        w = cg.bug_duration_only(FX)["worst"]
        self.assertEqual(w["bp"], -100)
        self.assertLess(w["duration_only_error"], -100000)

    def test_oracle_rejects_bugs(self):
        for f in (cg.bug_real_flows_on_nominal_curve, cg.diag_double_counted_inflation, cg.bug_unweighted_average_rate):
            self.assertGreater(abs(f(FX)["pv"] - EX["pv"]) / EX["pv"], D("0.1"))


class Institutions(Base):
    def test_mldb_closed(self):
        self.assertFalse(any(m["status"] == "ACTIVE" for m in FX["mldb"]))
        bad = copy.deepcopy(FX)
        bad["mldb"][0]["status"] = "ACTIVE"
        with self.assertRaises(cg.CurveError):
            cg.mercia_mldb(bad)

    def test_mldb_shorter_duration(self):
        m = cg.mercia_mldb(FX)
        self.assertLess(m["duration"], H["effective_duration"])

    def test_aurelia_each_on_own_curve(self):
        a = cg.aurelia(FX)["plans"]
        self.assertEqual(a["AUK"]["currency"], "GBP")
        self.assertEqual(a["ACE"]["currency"], "EUR")
        self.assertGreater(a["ACE"]["pv"], a["AUK"]["pv"])
        self.assertGreater(a["ACE"]["duration"], 40)

    def test_aurelia_group_refused(self):
        with self.assertRaises(cg.CurrencyMismatchError):
            cg.aurelia_group_on_one_curve(FX)

    def test_northbridge_refused(self):
        with self.assertRaises(cg.InapplicableMeasureError) as cm:
            cg.northbridge(FX)
        self.assertIn("INAPPLICABLE_DC_PLAN", str(cm.exception))

    def test_northbridge_illustration(self):
        n = cg.northbridge(FX, "member_annuity_illustration")
        self.assertGreater(n["gilt_minus_100"], n["gilt"])
        self.assertGreater(n["minus_100_pct"], -n["plus_100_pct"])


class Longevity(Base):
    def test_longevity_sensitivity_grows_as_rates_fall(self):
        lo = cg.longevity_on_curve(FX)
        self.assertGreater(lo["GILT"]["pct"], lo["FLAT_5"]["pct"])
        self.assertGreater(lo["FLAT_5"]["pct"], lo["ACCOUNTING_AA"]["pct"])
        self.assertEqual(f"{lo['ACCOUNTING_AA']['pct']:.2f}", "2.35")


class DeterminismAndFixture(Base):
    def test_member_order_irrelevant(self):
        for seed in (909, 2026, 31):
            ms = copy.deepcopy(FX["plan_a"])
            random.Random(seed).shuffle(ms)
            self.assertEqual(cg.pv(cg.cash_flows(FX, members=ms), cg.nominal_basis(FX)), H["pv"])

    def test_grid_digest_stable(self):
        self.assertEqual(cg.grid_digest(cg.grid(FX)), cg.grid_digest(cg.grid(cg.load_fixture())))
        self.assertEqual(cg.grid_digest(cg.grid(FX)), "f69397b9cf9e1333")

    def test_fixture_labels(self):
        self.assertEqual(FX["fixture_id"], "CH9-1.0.0")
        self.assertEqual(FX["consumes"]["fixture"], "CH8-1.0.0")
        self.assertIn("SYNTHETIC", FX["curve_label"])
        for c in FX["curves"].values():
            self.assertIn("SYNTHETIC", c["label"])
        self.assertEqual(len(FX["plan_a"]), 23)

    def test_cli(self):
        out = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code" / "ch09_curves" / "curve_grid.py")],
                             capture_output=True, text=True, check=True)
        self.assertIn("4,309,847.59", out.stdout)
        self.assertIn("SYNTHETIC", out.stdout)

    def test_fraction_input_accepted(self):
        self.assertEqual(cg.dec(Fraction(1, 4)), D("0.25"))


class ExtensionsAndHedges(Base):
    def test_tail_sensitivity(self):
        t = cg.tail_sensitivity(FX, 50)
        self.assertEqual(cg.money(t["up"]), "-15,401.18")
        self.assertEqual(cg.money(t["down"]), "20,089.40")
        self.assertLess(t["tail_pv"] / t["pv"], D("0.02"))

    def test_wedge_sensitivity_asymmetric(self):
        w = {(r["which"], str(r["wedge"])): r for r in cg.wedge_sensitivity(FX)}
        self.assertGreater(w[("post", "0")]["change"], 0)
        self.assertLess(w[("post", "0.005")]["change"], 0)
        self.assertGreater(-w[("post", "0.005")]["change"], w[("post", "0")]["change"])

    def test_uncapped_ie01_by_class(self):
        u = cg.uncapped_ie01_by_class(FX)
        capped = cg.inflation_scenarios(FX)["ie01_by_class"]
        self.assertLess(abs(u["LPI5"] - capped["LPI5"]), D("1e-20"))
        self.assertGreater(u["LPI25"], 10 * capped["LPI25"])

    def test_pv01_drifts_with_rates(self):
        p = cg.pv01_at_shift(FX, (-100, 0, 100))
        self.assertGreater(p[-100], p[0])
        self.assertGreater(p[0], p[100])
        self.assertLess(abs(p[0] - H["pv01"]), D("1e-28"))

    def test_key_rate_matched_hedge_removes_shape_risk(self):
        h = cg.key_rate_matched_hedge(FX)
        for k, r in h["scenarios"].items():
            self.assertLess(abs(r["surplus"]), D("1000"), k)
        self.assertLess(abs(h["value"] / H["pv"] - 1), D("0.05"))


if __name__ == "__main__":
    unittest.main()
