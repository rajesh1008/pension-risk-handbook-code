import subprocess
import sys
import unittest
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

import starter_oracle as oracle  # noqa: E402


class StarterOutput(unittest.TestCase):
    def test_exact_reference_output(self):
        out = subprocess.run([sys.executable, str(ROOT / "code" / "starter.py")],
                             capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout, "Deficit 13m; funded 87.74%\n")
        self.assertEqual(out.stderr, "")


class OracleAgreement(unittest.TestCase):
    def test_oracle_line_matches_starter(self):
        self.assertEqual(oracle.headline()["line"], "Deficit 13m; funded 87.74%")

    def test_hand_calculation(self):
        h = oracle.headline()
        self.assertEqual(h["deficit_before_m"], "10")
        self.assertEqual(h["deficit_change_m"], "3")
        self.assertEqual(h["funded_before_pct"], "90.00")
        self.assertEqual(h["asset_change_pct"], "3.33")
        self.assertEqual(h["obligation_change_pct"], "6.00")

    def test_fraction_and_decimal_agree_unrounded(self):
        exact = Fraction(93, 106)
        self.assertEqual(round(float(100 * exact), 2), float(oracle.AFTER.funded_pct))
        self.assertTrue(Fraction(93, 106) < Fraction(90, 100))


class EdgeCases(unittest.TestCase):
    def test_zero_obligation_rejected(self):
        with self.assertRaises(ValueError):
            oracle.Position("bad", Decimal(5), Decimal(0))

    def test_negative_assets_rejected(self):
        with self.assertRaises(ValueError):
            oracle.Position("bad", Decimal(-1), Decimal(10))

    def test_break_even_asset_rise(self):
        # Assets needed at 106 obligations to keep 90% funding: 95.4
        row = [r for r in oracle.sensitivities() if r.get("assets_m") == "95.4" and r["varied"] == "asset value"][0]
        self.assertEqual(row["funded_pct"], "90.00")

    def test_equal_payment_lowers_ratio_when_underfunded(self):
        rows = [r for r in oracle.sensitivities() if r["varied"] == "equal benefit payment"]
        unpaid, paid = rows
        self.assertEqual(unpaid["deficit_m"], paid["deficit_m"])  # deficit unchanged
        self.assertLess(Decimal(paid["funded_pct"]), Decimal(unpaid["funded_pct"]))  # 88/101 < 93/106

    def test_equal_payment_raises_ratio_when_overfunded(self):
        p0 = oracle.Position("over", Decimal(110), Decimal(100))
        p1 = oracle.Position("over paid", Decimal(105), Decimal(95))
        self.assertEqual(p0.deficit_m, p1.deficit_m)
        self.assertGreater(p1.funded_pct, p0.funded_pct)


class OneAssumptionVariation(unittest.TestCase):
    """Exit task 1.3: changing 106 -> 103 must trip the original assertions."""

    def _src(self):
        return (ROOT / "code" / "starter.py").read_text()

    def test_unmodified_assertions_stop_the_variant(self):
        src = self._src().replace("funding(93, 106)", "funding(93, 103)")
        with self.assertRaises(AssertionError):
            exec(compile(src, "starter_variant", "exec"), {})

    def test_rewritten_assertions_print_new_line(self):
        import contextlib, io
        src = (self._src().replace("funding(93, 106)", "funding(93, 103)")
               .replace("== 3", "== 0").replace("after[1] < before[1]", "after[1] > before[1]"))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exec(compile(src, "starter_variant", "exec"), {})
        self.assertEqual(buf.getvalue(), "Deficit 10m; funded 90.29%\n")

    def test_equal_benefit_payment_pins_87_13(self):
        from fractions import Fraction
        a, o, b = Fraction(93), Fraction(106), Fraction(5)
        after_ratio = (a - b) / (o - b)
        self.assertEqual(f"{float(100 * after_ratio):.2f}", "87.13")
        self.assertEqual((o - b) - (a - b), 13)


if __name__ == "__main__":
    unittest.main()
