"""Tests for the Chapter 6 membership data lab (fixture CH6-1.0.0)."""
import copy
import json
import random
import subprocess
import sys
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from ch06_membership_data import census_validator as cv  # noqa: E402
from ch06_membership_data import oracle  # noqa: E402

FX = cv.load_fixture()
EX = oracle.expected()


def census(**kw):
    return cv.build_census(FX, **kw)


class OracleAgreement(unittest.TestCase):
    def test_dispositions(self):
        self.assertEqual(census()["disposition"], EX["dispositions"])

    def test_quarantine_reasons(self):
        self.assertEqual(census()["quarantined"], EX["quarantined"])

    def test_accepted_tokens(self):
        self.assertEqual(sorted(census()["accepted"]), EX["accepted_tokens"])

    def test_transfer_dispositions(self):
        led = [e for e in census()["ledger"].entries if e["object"] == "transfer"]
        self.assertEqual({e["id"]: e["action"] for e in led}, EX["transfers"])

    def test_totals(self):
        t = cv.cohort_totals(census(), FX)
        for c in cv.COHORTS:
            n, p, proxy, sal = EX["totals"][c]
            self.assertEqual((t[c]["members"], t[c]["accrued_pension_pa"], t[c]["capitalised_proxy"]), (n, p, proxy))
        self.assertEqual(t["ACTIVE"]["pensionable_salary_total"], EX["totals"]["ACTIVE"][3])
        self.assertEqual((t["TOTAL"]["members"], t["TOTAL"]["accrued_pension_pa"], t["TOTAL"]["capitalised_proxy"]), EX["totals"]["TOTAL"])

    def test_release_cells(self):
        rel = cv.release_dashboard(census(), FX)
        got = {(r["cohort"], r["age_band"]): r["members"] for r in rel["rows"] if r["age_band"] != "ALL"}
        self.assertEqual(got, EX["cells"])

    def test_institutions(self):
        m = cv.mercia_mldb(FX)
        self.assertEqual(m["census"]["quarantined"], EX["mldb"]["quarantined"])
        self.assertEqual(m["totals"]["TOTAL"]["accrued_pension_pa"], EX["mldb"]["totals"]["TOTAL"][1])
        a = cv.aurelia(FX)
        for pid in ("AUK", "ACE"):
            self.assertEqual(a[pid]["totals"]["TOTAL"]["accrued_pension_pa"], EX["aurelia"][pid]["TOTAL"][1])
        nb = cv.northbridge(FX)
        self.assertEqual((nb["contributing_members"], nb["contributions_due"], nb["late_or_missing_exact_restricted"]),
                         (EX["northbridge"]["contributing"], EX["northbridge"]["due"], EX["northbridge"]["late"]))

    def test_oracle_does_not_import_lab(self):
        src = (ROOT / "code/ch06_membership_data/oracle.py").read_text()
        self.assertNotIn("census_validator", src.replace("never imports the lab", ""))


class CohortsAndTotals(unittest.TestCase):
    def test_hand_traced_figures(self):
        t = cv.cohort_totals(census(), FX)
        self.assertEqual([t[c]["members"] for c in cv.COHORTS], [9, 6, 8])
        self.assertEqual(t["ACTIVE"]["pensionable_salary_total"], 441000)
        self.assertEqual([t[c]["accrued_pension_pa"] for c in cv.COHORTS], [171300, 51300, 111300])
        self.assertEqual(t["TOTAL"]["capitalised_proxy"], 6352800)

    def test_active_accrual_formula(self):
        m = census()["accepted"]
        self.assertEqual((m["M-1001"]["service_years"], m["M-1001"]["own_pension_pa"]), (31, 31000))
        self.assertEqual(m["M-1006"]["accrued_pension_pa"], 20400 + 2400)
        self.assertEqual(m["M-1003"]["transfer_credit_pa"], 1800)

    def test_dependant_data_missing_counted_not_imputed(self):
        t = cv.cohort_totals(census(), FX)
        self.assertEqual((t["DEFERRED"]["dependant_data_missing"], t["RETIRED"]["dependant_data_missing"]), (2, 2))
        self.assertIsNone(census()["accepted"]["M-1015"].get("imputed_spouse_age"))

    def test_cohort_dictionary_never_requires_pii(self):
        for entry in cv.cohort_dictionary(FX):
            self.assertFalse(set(entry["required_fields"]) & set(FX["pii_fields"]), entry["cohort"])
            self.assertIn("name", entry["never_required"])
            self.assertIn("birth_year", entry["required_fields"])

    def test_completed_years_boundaries(self):
        from datetime import date
        self.assertEqual(cv.completed_years(date(2006, 4, 1), date(2026, 3, 31)), 19)
        self.assertEqual(cv.completed_years(date(2006, 3, 31), date(2026, 3, 31)), 20)
        self.assertEqual(cv.completed_years(date(2026, 4, 1), date(2026, 3, 31)), 0)

    def test_floats_rejected(self):
        with self.assertRaises(TypeError):
            cv._frac(0.1)

    def test_status_is_the_most_valuable_field(self):
        """Session 6.6: the two readings of quarantined M-1011."""
        base = [r for r in FX["census_rows"] if r["member_token"] == "M-1011"][0]
        as_active = dict(base, pension_in_payment=None)
        as_retired = dict(base, status="RETIRED", status_date="2025-03-31", pensionable_salary=None)
        a = cv.build_census(FX, rows=[as_active], transfers=[])
        r = cv.build_census(FX, rows=[as_retired], transfers=[])
        pa = a["accepted"]["M-1011"]["accrued_pension_pa"]
        self.assertEqual((a["accepted"]["M-1011"]["service_years"], pa), (23, Fraction(57500, 3)))
        self.assertEqual(cv.money(pa * 22), "421,666.67")
        self.assertEqual(r["accepted"]["M-1011"]["accrued_pension_pa"] * 14, 168000)


class ValidationRules(unittest.TestCase):
    def base(self, **over):
        r = {"row_id": "X", "member_token": "M-9999", "status": "ACTIVE", "birth_year": 1980, "service_start": "2005-03-31",
             "status_date": None, "pensionable_salary": 40000, "preserved_pension": None, "pension_in_payment": None,
             "effective_from": "2005-03-31", "known_at": "2026-03-15", "dependant_data": None}
        r.update(over)
        return r

    def test_clean_row_passes(self):
        self.assertEqual(cv.validate_row(self.base(), FX, cv.plan_rules_for(FX)), [])

    def test_each_rule_fires(self):
        pr = cv.plan_rules_for(FX)
        cases = {"DQ01": dict(birth_year=1995), "DQ02": dict(status="DEFERRED", status_date="2004-01-01", preserved_pension=1000),
                 "DQ03": dict(pension_in_payment=500), "DQ04": dict(pensionable_salary=-1), "DQ05": dict(service_start="2027-01-01"),
                 "DQ06": dict(service_start="2012-04-01"), "DQ08": dict(status="RETIRED", pension_in_payment=900),
                 "DQ10": dict(status="PENDING")}
        for code, over in cases.items():
            self.assertIn(code, cv.validate_row(self.base(**over), FX, pr), code)
        self.assertIn("DQ07", cv.validate_row(self.base(), FX, {"closed_to_accrual": True}))

    def test_zero_preserved_allowed_zero_salary_not(self):
        pr = cv.plan_rules_for(FX)
        self.assertNotIn("DQ04", cv.validate_row(self.base(status="DEFERRED", status_date="2019-01-01", preserved_pension=0), FX, pr))
        self.assertIn("DQ04", cv.validate_row(self.base(pensionable_salary=0), FX, pr))

    def test_closure_boundary_is_inclusive(self):
        pr = cv.plan_rules_for(FX)
        self.assertNotIn("DQ06", cv.validate_row(self.base(service_start="2012-03-31"), FX, pr))
        self.assertIn("DQ06", cv.validate_row(self.base(service_start="2012-04-01"), FX, pr))

    def test_multiple_rules_reported_together(self):
        codes = cv.validate_row(self.base(pension_in_payment=100, pensionable_salary=None), FX, cv.plan_rules_for(FX))
        self.assertEqual(codes, ["DQ03", "DQ04"])


class Temporal(unittest.TestCase):
    def test_known_late_leaver_stays_active_at_cutoff(self):
        c = census()
        self.assertEqual(c["accepted"]["M-1008"]["status"], "ACTIVE")
        self.assertEqual(c["disposition"]["C-036"], "NOT_YET_KNOWN")

    def test_moving_cutoff_changes_status_and_totals(self):
        c = census(known_at_cutoff="2026-06-30")
        self.assertEqual(c["accepted"]["M-1008"]["status"], "DEFERRED")
        t = cv.cohort_totals(c, FX)
        self.assertEqual(t["TOTAL"]["capitalised_proxy"], 6352800 - 26600 * 22 + 25650 * 20)
        self.assertEqual(t["TOTAL"]["capitalised_proxy"], EX["totals_cutoff_2026_06_30"]["TOTAL"][2])

    def test_future_effective_version_excluded(self):
        c = census()
        self.assertEqual(c["disposition"]["C-035"], "FUTURE_EFFECTIVE")
        self.assertEqual(c["accepted"]["M-1002"]["status"], "ACTIVE")

    def test_retirement_version_supersedes(self):
        c = census()
        self.assertEqual((c["disposition"]["C-033"], c["disposition"]["C-034"]), ("SUPERSEDED", "SELECTED"))
        self.assertEqual(c["accepted"]["M-1033"]["accrued_pension_pa"], 15000)

    def test_cutoff_before_retirement_known(self):
        c = census(known_at_cutoff="2026-03-19")
        self.assertEqual(c["accepted"]["M-1033"]["status"], "ACTIVE")


class TransferRepair(unittest.TestCase):
    def test_duplicated_transfer_effect(self):
        """Naively accepting TV-SRC-31 three times adds 1 member and 4,800 pa (proxy 100,800)."""
        c = census()
        naive_extra_pa = 2400 + 2400
        naive_extra_proxy = 2400 * 22 + 2400 * 20
        self.assertEqual(naive_extra_proxy, 100800)
        self.assertNotIn("M-1023", c["accepted"])
        self.assertEqual(c["accepted"]["M-1006"]["transfer_credit_pa"], 2400)
        self.assertEqual(naive_extra_pa, 4800)

    def test_near_duplicate_withheld_and_disclosed(self):
        c = census()
        self.assertEqual(c["accepted"]["M-1010"]["transfer_credit_pa"], 0)
        d = cv.withheld_disclosures(c, FX)
        self.assertEqual([(x["source_ref"], x["credit_min_pa"], x["credit_max_pa"], x["proxy_min"], x["proxy_max"]) for x in d],
                         [("TV-SRC-44", 1500, 1530, 33000, 33660)])
        self.assertEqual([tuple(x) for x in EX["near_duplicates"]], [("TV-SRC-44", 1500, 1530)])

    def test_same_amount_different_source_is_not_a_duplicate(self):
        self.assertEqual(census()["accepted"]["M-1003"]["transfer_credit_pa"], 1800)

    def test_repair_invariant_under_shuffle(self):
        for seed in (606, 2026, 31):
            trs = copy.deepcopy(FX["transfers_in"])
            random.Random(seed).shuffle(trs)
            c = census(transfers=trs)
            acts = {e["id"]: e["action"] for e in c["ledger"].entries if e["object"] == "transfer"}
            self.assertEqual(acts, EX["transfers"], seed)

    def test_property_injected_exact_duplicates_never_change_totals(self):
        base = cv.cohort_totals(census(), FX)["TOTAL"]
        rng = random.Random(6006)
        for _ in range(25):
            trs = copy.deepcopy(FX["transfers_in"])
            for _k in range(rng.randint(1, 4)):
                t = dict(rng.choice([x for x in FX["transfers_in"] if x["transfer_id"] in ("T-201", "T-204", "T-207", "T-208")]))
                t["transfer_id"] = f"T-9{rng.randint(10, 99)}{_k}"
                trs.append(t)
            c = census(transfers=trs)
            self.assertEqual(cv.cohort_totals(c, FX)["TOTAL"], base)
            r = c["reconciliation"]
            self.assertEqual(r["transfers_in"], r["transfers_accepted"] + r["transfers_repaired"] + r["transfers_quarantined"])

    def test_unmatched_transfer_quarantined(self):
        trs = copy.deepcopy(FX["transfers_in"]) + [{"transfer_id": "T-299", "member_token": "M-1999", "source_ref": "TV-SRC-99",
                                                     "received_date": "2020-01-01", "amount_gbp": 1000, "credited_pension_pa": 50, "known_at": "2020-02-01"}]
        c = census(transfers=trs)
        self.assertTrue(any(e["id"] == "T-299" and e["rule"] == "UNMATCHED_MEMBER" for e in c["ledger"].entries))


class ReconciliationAndLedger(unittest.TestCase):
    def test_row_identities(self):
        r = census()["reconciliation"]
        self.assertEqual((r["census_rows_in"], r["selected"], r["superseded"], r["future_effective"], r["not_yet_known"]), (36, 33, 1, 1, 1))
        self.assertEqual((r["members_selected"], r["members_accepted"], r["members_quarantined"]), (33, 23, 10))
        self.assertEqual((r["transfers_in"], r["transfers_accepted"], r["transfers_repaired"], r["transfers_quarantined"]), (8, 4, 1, 3))

    def test_every_raw_row_has_one_ledger_entry_with_its_hash(self):
        led = census()["ledger"].entries
        rows = {e["id"]: e for e in led if e["object"] == "census_row"}
        self.assertEqual(len(rows), len(FX["census_rows"]))
        for r in FX["census_rows"]:
            self.assertEqual(rows[r["row_id"]]["raw_sha256"], cv.row_hash(r))
        self.assertEqual(sum(1 for e in led if e["object"] == "transfer"), len(FX["transfers_in"]))

    def test_raw_fixture_never_mutated(self):
        before = json.dumps(FX, sort_keys=True)
        census(); cv.release_dashboard(census(), FX); cv.mercia_mldb(FX); cv.aurelia(FX)
        self.assertEqual(json.dumps(FX, sort_keys=True), before)

    def test_ledger_is_read_only_view(self):
        c = census()
        e = c["ledger"].entries
        e[0]["action"] = "TAMPERED"
        self.assertNotEqual(c["ledger"].entries[0]["action"], "TAMPERED")

    def test_reconciliation_error_raised(self):
        with self.assertRaises(cv.ReconciliationError):
            cv.reconcile([{}], {"x": "SELECTED", "y": "SELECTED"}, {}, {}, {}, [], {"accepted": [], "repaired": [], "quarantined": []})


class DataMinimisationAcceptance(unittest.TestCase):
    """Acceptance challenge: release the aggregate teaching dashboard without requiring a name field."""

    def test_fixture_has_no_direct_identifiers(self):
        blob = json.dumps(FX["census_rows"] + FX["transfers_in"])
        for f in FX["pii_fields"]:
            self.assertNotIn(f'"{f}"', blob)

    def test_release_succeeds_without_name(self):
        rel = cv.release_dashboard(census(), FX)
        self.assertEqual(len(rel["rows"]), 19)
        cv.assert_no_pii(rel, FX["pii_fields"])
        plan = [r for r in rel["rows"] if r["cohort"] == "PLAN"][0]
        self.assertEqual((plan["members"], plan["accrued_pension_pa"]), (23, "333,900"))

    def test_release_rejects_injected_identifier(self):
        with self.assertRaises(cv.PiiExposureError):
            cv.release_dashboard(census(), FX, extra_columns={"name": "TEST-PLACEHOLDER"})
        with self.assertRaises(cv.PiiExposureError):
            cv.release_dashboard(census(), FX, extra_columns={"Postcode": "TEST"})

    def test_release_rejects_pseudonymous_tokens(self):
        with self.assertRaises(cv.PiiExposureError):
            cv.release_dashboard(census(), FX, extra_columns={"example_member": "M-1001"})

    def test_minimise_strips_and_derives_birth_year(self):
        raw = [{"member_token": "M-1001", "name": "TEST-PLACEHOLDER", "date_of_birth": "1970-07-14", "email": "test@example.invalid", "status": "ACTIVE"}]
        out, stripped = cv.minimise(raw, FX["pii_fields"])
        self.assertEqual(out, [{"member_token": "M-1001", "birth_year": 1970, "status": "ACTIVE"}])
        self.assertEqual(stripped, ["date_of_birth", "email", "name"])

    def test_small_cells_suppressed_with_secondary(self):
        rel = cv.release_dashboard(census(), FX)
        cell = {(r["cohort"], r["age_band"]): r for r in rel["rows"]}
        self.assertEqual(cell[("RETIRED", "70+")]["members"], "<5")
        self.assertEqual(cell[("RETIRED", "60-69")]["members"], "<5")  # secondary: 8 - 5 would reveal 3
        self.assertEqual(cell[("ACTIVE", "40-49")]["members"], 5)
        self.assertEqual(cell[("ACTIVE", "40-49")]["accrued_pension_pa"], "81,300")
        for r in rel["rows"]:
            if isinstance(r["members"], int) and 0 < r["members"] < 5:
                self.fail(f"unsuppressed small cell {r}")

    def test_no_suppressed_cell_derivable_from_row_total(self):
        rel = cv.release_dashboard(census(), FX)
        for c in cv.COHORTS:
            hidden = [r for r in rel["rows"] if r["cohort"] == c and r["age_band"] != "ALL" and r["members"] == "<5"]
            self.assertNotEqual(len(hidden), 1, c)

    def test_quarantine_detail_not_in_release(self):
        rel = cv.release_dashboard(census(), FX)
        self.assertEqual(rel["data_quality"]["members_quarantined"], 10)
        self.assertNotIn("DQ0", json.dumps(rel))


class UnmatchedPopulations(unittest.TestCase):
    def test_outer_match_keeps_everyone(self):
        p = cv.reconcile_payroll(census(), FX["payroll_feed"]["rows"])
        self.assertEqual((p["census_only"], p["payroll_only"]), (["M-1008"], ["M-1034"]))
        self.assertEqual((p["inner_join_rows"], p["outer_join_rows"]), (12, 14))
        self.assertEqual(p["matched"], EX["payroll"]["matched"])
        self.assertEqual((p["census_only"], p["payroll_only"]), (EX["payroll"]["census_only"], EX["payroll"]["payroll_only"]))

    def test_payroll_offers_candidate_but_no_auto_imputation(self):
        c = census()
        p = cv.reconcile_payroll(c, FX["payroll_feed"]["rows"])
        self.assertEqual(p["payroll_supplies_missing_salary"], ["M-1012"])
        self.assertIn("M-1012", c["quarantined"])
        self.assertEqual(p["salary_differs"], ["M-1005"])

    def test_headcount_dispute_bridge(self):
        b = cv.headcount_bridge(FX["headcount_dispute"])
        self.assertEqual((b["gap"], b["explained"], b["unexplained"], b["hr_corrected"], b["admin_corrected"], b["agree"]),
                         (14, 14, 0, 1247, 1247, True))
        self.assertEqual((EX["dispute_gap"], EX["dispute_explained"]), (14, 14))


class Institutions(unittest.TestCase):
    def test_mercia_mldb_active_row_is_a_defect(self):
        m = cv.mercia_mldb(FX)
        self.assertEqual(m["census"]["quarantined"], {"M-2006": ["DQ07"]})
        plan = [r for r in m["release"]["rows"] if r["cohort"] == "PLAN"][0]
        self.assertEqual((plan["members"], plan["accrued_pension_pa"]), (5, "50,600"))
        alls = {r["cohort"]: r["members"] for r in m["release"]["rows"] if r["age_band"] == "ALL"}
        self.assertEqual((alls["DEFERRED"], alls["RETIRED"]), ("<5", "<5"))
        act = [r for r in m["release"]["rows"] if r["cohort"] == "ACTIVE" and r["age_band"] == "ALL"][0]
        self.assertEqual((act["members"], act["accrued_pension_pa"]), (0, "0"))  # an empty cohort reveals nothing

    def test_aurelia_local_thresholds_and_currency_hold(self):
        a = cv.aurelia(FX)
        self.assertEqual((a["AUK"]["threshold"], a["ACE"]["threshold"]), (5, 10))
        self.assertEqual(a["combined_salary_total"], "HELD_MIXED_CURRENCY")
        ace = {(r["cohort"], r["age_band"]): r["members"] for r in a["ACE"]["release"]["rows"]}
        self.assertEqual(ace[("ACTIVE", "ALL")], 12)
        self.assertEqual(ace[("ACTIVE", "40-49")], "<10")
        self.assertEqual(a["ACE"]["totals"]["ACTIVE"]["pensionable_salary_total"], 590400)

    def test_northbridge_dc_measures(self):
        nb = cv.northbridge(FX)
        self.assertEqual((nb["roster"], nb["contributing_members"], nb["contributions_due"]), (8, 6, 3549))
        self.assertEqual(nb["late_or_missing"], "<5")

    def test_northbridge_rejects_db_measures(self):
        with self.assertRaises(cv.InapplicableMeasureError) as ctx:
            cv.northbridge(FX, ["accrued_pension_pa"])
        self.assertEqual(ctx.exception.status, "INAPPLICABLE_DC_PLAN")


class PlantedBugs(unittest.TestCase):
    def test_naive_dedupe_collapses_minimised_census(self):
        selected = list(census()["selected"].values())
        self.assertEqual(len(cv.dedupe_naive_by_name_and_dob(selected)), 1)
        self.assertEqual(len(selected), 33)

    def test_silent_drop_loses_near_duplicate_and_writes_nothing(self):
        kept = cv.drop_duplicate_silently(FX["transfers_in"])
        ids = {t["transfer_id"] for t in kept}
        self.assertNotIn("T-206", ids)          # 30,600 credit discarded unseen
        self.assertIn("T-203", ids)             # cross-member duplicate survives: phantom stays
        self.assertEqual(len(kept), 6)
        self.assertNotEqual(len(kept), len(FX["transfers_in"]))  # no ledger: 2 rows unaccounted for

    def test_correct_pipeline_accounts_for_what_the_bug_loses(self):
        r = census()["reconciliation"]
        self.assertEqual(r["transfers_in"], 8)
        self.assertEqual(r["transfers_accepted"] + r["transfers_repaired"] + r["transfers_quarantined"], 8)


class FixtureAndCLI(unittest.TestCase):
    def test_fixture_version(self):
        self.assertEqual(FX["fixture_id"], "CH6-1.0.0")
        self.assertEqual(FX["capitalisation_factors"]["ACTIVE"], 22)

    def test_cli(self):
        out = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch06_membership_data/census_validator.py")],
                             capture_output=True, text=True, check=True).stdout
        self.assertIn("Members 33 = accepted 23 + quarantined 10", out)
        self.assertIn("6,352,800", out)

    def test_tokens_are_pseudonymous_format(self):
        for r in FX["census_rows"]:
            self.assertRegex(r["member_token"], r"^M-\d{4}$")

    def test_pins_ch06_cohort_proxies(self):
        out = subprocess.run([sys.executable, "-W", "error", str(ROOT / "code/ch06_membership_data/census_validator.py")],
                             capture_output=True, text=True, check=True).stdout
        self.assertIn("3,768,600", out)
        self.assertIn("1,026,000", out)
        self.assertIn("1,558,200", out)


if __name__ == "__main__":
    unittest.main()
