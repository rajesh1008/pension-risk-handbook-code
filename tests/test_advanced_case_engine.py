"""Advanced executable case "A better funded plan still misses a cash call" - engine tests (fixtures ADV-1.0.0 and
ADV-2.0.0): validation, calendar and settlement, exact pricing, funded status, LDI calls, the intraday ledger and its
evidence chain, the bridge (closed form against simulation), the best-achievable ladder, counterfactuals and twists."""
import copy
import json
import subprocess
import sys
import unittest
from datetime import date, datetime
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from advanced_case import cash_call as cc  # noqa: E402

E = cc.load()
T = cc.load_teaching()
LED = cc.run_ledger(E)
BR = cc.bridge(E)
FS = cc.funded_status(E)


def ratio(point, basis):
    return cc.pct(next(r["ratio"] for r in FS["rows"] if r["point"] == point and r["basis"] == basis))


class Fixture(unittest.TestCase):
    def test_identity(self):
        self.assertEqual((E["fixture_id"], T["fixture_id"]), ("ADV-2.0.0", "ADV-1.0.0"))
        self.assertEqual((E["_mode"], T["_mode"]), ("PRICED", "DIRECT"))
        self.assertIn("SYNTHETIC", E["synthetic_label"])
        self.assertEqual(E["author"], "Rajesh Ranjan Mahapatra")

    def test_second_fixture_is_distinct_from_ch17(self):
        ch17 = json.loads((ROOT / "code/ch17_liquidity_contributions/fixture_ch17.json").read_text(encoding="utf-8"))
        self.assertNotEqual(E["plan"]["name"], ch17["plan_a"]["name"])
        self.assertNotIn(E["window"][0], [ch17["plan_a"]["stress_week"]["window"][0]])
        self.assertEqual(E["holdings"]["LDI"]["policy"]["cutoff"], "12:00")
        self.assertNotEqual(E["holdings"]["LDI"]["policy"]["cutoff"], ch17["plan_a"]["stress_week"]["call_cutoff"])

    def test_validation_passes(self):
        self.assertEqual(cc.validate(json.loads((ROOT / "code/advanced_case/fixture_adv_2.json").read_text(encoding="utf-8"))), [])

    def test_validation_reports_every_problem(self):
        bad = json.loads((ROOT / "code/advanced_case/fixture_adv_2.json").read_text(encoding="utf-8"))
        bad["trades"][0]["source"] = "PROPERTY"
        bad["obligations"][0]["cutoff"] = "25:00"
        bad["holdings"]["LDI"]["policy"]["target_leverage"] = "4.00"
        probs = cc.validate(bad)
        self.assertEqual(len(probs), 3)
        self.assertTrue(any("gated or encumbered" in p for p in probs))

    def test_validation_refuses_dc(self):
        bad = json.loads((ROOT / "code/advanced_case/fixture_adv_2.json").read_text(encoding="utf-8"))
        bad["plan"]["kind"] = "DC"
        self.assertTrue(any("DC" in p for p in cc.validate(bad)))

    def test_load_raises_fixture_error(self):
        p = ROOT / "code/advanced_case/_tmp_bad.json"
        try:
            p.write_text(json.dumps({"fixture_id": "X"}), encoding="utf-8")
            with self.assertRaises(cc.FixtureError) as cm:
                cc.load(p)
            self.assertGreaterEqual(len(cm.exception.problems), 1)
        finally:
            p.unlink(missing_ok=True)

    def test_duplicate_trade_id(self):
        bad = json.loads((ROOT / "code/advanced_case/fixture_adv_2.json").read_text(encoding="utf-8"))
        bad["trades"].append(dict(bad["trades"][0]))
        self.assertTrue(any("duplicate trade id" in p for p in cc.validate(bad)))

    def test_teaching_tie(self):
        self.assertEqual(cc.teaching_tie(T), {"ok": True, "mismatches": {}, "fields": 7})


class Calendar(unittest.TestCase):
    def setUp(self):
        self.cal = cc.calendar(E)
        self.wk = cc.calendar(E, cc.method_for(("d",)))

    def test_bank_holiday(self):
        self.assertFalse(self.cal.is_bd(date(2026, 5, 4)))
        self.assertTrue(self.wk.is_bd(date(2026, 5, 4)))

    def test_add_bd_across_holiday(self):
        self.assertEqual(self.cal.add_bd(date(2026, 5, 1), 1), date(2026, 5, 5))
        self.assertEqual(self.wk.add_bd(date(2026, 5, 1), 1), date(2026, 5, 4))

    def test_window_days(self):
        self.assertEqual(len(self.cal.days(date(2026, 4, 29), date(2026, 5, 7))), 6)
        self.assertEqual(len(self.wk.days(date(2026, 4, 29), date(2026, 5, 7))), 7)

    def test_value_points(self):
        got = {t["id"]: cc.value_point(E, t) for t in E["trades"]}
        self.assertEqual(got["T-01"], (date(2026, 4, 30), "10:00"))
        self.assertEqual(got["T-02"], (date(2026, 4, 30), "14:00"))
        self.assertEqual(got["T-03"], (date(2026, 5, 6), "10:00"))
        self.assertEqual(got["T-04"], (date(2026, 5, 6), "10:00"))

    def test_mmf_dealing_cutoff(self):
        t = dict(E["trades"][1], time="11:00")
        self.assertEqual(cc.value_point(E, t), (date(2026, 4, 29), "14:00"))
        t = dict(E["trades"][1], time="11:01")
        self.assertEqual(cc.value_point(E, t), (date(2026, 4, 30), "14:00"))

    def test_equity_decision_lag(self):
        t = {"source": "EQUITY", "decided": "2026-04-29", "time": "09:30"}
        self.assertEqual(cc.value_point(E, t), (date(2026, 5, 5), "10:00"))

    def test_bug_a_trade_date(self):
        self.assertEqual(cc.value_point(E, E["trades"][0], cc.method_for(("a",))), (date(2026, 4, 29), "09:30"))

    def test_bug_d_weekdays(self):
        self.assertEqual(cc.value_point(E, E["trades"][3], cc.method_for(("d",))), (date(2026, 5, 5), "10:00"))


class Valuation(unittest.TestCase):
    def test_base_holdings(self):
        v = cc.valuation(E, 0)
        self.assertEqual(cc.money(v["gilt"]), "36,202,582.28")
        self.assertEqual(cc.money(v["credit"]), "61,054,488.66")
        self.assertEqual(cc.money(v["ldi_pv"]), "211,110,537.50")
        self.assertEqual(cc.money(v["ldi_nav"]), "71,110,537.50")
        self.assertEqual(cc.money(v["assets"]), "504,367,608.44")

    def test_base_liabilities(self):
        v = cc.valuation(E, 0)
        self.assertEqual(cc.money(v["liabilities"]["TECHNICAL_PROVISIONS"]), "553,493,522.34")
        self.assertEqual(cc.money(v["liabilities"]["ACCOUNTING_IAS19"]), "514,425,063.99")

    def test_zcb_exact(self):
        self.assertEqual(cc.q2(cc.zcb("1000000", "0.05", 2)), D("907029.48"))

    def test_spread_identity(self):
        self.assertEqual(cc.q2(cc.valuation(E, 60)["liabilities"]["TECHNICAL_PROVISIONS"]), cc.q2(cc.valuation(E, 0)["liabilities"]["ACCOUNTING_IAS19"]))

    def test_worst(self):
        v = cc.valuation(E, 140)
        self.assertEqual(cc.money(v["assets"]), "444,226,814.81")
        self.assertEqual(cc.money(v["ldi_pv"]), "161,694,904.39")

    def test_direct_mode_has_no_valuation(self):
        with self.assertRaises(cc.AdvancedCaseError):
            cc.valuation(T, 0)

    def test_hedge_ratio(self):
        self.assertEqual(cc.pct(cc.hedge_ratio(E) * 100, 2), "70.92%")
        self.assertLess(cc.hedge_ratio(E) * 100, D("91.1244"))


class FundedStatus(unittest.TestCase):
    def test_base(self):
        self.assertEqual(ratio("base", "TECHNICAL_PROVISIONS"), "91.1244%")
        self.assertEqual(ratio("base", "ACCOUNTING_IAS19"), "98.0449%")

    def test_path(self):
        self.assertEqual([ratio(p, "TECHNICAL_PROVISIONS") for p in ("2026-04-29", "2026-04-30", "2026-05-05")], ["92.6677%", "93.6071%", "94.8603%"])
        self.assertEqual([ratio(p, "ACCOUNTING_IAS19") for p in ("2026-04-29", "2026-04-30", "2026-05-05")], ["99.4704%", "100.3459%", "101.5223%"])

    def test_improved_on_every_basis(self):
        self.assertEqual(FS["improved"], {"TECHNICAL_PROVISIONS": True, "ACCOUNTING_IAS19": True})
        self.assertEqual({k: str(cc.q4(v)) for k, v in FS["change_pp"].items()}, {"TECHNICAL_PROVISIONS": "3.7359", "ACCOUNTING_IAS19": "3.4774"})

    def test_every_row_labelled(self):
        self.assertTrue(all(r["basis"] in ("TECHNICAL_PROVISIONS", "ACCOUNTING_IAS19") for r in FS["rows"]))
        self.assertEqual(len(FS["rows"]), 8)

    def test_ias19_crosses_100(self):
        ias = [r for r in FS["rows"] if r["basis"] == "ACCOUNTING_IAS19"]
        self.assertLess(ias[0]["surplus"], 0)
        self.assertGreater(ias[-1]["surplus"], 0)
        self.assertEqual(cc.money(ias[-1]["surplus"]), "6,661,251.68")

    def test_teaching_ratios(self):
        f = cc.funded_status(T)
        self.assertEqual([cc.pct(r["ratio"], 2) for r in f["rows"]], ["95.00%", "97.87%"])
        self.assertEqual(str(cc.q2(f["change_pp"]["TECHNICAL_PROVISIONS"])), "2.87")


class Calls(unittest.TestCase):
    def test_amounts(self):
        self.assertEqual([(c["id"], cc.money(c["amount"])) for c in cc.calls(E)],
                         [("CALL-2026-04-29", "9,687,681.04"), ("CALL-2026-04-30", "8,398,440.71"), ("CALL-2026-05-05", "9,971,252.13")])

    def test_leverage(self):
        cs = cc.calls(E)
        self.assertEqual([str(cc.q4(c["leverage_before"])) for c in cs], ["3.9028", "3.8461", "4.0646"])
        for c in cs:
            self.assertGreater(c["leverage_before"], D("3.75"))
            self.assertAlmostEqual(float(c["leverage_after"]), 3.25, places=6)

    def test_calls_to_date_feed_nav(self):
        cs = cc.calls(E)
        self.assertEqual(cc.money(cs[1]["nav_before"]), "45,785,505.18")
        self.assertEqual(cc.money(cs[-1]["called_to_date"]), "28,057,373.88")

    def test_no_call_below_maximum(self):
        c = copy.deepcopy(E)
        c["holdings"]["LDI"]["policy"]["max_leverage"] = "9.00"
        self.assertEqual(cc.calls(c), [])

    def test_teaching_call(self):
        self.assertEqual([(c["id"], str(c["amount"])) for c in cc.calls(T)], [("CALL", "5")])


class Ledger(unittest.TestCase):
    def test_misses(self):
        self.assertEqual(LED["status"], "MISSED_CUTOFF")
        self.assertEqual([(m["id"], cc.money(m["shortfall"])) for m in LED["misses"]],
                         [("CALL-2026-04-29", "3,487,681.04"), ("CALL-2026-05-05", "2,957,373.88")])
        self.assertEqual(cc.money(LED["total_shortfall"]), "6,445,054.92")

    def test_cures(self):
        self.assertEqual([(c["id"], c["cured"], str(cc.q2(c["hours"]))) for c in LED["cures"]],
                         [("CALL-2026-04-29", datetime(2026, 4, 30, 10, 0), "22.00"), ("CALL-2026-05-05", datetime(2026, 5, 6, 10, 0), "22.00")])

    def test_closing_and_overdue(self):
        self.assertEqual(cc.money(LED["closing"]), "25,292,626.12")
        self.assertEqual(LED["overdue"], 0)

    def test_conservation(self):
        ins = sum((x["amount"] for x in LED["events"]["inflows"]), D(0))
        outs = sum((x["amount"] for x in LED["events"]["obligations"]), D(0))
        self.assertEqual(cc.q2(LED["opening"] + ins - outs), cc.q2(LED["closing"]))

    def test_balance_never_negative(self):
        self.assertTrue(all(D(e["balance"]) >= 0 for e in LED["log"]))

    def test_payroll_paid(self):
        self.assertIn(("PAYROLL-2026-04", "paid in full"), [(e["id"], e["note"]) for e in LED["log"]])

    def test_inflow_before_obligation_at_same_time(self):
        rows = [(e["date"], e["time"], e["id"]) for e in LED["log"] if e["date"] == "2026-05-06" and e["time"] == "10:00"]
        self.assertEqual(rows[0][2], "T-03")

    def test_chain(self):
        self.assertEqual((LED["head"][:16], len(LED["log"])), ("40cab9070c7ce8af", 12))
        prev = "0" * 64
        for e in LED["log"]:
            self.assertEqual(e["prev"], prev)
            prev = e["hash"]

    def test_chain_detects_tamper(self):
        import hashlib
        log = copy.deepcopy(LED["log"])
        log[3]["amount"] = "1.00"
        body = {k: v for k, v in log[3].items() if k != "hash"}
        self.assertNotEqual(hashlib.sha256(cc.canon(body).encode()).hexdigest(), log[3]["hash"])

    def test_facility(self):
        r = cc.run_ledger(E, facility=D("3487681.04"))
        self.assertEqual((r["status"], cc.money(r["drawn"])), ("MET", "3,487,681.04"))
        r = cc.run_ledger(E, facility=D("1000000"))
        self.assertEqual([(m["id"], cc.money(m["shortfall"])) for m in r["misses"]], [("CALL-2026-04-29", "2,487,681.04"), ("CALL-2026-05-05", "1,957,373.88")])

    def test_teaching_ledger(self):
        r = cc.run_ledger(T)
        self.assertEqual([(m["id"], str(cc.q2(m["shortfall"]))) for m in r["misses"]], [("CALL", "3.00")])
        self.assertEqual((str(cc.q2(r["closing"])), str(cc.q2(r["cures"][0]["hours"]))), ("1.00", "20.00"))

    def test_teaching_matches_ch17_engine(self):
        from ch17_liquidity_contributions import liquidity_contributions as lc
        a = lc.advanced_case(lc.load())
        r = cc.run_ledger(T)
        self.assertEqual((cc.q2(a["shortfall"]), cc.q2(a["closing_next_day"]), cc.q2(a["bridge"])), (cc.q2(r["misses"][0]["shortfall"]), cc.q2(r["closing"]), cc.q2(cc.bridge(T)["required"])))


class Bridge(unittest.TestCase):
    def test_bridge(self):
        self.assertEqual((cc.money(BR["required"]), BR["id"], cc.money(BR["min_opening_cash"])), ("3,487,681.04", "CALL-2026-04-29", "9,687,681.04"))

    def test_bridge_is_not_total(self):
        self.assertLess(BR["required"], LED["total_shortfall"])

    def test_gaps(self):
        self.assertEqual([(g["id"], cc.money(g["gap"])) for g in BR["gaps"]][-2], ("CALL-2026-05-05", "2,957,373.88"))

    def test_max_unpaid(self):
        self.assertEqual(cc.q2(cc.max_unpaid(LED)), cc.q2(BR["required"]))

    def test_minimality(self):
        self.assertTrue(cc.run_ledger(E, facility=BR["required"] - D("0.01"))["misses"])

    def test_ladder(self):
        lad = cc.ladder(E)
        self.assertEqual((cc.money(lad["best_case_bridge"]), cc.money(lad["buffer"])), ("3,487,681.04", "380,876,677.75"))
        self.assertEqual([s["source"] for s in lad["sources"]], ["T1", "MMF", "GILT", "CREDIT", "EQUITY"])
        self.assertEqual(cc.money(lad["rows"][0]["available"]), "6,200,000.00")

    def test_ladder_bug_b(self):
        lad = cc.ladder(E, cc.method_for(("b",)))
        self.assertEqual((cc.money(lad["buffer"]), lad["best_case_bridge"]), ("580,571,582.14", D(0)))

    def test_no_sale_meets_the_first_call(self):
        self.assertEqual(cc.ladder(E)["best_case_bridge"], BR["required"])


class Counterfactuals(unittest.TestCase):
    CF = cc.counterfactuals(E)

    def test_mmf_earlier(self):
        self.assertEqual(self.CF["MMF_BEFORE_DEALING_CUTOFF"]["misses"], self.CF["AS_EXECUTED"]["misses"])

    def test_sponsor_on_promise(self):
        self.assertEqual(self.CF["SPONSOR_ON_PROMISE"]["misses"], [("CALL-2026-04-29", D("3487681.04"))])

    def test_facility_and_prepositioned(self):
        self.assertEqual(self.CF["FACILITY_EQUAL_TO_BRIDGE"]["status"], "MET")
        self.assertEqual(self.CF["PREPOSITIONED_CASH"]["status"], "MET")
        self.assertEqual(str(self.CF["PREPOSITIONED_CASH"]["closing"]), "28780307.16")

    def test_terms(self):
        self.assertEqual(self.CF["CALL_TERMS_T_PLUS_2"]["status"], "MET")

    def test_twists(self):
        tw = cc.twists(E)
        self.assertEqual(str(tw["Z1_GILT_T_PLUS_2"]["bridge"]), "11886121.75")
        self.assertEqual(len(tw["Z1_GILT_T_PLUS_2"]["misses"]), 4)
        self.assertEqual(str(tw["Z2_CUTOFF_0945"]["total_shortfall"]), "14843495.63")
        self.assertEqual(tw["Z3_MMF_SUSPENDED"]["misses"][1], ("PAYROLL-2026-04", D("2786121.75")))
        self.assertEqual(str(tw["Z3_MMF_SUSPENDED"]["bridge"]), "12757373.88")

    def test_variant_does_not_mutate(self):
        before = json.dumps(E, sort_keys=True, default=str)
        cc.variant(E, mmf_suspended=True, call_cutoff="09:00", settlement={"GILT": 3})
        self.assertEqual(before, json.dumps(E, sort_keys=True, default=str))

    def test_oversold_detected(self):
        c = cc.variant(E)
        c["trades"][0]["proceeds"] = "40000000.00"
        self.assertTrue(cc.capacity_check(c)[0].startswith("OVERSOLD GILT"))


class Cli(unittest.TestCase):
    def test_main(self):
        r = subprocess.run([sys.executable, str(ROOT / "code/advanced_case/cash_call.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("bridge   3,487,681.04", r.stdout)
        self.assertIn("acceptance 2 accepted, 14 refused; naive false accepts 12", r.stdout)

    def test_main_teaching_json(self):
        r = subprocess.run([sys.executable, str(ROOT / "code/advanced_case/cash_call.py"), "--teaching", "--json"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout)["bridge"], "3.00")

    def test_fingerprint(self):
        self.assertEqual(cc.fingerprint(E), "0fddb48f4336e74b")


if __name__ == "__main__":
    unittest.main()
