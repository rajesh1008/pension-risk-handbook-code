"""Tests for the Chapter 4 funding card lab (fixture CH4-1.0.0)."""
import json
import math
import random
import subprocess
import sys
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from ch04_funding_card import funding_card as w  # noqa: E402
from ch04_funding_card import oracle  # noqa: E402

FX = w.load_fixture()
CARDS = {c["case_id"]: w.card_from_dict(c) for c in FX["cards"]}
EXP = oracle.expected()


def plan(a, o, pid="X", basis="B", **kw):
    d = dict(plan_id=pid, plan_type="DB", position_date="2026-06-30", valuation_date="2026-03-31",
             asset_basis=basis, obligation_basis=basis, estimate_flag="CERTIFIED", currency="GBP", unit="m",
             assets=a, obligations=o)
    d.update(kw)
    return w.card_from_dict(d)


class AcceptanceChallenge(unittest.TestCase):
    def test_reproduces_87_74_and_13m(self):
        c = CARDS["MLDB-JUN"]
        self.assertEqual(c.ratio, Fraction(93, 106))
        self.assertEqual(c.ratio_display(), "87.74%")
        self.assertEqual(c.deficit_display(), "13.00m")
        self.assertEqual(c.position_display(), "-13.00m")
        self.assertEqual(c.ratio_bp(), 8774)

    def test_opening_card(self):
        c = CARDS["MLDB-OPEN"]
        self.assertEqual((c.ratio_display(), c.deficit_display(), c.state), ("90.00%", "10.00m", "OK"))
        self.assertEqual(c.warnings, ())

    def test_estimate_is_labelled(self):
        c = CARDS["MLDB-JUN"]
        self.assertTrue(any(x.startswith("ESTIMATE") for x in c.warnings))
        self.assertIn("RF-METHOD-MLDB-2026-01", c.provenance())
        self.assertIn("FV-2026.1", c.provenance())

    def test_acceptance_function(self):
        a = w.acceptance_challenge()
        self.assertTrue(a["passed"])
        self.assertEqual(a["denominator_only_ratio"], "84.91%")

    def test_fixture_expectations_hold(self):
        for d in FX["cards"]:
            c = CARDS[d["case_id"]]
            self.assertEqual(c.state, d["expected_state"], d["case_id"])
            self.assertEqual(c.ratio_display(), d["expected_ratio_display"], d["case_id"])
            self.assertEqual(c.position_display(), d["expected_position_display"], d["case_id"])


class DenominatorOnly(unittest.TestCase):
    def test_six_percent_rise_is_not_six_points(self):
        d = w.ratio_change_denominator_only(90, 100, 106)
        self.assertEqual(d["after"], Fraction(45, 53))
        self.assertEqual(w.fmt_pct(d["after"]), "84.91%")
        self.assertEqual(d["exact_change"], Fraction(45, 53) - Fraction(9, 10))
        self.assertEqual(d["relative_change"], Fraction(100, 106) - 1)
        self.assertEqual(d["linear_estimate"], Fraction(-54, 1000))
        self.assertLess(d["linear_estimate"], d["exact_change"])  # linear overstates the fall

    def test_ratio_effects_do_not_add_but_positions_do(self):
        b = w.ratio_bridge(90, 100, 93, 106)
        self.assertNotEqual(b["assets_only"] + b["obligations_only"], b["total"])
        self.assertEqual(b["interaction"], b["total"] - b["assets_only"] - b["obligations_only"])
        self.assertAlmostEqual(float(b["interaction"]) * 100, -0.1698, places=4)
        self.assertEqual(b["position_assets"] + b["position_obligations"], b["position_total"])
        self.assertEqual(b["position_total"], -3)

    def test_denominator_derivative_property(self):
        rng = random.Random(404)
        for _ in range(200):
            a = Fraction(rng.randint(1, 300)); o = Fraction(rng.randint(1, 300))
            h = Fraction(1, 10 ** 6)
            numeric = (a / (o + h) - a / o) / h
            self.assertLess(abs(numeric + a / (o * o)), Fraction(1, 1000))
            # a rise in O always lowers the ratio; the fall is smaller than the linear estimate
            d = w.ratio_change_denominator_only(a, o, o * Fraction(106, 100))
            self.assertLess(d["exact_change"], 0)
            self.assertLessEqual(d["linear_estimate"], d["exact_change"])


class DisplayStates(unittest.TestCase):
    BAD = ("0.00%", "100.00%", "nan", "NaN", "inf")

    def test_every_invalid_state_is_named_and_shows_no_ratio(self):
        for cid, st in [("MLDB-WU-ZERO", "UNAVAILABLE_ZERO_DENOMINATOR"), ("MLDB-SIGNFLIP", "INVALID_NEGATIVE_DENOMINATOR"),
                        ("MSPB-NOOBL", "HELD_MISSING_OBLIGATION"), ("NB-DC", "INAPPLICABLE_DC_PLAN"),
                        ("MLDB-BASISMIX", "HELD_BASIS_MISMATCH"), ("MLDB-NEGASSET", "REVIEW_NEGATIVE_ASSETS"),
                        ("MLDB-NOASSET", "HELD_MISSING_ASSETS")]:
            c = CARDS[cid]
            self.assertEqual(c.state, st)
            self.assertIsNone(c.ratio)
            self.assertEqual(c.ratio_display(), "n/a")
            self.assertNotIn(c.ratio_display(), self.BAD)
            self.assertIn(st, w.DISPLAY_STATES)
            self.assertTrue(c.reason)

    def test_zero_denominator_never_raises(self):
        c = plan("0.4", "0")
        self.assertEqual(c.state, "UNAVAILABLE_ZERO_DENOMINATOR")
        self.assertEqual(c.position_display(), "+0.40m")
        c0 = plan("0", "0")
        self.assertEqual(c0.state, "UNAVAILABLE_ZERO_DENOMINATOR")

    def test_dc_wins_over_everything(self):
        c = plan("10", "0", plan_type="DC")
        self.assertEqual(c.state, "INAPPLICABLE_DC_PLAN")
        self.assertEqual(CARDS["NB-DC"].position_display(), "n/a")

    def test_negative_assets_show_position_with_review(self):
        c = CARDS["MLDB-NEGASSET"]
        self.assertEqual(c.deficit_display(), "42.00m")
        self.assertTrue(any("NEGATIVE_NET_ASSETS" in x for x in c.warnings))

    def test_missing_is_never_zero(self):
        self.assertEqual(plan(None, "100").state, "HELD_MISSING_ASSETS")
        self.assertEqual(plan("90", None).state, "HELD_MISSING_OBLIGATION")

    def test_floats_rejected(self):
        with self.assertRaises(TypeError):
            w.to_fraction(0.1)

    def test_state_order_complete(self):
        self.assertEqual(set(w.STATE_ORDER), set(w.DISPLAY_STATES))


class Rounding(unittest.TestCase):
    def test_tie_rules_differ_only_on_ties(self):
        c = plan("87.745", "100")
        self.assertEqual(c.ratio_display("HALF_UP"), "87.75%")
        self.assertEqual(c.ratio_display("HALF_EVEN"), "87.74%")
        o = CARDS["MLDB-JUN"]
        self.assertEqual(o.ratio_display("HALF_UP"), o.ratio_display("HALF_EVEN"))

    def test_rounding_can_mask_a_trigger_breach(self):
        c = plan("87.996", "100")
        t = w.trigger_check(c, "0.88")
        self.assertFalse(t["met"])
        self.assertTrue(t["display_says_met"])
        self.assertTrue(t["rounding_masks_breach"])
        self.assertEqual(t["gap_bp"], Fraction(-2, 5))

    def test_trigger_on_opening(self):
        t = w.trigger_check(CARDS["MLDB-JUN"], "0.88")
        self.assertFalse(t["met"]); self.assertFalse(t["rounding_masks_breach"])
        self.assertIsNone(w.trigger_check(CARDS["NB-DC"], "0.88")["met"])

    def test_symmetry_and_bad_mode(self):
        self.assertEqual(str(w.round_fraction(Fraction(-87745, 1000), 2, "HALF_UP")), "-87.75")
        self.assertEqual(str(w.round_fraction(Fraction(-87745, 1000), 2, "HALF_EVEN")), "-87.74")
        with self.assertRaises(ValueError):
            w.round_fraction(Fraction(1, 3), 2, "TRUNCATE")

    def test_random_rounding_matches_oracle(self):
        rng = random.Random(4)
        for _ in range(300):
            x = Fraction(rng.randint(-10 ** 6, 10 ** 6), rng.choice([8, 1000, 2000, 7, 106]))
            for mode in ("HALF_UP", "HALF_EVEN"):
                self.assertEqual(str(w.round_fraction(x, 2, mode)), oracle.rnd(x, 2, mode))


class ThoughtExperiment2(unittest.TestCase):
    def test_fixture_cases(self):
        for t in FX["thought_experiment_2"]:
            p = w.pay_benefit(t["assets"], t["obligations"], t["benefit"])
            self.assertEqual(w.fmt_pct(p["ratio_before"]), t["expected_before"])
            self.assertEqual(w.fmt_pct(p["ratio_after"]), t["expected_after"])
            self.assertEqual(p["position_before"], p["position_after"])
            self.assertEqual(p["ratio_change"], p["formula_change"])

    def test_mercia_numbers(self):
        p = w.pay_benefit(93, 106, 5)
        self.assertEqual(p["ratio_change"], Fraction(-65, 10706))
        self.assertEqual(p["direction"], "falls")

    def test_invariant_over_random_cases(self):
        rng = random.Random(2026)
        seen = {"falls": 0, "rises": 0, "unchanged": 0}
        for i in range(250):
            o = Fraction(rng.randint(20, 5000), 10)
            kind = i % 5
            a = o if kind == 0 else o * Fraction(rng.randint(30, 99), 100) if kind % 2 else o * Fraction(rng.randint(101, 180), 100)
            b = min(a, o) * Fraction(rng.randint(1, 95), 100)
            p = w.pay_benefit(a, o, b)
            self.assertEqual(p["position_before"], p["position_after"])
            self.assertEqual(p["ratio_change"], p["formula_change"])
            sign = (a > o) - (a < o)
            self.assertEqual((p["ratio_change"] > 0) - (p["ratio_change"] < 0), sign)
            seen[p["direction"]] += 1
        self.assertTrue(all(v >= 40 for v in seen.values()), seen)

    def test_domain(self):
        for a, o, b in [(93, 106, 0), (93, 106, 106), (3, 106, 5), (93, 106, -1)]:
            with self.assertRaises(ValueError):
                w.pay_benefit(a, o, b)


class RequiredInvestigation1(unittest.TestCase):
    def cards(self, key="plans", sub=None):
        src = FX["required_investigation_1"] if sub is None else FX["required_investigation_1"][sub]
        return [w.card_from_dict(p) for p in src[key]]

    def test_average_versus_aggregate(self):
        cs = self.cards()
        self.assertEqual(w.naive_average_ratio(cs), Fraction(7, 10))
        g = w.aggregate(cs)
        self.assertEqual(g.ratio, Fraction(19, 22))
        self.assertEqual(w.fmt_pct(g.ratio), "86.36%")
        self.assertEqual((g.gross_deficit, g.gross_surplus, g.net_position), (15, 0, -15))
        self.assertEqual(w.obligation_weighted_average(cs), g.ratio)

    def test_ring_fence_variant(self):
        cs = self.cards(sub="ring_fence_variant")
        g = w.aggregate(cs)
        self.assertEqual(w.fmt_pct(g.ratio), "100.00%")
        self.assertEqual(g.net_position, 0)
        self.assertEqual(g.gross_deficit, 10)
        self.assertIn("RING_FENCED_SURPLUS_NOT_OFFSET", g.warnings)
        self.assertEqual(w.fmt_pct(w.naive_average_ratio(cs)), "145.00%")

    def test_simpson_trap(self):
        s = FX["required_investigation_1"]["simpson"]
        mk = lambda ps: [plan(p["assets"], p["obligations"], p["plan_id"]) for p in ps]
        p1, p2 = mk(s["period_1"]), mk(s["period_2"])
        for x, y in zip(p1, p2):
            self.assertGreater(y.ratio, x.ratio)
        g1, g2 = w.aggregate(p1), w.aggregate(p2)
        self.assertLess(g2.ratio, g1.ratio)
        self.assertEqual((w.fmt_pct(g1.ratio), w.fmt_pct(g2.ratio)), ("86.36%", "71.82%"))
        self.assertGreater(w.naive_average_ratio(p2), w.naive_average_ratio(p1))

    def test_aggregate_refuses_unlike(self):
        g = w.aggregate([plan("90", "100"), plan("5", "10", currency="EUR")])
        self.assertEqual(g.state, "HELD_MIXED_CURRENCY")
        g = w.aggregate([plan("90", "100"), plan("5", "10", basis="OTHER")])
        self.assertEqual(g.state, "HELD_UNLIKE_BASES")
        g = w.aggregate([plan("90", "100"), CARDS["NB-DC"]])
        self.assertEqual(g.state, "HELD_COMPONENT_NOT_OK")


class OracleAgreement(unittest.TestCase):
    def test_cards(self):
        for cid, c in CARDS.items():
            e = EXP["cards"][cid]
            self.assertEqual(c.state, e["state"], cid)
            self.assertEqual(c.ratio, e["ratio"], cid)
            self.assertEqual(c.ratio_display(), e["ratio_display"], cid)
            self.assertEqual(c.position_display(), e["position_display"], cid)
            self.assertEqual(c.deficit, e["deficit"], cid)

    def test_te2_and_groups(self):
        for t in FX["thought_experiment_2"]:
            p = w.pay_benefit(t["assets"], t["obligations"], t["benefit"])
            e = EXP["te2"][t["case_id"]]
            self.assertEqual((p["ratio_before"], p["ratio_after"], p["formula_change"]), (e["before"], e["after"], e["closed_form"]))
        g = w.aggregate([w.card_from_dict(p) for p in FX["required_investigation_1"]["plans"]])
        self.assertEqual((g.ratio, g.gross_deficit, g.net_position), (EXP["ri1"]["aggregate"], EXP["ri1"]["gross_deficit"], EXP["ri1"]["net"]))

    def test_rounding_cases(self):
        for r in FX["rounding_cases"]:
            c = plan(r["assets"], r["obligations"])
            self.assertEqual(c.ratio_display("HALF_UP"), r["half_up"])
            self.assertEqual(c.ratio_display("HALF_EVEN"), r["half_even"])
            self.assertEqual(EXP["rounding"][r["case_id"]], {"HALF_UP": r["half_up"], "HALF_EVEN": r["half_even"]})

    def test_random_cards(self):
        rng = random.Random(77)
        for _ in range(300):
            a = rng.choice([None, "0", str(rng.randint(-50, 400)), f"{rng.randint(0, 999)}.{rng.randint(0, 99):02d}"])
            o = rng.choice([None, "0", str(-rng.randint(1, 99)), str(rng.randint(1, 400)), f"{rng.randint(1, 999)}.{rng.randint(1, 9)}"])
            d = dict(plan_id="R", plan_type=rng.choice(["DB", "DB", "DB", "DC"]), position_date="2026-06-30",
                     asset_basis="B", obligation_basis=rng.choice(["B", "B", "C"]), assets=a, obligations=o)
            c, e = w.card_from_dict(d), oracle.card(d)
            self.assertEqual((c.state, c.ratio_display(), c.position_display()), (e["state"], e["ratio_display"], e["position_display"]), d)

    def test_oracle_is_independent(self):
        text = (ROOT / "code/ch04_funding_card/oracle.py").read_text()
        self.assertNotIn("import funding_card", text)
        self.assertNotIn("from .funding_card", text)
        self.assertNotIn("from ch04_funding_card import funding_card", text)


class PlantedBugs(unittest.TestCase):
    def test_naive_average_detected(self):
        cs = [w.card_from_dict(p) for p in FX["required_investigation_1"]["plans"]]
        self.assertNotEqual(w.naive_average_ratio(cs), w.aggregate(cs).ratio)

    def test_coerce_zero_to_100_detected(self):
        self.assertEqual(w.fmt_pct(w.coerce_zero_denominator_to_100("0.4", "0")), "100.00%")
        self.assertEqual(w.fmt_pct(w.coerce_zero_denominator_to_100("47", None)), "100.00%")
        self.assertEqual(CARDS["MLDB-WU-ZERO"].ratio_display(), "n/a")
        self.assertEqual(CARDS["MSPB-NOOBL"].ratio_display(), "n/a")

    def test_absolute_gap_detected(self):
        self.assertEqual(w.deficit_as_absolute_gap(120, 100), 20)
        self.assertEqual(CARDS["MEDB-OVER"].deficit, 0)
        self.assertEqual(CARDS["MEDB-OVER"].position_display(), "+20.00m")

    def test_planted_bugs_not_used_by_card(self):
        import inspect
        body = inspect.getsource(w.funding_card) + inspect.getsource(w.aggregate) + inspect.getsource(w.classify)
        for name in ("naive_average_ratio", "coerce_zero_denominator_to_100", "deficit_as_absolute_gap"):
            self.assertNotIn(name, body)


class Institutions(unittest.TestCase):
    def test_aurelia_group_ratio_held_and_gross_deficit_converted(self):
        au = FX["aurelia"]
        uk, eu = [w.card_from_dict(p) for p in au["plans"]]
        self.assertEqual((uk.ratio_display(), eu.ratio_display()), ("80.00%", "111.31%"))
        self.assertEqual(w.aggregate([uk, eu]).state, "HELD_MIXED_CURRENCY")
        eur = w.convert(uk.deficit, au["fx"]["rate"], "base_to_quote")
        self.assertEqual(w.fmt_amount(eur, "m", False), au["expected"]["uk_deficit_eur"])
        self.assertEqual(w.convert(eur, au["fx"]["rate"], "quote_to_base"), uk.deficit)

    def test_converted_mixed_ratio_depends_on_rate_but_not_on_currency(self):
        def mixed(rate, to_eur):
            r = Fraction(rate)
            if to_eur:
                return (40 * r + Fraction(728, 10)) / (50 * r + Fraction(654, 10))
            return (40 + Fraction(728, 10) / r) / (50 + Fraction(654, 10) / r)
        self.assertEqual(mixed("1.17", True), mixed("1.17", False))
        self.assertEqual(w.fmt_pct(mixed("1.17", True)), "96.53%")
        self.assertNotEqual(mixed("1.10", True), mixed("1.17", True))

    def test_single_plan_ratio_is_fx_invariant(self):
        a, o, r = Fraction(728, 10), Fraction(654, 10), Fraction(117, 100)
        self.assertEqual((a / r) / (o / r), a / o)

    def test_northbridge_rejected_with_replacement(self):
        c = CARDS["NB-DC"]
        self.assertEqual(c.state, "INAPPLICABLE_DC_PLAN")
        self.assertIn("contribution administration", c.reason)


class FixtureAndCLI(unittest.TestCase):
    def test_version(self):
        self.assertEqual(FX["fixture_version"], "CH4-1.0.0")

    def test_cli_runs(self):
        out = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch04_funding_card/funding_card.py")],
                             capture_output=True, text=True, check=True).stdout
        self.assertIn("87.74%", out)
        self.assertIn("'passed': True", out)
        import re
        self.assertIsNone(re.search(r"\bnan\b|\binf\b", out.lower()))
        self.assertNotIn("100.00%", out.split("[OK] MEDB")[0].split("[UNAVAILABLE_ZERO_DENOMINATOR]")[1])

    def test_pins_ch04_oracle_112_05(self):
        orc = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch04_funding_card/oracle.py")],
                             capture_output=True, text=True, check=True).stdout
        self.assertIn("111.31% -> 112.05%", orc)


if __name__ == "__main__":
    unittest.main()
