#!/usr/bin/env python3
"""Build code/ch22_data_permissions/fixture_ch22.json (CH22-1.0.0) from the live Chapter 6 census engine.

Deterministic. Adds a clearly labelled SYNTHETIC executive section (three senior executives, accrual 1/30) and one
SYNTHETIC ill-health retiree to Plan A's 23 accepted members, plus MLDB, Aurelia (AUK, ACE) and Northbridge DC pots.
"""
import hashlib
import json
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch06_membership_data import census_validator as cv  # noqa: E402

OUT = ROOT / "code/ch22_data_permissions/fixture_ch22.json"
VY = 2026


def m2(x: Fraction) -> str:
    q = (x * 100).numerator * 1.0  # not used for rounding; exactness asserted below
    assert (x * 100).denominator == 1, x
    return f"{x:.2f}" if isinstance(x, float) else f"{Fraction(x).numerator * 100 // Fraction(x).denominator / 100:.2f}"


def s2(x: Fraction) -> str:
    assert (x * 100).denominator == 1, x
    c = int(x * 100)
    return f"{c // 100}.{c % 100:02d}"


fx6 = cv.load_fixture()
cen = cv.build_census(fx6)
members = []
for tok, m in sorted(cen["accepted"].items()):
    members.append({"token": tok, "plan": "PLAN_A", "section": "MAIN", "status": m["status"], "birth_year": m["birth_year"],
                    "age": VY - m["birth_year"], "service_years": m["service_years"],
                    "pensionable_salary": s2(m["pensionable_salary"]) if m["pensionable_salary"] is not None else None,
                    "accrual": "1/60" if m["status"] == "ACTIVE" else None,
                    "pension": s2(m["accrued_pension_pa"]), "retirement_type": "NORMAL" if m["status"] == "RETIRED" else None,
                    "residency": "UK", "source": "CH6-1.0.0 accepted census", "vault_ref": "VAULT-" + tok[2:]})
EXEC = [("M-1901", "Chief Risk Officer", 1968, "2004-04-01", 21, 187500),
        ("M-1902", "Group Finance Director", 1965, "2002-01-07", 24, 211371),
        ("M-1903", "Chief Executive", 1970, "2007-09-03", 18, 600000)]
for tok, title, by, start, yrs, sal in EXEC:
    assert cv.completed_years(cv._d(start), cv._d("2026-03-31")) == yrs
    p = Fraction(sal) * yrs / 30
    members.append({"token": tok, "plan": "PLAN_A", "section": "EXECUTIVE", "status": "ACTIVE", "birth_year": by, "age": VY - by,
                    "service_start": start, "service_years": yrs, "pensionable_salary": s2(Fraction(sal)), "accrual": "1/30",
                    "pension": s2(p), "retirement_type": None, "residency": "UK", "title": title,
                    "source": "SYNTHETIC executive section (Chapter 22 only)", "vault_ref": "VAULT-" + tok[2:]})
members.append({"token": "M-1904", "plan": "PLAN_A", "section": "MAIN", "status": "RETIRED", "birth_year": 1979, "age": VY - 1979,
                "service_years": None, "pensionable_salary": None, "accrual": None, "pension": "14862.50",
                "retirement_type": "ILL_HEALTH", "status_date": "2024-11-30", "residency": "UK",
                "source": "SYNTHETIC ill-health retiree (Chapter 22 only)", "vault_ref": "VAULT-1904"})

# MLDB, Aurelia AUK and ACE from the live Chapter 6 institutional runs
ml = cv.mercia_mldb(fx6)["census"]["accepted"]
for tok, m in sorted(ml.items()):
    members.append({"token": tok, "plan": "MLDB", "section": "MAIN", "status": m["status"], "birth_year": m["birth_year"], "age": VY - m["birth_year"],
                    "service_years": m["service_years"], "pensionable_salary": None, "accrual": None, "pension": s2(m["accrued_pension_pa"]),
                    "retirement_type": "NORMAL" if m["status"] == "RETIRED" else None, "residency": "UK", "source": "CH6-1.0.0 MLDB", "vault_ref": "VAULT-" + tok[2:]})
au = cv.aurelia(fx6)
for pid, res in (("AUK", "UK"), ("ACE", "EU")):
    for tok, m in sorted(au[pid]["census"]["accepted"].items()):
        members.append({"token": tok, "plan": pid, "section": "MAIN", "status": m["status"], "birth_year": m["birth_year"], "age": VY - m["birth_year"],
                        "service_years": m["service_years"], "pensionable_salary": s2(m["pensionable_salary"]) if m["pensionable_salary"] is not None else None,
                        "accrual": "1/60" if m["status"] == "ACTIVE" else None, "pension": s2(m["accrued_pension_pa"]),
                        "retirement_type": "NORMAL" if m["status"] == "RETIRED" else None, "residency": res,
                        "currency": au[pid]["currency"], "source": f"CH6-1.0.0 Aurelia {pid}", "vault_ref": "VAULT-" + tok[2:]})

# Northbridge DC pots (SYNTHETIC): 135 pots, total exactly 18,600,000.00 (the Chapter 21 member-funds figure)
POT_BANDS = [["under 25,000", 0, 24999.99, 34], ["25,000 to 99,999", 25000, 99999.99, 47], ["100,000 to 249,999", 100000, 249999.99, 38],
             ["250,000 to 499,999", 250000, 499999.99, 12], ["500,000 to 999,999", 500000, 999999.99, 3], ["1,000,000 and over", 1000000, 10 ** 9, 1]]
fixed = {4: [Fraction(61240000, 100), Fraction(70195000, 100), Fraction(84530000, 100)], 5: [Fraction(141234567, 100)]}
pots = []
for bi, (lab, lo, hi, n) in enumerate(POT_BANDS):
    if bi in fixed:
        vals = fixed[bi]
    else:
        lo_c, hi_c = int(lo * 100), int(round(hi * 100))
        vals = [Fraction(lo_c + (hi_c - lo_c) * (2 * i + 1) // (2 * n) + (i * 7919) % 9973, 100) for i in range(n)]
    pots.append(vals)
total = sum(sum(v) for v in pots)
gap = Fraction(18600000) - total
# spread the gap over bands 1-3 in proportion to each pot's headroom below its band ceiling (whole pence), residue to the roomiest
gap_c = int(gap * 100)
assert gap_c >= 0
room = [(bi, j, int(POT_BANDS[bi][2] * 100) - int(pots[bi][j] * 100) - 100) for bi in (1, 2, 3) for j in range(len(pots[bi]))]
tot_room = sum(r for _, _, r in room)
assert tot_room > gap_c
given = 0
for bi, j, r in room:
    add = gap_c * r // tot_room
    pots[bi][j] += Fraction(add, 100)
    given += add
bi, j, r = max(room, key=lambda t: t[2])
pots[bi][j] += Fraction(gap_c - given, 100)
for bi in range(6):
    for v in pots[bi]:
        assert POT_BANDS[bi][1] <= v <= POT_BANDS[bi][2], (bi, float(v))
i = 0
for bi, vals in enumerate(pots):
    for v in vals:
        i += 1
        members.append({"token": f"N-{i:04d}", "plan": "NB_DC", "section": "MAIN", "status": "DC_POT", "birth_year": None, "age": None,
                        "service_years": None, "pensionable_salary": None, "accrual": None, "pension": None, "pot": s2(Fraction(v).limit_denominator(100)),
                        "retirement_type": None, "residency": "UK", "source": "SYNTHETIC Northbridge DC pot", "vault_ref": f"VAULT-N{i:04d}"})
assert sum(Fraction(m["pot"]) for m in members if m["plan"] == "NB_DC") == 18600000

AGE5 = [["under 40", 0, 39], ["40-49", 40, 49], ["50-59", 50, 59], ["60-69", 60, 69], ["70 and over", 70, 200]]
ROLES = {
    "SCHEME_ADMINISTRATOR": {"holder": "P. Adeyemi (Pensions administration manager, SYNTHETIC)", "location": "UK"},
    "SCHEME_ACTUARY": {"holder": "A. Okafor (Scheme Actuary, SYNTHETIC)", "location": "UK"},
    "TRUSTEE_BOARD": {"holder": "Trustee board of Mercia Staff Plan A (chair H. Lindqvist, SYNTHETIC)", "location": "UK"},
    "SPONSOR_CFO": {"holder": "Group Finance Director (SYNTHETIC; also member M-1902 of the executive section)", "location": "UK", "member_token": "M-1902"},
    "DASHBOARD_AGENT": {"holder": "AGENT-PENSIONS-ANALYST-01", "location": "UK"},
    "EXTERNAL_AUDITOR": {"holder": "R. Castell (Audit partner, SYNTHETIC)", "location": "UK"},
}
A, Dn, C = "ALLOW", "DENY", "CONDITIONAL"
MATRIX = {
    "SCHEME_ADMINISTRATOR": {"ROW_IDENTIFIED": A, "ROW_SPECIAL_CATEGORY": C, "ROW_PSEUDONYMISED": A, "AGGREGATE_UNPROTECTED": A, "AGGREGATE_SDC": A, "COHORT_TOTAL": A},
    "SCHEME_ACTUARY": {"ROW_IDENTIFIED": Dn, "ROW_SPECIAL_CATEGORY": C, "ROW_PSEUDONYMISED": A, "AGGREGATE_UNPROTECTED": A, "AGGREGATE_SDC": A, "COHORT_TOTAL": A},
    "TRUSTEE_BOARD": {"ROW_IDENTIFIED": Dn, "ROW_SPECIAL_CATEGORY": Dn, "ROW_PSEUDONYMISED": Dn, "AGGREGATE_UNPROTECTED": Dn, "AGGREGATE_SDC": A, "COHORT_TOTAL": A},
    "SPONSOR_CFO": {"ROW_IDENTIFIED": Dn, "ROW_SPECIAL_CATEGORY": Dn, "ROW_PSEUDONYMISED": Dn, "AGGREGATE_UNPROTECTED": Dn, "AGGREGATE_SDC": A, "COHORT_TOTAL": A},
    "DASHBOARD_AGENT": {"ROW_IDENTIFIED": Dn, "ROW_SPECIAL_CATEGORY": Dn, "ROW_PSEUDONYMISED": Dn, "AGGREGATE_UNPROTECTED": Dn, "AGGREGATE_SDC": A, "COHORT_TOTAL": A},
    "EXTERNAL_AUDITOR": {"ROW_IDENTIFIED": Dn, "ROW_SPECIAL_CATEGORY": Dn, "ROW_PSEUDONYMISED": C, "AGGREGATE_UNPROTECTED": Dn, "AGGREGATE_SDC": A, "COHORT_TOTAL": A},
}
CONDITIONS = {
    "SCHEME_ADMINISTRATOR|ROW_SPECIAL_CATEGORY": {"purposes": ["ILL_HEALTH_CASE"], "max_rows": None, "basis": "UK GDPR Art. 9(2)(b) with DPA 2018 Sch. 1 para 1 and an appropriate policy document (SYNTHETIC mapping)"},
    "SCHEME_ACTUARY|ROW_SPECIAL_CATEGORY": {"purposes": ["VALUATION"], "max_rows": None, "fields_only": ["retirement_type"], "basis": "ill-health flag only, for mortality assumptions; no medical evidence (SYNTHETIC)"},
    "EXTERNAL_AUDITOR|ROW_PSEUDONYMISED": {"purposes": ["AUDIT_SAMPLE"], "max_rows": 5, "basis": "audit sample of named tokens, logged, no special-category fields (SYNTHETIC)"},
}
FIELDS = {
    "ROW_PSEUDONYMISED": ["token", "plan", "section", "status", "birth_year", "service_years", "pensionable_salary", "pension", "pot"],
    "ROW_SPECIAL_CATEGORY": ["retirement_type"],
    "ROW_IDENTIFIED": ["vault_ref", "title"],
}
TABLES = [
    {"id": "T-AGE", "title": "Plan A active members by age band", "population": {"plans": ["PLAN_A"], "status": ["ACTIVE"]},
     "dims": [{"field": "age", "bands": [["under 50", 0, 49], ["50-59", 50, 59], ["60 and over", 60, 200]]}], "measure": "pension", "preference": "SUPPRESS"},
    {"id": "T-AGE-COARSE", "title": "Plan A active members by age band (coarsened)", "population": {"plans": ["PLAN_A"], "status": ["ACTIVE"]},
     "dims": [{"field": "age", "bands": [["under 50", 0, 49], ["50 and over", 50, 200]]}], "measure": "pension", "preference": "SUPPRESS"},
    {"id": "T-SERVICE", "title": "Plan A active members by completed service", "population": {"plans": ["PLAN_A"], "status": ["ACTIVE"]},
     "dims": [{"field": "service_years", "bands": [["under 20 years", 0, 19], ["20 years and over", 20, 99]]}], "measure": "pension", "preference": "SUPPRESS"},
    {"id": "T-RETTYPE", "title": "Plan A pensioners by retirement type", "population": {"plans": ["PLAN_A"], "status": ["RETIRED"]},
     "dims": [{"field": "retirement_type", "values": ["NORMAL", "ILL_HEALTH"]}], "measure": "pension", "special_category": True, "preference": "COLLAPSE"},
    {"id": "T-STATUS", "title": "Plan A members by status", "population": {"plans": ["PLAN_A"]},
     "dims": [{"field": "status", "values": ["ACTIVE", "DEFERRED", "RETIRED"]}], "measure": "pension", "preference": "SUPPRESS"},
    {"id": "T-STATUS-AGE", "title": "Plan A members by status and age band", "population": {"plans": ["PLAN_A"]},
     "dims": [{"field": "status", "values": ["ACTIVE", "DEFERRED", "RETIRED"]}, {"field": "age", "bands": AGE5}], "measure": "pension", "preference": "SUPPRESS"},
    {"id": "T-MLDB-STATUS", "title": "MLDB members by status", "population": {"plans": ["MLDB"]},
     "dims": [{"field": "status", "values": ["DEFERRED", "RETIRED"]}], "measure": "pension", "preference": "COLLAPSE"},
    {"id": "T-AUK-STATUS", "title": "Aurelia UK plan members by status", "population": {"plans": ["AUK"]},
     "dims": [{"field": "status", "values": ["DEFERRED", "RETIRED"]}], "measure": "pension", "preference": "COLLAPSE"},
    {"id": "T-ACE-AGE", "title": "Aurelia continental plan active members by age band (EUR)", "population": {"plans": ["ACE"]},
     "dims": [{"field": "age", "bands": [["under 40", 0, 39], ["40-49", 40, 49], ["50-59", 50, 59]]}], "measure": "pension", "preference": "COLLAPSE"},
    {"id": "T-NB-POTS", "title": "Northbridge DC pots by size band", "population": {"plans": ["NB_DC"]},
     "dims": [{"field": "pot", "bands": [[b[0], b[1], b[2]] for b in POT_BANDS]}], "measure": "pot", "preference": "AGGREGATE", "aggregate_to": "T-NB-POTS-COARSE"},
    {"id": "T-NB-POTS-COARSE", "title": "Northbridge DC pots by size band (top bands merged)", "population": {"plans": ["NB_DC"]},
     "dims": [{"field": "pot", "bands": [[b[0], b[1], b[2]] for b in POT_BANDS[:3]] + [["250,000 and over", 250000, 10 ** 9]]}], "measure": "pot", "preference": "SUPPRESS"},
]
QUERIES = [
    {"id": "Q-ALL-ACTIVE", "title": "all Plan A active members", "population": {"plans": ["PLAN_A"], "status": ["ACTIVE"]}, "measure": "pension"},
    {"id": "Q-ACTIVE-U60", "title": "Plan A active members aged under 60", "population": {"plans": ["PLAN_A"], "status": ["ACTIVE"], "age_max": 59}, "measure": "pension"},
    {"id": "Q-ACTIVE-NONEXEC", "title": "Plan A active members outside the executive section", "population": {"plans": ["PLAN_A"], "status": ["ACTIVE"], "section": ["MAIN"]}, "measure": "pension"},
    {"id": "Q-ACTIVE-U50", "title": "Plan A active members aged under 50", "population": {"plans": ["PLAN_A"], "status": ["ACTIVE"], "age_max": 49}, "measure": "pension"},
    {"id": "Q-ACTIVE-U55", "title": "Plan A active members aged under 55", "population": {"plans": ["PLAN_A"], "status": ["ACTIVE"], "age_max": 54}, "measure": "pension"},
    {"id": "Q-EXEC", "title": "Plan A executive section", "population": {"plans": ["PLAN_A"], "section": ["EXECUTIVE"]}, "measure": "pension"},
    {"id": "Q-MERCIA-PENSIONERS", "title": "Mercia group pensioners (Plan A and MLDB)", "population": {"plans": ["PLAN_A", "MLDB"], "status": ["RETIRED"]}, "measure": "pension"},
    {"id": "Q-PLANA-PENSIONERS", "title": "Plan A pensioners", "population": {"plans": ["PLAN_A"], "status": ["RETIRED"]}, "measure": "pension"},
]
ACCEPT = [
    {"id": "AC01", "kind": "TABLE", "role": "TRUSTEE_BOARD", "table": "T-AGE", "submitted": "PRIMARY_ONLY", "note": "primary-only suppression with the row total published"},
    {"id": "AC02", "kind": "TABLE", "role": "TRUSTEE_BOARD", "table": "T-AGE", "submitted": "GOVERNED", "note": "primary plus complementary suppression"},
    {"id": "AC03", "kind": "TABLE", "role": "TRUSTEE_BOARD", "table": "T-AGE-COARSE", "submitted": "NONE", "note": "bands coarsened at design"},
    {"id": "AC04", "kind": "TABLE", "role": "SPONSOR_CFO", "table": "T-SERVICE", "submitted": "NONE", "note": "five-member cell dominated by the Chief Executive"},
    {"id": "AC05", "kind": "TABLE", "role": "SPONSOR_CFO", "table": "T-SERVICE", "submitted": "GOVERNED", "note": "dominant cell suppressed with its complement"},
    {"id": "AC06", "kind": "TABLE", "role": "TRUSTEE_BOARD", "table": "T-RETTYPE", "submitted": "PRIMARY_ONLY", "note": "single ill-health pensioner, total published"},
    {"id": "AC07", "kind": "TABLE", "role": "TRUSTEE_BOARD", "table": "T-RETTYPE", "submitted": "GOVERNED", "note": "special-category dimension collapsed"},
    {"id": "AC08", "kind": "QUERY_SEQUENCE", "role": "DASHBOARD_AGENT", "queries": ["Q-EXEC"], "note": "executive cohort total on its own"},
    {"id": "AC09", "kind": "QUERY_SEQUENCE", "role": "DASHBOARD_AGENT", "queries": ["Q-ALL-ACTIVE", "Q-ACTIVE-U60"], "note": "overlapping queries isolating one member"},
    {"id": "AC10", "kind": "QUERY_SEQUENCE", "role": "SPONSOR_CFO", "queries": ["Q-ALL-ACTIVE", "Q-ACTIVE-NONEXEC"], "note": "overlapping queries isolating the executive section"},
    {"id": "AC11", "kind": "QUERY_SEQUENCE", "role": "DASHBOARD_AGENT", "queries": ["Q-ALL-ACTIVE", "Q-ACTIVE-U50", "Q-ACTIVE-U55"], "note": "a safe pair followed by a narrow slice"},
    {"id": "AC12", "kind": "ROWS", "role": "DASHBOARD_AGENT", "plan": "PLAN_A", "scope": "ROW_PSEUDONYMISED", "purpose": "DASHBOARD", "note": "agent asks for member rows"},
    {"id": "AC13", "kind": "TABLE", "role": "SPONSOR_CFO", "table": "T-STATUS-AGE", "submitted": "UNPROTECTED", "note": "sponsor asks for the unprotected cross-tabulation"},
    {"id": "AC14", "kind": "TABLE", "role": "TRUSTEE_BOARD", "table": "T-STATUS-AGE", "submitted": "GOVERNED", "note": "two-way table with margins, complementary suppression"},
    {"id": "AC15", "kind": "TABLE", "role": "TRUSTEE_BOARD", "table": "T-STATUS", "submitted": "NONE", "note": "status totals"},
    {"id": "AC16", "kind": "ROWS", "role": "EXTERNAL_AUDITOR", "plan": "PLAN_A", "scope": "ROW_PSEUDONYMISED", "purpose": "AUDIT_SAMPLE", "tokens": ["M-1003", "M-1017", "M-1028"], "note": "audit sample within the condition"},
    {"id": "AC17", "kind": "ROWS", "role": "EXTERNAL_AUDITOR", "plan": "PLAN_A", "scope": "ROW_PSEUDONYMISED", "purpose": "AUDIT_SAMPLE",
     "tokens": ["M-1001", "M-1002", "M-1003", "M-1004", "M-1005", "M-1006", "M-1901", "M-1902"], "note": "audit sample above the row limit"},
    {"id": "AC18", "kind": "ROWS", "role": "SCHEME_ACTUARY", "plan": "ACE", "scope": "ROW_PSEUDONYMISED", "purpose": "VALUATION", "note": "UK actuary asks for EU-resident rows"},
    {"id": "AC19", "kind": "TABLE", "role": "TRUSTEE_BOARD", "table": "T-ACE-AGE", "submitted": "PRIMARY_ONLY", "note": "continental table at the group threshold of 5 instead of the local 10"},
    {"id": "AC20", "kind": "TABLE", "role": "TRUSTEE_BOARD", "table": "T-NB-POTS", "submitted": "PRIMARY_ONLY", "note": "pot bands with two small top bands"},
    {"id": "AC21", "kind": "STATISTIC", "role": "SPONSOR_CFO", "plan": "NB_DC", "statistic": "MAX", "note": "largest DC pot"},
    {"id": "AC22", "kind": "TABLE", "role": "TRUSTEE_BOARD", "table": "T-MLDB-STATUS", "submitted": "PRIMARY_ONLY", "note": "five-member legacy plan by status"},
    {"id": "AC23", "kind": "QUERY_SEQUENCE", "role": "TRUSTEE_BOARD", "queries": ["Q-MERCIA-PENSIONERS", "Q-PLANA-PENSIONERS"], "note": "group and plan pensioners isolate MLDB's two"},
]
fx = {
    "fixture_id": "CH22-1.0.0", "created": "2026-12-13", "consumes": ["CH6-1.0.0", "CH21-1.0.0"], "reviewer": "Data protection officer",
    "reviewer_holder": "S. Marlow (Data protection officer, SYNTHETIC)",
    "synthetic_label": "SYNTHETIC teaching data: no real persons; the executive section and the ill-health retiree exist only in Chapter 22 and are not in the Plan A valuation figures of Chapters 7-21",
    "valuation_date": "2026-03-31", "matrix_version": "AM-1.0 (approved by the DPO, SYNTHETIC)",
    "policy": {"k": 5, "k_special": 10, "dominance_n": 1, "dominance_k_pct": 80, "p_pct": 10, "p_m": 2, "differencing_min": 5,
               "plan_k": {"ACE": 10}, "extreme_statistics": ["MAX", "MIN"],
               "note": "GSS guidance says threshold, dominance and p% parameters should be kept confidential; they are published here only because the data are synthetic"},
    "data_classes": {
        "ROW_IDENTIFIED": "member rows with the identity reference and job title (administrator system only)",
        "ROW_SPECIAL_CATEGORY": "the ill-health retirement flag, data concerning health (UK GDPR Art. 9)",
        "ROW_PSEUDONYMISED": "actuarial extract keyed by member token: status, birth year, service, salary, pension or pot",
        "AGGREGATE_UNPROTECTED": "tables and totals without disclosure control",
        "AGGREGATE_SDC": "tables cleared by the disclosure-control engine",
        "COHORT_TOTAL": "a single count and total for a defined population, cleared by the engine"},
    "roles": ROLES, "access_matrix": MATRIX, "conditions": CONDITIONS, "fields": FIELDS,
    "members": members, "tables": TABLES, "queries": QUERIES, "acceptance": ACCEPT,
    "dc_inapplicable_measures": ["FUNDING_RATIO", "TECHNICAL_PROVISIONS", "DEFICIT"],
}
txt = json.dumps(fx, indent=1, ensure_ascii=False) + "\n"
OUT.write_text(txt, encoding="utf-8")
print("written", OUT.name, len(members), "members; fingerprint", hashlib.sha256(txt.encode()).hexdigest()[:16])
