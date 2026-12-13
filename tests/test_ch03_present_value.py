"""Tests for the Chapter 3 PV worksheet lab (fixture CH3-1.0.0)."""
import json
import random
import subprocess
import sys
import unittest
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from ch03_present_value import oracle  # noqa: E402
from ch03_present_value import pv_worksheet as w  # noqa: E402

FX = w.load_fixture()
TOL = Decimal("1e-9")


def close(a, b, tol=TOL):
    return abs(Decimal(str(float(b))) - a) < tol if isinstance(b, float) else abs(a - Decimal(b.numerator) / Decimal(b.denominator)) < tol


class HandTrace(unittest.TestCase):
    """Numbers quoted in Sessions 3.1-3.3."""

    def test_one_and_two_years_annual(self):
        self.assertEqual(w.q(w.pv_single(1200, "0.05", 1)), Decimal("1142.86"))
        self.assertEqual(w.q(w.pv_single(1200, "0.05", 2)), Decimal("1088.44"))

    def test_conventions_order_at_one_year(self):
        row = [w.pv_single(1200, "0.05", 1, c) for c in FX["compounding_conventions"]]
        self.assertEqual([str(w.q(x)) for x in row], ["1142.86", "1142.18", "1141.83", "1141.59", "1141.48"])
        self.assertEqual(row, sorted(row, reverse=True))

    def test_annuity_factors_match_chapter_2(self):
        self.assertEqual(w.q(w.annuity_due(20, "0.03"), "0.0001"), Decimal("15.3238"))
        self.assertEqual(w.q(w.annuity_due(25, "0.03"), "0.0001"), Decimal("17.9355"))

    def test_chapter1_contingent_promise(self):
        ws = w.worksheet(FX)
        self.assertEqual(w.q(ws["ch01_contingent"]["at_4"]), Decimal("8788.83"))
        self.assertEqual(w.q(ws["ch01_contingent"]["at_3"]), Decimal("8960.32"))
        self.assertEqual(w.q(ws["ch01_contingent"]["at_3"] - ws["ch01_contingent"]["at_4"]), Decimal("171.49"))

    def test_chapter1_indexed_payment(self):
        ws = w.worksheet(FX)
        self.assertEqual(w.q(ws["ch01_indexed"]["at_3pct_inflation"]), Decimal("10384.62"))
        self.assertEqual(w.q(ws["ch01_indexed"]["at_4pct_inflation"]), Decimal("11438.04"))

    def test_equivalent_rates(self):
        self.assertEqual(w.q(w.equivalent_rate("0.05", "annual", "continuous") * 100, "0.0001"), Decimal("4.8790"))
        self.assertEqual(w.q(w.equivalent_rate("0.05", "annual", "semiannual") * 100, "0.0001"), Decimal("4.9390"))
        r = w.equivalent_rate("0.05", "annual", "continuous")
        self.assertLess(abs(w.discount_factor(r, 7, "continuous") - w.discount_factor("0.05", 7)), Decimal("1e-30"))


class Boundaries(unittest.TestCase):
    def test_zero_rate_is_undiscounted(self):
        for c in FX["compounding_conventions"]:
            self.assertEqual(w.pv_single(1200, 0, 2, c), Decimal(1200))

    def test_zero_time_is_face_value(self):
        self.assertEqual(w.pv_single(1200, "0.07", 0), Decimal(1200))

    def test_negative_rate_above_minus_one(self):
        self.assertEqual(w.q(w.pv_single(1200, "-0.005", 2)), Decimal("1212.09"))
        self.assertGreater(w.discount_factor("-0.5", 2), 1)

    def test_rate_at_or_below_minus_one_rejected(self):
        for r in ["-1", "-1.5", "-3"]:
            with self.assertRaises(w.RateDomainError) as cm:
                w.discount_factor(r, 2)
            self.assertEqual(cm.exception.code, "RATE_OUTSIDE_DOMAIN")
        with self.assertRaises(w.RateDomainError):
            w.discount_factor("-2", 1, "semiannual")
        self.assertGreater(w.discount_factor("-1.5", 1, "semiannual"), 0)

    def test_negative_time_rejected(self):
        with self.assertRaises(ValueError):
            w.discount_factor("0.05", -1)

    def test_continuous_is_limit_of_discrete(self):
        cont = w.discount_factor("0.05", 2, "continuous")
        gaps = [abs(w.discount_factor("0.05", 2, c) - cont) for c in ["annual", "semiannual", "quarterly", "monthly"]]
        self.assertEqual(gaps, sorted(gaps, reverse=True))
        for m in [365, 10_000, 1_000_000]:
            v = (1 + Decimal("0.05") / m) ** (-2 * m)
            self.assertLess(abs(v - cont), Decimal("0.001") / Decimal(m) * 10)

    def test_day_counts(self):
        from datetime import date
        a, b = date(2026, 3, 31), date(2026, 6, 30)
        self.assertEqual(w.year_fraction(a, b, "ACT/365F"), Decimal(91) / 365)
        self.assertEqual(w.year_fraction(a, b, "ACT/360"), Decimal(91) / 360)
        self.assertEqual(w.year_fraction(a, b, "30/360"), Decimal("0.25"))


class OracleAgreement(unittest.TestCase):
    def test_horizons_all_conventions(self):
        for h in FX["daniel"]["horizons_years"]:
            for c in FX["compounding_conventions"]:
                m = w.pv_single(1200, "0.05", h, c)
                o = oracle.pv_single(1200, "0.05", h, c)
                self.assertLess(abs(float(m) - float(o)), 1e-8, (h, c))

    def test_random_rates_and_maturities(self):
        rng = random.Random(3003)
        for _ in range(300):
            r = Fraction(rng.randint(-90, 1500), 10000)
            t = rng.randint(0, 60)
            m = w.discount_factor(Decimal(r.numerator) / Decimal(r.denominator), t)
            self.assertTrue(close(m, oracle.df_annual(r, t), Decimal("1e-25")))

    def test_acceptance_against_oracle(self):
        mod, orc = w.acceptance_challenge(FX), oracle.acceptance(FX)
        for a, b in zip(mod["rows"], orc["rows"]):
            self.assertTrue(close(a["pv_m"], b["pv"], Decimal("1e-20")))
            self.assertTrue(close(a["funded_pct"], b["funded_pct"], Decimal("1e-18")))
        self.assertLess(abs(mod["rate_for_target"] - Decimal(str(float(orc["rate_for_target"])))), Decimal("1e-10"))
        self.assertTrue(close(mod["duration_years"], orc["duration"], Decimal("1e-20")))
        self.assertTrue(close(mod["total_undiscounted_cash_m"], orc["total_cash"], Decimal("1e-20")))

    def test_mismatch_against_oracle(self):
        mod, orc = w.worksheet(FX)["mismatch"], oracle.mismatch(FX)
        self.assertTrue(close(mod["correct"], orc["correct"], Decimal("1e-20")))
        self.assertTrue(close(mod["cases"]["real_cash_at_nominal_rate"]["pv"], orc["real_at_nominal"], Decimal("1e-20")))
        self.assertTrue(close(mod["cases"]["nominal_cash_at_real_rate"]["pv"], orc["nominal_at_real"], Decimal("1e-20")))
        self.assertTrue(close(mod["cases"]["real_cash_at_linear_fisher"]["pv"], orc["real_at_linear"], Decimal("1e-20")))

    def test_oracle_does_not_import_module(self):
        src = (ROOT / "code" / "ch03_present_value" / "oracle.py").read_text()
        self.assertNotIn("pv_worksheet", src.split('"""', 2)[2])


class FisherProperties(unittest.TestCase):
    def test_exact_identity_oracle_fractions(self):
        rng = random.Random(1930)
        for _ in range(200):
            n = Fraction(rng.randint(-50, 1200), 10000)
            pi = Fraction(rng.randint(-200, 1000), 10000)
            yrs = rng.randint(0, 50)
            res = oracle.fisher_identity(n, pi, yrs)
            self.assertEqual(res["nominal_route"], res["real_route"])  # exact rational equality
            self.assertEqual((1 + n), (1 + res["real_rate"]) * (1 + pi))

    def test_exact_identity_module_decimal(self):
        rng = random.Random(1931)
        for _ in range(200):
            n = Decimal(rng.randint(-50, 1200)) / 10000
            pi = Decimal(rng.randint(-200, 1000)) / 10000
            rr = w.fisher_real(n, pi)
            self.assertLess(abs(w.fisher_nominal(rr, pi) - n), Decimal("1e-24"))
            yrs = rng.randint(1, 50)
            a = w.pv_single((1 + pi) ** yrs * 100, n, yrs)
            b = w.pv_single(100, rr, yrs)
            self.assertLess(abs(a - b), Decimal("1e-20"))  # Decimal at 40 digits; exactness proved with Fractions above

    def test_linear_shortcut_drift_grows_with_maturity(self):
        rows = w.worksheet(FX)["fisher"]["rows"]
        gaps = [r["real_route_exact"] - r["real_route_linear"] for r in rows]
        self.assertTrue(all(g > 0 for g in gaps))
        self.assertEqual(gaps, sorted(gaps))
        self.assertEqual(w.q(rows[-1]["real_route_exact"] - rows[-1]["real_route_linear"], "0.0001"), Decimal("1.0468"))

    def test_linear_equals_exact_only_at_zero_inflation(self):
        self.assertEqual(w.fisher_real("0.05", 0), w.fisher_linear("0.05", 0))
        self.assertNotEqual(w.fisher_real("0.05", "0.03"), w.fisher_linear("0.05", "0.03"))


class Monotonicity(unittest.TestCase):
    def test_pv_falls_as_rate_rises(self):
        cf = w.mercia_ladder(FX)
        pvs = [w.pv_unchecked(cf.flows, Decimal(r) / 1000) for r in range(0, 120, 5)]
        self.assertTrue(all(a > b for a, b in zip(pvs, pvs[1:])))

    def test_pv_falls_as_maturity_lengthens_for_positive_rate(self):
        v = [w.discount_factor("0.03", t) for t in range(0, 61)]
        self.assertTrue(all(a > b for a, b in zip(v, v[1:])))

    def test_pv_rises_with_maturity_for_negative_rate(self):
        v = [w.discount_factor("-0.004", t) for t in range(0, 31)]
        self.assertTrue(all(a < b for a, b in zip(v, v[1:])))

    def test_convexity_asymmetry(self):
        rows = {r["shift_bp"]: r["pv_m"] for r in w.acceptance_challenge(FX)["rows"]}
        self.assertGreater(rows[-50] - rows[0], rows[0] - rows[50])


class TagsAndPlantedFailures(unittest.TestCase):
    def test_validator_rejects_basis_mismatch(self):
        real = w.CashFlows("x", "real", "GBP", ((1, Decimal(100)),))
        with self.assertRaises(w.CurveBasisMismatchError) as cm:
            w.pv(real, w.Curve("n", "nominal", "GBP", flat=Decimal("0.05")))
        self.assertEqual(cm.exception.code, "CASH_CURVE_BASIS_MISMATCH")
        nom = w.CashFlows("y", "nominal", "GBP", ((1, Decimal(100)),))
        with self.assertRaises(w.CurveBasisMismatchError):
            w.pv(nom, w.Curve("r", "real", "GBP", flat=Decimal("0.02")))

    def test_validator_rejects_currency_mismatch(self):
        eur = w.CashFlows("e", "nominal", "EUR", ((1, Decimal(100)),))
        with self.assertRaises(w.CurrencyCurveMismatchError) as cm:
            w.pv(eur, w.Curve("g", "nominal", "GBP", flat=Decimal("0.048")))
        self.assertEqual(cm.exception.code, "CURRENCY_CURVE_MISMATCH")

    def test_planted_real_at_nominal_runs_silently_and_understates(self):
        real = w.mercia_real_example(FX)
        wrong = w.pv_inconsistent_real_at_nominal(real, "0.05")
        right = w.pv_unchecked(real, w.fisher_real("0.05", "0.03"))
        self.assertEqual(w.q(wrong - right, "0.000001"), Decimal("-40.902053"))

    def test_sign_table(self):
        c = w.worksheet(FX)["mismatch"]["cases"]
        self.assertLess(c["real_cash_at_nominal_rate"]["error"], 0)
        self.assertGreater(c["nominal_cash_at_real_rate"]["error"], 0)
        self.assertLess(c["real_cash_at_linear_fisher"]["error"], 0)
        self.assertEqual(w.q(c["real_cash_at_linear_fisher"]["error_pct"]), Decimal("-0.99"))

    def test_spot_curve_interpolation_and_shift(self):
        c = w.Curve("s", "nominal", "GBP", spot=((1, "0.04"), (10, "0.05")))
        self.assertEqual(c.rate(Decimal("5.5")), Decimal("0.045"))
        self.assertEqual(c.rate(0), Decimal("0.04"))
        self.assertEqual(c.rate(30), Decimal("0.05"))
        self.assertEqual(c.shifted(50).rate(30), Decimal("0.055"))


class AcceptanceChallenge(unittest.TestCase):
    def setUp(self):
        self.acc = w.acceptance_challenge(FX)
        self.rows = {r["shift_bp"]: r for r in self.acc["rows"]}

    def test_promised_cash_unchanged(self):
        self.assertEqual(self.acc["cash_fingerprint_before"], self.acc["cash_fingerprint_after"])
        self.assertEqual(w.q(self.acc["total_undiscounted_cash_m"]), Decimal("225.73"))

    def test_base_is_certified_100m(self):
        self.assertEqual(w.q(self.rows[0]["pv_m"]), Decimal("100.00"))
        self.assertEqual(w.q(self.rows[0]["funded_pct"]), Decimal("90.00"))

    def test_plus_minus_50bp(self):
        self.assertEqual(w.q(self.rows[-50]["pv_m"]), Decimal("106.36"))
        self.assertEqual(w.q(self.rows[50]["pv_m"]), Decimal("94.32"))
        self.assertEqual(w.q(self.rows[-50]["funded_pct"]), Decimal("84.62"))
        self.assertEqual(w.q(self.rows[50]["funded_pct"]), Decimal("95.42"))

    def test_rate_fall_reproducing_106(self):
        self.assertEqual(w.q(self.acc["rate_for_target"] * 100, "0.0001"), Decimal("4.5268"))
        self.assertEqual(w.q(self.acc["fall_bp"], "0.1"), Decimal("47.3"))
        self.assertEqual(w.q(self.acc["duration_years"]), Decimal("12.60"))

    def test_opening_case_reproduced(self):
        o = self.acc["opening"]
        self.assertEqual(w.q(o["before"]["deficit"]), Decimal("10.00"))
        self.assertEqual(w.q(o["after"]["deficit"]), Decimal("13.00"))
        self.assertEqual(w.q(o["after"]["funded_pct"]), Decimal("87.74"))


class Institutions(unittest.TestCase):
    def test_bases_table(self):
        b = {r["basis_id"]: w.q(r["pv_m"]) for r in w.bases_table(FX)}
        self.assertEqual(b, {"ACC-HQCB": Decimal("94.32"), "FV-2026.1": Decimal("100.00"),
                             "LD-GILTS+0.5": Decimal("101.21"), "BUYOUT-EST": Decimal("107.72")})

    def test_aurelia_routes_agree_and_cross_currency_error(self):
        a = w.aurelia(FX)
        for p in ("AUR-UK", "AUR-EU"):
            self.assertLess(abs(a[p]["pv_nominal_route"] - a[p]["pv_real_route"]), Decimal("1e-20"))
        self.assertEqual(w.q(a["AUR-UK"]["pv_nominal_route"]), Decimal("37.68"))
        self.assertEqual(w.q(a["AUR-EU"]["pv_nominal_route"]), Decimal("30.11"))
        self.assertEqual(w.q(a["cross"]["error"]), Decimal("-5.19"))
        self.assertEqual(w.q(a["cross"]["group_total_gbp"]), Decimal("63.27"))

    def test_northbridge(self):
        with self.assertRaises(w.SponsorPromiseInapplicableError) as cm:
            w.sponsor_pv_of_dc_balance("NB-DC", "DC", Decimal("24205.05"))
        self.assertEqual(cm.exception.code, "DC_BALANCE_NOT_A_SPONSOR_PROMISE")
        n = w.dc_projection(FX)
        self.assertEqual(w.q(n["nominal_pot"]), Decimal("99801.36"))
        self.assertEqual(w.q(n["real_pot_todays_money"]), Decimal("77964.66"))
        self.assertEqual(w.q(n["double_discount_error"]), Decimal("-9345.25"))


class CLI(unittest.TestCase):
    def test_cli_runs_and_json(self):
        p = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch03_present_value/pv_worksheet.py")],
                           capture_output=True, text=True, check=True)
        self.assertIn("Opening case after: deficit 13.00m; funded 87.74%", p.stdout)
        j = subprocess.run([sys.executable, str(ROOT / "code/ch03_present_value/pv_worksheet.py"), "--json"],
                           capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(j.stdout)["fixture_version"], "CH3-1.0.0")

    def test_pins_ch03_headline_figures(self):
        p = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch03_present_value/pv_worksheet.py")],
                           capture_output=True, text=True, check=True).stdout
        self.assertIn("annual 736.70", p)
        self.assertIn("continuous 727.84", p)
        self.assertIn("funded 100.87%", p)


if __name__ == "__main__":
    unittest.main()
