"""Chapter 17 tests: liquidity and contributions (fixture CH17-1.0.0)."""
import json
import random
import subprocess
import sys
import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from ch14_hedge_effectiveness import hedge_effectiveness as he  # noqa: E402
from ch16_accounting_presentation import accounting_worksheet as aw  # noqa: E402
from ch17_liquidity_contributions import liquidity_contributions as lc  # noqa: E402
from ch17_liquidity_contributions import oracle as orc  # noqa: E402

CTX = lc.load()
EXP = orc.expected()
SW = lc.stress_week(CTX)
AC = lc.acceptance_challenge(CTX)
ROWS = {r["id"]: r for r in AC["rows"]}
C = D("0.01")


def close(a, b, tol=D("0.005")):
    return abs(D(a) - D(b)) <= tol


class FixtureTests(unittest.TestCase):
    def test_fixture_id_and_labels(self):
        self.assertEqual(CTX["fixture_id"], "CH17-1.0.0")
        self.assertIn("SYNTHETIC", CTX["synthetic_label"])
        for k in ("CH11-1.0.0", "CH13-1.0.0", "CH14-1.0.0", "CH16-1.0.0"):
            self.assertIn(k, CTX["consumes"])

    def test_fixture_regenerates_identically(self):
        p = ROOT / "code/ch17_liquidity_contributions/fixture_ch17.json"
        before = p.read_bytes()
        subprocess.run([sys.executable, str(ROOT / "planning/_make_fixture_ch17.py")], check=True, capture_output=True)
        self.assertEqual(before, p.read_bytes())

    def test_ties_to_live_engines(self):
        t = lc.check_ties(CTX)
        self.assertEqual(D(t["ias19_assets"]), D("4650000.00"))
        self.assertEqual(D(t["ch14_call_100bp"]), D("171627.41"))
        self.assertEqual(D(t["ch14_call_250bp"]), D("277176.46"))
        self.assertEqual(D(t["mldb_pv"]), D("88175.38"))

    def test_tie_failure_is_detected(self):
        bad = json.loads(lc.FIXTURE.read_text(encoding="utf-8"))
        bad["plan_a"]["pinned"]["ch14_call_100bp"] = "171627.42"
        ctx = dict(bad, c14=CTX["c14"], c16=CTX["c16"])
        with self.assertRaises(lc.FixtureTieError):
            lc.check_ties(ctx)

    def test_cash_flows_reconcile_to_chapter_16(self):
        f = CTX["plan_a"]["fy2025_26_cash"]
        self.assertEqual(D(f["pensions"]) + D(f["transfer_out"]), D("216300"))
        self.assertEqual(D(f["employer_regular"]) + D(f["employer_deficit"]), D("446000"))
        self.assertEqual(D(CTX["plan_a"]["payroll"]["monthly"]) * 12, D("171300"))
        self.assertEqual(D(CTX["plan_a"]["tiers"]["T4"]["value"]), D("529700.00"))


class CalendarTests(unittest.TestCase):
    def test_holidays(self):
        for x in ("2026-04-03", "2026-04-06", "2026-05-04", "2026-12-28"):
            self.assertFalse(lc.is_bd(CTX, date.fromisoformat(x)))
        self.assertTrue(lc.is_bd(CTX, date(2026, 5, 1)))
        self.assertFalse(lc.is_bd(CTX, date(2026, 5, 1), ("GB", "TARGET")))

    def test_settlement_lags_match_chapter_14_days(self):
        days = {w["source"]: w["days"] for w in CTX["c14"].fx["plan_a"]["waterfall"]}
        self.assertEqual(lc.lag_days(CTX, "CASH"), days["cash"])
        self.assertEqual(lc.lag_days(CTX, "GILT"), days["physical gilts"])
        self.assertEqual(lc.lag_days(CTX, "CREDIT"), days["credit"])
        self.assertEqual(lc.lag_days(CTX, "EQUITY"), days["equities"])

    def test_value_dates(self):
        mon = date(2026, 10, 26)
        self.assertEqual(lc.value_date(CTX, mon, "GILT"), date(2026, 10, 27))
        self.assertEqual(lc.value_date(CTX, mon, "CREDIT"), date(2026, 10, 28))
        self.assertEqual(lc.value_date(CTX, mon, "EQUITY"), date(2026, 10, 29))
        self.assertEqual(lc.value_date(CTX, date(2026, 4, 2), "GILT"), date(2026, 4, 7))  # across Easter

    def test_add_bd_against_oracle_every_day(self):
        d0 = date(2026, 1, 2)
        for k in range(0, 360, 3):
            day = date.fromordinal(d0.toordinal() + k)
            for n in (0, 1, 2, 3):
                self.assertEqual(lc.add_bd(CTX, day, n), orc.shift(day, n), (day, n))
                self.assertEqual(lc.add_bd(CTX, day, n, ("GB", "TARGET")), orc.shift(day, n, ("GB", "TARGET")))

    def test_adjust_and_between(self):
        self.assertEqual(lc.adjust(CTX, date(2026, 10, 31), "preceding"), date(2026, 10, 30))
        self.assertEqual(lc.adjust(CTX, date(2026, 11, 15), "following"), date(2026, 11, 16))
        self.assertEqual(lc.bd_between(CTX, date(2026, 5, 5), date(2026, 5, 6)), 1)
        self.assertEqual(lc.bd_between(CTX, date(2026, 5, 6), date(2026, 5, 5)), -1)
        self.assertEqual(lc.bd_between(CTX, date(2026, 5, 6), date(2026, 5, 6)), 0)

    def test_fx_spot_three_views(self):
        t = date(2026, 4, 30)
        self.assertEqual(lc.fx_spot(CTX, t, "WEEKDAYS"), date(2026, 5, 4))
        self.assertEqual(lc.fx_spot(CTX, t, "GB_ONLY"), date(2026, 5, 5))
        self.assertEqual(lc.fx_spot(CTX, t, "JOINT"), date(2026, 5, 6))
        a = EXP["aurelia"]
        self.assertEqual((a["weekdays"], a["gb"], a["joint"]), (date(2026, 5, 4), date(2026, 5, 5), date(2026, 5, 6)))


class TierTests(unittest.TestCase):
    def test_tier1_is_chapter_14_cash(self):
        self.assertEqual(lc.tier_values(CTX, 0)["t1"], D("127000"))

    def test_tiers_tie_to_chapter_14_waterfall(self):
        for bp in (100, 250):
            wf = he.waterfall(CTX["c14"], bp)
            tv = lc.tier_values(CTX, bp)
            st = {s["source"]: s["stressed"] for s in wf["steps"]}
            self.assertEqual(lc.q2(tv["t2"]), lc.q2(st["physical gilts"]))
            self.assertEqual(lc.q2(tv["credit"]), lc.q2(st["credit"]))
            self.assertEqual(lc.q2(tv["equity"]), lc.q2(st["equities"]))

    def test_tiers_against_oracle(self):
        for bp in (0, 100, 250):
            a, b = lc.tier_values(CTX, bp), orc.tiers(bp)
            for k1, k2 in (("t2", "t2"), ("credit", "credit"), ("equity", "equity"), ("encumbered", "enc")):
                self.assertTrue(close(a[k1], b[k2]), (bp, k1, a[k1], b[k2]))

    def test_usable_excludes_gated_and_encumbered(self):
        tv = lc.tier_values(CTX, 250)
        self.assertEqual(tv["usable"], tv["t1"] + tv["t2"] + tv["credit"] + tv["equity"])
        self.assertFalse([r for r in tv["rows"] if r["kind"] in ("PRIVATE", "ENCUMBERED") and r["usable"]])

    def test_available_by_horizon_against_oracle(self):
        for n, v in EXP["avail250"].items():
            self.assertTrue(close(lc.usable_by(CTX, 250, n), v), n)

    def test_ch14_reconciliation(self):
        r = lc.ch14_reconciliation(CTX)
        self.assertTrue(r["ties"])
        self.assertEqual(lc.q2(r["ch17_available_5d"]), D("2614070.14"))
        self.assertEqual(r["call"], D("277176.46"))
        self.assertEqual(r["same_day_shortfall"], D("150176.46"))
        self.assertEqual(round(r["coverage_5d"], 4), D("9.4311"))
        self.assertEqual(round(r["coverage_same_day"], 4), D("0.4582"))


class CallTests(unittest.TestCase):
    def test_day_one_equals_recap_call(self):
        self.assertEqual(SW["calls"][0]["call"], lc.q2(he.recap_call(CTX["c14"], 100)["call"]))

    def test_path_calls(self):
        self.assertEqual([c["call"] for c in SW["calls"]], [D("171627.41"), D("0.00"), D("105549.05")])
        self.assertEqual(EXP["calls"], [c["call"] for c in SW["calls"]])

    def test_headroom_along_path(self):
        c = SW["calls"]
        self.assertTrue(close(c[0]["headroom_after"], 450, D("0.00001")))
        self.assertTrue(close(c[1]["headroom_before"], 375, D("0.00001")))
        self.assertTrue(close(c[2]["headroom_before"], 300, D("0.00001")))
        self.assertTrue(close(c[2]["headroom_after"], 450, D("0.00001")))

    def test_path_sum_exceeds_single_shock_call(self):
        self.assertEqual(SW["calls"][0]["call"] + SW["calls"][2]["call"], D("277176.46"))


    def test_path_variants(self):
        v = lc.path_variants(CTX)
        self.assertEqual(v["ALL_AT_ONCE"]["total"], D("277176.46"))
        self.assertEqual(v["TWO_DAYS"]["total"], D("277176.46"))
        self.assertEqual(v["FIFTY_A_DAY"]["total"], D("245860.70"))
        self.assertEqual(v["FIFTY_A_DAY"]["calls"][0][1], D("127575.98"))
        self.assertEqual(v["STOPS_AT_175"]["total"], D("171627.41"))
        self.assertEqual(v["STOPS_AT_175"]["single_shock"], D("228848.92"))
        for k, x in v.items():
            if x["final_day_calls"]:
                self.assertEqual(x["total"], x["single_shock"], k)
            else:
                self.assertNotEqual(x["total"], x["single_shock"], k)


class FundedTests(unittest.TestCase):
    def test_funded_against_oracle(self):
        for bp, key in ((0, "funded0"), (100, "funded100"), (250, "funded250")):
            f = lc.funded(CTX, bp)
            for basis in ("ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS"):
                self.assertTrue(close(f[basis]["surplus"], EXP[key][basis]["surplus"], D("0.01")), (bp, basis))

    def test_base_ties(self):
        f = lc.funded(CTX, 0)
        self.assertEqual(lc.q2(f["ACCOUNTING_IAS19"]["surplus"]), D("340152.41"))
        self.assertEqual(lc.q2(f["TECHNICAL_PROVISIONS"]["surplus"]), D("-134238.86"))

    def test_funding_improves_while_cash_falls_short(self):
        f = lc.funded(CTX, 100)
        self.assertEqual(lc.q2(f["ACCOUNTING_IAS19"]["surplus"]), D("431086.33"))
        self.assertEqual(lc.q2(f["TECHNICAL_PROVISIONS"]["surplus"]), D("74007.92"))
        self.assertGreater(f["TECHNICAL_PROVISIONS"]["ratio"], 100)
        self.assertGreater(SW["same_day_shortfall"], 0)


class LedgerTests(unittest.TestCase):
    def test_partial_payment_and_cure(self):
        r = lc.run_ledger(CTX, date(2026, 10, 26), date(2026, 10, 27), D(2),
                          [{"id": "S", "amount": D(4), "date": date(2026, 10, 27), "time": "10:00"}],
                          [{"id": "C", "amount": D(5), "date": date(2026, 10, 26), "cutoff": "14:00"}])
        self.assertEqual(r["misses"][0]["shortfall"], D(3))
        self.assertEqual(r["cures"][0]["date"], date(2026, 10, 27))
        self.assertEqual(r["closing"], D(1))

    def test_inflow_after_cutoff_does_not_count(self):
        r = lc.run_ledger(CTX, date(2026, 10, 26), date(2026, 10, 26), D(0),
                          [{"id": "S", "amount": D(10), "date": date(2026, 10, 26), "time": "15:30"}],
                          [{"id": "C", "amount": D(10), "date": date(2026, 10, 26), "cutoff": "14:00"}])
        self.assertEqual(r["misses"][0]["shortfall"], D(10))
        self.assertEqual(r["cures"][0]["time"], "15:30")

    def test_facility(self):
        r = lc.run_ledger(CTX, date(2026, 10, 26), date(2026, 10, 26), D(2), [],
                          [{"id": "C", "amount": D(5), "date": date(2026, 10, 26), "cutoff": "14:00"}], facility=D(3))
        self.assertEqual(r["misses"], [])
        self.assertEqual(r["drawn"], D(3))

    def test_closed_form_equivalence_random(self):
        rng = random.Random(17)
        days = [date(2026, 10, 26 + i) for i in range(5)]
        for _ in range(60):
            ins = [{"id": f"I{k}", "amount": D(rng.randint(1, 90)), "date": rng.choice(days), "time": rng.choice(["09:00", "10:00", "12:00", "15:00"])} for k in range(rng.randint(0, 5))]
            obs = [{"id": f"O{k}", "amount": D(rng.randint(1, 90)), "date": rng.choice(days), "cutoff": rng.choice(["10:00", "14:00", "16:00"])} for k in range(rng.randint(1, 5))]
            op = D(rng.randint(0, 60))
            a = lc.run_ledger(CTX, days[0], days[-1], op, ins, obs)
            b = orc.solve(op, [(x["date"], x["time"], x["amount"], x["id"]) for x in ins], [(x["date"], x["cutoff"], x["amount"], x["id"]) for x in obs])
            self.assertEqual(sorted((m["id"], m["shortfall"]) for m in a["misses"]), sorted((m[0], m[2]) for m in b["misses"]))
            self.assertEqual(a["closing"], b["closing"])

    def test_ceil_k(self):
        self.assertEqual(lc.ceil_k(D("44627.41")), D(45000))
        self.assertEqual(lc.ceil_k(D("58902.41")), D(59000))
        self.assertEqual(lc.ceil_k(D(0)), D(0))


class StressWeekTests(unittest.TestCase):
    def test_misses(self):
        self.assertEqual([(m["id"], m["shortfall"]) for m in SW["misses"]],
                         [("CALL-2026-10-26", D("44627.41")), ("CALL-2026-10-29", D("56951.46"))])
        self.assertEqual(SW["same_day_shortfall"], EXP["first"])
        self.assertEqual(SW["total_shortfall"], EXP["total"])
        self.assertEqual([(m["id"], m["shortfall"]) for m in SW["misses"]], [(m[0], m[2]) for m in EXP["misses"]])

    def test_solvent_on_week_but_missed_cutoff(self):
        self.assertTrue(SW["solvent_end_of_week"])
        self.assertEqual(SW["status"], "MISSED_CUTOFF")
        self.assertEqual(SW["closing"], D("48.54"))
        self.assertEqual(SW["end_balance_naive"], EXP["end_naive"])

    def test_sales_are_settlement_aware(self):
        sales = [x for x in SW["inflows"] if x["id"].startswith("SALE")]
        self.assertEqual([(s["trade_date"], s["date"], s["amount"]) for s in sales],
                         [(date(2026, 10, 26), date(2026, 10, 27), D(59000)), (date(2026, 10, 29), date(2026, 10, 30), D(57000))])
        self.assertEqual(SW["sold"]["GILT"], EXP["sold"]["GILT"])

    def test_cures(self):
        self.assertEqual([(c["id"], c["date"], c["time"]) for c in SW["cures"]], EXP["cures"])

    def test_sponsor_cash_is_late(self):
        rp = [x for x in SW["log"] if x["id"] == "RP-2026-EARLY"][0]
        self.assertEqual((rp["date"], rp["time"]), (date(2026, 10, 27), "10:30"))

    def test_normal_terms_meet_every_call(self):
        n = lc.stress_week(CTX, "NORMAL_TERMS")
        self.assertEqual(n["status"], "MET")
        self.assertEqual(n["sold"]["GILT"], D(0))
        self.assertEqual(n["closing"], EXP["normal"]["closing"])

    def test_bridge(self):
        b = lc.bridge_required(CTX)
        self.assertEqual(b["required"], D("56951.46"))
        self.assertTrue(b["covered"])
        self.assertEqual(b["status_with_facility"], "MET")

    def test_min_tier1(self):
        m = lc.min_tier1(CTX)
        self.assertEqual(m["required"], D("243000.00"))
        self.assertEqual(m["extra"], SW["sold"]["GILT"])
        self.assertEqual(lc.stress_week(CTX, opening=m["required"])["closing"], D("48.54"))
        self.assertEqual([(x["id"], x["shortfall"]) for x in lc.stress_week(CTX, opening=m["required"] - 1000)["misses"]],
                         [("CALL-2026-10-29", D("951.46"))])

    def test_payroll_on_monday(self):
        from datetime import date
        s = lc.stress_week(CTX, payroll_date=date(2026, 10, 26))
        self.assertEqual([(m["id"], m["shortfall"]) for m in s["misses"]],
                         [("CALL-2026-10-26", D("44627.41")), ("PAYROLL-2026-10", D("14275.00")), ("CALL-2026-10-29", D("56951.46"))])
        self.assertEqual(s["total_shortfall"], D("115853.87"))
        self.assertEqual(s["closing"], D("48.54"))

    def test_ladder(self):
        L = lc.ladder(CTX)
        r0 = L["rows"][0]
        self.assertEqual(r0["available"], D(127000))
        self.assertEqual(r0["required"], D("171627.41"))
        self.assertEqual(r0["gap"], D("-44627.41"))
        self.assertEqual(round(r0["coverage"], 4), D("0.7400"))
        self.assertEqual(L["rows"][3]["required"], D("291451.46"))
        self.assertEqual(lc.q2(L["rows"][-1]["available"]), D("2614070.14"))
        self.assertTrue(all(r["gap"] > 0 for r in L["rows"][1:]))

    def test_dc_refused(self):
        for fn in (lc.collateral_for, lc.recovery_for):
            with self.assertRaises(lc.InapplicableDCPlanError) as cm:
                fn(CTX, "NB-DC")
            self.assertEqual(cm.exception.code, "INAPPLICABLE_DC_PLAN")


class BugTests(unittest.TestCase):
    def test_bug_a(self):
        b = lc.bug_a_unsettled_as_cash(CTX)
        self.assertEqual(b["reported_status"], "MET")
        self.assertEqual(b["hidden"], D("44627.41"))
        self.assertEqual(b["reported_total"], D(0))
        self.assertEqual(EXP["bug_a"]["total"], D(0))

    def test_bug_b(self):
        b = lc.bug_b_buffer(CTX)
        self.assertEqual(lc.q2(b["overstatement"]), D("1169462.67"))
        self.assertEqual(b["gated"], D("529700.00"))
        self.assertTrue(close(b["reported_buffer"], EXP["buffer_bug_b"]))
        self.assertEqual(round(b["reported_coverage"], 2), D("13.65"))
        self.assertEqual(round(b["correct_coverage"], 2), D("9.43"))

    def test_bug_c(self):
        b = lc.bug_c_contributions_on_time(CTX)
        self.assertEqual(b["reported_shortfall"], D(0))
        self.assertEqual(b["hidden"], D("44627.41"))
        self.assertEqual(b["reported_total"], EXP["bug_c"]["total"])
        self.assertEqual(b["reported_total"], D("104951.46"))
        self.assertEqual(b["realised_total"], EXP["bug_c_realised"]["total"])
        self.assertEqual(b["aurelia_reported"], "ON_TIME")
        self.assertEqual(b["aurelia_true"], "LATE")
        self.assertEqual(lc.q2(b["mldb_pv_hidden"]), D("1304.98"))


class ProfileTests(unittest.TestCase):
    def test_totals(self):
        t = lc.maturity_profile(CTX)["totals"]
        e = EXP["profile"]
        self.assertEqual(t["contributions"], e["contributions"])
        self.assertEqual(t["income"], e["income"])
        self.assertEqual(t["pensions"], D("171300.00"))
        self.assertEqual(t["net_before_income"], e["net_before_income"])
        self.assertEqual(t["net"], D("72644.00"))

    def test_rows_foot(self):
        mp = lc.maturity_profile(CTX)
        self.assertEqual(len(mp["rows"]), 12)
        self.assertEqual(sum((r["net"] for r in mp["rows"]), D(0)), mp["totals"]["net"])
        self.assertEqual(mp["rows"][0]["contributions"], D(10500))
        self.assertEqual(mp["rows"][6]["contributions"], D(59000))
        self.assertEqual(mp["closing"], EXP["profile"]["closing"])
        self.assertEqual(mp["misses"], [])

    def test_stress_opening_is_conservative(self):
        mp = lc.maturity_profile(CTX)
        self.assertEqual(mp["tier1_stress_morning_base"], D("136000.00"))
        self.assertEqual(EXP["profile"]["tier1_morning"], D("136000.00"))

    def test_fy2025_26(self):
        r = lc.fy2025_26_reconciliation(CTX)
        self.assertEqual(r["benefits"], D("216300"))
        self.assertEqual(r["net"], D("241700"))
        self.assertEqual(r["net_excl_deficit"], D("-108300"))
        self.assertEqual(EXP["fy2526"]["ex_both"], r["net_excl_deficit_and_transfer"])


class RecoveryTests(unittest.TestCase):
    def test_plan_a(self):
        t = lc.recovery_tracker(CTX)
        self.assertTrue(close(t["plan_a_pv"], EXP["recovery"]["plan_a_pv"], D("0.0000001")))
        self.assertEqual(lc.q2(t["plan_a_pv"]), D("135165.01"))
        self.assertGreater(t["plan_a_cover"], 1)
        self.assertEqual(t["plan_a_status"], "PENDING")

    def test_mldb_base_ties_to_chapter_16(self):
        t = lc.recovery_tracker(CTX)
        self.assertEqual(lc.q2(t["mldb_pv"]), lc.q2(aw.pv_committed(CTX["c16"])))
        self.assertTrue(close(t["mldb_pv"], EXP["recovery"]["mldb_base"], D("0.0000001")))

    def test_mldb_stress(self):
        t = lc.recovery_tracker(CTX, stress=True)
        self.assertEqual(lc.q2(t["mldb_pv"]), D("86870.40"))
        self.assertTrue(close(t["mldb_pv"], EXP["recovery"]["mldb_stress"], D("0.0000001")))
        self.assertEqual(t["status"], "SCHEDULE_REVISION_REQUIRED")
        self.assertEqual(round(t["unrevised_ratio"], 4), D("1.1767"))
        self.assertEqual(round(t["ratio"], 4), D("0.9633"))

    def test_base_affordable(self):
        t = lc.recovery_tracker(CTX)
        self.assertEqual(t["status"], "AFFORDABLE")
        self.assertEqual(t["required"], D(176500))
        self.assertTrue(close(t["ratio"], EXP["recovery"]["ratio_base"], D("0.0000001")))

    def test_deferral_consequences(self):
        c = lc.deferral_consequences(CTX)
        self.assertEqual(c["revise_by"], date(2026, 9, 30))
        self.assertIn("S228", c["if_not_revised"])
        self.assertIn("227(5)", c["revision_requires"])

    def test_mldb_ladder(self):
        for st in (False, True):
            m = lc.mldb_ladder(CTX, st)
            self.assertEqual(m["misses"], [])
            for s in m["sales"]:
                self.assertEqual(s["date"], lc.value_date(CTX, s["trade_date"], "GILT"))
        self.assertEqual(lc.mldb_ladder(CTX, True)["net_before_income"], D("-28500.00"))
        self.assertEqual(lc.mldb_ladder(CTX)["income"], D("36406.76"))


class InstitutionTests(unittest.TestCase):
    def test_aurelia(self):
        a = lc.aurelia_sweep(CTX)
        self.assertEqual(a["status"], "LATE")
        self.assertEqual(a["naive_status"], "ON_TIME")
        self.assertEqual(a["late_bd"], 1)
        self.assertEqual(a["latest_trade"], date(2026, 4, 29))
        self.assertEqual(a["eur"], D("143750.00"))
        self.assertEqual(a["eur"], EXP["aurelia"]["eur"])

    def test_northbridge_deadlines(self):
        nb = lc.northbridge_schedule(CTX)
        for r in nb["rows"]:
            self.assertEqual(r["deadline"], EXP["northbridge"]["deadlines"][r["month"]])
        self.assertEqual([r["month"] for r in nb["late"]], ["2026-10"])
        self.assertEqual(nb["late"][0]["late_days"], EXP["northbridge"]["incident_late"])
        self.assertEqual(nb["rows"][0]["status"], "ON_TIME")
        self.assertEqual(nb["annual_fy2026_27"], D("1284000.00"))
        self.assertEqual(nb["rows"][0]["member_part"], EXP["northbridge"]["member_part"])

    def test_northbridge_practical_deadline(self):
        r = [x for x in lc.northbridge_schedule(CTX)["rows"] if x["month"] == "2026-10"][0]
        self.assertEqual(r["practical"], date(2026, 11, 20))
        self.assertEqual(r["deadline"], date(2026, 11, 22))

    def test_advanced_case(self):
        a = lc.advanced_case(CTX)
        self.assertEqual(round(a["ratio_after"], 2), D("97.87"))
        self.assertEqual(a["shortfall"], D(3))
        self.assertEqual(a["closing_next_day"], D(1))
        self.assertEqual(EXP["advanced"]["shortfall"], D(3))


class AcceptanceTests(unittest.TestCase):
    def test_passed(self):
        self.assertTrue(AC["passed"])
        self.assertEqual(AC["accepted"], ["P02", "P03", "P05"])

    def test_each_refusal_matches_oracle(self):
        for r in AC["rows"]:
            self.assertEqual(r["code"], orc.classify(r), r["id"])

    def test_all_codes_raised(self):
        self.assertEqual(set(AC["codes"]), set(lc.REFUSAL_CODES))

    def test_naive_views(self):
        self.assertEqual(AC["naive_accepts_bad"], ["P11"])
        self.assertEqual(AC["hidden_by_view"], ["P06", "P07", "P08", "P09", "P10"])

    def test_headline_panels(self):
        self.assertEqual(ROWS["P02"]["shortfall"], D("44627.41"))
        self.assertEqual(lc.q2(ROWS["P03"]["funded"]), D("74007.92"))
        self.assertEqual(ROWS["P05"]["shortfall"], D("150176.46"))
        self.assertEqual(ROWS["P15"]["code"], "INAPPLICABLE_DC_PLAN")


class CliTests(unittest.TestCase):
    def test_main_runs(self):
        out = subprocess.run([sys.executable, str(ROOT / "code/ch17_liquidity_contributions/liquidity_contributions.py")],
                             check=True, capture_output=True, text=True).stdout
        self.assertIn("Acceptance: 15 panels (3 accepted: P02, P03, P05; 12 refused)", out)

    def test_fingerprint_stable(self):
        self.assertEqual(lc.fingerprint(CTX), lc.fingerprint(CTX))
        self.assertEqual(len(lc.fingerprint(CTX)), 16)


if __name__ == "__main__":
    unittest.main()
