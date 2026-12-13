"""Chapter 18 tests: composite (group) dashboard, audience views, tie-outs, RAG rules, acceptance challenge."""
import json
import sys
import unittest
from decimal import Decimal as D
from fractions import Fraction as Fr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch18_composite_dashboard import composite_dashboard as cd  # noqa: E402
from ch18_composite_dashboard import oracle as o  # noqa: E402

CTX = cd.load()
q = cd.q2


def fq(x):
    return D(str(float(o.r2(x)))).quantize(D("0.01"))


class TestFixture(unittest.TestCase):
    def test_fixture_identity(self):
        self.assertEqual(CTX["fixture_id"], "CH18-1.0.0")
        self.assertIn("SYNTHETIC", CTX["synthetic_label"])
        self.assertEqual(CTX["dashboard"]["as_at"], "2026-03-31")
        self.assertEqual(CTX["dashboard"]["reviewer"], "Group Pensions Steering Committee")

    def test_fixture_rebuild_is_deterministic(self):
        import subprocess
        before = (ROOT / "code/ch18_composite_dashboard/fixture_ch18.json").read_bytes()
        subprocess.run([sys.executable, "-W", "error", str(ROOT / "planning/_make_fixture_ch18.py")], check=True, capture_output=True)
        self.assertEqual(before, (ROOT / "code/ch18_composite_dashboard/fixture_ch18.json").read_bytes())

    def test_publication_date_matches_ch15(self):
        from datetime import date
        from ch15_stale_observations import stale_observations as st
        self.assertEqual(str(st.publication_date(st.load(), date(2026, 3, 31))), CTX["dashboard"]["publication"])

    def test_groups_and_plan_types(self):
        self.assertEqual(CTX["groups"]["MERCIA"], ["PLAN_A", "MLDB"])
        self.assertEqual(CTX["groups"]["AURELIA"], ["AUK", "ACE"])
        self.assertEqual(cd.plan(CTX, "NB_DC")["plan_type"], "DC")


class TestUpstreamPins(unittest.TestCase):
    def test_plan_a_ties_ch14_hedge(self):
        from ch14_hedge_effectiveness import hedge_effectiveness as he
        h = he.hedge_ratios(he.load(), "PLAN_A", "TECHNICAL_PROVISIONS")
        self.assertEqual(q(cd.hedge_ratio(CTX, "PLAN_A")), q(h["total"]))
        self.assertEqual(q(cd.amounts(CTX, "PLAN_A", "TECHNICAL_PROVISIONS")["liability"]), q(h["liability"]))

    def test_mldb_ties_ch14(self):
        from ch14_hedge_effectiveness import hedge_effectiveness as he
        m = he.mldb(he.load())["TECHNICAL_PROVISIONS"]
        self.assertEqual(q(cd.hedge_ratio(CTX, "MLDB")), q(m["total"]))
        self.assertEqual(q(cd.hedge_ratio(CTX, "MLDB")), D("89.93"))

    def test_collateral_ties_ch14(self):
        from ch14_hedge_effectiveness import hedge_effectiveness as he
        c = he.load()
        self.assertEqual(q(he.recap_call(c, 100)["call"]), D("171627.41"))
        self.assertEqual(q(cd.plan(CTX, "PLAN_A")["ldi"]["headroom_bp"]), q(he.headroom(c)))

    def test_liquidity_ties_ch17(self):
        from ch17_liquidity_contributions import liquidity_contributions as lc
        r = lc.ch14_reconciliation(lc.load(), 250)
        lq = cd.liquidity(CTX, "PLAN_A")
        self.assertEqual(q(lq["T5_250"]["coverage"]), q(r["coverage_5d"]))
        self.assertEqual(q(lq["T0_250"]["coverage"]), q(r["coverage_same_day"]))
        self.assertEqual(q(-lq["T0_250"]["gap"]), q(r["same_day_shortfall"]))

    def test_ias19_ties_ch16(self):
        from ch16_accounting_presentation import accounting_worksheet as aw
        v = aw.statement_view(aw.ias19_worksheet(aw.load()))
        m = cd.plan(CTX, "PLAN_A")["ias19_movement"]
        self.assertEqual(D(m["pl_charge"]), q(v["pl_total_charge"]))
        self.assertEqual(D(m["oci"]), q(v["oci_total"]))
        self.assertEqual(D(m["closing"]), q(v["closing"]))

    def test_aurelia_ties_ch16(self):
        from ch16_accounting_presentation import accounting_worksheet as aw
        s = aw.aurelia_summary(aw.load())
        self.assertEqual(q(cd.group_dashboard(CTX, "AURELIA", "IAS_19")["net_memo"]), q(s["group"]["closing"]))
        self.assertEqual(q(cd.amounts(CTX, "ACE", "IAS_19")["net"]), q(s["ACE"]["closing"]))

    def test_freshness_ties_ch15(self):
        from ch15_stale_observations import stale_observations as st
        c = st.load()
        b = st.composite_badge(st.plan_a_ledger(c))
        h = cd.composite_header(CTX, ["PLAN_A"])
        self.assertEqual((h["status"], h["stalest_id"]), (b["status"], b["stalest_id"]))

    def test_covenant_ties_ch17(self):
        from ch17_liquidity_contributions import liquidity_contributions as lc
        self.assertEqual(cd.plan(CTX, "MLDB")["covenant"]["status"], lc.recovery_tracker(lc.load(), stress=True)["status"])

    def test_dc_deadlines_tie_ch17(self):
        from ch17_liquidity_contributions import liquidity_contributions as lc
        c = lc.load()
        for r in cd.plan(CTX, "NB_DC")["remittances"]:
            y, m = map(int, r["month"].split("-"))
            self.assertEqual(r["deadline"], str(lc.nb_deadline(c, y, m)))


class TestAmountsAndFX(unittest.TestCase):
    def test_plan_a_both_bases(self):
        self.assertEqual(q(cd.amounts(CTX, "PLAN_A", "IAS_19")["ratio"]), D("107.89"))
        self.assertEqual(q(cd.amounts(CTX, "PLAN_A", "TECHNICAL_PROVISIONS")["ratio"]), D("97.19"))

    def test_ace_translation_at_closing_rate(self):
        x = cd.amounts(CTX, "ACE", "IAS_19")
        self.assertEqual((x["fx_date"], x["fx_rate"]), ("2026-03-31", D("1.1500")))
        self.assertEqual(q(x["assets"]), D("62865739.13"))
        self.assertEqual(q(x["liability"]), D("59913043.48"))

    def test_plan_ratio_invariant_to_one_rate(self):
        x = cd.amounts(CTX, "ACE", "IAS_19")
        self.assertEqual(q(x["ratio"]), q(cd.ratio(x["assets_local"], x["liability_local"])))
        y = cd.amounts(CTX, "ACE", "IAS_19", rate_date="AVERAGE")
        self.assertEqual(q(y["ratio"]), q(x["ratio"]))

    def test_missing_rate_refused(self):
        with self.assertRaises(cd.Refusal) as e:
            cd.amounts(CTX, "ACE", "IAS_19", rate_date="2026-04-01")
        self.assertEqual(e.exception.code, "FX_RATE_UNAVAILABLE")

    def test_basis_unavailable(self):
        with self.assertRaises(cd.Refusal) as e:
            cd.amounts(CTX, "AUK", "TECHNICAL_PROVISIONS")
        self.assertEqual(e.exception.code, "BASIS_UNAVAILABLE")
        with self.assertRaises(cd.Refusal) as e:
            cd.group_dashboard(CTX, "AURELIA", "TECHNICAL_PROVISIONS")
        self.assertEqual(e.exception.code, "BASIS_UNAVAILABLE")

    def test_zero_obligation_refused(self):
        with self.assertRaises(cd.Refusal):
            cd.ratio(1, 0)


class TestGroupDashboard(unittest.TestCase):
    def test_mercia_tp(self):
        g = cd.group_dashboard(CTX, "MERCIA", "TECHNICAL_PROVISIONS")
        self.assertEqual((q(g["total_assets"]), q(g["total_liability"]), q(g["ratio"])), (D("5470000.00"), D("5696072.62"), D("96.03")))
        self.assertEqual((q(g["gross_surplus"]), q(g["gross_deficit"])), (D("0.00"), D("226072.62")))
        self.assertEqual((g["min_plan"][0], q(g["min_plan"][1])), ("MLDB", D("89.93")))
        self.assertEqual(g["notes"], [])

    def test_mercia_ias19_not_netted(self):
        g = cd.group_dashboard(CTX, "MERCIA", "IAS_19")
        self.assertEqual(q(g["ratio"]), D("106.08"))
        self.assertEqual((q(g["gross_surplus"]), q(g["gross_deficit"]), q(g["net_memo"])), (D("340152.41"), D("26647.12"), D("313505.29")))
        self.assertIn("RING_FENCED_SURPLUS_NOT_OFFSET", g["notes"])
        self.assertFalse(g["offset_right"])

    def test_aurelia_ias19(self):
        g = cd.group_dashboard(CTX, "AURELIA", "IAS_19")
        self.assertEqual(q(g["ratio"]), D("100.79"))
        self.assertEqual((q(g["gross_surplus"]), q(g["gross_deficit"])), (D("2952695.65"), D("2150000.00")))
        self.assertEqual(g["min_plan"][0], "AUK")
        self.assertEqual(g["max_plan"][0], "ACE")
        self.assertIn("FX_AT_MEASUREMENT_DATE", g["notes"])

    def test_weighted_identity(self):
        for gr, b in (("MERCIA", "TECHNICAL_PROVISIONS"), ("MERCIA", "IAS_19"), ("AURELIA", "IAS_19")):
            self.assertTrue(cd.group_dashboard(CTX, gr, b)["identity_holds"], gr + b)

    def test_average_rate_moves_group_ratio(self):
        g = cd.group_dashboard(CTX, "AURELIA", "IAS_19", rate_date="AVERAGE")
        self.assertEqual(q(g["ratio"]), D("100.75"))

    def test_dc_in_group_refused(self):
        with self.assertRaises(cd.Refusal) as e:
            cd.group_dashboard(CTX, "NORTHBRIDGE", "IAS_19")
        self.assertEqual(e.exception.code, "INAPPLICABLE_DC_PLAN")

    def test_oracle_groups(self):
        for gr, b in (("MERCIA", "TECHNICAL_PROVISIONS"), ("MERCIA", "IAS_19"), ("AURELIA", "IAS_19")):
            g, og = cd.group_dashboard(CTX, gr, b), o.group(gr, b)
            self.assertEqual(q(g["ratio"]), fq(og["ratio"]))
            self.assertEqual(q(g["gross_deficit"]), fq(og["gd"]))
            self.assertEqual(q(g["gross_surplus"]), fq(og["gs"]))
            self.assertEqual(g["min_plan"][0], og["min"][0])


class TestInvestigationI1(unittest.TestCase):
    def test_i1_numbers(self):
        i = cd.investigation_i1(CTX)
        self.assertEqual((q(i["aggregate"]), q(i["naive_mean"]), q(i["gap_pp"])), (D("86.36"), D("70.00"), D("16.36")))
        self.assertEqual(q(i["obligation_weighted"]), q(i["aggregate"]))
        self.assertEqual(q(i["asset_weighted"]), D("87.89"))

    def test_i1_oracle(self):
        oi = o.i1()
        self.assertEqual(oi["aggregate"], Fr(9500, 110))
        self.assertEqual(oi["naive"], 70)


class TestFreshness(unittest.TestCase):
    def test_header_all_db(self):
        h = cd.composite_header(CTX, ["PLAN_A", "MLDB", "AUK", "ACE"])
        self.assertEqual((h["status"], h["stalest_id"], h["stalest_date"]), ("STALE", "F-PM", "2025-12-31"))
        self.assertEqual((h["oldest_id"], h["oldest_date"]), ("L-ANCHOR", "2025-03-31"))
        self.assertIn("2025-12-31", h["text"])
        self.assertEqual(h["vintages"], [("L-MORT", "2023-03-31", "STALE")])

    def test_vintage_and_immaterial_excluded(self):
        h = cd.composite_header(CTX, ["PLAN_A"])
        self.assertNotIn("L-MORT", h["material_ids"])
        self.assertNotIn("F-CASH", h["material_ids"])

    def test_aurelia_two_date_header(self):
        h = cd.composite_header(CTX, ["AUK", "ACE"])
        self.assertEqual(h["status"], "FRESH")
        self.assertEqual(h["fx_dates"], ["2026-03-31"])
        self.assertIn("31 December 2025 are not used", h["text"])

    def test_mldb_header_aging(self):
        h = cd.composite_header(CTX, ["MLDB"])
        self.assertEqual((h["status"], h["stalest_id"]), ("AGING", "M-COV"))

    def test_oracle_header(self):
        for pids in (["PLAN_A"], ["MLDB"], ["AUK", "ACE"], ["PLAN_A", "MLDB", "AUK", "ACE"]):
            h, oh = cd.composite_header(CTX, pids), o.header(pids)
            self.assertEqual((h["status"], h["stalest_id"]), oh[:2])

    def test_worst_status_empty(self):
        self.assertEqual(cd.worst_status([]), "UNAVAILABLE")


class TestRAG(unittest.TestCase):
    def test_plan_a_dimensions(self):
        r = {k: v["rating"] for k, v in cd.plan_rag(CTX, "PLAN_A").items()}
        self.assertEqual(r, {"FUNDING_TP": "AMBER", "ACCOUNTING_IAS19": "GREEN", "HEDGE": "AMBER", "COLLATERAL_HEADROOM": "GREEN",
                             "LIQUIDITY_T0_100": "RED", "LIQUIDITY_T0_250": "RED", "LIQUIDITY_T5_250": "GREEN", "FRESHNESS": "AMBER"})

    def test_mldb_dimensions(self):
        r = {k: v["rating"] for k, v in cd.plan_rag(CTX, "MLDB").items()}
        self.assertEqual(r, {"FUNDING_TP": "RED", "ACCOUNTING_IAS19": "AMBER", "HEDGE": "RED", "COVENANT": "RED", "FRESHNESS": "AMBER"})
        self.assertNotIn("LIQUIDITY_T0_100", r)

    def test_aurelia_dimensions(self):
        self.assertEqual({k: v["rating"] for k, v in cd.plan_rag(CTX, "AUK").items()}, {"ACCOUNTING_IAS19": "RED", "HEDGE": "GREEN", "FRESHNESS": "GREEN"})
        self.assertEqual({k: v["rating"] for k, v in cd.plan_rag(CTX, "ACE").items()}, {"ACCOUNTING_IAS19": "GREEN", "HEDGE": "AMBER", "FRESHNESS": "GREEN"})

    def test_threshold_edges(self):
        self.assertEqual(cd.rag_funding_tp(CTX, D("100")), "GREEN")
        self.assertEqual(cd.rag_funding_tp(CTX, D("99.999")), "AMBER")
        self.assertEqual(cd.rag_funding_tp(CTX, D("90")), "AMBER")
        self.assertEqual(cd.rag_funding_tp(CTX, D("89.99")), "RED")
        self.assertEqual(cd.rag_liquidity(CTX, D("1.00")), "AMBER")
        self.assertEqual(cd.rag_liquidity(CTX, D("0.9999")), "RED")
        self.assertEqual(cd.rag_hedge(CTX, D("75"), D("80")), "GREEN")
        self.assertEqual(cd.rag_hedge(CTX, D("69.99"), D("80")), "RED")
        self.assertEqual(cd.rag_headroom(CTX, D("349.99")), "AMBER")
        self.assertEqual(cd.rag_ias19(CTX, D("-5"), D("100")), "AMBER")
        self.assertEqual(cd.rag_ias19(CTX, D("-5.01"), D("100")), "RED")

    def test_green_funding_red_liquidity_coexist(self):
        r = cd.plan_rag(CTX, "PLAN_A")
        self.assertEqual(r["ACCOUNTING_IAS19"]["rating"], "GREEN")
        self.assertEqual(r["LIQUIDITY_T0_100"]["rating"], "RED")
        self.assertEqual(q(r["LIQUIDITY_T0_100"]["value"]), D("0.74"))

    def test_escalations(self):
        e = cd.escalations(CTX, "PLAN_A")
        self.assertEqual([x["dimension"] for x in e], ["LIQUIDITY_T0_100", "LIQUIDITY_T0_250"])
        self.assertTrue(all(x["owner"] == "TREASURY_ALCO" and "14:00" in x["when"] for x in e))
        self.assertEqual([x["dimension"] for x in cd.escalations(CTX, "MLDB")], ["FUNDING_TP", "HEDGE", "COVENANT"])
        self.assertEqual(cd.escalations(CTX, "ACE"), [])

    def test_disclosure_banner(self):
        self.assertEqual(cd.disclosures(CTX, "PLAN_A"), ["BANNER F-PM 2025-12-31 STALE"])
        self.assertEqual(cd.disclosures(CTX, "AUK"), [])

    def test_oracle_ratings(self):
        for pid in ("PLAN_A", "MLDB", "AUK", "ACE"):
            self.assertEqual({k: v["rating"] for k, v in cd.plan_rag(CTX, pid).items()}, o.ratings(pid), pid)


class TestLiquidity(unittest.TestCase):
    def test_coverage_and_gaps(self):
        lq = cd.liquidity(CTX, "PLAN_A")
        self.assertEqual((q(lq["T0_100"]["coverage"]), q(lq["T0_100"]["gap"])), (D("0.74"), D("-44627.41")))
        self.assertEqual((q(lq["T0_250"]["coverage"]), q(lq["T0_250"]["gap"])), (D("0.46"), D("-150176.46")))
        self.assertEqual((q(lq["T5_250"]["coverage"]), q(lq["T5_250"]["gap"])), (D("9.43"), D("2336893.68")))
        for v in lq.values():
            self.assertTrue(v["horizon"])

    def test_oracle_liquidity(self):
        ol, lq = o.liquidity(), cd.liquidity(CTX, "PLAN_A")
        for k in ("T0_100", "T0_250", "T5_250"):
            self.assertEqual(q(lq[k]["coverage"]), fq(ol[k]))


class TestTieOuts(unittest.TestCase):
    def test_all_tieouts_pass(self):
        t = cd.tieouts(CTX)
        self.assertEqual([x["id"] for x in t if not x["ok"]], [])
        self.assertEqual(len(t), 32)

    def test_asset_tie_values(self):
        L = cd.ledger(CTX)
        for k in ("PLAN_A.IAS_19.assets", "PLAN_A.TECHNICAL_PROVISIONS.assets", "PLAN_A.ASSETS.classes_total", "PLAN_A.LIQ.tiers_total"):
            self.assertEqual(L[k]["value"], D("4650000"), k)

    def test_tie_detects_tampering(self):
        import copy
        c = copy.deepcopy(CTX)
        c["plans"]["PLAN_A"]["liquidity_view"]["T2_gilts"] = "1019000.00"
        bad = [x["id"] for x in cd.tieouts(c) if not x["ok"]]
        self.assertEqual(bad, ["T03"])

    def test_tie_detects_bad_movement(self):
        import copy
        c = copy.deepcopy(CTX)
        c["plans"]["PLAN_A"]["ias19_movement"]["oci"] = "473736.98"
        self.assertIn("T05", [x["id"] for x in cd.tieouts(c) if not x["ok"]])

    def test_every_fact_labelled(self):
        self.assertTrue(all(f["basis"] for f in cd.ledger(CTX).values()))


class TestViews(unittest.TestCase):
    def test_every_view_meets_contract(self):
        for (view, scope), rows in cd.all_views(CTX).items():
            self.assertEqual(cd.check_view_contract(CTX, view, rows), [], (view, scope))
            self.assertTrue(rows)

    def test_no_contradiction_across_views(self):
        cv = cd.cross_view_consistency(CTX)
        self.assertEqual(cv["conflicts"], [])
        self.assertEqual((cv["facts_shown"], len(cv["shared"])), (56, 18))

    def test_trustee_view_is_tp_only(self):
        rows = cd.build_view(CTX, "TRUSTEE_IRM", "PLAN_A")
        self.assertFalse([r for r in rows if r["basis"] == "IAS_19"])
        self.assertIn("PLAN_A.LIQ.T0_100.coverage", [r["id"] for r in rows])
        self.assertFalse([r for r in rows if r["id"].startswith("MLDB")])

    def test_cfo_view_gross(self):
        ids = [r["id"] for r in cd.build_view(CTX, "CFO_AUDIT", "MERCIA")]
        self.assertIn("MERCIA.IAS_19.gross_deficit", ids)
        self.assertIn("MLDB.IAS_19.net", ids)
        self.assertFalse([i for i in ids if "TECHNICAL_PROVISIONS" in i])

    def test_dc_view_and_refusals(self):
        rows = cd.build_view(CTX, "DC_GOVERNANCE", "NB_DC")
        self.assertEqual([r["id"] for r in rows], ["NB_DC.CONTRIB.closing_accrual", "NB_DC.FUNDS.member_funds"])
        for view in ("TRUSTEE_IRM", "TREASURY_LDI"):
            with self.assertRaises(cd.Refusal) as e:
                cd.build_view(CTX, view, "NB_DC")
            self.assertEqual(e.exception.code, "INAPPLICABLE_DC_PLAN")
        with self.assertRaises(cd.Refusal):
            cd.build_view(CTX, "DC_GOVERNANCE", "PLAN_A")

    def test_contract_catches_foreign_basis(self):
        rows = cd.build_view(CTX, "TRUSTEE_IRM", "PLAN_A") + [dict(cd.ledger(CTX)["PLAN_A.IAS_19.ratio"])]
        bad = cd.check_view_contract(CTX, "TRUSTEE_IRM", rows)
        self.assertTrue(any(b.startswith("BASIS_NOT_IN_CONTRACT") for b in bad))

    def test_contract_catches_edited_value(self):
        rows = cd.build_view(CTX, "TREASURY_LDI", "PLAN_A")
        rows[0] = dict(rows[0], value=D("80"))
        self.assertIn("NOT_FROM_LEDGER PLAN_A.HEDGE.ratio", cd.check_view_contract(CTX, "TREASURY_LDI", rows))


class TestDC(unittest.TestCase):
    def test_dc_dashboard(self):
        dc = cd.dc_dashboard(CTX)
        self.assertEqual([r["status"] for r in dc["remittances"]], ["ON_TIME", "ON_TIME", "NOT_YET_DUE"])
        self.assertEqual([(u["fund"], u["age_bd"], u["status"]) for u in dc["unit_prices"]],
                         [("DEFAULT_LIFESTYLE", 0, "FRESH"), ("GLOBAL_EQUITY", 0, "FRESH"), ("UK_PROPERTY", 4, "STALE")])
        self.assertEqual(dc["months_since_review"], 6)
        self.assertEqual(q(dc["closing_accrual"]), D("107000.00"))
        self.assertEqual({k: v["rating"] for k, v in dc["ratings"].items()}, {"DC_TIMELINESS": "GREEN", "DC_UNIT_PRICE": "AMBER", "DC_DEFAULT_OVERSIGHT": "GREEN"})

    def test_late_remittance_red(self):
        import copy
        c = copy.deepcopy(CTX)
        c["plans"]["NB_DC"]["remittances"][1]["paid"] = "2026-03-23"
        self.assertEqual(cd.dc_dashboard(c)["ratings"]["DC_TIMELINESS"]["rating"], "RED")

    def test_db_panels_refused(self):
        for panel in cd.DB_ONLY_PANELS:
            with self.assertRaises(cd.Refusal) as e:
                cd.refuse_db_panel(CTX, "NB_DC", panel)
            self.assertEqual(e.exception.code, "INAPPLICABLE_DC_PLAN")
        self.assertIsNone(cd.refuse_db_panel(CTX, "NB_DC", "DC_TIMELINESS"))
        self.assertIsNone(cd.refuse_db_panel(CTX, "PLAN_A", "FUNDING_TP"))

    def test_oracle_dc(self):
        od, dc = o.dc(), cd.dc_dashboard(CTX)
        self.assertEqual(od["remittances"], {r["month"]: r["status"] for r in dc["remittances"]})
        self.assertEqual(od["prices"], {u["fund"]: (u["age_bd"], u["status"]) for u in dc["unit_prices"]})

    def test_bd_between_methods_agree(self):
        from datetime import date, timedelta
        a = date(2026, 3, 1)
        for k in range(0, 40):
            self.assertEqual(cd.bd_between(a, a + timedelta(days=k)), o.bd_age(a, a + timedelta(days=k)))


class TestThoughtExperiment(unittest.TestCase):
    def test_profitable_deficit_cross_border(self):
        p = cd.aurelia_profitable_deficit(CTX)
        self.assertEqual(q(p["ace_actual_return_eur"]), D("2124387.00"))
        self.assertEqual(q(p["ace_surplus_change_eur"]), D("-287441.11"))
        self.assertEqual(q(p["ace_surplus_change_gbp"]), D("-129347.11"))
        self.assertEqual(q(p["group_net_change_gbp"]), D("1088125.72"))
        self.assertEqual(q(p["auk_deficit_closing"]), D("2150000.00"))


class TestPlantedBugs(unittest.TestCase):
    def test_bug_a_blended(self):
        a = cd.bug_a_blended(CTX)
        self.assertEqual(a["plans"]["PLAN_A"]["blended"], "AMBER/GREEN")
        self.assertEqual(a["plans"]["PLAN_A"]["hidden_reds"], ["LIQUIDITY_T0_100", "LIQUIDITY_T0_250"])
        self.assertEqual(a["plans"]["ACE"]["blended"], "GREEN")
        self.assertEqual(a["three_panel_example"]["blended"], "AMBER/GREEN")
        self.assertEqual(q(a["groups"]["MERCIA.TECHNICAL_PROVISIONS"]["naive_mean"]), D("93.56"))
        self.assertEqual(q(a["groups"]["AURELIA.IAS_19"]["naive_mean"]), D("99.86"))
        for pid in ("PLAN_A", "MLDB", "AUK", "ACE"):
            m, lab = o.blended(pid)
            self.assertEqual(a["plans"][pid]["blended"], lab)

    def test_bug_b_unlabelled(self):
        b = cd.bug_b_unlabelled(CTX)
        self.assertEqual([q(r["value"]) for r in b["panel"]], [D("107.89"), D("73.31")])
        self.assertEqual(b["codes"], ["BASIS_UNLABELLED"])
        self.assertEqual(tuple(q(x) for x in b["true_pairs"]["TECHNICAL_PROVISIONS"]), (D("97.19"), D("73.31")))
        self.assertEqual(tuple(q(x) for x in b["true_pairs"]["IAS_19"]), (D("107.89"), D("86.14")))
        self.assertEqual(q(b["funded_basis_hedge_tp"]), D("75.43"))
        self.assertEqual(tuple(q(x) for x in b["mldb_claim"]), (D("100.00"), D("89.93")))

    def test_bug_c_header(self):
        c = cd.bug_c_header_date(CTX)
        self.assertEqual(c["codes"], ["FRESHNESS_OVERSTATED", "MEASUREMENT_DATE_MISMATCH"])
        self.assertEqual(q(c["surplus_overstatement"]), D("256000.00"))
        self.assertEqual((q(c["wrong_group_ratio"]), q(c["right_group_ratio"])), (D("101.05"), D("100.79")))
        self.assertEqual(fq(o.ace_local_overstatement()), D("256000.00"))

    def test_check_labels(self):
        self.assertEqual(cd.check_labels([{"basis": "IAS_19"}, {"basis": "TECHNICAL_PROVISIONS"}]), [])
        self.assertEqual(cd.check_labels([{"basis": "IAS_19"}, {"basis": None}]), ["BASIS_UNLABELLED"])


class TestAcceptanceChallenge(unittest.TestCase):
    AC = cd.acceptance_challenge(CTX)

    def test_all_as_expected(self):
        self.assertTrue(self.AC["all_as_expected"])
        self.assertEqual(len(self.AC["results"]), 20)

    def test_accepted_set(self):
        self.assertEqual(self.AC["accepted"], ["P01", "P03", "P06", "P11", "P18"])

    def test_codes(self):
        self.assertEqual(len(self.AC["codes"]), 14)
        self.assertIn("NETTED_RING_FENCED_SURPLUS", self.AC["codes"])

    def test_naive_check_misjudges(self):
        self.assertEqual(len(self.AC["naive_misjudged"]), 15)
        self.assertTrue(all(r["naive_accepts"] for r in self.AC["results"]))

    def test_reported_ratios(self):
        rr = {r["id"]: r["reported_ratio"] for r in self.AC["results"]}
        self.assertEqual((rr["P02"], rr["P05"], rr["P08"], rr["P09"], rr["P10"], rr["P15"], rr["P16"], rr["P20"]),
                         (D("93.56"), D("104.76"), D("100.75"), D("101.05"), D("101.13"), D("100.67"), D("71.40"), D("96.10")))

    def test_oracle_gate_agrees(self):
        for p in cd.panels(CTX):
            self.assertEqual(o.gate(p), cd.gate(CTX, p)[1], p["id"])
            self.assertEqual(o.gate(p), p["expect"], p["id"])

    def test_missing_escalation_refused(self):
        p = [x for x in cd.panels(CTX) if x["id"] == "P18"][0]
        p = dict(p, escalations=[])
        self.assertEqual(cd.gate(CTX, p), (False, "ESCALATION_MISSING"))
        self.assertEqual(o.gate(p), "ESCALATION_MISSING")

    def test_offset_right_changes_p07(self):
        import copy
        c = copy.deepcopy(CTX)
        c["dashboard"]["offset_right"]["AURELIA"] = True
        p = [x for x in cd.panels(c) if x["id"] == "P07"][0]
        self.assertEqual(cd.gate(c, p), (True, None))

    def test_summary_and_fingerprint(self):
        s = cd.summary(CTX)
        self.assertTrue(s["tieouts_ok"])
        self.assertEqual(s["header"], "STALE")
        self.assertEqual(len(cd.fingerprint(CTX)), 16)
        self.assertEqual(o.summary()["mercia_tp"], Fr(9603, 100))


if __name__ == "__main__":
    unittest.main()
