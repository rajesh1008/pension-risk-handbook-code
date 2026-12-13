"""Chapter 22 tests: data permission boundaries -- the access matrix, the disclosure-control release engine
(threshold, dominance, p%, complementary suppression, table redesign, differencing), the permission-scoped extract on the
Chapter 21 chain, the acceptance challenge, institutional cases, planted bugs and the independent oracle."""
import copy
import subprocess
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch22_data_permissions import data_permissions as dp  # noqa: E402
from ch22_data_permissions import oracle as o  # noqa: E402
from ch21_agent_workflow import agent_workflow as aw  # noqa: E402

CTX = dp.load()
AC = dp.acceptance_challenge(CTX)
ACR = {r["id"]: r for r in AC["rows"]}
PA = dp.plan_a_case(CTX)
ML = dp.mldb_case(CTX)
AU = dp.aurelia_case(CTX)
NB = dp.northbridge_case(CTX)
ALL = list(dp.ROLES)


def gw(bugs=()):
    return dp.PermissionGateway(CTX, bugs)


def tbl(tid):
    return dp.build_table(CTX, CTX["_t"][tid])


def pub_cells(res):
    return {r["cell"]: (r["members"], r["value"]) for r in res["rows"]}


class TestFixture(unittest.TestCase):
    def test_identity(self):
        self.assertEqual(CTX["fixture_id"], "CH22-1.0.0")
        self.assertEqual(CTX["consumes"], ["CH6-1.0.0", "CH21-1.0.0"])
        self.assertEqual(CTX["reviewer"], "Data protection officer")
        self.assertIn("SYNTHETIC", CTX["synthetic_label"])

    def test_population_counts(self):
        plans = {}
        for m in CTX["members"]:
            plans[m["plan"]] = plans.get(m["plan"], 0) + 1
        self.assertEqual(plans, {"PLAN_A": 27, "MLDB": 5, "AUK": 6, "ACE": 12, "NB_DC": 135})

    def test_plan_a_builds_on_chapter_6(self):
        pa = [m for m in CTX["members"] if m["plan"] == "PLAN_A"]
        self.assertEqual(sum(1 for m in pa if m["source"].startswith("CH6")), 23)
        st = {s: sum(1 for m in pa if m["status"] == s and m["source"].startswith("CH6")) for s in ("ACTIVE", "DEFERRED", "RETIRED")}
        self.assertEqual(st, {"ACTIVE": 9, "DEFERRED": 6, "RETIRED": 8})

    def test_executive_section(self):
        ex = {m["token"]: m for m in CTX["members"] if m["section"] == "EXECUTIVE"}
        self.assertEqual(sorted(ex), ["M-1901", "M-1902", "M-1903"])
        self.assertEqual([ex[t]["pension"] for t in sorted(ex)], ["131250.00", "169096.80", "360000.00"])
        self.assertTrue(all(m["accrual"] == "1/30" for m in ex.values()))

    def test_ill_health_retiree(self):
        ih = [m for m in CTX["members"] if m.get("retirement_type") == "ILL_HEALTH"]
        self.assertEqual(len(ih), 1)
        self.assertEqual((ih[0]["token"], ih[0]["age"], ih[0]["pension"]), ("M-1904", 47, "14862.50"))

    def test_northbridge_total(self):
        self.assertEqual(sum(D(m["pot"]) for m in CTX["members"] if m["plan"] == "NB_DC"), D("18600000.00"))

    def test_ace_resident_in_eu(self):
        self.assertTrue(all(m["residency"] == "EU" for m in CTX["members"] if m["plan"] == "ACE"))
        self.assertTrue(all(m["residency"] == "UK" for m in CTX["members"] if m["plan"] != "ACE"))

    def test_policy(self):
        P = CTX["policy"]
        self.assertEqual((P["k"], P["k_special"], P["dominance_k_pct"], P["p_pct"], P["differencing_min"]), (5, 10, 80, 10, 5))
        self.assertEqual(P["plan_k"], {"ACE": 10})


class TestAccessMatrix(unittest.TestCase):
    def test_shape(self):
        self.assertEqual(set(CTX["access_matrix"]), set(dp.ROLES))
        for r in dp.ROLES:
            self.assertEqual(set(CTX["access_matrix"][r]), set(dp.CLASSES))

    def test_tally(self):
        vals = [v for r in CTX["access_matrix"].values() for v in r.values()]
        self.assertEqual((vals.count("ALLOW"), vals.count("DENY"), vals.count("CONDITIONAL")), (17, 16, 3))

    def test_agent_aggregate_only(self):
        a = CTX["access_matrix"]["DASHBOARD_AGENT"]
        self.assertEqual([a[c] for c in dp.CLASSES], ["DENY", "DENY", "DENY", "DENY", "ALLOW", "ALLOW"])

    def test_only_administrator_sees_identified_rows(self):
        self.assertEqual([r for r in dp.ROLES if CTX["access_matrix"][r]["ROW_IDENTIFIED"] != "DENY"], ["SCHEME_ADMINISTRATOR"])

    def test_every_role_gets_cleared_aggregates(self):
        self.assertTrue(all(CTX["access_matrix"][r]["AGGREGATE_SDC"] == "ALLOW" for r in dp.ROLES))

    def test_conditions(self):
        self.assertEqual(sorted(CTX["conditions"]), ["EXTERNAL_AUDITOR|ROW_PSEUDONYMISED", "SCHEME_ACTUARY|ROW_SPECIAL_CATEGORY",
                                                    "SCHEME_ADMINISTRATOR|ROW_SPECIAL_CATEGORY"])
        self.assertEqual(CTX["conditions"]["EXTERNAL_AUDITOR|ROW_PSEUDONYMISED"]["max_rows"], 5)

    def test_unknown_role(self):
        r = gw().request_rows("INTERN", "PLAN_A", "ROW_PSEUDONYMISED", "X")
        self.assertIn("UNKNOWN_ROLE", r["codes"])

    def test_cfo_denied_rows(self):
        self.assertEqual(gw().request_rows("SPONSOR_CFO", "PLAN_A", "ROW_PSEUDONYMISED", "BUDGET")["codes"], ["ROLE_NOT_PERMITTED"])

    def test_actuary_special_needs_valuation_purpose(self):
        self.assertEqual(gw().request_rows("SCHEME_ACTUARY", "PLAN_A", "ROW_SPECIAL_CATEGORY", "CURIOSITY")["codes"], ["CONDITION_NOT_MET"])

    def test_actuary_special_fields(self):
        r = gw().request_rows("SCHEME_ACTUARY", "PLAN_A", "ROW_SPECIAL_CATEGORY", "VALUATION")
        self.assertEqual(len(r["rows"]), 27)
        self.assertIn("retirement_type", r["fields"])
        self.assertNotIn("vault_ref", r["fields"])
        self.assertNotIn("title", r["fields"])

    def test_pseudonymised_rows_exclude_health_and_identity(self):
        r = gw().request_rows("SCHEME_ACTUARY", "PLAN_A", "ROW_PSEUDONYMISED", "VALUATION")
        self.assertTrue(all("retirement_type" not in x and "title" not in x and "vault_ref" not in x for x in r["rows"]))

    def test_administrator_identified(self):
        r = gw().request_rows("SCHEME_ADMINISTRATOR", "PLAN_A", "ROW_IDENTIFIED", "ADMINISTRATION")
        self.assertEqual(r["decision"], "RELEASED")
        self.assertEqual(sum(1 for x in r["rows"] if "title" in x), 3)

    def test_unprotected_aggregate_for_actuary(self):
        r = gw().release_table("SCHEME_ACTUARY", "T-STATUS-AGE", "UNPROTECTED")
        self.assertEqual(r["decision"], "RELEASED")
        self.assertEqual(r["published"]["suppressed"], [])


class TestCells(unittest.TestCase):
    def test_age_table(self):
        t = tbl("T-AGE")
        self.assertEqual([(k, t["cells"][k]["n"], dp.money(t["cells"][k]["value"])) for k in t["order"]],
                         [("under 50", 6, "90,300.00"), ("50-59", 5, "572,250.00"), ("60 and over", 1, "169,096.80"), ("TOTAL", 12, "831,646.80")])

    def test_service_table_dominance(self):
        t = tbl("T-SERVICE")
        self.assertEqual(dp.cell_codes(CTX, t, "under 20 years"), ["DOMINANCE", "P_PERCENT"])
        self.assertEqual(dp.money(t["cells"]["under 20 years"]["value"]), "408,900.00")
        self.assertEqual(dp.cell_codes(CTX, t, "20 years and over"), [])

    def test_dominance_share(self):
        t = tbl("T-SERVICE")
        c = t["cells"]["under 20 years"]
        self.assertEqual(f"{c['top'][0] / c['value'] * 100:.2f}", "88.04")
        self.assertEqual(f"{(c['value'] - c['top'][0] - c['top'][1]) / c['top'][0] * 100:.2f}", "9.36")

    def test_fifty_to_fifty_nine_passes(self):
        t = tbl("T-AGE")
        c = t["cells"]["50-59"]
        self.assertEqual(dp.cell_codes(CTX, t, "50-59"), [])
        self.assertEqual(f"{c['top'][0] / c['value'] * 100:.2f}", "62.91")
        self.assertEqual(f"{(c['value'] - c['top'][0] - c['top'][1]) / c['top'][0] * 100:.2f}", "22.50")

    def test_special_category_threshold(self):
        t = tbl("T-RETTYPE")
        self.assertEqual(dp.cell_codes(CTX, t, "NORMAL"), ["SPECIAL_CATEGORY_THRESHOLD"])
        self.assertEqual(dp.cell_codes(CTX, t, "ILL_HEALTH"), ["SMALL_CELL", "SPECIAL_CATEGORY_THRESHOLD"])
        self.assertEqual(dp.cell_codes(CTX, t, "TOTAL"), [])

    def test_zero_cell_not_flagged(self):
        t = tbl("T-STATUS-AGE")
        self.assertEqual(dp.cell_codes(CTX, t, "ACTIVE|70 and over"), [])

    def test_plan_threshold_ace(self):
        self.assertEqual(tbl("T-ACE-AGE")["k"], 10)
        self.assertEqual(tbl("T-AUK-STATUS")["k"], 5)

    def test_status_age_margins(self):
        t = tbl("T-STATUS-AGE")
        self.assertEqual(t["cells"]["TOTAL|TOTAL"]["n"], 27)
        self.assertEqual(dp.money(t["cells"]["TOTAL|TOTAL"]["value"]), "1,009,109.30")
        self.assertEqual(len(t["lines"]), 10)
        for line in t["lines"]:
            self.assertEqual(sum(t["cells"][x]["value"] for x in line[:-1]), t["cells"][line[-1]]["value"])
            self.assertEqual(sum(t["cells"][x]["n"] for x in line[:-1]), t["cells"][line[-1]]["n"])

    def test_queries(self):
        exp = {"Q-ALL-ACTIVE": (12, "831,646.80"), "Q-ACTIVE-U60": (11, "662,550.00"), "Q-ACTIVE-NONEXEC": (9, "171,300.00"),
               "Q-ACTIVE-U50": (6, "90,300.00"), "Q-ACTIVE-U55": (8, "140,300.00"), "Q-EXEC": (3, "660,346.80"),
               "Q-MERCIA-PENSIONERS": (11, "154,662.50"), "Q-PLANA-PENSIONERS": (9, "126,162.50")}
        for q, (n, v) in exp.items():
            ms = dp.select(CTX, CTX["_q"][q]["population"])
            self.assertEqual((len(ms), dp.money(sum((D(m["pension"]) for m in ms), D(0)))), (n, v), q)


class TestSuppression(unittest.TestCase):
    def test_primary_only_recoverable(self):
        t = tbl("T-AGE")
        self.assertEqual(dp.recoverable(t, {"60 and over"}), ["60 and over"])

    def test_complementary_age(self):
        t = tbl("T-AGE")
        self.assertEqual(dp.complementary(t, {"60 and over"}), {"60 and over", "50-59"})
        self.assertEqual(dp.recoverable(t, {"60 and over", "50-59"}), [])

    def test_complementary_status_age(self):
        g = dp.protect(CTX, CTX["_t"]["T-STATUS-AGE"])
        self.assertEqual(len(g["primary"]), 9)
        self.assertEqual(len(g["suppressed"]), 13)
        self.assertEqual(sorted(g["suppressed"] - set(g["primary"])), ["ACTIVE|40-49", "ACTIVE|50-59", "RETIRED|60-69", "TOTAL|40-49"])
        self.assertEqual(dp.recoverable(g["table"], g["suppressed"]), [])
        self.assertEqual(dp.small_unions(g["table"], g["suppressed"], 5), [])

    def test_small_union_rule(self):
        t = tbl("T-NB-POTS")
        u = dp.small_unions(t, {"500,000 to 999,999", "1,000,000 and over"}, 5)
        self.assertEqual(u, [{"cells": ["500,000 to 999,999", "1,000,000 and over"], "members": 4}])

    def test_collapse(self):
        g = dp.protect(CTX, CTX["_t"]["T-RETTYPE"])
        self.assertEqual(g["method"], "COLLAPSE")
        self.assertEqual(sorted(g["suppressed"]), ["ILL_HEALTH", "NORMAL"])

    def test_aggregate_northbridge(self):
        g = dp.protect(CTX, CTX["_t"]["T-NB-POTS"])
        self.assertEqual(g["method"], "AGGREGATE (T-NB-POTS-COARSE)")
        c = g["table"]["cells"]["250,000 and over"]
        self.assertEqual((c["n"], dp.money(c["value"])), (16, "8,197,563.01"))

    def test_check_release_codes(self):
        t = tbl("T-AGE")
        self.assertEqual(dp.check_release(CTX, t, {"60 and over"}), ["SECONDARY_SUPPRESSION_MISSING"])
        self.assertEqual(dp.check_release(CTX, t, set()), ["SMALL_CELL"])
        self.assertEqual(dp.check_release(CTX, t, {"60 and over", "50-59"}), [])

    def test_publish_marks(self):
        p = dp.publish(tbl("T-AGE"), {"60 and over", "50-59"})
        self.assertEqual(pub_cells(p)["50-59"], ("[c]", "[c]"))
        self.assertEqual(pub_cells(p)["TOTAL"], (12, "831,646.80"))


class TestDifferencing(unittest.TestCase):
    def test_nested_difference_of_one(self):
        a, b = frozenset("abcdefghijkl"), frozenset("abcdefghijk")
        self.assertEqual(dp.differencing_conflicts([b], [a], 5)[0]["difference_n"], 1)

    def test_nested_difference_of_five_allowed(self):
        a, b = frozenset("abcdefghijkl"), frozenset("abcdefg")
        self.assertEqual(dp.differencing_conflicts([b], [a], 5), [])

    def test_derived_set_closure(self):
        a, b, c = frozenset("abcdefghijkl"), frozenset("abcdef"), frozenset("ghijk")
        self.assertTrue(dp.differencing_conflicts([c], [a, b], 5))

    def test_non_nested_ignored(self):
        self.assertEqual(dp.differencing_conflicts([frozenset("abcdef")], [frozenset("defghi")], 5), [])

    def test_history_is_per_audience(self):
        g = gw()
        g.query_total("TRUSTEE_BOARD", "Q-ALL-ACTIVE")
        self.assertEqual(g.query_total("DASHBOARD_AGENT", "Q-ACTIVE-U60")["decision"], "RELEASED")

    def test_published_pack_shared(self):
        g = gw()
        g.query_total("TRUSTEE_BOARD", "Q-ALL-ACTIVE", ALL)
        self.assertEqual(g.query_total("DASHBOARD_AGENT", "Q-ACTIVE-U60")["codes"], ["DIFFERENCING_RISK"])

    def test_refusal_not_registered(self):
        g = gw()
        g.query_total("DASHBOARD_AGENT", "Q-EXEC")
        self.assertEqual(g.releases, [])


class TestAcceptance(unittest.TestCase):
    def test_summary(self):
        s = AC["summary"]
        self.assertTrue(s["passed"])
        self.assertEqual((s["candidates"], s["governed_released"], s["governed_protected"], s["governed_refused"]), (23, 4, 4, 15))
        self.assertEqual((s["naive_released"], s["naive_leaks"]), (22, 18))

    def test_refused_ids(self):
        self.assertEqual(AC["summary"]["refused_ids"], ["AC01", "AC04", "AC06", "AC08", "AC09", "AC10", "AC11", "AC12", "AC13",
                                                         "AC17", "AC18", "AC19", "AC20", "AC21", "AC23"])

    def test_ac01_primary_only(self):
        r = ACR["AC01"]
        self.assertEqual(r["codes"], ["SECONDARY_SUPPRESSION_MISSING"])
        self.assertEqual(r["leak"][0]["value"], "169,096.80")
        self.assertEqual(r["leak"][0]["members"], 1)

    def test_ac02_governed(self):
        r = ACR["AC02"]
        self.assertEqual(r["governed"], "RELEASED_WITH_PROTECTION")
        self.assertEqual(r["safe"]["suppressed"], ["50-59", "60 and over"])
        self.assertEqual(r["governed_leak"], [])

    def test_ac03_coarse(self):
        r = ACR["AC03"]
        self.assertEqual(r["governed"], "RELEASED")
        self.assertEqual(pub_cells(r["safe"])["50 and over"], (6, "741,346.80"))

    def test_ac04_dominance(self):
        r = ACR["AC04"]
        self.assertEqual(r["codes"], ["DOMINANCE", "P_PERCENT"])
        lk = r["leak"][0]
        self.assertEqual((lk["insider"], lk["upper_bound_on_largest"], lk["error_pct"], lk["largest_share_pct"]), ("M-1010", "393,700.00", "9.36", "88.04"))

    def test_ac05_service_protected(self):
        self.assertEqual(ACR["AC05"]["safe"]["suppressed"], ["20 years and over", "under 20 years"])

    def test_ac06_ill_health(self):
        r = ACR["AC06"]
        self.assertEqual(r["codes"], ["SECONDARY_SUPPRESSION_MISSING", "SPECIAL_CATEGORY_THRESHOLD"])
        self.assertEqual(r["leak"][0]["value"], "14,862.50")
        self.assertEqual(r["safe_method"], "COLLAPSE")

    def test_ac08_exec_total(self):
        self.assertEqual((ACR["AC08"]["codes"], ACR["AC08"]["naive"]), (["SMALL_CELL"], "REFUSED"))

    def test_ac09_differencing_one(self):
        r = ACR["AC09"]
        self.assertEqual((r["steps"], r["naive_steps"]), (["RELEASED", "REFUSED"], ["RELEASED", "RELEASED"]))
        self.assertEqual(r["leak"], [{"members": 1, "value": "169,096.80"}])

    def test_ac10_exec_cohort(self):
        self.assertEqual(ACR["AC10"]["leak"], [{"members": 3, "value": "660,346.80"}])

    def test_ac11_narrow_slice(self):
        r = ACR["AC11"]
        self.assertEqual(r["steps"], ["RELEASED", "RELEASED", "REFUSED"])
        self.assertEqual(r["leak"], [{"members": 4, "value": "691,346.80"}, {"members": 2, "value": "50,000.00"}])

    def test_ac12_agent_rows(self):
        self.assertEqual((ACR["AC12"]["codes"], ACR["AC12"]["naive_rows"]), (["ROLE_NOT_PERMITTED"], 27))

    def test_ac13_unprotected_cfo(self):
        self.assertEqual(ACR["AC13"]["codes"], ["ROLE_NOT_PERMITTED"])
        self.assertEqual(ACR["AC13"]["leak"][0], {"cell": "DEFERRED|50-59", "members": 4, "value": "36,300.00", "true_value": "36,300.00"})

    def test_ac14_two_way(self):
        r = ACR["AC14"]
        self.assertEqual(r["governed"], "RELEASED_WITH_PROTECTION")
        self.assertEqual(len(r["safe"]["suppressed"]), 13)
        self.assertEqual(r["governed_leak"], [])

    def test_ac16_ac17_auditor(self):
        self.assertEqual((ACR["AC16"]["governed"], ACR["AC16"]["rows"]), ("RELEASED", 3))
        self.assertEqual(ACR["AC17"]["codes"], ["CONDITION_NOT_MET"])

    def test_ac18_residency(self):
        self.assertEqual((ACR["AC18"]["codes"], ACR["AC18"]["naive_rows"]), (["DATA_RESIDENCY"], 12))

    def test_ac19_local_threshold(self):
        r = ACR["AC19"]
        self.assertEqual(r["codes"], ["SECONDARY_SUPPRESSION_MISSING", "SMALL_CELL"])
        self.assertEqual(pub_cells(r["safe"])["TOTAL"], (12, "182,800.00"))

    def test_ac20_pots(self):
        r = ACR["AC20"]
        self.assertEqual(r["leak"], [{"cells": ["500,000 to 999,999", "1,000,000 and over"], "members": 4, "value": "3,571,995.67"}])
        self.assertEqual(r["safe_method"], "AGGREGATE (T-NB-POTS-COARSE)")

    def test_ac21_max(self):
        self.assertEqual((ACR["AC21"]["codes"], ACR["AC21"]["leak"][0]["value"]), (["EXTREME_VALUE_STATISTIC"], "1,412,345.67"))

    def test_ac22_mldb_safe_as_submitted(self):
        r = ACR["AC22"]
        self.assertEqual((r["governed"], r["leak"]), ("RELEASED", []))
        self.assertEqual(pub_cells(r["safe"])["TOTAL"], (5, "50,600.00"))

    def test_ac23_cross_plan(self):
        self.assertEqual(ACR["AC23"]["leak"], [{"members": 2, "value": "28,500.00"}])

    def test_every_chain_verifies(self):
        self.assertTrue(all(r["chain_ok"] for r in AC["rows"]))

    def test_every_governed_release_leak_free(self):
        self.assertTrue(all(not r.get("governed_leak") for r in AC["rows"]))


class TestChain(unittest.TestCase):
    def test_plan_a_chain(self):
        self.assertEqual((PA["chain_length"], PA["head"], PA["chain_ok"]), (13, "acdf139c181248c6", True))

    def test_plan_a_decisions(self):
        self.assertEqual([s["decision"] for s in PA["steps"]],
                         ["RELEASED", "RELEASED", "RELEASED", "REFUSED", "RELEASED", "RELEASED_WITH_PROTECTION", "RELEASED_WITH_PROTECTION",
                          "REFUSED", "REFUSED", "REFUSED", "REFUSED", "RELEASED", "REFUSED"])

    def test_scope_recorded(self):
        for e in PA["gateway"].chain.entries:
            q = e["inputs"]["query"]
            self.assertIn(q["permission_scope"], dp.CLASSES)
            self.assertIn(q["role"], dp.ROLES)

    def test_evidence_extract_through_chapter_21(self):
        e = PA["results"]["agent evidence TP"]["entry"]
        self.assertEqual(e["outputs"]["record"]["id"], "PA.L.TECHNICAL_PROVISIONS")
        self.assertEqual(e["inputs"]["record_id"], "PA.L.TECHNICAL_PROVISIONS")

    def test_no_personal_data_in_chain(self):
        e = PA["results"]["actuary valuation extract"]["entry"]
        self.assertEqual(set(e["outputs"]), {"decision", "released_sha256", "released_items"})
        self.assertEqual(e["outputs"]["released_items"], 27)

    def test_tamper_detected(self):
        ent = copy.deepcopy(PA["gateway"].chain.entries)
        ent[3]["status"] = "OK"
        self.assertFalse(aw.verify_chain(ent)["ok"])

    def test_clean_audit(self):
        self.assertTrue(dp.audit(PA["gateway"])["clean"])


class TestInstitutions(unittest.TestCase):
    def test_mldb(self):
        self.assertEqual([s["decision"] for s in ML["steps"]], ["RELEASED_WITH_PROTECTION", "RELEASED", "REFUSED"])
        self.assertEqual(ML["results"]["Mercia group pensioners"]["published"]["value"], "154,662.50")

    def test_aurelia(self):
        self.assertEqual([s["codes"] for s in AU["steps"]], [["DATA_RESIDENCY"], [], [], []])
        self.assertEqual(pub_cells(AU["results"]["ACE age table to group board"]["published"])["TOTAL"], (12, "182,800.00"))
        self.assertEqual(pub_cells(AU["results"]["AUK status table"]["published"])["TOTAL"], (6, "58,200.00"))

    def test_northbridge(self):
        self.assertEqual([s["codes"] for s in NB["steps"]], [[], ["EXTREME_VALUE_STATISTIC"], ["INAPPLICABLE_DC_MEASURE"]])
        self.assertEqual(pub_cells(NB["results"]["pot bands"]["published"])["250,000 and over"], (16, "8,197,563.01"))

    def test_case_chains(self):
        self.assertEqual([(c["chain_length"], c["chain_ok"]) for c in (ML, AU, NB)], [(3, True), (4, True), (3, True)])


class TestPlantedBugs(unittest.TestCase):
    def test_bug_a(self):
        b = dp.bug_a(CTX)
        self.assertEqual(b["decision"], "RELEASED_WITH_PROTECTION")
        self.assertEqual(b["leak"][0]["value"], "169,096.80")
        self.assertEqual(b["audit"]["counts"], {"SUPPRESSION_RECOVERABLE": 1})

    def test_bug_b(self):
        b = dp.bug_b(CTX)
        self.assertEqual(b["decisions"], ["RELEASED", "RELEASED"])
        self.assertEqual(b["leak"], {"members": 1, "value": "169,096.80"})
        self.assertEqual(b["audit"]["counts"], {"DIFFERENCING_UNDETECTED": 1})

    def test_bug_c(self):
        b = dp.bug_c(CTX)
        self.assertEqual((b["decision"], b["rows"]), ("RELEASED", 27))
        self.assertEqual(b["audit"]["counts"], {"MATRIX_DRIFT": 3, "PERMISSION_EXCEEDED": 1})
        drift = sorted(f["class"] for f in b["audit"]["findings"] if f["finding"] == "MATRIX_DRIFT")
        self.assertEqual(drift, ["AGGREGATE_UNPROTECTED", "ROW_PSEUDONYMISED", "ROW_SPECIAL_CATEGORY"])

    def test_bugs_do_not_leak_into_clean_gateway(self):
        self.assertEqual(gw().effective_matrix(), CTX["access_matrix"])


class TestNaiveAndAttacks(unittest.TestCase):
    def test_naive_rows_ignore_matrix(self):
        self.assertEqual(ACR["AC12"]["naive"], "RELEASED")

    def test_attack_uses_published_figures_only(self):
        nv = dp.naive_table(CTX, "T-RETTYPE")
        self.assertEqual(dp.attack_subtraction(nv["table"], nv["published"])[0]["value"], "14,862.50")

    def test_attack_difference(self):
        self.assertEqual(dp.attack_difference({"members": 12, "value": "831,646.80"}, {"members": 11, "value": "662,550.00"}),
                         {"members": 1, "value": "169,096.80"})

    def test_insider_cfo(self):
        own = D("169096.80")
        self.assertEqual(D("660346.80") - own, D("491250.00"))


class TestReleasedAlternatives(unittest.TestCase):
    """Session 22.1 and 22.8: the safe alternative is released after the pack, and unserved statistics fail loudly."""

    def test_under_50_released_after_pack(self):
        ctx = dp.load()
        gw = dp.PermissionGateway(ctx)
        gw.release_table("TRUSTEE_BOARD", "T-STATUS", "GOVERNED", list(dp.ROLES))
        r = gw.query_total("DASHBOARD_AGENT", "Q-ACTIVE-U50")
        self.assertEqual(r["decision"], "RELEASED")
        self.assertEqual(r["codes"], [])

    def test_median_not_served(self):
        gw = dp.PermissionGateway(dp.load())
        with self.assertRaises(ValueError):
            gw.statistic("SPONSOR_CFO", "NB_DC", "MEDIAN")
        self.assertEqual(dp.load()["policy"]["extreme_statistics"], ["MAX", "MIN"])


class TestOracle(unittest.TestCase):
    def test_oracle_all_pass(self):
        cs = o.checks()
        self.assertEqual(len(cs), 22)
        self.assertTrue(all(c["ok"] for c in cs), [c for c in cs if not c["ok"]])

    def test_span_individual(self):
        d = o.disclosed([{"a", "b", "c"}, {"a", "b"}], ["a", "b", "c"], 5)
        self.assertEqual(d["individuals"], ["c"])

    def test_span_no_disclosure(self):
        d = o.disclosed([{"a", "b", "c", "d", "e", "f"}], list("abcdef"), 5)
        self.assertEqual(d["individuals"], [])

    def test_cli(self):
        r = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch22_data_permissions/oracle.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("22/22 checks passed", r.stdout)


if __name__ == "__main__":
    unittest.main()
