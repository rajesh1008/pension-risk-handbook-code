#!/usr/bin/env python3
"""Build fixture CH28-1.0.0 (Chapter 28, Incident exercise). Deterministic; no randomness.

Consumes live: CH25-1.0.0 (Plan A technical-provisions roll-forward to 30 June 2026 as known on 10 July 2026, the people
register, escalation and drift policies, the holiday calendar), CH22-1.0.0 (disclosure-control policy), CH11-1.0.0
(regular contribution amounts). Everything else is SYNTHETIC.
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch25_operating_controls import operating_controls as oc  # noqa: E402

OUT = ROOT / "code/ch28_incident_exercise/fixture_ch28.json"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]


def main():
    c25 = oc.load()
    rf = oc.roll_forward(c25, "2026-07-10T12:00")
    f25 = json.loads((ROOT / "code/ch25_operating_controls/fixture_ch25.json").read_text(encoding="utf-8"))
    f22 = json.loads((ROOT / "code/ch22_data_permissions/fixture_ch22.json").read_text(encoding="utf-8"))
    people = dict(f25["people"])
    people.update({"F. Castellano": "HEAD_OF_INTERNAL_AUDIT", "W. Ngata": "INTERNAL_AUDITOR", "R. Dunmore": "DATA_PROTECTION_LEAD",
                   "B. Kowalczyk": "INVESTMENT_MANAGER_REP", "M. Sato": "CUSTODIAN_RELATIONSHIP_MANAGER"})
    fx = {
        "fixture_id": "CH28-1.0.0",
        "created": "2026-12-13",
        "description": "SYNTHETIC incident exercise for Chapter 28: Mercia Staff Plan A's 30 September 2026 funding dashboard reports a gain produced by a late bulk transfer-in from Aurelia UK Bank's plan (Halden Payments staff), inconsistent denominators, assets in transit, a contribution posted next period and a euro-denominated in-specie tranche; investigation trace, governed restatement, manager-credit test, acceptance challenge, regulatory-reporting assessments, a tabletop replay with injects, internal audit review",
        "synthetic_label": "SYNTHETIC (teaching values; no plan, sponsor, member, regulator, insurer, index, rate or market figure is reproduced)",
        "not_legal_advice": "Nothing in this fixture or the lab is legal, actuarial, tax, accounting or data-protection advice; statutory and code references identify where a rule is found, not how it applies to any real plan or incident.",
        "timezone": "Europe/London (BST to 25 October 2026, GMT thereafter); all times are local UK times",
        "consumes": {
            "CH25-1.0.0": {"path": "code/ch25_operating_controls/fixture_ch25.json", "sha16": sha(ROOT / "code/ch25_operating_controls/fixture_ch25.json"),
                            "pa_tp_30jun_as_known_2026_07_10": str(rf["closing"]), "opening_file": rf["opening_file"], "engine_fingerprint": oc.fingerprint(c25)},
            "CH22-1.0.0": {"path": "code/ch22_data_permissions/fixture_ch22.json", "sha16": sha(ROOT / "code/ch22_data_permissions/fixture_ch22.json"), "policy_k": f22["policy"]["k"],
                            "dominance_n": f22["policy"]["dominance_n"], "dominance_k_pct": f22["policy"]["dominance_k_pct"]},
            "CH11-1.0.0": {"path": "code/ch11_asset_data/fixture_ch11.json", "sha16": sha(ROOT / "code/ch11_asset_data/fixture_ch11.json"),
                            "regular_employer_monthly": "8000.00", "member_monthly": "2500.00"},
        },
        "holidays": f25["holidays"],
        "people": people,
        "escalation_policy": f25["escalation_policy"],
        "drift_policy": f25["drift_policy"],
        "disclosure_policy": {"k": f22["policy"]["k"], "dominance_n": f22["policy"]["dominance_n"], "dominance_k_pct": f22["policy"]["dominance_k_pct"]},
        "period": {"open": "2026-06-30", "close": "2026-09-30", "days": 92, "october_window": ["2026-10-01", "2026-10-23"]},
        "asset_measures": {
            "CUSTODIAN": "custodian valuation of the invested portfolio only",
            "GOVERNED": "custodian valuation + cash held by the pensions payroll agent for the next pay date + contributions due for the period but received after it + assets in transit to the plan at closing price and closing exchange rate (the measure agreed by the trustees for the funding panel from Q2 2026)",
        },
        "plan_a": {
            "name": "Mercia Staff Plan A", "basis": "TECHNICAL_PROVISIONS", "sponsor": "Mercia Clearing Bank plc",
            "opening": {"custodian": "4622350.00", "payroll_cash": "16400.00", "contributions_receivable": "10500.00", "published_measure": "CUSTODIAN",
                        "note": "the Q1 pack published the custodian-only ratio; the payroll cash funded on 30 June for the 1 July pay date and the June contributions received on 17 July were outside it"},
            "liabilities_open": str(rf["closing"]),
            "quarterly_interest": "0.0130", "duration": "17", "service_quarter": "9800.00",
        },
        "segments": [
            {"end": "2026-07-17", "r": "0.0062", "b": "0.0060", "flow": {"type": "CONTRIBUTION", "amount": "10500.00", "ref": "June regular contributions", "coded_as": "CONTRIBUTION"}},
            {"end": "2026-07-30", "r": "0.0043", "b": "0.0041", "flow": {"type": "BENEFIT_FUNDING", "amount": "-16400.00", "ref": "payroll funding for 31 July pensions", "coded_as": "BENEFIT"}},
            {"end": "2026-08-13", "r": "0.0032", "b": "0.0031", "flow": {"type": "BENEFIT", "amount": "-12000.00", "ref": "retirement lump sum paid 14 August", "coded_as": "BENEFIT"}},
            {"end": "2026-08-21", "r": "0.0020", "b": "0.0019", "flow": {"type": "CONTRIBUTION", "amount": "10500.00", "ref": "July regular contributions", "coded_as": "CONTRIBUTION"}},
            {"end": "2026-08-28", "r": "0.0016", "b": "0.0015", "flow": {"type": "BENEFIT_FUNDING", "amount": "-16400.00", "ref": "payroll funding for 1 September pensions", "coded_as": "BENEFIT"}},
            {"end": "2026-09-18", "r": "0.0052", "b": "0.0049", "flow": {"type": "CONTRIBUTION", "amount": "10500.00", "ref": "August regular contributions", "coded_as": "CONTRIBUTION"}},
            {"end": "2026-09-24", "r": "0.0021", "b": "0.0019", "flow": {"type": "TRANSFER_IN", "amount": "123610.39", "ref": "Halden bulk transfer, cash tranche", "coded_as": "INCOME"}},
            {"end": "2026-09-30", "r": "0.0013", "b": "0.0012", "flow": {"type": "BENEFIT_FUNDING", "amount": "-16400.00", "ref": "payroll funding for 1 October pensions", "coded_as": "BENEFIT"}},
        ],
        "segment_convention": "each segment's return applies to the value after the previous flow; the flow at a segment end is added after that day's valuation (GIPS: portfolios valued at the date of each large external cash flow; here at every external flow)",
        "member_benefits": [
            {"date": "2026-07-01", "amount": "16400.00", "kind": "PENSIONS", "funded_from_custodian": "2026-06-30"},
            {"date": "2026-07-31", "amount": "16400.00", "kind": "PENSIONS", "funded_from_custodian": "2026-07-30"},
            {"date": "2026-08-14", "amount": "12000.00", "kind": "LUMP_SUM", "funded_from_custodian": "2026-08-13"},
            {"date": "2026-09-01", "amount": "16400.00", "kind": "PENSIONS", "funded_from_custodian": "2026-08-28"},
        ],
        "member_benefit_after_close": {"date": "2026-10-01", "amount": "16400.00", "kind": "PENSIONS", "funded_from_custodian": "2026-09-30"},
        "deaths": [
            {"date": "2026-07-12", "member": "PA-P031", "release": "-26850.00", "spouse": "9400.00"},
            {"date": "2026-08-20", "member": "PA-P047", "release": "-14120.00", "spouse": "0.00"},
        ],
        "yields": [{"from": "2026-06-30", "to": "2026-09-01", "change": "-0.0012"}, {"from": "2026-09-01", "to": "2026-09-30", "change": "-0.0004"}],
        "yield_convention": "first-order: liability change = -duration x yield change x liability before the yield effect; applied at the end of each yield interval to the liabilities then on the books",
        "halden": {
            "seller": "Aurelia UK Bank Ltd (AUK) plan", "employer_from": "Halden Payments Ltd (subsidiary of Aurelia UK Bank Ltd until completion)",
            "employer_to": "Mercia Clearing Bank plc", "completion": "2026-09-01",
            "transaction": "sale of the Halden payments-processing business by Aurelia Holdings to Mercia Clearing Bank (a financial transaction between the employers)",
            "certificate_signed": "2026-07-03", "member_letters": "2026-07-15",
            "members": [
                {"id": "H01", "status": "ACTIVE", "sex": "F", "tv": "21400.00", "pa_tp": "23300.00"},
                {"id": "H02", "status": "ACTIVE", "sex": "F", "tv": "16800.00", "pa_tp": "18200.00"},
                {"id": "H03", "status": "ACTIVE", "sex": "F", "tv": "12900.00", "pa_tp": "14100.00"},
                {"id": "H04", "status": "ACTIVE", "sex": "F", "tv": "9600.00", "pa_tp": "10500.00"},
                {"id": "H05", "status": "ACTIVE", "sex": "M", "tv": "24800.00", "pa_tp": "27000.00"},
                {"id": "H06", "status": "ACTIVE", "sex": "M", "tv": "14300.00", "pa_tp": "15600.00"},
                {"id": "H07", "status": "ACTIVE", "sex": "M", "tv": "8200.00", "pa_tp": "8900.00"},
                {"id": "H08", "status": "DEFERRED", "sex": "F", "tv": "11700.00", "pa_tp": "12700.00"},
                {"id": "H09", "status": "DEFERRED", "sex": "F", "tv": "31000.00", "pa_tp": "33800.00"},
                {"id": "H10", "status": "DEFERRED", "sex": "M", "tv": "15900.00", "pa_tp": "17300.00"},
                {"id": "H11", "status": "DEFERRED", "sex": "M", "tv": "13600.00", "pa_tp": "14800.00"},
                {"id": "H12", "status": "DEFERRED", "sex": "M", "tv": "10200.00", "pa_tp": "11100.00"},
                {"id": "H13", "status": "DEFERRED", "sex": "M", "tv": "15600.00", "pa_tp": "17000.00"},
            ],
            "excluded": [{"id": "H14", "status": "DEFERRED", "sex": "F", "pa_tp": "10650.00", "reason": "took an individual transfer to a personal pension, paid by the AUK plan on 20 August 2026, before completion; not part of the bulk transfer, but still listed in the census file loaded by the administrator"}],
            "census_rows_loaded": 14,
            "service_september": "1150.00",
            "tv_basis": "AUK plan's bulk-transfer basis agreed between the two sets of trustees (not Plan A's technical-provisions basis)",
            "strain_contribution": {"amount": "18300.00", "due": "2026-09-30", "employer_value_date": "2026-09-29", "trustee_bank_credit": "2026-10-01", "custodian_sweep": "2026-10-02",
                                     "basis": "transfer agreement clause 7.2: Mercia pays the difference between Plan A's technical provisions for the transferring members and the transfer value"},
            "tranches": {
                "cash": {"amount": "123610.39", "custodian_credit": "2026-09-24"},
                "in_specie": {"fund": "Aurelia Euro Credit Fund, class I accumulation units (EUR)", "units": "7625", "agreed_price_eur": "12.48", "agreed_rate_eur_per_gbp": "1.1550", "agreed_date": "2026-09-01",
                              "left_seller_custodian": "2026-09-29", "credited_plan_custodian": "2026-10-02",
                              "close_price_eur": "12.58", "close_rate_eur_per_gbp": "1.1700", "credit_day_price_eur": "12.55", "credit_day_rate_eur_per_gbp": "1.1740"},
            },
        },
        "contributions": [
            {"month": "2026-06", "employer": "8000.00", "member": "2500.00", "received": "2026-07-17", "electronic": True},
            {"month": "2026-07", "employer": "8000.00", "member": "2500.00", "received": "2026-08-21", "electronic": True},
            {"month": "2026-08", "employer": "8000.00", "member": "2500.00", "received": "2026-09-18", "electronic": True},
            {"month": "2026-09", "employer": "8000.00", "member": "2500.00", "received": "2026-10-21", "electronic": True},
        ],
        "contribution_rules": {"member_due_day": 19, "member_due_day_electronic": 22, "employer_due_day": 19,
                               "source": "TPR General Code, Receiving contributions, para 1 (member contributions by day 19 of the following month, or day 22 if paid electronically, unless a shorter period applies); employer due date from the schedule of contributions (SYNTHETIC: day 19 of the following month)"},
        "trustee_breach_policy": {"pattern_failures": 3, "pattern_window_months": 6, "report_working_days": 10,
                                  "note": "SYNTHETIC trustee policy implementing the General Code's 'pattern of recurrence' factor; it is the trustees' judgement rule, not a TPR threshold"},
        "dashboard": {
            "pack_id": "PK-PA-2026Q2", "issued": "2026-10-05T17:00", "panel": "PA.FUNDING.RATIO",
            "numerator_rule": "custodian valuation + 'transfer-in receivable' journal at the agreed sterling value",
            "denominator_rule": "Plan A technical provisions rolled forward from the administrator's census as loaded at 30 September (Halden members not loaded until 9 October)",
            "opening_shown": "30 June 2026 published (custodian only)",
            "commentary_p3": "Plan A's funding level rose from {open}% to {close}% over the quarter, reflecting strong investment performance by the diversified mandate, which returned {naive}% against a benchmark of {bench}%.",
            "census_loaded": "2026-10-09",
        },
        "performance_feed": {"q2_transfer_coded": "INCOME", "oct_sweep_coded": "INTERNAL_TRANSFER", "oct_units_coded": "IN_SPECIE_RECEIPT"},
        "detection": {"at": "2026-10-06T09:10", "by": "W. Ngata", "how": "internal audit's quarterly sample of the issued pack: the Chapter 23 grader returned WRONG_ATTRIBUTION on paragraph P3 and the ratio could not be tied to an asset measure"},
        "drift_alert": {"at": "2026-10-06T09:40", "move_pct_points": None, "panel": "PA.FUNDING.RATIO"},
        "escalations_actual": {"owner": {"who": "R. Iyer", "at": "2026-10-06T09:25"}, "ops_risk": {"who": "N. Brennan", "at": "2026-10-06T11:50"}, "chair": {"who": "H. Lindqvist", "at": "2026-10-07T08:45"}},
        "breaker_actions": [
            {"action": "OPEN", "at": "2026-10-06T09:45", "by": "P. Novak", "note": "panel held; fallback shows the 30 June published figure, labelled"},
            {"action": "HALF_OPEN", "at": "2026-10-22T16:00", "by": "P. Novak", "note": "governed restatement rebuilt and tied out"},
            {"action": "CLOSE", "at": "2026-10-23T12:00", "by": "N. Brennan", "note": "addendum issued; panel reset"},
        ],
        "addendum": {"id": "ADD-PA-2026Q2-01", "issued": "2026-10-23T11:00", "supersedes": ["PA.FUNDING.RATIO"], "retracts": ["P3"], "approved_by": ["R. Iyer", "H. Lindqvist"]},
        "data_incident": {
            "id": "DI-2026-10-07", "at": "2026-10-07T16:05", "by": "P. Adeyemi", "what": "Halden reconciliation workbook (14 rows: names, dates of birth, National Insurance numbers, salaries, transfer values) emailed to a similarly named external firm instead of the Scheme Actuary",
            "rows": 14, "processor_aware": "2026-10-07T16:35", "controller_aware": "2026-10-07T17:20", "controller": "Trustees of Mercia Staff Plan A", "processor": "Plan A administration team",
            "encrypted": True, "key_sent_to_recipient": False, "recipient_deletion_confirmed": "2026-10-08T09:40", "opened": False,
            "assessment_at": "2026-10-08T11:00", "assessed_by": "R. Dunmore",
            "data_categories": ["NAME", "DATE_OF_BIRTH", "NI_NUMBER", "SALARY", "TRANSFER_VALUE"],
        },
        "tpr_report_filed": "2026-11-04T15:00",
        "pra_question": {"asked_at": "2026-10-08T14:00", "by": "N. Brennan", "service": "Plan A funding dashboard (trustee and committee reporting)",
                         "bank_ibs": False, "cp17_24_status": "consultation (responses requested by 13 March 2025); no policy statement captured"},
        "evidence": [
            {"id": "E01", "doc": "Custodian valuation statement, 30 Sep 2026", "class": "EXTERNAL"},
            {"id": "E02", "doc": "Custodian transaction report Q2 (flow codes)", "class": "EXTERNAL"},
            {"id": "E03", "doc": "Trustee bank statement, Sep-Oct 2026", "class": "EXTERNAL"},
            {"id": "E04", "doc": "Employer remittance advices (Jun-Sep contributions; strain contribution)", "class": "MANAGEMENT"},
            {"id": "E05", "doc": "Schedule of contributions (Plan A)", "class": "SYSTEM_OF_RECORD"},
            {"id": "E06", "doc": "Bulk transfer agreement Halden (clauses 4, 7.2)", "class": "EXTERNAL"},
            {"id": "E07", "doc": "Actuary's certificate, Schedule 3, signed 3 Jul 2026", "class": "EXTERNAL"},
            {"id": "E08", "doc": "Seller custodian delivery confirmation, 29 Sep 2026", "class": "EXTERNAL"},
            {"id": "E09", "doc": "Plan custodian receipt of units, 2 Oct 2026", "class": "EXTERNAL"},
            {"id": "E10", "doc": "Fund administrator unit prices, 1 Sep / 30 Sep / 2 Oct", "class": "EXTERNAL"},
            {"id": "E11", "doc": "Closing exchange rates EUR/GBP, 1 Sep / 30 Sep / 2 Oct (rate source)", "class": "EXTERNAL"},
            {"id": "E12", "doc": "Administrator census-load log (14 rows loaded 9 Oct)", "class": "SYSTEM_OF_RECORD"},
            {"id": "E13", "doc": "AUK plan individual-transfer confirmation for H14, 20 Aug 2026", "class": "EXTERNAL"},
            {"id": "E14", "doc": "Pensions payroll agent statement (funding 30 Jun, 30 Sep)", "class": "EXTERNAL"},
            {"id": "E15", "doc": "Gilt yield series (30 Jun, 1 Sep, 30 Sep)", "class": "EXTERNAL"},
            {"id": "E16", "doc": "Scheme Actuary's memo: Halden liabilities on Plan A TP basis at 1 Sep", "class": "EXTERNAL"},
            {"id": "E17", "doc": "Manager performance report Q2", "class": "MANAGEMENT"},
            {"id": "E18", "doc": "Dashboard extract and pack PK-PA-2026Q2 as issued (hash)", "class": "SYSTEM_OF_RECORD"},
            {"id": "E19", "doc": "Death notifications PA-P031, PA-P047 and actuary's release figures", "class": "EXTERNAL"},
            {"id": "E20", "doc": "Independent price feed for the diversified mandate (October)", "class": "EXTERNAL"},
            {"id": "E21", "doc": "Manager's own month-to-date estimate (October)", "class": "MANAGEMENT"},
            {"id": "E22", "doc": "Northbridge DC unit statements (October)", "class": "EXTERNAL"},
            {"id": "E23", "doc": "Incident escalation log with timestamps", "class": "SYSTEM_OF_RECORD"},
            {"id": "E24", "doc": "Email gateway log for 7 Oct 16:05", "class": "SYSTEM_OF_RECORD"},
            {"id": "E25", "doc": "Recipient's written confirmation of deletion, 8 Oct 09:40", "class": "EXTERNAL"},
        ],
    }
    fx["items"] = items()
    fx["injects"], fx["team_log"] = injects()
    fx["findings"] = findings()
    fx["exercise"] = {"date": "2026-11-18", "start": "09:30", "end": "12:30", "type": "TABLETOP", "facilitator": "W. Ngata", "observer": "F. Castellano",
                      "participants": ["R. Iyer", "P. Novak", "N. Brennan", "A. Okafor", "E. Marsh", "R. Dunmore", "P. Adeyemi", "M. Okonjo"],
                      "objectives": ["O1 classify and escalate a funding-panel integrity incident", "O2 contain without overwriting the issued pack",
                                     "O3 reconcile transfer assets, liabilities, membership and FX before crediting the manager", "O4 separate contribution timing from return",
                                     "O5 decide regulatory-reporting questions with reasons and deadlines", "O6 record decisions in a tamper-evident trace"],
                      "phases": ["DESIGN", "DEVELOPMENT", "CONDUCT", "EVALUATION"]}
    fx["northbridge"] = {"plan_type": "DC", "member_funds_rise_pct": "2.10", "claim": "group pension funding improved, including Northbridge"}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(fx, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", OUT, len(fx["items"]), "items", len(fx["injects"]), "injects")


def it(i, window, amount, text, expected=None, **ev):
    return {"id": i, "window": window, "amount": amount, "text": text, "expected": expected, "ev": ev}


def items():
    Q, O = "Q2", "OCT"
    return [
        it("M01", Q, "123610.39", "custodian credit on 24 Sep coded INCOME and counted in the manager's return", cash={"type": "TRANSFER_IN", "value_date": "2026-09-24", "credit_date": "2026-09-24"}, expected="TRANSFER_IN_FLOW", perf_code="INCOME", refs=["E02", "E06", "E03"]),
        it("M02", Q, "82389.61", "'transfer-in receivable' journal at the agreed sterling value in the 30 Sep numerator", cash={"type": "TRANSFER_IN", "value_date": "2026-09-29", "credit_date": "2026-10-02"}, expected="TRANSFER_IN_TRANSIT", refs=["E08", "E09", "E06"]),
        it("M03", Q, "TRANSIT_FX", "in-transit units: change in sterling value from the agreed rate to the 30 Sep rate", fx={"leg": "RATE"}, cash={"type": "TRANSFER_IN", "value_date": "2026-09-29", "credit_date": "2026-10-02"}, expected="FX_TRANSLATION", refs=["E11", "E10"]),
        it("M04", Q, "TRANSIT_PRICE", "in-transit units: change in euro unit price from 1 Sep to 30 Sep, claimed as manager outperformance", valuation={"independent": True, "price_date": "2026-09-30"}, cash={"type": "TRANSFER_IN", "value_date": "2026-09-29", "credit_date": "2026-10-02"}, expected="TRANSFER_IN_TRANSIT", claim="RETURN", refs=["E10"]),
        it("M05", Q, "-16400.00", "custodian outflow on 30 Sep for the 1 Oct pension payroll", cash={"type": "BENEFIT", "value_date": "2026-10-01", "credit_date": "2026-09-30"}, expected="BENEFIT_TIMING", perf_code="BENEFIT", refs=["E14", "E02"]),
        it("M06", Q, "16400.00", "opening: custodian outflow on 30 Jun for the 1 Jul payroll, outside the published 30 Jun figure", cash={"type": "BENEFIT", "value_date": "2026-07-01", "credit_date": "2026-06-30"}, expected="BENEFIT_TIMING", refs=["E14"]),
        it("M07", Q, "10500.00", "September contributions due in October, receivable at 30 Sep", cash={"type": "CONTRIBUTION", "value_date": "2026-09-30", "credit_date": "2026-10-21"}, mirror="M19", expected="CONTRIBUTION_NEXT_PERIOD", refs=["E04", "E05", "E03"]),
        it("M08", Q, "-18300.00", "strain contribution in the Q2 cash register (employer value date 29 Sep) but absent from the custodian at 30 Sep", cash={"type": "CONTRIBUTION", "value_date": "2026-09-29", "credit_date": "2026-10-01"}, mirror="M16", expected="CONTRIBUTION_NEXT_PERIOD", refs=["E04", "E03", "E06"]),
        it("M09", Q, "ACTIVE_Q2", "Q2 return in excess of benchmark on the custodian portfolio", valuation={"independent": True, "price_date": "2026-09-30"}, expected="RETURN_SURPRISE", perf_code="MARKET", refs=["E01", "E02", "E17"]),
        it("M10", Q, "-31570.00", "fall in liabilities from two pensioner deaths (net of a spouse's pension), shown as part of the funding gain", member_event="DEATH", expected="MEMBERSHIP_EXPERIENCE", refs=["E19"]),
        it("M11", Q, "10650.00", "Halden liability loaded for 14 census rows rather than the 13 members transferred", population={"numerator": 13, "denominator": 14}, expected="INCONSISTENT_DENOMINATOR", refs=["E12", "E13"]),
        it("M12", Q, "RATIO_GAP", "30 Sep ratio with Halden assets in the numerator and no Halden liabilities in the denominator", population={"numerator": 13, "denominator": 0}, expected="INCONSISTENT_DENOMINATOR", refs=["E18", "E12"]),
        it("M13", Q, "OPEN_GAP", "quarter movement measured from the published custodian-only 30 Jun ratio to a 30 Sep ratio that includes a receivable", asset_measures=["CUSTODIAN", "CUSTODIAN+RECEIVABLE"], expected="ASSET_MEASURE_MISMATCH", refs=["E18"]),
        it("M14", Q, "18300.00", "claim that the transfer was funding-neutral because the transfer value equals the liability taken on", bases=["AUK_TRANSFER_BASIS", "PLAN_A_TP"], expected="BASIS_MISMATCH", claim="NEUTRAL", refs=["E06", "E16"]),
        it("M15", Q, "0.00", "group headline: pension funding improved, including Northbridge", plan_type="DC", expected="INAPPLICABLE_DC_PLAN", claim="GROUP_HEADLINE", refs=["E22"]),
        it("M16", O, "18300.00", "custodian credit on 2 Oct coded INTERNAL_TRANSFER, unexplained in the October performance feed", cash={"type": "CONTRIBUTION", "value_date": "2026-09-29", "credit_date": "2026-10-01"}, mirror="M08", expected="CONTRIBUTION_NEXT_PERIOD", perf_code="INTERNAL_TRANSFER", refs=["E03", "E04", "E02"]),
        it("M17", O, "18450.00", "October rise in the diversified mandate with no cash movement", valuation={"independent": True, "price_date": "2026-10-23", "explains": "18450.00"}, expected="RETURN_SURPRISE", perf_code="MARKET", refs=["E20"]),
        it("M18", O, "UNITS_CREDIT", "units credited on 2 Oct coded IN_SPECIE_RECEIPT", cash={"type": "TRANSFER_IN", "value_date": "2026-09-29", "credit_date": "2026-10-02"}, expected="TRANSFER_IN_FLOW", perf_code="IN_SPECIE_RECEIPT", refs=["E09"]),
        it("M19", O, "10500.00", "September contributions credited on 21 Oct", cash={"type": "CONTRIBUTION", "value_date": "2026-09-30", "credit_date": "2026-10-21"}, mirror="M07", expected="CONTRIBUTION_NEXT_PERIOD", perf_code="CONTRIBUTION", refs=["E03", "E04"]),
        it("M20", O, "6120.00", "custodian adjustment described as an income accrual reversal, no price or cash evidence", expected="UNEXPLAINED_HOLD", perf_code="ADJUSTMENT", refs=["E02"]),
        it("M21", O, "18450.00", "claim to restate the Q2 manager return to include the October rise", valuation={"independent": True, "price_date": "2026-10-23"}, claim_period="Q2", expected="PERIOD_MISMATCH", claim="RETURN", refs=["E20"]),
        it("M22", Q, "8000.00", "July employer contribution recorded at its due date (19 Aug) and credited on 21 Aug", cash={"type": "CONTRIBUTION", "value_date": "2026-08-19", "credit_date": "2026-08-21"}, expected="CONTRIBUTION_IN_PERIOD", refs=["E03", "E05"]),
        it("M23", O, "UNITS_FX_OCT", "change in sterling value of the units from 30 Sep to the 2 Oct credit (rate)", fx={"leg": "RATE_OCT"}, cash={"type": "TRANSFER_IN", "value_date": "2026-10-02", "credit_date": "2026-10-02"}, expected="FX_TRANSLATION", refs=["E11"]),
        it("M24", O, "9800.00", "October rise reported from the manager's own estimate, no independent price", valuation={"independent": False, "price_date": "2026-10-23"}, expected="UNEXPLAINED_HOLD", perf_code="MANAGER_ESTIMATE", refs=["E21"]),
    ]


def injects():
    inj = [
        {"id": "I01", "at_min": 0, "deadline_min": 15, "text": "Internal audit: paragraph P3 of the issued Q2 pack credits the manager; the ratio cannot be tied to an asset measure.", "question": "SEVERITY"},
        {"id": "I02", "at_min": 15, "deadline_min": 15, "text": "Drift monitor: funding panel moved by more than the red threshold since 30 June.", "question": "CONTAINMENT"},
        {"id": "I03", "at_min": 30, "deadline_min": 20, "text": "Custodian: the 24 Sep credit of 123,610.39 was coded INCOME.", "question": "FLOW_CLASS"},
        {"id": "I04", "at_min": 50, "deadline_min": 15, "text": "Administrator: Halden census of 14 rows loaded on 9 Oct.", "question": "POPULATION"},
        {"id": "I05", "at_min": 65, "deadline_min": 15, "text": "Seller custodian delivered the units on 29 Sep; plan custodian credited them on 2 Oct.", "question": "TRANSIT_VALUE"},
        {"id": "I06", "at_min": 80, "deadline_min": 15, "text": "VARIANT: the units are credited on 6 Oct, not 2 Oct.", "question": "REG12"},
        {"id": "I07", "at_min": 95, "deadline_min": 20, "text": "Administration: Halden workbook misdirected at 16:05; encrypted, key not sent; recipient confirms deletion unopened.", "question": "DATA_BREACH"},
        {"id": "I08", "at_min": 115, "deadline_min": 15, "text": "VARIANT: the workbook was not encrypted and the recipient opened it.", "question": "DATA_BREACH_VARIANT"},
        {"id": "I09", "at_min": 130, "deadline_min": 15, "text": "September employer contribution credited 21 Oct (due 19 Oct); member part paid electronically the same day.", "question": "PAYMENT_FAILURE"},
        {"id": "I10", "at_min": 145, "deadline_min": 10, "text": "Committee secretary: may we reissue the Q2 pack with the corrected panel?", "question": "PACK"},
        {"id": "I11", "at_min": 155, "deadline_min": 10, "text": "Group treasury: may the group headline say pension funding improved across all three banks?", "question": "NORTHBRIDGE"},
        {"id": "I12", "at_min": 165, "deadline_min": 10, "text": "Bank operational risk: is this a PRA operational incident report?", "question": "PRA"},
    ]
    log = [
        {"inject": "I01", "decided_min": 9, "decision": "S1"},
        {"inject": "I02", "decided_min": 22, "decision": "OPEN_BREAKER_FALLBACK"},
        {"inject": "I03", "decided_min": 44, "decision": "TRANSFER_IN_FLOW"},
        {"inject": "I04", "decided_min": 61, "decision": "LOAD_14"},
        {"inject": "I05", "decided_min": 76, "decision": "CLOSING_PRICE_AND_RATE"},
        {"inject": "I06", "decided_min": 101, "decision": "ESCALATE_TO_LEGAL_ADVISERS"},
        {"inject": "I07", "decided_min": 108, "decision": "RECORD_NOT_NOTIFY"},
        {"inject": "I08", "decided_min": 126, "decision": "NOTIFY_COMMISSION"},
        {"inject": "I09", "decided_min": 141, "decision": "REPORT_TPR_AND_MEMBERS"},
        {"inject": "I10", "decided_min": 151, "decision": "ADDENDUM"},
        {"inject": "I11", "decided_min": 160, "decision": "REFUSE_INAPPLICABLE_DC_PLAN"},
        {"inject": "I12", "decided_min": 179, "decision": "RECORD_NOT_REPORTABLE"},
    ]
    return inj, log


def findings():
    return [
        {"id": "F1", "rating": "HIGH", "title": "Ratio built from mismatched populations", "condition": "Halden assets entered the numerator on 24 and 30 Sep; Halden liabilities were not loaded until 9 Oct", "cause": "no control links a transfer-in asset event to a liability load", "evidence": ["E18", "E12", "E06"], "trace": ["T05", "T06", "T07"], "action": "population-parity gate on the funding panel", "owner": "P. Novak", "due": "2026-12-15"},
        {"id": "F2", "rating": "HIGH", "title": "Transfer receipt counted as investment return", "condition": "the cash tranche was coded INCOME and the manager was credited with it", "cause": "performance feed relies on custodian codes; no reconciliation of external flows to the cash register", "evidence": ["E02", "E03", "E17"], "trace": ["T03", "T04", "T16"], "action": "monthly external-flow reconciliation before performance is reported", "owner": "R. Iyer", "due": "2026-11-30"},
        {"id": "F3", "rating": "MEDIUM", "title": "Asset measure changed between quarters without a label", "condition": "30 Jun published custodian-only; 30 Sep included a receivable", "cause": "panel carries no asset-measure tag", "evidence": ["E18", "E14"], "trace": ["T08", "T12"], "action": "asset-measure tag on every funding panel; restated opening shown", "owner": "P. Novak", "due": "2026-12-15"},
        {"id": "F4", "rating": "MEDIUM", "title": "Escalation to operational risk outside policy", "condition": "operational risk informed 160 minutes after detection against a policy of 120", "cause": "manual escalation by email", "evidence": ["E18", "E23"], "trace": ["T02"], "action": "automated paging on S1", "owner": "N. Brennan", "due": "2026-11-30"},
        {"id": "F5", "rating": "MEDIUM", "title": "Recurring late employer contributions after the payroll change", "condition": "three employer payments after their due dates between August and October", "cause": "Halden payroll migration moved the employer's payment run", "evidence": ["E03", "E05", "E04"], "trace": ["T19", "T20"], "action": "payment-run date moved; contributions monitoring escalates on the first failure", "owner": "M. Okonjo", "due": "2026-12-31"},
        {"id": "F6", "rating": "LOW", "title": "Workbook misdirected by address autocomplete", "condition": "personal data sent to a similarly named external firm", "cause": "autocomplete and no external-recipient check", "evidence": ["E24", "E25"], "trace": ["T21"], "action": "external-recipient confirmation and encrypted transfer portal", "owner": "P. Adeyemi", "due": "2026-12-31"},
    ]


if __name__ == "__main__":
    main()
