"""Chapter 25 (operating controls): revision ledger, restate/rebase rules and authority, retained originals, registry and
change control, feed monitoring and staleness, drift, escalation, circuit breakers and fallback, kill switch, overrides,
retention, hash-chained audit log, acceptance challenge, Applied Examination 5 cycle runner, planted bugs and oracle."""
import json
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch25_operating_controls import operating_controls as oc  # noqa: E402
from ch25_operating_controls import oracle  # noqa: E402

CTX = oc.load()
AC = oc.acceptance_challenge(CTX)
ROWS = {r["id"]: r for r in AC["rows"]}
LED = {r["rev_id"]: r for r in oc.ledger(CTX)}
CRS = {c["cr_id"]: c for c in oc.change_register(CTX)}
MON = oc.monitor_all(CTX)
EX = oc.exam_cycles(CTX)
BUGS = oc.bug_effects(CTX)


class Fixture(unittest.TestCase):
    def test_id_and_label(self):
        self.assertEqual(CTX["fixture_id"], "CH25-1.0.0")
        self.assertTrue(CTX["synthetic_label"].startswith("SYNTHETIC"))

    def test_consumes_live_fingerprints(self):
        self.assertEqual(CTX["consumes"], {"CH24": "eee5fda31ccd40b5", "CH20": "3662351c9593d32c"})

    def test_counts(self):
        self.assertEqual((len(CTX["files"]), len(CTX["revisions"]), len(CTX["changes"]), len(CTX["feeds"]), len(CTX["candidates"])), (5, 11, 10, 6, 24))

    def test_records_carried_from_ch24(self):
        self.assertEqual(len(CTX["records"]), 80)
        self.assertEqual(CTX["_rec"]["PA.L.TECHNICAL_PROVISIONS.V1"]["value"], "4801512.30")

    def test_file_hashes(self):
        for f in CTX["files"]:
            self.assertEqual(oc.sha(f["content"]), f["sha256"], f["file_id"])

    def test_file_totals(self):
        t = {f["file_id"]: f["total"] for f in CTX["files"]}
        self.assertEqual(t, {"AF-PA-TP-2026-03-31-v1": "4801512.30", "AF-PA-TP-2026-03-31-v2": "4784238.86", "AF-PA-TP-2026-03-31-v3": "4762598.86",
                             "AF-MLDB-TP-2026-03-31-v1": "915402.18", "AF-MLDB-TP-2026-03-31-v2": "911833.76"})

    def test_business_days(self):
        self.assertEqual(oc.bdays_after(CTX, "2026-06-16", "2026-06-23"), 5)
        self.assertEqual(oc.next_bday(CTX, "2026-08-28"), "2026-09-01")  # summer bank holiday 31 August
        self.assertEqual(oc.prev_bday(CTX, "2026-06-22"), "2026-06-19")


class Ledger(unittest.TestCase):
    def test_all_clean(self):
        self.assertTrue(all(not r["codes"] for r in LED.values()))

    def test_decisions(self):
        self.assertEqual({k: v["decision"] for k, v in LED.items()}, {
            "REV-01": "REPLACE_BEFORE_ISSUE", "REV-02": "REPLACE_BEFORE_ISSUE", "REV-03": "RESTATE", "REV-04": "SUPERSEDE_PROVISIONAL",
            "REV-05": "REBASE", "REV-06": "RESTATE", "REV-07": "REBASE", "REV-08": "CORRECT_TEXT", "REV-09": "NO_RESTATEMENT",
            "REV-10": "RESTATE", "REV-11": "NO_RESTATEMENT"})

    def test_chain_links(self):
        rows = oc.ledger(CTX)
        self.assertEqual(rows[0]["prev"], "0" * 64)
        for a, b in zip(rows, rows[1:]):
            self.assertEqual(b["prev"], a["hash"])

    def test_received_order(self):
        rows = oc.ledger(CTX)
        self.assertEqual([r["received"] for r in rows], sorted(r["received"] for r in rows))

    def test_required_roles_rev06(self):
        self.assertEqual(LED["REV-06"]["required_roles"], [["TRUSTEE_CHAIR_PLAN_A", "TRUSTEE_CHAIR_MLDB"], ["SCHEME_ACTUARY"]])

    def test_required_roles_rev07_employer(self):
        self.assertEqual(LED["REV-07"]["required_roles"], [["TRUSTEE_CHAIR_PLAN_A", "TRUSTEE_CHAIR_MLDB"], ["EMPLOYER_FINANCE_DIRECTOR"]])

    def test_immaterial_error_not_restated(self):
        r = CTX["_rev"]["REV-09"]
        self.assertEqual(oc.expected_decision(r), "NO_RESTATEMENT")
        self.assertLess(abs(D(r["effect"])), D(r["materiality_threshold"]))

    def test_rev05_estimates(self):
        r = CTX["_rev"]["REV-05"]
        self.assertEqual(r["original"]["estimate"]["discount"], ["7.222297", "6.296658", "8.343385"])
        self.assertEqual(r["corrected"]["estimate"]["discount"], ["7.212293", "6.296658", "8.320335"])
        self.assertEqual((r["original"]["estimate"]["margin_pp"], r["corrected"]["estimate"]["margin_pp"]), ("0.395035", "0.418085"))
        self.assertEqual(r["corrected"]["estimate"]["total_pp"], "14.492542")

    def test_restatement_effects(self):
        e = oc.restatement_effects(CTX)
        self.assertEqual((e["pa_tp_change"], e["pa_ratio_v2"], e["pa_ratio_v3"]), (D("-21640.00"), D("96.9370"), D("97.3775")))
        self.assertEqual((e["pa_net_v2"], e["pa_net_v3"]), (D("-146538.86"), D("-124898.86")))

    def test_fx_restatement(self):
        e = oc.restatement_effects(CTX)
        self.assertEqual((e["ace_net_old"], e["ace_net_new"], e["ace_change"]), (D("2952695.65"), D("2955265.45"), D("2569.80")))
        self.assertEqual((e["memo_old"], e["memo_new"]), (D("802695.65"), D("805265.45")))

    def test_roll_forward_before_authorisation(self):
        r = oc.roll_forward(CTX, "2026-06-30")
        self.assertEqual((r["opening_file"], r["closing"], r["assumption_applied"]), ("AF-PA-TP-2026-03-31-v3", D("4780212.86"), False))

    def test_roll_forward_after_authorisation(self):
        r = oc.roll_forward(CTX, "2026-07-03")
        self.assertEqual((r["closing"], r["assumption_effect"]), (D("4741312.86"), D("-38900.00")))

    def test_roll_forward_before_restatement_uses_v2(self):
        r = oc.roll_forward(CTX, "2026-06-25")
        self.assertEqual((r["opening_file"], r["closing"]), ("AF-PA-TP-2026-03-31-v2", D("4801852.86")))


class Retention(unittest.TestCase):
    def test_both_files_retained(self):
        self.assertTrue(AC["both_retained"])
        self.assertEqual(AC["files"]["missing"], [])
        self.assertEqual(len(AC["files"]["kept"]), 5)

    def test_as_known_probes(self):
        self.assertEqual(AC["probes"], {"2026-04-01": "4801512.30", "2026-06-15": "4784238.86", "2026-06-25": "4784238.86", "2026-06-30": "4762598.86"})

    def test_mldb_probes(self):
        self.assertEqual(AC["mldb_probes"], {"2026-04-01": "915402.18", "2026-06-25": "911833.76"})

    def test_issued_pack_rebuild(self):
        self.assertTrue(AC["issued_pack_rebuild_ok"])

    def test_versions_intervals(self):
        v = oc.versions(CTX, "PA.L.TECHNICAL_PROVISIONS")
        self.assertEqual([(x["file_id"][-2:], x["known_from"], x["known_to"]) for x in v],
                         [("v1", "2026-04-01", "2026-04-02"), ("v2", "2026-04-02", "2026-06-29"), ("v3", "2026-06-29", None)])
        self.assertTrue(all(x["as_at"] == "2026-03-31" for x in v))

    def test_purge_refused(self):
        p = oc.purge(CTX, CTX["purge_requests"][0])
        self.assertEqual((p["outcome"], p["code"], p["retention"]), ("REFUSED", "RETENTION", "LIFE_OF_SCHEME_PLUS_15Y"))


class Commentary(unittest.TestCase):
    def test_original_period_wrong(self):
        pc = oc.period_check(CTX, CTX["_rev"]["REV-08"]["original"]["text"], oc.MLDB_CITES)
        self.assertEqual((pc["span_days"], pc["implied"], pc["used"], pc["ok"]), (365, "YEAR", ["QUARTER"], False))

    def test_corrected_period_right(self):
        pc = oc.period_check(CTX, CTX["_rev"]["REV-08"]["corrected"]["text"], oc.MLDB_CITES)
        self.assertEqual((pc["used"], pc["ok"]), (["YEAR"], True))

    def test_regrade_pass(self):
        self.assertEqual(oc.regrade(CTX["_rev"]["REV-08"]["corrected"]["text"]), {"verdict": "PASS", "score": "100", "codes": []})

    def test_ch23_grader_blind_to_period(self):
        self.assertEqual(oc.regrade(CTX["_rev"]["REV-08"]["original"]["text"])["verdict"], "PASS")

    def test_original_hash_matches_ch24_register(self):
        self.assertEqual(CTX["_rev"]["REV-08"]["original"]["sha256"], "eddf499cb61606318e582a50dfb430a01ec1fed996a9e9bbaa5837d931befe0b")


class Acceptance(unittest.TestCase):
    def test_passed(self):
        self.assertTrue(AC["passed"])
        self.assertEqual(AC["mismatches"], [])

    def test_accepted_set(self):
        self.assertEqual(AC["accepted"], ["K01", "K10", "K12", "K14", "K17", "K20", "K23"])
        self.assertEqual(len(AC["refused"]), 17)

    def test_naive(self):
        self.assertEqual(len(AC["naive"]["false_accepts"]), 17)
        self.assertEqual(AC["naive"]["files_kept"], ["AF-MLDB-TP-2026-03-31-v2", "AF-PA-TP-2026-03-31-v3"])
        self.assertEqual(AC["naive"]["pa_value_any_date"], "4762598.86")


def _cand(cid):
    def t(self):
        r = ROWS[cid]
        self.assertEqual((r["verdict"], r["primary"]), (r["expect"], r["expect_primary"]))
    return t


for _c in CTX["candidates"]:
    setattr(Acceptance, f"test_candidate_{_c['id']}", _cand(_c["id"]))


class ChangeControl(unittest.TestCase):
    def test_outcomes(self):
        self.assertEqual({k: v["outcome"] for k, v in CRS.items()}, {
            "CR-01": "REFUSED", "CR-02": "REFUSED", "CR-03": "REFUSED", "CR-04": "APPROVED", "CR-05": "APPROVED_EMERGENCY",
            "CR-06": "REFUSED", "CR-07": "APPROVED", "CR-08": "REFUSED", "CR-09": "REFUSED", "CR-10": "REFUSED"})

    def test_registry_mismatch(self):
        bad = [r for r in oc.verify_registry(CTX) if r["code"]]
        self.assertEqual([(r["artefact_id"], r["version"]) for r in bad], [("EXPLAIN-PROMPT", "v3")])

    def test_active_versions(self):
        self.assertEqual(oc.active_version(CTX, "PM-ESTIMATE"), "PM-ROLL-1.0")
        self.assertEqual(oc.active_version(CTX, "RUBRIC"), "NGS-1.0")

    def test_emergency_needs_two_including_ops_risk(self):
        cr = dict(next(c for c in CTX["changes"] if c["cr_id"] == "CR-05"), approved_by=["R. Iyer"])
        self.assertIn("EMERGENCY_UNDERSPECIFIED", oc.evaluate_change(CTX, cr)["codes"])


_CR_CODES = {"CR-01": ["FREEZE_WINDOW"], "CR-02": ["SELF_APPROVAL"], "CR-03": ["NO_PARALLEL_RUN"], "CR-04": [], "CR-05": [],
             "CR-06": ["TESTS_NOT_RUN"], "CR-07": [], "CR-08": ["BASE_NOT_CURRENT"], "CR-09": ["APPROVER_ROLE"], "CR-10": ["DC_NOT_APPLICABLE"]}


def _cr(cid):
    def t(self):
        self.assertEqual(CRS[cid]["codes"], _CR_CODES[cid])
    return t


for _k in _CR_CODES:
    setattr(ChangeControl, f"test_codes_{_k.replace('-', '_')}", _cr(_k))


class Feeds(unittest.TestCase):
    def test_codes(self):
        self.assertEqual({k: v["codes"] for k, v in MON.items()}, {"FEED-PA-CUST": ["FROZEN"], "FEED-MLDB-CUST": ["LATE"], "FEED-AUK-CUST": ["GAP"],
                                                                 "FEED-ACE-CUST": [], "FEED-NB-CASH": [], "FEED-NB-GLOBALEQ": []})

    def test_pa_frozen(self):
        m = MON["FEED-PA-CUST"]
        f = m["findings"][0]
        self.assertEqual((f["from"], f["source_ts"], f["detected_at"]), ("2026-06-17", "2026-06-16T18:05:00", "2026-06-19T08:45:00"))
        self.assertEqual((m["last_genuine"], m["stale_bdays"], m["breach"]), ("2026-06-16", 5, True))

    def test_pa_staleness_before_backfill(self):
        m = oc.monitor_feed(CTX, CTX["feeds"][0], "2026-06-23T09:00:00")
        self.assertEqual((m["last_genuine"], m["expected_latest"], m["stale_bdays"], m["breach"]), ("2026-06-16", "2026-06-22", 4, True))

    def test_pa_after_backfill(self):
        m = oc.monitor_feed(CTX, CTX["feeds"][0], "2026-06-24T15:00:00")
        self.assertEqual((m["last_genuine"], m["stale_bdays"], m["breach"]), ("2026-06-23", 0, False))
        self.assertEqual(m["findings"][0]["backfilled_at"], "2026-06-24T14:10:00")

    def test_mldb_late(self):
        f = MON["FEED-MLDB-CUST"]["findings"][0]
        self.assertEqual((f["business_date"], f["deadline"], f["minutes_late"]), ("2026-06-19", "2026-06-22T09:30:00", 130))

    def test_auk_gap(self):
        f = MON["FEED-AUK-CUST"]["findings"][0]
        self.assertEqual((f["business_date"], f["detected_at"]), ("2026-06-12", "2026-06-15T09:30:00"))

    def test_stable_value_not_flagged(self):
        self.assertEqual(MON["FEED-NB-CASH"]["findings"], [])

    def test_value_repeat_flag_when_not_stable(self):
        f = json.loads(json.dumps(CTX["feeds"][4]))
        f["stable_value"] = False
        self.assertIn("VALUE_REPEAT", oc.monitor_feed(CTX, f, "2026-06-24T09:00:00")["codes"])

    def test_feed_obs_backfill_replaces(self):
        obs = oc.feed_obs(CTX["feeds"][0], "2026-06-24T15:00:00")
        self.assertTrue(all(o["source_ts"][:10] == o["business_date"] for o in obs))


class Drift(unittest.TestCase):
    def test_rows(self):
        d = oc.drift(CTX)
        self.assertEqual([(str(r["rolled"]["pct"]), r["rolled"]["rag"]) for r in d["rows"]],
                         [("0.9119", "GREEN"), ("1.4406", "AMBER"), ("0.6731", "GREEN"), ("2.3221", "RED")])
        self.assertEqual([str(r["proxy"]["pct"]) for r in d["rows"]], ["0.2837", "0.2801", "-0.2500", "0.3268"])

    def test_summary(self):
        d = oc.drift(CTX)
        self.assertEqual((str(d["rolled"]["mean_pct"]), d["rolled"]["bias"], d["rolled"]["latest_rag"]), ("1.3369", True, "RED"))
        self.assertEqual((str(d["proxy"]["mean_abs_pct"]), d["proxy"]["bias"], d["proxy"]["latest_rag"]), ("0.2852", False, "GREEN"))


class Incidents(unittest.TestCase):
    def test_list(self):
        inc = oc.escalation_check(CTX)
        self.assertEqual([(i["key"], i["severity"], i["status"]) for i in inc], [
            ("GAP:FEED-AUK-CUST", "S2", "ON_TIME"), ("HASH_MISMATCH:EXPLAIN-PROMPT", "S2", "LATE"), ("FROZEN:FEED-PA-CUST", "S1", "ON_TIME"),
            ("DRIFT_RED:PM-ESTIMATE", "S2", "ON_TIME"), ("LATE:FEED-MLDB-CUST", "S3", "LOG_ONLY")])

    def test_late_escalation_detail(self):
        i = next(x for x in oc.escalation_check(CTX) if x["key"].startswith("HASH"))
        self.assertEqual(i["checks"], {"owner": True, "ops_risk": False})


class Breakers(unittest.TestCase):
    def test_intervals(self):
        b = oc.breakers(CTX)
        self.assertEqual({k: (v["opened"], v["closed"], v["open_hours"]) for k, v in b.items()}, {
            "FEED-AUK-CUST": ("2026-06-15T09:30:00", "2026-06-15T11:30:00", 2.0),
            "COMMENTARY": ("2026-06-18T10:00:00", "2026-06-22T09:00:00", 95.0),
            "FEED-PA-CUST": ("2026-06-19T08:45:00", "2026-06-25T08:45:00", 144.0)})

    def test_fallback_days(self):
        fb = oc.fallback_days(CTX)
        self.assertEqual(fb["FEED-PA-CUST"]["fallback_days"], ["2026-06-19", "2026-06-22", "2026-06-23", "2026-06-24"])
        self.assertEqual(fb["FEED-PA-CUST"]["fallback_cell_days"], 12)
        self.assertEqual(fb["FEED-PA-CUST"]["frozen_published_days"], ["2026-06-18"])
        self.assertEqual(sum(v["fallback_cell_days"] for v in fb.values()), 12)

    def test_close_requires_ops_risk(self):
        ctx = oc.load()
        for a in ctx["breaker_actions"]:
            if a["action"] == "CLOSE" and a["component"] == "FEED-PA-CUST":
                a["by"] = "P. Novak"
        b = oc.breakers(ctx)["FEED-PA-CUST"]
        self.assertEqual((b["final_state"], b["closed"]), ("HALF_OPEN", None))
        self.assertIn("CLOSE_REFUSED", [x["action"] for x in b["log"]])

    def test_kill_switch(self):
        k = oc.kill_switch(CTX)
        self.assertEqual([(x["ks_id"], x["outcome"], x["code"], x["halted_minutes"]) for x in k],
                         [("KS-01", "HALTED", None, 20), ("KS-02", "REFUSED", "KILL_ROLE", None)])


class Overrides(unittest.TestCase):
    def test_outcomes(self):
        self.assertEqual([(o["ov_id"], o["outcome"], o["codes"]) for o in oc.overrides(CTX)], [
            ("OV-01", "REFUSED", ["OVERRIDE_UNAUTHORISED"]), ("OV-02", "REFUSED", ["SELF_APPROVAL", "UNAUTHORISED_BEFORE_USE"]),
            ("OV-03", "APPROVED", []), ("OV-04", "APPROVED", [])])

    def test_override_too_long(self):
        ctx = oc.load()
        ctx["overrides"][3]["expires"] = "2026-06-30"
        self.assertIn("OVERRIDE_TOO_LONG", oc.overrides(ctx)[3]["codes"])


class Audit(unittest.TestCase):
    def test_verify(self):
        a = oc.audit_log(CTX)
        self.assertEqual((a["verify"]["ok"], a["verify"]["length"], a["verify"]["head"]), (True, 42, "b24393b071f03cb9"))

    def test_by_plan(self):
        self.assertEqual(oc.audit_log(CTX)["by_plan"], {"ACE": 1, "ALL": 14, "AUK": 2, "MLDB": 4, "NB_DC": 3, "PLAN_A": 18})

    def test_tamper_detected_at_entry(self):
        a = oc.audit_log(CTX)
        self.assertEqual((a["tamper"]["ok"], a["tamper"]["first_bad"]), (False, a["tampered_seq"]))
        self.assertEqual(a["tampered_seq"], 35)

    def test_northbridge_refusals_logged(self):
        ev = [x["event"] for x in oc.audit_log(CTX)["chain"] if x["event"]["plan"] == "NB_DC"]
        self.assertIn("DC_NOT_APPLICABLE", json.dumps(ev))


class Exam(unittest.TestCase):
    def test_statuses(self):
        self.assertEqual({k: v["status"] for k, v in EX.items()}, {"main": "ISSUED", "change": "ISSUED", "reassess": "BLOCKED"})

    def test_main_cells(self):
        c = {x["cell"]: x for x in EX["main"]["cells"]}
        self.assertEqual((c["MLDB.TP.RATIO.2026-06-30"]["value"], c["MLDB.TP.NET.2026-06-30"]["value"], c["MLDB.DAILY.INDEX"]["value"]),
                         ("90.2664", "-89350.00", "101.2405"))

    def test_main_trace(self):
        self.assertEqual(EX["main"]["trace"], {"length": 24, "head": "71835835f2652d1e", "ok": True})

    def test_main_feed_and_dependency(self):
        m = EX["main"]
        self.assertEqual((m["feed"]["frozen_detected_at"], m["feed"]["stale_bdays"], m["dependency"]["status"], m["dependency"]["failed_at"]),
                         ("2026-09-07T08:45:00", 0, "RECOVERED", "2026-09-08T11:45:00"))

    def test_main_cost(self):
        c = EX["main"]["cost"]
        self.assertEqual((c["human_minutes"], c["recovery_minutes"], c["machine_seconds"], c["assisted_cost"], c["baseline_cost"], c["saving"]),
                         (100, 65, 850, D("267.40"), D("880.00"), D("612.60")))

    def test_change(self):
        m = EX["change"]
        self.assertEqual(m["receipts"]["APPROVAL:TP_ESTIMATE"]["status"], "RECOVERED")
        self.assertEqual([a["code"] for a in m["approvals"]], [None, "AUTHORITY_LAPSED", None, None])
        self.assertEqual((m["cost"]["recovery_minutes"], m["cost"]["assisted_cost"], m["trace"]["length"], m["trace"]["head"]), (100, D("323.40"), 25, "6e18835a1ea608b0"))

    def test_reassess(self):
        m = EX["reassess"]
        self.assertEqual((m["feed"]["last_genuine"], m["feed"]["stale_bdays"], m["feed"]["breach"], m["dependency"]["status"]), ("2026-09-02", 4, True, "NOT_RECOVERED"))
        self.assertEqual(m["receipts"]["APPROVAL:TP_ESTIMATE"]["status"], "UNRECOVERABLE")
        self.assertEqual(m["pending"], [{"item": "COMMENTARY", "role": "TRUSTEE_CHAIR_MLDB", "by": "B. Okoro"}])
        self.assertEqual(m["holds"], ["MLDB.TP.2026-06-30", "MLDB.TP.RATIO.2026-06-30", "MLDB.TP.NET.2026-06-30", "MLDB.HEDGE.2026-09-08", "MLDB.DAILY.INDEX"])

    def test_reassess_fallback_cell(self):
        c = {x["cell"]: x for x in EX["reassess"]["cells"]}
        self.assertEqual((c["MLDB.TP.2026-06-30"]["value"], c["MLDB.TP.2026-06-30"]["as_at"]), ("911833.76", "2026-03-31"))
        self.assertEqual((c["MLDB.DAILY.INDEX"]["state"], c["MLDB.DAILY.INDEX"]["value"]), ("STALE", "101.2567"))

    def test_deterministic_baseline(self):
        for v in EX.values():
            self.assertEqual((v["deterministic"]["cells_compared"], v["deterministic"]["mismatches"]), (7, 0))


class PlantedBugs(unittest.TestCase):
    def test_bug_a(self):
        a = BUGS["a"]
        self.assertEqual(a["missing_files"], ["AF-MLDB-TP-2026-03-31-v1", "AF-PA-TP-2026-03-31-v1", "AF-PA-TP-2026-03-31-v2"])
        self.assertEqual((a["probe_2026_06_15"], a["accepted_wrongly"], a["passed"]), ("4762598.86", ["K02", "K21"], False))

    def test_bug_b(self):
        b = BUGS["b"]
        self.assertEqual((b["codes"], b["stale_bdays"], b["breaker_opened"], b["frozen_published_cell_days"]), ([], 0, False, 15))

    def test_bug_c(self):
        self.assertEqual(BUGS["c"]["accepted_wrongly"], ["K05", "K22"])


class Oracle(unittest.TestCase):
    def test_all_pass(self):
        r = oracle.run()
        self.assertEqual((r["passed"], r["total"], r["failed"]), (25, 25, []))

    def test_bug_a_caught(self):
        self.assertEqual(oracle.run(("a",))["failed"], ["O02 every file version retained with its hash", "O03 as-known values agree",
                                                        "O04 issued pack rebuilds with the figure it carried", "O10 acceptance candidates match expectations"])

    def test_bug_b_caught(self):
        f = oracle.run(("b",))["failed"]
        self.assertEqual([x[:3] for x in f], ["O12", "O13", "O20", "O21", "O25"])

    def test_bug_c_caught(self):
        self.assertEqual([x[:3] for x in oracle.run(("c",))["failed"]], ["O09", "O10"])


class Fingerprint(unittest.TestCase):
    def test_stable(self):
        self.assertEqual(oc.fingerprint(CTX), oc.fingerprint(oc.load()))


if __name__ == "__main__":
    unittest.main()
