import json
import sqlite3
import sys
import unittest
from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code" / "vertical_slice"))

import workflow as wf  # noqa: E402

_OPEN = []


def connect(seed=True):
    """Open a seeded in-memory database and register it for closing (no ResourceWarning)."""
    conn = wf.connect(seed)
    _OPEN.append(conn)
    return conn


def tearDownModule():
    while _OPEN:
        _OPEN.pop().close()

# Independent oracle: hand-derived expectations, no SQL and no workflow code.
ORACLE = {
    "opening": {"deficit": Fraction(13), "ratio": Fraction(93, 106), "pct": "87.74",
                "cash_min": Decimal("-0.7"), "bridge": Decimal("0.7")},
    # 2.0 - 1.2 = 0.8 ; 0.8 - 1.5 = -0.7 ; -0.7 + 0.9 = 0.2
    "hidden_A": {"deficit": Fraction(4), "pct": "93.75"},      # 60 / 64
    "hidden_B_dated": {"obligation": Decimal(50), "date": "2025-12-31"},
    "silent_zero_pct": 156.25,                                  # (60 + 40) / (64 + 0)
}


def params(req):
    return {"plan_ids": json.dumps(list(req.plan_ids)), "purpose": req.purpose,
            "position_date": req.position_date, "known_cutoff": req.known_cutoff}


class Schema(unittest.TestCase):
    def test_schema_creates_five_tables(self):
        conn = connect(seed=False)
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(names, {"plans", "valuation_bases", "asset_positions", "liability_valuations", "cash_obligations"})

    def test_seed_loads_counts(self):
        conn = connect()
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("plans", "valuation_bases", "asset_positions", "liability_valuations", "cash_obligations")}
        self.assertEqual(counts, {"plans": 3, "valuation_bases": 3, "asset_positions": 5,
                                  "liability_valuations": 6, "cash_obligations": 4})

    def test_certified_row_cannot_carry_projection(self):
        conn = connect()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO liability_valuations VALUES ('X','B-MLDB-F-2026','MLDB','2026-03-31','2026-06-30',"
                         "'2026-07-01',1,'GBP','certified','Scheme Actuary','x')")

    def test_interim_flag_requires_method_ref(self):
        conn = connect()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO valuation_bases VALUES ('BX','MLDB','accounting','v1','2026-03-31','2026-03-31',NULL,1,"
                         "NULL,'Actuary','2026-04-01','x')")

    def test_known_at_cannot_precede_position(self):
        conn = connect()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO asset_positions VALUES ('X','MLDB','2026-06-30','2026-06-01',1,'GBP','f',2)")

    def test_foreign_keys_enforced(self):
        conn = connect()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO asset_positions VALUES ('X','NOPE','2026-06-30','2026-07-01',1,'GBP','f',1)")


class Queries(unittest.TestCase):
    def setUp(self):
        self.conn, self.q = connect(), wf.load_queries()

    def test_opening_query_matches_oracle(self):
        row = self.conn.execute(self.q["plan_funded_status"], params(wf.OPENING)).fetchone()
        self.assertEqual(row["status"], "ALIGNED")
        self.assertEqual(Fraction(row["obligation_value_m"]) - Fraction(row["asset_value_m"]), ORACLE["opening"]["deficit"])
        self.assertEqual(f"{row['funded_pct']:.2f}", ORACLE["opening"]["pct"])
        self.assertEqual(row["estimate_flag"], "approved_estimate")

    def test_opening_certified_date(self):
        p = params(replace(wf.OPENING, position_date="2026-03-31"))
        row = self.conn.execute(self.q["plan_funded_status"], p).fetchone()
        self.assertEqual((row["asset_value_m"], row["obligation_value_m"], row["estimate_flag"]), (90, 100, "certified"))
        self.assertEqual(row["funded_pct"], 90.0)

    def test_known_at_cutoff_hides_unreceived_valuation(self):
        p = params(replace(wf.OPENING, position_date="2026-03-31", known_cutoff="2026-04-10"))
        row = self.conn.execute(self.q["plan_funded_status"], p).fetchone()
        self.assertEqual(row["status"], "HOLD_NO_ALIGNED_OBLIGATION")
        self.assertIsNone(row["funded_pct"])

    def test_hidden_case_preserves_null(self):
        rows = {r["plan_id"]: r for r in self.conn.execute(self.q["plan_funded_status"], params(wf.HIDDEN))}
        self.assertEqual(rows["MSPA"]["status"], "ALIGNED")
        self.assertEqual(f"{rows['MSPA']['funded_pct']:.2f}", ORACLE["hidden_A"]["pct"])
        self.assertEqual(rows["MSPB"]["status"], "HOLD_NO_ALIGNED_OBLIGATION")
        self.assertIsNone(rows["MSPB"]["obligation_value_m"])  # unapproved 52m proxy NOT used
        self.assertEqual(rows["MSPB"]["last_formal_date"], ORACLE["hidden_B_dated"]["date"])
        self.assertEqual(rows["MSPB"]["last_formal_obligation_m"], 50)

    def test_combined_held(self):
        row = self.conn.execute(self.q["combined_funded_status"], params(wf.HIDDEN)).fetchone()
        self.assertEqual(row["combined_status"], "HELD")
        self.assertIsNone(row["combined_funded_pct"])

    def test_silent_zero_bug_demonstrated(self):
        bug = self.conn.execute(self.q["combined_funded_status_SILENT_ZERO_BUG"], params(wf.HIDDEN)).fetchone()
        self.assertEqual(bug["combined_funded_pct"], ORACLE["silent_zero_pct"])
        self.assertEqual(bug["combined_deficit_m"], -36)  # a fictitious 36m surplus
        self.assertNotEqual(bug["combined_funded_pct"], None)

    def test_unknown_plan_preserved_as_row(self):
        p = params(replace(wf.HIDDEN, plan_ids=("MSPA", "GHOST")))
        rows = {r["plan_id"]: r["status"] for r in self.conn.execute(self.q["plan_funded_status"], p)}
        self.assertEqual(rows["GHOST"], "REJECT_UNKNOWN_PLAN")


class WorkflowHappyPath(unittest.TestCase):
    def test_opening_case_end_to_end(self):
        case = wf.run(connect(), wf.OPENING)
        self.assertEqual(case.state, wf.State.PACK_DRAFTED)
        r = case.results["MLDB"]
        self.assertEqual(r.funded_ratio, ORACLE["opening"]["ratio"])
        self.assertEqual(r.deficit_m, Decimal(13))
        self.assertIn("rolled estimate", r.measure_label)
        self.assertEqual(case.combined.funded_pct, Decimal("87.74"))
        self.assertEqual(case.cash["MLDB"].minimum_m, ORACLE["opening"]["cash_min"])
        self.assertEqual(case.cash["MLDB"].bridge_m, ORACLE["opening"]["bridge"])
        self.assertEqual([t.step for t in case.transitions], [s.__name__ for s in wf.PIPELINE])
        self.assertEqual(case.pack["status"], "DRAFT")
        self.assertEqual(len(case.reviews), 1)  # confirmation of the roll-forward
        self.assertEqual(next(iter(case.reviews.values())).kind, "CONFIRM_ROLL_FORWARD")

    def test_every_transition_is_auditable(self):
        case = wf.run(connect(), wf.OPENING)
        for t in case.transitions:
            self.assertTrue(t.authority and t.retry_rule and t.postcondition and t.outcome)
            self.assertIsInstance(t.inputs, dict)

    def test_certified_date_needs_no_review(self):
        case = wf.run(connect(), replace(wf.OPENING, position_date="2026-03-31"))
        self.assertEqual(case.results["MLDB"].measure_label, "measured: certified valuation")
        self.assertEqual(case.reviews, {})
        self.assertEqual(case.cash["MLDB"].status, "NO_CASH_DATA")


class HiddenAcceptanceCase(unittest.TestCase):
    def setUp(self):
        self.case = wf.run(connect(), wf.HIDDEN)

    def test_pack_drafted_with_hold(self):
        self.assertEqual(self.case.state, wf.State.PACK_DRAFTED)
        self.assertEqual(self.case.combined.status, "HELD")
        self.assertIsNone(self.case.combined.funded_pct)

    def test_plan_b_dated_obligation_published_separately(self):
        b = self.case.results["MSPB"]
        self.assertEqual(b.status, "HELD")
        self.assertIsNone(b.funded_pct)
        self.assertIsNone(b.deficit_m)
        self.assertEqual(b.dated_obligation_m, ORACLE["hidden_B_dated"]["obligation"])
        self.assertEqual(b.dated_obligation_date, ORACLE["hidden_B_dated"]["date"])
        panel = [p for p in self.case.pack["panels"] if p["plan_id"] == "MSPB"][0]
        self.assertIn("as at 2025-12-31", panel["text"])
        self.assertIn("HELD", panel["text"])

    def test_missing_estimate_never_zero(self):
        for a in self.case.aligned.values():
            self.assertNotEqual(a.obligation_value_m, Decimal(0))
        self.assertNotIn("156.25", self.case.pack["markdown"])
        self.assertNotIn("52", self.case.pack["panels"][1]["text"].split("[")[0])

    def test_plan_a_still_publishable(self):
        a = self.case.results["MSPA"]
        self.assertEqual((a.status, str(a.funded_pct), a.deficit_m), ("PUBLISHABLE", ORACLE["hidden_A"]["pct"], Decimal(4)))

    def test_review_request_names_actuary_and_evidence(self):
        kinds = {r.plan_id: r for r in self.case.reviews.values()}
        self.assertEqual(kinds["MSPB"].kind, "NO_APPROVED_INTERIM_METHOD")
        self.assertEqual(kinds["MSPB"].addressed_to_role, "Scheme Actuary")
        self.assertTrue(any("unapproved_estimate" in e for e in kinds["MSPB"].evidence_refs))

    def test_review_request_idempotent(self):
        before = dict(self.case.reviews)
        self.case.state = wf.State.REVIEW_REQUESTED
        self.case.pack = None
        wf.request_actuary_review(connect(), self.case)
        self.assertEqual(set(before), set(self.case.reviews))


class RejectionAndEscalation(unittest.TestCase):
    def test_cutoff_before_position_rejected(self):
        case = wf.run(connect(), replace(wf.OPENING, known_cutoff="2026-06-01"))
        self.assertEqual(case.state, wf.State.REJECTED)
        self.assertIn("CUTOFF_BEFORE_POSITION", case.transitions[-1].outcome)
        self.assertIsNone(case.pack)

    def test_unknown_plan_rejected(self):
        case = wf.run(connect(), replace(wf.OPENING, plan_ids=("GHOST",)))
        self.assertEqual(case.state, wf.State.REJECTED)

    def test_missing_basis_escalated(self):
        case = wf.run(connect(), replace(wf.OPENING, purpose="accounting"))
        self.assertEqual(case.state, wf.State.ESCALATED)
        self.assertIn("NO_BASIS_FOR_PURPOSE", case.transitions[-1].outcome)

    def test_dc_plan_rejected_for_funded_status(self):
        conn = connect()
        conn.execute("INSERT INTO plans VALUES ('RDC','Retail DC','Synthetic Retail Bank','DC','open','GBP','Board','x')")
        case = wf.run(conn, replace(wf.OPENING, plan_ids=("RDC",)))
        self.assertEqual(case.state, wf.State.REJECTED)
        self.assertIn("DB_MEASURE_ON_DC_PLAN", case.transitions[-1].outcome)

    def test_out_of_order_step_rejected(self):
        case = wf.Case(wf.OPENING)
        with self.assertRaises(wf.Rejected):
            wf.reconcile_sides(connect(), case)
        self.assertEqual(case.state, wf.State.REJECTED)


if __name__ == "__main__":
    unittest.main()
