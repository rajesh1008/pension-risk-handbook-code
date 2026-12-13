#!/usr/bin/env python3
"""One-off builder for code/ch07_benefit_schedule/fixture_ch07.json (CH7-1.0.0).

Takes the Chapter 6 accepted census (CH6-1.0.0) and freezes the fields the benefit schedule needs into a
snapshot, so the Chapter 7 oracle never has to import the Chapter 6 lab. The lab re-derives the snapshot from
the live CH6 pipeline and refuses to run if the two disagree (reconcile_with_ch06).
"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch06_membership_data import census_validator as cv

fx6 = cv.load_fixture()
c = cv.build_census(fx6)
rows = {r["row_id"]: r for r in fx6["census_rows"]}
tr_dates = {}
for t in c["transfers"]["accepted"]:
    tr_dates.setdefault(t["member_token"], []).append({"transfer_id": t["transfer_id"], "received_date": t["received_date"], "credited_pension_pa": t["credited_pension_pa"]})
snap = []
for tok, m in sorted(c["accepted"].items()):
    r = rows[m["row_id"]]
    snap.append({"member_token": tok, "row_id": m["row_id"], "status": m["status"], "birth_year": m["birth_year"],
                 "service_start": r["service_start"], "status_date": r["status_date"],
                 "pensionable_salary": int(m["pensionable_salary"]) if m["pensionable_salary"] is not None else None,
                 "own_pension_pa": int(m["own_pension_pa"]), "transfer_credit_pa": int(m["transfer_credit_pa"]),
                 "transfer_credits": tr_dates.get(tok, []) if m["status"] != "RETIRED" else [],
                 "dependant_data": m["dependant_data"]})
mldb = cv.mercia_mldb(fx6)
mrows = {r["member_token"]: r for r in fx6["institutions"]["mercia_mldb"]["rows"]}
mldb_snap = []
for tok, m in sorted(mldb["census"]["accepted"].items()):
    r = mrows[tok]
    mldb_snap.append({"member_token": tok, "status": m["status"], "birth_year": m["birth_year"], "service_start": r["service_start"],
                      "status_date": r["status_date"], "pensionable_salary": None, "own_pension_pa": int(m["own_pension_pa"]),
                      "transfer_credit_pa": 0, "transfer_credits": [], "dependant_data": m["dependant_data"]})

fx = {
 "fixture_id": "CH7-1.0.0",
 "created": "2026-12-12",
 "description": "Synthetic benefit rules, teaching assumptions and boundary panels for the Chapter 7 benefit cash-flow schedule. Consumes the CH6-1.0.0 accepted census of Mercia Staff Plan A (23 members: 9 active, 6 deferred, 8 retired) as a frozen snapshot that the lab reconciles to the live Chapter 6 pipeline. No real personal data; birth year only.",
 "evidence_label": "derived under stated assumptions",
 "consumes": {"fixture": "CH6-1.0.0", "valuation_date": "2026-03-31", "known_at_cutoff": "2026-04-30",
              "expected_counts": {"ACTIVE": 9, "DEFERRED": 6, "RETIRED": 8},
              "expected_accrued_pa": {"ACTIVE": 171300, "DEFERRED": 51300, "RETIRED": 111300, "TOTAL": 333900}},
 "valuation_date": "2026-03-31",
 "plan_year_start": "04-01",
 "conventions": {
   "birthday": "each member is treated as attaining each birthday on 31 March of the year (birth year only is held); normal pension age is therefore reached on 31 March and the pension is first payable in the plan year beginning the next day",
   "service": "ANNIVERSARY: service from date S to date E is the number of completed anniversaries of S on or before E plus remaining days / 365 (consistent with CH6 completed years)",
   "vesting_date": "ANNIVERSARY: the qualifying period is completed on the anniversary of the service start; vested at the valuation date if and only if vesting_date <= valuation_date",
   "alternative_vesting_convention": "INCLUSIVE: the qualifying period counts both the first and the last day, so it is completed on the day before the anniversary; used only to flag convention-sensitive members",
   "leap_day_anniversary": "MARCH_1",
   "plan_year": "1 April to 31 March; plan year 1 begins 1 April 2026; amounts are annual rates in force for the plan year, undiscounted and with no decrements (Chapter 8 adds survival, Chapter 9 discounting)",
   "payment_term": "teaching truncation: a pension is projected for every plan year that begins when the member's attained age is between commencement age and 89 inclusive; it is NOT a longevity assumption"
 },
 "statutory_parameters": {
   "label": "observed in a named source (see scope register section 16); applied to a synthetic plan",
   "short_service_qualifying_years": 2,
   "dc_only_qualifying_days": 30,
   "dc_only_rule_applies_to_service_beginning_on_or_after": "2015-10-01",
   "revaluation": {"act_2008_commencement_day": "2009-04-06", "higher_maximum_rate": "1/20", "lower_maximum_rate": "1/40",
                   "period": "complete years from termination of pensionable service to normal pension age"},
   "increase_segments": [
      {"segment": "S1", "from": None, "to": "1997-04-06", "increase_cap": "0", "revaluation": "higher", "note": "pre-6 April 1997 service: s.51 does not require increases; plan pays none (synthetic plan rule)"},
      {"segment": "S2", "from": "1997-04-06", "to": "2005-04-06", "increase_cap": "1/20", "revaluation": "higher", "note": "category X style: CPI capped at 5%"},
      {"segment": "S3", "from": "2005-04-06", "to": "2009-04-06", "increase_cap": "1/40", "revaluation": "higher", "note": "category Y style: CPI capped at 2.5%; revalued at the higher rate"},
      {"segment": "S4", "from": "2009-04-06", "to": None, "increase_cap": "1/40", "revaluation": "lower", "note": "CPI capped at 2.5%; revalued at the lower rate"}],
   "first_increase_proration": "one twelfth of the full increase for each complete month in payment where the pension has been in payment for less than twelve months (PA 1995 s.54(2))"
 },
 "plans": {
   "MSPA": {"name": "Mercia Staff Plan A", "sponsor": "Mercia Clearing Bank plc", "currency": "GBP", "accrual_denominator": 60,
            "normal_pension_age": 65, "vesting_years": 2, "member_contribution_rate": "1/20",
            "early_retirement": {"earliest_age": 55, "reduction_per_complete_year_early": "1/25"},
            "spouse_reversion": "1/2", "spouse_reversion_note": "recorded for Chapter 8; a reversion needs survival probabilities and is not projected here",
            "commutation": "not projected (member option at retirement; Chapter 8 assumption)",
            "transfer_credit_segment": "by received date",
            "non_vested_leaver_benefit": "REFUND_OF_MEMBER_CONTRIBUTIONS"},
   "MLDB": {"name": "Mercia Legacy DB Plan", "sponsor": "Mercia Clearing Bank plc", "currency": "GBP", "accrual_denominator": 60,
            "normal_pension_age": 65, "vesting_years": 2, "member_contribution_rate": "1/20", "closed_to_accrual": True,
            "early_retirement": {"earliest_age": 55, "reduction_per_complete_year_early": "1/25"},
            "spouse_reversion": "1/2", "transfer_credit_segment": "by received date", "non_vested_leaver_benefit": "REFUND_OF_MEMBER_CONTRIBUTIONS"},
   "AUK": {"name": "Aurelia UK pension plan", "sponsor": "Aurelia UK Bank Ltd", "currency": "GBP", "accrual_denominator": 80,
           "normal_pension_age": 65, "vesting_years": 2, "member_contribution_rate": "1/20",
           "early_retirement": {"earliest_age": 55, "reduction_per_complete_year_early": "1/25"},
           "spouse_reversion": "1/2", "transfer_credit_segment": "by received date", "non_vested_leaver_benefit": "REFUND_OF_MEMBER_CONTRIBUTIONS",
           "refund_note": "refund of member contributions without interest: synthetic plan rule; owner confirmation needed"}
 },
 "assumptions": {"label": "teaching placeholders, not a valuation basis (Chapter 8 sets the basis)", "cpi": "3/100", "salary_growth": "7/200"},
 "census_snapshot": snap,
 "mldb_snapshot": mldb_snap,
 "aurelia_uk_vesting_panel": {
   "plan_id": "AUK", "valuation_date": "2026-03-31",
   "note": "synthetic 2024 joiners added for the acceptance challenge; the CH6 AUK sample held only deferred and retired rows",
   "members": [
     {"member_token": "M-3101", "status": "ACTIVE", "birth_year": 1994, "service_start": "2024-03-31", "pensionable_salary": 40000, "case": "vests ON the valuation date"},
     {"member_token": "M-3102", "status": "ACTIVE", "birth_year": 1996, "service_start": "2024-04-01", "pensionable_salary": 36000, "case": "ACCEPTANCE: vests the day after the valuation date"},
     {"member_token": "M-3103", "status": "ACTIVE", "birth_year": 1995, "service_start": "2024-04-02", "pensionable_salary": 42000, "case": "vests two days after the valuation date"},
     {"member_token": "M-3104", "status": "ACTIVE", "birth_year": 1993, "service_start": "2024-02-29", "pensionable_salary": 38000, "case": "leap-day joiner"}]},
 "aurelia_continental_panel": {
   "plan_id": "ACE", "currency": "EUR", "valuation_date": "2025-12-31", "group_reporting_date": "2026-03-31", "vesting_years": 3,
   "rule_label": "synthetic local rule within the three-year maximum of Directive 2014/50/EU Art. 4(1)(a); owner confirmation needed",
   "members": [{"member_token": "M-4101", "status": "ACTIVE", "birth_year": 1991, "service_start": "2023-01-01", "pensionable_salary": 52000}]},
 "payroll_calendar": {
   "source": "https://www.gov.uk/bank-holidays.json (england-and-wales), retrieved 2026-12-12",
   "label": "observed in a named source (holiday dates); the adjustment rule is a synthetic payroll rule, owner confirmation needed",
   "bank_holidays": ["2026-01-01","2026-04-03","2026-04-06","2026-05-04","2026-05-25","2026-08-31","2026-12-25","2026-12-28","2027-01-01","2027-03-26","2027-03-29","2027-05-03","2027-05-31","2027-08-30","2027-12-27","2027-12-28","2028-01-03","2028-04-14","2028-04-17","2028-05-01","2028-05-29","2028-08-28","2028-12-25","2028-12-26","2029-01-01","2029-03-30","2029-04-02","2029-05-07","2029-05-28","2029-08-27","2029-12-25","2029-12-26"],
   "rule": "PREVIOUS_WORKING_DAY"},
 "priya_timeline": {
   "note": "Chapter 1's synthetic MLDB pensioner (retired 30 June 2026, after the census valuation date, so not in the CH6 census); restores the monthly schedule promised in ch01-s02",
   "pension_pa": 12000, "instalment": 1000, "first_due": "2026-07-31", "payroll_offset": "first day of the following month",
   "instalments": 36, "discount_rate_annual_effective": "1/20", "valuation_date": "2026-06-30"},
 "northbridge_dc_panel": {
   "plan_id": "NBDC", "plan_type": "DC", "valuation_date": "2026-03-31",
   "members": [{"member_token": "M-5101", "service_start": "2026-03-02"}, {"member_token": "M-5102", "service_start": "2026-03-01"}]}
}
out = ROOT / "code" / "ch07_benefit_schedule" / "fixture_ch07.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(fx, indent=1) + "\n")
print("wrote", out, len(snap), "members;", len(mldb_snap), "MLDB")
