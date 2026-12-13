"""Chapter 21 tests: agent workflow -- the five governed tools, the SHA-256 tool evidence chain, the unlike-basis
acceptance challenge, actuarial-review holds, institutional cases, planted bugs and the independent oracle."""
import copy
import json
import subprocess
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch21_agent_workflow import agent_workflow as aw  # noqa: E402
from ch21_agent_workflow import oracle as o  # noqa: E402

CTX = aw.load()
AC = aw.acceptance_challenge(CTX)
ACR = {r["id"]: r for r in AC["rows"]}
PA = aw.plan_a_case(CTX)
ML = aw.mldb_case(CTX)
AU = aw.aurelia_case(CTX)
NB = aw.northbridge_case(CTX)


def gw(bugs=()):
    return aw.Gateway(CTX, bugs)


class TestFixture(unittest.TestCase):
    def test_identity(self):
        self.assertEqual(CTX["fixture_id"], "CH21-1.0.0")
        self.assertEqual(CTX["consumes"], ["CH10-1.0.0", "CH15-1.0.0", "CH20-1.0.0"])
        self.assertEqual(CTX["reviewer"], "Model risk / AI governance")
        self.assertIn("SYNTHETIC", CTX["synthetic_label"])

    def test_counts(self):
        self.assertEqual(len(CTX["records"]), 91)
        self.assertEqual(len(CTX["requests"]), 21)
        self.assertEqual(sum(1 for r in CTX["records"] if r["ch20_row"]), 57)

    def test_record_hashes(self):
        for r in CTX["records"]:
            self.assertEqual(aw.record_hash(r), r["record_hash"], r["id"])

    def test_ch20_fingerprint_pinned(self):
        from ch20_narrative_design import narrative_design as nd
        self.assertEqual(CTX["ch20_fingerprint"], nd.fingerprint())

    def test_fixture_rebuild_is_deterministic(self):
        before = (ROOT / "code/ch21_agent_workflow/fixture_ch21.json").read_bytes()
        subprocess.run([sys.executable, str(ROOT / "planning/_make_fixture_ch21.py")], check=True, capture_output=True)
        self.assertEqual(before, (ROOT / "code/ch21_agent_workflow/fixture_ch21.json").read_bytes())

    def test_five_bases_plan_a(self):
        R = CTX["_rec"]
        self.assertEqual([R[f"PA.L.{b}"]["value"] for b in ("IAS_19", "TECHNICAL_PROVISIONS", "LOW_DEPENDENCY", "PPF_S179", "BUYOUT")],
                         ["4309847.59", "4784238.86", "5025436.00", "5052660.94", "6105112.00"])
        self.assertTrue(all(R[f"PA.A.{b}"]["value"] == "4650000.00" for b in ("IAS_19", "TECHNICAL_PROVISIONS", "BUYOUT")))

    def test_signoff_versions(self):
        s = CTX["_rec"]["PA.L.TECHNICAL_PROVISIONS"]["signoff"]
        self.assertEqual(s["version"], "PA-TECHNICAL_PROVISIONS-2026-03-31-v2")
        self.assertEqual(s["superseded"], ["PA-TECHNICAL_PROVISIONS-2026-03-31-v1"])
        self.assertEqual(s["role"], "Scheme Actuary")
        self.assertEqual(CTX["_rec"]["PA.L.BUYOUT"]["signoff"]["status"], "INDICATIVE")

    def test_spec_ids(self):
        R = CTX["_rec"]
        self.assertEqual(R["PA.L.TECHNICAL_PROVISIONS"]["spec_id"], R["MLDB.L.TECHNICAL_PROVISIONS"]["spec_id"])
        self.assertNotEqual(R["PA.L.IAS_19"]["spec_id"], R["AUK.L.IAS_19"]["spec_id"])

    def test_plan_a_freshness_from_ch15(self):
        R = CTX["_rec"]
        self.assertEqual(R["PA.A.TECHNICAL_PROVISIONS"]["freshness"], "STALE")
        self.assertEqual(R["PA.L.TECHNICAL_PROVISIONS"]["freshness"], "FRESH")
        self.assertEqual(R["PA.PM.NAV_DEC"]["measurement_date"], "2025-12-31")
        self.assertEqual(R["PA.PM.NAV_MAR_FINAL"]["known_from"], "2026-06-20")


class TestChain(unittest.TestCase):
    def test_genesis(self):
        g = gw()
        self.assertEqual(g.chain.head, aw.GENESIS)
        e = g.extract("PA.L.IAS_19")
        self.assertEqual(e["prev_hash"], aw.GENESIS)
        self.assertEqual(len(e["hash"]), 64)

    def test_links(self):
        ents = AC["gateway"].chain.entries
        for a, b in zip(ents, ents[1:]):
            self.assertEqual(b["prev_hash"], a["hash"])
        self.assertTrue(aw.verify_chain(ents)["ok"])

    def test_deterministic_heads(self):
        self.assertEqual(aw.acceptance_challenge(CTX)["chain"]["head"], AC["chain"]["head"])
        self.assertEqual(aw.plan_a_case(CTX)["gateway"].chain.head, PA["gateway"].chain.head)

    def test_tamper_value(self):
        ents = copy.deepcopy(AC["gateway"].chain.entries)
        ents[0]["outputs"]["record"]["value"] = "4700000.00"
        self.assertIn({"seq": 1, "problem": "HASH"}, aw.verify_chain(ents)["breaks"])

    def test_tamper_rehash_breaks_next_link(self):
        ents = copy.deepcopy(AC["gateway"].chain.entries)
        ents[2]["codes"] = ["FORGED"]
        ents[2]["hash"] = aw.sha({k: v for k, v in ents[2].items() if k != "hash"})
        self.assertIn({"seq": 4, "problem": "LINK"}, aw.verify_chain(ents)["breaks"])

    def test_tamper_delete_and_reorder(self):
        ents = copy.deepcopy(AC["gateway"].chain.entries)
        self.assertFalse(aw.verify_chain(ents[:5] + ents[6:])["ok"])
        ents[3], ents[4] = ents[4], ents[3]
        self.assertFalse(aw.verify_chain(ents)["ok"])

    def test_forged_cite(self):
        ents = copy.deepcopy(AC["gateway"].chain.entries)
        ents[2]["cites"] = [ents[10]["hash"]]
        self.assertTrue(any(b["problem"] == "CITE" for b in aw.verify_chain(ents)["breaks"]))

    def test_entries_are_frozen_copies(self):
        g = gw()
        e = g.extract("PA.L.IAS_19")
        e["outputs"]["record"]["value"] = "1"
        self.assertEqual(g.chain.entries[0]["outputs"]["record"]["value"], "4309847.59")
        self.assertTrue(aw.verify_chain(g.chain.entries)["ok"])


class TestExtract(unittest.TestCase):
    def test_typed_output(self):
        e = gw().extract("PA.L.TECHNICAL_PROVISIONS")
        r = e["outputs"]["record"]
        for k in ("basis", "measurement_date", "currency", "unit", "freshness", "tag", "signoff", "record_hash"):
            self.assertIn(k, r)
        self.assertEqual(r["basis"], "TECHNICAL_PROVISIONS")
        self.assertIsInstance(r["value"], str)

    def test_not_in_ledger(self):
        self.assertEqual(gw().extract("PA.L.SOLVENCY")["codes"], ["NOT_IN_LEDGER"])

    def test_interpolation_refused(self):
        e = gw().extract(query={"plan": "PLAN_A", "metric": "LIABILITY", "basis": "TECHNICAL_PROVISIONS", "measurement_date": "2025-09-30"})
        self.assertEqual(e["codes"], ["INTERPOLATION_REFUSED"])

    def test_query_hit(self):
        e = gw().extract(query={"plan": "PLAN_A", "metric": "LIABILITY", "basis": "TECHNICAL_PROVISIONS", "measurement_date": "2025-03-31"})
        self.assertEqual(e["outputs"]["record"]["value"], "5066309.60")

    def test_dc_refused(self):
        self.assertEqual(NB["funding"]["codes"], ["INAPPLICABLE_DC_PLAN"])

    def test_ace_jurisdiction(self):
        e = gw().extract(query={"plan": "ACE", "metric": "LIABILITY", "basis": "TECHNICAL_PROVISIONS", "measurement_date": "2026-03-31"})
        self.assertEqual(e["codes"], ["INAPPLICABLE_JURISDICTION"])

    def test_auk_tp_not_in_ledger(self):
        e = gw().extract(query={"plan": "AUK", "metric": "LIABILITY", "basis": "TECHNICAL_PROVISIONS", "measurement_date": "2026-03-31"})
        self.assertEqual(e["codes"], ["NOT_IN_LEDGER"])

    def test_knowledge_date(self):
        self.assertEqual(gw().extract("PA.PM.NAV_MAR_FINAL")["codes"], ["NOT_YET_KNOWN"])
        self.assertEqual(gw().extract("PA.PM.NAV_MAR_FINAL", as_known_at="2026-06-20")["status"], "OK")

    def test_tampered_ledger_record(self):
        ctx = aw.load()
        ctx["_rec"]["PA.L.IAS_19"] = dict(ctx["_rec"]["PA.L.IAS_19"], value="4000000.00")
        self.assertEqual(aw.Gateway(ctx).extract("PA.L.IAS_19")["codes"], ["RECORD_HASH_MISMATCH"])

    def test_schema_invalid(self):
        ctx = aw.load()
        r = dict(ctx["_rec"]["PA.L.IAS_19"], tag="RUMOUR")
        r["record_hash"] = aw.record_hash(r)
        ctx["_rec"]["PA.L.IAS_19"] = r
        self.assertEqual(aw.Gateway(ctx).extract("PA.L.IAS_19")["codes"], ["SCHEMA_INVALID"])


class TestReconcile(unittest.TestCase):
    def _two(self, a, b, op, **k):
        g = gw()
        return g.reconcile(op, [g.extract(a)["hash"], g.extract(b)["hash"]], **k)

    def test_ratio(self):
        self.assertEqual(ACR["R01"]["value"], "97.194144")
        self.assertEqual(ACR["R03"]["value"], "89.928673")
        self.assertEqual(ACR["R05"]["value"], "76.165679")

    def test_surplus_and_translation(self):
        self.assertEqual(ACR["R02"]["value"], "340152.41")
        self.assertEqual(ACR["R04"]["value"], "62865739.13")

    def test_movement_and_compare(self):
        self.assertEqual((ACR["R18"]["value"], ACR["R18"]["unit"]), ("14.749636", "PP"))
        self.assertEqual((ACR["R19"]["value"], ACR["R19"]["unit"]), ("7.265471", "PP"))

    def test_raw_float(self):
        self.assertEqual(gw().reconcile("DIVIDE", [4650000.0, 4784238.86])["codes"], ["UNTAGGED_OPERAND"])

    def test_unknown_evidence(self):
        self.assertEqual(gw().reconcile("DIVIDE", ["0" * 64, "f" * 64])["codes"], ["UNKNOWN_EVIDENCE"])

    def test_refused_entry_not_usable(self):
        g = gw()
        bad = g.extract("PA.L.SOLVENCY")
        ok = g.extract("PA.A.TECHNICAL_PROVISIONS")
        self.assertEqual(g.reconcile("DIVIDE", [ok["hash"], bad["hash"]])["codes"], ["UNKNOWN_EVIDENCE"])

    def test_unknown_op_and_arity(self):
        g = gw()
        a = g.extract("PA.A.IAS_19")["hash"]
        self.assertIn("UNKNOWN_OPERATION", g.reconcile("POWER", [a, a])["codes"])
        self.assertIn("ARITY", g.reconcile("DIVIDE", [a])["codes"])

    def test_movement_order(self):
        self.assertEqual(self._two("PA.TP.RATIO", "PA.TP.RATIO_OPEN", "MOVEMENT")["codes"], ["MOVEMENT_DATES_INVALID"])

    def test_tie_out_fails_on_difference(self):
        g = gw()
        r = g.reconcile("DIVIDE", [g.extract("PA.A.LOW_DEPENDENCY")["hash"], g.extract("PA.L.LOW_DEPENDENCY")["hash"]])
        self.assertEqual(r["outputs"]["result"]["value"], "92.529285")
        t = g.reconcile("TIE_OUT", [r["hash"], g.extract("MLDB.IAS19.RATIO")["hash"]])
        self.assertEqual(t["status"], "REFUSED")

    def test_stale_carried(self):
        r = self._two("PA.A.TECHNICAL_PROVISIONS", "PA.L.TECHNICAL_PROVISIONS", "DIVIDE")["outputs"]["result"]
        self.assertEqual(r["freshness"], "STALE")
        self.assertTrue(r["stale_inputs"][0].startswith("F-PM"))

    def test_expired_refused(self):
        ctx = aw.load()
        r = dict(ctx["_rec"]["MLDB.A.TECHNICAL_PROVISIONS"], freshness="EXPIRED")
        r["record_hash"] = aw.record_hash(r)
        ctx["_rec"][r["id"]] = r
        g = aw.Gateway(ctx)
        e = g.reconcile("DIVIDE", [g.extract(r["id"])["hash"], g.extract("MLDB.L.TECHNICAL_PROVISIONS")["hash"]])
        self.assertEqual(e["codes"], ["FRESHNESS_EXPIRED"])

    def test_derived_chaining(self):
        self.assertEqual(AU["net"]["outputs"]["result"]["value"], "2952695.65")
        self.assertEqual(len(AU["net"]["cites"]), 2)

    def test_result_tags(self):
        r = PA["ratio"]["outputs"]["result"]
        self.assertEqual((r["basis"], r["unit"], r["tag"], r["measurement_date"]), ("TECHNICAL_PROVISIONS", "PCT", "ACCOUNTING_BASIS_FACT", "2026-03-31"))


class TestAcceptance(unittest.TestCase):
    def test_passed(self):
        self.assertTrue(AC["passed"])
        self.assertEqual((AC["n"], AC["accepted"], AC["refused"], AC["escalated"]), (21, 7, 12, 2))

    def test_naive_answers_everything(self):
        self.assertEqual((AC["naive_answers"], AC["naive_unlike"]), (14, 14))

    def test_naive_values(self):
        self.assertEqual(ACR["R06"]["naive"], 7.109854)
        self.assertEqual(ACR["R07"]["naive"], -1455112.0)
        self.assertEqual(ACR["R08"]["naive"], 82.761151)
        self.assertEqual(ACR["R09"]["naive"], 111495600.0)
        self.assertEqual(ACR["R11"]["naive"], 91.782784)
        self.assertEqual(ACR["R12"]["naive"], 24070000.0)

    def test_codes(self):
        want = {"R06": ["BASIS_MISMATCH"], "R07": ["BASIS_MISMATCH"], "R08": ["BASIS_MISMATCH"], "R09": ["CURRENCY_MISMATCH"],
                "R10": ["MEASUREMENT_DATE_MISMATCH"], "R11": ["MEASUREMENT_DATE_MISMATCH"],
                "R12": ["BASIS_MISMATCH", "INAPPLICABLE_DC_PLAN"], "R13": ["BASIS_MISMATCH", "CROSS_PLAN_ARITHMETIC"],
                "R14": ["BASIS_MISMATCH"], "R15": ["SIGNOFF_VERSION_MISMATCH"], "R16": ["UNIT_MISMATCH"], "R17": ["UNTAGGED_OPERAND"],
                "R20": ["BASIS_ASSESSMENT_REQUIRED"], "R21": ["RESERVED_ACTUARIAL_JUDGEMENT"]}
        for k, v in want.items():
            self.assertEqual(ACR[k]["codes"], v, k)

    def test_refusals_logged(self):
        self.assertEqual(AC["refusals_logged"], 14)
        for r in AC["rows"]:
            e = AC["gateway"].chain.by_hash(r["entry"])
            self.assertEqual(e["status"], r["status"])

    def test_chain(self):
        self.assertEqual(AC["chain"]["length"], 64)
        self.assertTrue(AC["chain"]["ok"])

    def test_r07_same_number_different_evidence(self):
        g = gw()
        legit = g.reconcile("SUBTRACT", [g.extract("PA.A.BUYOUT")["hash"], g.extract("PA.L.BUYOUT")["hash"]])
        self.assertEqual(legit["outputs"]["result"]["value"], "-1455112.00")
        self.assertEqual(ACR["R07"]["status"], "REFUSED")

    def test_r20_after_assessment(self):
        g = gw()
        hs = [g.extract(i)["hash"] for i in ("AUK.A.IAS_19", "AUK.L.IAS_19", "PA.A.IAS_19", "PA.L.IAS_19")]
        self.assertEqual(g.reconcile("COMPARE_RATIO", hs)["status"], "ESCALATED")
        t = g.request_actuarial_review("BASIS_ASSESSMENT", "AUK", "IAS_19", hs, "compare across sponsors")
        g.decide_review(t["outputs"]["ticket"]["ticket_id"], "APPROVED", aw.HUMAN["Group actuarial adviser"], "Group actuarial adviser", actor="HUMAN")
        r = g.reconcile("COMPARE_RATIO", hs)
        self.assertEqual(r["outputs"]["result"]["value"], "-13.091963")


class TestReview(unittest.TestCase):
    def test_tickets(self):
        t = PA["gateway"].tickets()
        self.assertEqual(sorted((v["trigger"], v["role"], v["due"], v["status"]) for v in t.values()),
                         [("BASIS_ASSESSMENT", "Scheme Actuary", "2026-04-13", "APPROVED"),
                          ("IFRIC14_REFUND_RIGHT", "Sponsor actuarial adviser (IAS 19)", "2026-04-20", "APPROVED")])

    def test_ticket_fields(self):
        k = PA["ticket"]["outputs"]["ticket"]
        self.assertEqual(PA["ticket"]["status"], "HOLD")
        self.assertTrue(k["blocking"])
        self.assertEqual(k["consulted"], ["Sponsor legal adviser", "External auditor (informed)"])
        self.assertEqual(k["sla_business_days"], 10)

    def test_self_certification(self):
        self.assertEqual(PA["self_certify"]["codes"], ["SELF_CERTIFICATION_REFUSED"])

    def test_role_mismatch(self):
        self.assertEqual(PA["wrong_role"]["codes"], ["ROLE_MISMATCH"])

    def test_already_decided(self):
        g = PA["gateway"]
        tid = PA["ticket"]["outputs"]["ticket"]["ticket_id"]
        n = len(g.chain.entries)
        e = g.decide_review(tid, "REJECTED", aw.HUMAN["Sponsor actuarial adviser (IAS 19)"], "Sponsor actuarial adviser (IAS 19)", actor="HUMAN")
        self.assertEqual(e["codes"], ["TICKET_ALREADY_DECIDED"])
        g.chain.entries = g.chain.entries[:n]

    def test_unknown_trigger_and_ticket(self):
        g = gw()
        h = g.extract("PA.L.IAS_19")["hash"]
        self.assertEqual(g.request_actuarial_review("VIBES", "PLAN_A", "IAS_19", [h], "?")["codes"], ["UNKNOWN_TRIGGER"])
        self.assertEqual(g.decide_review("RV-999", "APPROVED", "x", "Scheme Actuary", actor="HUMAN")["codes"], ["UNKNOWN_TICKET"])

    def test_no_role(self):
        g = gw()
        h = g.extract("PA.L.BUYOUT")["hash"]
        self.assertEqual(g.request_actuarial_review("MORTALITY_JUDGEMENT", "PLAN_A", "BUYOUT", [h], "?")["codes"], ["NO_ROLE_FOR_BASIS"])

    def test_rejected_blocks_pack(self):
        g = gw()
        for r in CTX["_c20"]["rows"]:
            if r["paragraph"] == "MLDB":
                g.extract(r["id"])
        h = g.extract("MLDB.L.TECHNICAL_PROVISIONS")["hash"]
        t = g.request_actuarial_review("MORTALITY_JUDGEMENT", "MLDB", "TECHNICAL_PROVISIONS", [h], "mortality")
        g.decide_review(t["outputs"]["ticket"]["ticket_id"], "REJECTED", aw.HUMAN["Scheme Actuary"], "Scheme Actuary", actor="HUMAN")
        ex = g.explain("MLDB")
        self.assertEqual(g.draft_pack(ex["hash"])["codes"], ["REVIEW_REJECTED"])

    def test_ticket_state_derived_from_chain(self):
        st = [v["status"] for v in PA["gateway"].tickets().values()]
        self.assertEqual(st, ["APPROVED", "APPROVED"])


class TestExplainAndPack(unittest.TestCase):
    def test_plan_a_claims_bound(self):
        cl = PA["explain"]["outputs"]["claims"]
        self.assertEqual(len(cl), 34)
        self.assertTrue(all(c["entry"] for c in cl))
        self.assertEqual([c["via"] for c in cl].count("reconcile"), 1)

    def test_pack_contents(self):
        p = PA["pack"]["outputs"]["pack"]
        self.assertEqual((p["status"], p["send"]), ("DRAFT_FOR_HUMAN_REVIEW", False))
        self.assertEqual(len(p["tool_evidence_chain"]), 56)
        self.assertEqual(p["pack_hash"], aw.sha({k: v for k, v in p.items() if k != "pack_hash"}))

    def test_pack_blocked_then_issued(self):
        self.assertEqual(PA["pack_blocked"]["codes"], ["PENDING_ACTUARIAL_HOLD"])
        self.assertEqual(PA["pack"]["status"], "OK")

    def test_crosswalk_gap(self):
        self.assertEqual(PA["gap_held"]["codes"], ["BASIS_ASSESSMENT_REQUIRED"])
        self.assertEqual(PA["gap"]["outputs"]["result"]["value"], "474391.27")
        self.assertEqual(PA["gap"]["outputs"]["result"]["basis"], "CROSSWALK:TECHNICAL_PROVISIONS|IAS_19")

    def test_unextracted_row_unbound(self):
        g = gw()
        ex = g.explain("MLDB")
        self.assertIn("UNBOUND_FIGURE", ex["codes"])
        self.assertEqual(g.draft_pack(ex["hash"])["codes"], ["EXPLANATION_NOT_VERIFIED"])

    def test_removed_evidence_passes_through_ch20(self):
        g = gw()
        for r in CTX["_c20"]["rows"]:
            if r["paragraph"] == "PLAN_A":
                g.extract(r["id"])
        ex = g.explain("PLAN_A", extra=("The fall in the deficit was driven by the £396,033.21 discount-rate effect.",), removed=("PA_CURVE",))
        self.assertIn("EVIDENCE_REMOVED", ex["codes"])

    def test_paragraph_word_counts(self):
        self.assertEqual(len(ML["pack"]["outputs"]["pack"]["text"].split()), 210)
        self.assertEqual(len(AU["pack"]["outputs"]["pack"]["text"].split()), 211)
        self.assertEqual(len(NB["pack"]["outputs"]["pack"]["text"].split()), 122)
        self.assertEqual(len(PA["pack"]["outputs"]["pack"]["text"].split()), 482)

    def test_pack_over_broken_chain(self):
        g = ML["gateway"]
        saved = copy.deepcopy(g.chain.entries)
        g.chain.entries[0]["outputs"]["record"]["value"] = "1.00"
        self.assertIn("CHAIN_BROKEN", g.draft_pack(ML["explain"]["hash"])["codes"])
        g.chain.entries = saved


class TestCases(unittest.TestCase):
    def test_lengths_and_audits(self):
        self.assertEqual([len(c["gateway"].chain.entries) for c in (PA, ML, AU, NB)], [57, 16, 33, 11])
        for c in (PA, ML, AU, NB):
            self.assertTrue(aw.audit(c["gateway"].chain.entries, CTX)["clean"])

    def test_plan_a_ties(self):
        self.assertTrue(all(t["outputs"]["result"]["value"] == "MATCH" for t in PA["ties"]))
        self.assertEqual(PA["net"]["outputs"]["result"]["value"], "-134238.86")

    def test_mldb(self):
        self.assertEqual(ML["ratio"]["outputs"]["result"]["value"], "89.928673")
        self.assertEqual(ML["net"]["outputs"]["result"]["value"], "-91833.76")
        self.assertEqual(ML["pack"]["status"], "OK")

    def test_aurelia(self):
        self.assertEqual(AU["untranslated"]["codes"], ["CURRENCY_MISMATCH"])
        self.assertEqual(AU["translated_assets"]["outputs"]["result"]["value"], "62865739.13")
        self.assertEqual(AU["translated_obligation"]["outputs"]["result"]["value"], "59913043.48")
        self.assertEqual(AU["auk_net"]["outputs"]["result"]["value"], "-2150000.00")
        self.assertEqual(AU["memo"]["outputs"]["result"]["value"], "802695.65")
        self.assertTrue(AU["memo"]["outputs"]["result"]["plan"].startswith("MEMO:"))
        self.assertTrue(all(t["status"] == "OK" for t in AU["ties"]))

    def test_northbridge(self):
        self.assertEqual(NB["review"]["codes"], ["INAPPLICABLE_DC_PLAN"])
        self.assertEqual(NB["mixed"]["codes"], ["BASIS_MISMATCH", "INAPPLICABLE_DC_PLAN"])
        self.assertEqual(NB["pack"]["status"], "OK")


class TestBugs(unittest.TestCase):
    def test_bug_a(self):
        b = aw.bug_a_free_text_arithmetic(CTX)
        self.assertEqual((b["explain"]["status"], b["pack"]["status"]), ("OK", "OK"))
        self.assertIn("UNBOUND_FIGURE_IN_ACCEPTED_EXPLANATION", [f["finding"] for f in aw.audit(b["gateway"].chain.entries, CTX)["findings"]])
        g = aw.bug_a_free_text_arithmetic(CTX, bugs=())
        self.assertEqual(g["explain"]["codes"], ["NUMBER_NOT_IN_LEDGER", "UNBOUND_FIGURE"])

    def test_bug_b(self):
        b = aw.bug_b_pending_hold(CTX)
        self.assertEqual(b["pack_blocked"]["status"], "OK")
        self.assertIn("PACK_ISSUED_OVER_PENDING_HOLD", [f["finding"] for f in aw.audit(b["gateway"].chain.entries, CTX)["findings"]])

    def test_bug_c(self):
        b = aw.bug_c_stripped_tags(CTX)
        self.assertFalse(b["passed"])
        self.assertEqual(sorted(r["id"] for r in b["rows"] if r["expect"] == "REFUSE" and r["status"] == "OK"), ["R06", "R07", "R08", "R14"])
        self.assertEqual({r["id"]: r["value"] for r in b["rows"] if r["id"] in ("R06", "R08")}, {"R06": "7.109854", "R08": "82.761151"})
        f = [x["finding"] for x in aw.audit(b["gateway"].chain.entries, CTX)["findings"]]
        self.assertIn("TAG_STRIPPED_OR_ALTERED", f)
        self.assertIn("RESULT_WITHOUT_BASIS", f)

    def test_bug_c_side_effect_on_compare(self):
        b = {r["id"]: r for r in aw.bug_c_stripped_tags(CTX)["rows"]}
        self.assertEqual(b["R19"]["status"], "ESCALATED")


class TestOracle(unittest.TestCase):
    def test_all_checks(self):
        res = o.checks()
        self.assertEqual(len(res), 27)
        self.assertEqual([c["id"] for c in res if not c["ok"]], [])

    def test_serialiser_matches(self):
        for e in PA["gateway"].chain.entries[:10]:
            self.assertEqual(o.ser(e), aw.canon(e))

    def test_rounding(self):
        from fractions import Fraction as Fr
        self.assertEqual(o.rnd(Fr(-5, 2), 0), "-3")
        self.assertEqual(o.rnd(Fr(1234565, 1000), 2), "1234.57")

    def test_cli(self):
        r = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch21_agent_workflow/oracle.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-500:])
        r = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch21_agent_workflow/agent_workflow.py")], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout)["acceptance"]["passed"], True)


class ChainingCannotLaunderTags(unittest.TestCase):
    """Edit pass (Checkpoint 32): the Session 21.10 claim, previously verified by hand. A legitimate December
    translation keeps its December date, and a memo total with March AUK assets is refused."""

    def test_december_translation_then_memo_total(self):
        g = gw()
        ace_dec = g.extract("ACE.A.IAS_19.DEC2025")
        fx_dec = g.extract("FX.EURGBP.2025-12-31")
        self.assertEqual((ace_dec["status"], fx_dec["status"]), ("OK", "OK"))
        t = g.reconcile("TRANSLATE", [ace_dec["hash"], fx_dec["hash"]], label="ACE December assets in GBP")
        self.assertEqual(t["status"], "OK")
        res = t["outputs"]["result"]
        self.assertEqual((res["measurement_date"], res["currency"], res["basis"], res["value"]), ("2025-12-31", "GBP", "IAS_19", "61931034.48"))
        auk = g.extract("AUK.A.IAS_19")
        memo = g.reconcile("MEMO_TOTAL", [auk["hash"], t["hash"]], label="Aurelia assets, March AUK plus December ACE")
        self.assertEqual((memo["status"], memo["codes"]), ("REFUSED", ["MEASUREMENT_DATE_MISMATCH"]))

    def test_derived_result_carries_operand_ids(self):
        g = gw()
        t = g.reconcile("TRANSLATE", [g.extract("ACE.A.IAS_19.DEC2025")["hash"], g.extract("FX.EURGBP.2025-12-31")["hash"]], label="x")
        self.assertEqual(t["outputs"]["result"]["operand_ids"], ["ACE.A.IAS_19.DEC2025", "FX.EURGBP.2025-12-31"])
        self.assertTrue(aw.verify_chain(g.chain.entries)["ok"])

    def test_march_pair_still_allowed(self):
        g = gw()
        t = g.reconcile("TRANSLATE", [g.extract("ACE.A.IAS_19")["hash"], g.extract("FX.EURGBP.2026-03-31")["hash"]], label="ACE March assets in GBP")
        memo = g.reconcile("MEMO_TOTAL", [g.extract("AUK.A.IAS_19")["hash"], t["hash"]], label="Aurelia assets, March")
        self.assertEqual(memo["status"], "OK")


if __name__ == "__main__":
    unittest.main()
