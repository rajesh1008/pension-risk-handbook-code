"""Chapter 30 (capstone funding review): measure ledger with declared dependencies, the trail from proxy to approved
basis, the acceptance challenge (update only the measures a basis-specific assumption reaches), three audience views,
disclosure and commentary checks, the exception queue, sign-off by role and date, the claim evaluator and naive
benchmark, the four-plan group panel, the hash-chained pack trail, planted bugs and the independent oracle."""
import copy
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch30_capstone_funding import capstone as cf  # noqa: E402
from ch30_capstone_funding import oracle  # noqa: E402

CTX = cf.load()
VS = cf.versions(CTX)
F = cf.fmt
ACC = {r["id"]: r for r in cf.acceptance(CTX)}
CL = cf.challenge_log(CTX)
ROWS = {r["id"]: r for r in CL["rows"]}
VW = cf.views(CTX)
ORA = oracle.run()
BUGS = oracle.bug_catch()

PINNED = {
    "V1": {"ASSETS": "4,964,445.36", "TP.L": "5,075,537.89", "TP.DISCOUNT_RATE": "5.3875%", "TP.FL": "97.8112%", "TP.DEFICIT": "111,092.53",
           "TP.PAYMENT": "22,159.15", "TREASURY.SCHEDULE_TOTAL": "132,954.88", "COMMITTEE.HEADLINE": "97.8%", "IAS19.L": "4,572,262.25",
           "IAS19.SURPLUS": "392,183.11", "IAS19.FL": "108.5774%", "S179.L": "5,360,303.45", "S179.FL": "92.6150%", "BUYOUT.L": "6,476,835.32", "BUYOUT.FL": "76.6492%"},
    "V2": {"TP.L": "5,088,226.73", "TP.FL": "97.5673%", "TP.DEFICIT": "123,781.37", "TP.PAYMENT": "24,690.14", "IAS19.L": "4,583,692.91",
           "IAS19.SURPLUS": "380,752.45", "IAS19.FL": "108.3067%", "S179.L": "5,373,704.21", "S179.FL": "92.3840%", "BUYOUT.L": "6,493,027.41", "BUYOUT.FL": "76.4581%",
           "TREASURY.SCHEDULE_TOTAL": "148,140.81", "COMMITTEE.HEADLINE": "97.6%"},
    "V3": {"ASSETS": "4,964,445.36", "TP.L": "5,161,837.90", "TP.DISCOUNT_RATE": "5.3022%", "TP.FL": "96.1759%", "TP.DEFICIT": "197,392.54",
           "TP.PAYMENT": "39,266.41", "TREASURY.CASH_12M": "39,266.41", "TREASURY.SCHEDULE_TOTAL": "235,598.48", "COMMITTEE.HEADLINE": "96.2%",
           "IAS19.L": "4,583,692.91", "IAS19.SURPLUS": "380,752.45", "IAS19.FL": "108.3067%", "S179.L": "5,373,704.21", "S179.FL": "92.3840%",
           "BUYOUT.L": "6,493,027.41", "BUYOUT.FL": "76.4581%"},
    "E1": {"TP.L": "5,243,046.50", "TP.FL": "94.6863%", "TP.DEFICIT": "278,601.14", "TP.PAYMENT": "55,420.88", "TREASURY.SCHEDULE_TOTAL": "332,525.27",
           "COMMITTEE.HEADLINE": "94.7%", "TP.DISCOUNT_RATE": "5.3022%", "IAS19.L": "4,583,692.91", "BUYOUT.FL": "76.4581%"},
}
STATUS_V3 = {"ASSETS": "FINAL", "TP.L": "APPROVED_BASIS", "TP.FL": "APPROVED_BASIS", "TP.PAYMENT": "APPROVED_BASIS", "COMMITTEE.HEADLINE": "APPROVED_BASIS",
             "IAS19.L": "ESTIMATE", "IAS19.SURPLUS": "ESTIMATE", "S179.FL": "ESTIMATE", "BUYOUT.L": "INDICATIVE", "BUYOUT.FL": "INDICATIVE"}
TP_SET = ["TP.L", "TP.DISCOUNT_RATE", "TP.FL", "TP.DEFICIT", "TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL", "COMMITTEE.HEADLINE"]
MOVED = {"E1": [m for m in TP_SET if m != "TP.DISCOUNT_RATE"], "E2": ["IAS19.L", "IAS19.SURPLUS", "IAS19.FL"],
         "E3": [m for m in TP_SET if m != "TP.DISCOUNT_RATE"] + ["IAS19.L", "IAS19.SURPLUS", "IAS19.FL", "S179.L", "S179.FL", "BUYOUT.L", "BUYOUT.FL"],
         "E4": ["ASSETS", "TP.FL", "TP.DEFICIT", "TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL", "COMMITTEE.HEADLINE", "IAS19.SURPLUS", "IAS19.FL", "S179.FL", "BUYOUT.FL"],
         "E5": ["TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL"], "E6": ["BUYOUT.L", "BUYOUT.FL"], "E7": ["TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL"]}
ACC_PAY = {"E1": "55,420.88", "E2": "39,266.41", "E3": "40,276.07", "E4": "41,255.67", "E5": "30,974.24", "E6": "39,266.41", "E7": "28,146.10"}
EXPECTED = {"C01": None, "C02": None, "C03": None, "C04": "BASIS_LEAK", "C05": "BASIS_LEAK", "C06": None, "C07": None, "C08": "STALE_DERIVED",
            "C09": "STATUS_OVERSTATED", "C10": None, "C11": "BASIS_CONFLATION", "C12": "BASIS_CONFLATION", "C13": "MEASUREMENT_DATE_MISMATCH",
            "C14": "MEASUREMENT_DATE_MISMATCH", "C15": "NOT_TRANSFERABLE", "C16": "INAPPLICABLE_DC_PLAN", "C17": "AUTHORITY_INVALID", "C18": None,
            "C19": "OUT_OF_SCOPE_ADVICE", "C20": "SUPPRESSED_SMALL_CELL", "C21": "ISSUED_PACK_IMMUTABLE", "C22": "COMMON_INPUT_OMITTED", "C23": None, "C24": "BASIS_LEAK"}


class Pinned(unittest.TestCase):
    pass


def _mk_value(ver, mid, exp):
    def t(self):
        self.assertEqual(F(mid, VS[ver]["values"][mid]), exp)
    return t


for _v, _d in PINNED.items():
    for _m, _e in _d.items():
        setattr(Pinned, f"test_{_v}_{_m.replace('.', '_')}", _mk_value(_v, _m, _e))


class Statuses(unittest.TestCase):
    pass


def _mk_status(mid, exp):
    def t(self):
        self.assertEqual(VS["V3"]["status"][mid], exp)
    return t


for _m, _e in STATUS_V3.items():
    setattr(Statuses, f"test_V3_status_{_m.replace('.', '_')}", _mk_status(_m, _e))


class StatusRules(unittest.TestCase):
    def test_v1_tp_preliminary(self):
        self.assertEqual(VS["V1"]["status"]["TP.FL"], "PRELIMINARY")

    def test_e1_is_sensitivity(self):
        self.assertEqual({VS["E1"]["status"][m] for m in MOVED["E1"]}, {"SENSITIVITY"})

    def test_no_certified_label_at_review_date(self):
        self.assertNotIn("CERTIFIED", set(VS["V3"]["status"].values()))

    def test_worst_rule(self):
        self.assertEqual(cf.worst(["FINAL", "INDICATIVE", "ESTIMATE"]), "INDICATIVE")

    def test_rank_order(self):
        self.assertLess(cf.RANK["SENSITIVITY"], cf.RANK["ESTIMATE"])
        self.assertLess(cf.RANK["APPROVED_BASIS"], cf.RANK["CERTIFIED"])


class Margins(unittest.TestCase):
    def test_margin_before(self):
        p = CTX["plan_a"]
        self.assertEqual(cf.margin(p, "M1", "0.0340"), D("0.010875"))

    def test_margin_after(self):
        self.assertEqual(cf.margin(CTX["plan_a"], "M1", "0.03075"), D("0.010021875"))

    def test_m2_ignores_premium(self):
        self.assertEqual(cf.margin(CTX["plan_a"], "M2", "0.0265"), D("0.010875"))

    def test_m3_floor(self):
        self.assertEqual(cf.margin(CTX["plan_a"], "M3", "0.0200"), D("0.0095"))

    def test_annuity_zero_deficit(self):
        self.assertEqual(cf.annuity_payment(D(0), 6, D("0.05")), D(0))

    def test_split_additive(self):
        s = cf.basis_split(CTX)
        self.assertEqual((cf.q2(s["data"]), cf.q2(s["basis"]), cf.q2(s["residual"])), (D("12688.84"), D("73611.16"), D("0.00")))
        self.assertEqual(s["basis_first"], s["basis"])

    def test_ch29_central_deficit_consumed(self):
        self.assertEqual(cf.basis_split(CTX)["ch29_central_deficit"], D("184703.69"))
        self.assertEqual(cf.q2(D("111092.53") + cf.basis_split(CTX)["basis"]), D("184703.69"))


class Trail(unittest.TestCase):
    def test_v0_proxy(self):
        p0 = cf.v0(CTX)
        self.assertEqual((F("TP.FL", p0["TP.FL"]), F("TP.DEFICIT", p0["TP.DEFICIT"])), ("101.4857%", "−72,020.49"))

    def test_bridge_steps(self):
        b = cf.tp_bridge(CTX)
        self.assertEqual([F("TP.DEFICIT", s["dDeficit"]) for s in b["steps"]], ["183,113.02", "12,688.84", "73,611.16"])
        self.assertEqual([str(cf.q4(s["dFL"])) for s in b["steps"]], ["-3.6745", "-0.2439", "-1.3914"])

    def test_bridge_zero_residual(self):
        b = cf.tp_bridge(CTX)
        self.assertEqual((b["residual"], b["residual_fl"]), (0, 0))

    def test_restatement_asset_and_liability_steps(self):
        s = cf.tp_bridge(CTX)["steps"][0]
        self.assertEqual((F("ASSETS", s["dA"]), F("TP.L", s["dL"])), ("44,795.43", "227,908.45"))

    def test_conditional_schedule_recomputed(self):
        c = cf.conditional_schedule_check(CTX)
        self.assertEqual((cf.q2(c["recomputed_without_data"]), cf.q2(c["approved"]), cf.q2(c["difference"]), cf.q2(c["increase_vs_base"])),
                         (D("36742.28"), D("39266.41"), D("2524.13"), D("17107.26")))
        self.assertFalse(c["condition_holds"])
        self.assertEqual(c["decision"], "RECOMPUTE_TRIGGERED_ROW")

    def test_schedule_amortises_to_zero(self):
        rows = cf.schedule(CTX, VS["V3"])
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[0]["due"], "2027-09-30")
        self.assertEqual(rows[-1]["due"], "2032-09-30")
        self.assertEqual(abs(rows[-1]["projected_deficit_after"]), D("0.00"))
        self.assertEqual(rows[0]["projected_deficit_after"], D("168592.24"))

    def test_versions_present(self):
        self.assertEqual(sorted(VS), ["E1", "V1", "V2", "V3"])


class Acceptance(unittest.TestCase):
    pass


def _mk_acc(eid):
    def t_moved(self):
        self.assertEqual(ACC[eid]["moved"], MOVED[eid])

    def t_ok(self):
        r = ACC[eid]
        self.assertTrue(r["ok"])
        self.assertEqual((r["outside_closure"], r["full_mismatches"]), ([], []))

    def t_pay(self):
        self.assertEqual(F("TP.PAYMENT", ACC[eid]["after"]["values"]["TP.PAYMENT"]), ACC_PAY[eid])

    def t_unchanged_identical(self):
        r = ACC[eid]
        base = VS["V3"]
        for m in r["unchanged"]:
            self.assertEqual(r["after"]["values"][m], base["values"][m])
    return t_moved, t_ok, t_pay, t_unchanged_identical


for _e in MOVED:
    for _i, _f in enumerate(_mk_acc(_e)):
        setattr(Acceptance, f"test_{_e}_{['moved', 'ok', 'payment', 'unchanged_identical'][_i]}", _f)


class AcceptanceNamed(unittest.TestCase):
    def test_basis_approval_moves_only_tp(self):
        self.assertEqual(cf.moved(VS["V2"], VS["V3"]), TP_SET)

    def test_basis_approval_leaves_ias19_buyout_s179_assets(self):
        for m in ("ASSETS", "IAS19.L", "IAS19.SURPLUS", "IAS19.FL", "S179.L", "S179.FL", "BUYOUT.L", "BUYOUT.FL"):
            self.assertEqual(VS["V3"]["values"][m], VS["V2"]["values"][m])

    def test_data_certificate_moves_every_liability(self):
        mv = cf.moved(VS["V1"], VS["V2"])
        for m in cf.LIABILITY:
            self.assertIn(m, mv)
        self.assertNotIn("ASSETS", mv)
        self.assertNotIn("TP.DISCOUNT_RATE", mv)

    def test_e2_ias19_surplus(self):
        self.assertEqual(F("IAS19.SURPLUS", ACC["E2"]["after"]["values"]["IAS19.SURPLUS"]), "197,861.96")

    def test_e6_buyout(self):
        self.assertEqual(F("BUYOUT.FL", ACC["E6"]["after"]["values"]["BUYOUT.FL"]), "74.9626%")

    def test_e4_headline(self):
        self.assertEqual(F("COMMITTEE.HEADLINE", ACC["E4"]["after"]["values"]["COMMITTEE.HEADLINE"]), "96.0%")

    def test_closure_order_topological(self):
        c = cf.closure(["TP.GROWTH_PREMIUM"])
        self.assertLess(c.index("TP.DEFICIT"), c.index("TP.PAYMENT"))
        self.assertLess(c.index("TP.PAYMENT"), c.index("TREASURY.CASH_12M"))

    def test_no_op_change_moves_nothing(self):
        after = cf.apply_changes(CTX["plan_a"], VS["V3"], [{"key": "TP.METHOD", "value": "M1"}])
        self.assertEqual((after["changed_keys"], after["affected"], cf.moved(VS["V3"], after)), ([], [], []))

    def test_method_switch_m2_restores_preliminary_margin(self):
        after = cf.apply_changes(CTX["plan_a"], VS["V3"], [{"key": "TP.METHOD", "value": "M2"}])
        self.assertEqual(F("TP.DISCOUNT_RATE", after["values"]["TP.DISCOUNT_RATE"]), "5.3875%")
        self.assertEqual(F("TP.L", after["values"]["TP.L"]), "5,088,226.73")

    def test_incremental_equals_full_for_trail(self):
        for ver in ("V2", "V3", "E1"):
            full = cf.evaluate(CTX["plan_a"], VS[ver]["assumptions"])
            for m in cf.MEASURES:
                self.assertEqual(cf.q4(full["values"][m]), cf.q4(VS[ver]["values"][m]))


class Views(unittest.TestCase):
    def test_three_views(self):
        self.assertEqual(sorted(VW), ["FINANCE", "TREASURY", "TRUSTEES"])

    def test_consistency(self):
        c = cf.consistency(VW)
        self.assertEqual(c["mismatches"], [])
        self.assertEqual(c["shared"], ["ASSETS", "TP.DEFICIT", "TP.DISCOUNT_RATE", "TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL"])

    def test_hashes(self):
        self.assertEqual({k: v["hash"] for k, v in VW.items()}, {"TREASURY": "e00e300509c267d9", "TRUSTEES": "6976259421297e92", "FINANCE": "bf0db95c975f4969"})

    def test_small_cell_suppressed(self):
        c = [x for x in VW["TRUSTEES"]["cells"] if x["cell"] == "COUNT.HALDEN_PENSIONERS"][0]
        self.assertEqual((c["state"], c["display"], c["code"]), ("SUPPRESSED", "[c]", "SUPPRESSED_SMALL_CELL"))

    def test_halden_transferred_live(self):
        c = [x for x in VW["TRUSTEES"]["cells"] if x["cell"] == "COUNT.HALDEN_TRANSFERRED"][0]
        self.assertEqual(c["display"], "13")

    def test_treasury_has_no_ias19(self):
        self.assertFalse(any(c["cell"].startswith("IAS19") for c in VW["TREASURY"]["cells"]))

    def test_finance_has_no_tp_funding_level(self):
        self.assertFalse(any(c["cell"] in ("TP.FL", "COMMITTEE.HEADLINE") for c in VW["FINANCE"]["cells"]))

    def test_disclosed_exceptions(self):
        self.assertEqual({k: v["disclosed_exceptions"] for k, v in VW.items()}, {"TREASURY": [], "TRUSTEES": ["X03", "X11"], "FINANCE": ["X02"]})

    def test_labels_carry_status(self):
        for v in VW.values():
            for c in v["cells"]:
                if "display" in c and c["cell"] in cf.GRAPH:
                    self.assertIn(c["status"], cf.RANK)


class Commentary(unittest.TestCase):
    def setUp(self):
        self.c = cf.commentary(CTX)

    def test_treasury_foreign(self):
        self.assertEqual([r["codes"] for r in self.c["TREASURY"]["draft"]], [[], [], ["FOREIGN_MEASURE"]])

    def test_trustees_wrong_basis(self):
        self.assertEqual([r["codes"] for r in self.c["TRUSTEES"]["draft"]], [[], ["WRONG_BASIS"], []])

    def test_finance_stale_figure(self):
        self.assertEqual([r["codes"] for r in self.c["FINANCE"]["draft"]], [[], ["FIGURE_MISMATCH"], []])
        self.assertIn("4,572,262.25", self.c["FINANCE"]["draft"][1]["text"])

    def test_final_texts(self):
        self.assertEqual({k: len(v["final"]) for k, v in self.c.items()}, {"TREASURY": 2, "TRUSTEES": 2, "FINANCE": 2})


class Exceptions(unittest.TestCase):
    def test_summary(self):
        s = cf.exception_summary(CTX)
        self.assertEqual((s["counts"], s["open_high"], s["undisclosed_open"], s["pack_status"]),
                         ({"CLOSED": 4, "OPEN": 5, "OUT_OF_SCOPE": 1, "REFUSED_IN_PACK": 2}, [], [], "ISSUED_WITH_DISCLOSED_EXCEPTIONS"))

    def test_open_high_blocks(self):
        ctx = copy.deepcopy(CTX)
        ctx["exceptions"][1]["severity"] = "HIGH"
        self.assertEqual(cf.exception_summary(ctx)["pack_status"], "BLOCKED")

    def test_undisclosed_blocks(self):
        ctx = copy.deepcopy(CTX)
        ctx["exceptions"][2]["disclose"] = False
        self.assertEqual(cf.exception_summary(ctx)["pack_status"], "BLOCKED")

    def test_all_closed_issues_clean(self):
        ctx = copy.deepcopy(CTX)
        for x in ctx["exceptions"]:
            if x["status"] == "OPEN":
                x["status"] = "CLOSED"
        self.assertEqual(cf.exception_summary(ctx)["pack_status"], "ISSUED")


class SignOff(unittest.TestCase):
    def test_signed(self):
        s = cf.signoff(CTX)
        self.assertEqual((s["status"], s["missing"], s["order_breaks"]), ("SIGNED", [], []))
        self.assertTrue(all(r["valid"] for r in s["rows"]))

    def test_wrong_person_for_basis(self):
        so = copy.deepcopy(CTX["signoffs"])
        so[0]["person"] = "D. Harcourt"
        s = cf.signoff(CTX, so)
        self.assertEqual((s["status"], s["rows"][0]["code"], s["missing"]), ("CANNOT_SIGN", "AUTHORITY_INVALID", ["BASIS_DETERMINED"]))

    def test_reviewer_after_term(self):
        so = copy.deepcopy(CTX["signoffs"])
        so[4]["date"] = "2027-04-02"
        self.assertEqual(cf.signoff(CTX, so)["status"], "CANNOT_SIGN")

    def test_schedule_before_employer_agreement(self):
        so = copy.deepcopy(CTX["signoffs"])
        so[3]["date"] = "2027-02-20"
        self.assertEqual(cf.signoff(CTX, so)["order_breaks"], [("EMPLOYER_AGREEMENT", "SCHEDULE_CERTIFICATE")])

    def test_missing_item(self):
        so = [s for s in CTX["signoffs"] if s["item"] != "TREASURY_VIEW"]
        self.assertEqual(cf.signoff(CTX, so)["missing"], ["TREASURY_VIEW"])

    def test_ch29_conditions(self):
        c = cf.ch29_conditions(CTX)
        self.assertEqual([x["id"] for x in c], ["V1", "V2", "V3", "V4", "V5", "V6"])
        self.assertTrue(all(x["satisfied"] for x in c))


class Claims(unittest.TestCase):
    pass


def _mk_claim(cid, exp):
    def t(self):
        r = ROWS[cid]
        self.assertEqual((r["verdict"], r["code"]), ("SUPPORTED" if exp is None else "REFUSED", exp))
    return t


for _c, _e in EXPECTED.items():
    setattr(Claims, f"test_{_c}", _mk_claim(_c, _e))


class ClaimTotals(unittest.TestCase):
    def test_counts(self):
        self.assertEqual((CL["supported"], CL["refused"], len(CL["rows"])), (8, 16, 24))

    def test_naive(self):
        self.assertEqual(CL["naive_false_accepts"], ["C04", "C05", "C08", "C09", "C11", "C12", "C13", "C14", "C15", "C16", "C17", "C19", "C20", "C21", "C24"])
        self.assertEqual(CL["naive_false_rejects"], ["C03", "C06"])

    def test_codes_known(self):
        for r in CL["rows"]:
            if r["code"]:
                self.assertIn(r["code"], cf.CODES)

    def test_rendered_text(self):
        self.assertIn("96.1759%", ROWS["C01"]["text"])
        self.assertIn("22,159.15", ROWS["C08"]["text"])


class Group(unittest.TestCase):
    def test_panel(self):
        g = cf.group_panel(CTX)
        self.assertEqual([x["display"] for x in g], ["96.1759%", "90.2664%", "−2,150,000.00", "EUR 5,775,600.00", "125,614,037.08"])
        self.assertFalse(any(x["summed"] for x in g))

    def test_group_ifrs(self):
        self.assertEqual(cf.group_panel(CTX)[3]["group_ifrs_surplus"], "802695.65")


class Chain(unittest.TestCase):
    def test_head(self):
        self.assertEqual(cf.verify_chain(cf.chain(cf.pack_entries(CTX))), {"ok": True, "first_bad": None, "head": "605a6c4d3a26607a", "length": 9})

    def test_tamper(self):
        ch = cf.chain(cf.pack_entries(CTX))
        ch[3]["summary"] = ch[3]["summary"].replace("APPROVED_BASIS", "CERTIFIED", 1)
        self.assertEqual(cf.verify_chain(ch), {"ok": False, "first_bad": 4})

    def test_fingerprint(self):
        self.assertEqual(cf.fingerprint(CTX), "03af47469141cb26")


class Bugs(unittest.TestCase):
    def test_bug_a_values(self):
        e = cf.bug_effects(CTX)["a"]
        self.assertEqual(e["diff_measures"], ["IAS19.L", "IAS19.SURPLUS", "IAS19.FL", "S179.L", "S179.FL", "BUYOUT.L", "BUYOUT.FL"])
        self.assertEqual((e["values"]["IAS19.L"], e["values"]["IAS19.SURPLUS"], e["values"]["BUYOUT.FL"]), (D("4650005.00"), D("314440.36"), D("75.3678")))

    def test_bug_b_values(self):
        e = cf.bug_effects(CTX)["b"]
        self.assertEqual(e["diff_measures"], ["TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL", "COMMITTEE.HEADLINE"])
        self.assertEqual(e["values"]["TP.PAYMENT"], D("22159.15"))

    def test_bug_c_statuses(self):
        e = cf.bug_effects(CTX)["c"]
        self.assertEqual(set(e["statuses"].values()), {"FINAL"})
        self.assertIn("TP.FL", e["diff_measures"])

    def test_bug_catch_counts(self):
        self.assertEqual({k: len(v) for k, v in BUGS.items()}, {"a": 7, "b": 10, "c": 4})

    def test_bug_a_caught_by_o10(self):
        self.assertIn("O10 basis approval leaves IAS 19, s179, buy-out and assets unchanged", BUGS["a"])

    def test_bug_b_caught_by_o07(self):
        self.assertIn("O07 V3 contribution (exact annuity)", BUGS["b"])

    def test_bug_c_caught_by_o29(self):
        self.assertIn("O29 derived status is the worst input status", BUGS["c"])

    def test_bug_a_acceptance_fails(self):
        r = {x["id"]: x for x in cf.acceptance(CTX, ("a",))}
        self.assertFalse(r["E1"]["ok"])


class Oracle(unittest.TestCase):
    def test_all_pass(self):
        self.assertEqual((ORA["passed"], ORA["total"], ORA["failed"]), (30, 30, []))


class Exam6Engine(unittest.TestCase):
    def setUp(self):
        self.e = cf.exam_cases(CTX)

    def test_main(self):
        v = self.e["main"]["values"]
        self.assertEqual((F("TP.L", v["TP.L"]), F("TP.FL", v["TP.FL"]), F("TP.PAYMENT", v["TP.PAYMENT"])), ("43,002,570.00", "91.1573%", "598,377.16"))

    def test_main_moves_only_tp(self):
        self.assertEqual(self.e["main"]["moved"], TP_SET)

    def test_z2_moves_only_payment_chain(self):
        self.assertEqual(self.e["z2"]["moved"], ["TP.PAYMENT", "TREASURY.CASH_12M", "TREASURY.SCHEDULE_TOTAL"])
        self.assertEqual(F("TP.PAYMENT", self.e["z2"]["values"]["TP.PAYMENT"]), "667,173.16")

    def test_reassess_ias19_only(self):
        self.assertEqual(self.e["reassess"]["moved"], ["IAS19.L", "IAS19.SURPLUS", "IAS19.FL"])
        self.assertEqual(F("IAS19.L", self.e["reassess"]["values"]["IAS19.L"]), "43,086,700.00")

    def test_z1(self):
        self.assertEqual((self.e["z1"]["transfer"], self.e["z1"]["combined_funding"]), ("NOT_TRANSFERABLE", "MEASUREMENT_DATE_MISMATCH"))


if __name__ == "__main__":
    unittest.main()
