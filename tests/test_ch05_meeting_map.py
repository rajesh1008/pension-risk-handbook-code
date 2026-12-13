"""Tests for the Chapter 5 meeting map lab (fixture CH5-1.0.0)."""
import random
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from ch05_meeting_map import meeting_map as mm  # noqa: E402
from ch05_meeting_map import oracle  # noqa: E402

FX = mm.load_fixture()
CASES = {c["case_id"]: c for c in FX["routing_cases"]}


class Movement(unittest.TestCase):
    def test_opening_movement(self):
        mv = mm.movement(FX)
        self.assertEqual((mv["deficit_open"], mv["deficit_close"], mv["deficit_change"]), ("10.00m", "13.00m", "+3.00m"))
        self.assertEqual((mv["ratio_open"], mv["ratio_close"]), ("90.00%", "87.74%"))

    def test_assets_up_position_down(self):
        mv = mm.movement(FX)
        self.assertEqual((mv["asset_change"], mv["obligation_change"]), ("+3.00m", "+6.00m"))
        self.assertEqual((mv["asset_change_pct"], mv["obligation_change_pct"]), ("3.33%", "6.00%"))

    def test_expected_block(self):
        e = FX["expected"]
        mv = mm.movement(FX); mv.pop("_exact")
        self.assertEqual(mv, e["movement"])
        self.assertEqual(mm.recovery_illustration(FX), e["recovery_illustration"])
        self.assertEqual(mm.mortality_effect(FX), e["mortality"])

    def test_floats_rejected(self):
        with self.assertRaises(TypeError):
            mm._frac(0.1)


class OracleAgreement(unittest.TestCase):
    def test_arithmetic(self):
        ex = oracle.expected()
        mv = mm.movement(FX); mv.pop("_exact")
        self.assertEqual(mv, ex["movement"])
        self.assertEqual(mm.recovery_illustration(FX), ex["recovery"])
        self.assertEqual(mm.mortality_effect(FX), ex["mortality"])

    def test_authority_matrix_matches_rule_table(self):
        table = {}
        for reg, dt, step, role, ref in FX["rule_table"]:
            table.setdefault((reg, dt), []).append((step, role))
        code = {k: [(s, r) for s, r, _ in v] for k, v in mm.AUTHORITY.items()}
        self.assertEqual(code, table)

    def test_legal_references_match(self):
        refs = {(r[0], r[1], r[2], r[3]): r[4] for r in FX["rule_table"]}
        for (reg, dt), steps in mm.AUTHORITY.items():
            for s, role, ref in steps:
                self.assertEqual(ref, refs[(reg, dt, s, role)])

    def test_routes(self):
        ex = oracle.expected()["routes"]
        for cid, c in CASES.items():
            d = mm.route(c, FX)
            self.assertEqual(d.outcome, ex[cid]["outcome"], cid)
            if d.outcome == "ROUTED":
                self.assertEqual({k: v for k, v in ex[cid].items() if k != "outcome"}, d.roles, cid)
            else:
                self.assertEqual(d.error, ex[cid]["error"], cid)

    def test_random_attempted_approvers(self):
        rng = random.Random(5005)
        for _ in range(300):
            c = dict(rng.choice(FX["routing_cases"]))
            c["attempted_approver"] = rng.choice(mm.ROLES + (None,))
            o = oracle.route(FX, c)
            d = mm.route(c, FX)
            self.assertEqual(d.outcome, o["outcome"], c)
            if d.outcome == "REJECTED":
                self.assertEqual(d.error, o["error"], c)

    def test_oracle_is_independent(self):
        text = (ROOT / "code/ch05_meeting_map/oracle.py").read_text(encoding="utf-8")
        code_lines = [ln for ln in text.splitlines() if ln.strip().startswith(("import", "from"))]
        self.assertFalse(any("meeting_map" in ln for ln in code_lines))


class AcceptanceChallenge(unittest.TestCase):
    def test_all_cases_pass(self):
        self.assertTrue(mm.acceptance_challenge(FX)["passed"])

    def test_funding_assumption_owner(self):
        d = mm.route(CASES["RC-1"], FX)
        self.assertEqual((d.roles["advise"], d.roles["decide"], d.roles["agree"]),
                         ("SCHEME_ACTUARY", "TRUSTEE_BOARD", "SPONSOR_FINANCE"))
        self.assertEqual(d.requested_by, "TREASURY_ALCO")
        self.assertNotEqual(d.owner(), d.requested_by)

    def test_accounting_assumption_owner(self):
        d = mm.route(CASES["RC-2"], FX)
        self.assertEqual((d.roles["decide"], d.roles["review"]), ("SPONSOR_FINANCE", "EXTERNAL_AUDITOR"))
        self.assertNotIn("TRUSTEE_BOARD", d.roles.values())

    def test_treasury_cannot_set_funding_assumption(self):
        d = mm.route(CASES["RC-3"], FX)
        self.assertEqual((d.outcome, d.error), ("REJECTED", "AUTHORITY_VIOLATION"))
        self.assertIn("TRUSTEE_BOARD", d.message)

    def test_trustees_cannot_set_accounting_assumption(self):
        d = mm.route(CASES["RC-4"], FX)
        self.assertEqual((d.outcome, d.error), ("REJECTED", "AUTHORITY_VIOLATION"))

    def test_legal_references_cited(self):
        d = mm.route(CASES["RC-1"], FX)
        refs = " ".join(s[2] for s in d.steps)
        for sec in ("s.230(1)(a)", "s.222(4)(b)", "s.229(1)(a)", "s.223"):
            self.assertIn(sec, refs)


class StateMachine(unittest.TestCase):
    def test_happy_path_funding(self):
        wf = mm.run_happy_path("UK_TRUST_DB", "FUNDING_ASSUMPTION_CHANGE", "TREASURY_ALCO")
        self.assertEqual(wf.status, "EFFECTIVE")
        self.assertEqual([x[0] for x in wf.log], ["PROPOSED", "ADVISE", "DECIDE", "AGREE", "RECORD"])

    def test_intermediate_states(self):
        wf = mm.Workflow.open("UK_TRUST_DB", "FUNDING_ASSUMPTION_CHANGE", "TREASURY_ALCO")
        self.assertEqual(wf.status, "PROPOSED")
        self.assertEqual(wf.act("SCHEME_ACTUARY", "advise"), "AFTER_ADVISE")
        self.assertEqual(wf.act("TRUSTEE_BOARD", "decide"), "AFTER_DECIDE")
        self.assertEqual(wf.act("SPONSOR_FINANCE", "agree"), "AFTER_AGREE")
        self.assertEqual(wf.act("TRUSTEE_BOARD", "record"), "EFFECTIVE")

    def test_decide_before_advice_is_out_of_order(self):
        wf = mm.Workflow.open("UK_TRUST_DB", "FUNDING_ASSUMPTION_CHANGE", "TRUSTEE_BOARD")
        with self.assertRaises(mm.OutOfOrderError):
            wf.act("TRUSTEE_BOARD", "decide")
        self.assertEqual(wf.position, 0)

    def test_treasury_decide_is_authority_violation(self):
        wf = mm.Workflow.open("UK_TRUST_DB", "FUNDING_ASSUMPTION_CHANGE", "TREASURY_ALCO")
        wf.act("SCHEME_ACTUARY", "advise")
        with self.assertRaises(mm.AuthorityViolationError) as cm:
            wf.act("TREASURY_ALCO", "decide")
        self.assertEqual(cm.exception.code, "AUTHORITY_VIOLATION")
        self.assertEqual(cm.exception.detail["required"], ["TRUSTEE_BOARD"])
        self.assertEqual(wf.status, "AFTER_ADVISE")

    def test_actuary_cannot_decide(self):
        wf = mm.Workflow.open("UK_TRUST_DB", "FUNDING_ASSUMPTION_CHANGE", "SCHEME_ACTUARY")
        wf.act("SCHEME_ACTUARY", "advise")
        with self.assertRaises(mm.AuthorityViolationError):
            wf.act("SCHEME_ACTUARY", "decide")

    def test_employer_declines(self):
        wf = mm.Workflow.open("UK_TRUST_DB", "RECOVERY_PLAN_CHANGE", "TRUSTEE_BOARD")
        wf.act("SCHEME_ACTUARY", "advise"); wf.act("TRUSTEE_BOARD", "decide")
        self.assertEqual(wf.act("SPONSOR_FINANCE", "agree", "no"), "DECLINED")
        with self.assertRaises(mm.OutOfOrderError):
            wf.act("TRUSTEE_BOARD", "record")

    def test_step_not_in_workflow(self):
        wf = mm.Workflow.open("UK_TRUST_DB", "LIQUIDITY_BUFFER_CHANGE", "TREASURY_ALCO")
        with self.assertRaises(mm.OutOfOrderError):
            wf.act("SCHEME_ACTUARY", "advise")

    def test_every_matrix_row_has_one_decider_and_ends_in_record(self):
        for key, steps in mm.AUTHORITY.items():
            kinds = [k for k, _, _ in steps]
            self.assertEqual(kinds.count("decide"), 1, key)
            self.assertEqual(kinds[-1], "record", key)
            if "advise" in kinds:
                self.assertLess(kinds.index("advise"), kinds.index("decide"), key)
            self.assertTrue(mm.run_happy_path(key[0], key[1], "TRUSTEE_BOARD").status == "EFFECTIVE")

    def test_random_walks_never_skip_a_step(self):
        rng = random.Random(1995)
        for _ in range(200):
            key = rng.choice(list(mm.AUTHORITY))
            wf = mm.Workflow.open(key[0], key[1], "SPONSOR_FINANCE")
            for _ in range(12):
                kind, role = rng.choice(mm.STEP_KINDS), rng.choice(mm.ROLES)
                before = wf.position
                try:
                    wf.act(role, kind)
                    self.assertEqual((kind, role), wf.steps[before][:2])
                except mm.MeetingMapError:
                    self.assertEqual(wf.position, before)
            self.assertEqual(wf.status == "EFFECTIVE", wf.position == len(wf.steps))

    def test_unknown_requester(self):
        with self.assertRaises(mm.UnknownRouteError):
            mm.Workflow.open("UK_TRUST_DB", "FUNDING_ASSUMPTION_CHANGE", "DASHBOARD_VENDOR")


class Agenda(unittest.TestCase):
    def test_mercia_four_rooms_four_decisions(self):
        items = mm.build_agenda("MERCIA", FX)
        self.assertEqual([i.room for i in items], ["TRUSTEE_BOARD", "SPONSOR_FINANCE", "TREASURY_ALCO", "SCHEME_ACTUARY"])
        self.assertEqual(len({i.decision for i in items}), 4)
        self.assertEqual(len({i.artefact for i in items}), 4)

    def test_rights_follow_matrix(self):
        rooms = {i.room: i for i in mm.build_agenda("MERCIA", FX)}
        self.assertIn("FUNDING_ASSUMPTION_CHANGE", rooms["TRUSTEE_BOARD"].may_decide)
        self.assertIn("ACCOUNTING_ASSUMPTION_CHANGE", rooms["SPONSOR_FINANCE"].may_decide)
        self.assertEqual(rooms["TREASURY_ALCO"].may_decide, ("LIQUIDITY_BUFFER_CHANGE",))
        self.assertEqual(rooms["SCHEME_ACTUARY"].may_decide, ())
        self.assertIn("FUNDING_ASSUMPTION_CHANGE", rooms["TREASURY_ALCO"].may_not_decide)

    def test_sponsor_finance_artefact_is_not_the_funding_card(self):
        rooms = {i.room: i for i in mm.build_agenda("MERCIA", FX)}
        self.assertEqual(rooms["SPONSOR_FINANCE"].purpose, "ACCOUNTING_IAS19")
        self.assertNotEqual(rooms["SPONSOR_FINANCE"].purpose, rooms["TRUSTEE_BOARD"].purpose)


class Institutions(unittest.TestCase):
    def test_aurelia_local_board_owns_eu_funding(self):
        d = mm.route(CASES["RC-5"], FX)
        self.assertEqual((d.roles["decide"], d.roles["consult"]), ("LOCAL_FIDUCIARY_BOARD", "SPONSOR_FINANCE"))
        self.assertIn("owner confirmation needed", d.steps[0][2])

    def test_aurelia_group_cfo_cannot_impose_uk_basis(self):
        d = mm.route(CASES["RC-6"], FX)
        self.assertEqual(d.error, "AUTHORITY_VIOLATION")

    def test_aurelia_agenda_has_two_fiduciary_rooms(self):
        rooms = [(i.room, i.plan_id) for i in mm.build_agenda("AURELIA", FX)]
        self.assertIn(("TRUSTEE_BOARD", "AUR-UK"), rooms)
        self.assertIn(("LOCAL_FIDUCIARY_BOARD", "AUR-EU"), rooms)
        self.assertNotIn(("TRUSTEE_BOARD", "AUR-EU"), rooms)

    def test_northbridge_funding_items_withdrawn(self):
        items = mm.build_agenda("NORTHBRIDGE", FX)
        withdrawn = [i for i in items if i.status == "WITHDRAWN_INAPPLICABLE"]
        self.assertEqual(len(withdrawn), 4)
        live = [i for i in items if i.status == "ON_AGENDA"]
        self.assertEqual([i.room for i in live], ["DC_GOVERNANCE_COMMITTEE"])
        self.assertIn("DEFAULT_FUND_CHANGE", live[0].may_decide)

    def test_northbridge_funding_change_inapplicable(self):
        d = mm.route(CASES["RC-7"], FX)
        self.assertEqual(d.error, "INAPPLICABLE_DECISION")
        with self.assertRaises(mm.InapplicableDecisionError) as cm:
            mm.steps_for("DC_GOVERNANCE", "FUNDING_ASSUMPTION_CHANGE")
        self.assertIn("DC_GOVERNANCE_COMMITTEE", cm.exception.detail["replacement"])

    def test_unknown_route_escalates(self):
        with self.assertRaises(mm.UnknownRouteError):
            mm.steps_for("UK_TRUST_DB", "DEFAULT_FUND_CHANGE")


class PlantedBugs(unittest.TestCase):
    def test_route_by_sender_detected(self):
        wrong = [cid for cid, c in CASES.items()
                 if not mm._matches(mm.route_naive_by_sender(c), c["expect"])]
        self.assertIn("RC-1", wrong)
        self.assertIn("RC-3", wrong)
        self.assertEqual(mm.route_naive_by_sender(CASES["RC-1"]).owner(), "TREASURY_ALCO")

    def test_advice_mistaken_for_decision_detected(self):
        d = mm.approve_on_actuarial_advice(CASES["RC-1"], FX)
        self.assertEqual(d.owner(), "SCHEME_ACTUARY")
        self.assertFalse(mm._matches(d, CASES["RC-1"]["expect"]))

    def test_planted_bugs_not_used(self):
        src = (ROOT / "code/ch05_meeting_map/meeting_map.py").read_text(encoding="utf-8")
        body = src.split("# --------------------------------------------------------------------- planted teaching bugs")[0]
        self.assertNotIn("route_naive_by_sender(", body)
        self.assertNotIn("approve_on_actuarial_advice(", body)


class FixtureAndCLI(unittest.TestCase):
    def test_version(self):
        self.assertEqual(FX["fixture_version"], "CH5-1.0.0")

    def test_cli_runs(self):
        out = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch05_meeting_map/meeting_map.py")],
                             capture_output=True, text=True, check=True).stdout
        self.assertIn("87.74%", out)
        self.assertIn("Acceptance challenge passed: True", out)

    def test_cli_json(self):
        import json
        out = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch05_meeting_map/meeting_map.py"), "--json"],
                             capture_output=True, text=True, check=True).stdout
        self.assertTrue(json.loads(out)["acceptance"]["passed"])

    def test_pins_ch05_mortality_update_86_02(self):
        out = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch05_meeting_map/meeting_map.py")],
                             capture_output=True, text=True, check=True).stdout
        self.assertIn("'ratio_after': '86.02%'", out)


if __name__ == "__main__":
    unittest.main()
