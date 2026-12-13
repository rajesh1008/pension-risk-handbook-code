#!/usr/bin/env python3
"""Chapter 6 lab: census validator, transfer repair ledger and cohort dictionary (fixture CH6-1.0.0).

Standard library only. Every amount is an exact Fraction of pounds; floats are refused.
The lab never needs a name, national identifier, full date of birth or contact detail: members are
identified by pseudonymous tokens (M-1001, ...) and ages are derived from birth year only.

Pipeline (each step writes to an immutable, hash-stamped audit ledger):
  1. as_at_snapshot  - bitemporal selection: valid time (effective_from <= valuation date) and
                       knowledge time (known_at <= known-at cutoff); every raw row gets a disposition.
  2. validate_row    - rules DQ01-DQ08, DQ10 on the selected version of each member.
  3. resolve_transfers - business-key de-duplication of transfer-in credits: exact same-member
                       duplicates repaired, cross-member duplicates and near duplicates quarantined, never deleted.
  4. build_census    - accepted members with accrued pension; quarantined members with reasons;
                       reconciliation invariants.
  5. release_dashboard - aggregate cohort x age-band release with small-cell suppression and a
                       zero-PII guard (PiiExposureError).
Planted teaching bugs: dedupe_naive_by_name_and_dob, drop_duplicate_silently.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
from datetime import date
from fractions import Fraction
from pathlib import Path

FIXTURE = Path(__file__).with_name("fixture_ch06.json")
TOKEN_RE = re.compile(r"^M-\d{4}$")
COHORTS = ("ACTIVE", "DEFERRED", "RETIRED")

RULES = {
    "DQ01": "SERVICE_START_BEFORE_PLAUSIBLE_AGE",
    "DQ02": "STATUS_DATE_BEFORE_SERVICE_START",
    "DQ03": "ACTIVE_WITH_PENSION_IN_PAYMENT",
    "DQ04": "REQUIRED_AMOUNT_MISSING_OR_NEGATIVE",
    "DQ05": "FUTURE_DATED_FIELD",
    "DQ06": "JOINED_AFTER_CLOSURE_TO_NEW_ENTRANTS",
    "DQ07": "ACTIVE_IN_PLAN_CLOSED_TO_ACCRUAL",
    "DQ08": "MISSING_STATUS_DATE",
    "DQ09": "PHANTOM_TRANSFER_MEMBER",
    "DQ10": "UNKNOWN_STATUS",
}


class CensusError(Exception):
    """Base class for structured census errors."""


class PiiExposureError(CensusError):
    """Raised when an aggregate release would carry a direct identifier or a pseudonymous token."""


class InapplicableMeasureError(CensusError):
    """Raised when a DB measure is requested for a DC arrangement (status INAPPLICABLE_DC_PLAN)."""
    status = "INAPPLICABLE_DC_PLAN"


class ReconciliationError(CensusError):
    """Raised when input rows are not fully accounted for by the dispositions."""


# ------------------------------------------------------------------ helpers
def load_fixture(path: Path | None = None) -> dict:
    return json.loads((path or FIXTURE).read_text(encoding="utf-8"))


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


def _frac(x) -> Fraction:
    if isinstance(x, float):
        raise TypeError("floats are not accepted for money; use int, str or Fraction")
    return Fraction(x)


def row_hash(row: dict) -> str:
    return hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def completed_years(start: date, end: date) -> int:
    """Whole years from start to end (anniversary on or before end counts)."""
    if end < start:
        return 0
    return end.year - start.year - ((end.month, end.day) < (start.month, start.day))


def age_band(birth_year: int, valuation_year: int, bands: list) -> str:
    age = valuation_year - birth_year
    for label, lo, hi in bands:
        if lo <= age <= hi:
            return label
    raise ValueError(f"age {age} outside all bands")


def money(x: Fraction) -> str:
    """Format whole pounds with thousands separators; two decimals if fractional."""
    if x.denominator == 1:
        return f"{x.numerator:,}"
    q = (abs(x) * 100 + Fraction(1, 2)).__floor__()
    return ("-" if x < 0 else "") + f"{q // 100:,}.{q % 100:02d}"


class Ledger:
    """Append-only audit ledger. Entries are never edited; raw rows are hashed, never mutated."""

    def __init__(self):
        self._entries: list[dict] = []

    def write(self, obj: str, oid: str, action: str, raw: dict, rule: str | None = None,
              related_to: str | None = None, reason: str = "") -> None:
        self._entries.append({"seq": len(self._entries) + 1, "object": obj, "id": oid, "action": action,
                              "rule": rule, "related_to": related_to, "raw_sha256": row_hash(raw), "reason": reason})

    @property
    def entries(self) -> tuple:
        return tuple(dict(e) for e in self._entries)

    def count(self, obj: str, action: str | None = None) -> int:
        return sum(1 for e in self._entries if e["object"] == obj and (action is None or e["action"] == action))


# ------------------------------------------------------------------ step 1: bitemporal snapshot
def as_at_snapshot(rows: list[dict], valuation_date: str, known_at_cutoff: str, ledger: Ledger | None = None):
    """Select, for each token, the latest version valid at the valuation date and known by the cutoff."""
    vd, kc = _d(valuation_date), _d(known_at_cutoff)
    ledger = ledger if ledger is not None else Ledger()
    by_token: dict[str, list[dict]] = {}
    for r in rows:
        by_token.setdefault(r["member_token"], []).append(r)
    selected: dict[str, dict] = {}
    disposition: dict[str, str] = {}
    for tok in sorted(by_token):
        eligible = []
        for r in by_token[tok]:
            if _d(r["known_at"]) > kc:
                disposition[r["row_id"]] = "NOT_YET_KNOWN"
            elif _d(r["effective_from"]) > vd:
                disposition[r["row_id"]] = "FUTURE_EFFECTIVE"
            else:
                eligible.append(r)
        if eligible:
            eligible.sort(key=lambda r: (r["effective_from"], r["known_at"], r["row_id"]))
            chosen = eligible[-1]
            selected[tok] = chosen
            disposition[chosen["row_id"]] = "SELECTED"
            for r in eligible[:-1]:
                disposition[r["row_id"]] = "SUPERSEDED"
    for r in rows:
        d = disposition[r["row_id"]]
        reason = {"NOT_YET_KNOWN": f"known_at {r['known_at']} after cutoff {known_at_cutoff}",
                  "FUTURE_EFFECTIVE": f"effective_from {r['effective_from']} after valuation date {valuation_date}",
                  "SUPERSEDED": "a later valid, known version exists",
                  "SELECTED": "latest valid, known version"}[d]
        ledger.write("census_row", r["row_id"], d, r, related_to=r["member_token"], reason=reason)
    return selected, disposition


# ------------------------------------------------------------------ step 2: validation rules
def validate_row(r: dict, fx: dict, plan_rules: dict | None = None) -> list[str]:
    """Return the rule codes a selected member version breaks (empty list = passes)."""
    plan_rules = plan_rules or {}
    vd = _d(fx["valuation_date"])
    codes = []
    status = r.get("status")
    if status not in COHORTS:
        return ["DQ10"]
    start, sdate = _d(r.get("service_start")), _d(r.get("status_date"))
    if start is None or start.year - r["birth_year"] < fx["min_entry_age_years"]:
        codes.append("DQ01")
    if sdate is not None and start is not None and sdate < start:
        codes.append("DQ02")
    if status == "ACTIVE" and (r.get("pension_in_payment") or 0) > 0:
        codes.append("DQ03")
    need = {"ACTIVE": "pensionable_salary", "DEFERRED": "preserved_pension", "RETIRED": "pension_in_payment"}[status]
    v = r.get(need)
    if v is None or v < 0 or (status != "DEFERRED" and v == 0):
        codes.append("DQ04")
    if (start and start > vd) or (sdate and sdate > vd):
        codes.append("DQ05")
    closed_from = plan_rules.get("closed_to_new_entrants_from")
    if status == "ACTIVE" and closed_from and start and start >= _d(closed_from):
        codes.append("DQ06")
    if status == "ACTIVE" and plan_rules.get("closed_to_accrual"):
        codes.append("DQ07")
    if status in ("DEFERRED", "RETIRED") and sdate is None:
        codes.append("DQ08")
    return codes


# ------------------------------------------------------------------ step 3: transfer repair
def resolve_transfers(transfers: list[dict], members: dict[str, dict], ledger: Ledger) -> dict:
    """De-duplicate transfer-in credits on the business key (source_ref, received_date).

    Exact duplicate on the same member  -> keep lowest transfer_id, REPAIRED_DUPLICATE for the rest.
    Exact duplicate on another member    -> QUARANTINED (identity decision for the administrator).
    Same key, different amounts          -> QUARANTINED near duplicate; both credits withheld and disclosed.
    Transfer to a token not in census    -> QUARANTINED unmatched.
    Nothing is deleted: every raw row receives exactly one ledger entry.
    """
    groups: dict[tuple, list[dict]] = {}
    for t in transfers:
        groups.setdefault((t["source_ref"], t["received_date"]), []).append(t)
    out = {"accepted": [], "repaired": [], "quarantined": [], "disclosures": [], "cross_member_tokens": set()}
    for key in sorted(groups):
        g = sorted(groups[key], key=lambda t: t["transfer_id"])
        amounts = {(t["amount_gbp"], t["credited_pension_pa"]) for t in g}
        if len(amounts) > 1:
            credits = sorted(_frac(t["credited_pension_pa"]) for t in g)
            out["disclosures"].append({"source_ref": key[0], "received_date": key[1],
                                       "member_tokens": sorted({t["member_token"] for t in g}),
                                       "transfer_ids": [t["transfer_id"] for t in g],
                                       "withheld_credit_min_pa": credits[0], "withheld_credit_max_pa": credits[-1]})
            for t in g:
                out["quarantined"].append(t)
                ledger.write("transfer", t["transfer_id"], "QUARANTINED", t, rule="NEAR_DUPLICATE",
                             related_to=",".join(x["transfer_id"] for x in g if x is not t),
                             reason="same business key, different amounts: administrator evidence required")
            continue
        keeper = g[0]
        for t in g:
            if t["member_token"] not in members:
                out["quarantined"].append(t)
                ledger.write("transfer", t["transfer_id"], "QUARANTINED", t, rule="UNMATCHED_MEMBER",
                             reason="receiving token not in the selected census")
            elif t is keeper:
                out["accepted"].append(t)
                ledger.write("transfer", t["transfer_id"], "ACCEPTED", t, reason="first occurrence of business key")
            elif t["member_token"] == keeper["member_token"]:
                out["repaired"].append(t)
                ledger.write("transfer", t["transfer_id"], "REPAIRED_DUPLICATE", t, rule="EXACT_DUPLICATE",
                             related_to=keeper["transfer_id"], reason="identical key, amount and member; credit counted once")
            else:
                out["quarantined"].append(t)
                out["cross_member_tokens"].add(t["member_token"])
                ledger.write("transfer", t["transfer_id"], "QUARANTINED", t, rule="CROSS_MEMBER_DUPLICATE",
                             related_to=keeper["transfer_id"],
                             reason="identical key and amount credited to a different token: possible re-keyed member")
    return out


# ------------------------------------------------------------------ step 4: the census
def plan_rules_for(fx: dict) -> dict:
    return {"closed_to_new_entrants_from": fx["plan"].get("closed_to_new_entrants_from"),
            "closed_to_accrual": fx["plan"].get("closed_to_accrual", False)}


def build_census(fx: dict, known_at_cutoff: str | None = None, rows: list | None = None,
                 transfers: list | None = None, plan_rules: dict | None = None) -> dict:
    fx_view = fx
    raw_rows = copy.deepcopy(rows if rows is not None else fx["census_rows"])
    raw_tr = copy.deepcopy(transfers if transfers is not None else fx.get("transfers_in", []))
    cutoff = known_at_cutoff or fx["known_at_cutoff"]
    rules = plan_rules if plan_rules is not None else plan_rules_for(fx)
    ledger = Ledger()
    selected, disposition = as_at_snapshot(raw_rows, fx["valuation_date"], cutoff, ledger)
    quarantined: dict[str, list[str]] = {}
    valid: dict[str, dict] = {}
    for tok, r in selected.items():
        codes = validate_row(r, fx_view, rules)
        if codes:
            quarantined[tok] = codes
        else:
            valid[tok] = r
    tr = resolve_transfers(raw_tr, valid, ledger)
    credit: dict[str, Fraction] = {}
    count_by: dict[str, int] = {}
    for t in tr["accepted"]:
        credit[t["member_token"]] = credit.get(t["member_token"], Fraction(0)) + _frac(t["credited_pension_pa"])
        count_by[t["member_token"]] = count_by.get(t["member_token"], 0) + 1
    # a member whose whole benefit is a quarantined cross-member duplicate is a phantom candidate
    for tok in sorted(tr["cross_member_tokens"]):
        r = valid.get(tok)
        if r is not None and _frac(r.get("preserved_pension") or 0) == 0 and r.get("pensionable_salary") in (None, 0) \
                and tok not in credit:
            quarantined[tok] = ["DQ09"]
            del valid[tok]
    for tok, codes in sorted(quarantined.items()):
        ledger.write("member", tok, "QUARANTINED", selected[tok], rule=",".join(codes),
                     reason="; ".join(RULES[c] for c in codes))
    vd = _d(fx["valuation_date"])
    den = fx["plan"]["accrual_denominator"]
    accepted = {}
    for tok, r in sorted(valid.items()):
        if r["status"] == "ACTIVE":
            yrs = completed_years(_d(r["service_start"]), vd)
            own = _frac(r["pensionable_salary"]) * yrs / den
        elif r["status"] == "DEFERRED":
            yrs, own = None, _frac(r["preserved_pension"])
        else:
            yrs, own = None, _frac(r["pension_in_payment"])
        tcredit = credit.get(tok, Fraction(0)) if r["status"] != "RETIRED" else Fraction(0)
        accepted[tok] = {"member_token": tok, "status": r["status"], "birth_year": r["birth_year"],
                         "service_years": yrs, "pensionable_salary": _frac(r["pensionable_salary"]) if r["status"] == "ACTIVE" else None,
                         "own_pension_pa": own, "transfer_credit_pa": tcredit, "accrued_pension_pa": own + tcredit,
                         "dependant_data": r.get("dependant_data"), "row_id": r["row_id"]}
        ledger.write("member", tok, "ACCEPTED", r, reason="passes DQ01-DQ10")
    recon = reconcile(raw_rows, disposition, selected, accepted, quarantined, raw_tr, tr)
    return {"fixture_id": fx.get("fixture_id"), "valuation_date": fx["valuation_date"], "known_at_cutoff": cutoff,
            "accepted": accepted, "quarantined": quarantined, "selected": selected, "disposition": disposition,
            "transfers": tr, "ledger": ledger, "reconciliation": recon}


def reconcile(raw_rows, disposition, selected, accepted, quarantined, raw_tr, tr) -> dict:
    """Input row count must equal the sum of dispositions; selected = accepted + quarantined."""
    c = {k: 0 for k in ("SELECTED", "SUPERSEDED", "FUTURE_EFFECTIVE", "NOT_YET_KNOWN")}
    for d in disposition.values():
        c[d] += 1
    r = {"census_rows_in": len(raw_rows), **{k.lower(): v for k, v in c.items()},
         "members_selected": len(selected), "members_accepted": len(accepted), "members_quarantined": len(quarantined),
         "transfers_in": len(raw_tr), "transfers_accepted": len(tr["accepted"]),
         "transfers_repaired": len(tr["repaired"]), "transfers_quarantined": len(tr["quarantined"])}
    if r["census_rows_in"] != sum(c.values()):
        raise ReconciliationError("census rows not fully dispositioned")
    if r["members_selected"] != r["members_accepted"] + r["members_quarantined"]:
        raise ReconciliationError("selected members != accepted + quarantined")
    if r["transfers_in"] != r["transfers_accepted"] + r["transfers_repaired"] + r["transfers_quarantined"]:
        raise ReconciliationError("transfers in != accepted + repaired + quarantined")
    return r


# ------------------------------------------------------------------ cohort dictionary and totals
def cohort_dictionary(fx: dict) -> list[dict]:
    """The work product: what each cohort means, what it needs, and what it never needs."""
    common_never = sorted(fx["pii_fields"])
    return [
        {"cohort": "ACTIVE", "definition": "in pensionable service at the valuation date (selected version, valid and known)",
         "required_fields": ["member_token", "status", "birth_year", "service_start", "pensionable_salary"],
         "measures": ["members", "pensionable_salary_total", "accrued_pension_pa", "capitalised_proxy"],
         "never_required": common_never, "owner": "Scheme administrator (data); Scheme Actuary (use for valuation)"},
        {"cohort": "DEFERRED", "definition": "left pensionable service with a preserved pension not yet in payment",
         "required_fields": ["member_token", "status", "birth_year", "service_start", "status_date", "preserved_pension"],
         "measures": ["members", "accrued_pension_pa", "capitalised_proxy", "dependant_data_missing"],
         "never_required": common_never, "owner": "Scheme administrator (data); Scheme Actuary (use for valuation)"},
        {"cohort": "RETIRED", "definition": "pension in payment at the valuation date",
         "required_fields": ["member_token", "status", "birth_year", "status_date", "pension_in_payment"],
         "measures": ["members", "accrued_pension_pa", "capitalised_proxy", "dependant_data_missing"],
         "never_required": common_never, "owner": "Scheme administrator (payroll of pensions); Scheme Actuary"},
    ]


def cohort_totals(census: dict, fx: dict) -> dict:
    f = fx["capitalisation_factors"]
    out = {}
    for c in COHORTS:
        ms = [m for m in census["accepted"].values() if m["status"] == c]
        acc = sum((m["accrued_pension_pa"] for m in ms), Fraction(0))
        out[c] = {"members": len(ms),
                  "pensionable_salary_total": sum((m["pensionable_salary"] for m in ms), Fraction(0)) if c == "ACTIVE" else None,
                  "accrued_pension_pa": acc, "capitalised_proxy": acc * f[c],
                  "dependant_data_missing": sum(1 for m in ms if m["dependant_data"] == "MISSING") if c != "ACTIVE" else None}
    out["TOTAL"] = {"members": sum(out[c]["members"] for c in COHORTS),
                    "accrued_pension_pa": sum((out[c]["accrued_pension_pa"] for c in COHORTS), Fraction(0)),
                    "capitalised_proxy": sum((out[c]["capitalised_proxy"] for c in COHORTS), Fraction(0))}
    return out


def withheld_disclosures(census: dict, fx: dict) -> list[dict]:
    f = fx["capitalisation_factors"]
    out = []
    for d in census["transfers"]["disclosures"]:
        tok = d["member_tokens"][0]
        m = census["accepted"].get(tok)
        factor = f[m["status"]] if m else None
        out.append({"source_ref": d["source_ref"], "credit_min_pa": d["withheld_credit_min_pa"], "credit_max_pa": d["withheld_credit_max_pa"],
                    "proxy_min": d["withheld_credit_min_pa"] * factor if factor else None,
                    "proxy_max": d["withheld_credit_max_pa"] * factor if factor else None})
    return out


# ------------------------------------------------------------------ data minimisation and release
def minimise(records: list[dict], pii_fields: list[str]) -> tuple[list[dict], list[str]]:
    """Strip direct identifiers; derive birth_year from a full date of birth, then drop the date."""
    pii = {p.lower() for p in pii_fields}
    out, stripped = [], set()
    for r in records:
        n = {}
        for k, v in r.items():
            if k.lower() in pii:
                stripped.add(k)
                if k.lower() in ("date_of_birth", "dob") and v and "birth_year" not in r:
                    n["birth_year"] = int(str(v)[:4])
                continue
            n[k] = v
        out.append(n)
    return out, sorted(stripped)


def assert_no_pii(obj, pii_fields: list[str], path: str = "release") -> None:
    pii = {p.lower() for p in pii_fields}
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in pii:
                raise PiiExposureError(f"{path}.{k}: direct identifier field in aggregate release")
            assert_no_pii(v, pii_fields, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            assert_no_pii(v, pii_fields, f"{path}[{i}]")
    elif isinstance(obj, str) and TOKEN_RE.match(obj):
        raise PiiExposureError(f"{path}: pseudonymous member token '{obj}' in aggregate release")


def _suppress_row(cells: dict[str, int], k: int) -> set[str]:
    """Primary suppression of 0 < n < k; secondary suppression if exactly one cell is suppressed."""
    sup = {b for b, n in cells.items() if 0 < n < k}
    if len(sup) == 1:
        rest = sorted((n, b) for b, n in cells.items() if b not in sup and n > 0)
        if rest:
            sup.add(rest[0][1])
    return sup


def release_dashboard(census: dict, fx: dict, k: int | None = None, extra_columns: dict | None = None) -> dict:
    """Aggregate teaching dashboard: cohort x age band, small cells suppressed, zero PII."""
    k = k or fx["small_cell_threshold"]
    vy = _d(fx["valuation_date"]).year
    bands = fx["age_bands"]
    labels = [b[0] for b in bands]
    rows = []
    totals = cohort_totals(census, fx)
    for c in COHORTS:
        ms = [m for m in census["accepted"].values() if m["status"] == c]
        cells = {b: 0 for b in labels}
        pens = {b: Fraction(0) for b in labels}
        for m in ms:
            b = age_band(m["birth_year"], vy, bands)
            cells[b] += 1
            pens[b] += m["accrued_pension_pa"]
        sup = _suppress_row(cells, k)
        for b in labels:
            n = cells[b]
            row = {"cohort": c, "age_band": b,
                   "members": (f"<{k}" if b in sup else n),
                   "accrued_pension_pa": ("suppressed" if b in sup or 0 < n < k else (money(pens[b]) if n else "0"))}
            rows.append(row)
    # cohort-level rows: the same primary/secondary rule across cohorts, then a plan total
    csup = _suppress_row({c: totals[c]["members"] for c in COHORTS}, k)
    for c in COHORTS:
        n_all = totals[c]["members"]
        rows.append({"cohort": c, "age_band": "ALL", "members": f"<{k}" if c in csup else n_all,
                     "accrued_pension_pa": "suppressed" if c in csup else (money(totals[c]["accrued_pension_pa"]) if n_all else "0")})
    n_plan = totals["TOTAL"]["members"]
    rows.append({"cohort": "PLAN", "age_band": "ALL", "members": n_plan if n_plan >= k or n_plan == 0 else f"<{k}",
                 "accrued_pension_pa": money(totals["TOTAL"]["accrued_pension_pa"]) if n_plan >= k else ("0" if n_plan == 0 else "suppressed")})
    if extra_columns:
        for r in rows:
            r.update(extra_columns)
    q = census["reconciliation"]["members_quarantined"]
    release = {"plan_id": fx["plan"]["plan_id"], "valuation_date": fx["valuation_date"], "known_at_cutoff": census["known_at_cutoff"],
               "fixture_id": fx.get("fixture_id"), "basis_note": "teaching extract; capitalised proxy is not a valuation",
               "small_cell_threshold": k, "rows": rows,
               "data_quality": {"members_quarantined": q, "detail": "restricted data-quality report (administrator and Scheme Actuary)"}}
    assert_no_pii(release, fx["pii_fields"])
    return release


# ------------------------------------------------------------------ unmatched populations
def reconcile_payroll(census: dict, payroll_rows: list[dict]) -> dict:
    """Full outer match of selected ACTIVE census tokens to payroll tokens; nothing is dropped."""
    c = {t: r for t, r in census["selected"].items() if r["status"] == "ACTIVE"}
    p = {r["member_token"]: r for r in payroll_rows}
    matched = sorted(set(c) & set(p))
    differs = sorted(t for t in matched if c[t].get("pensionable_salary") is not None
                     and c[t]["pensionable_salary"] != p[t]["pensionable_salary"])
    candidates = sorted(t for t in matched if c[t].get("pensionable_salary") is None)
    return {"matched": matched, "census_only": sorted(set(c) - set(p)), "payroll_only": sorted(set(p) - set(c)),
            "salary_differs": differs, "payroll_supplies_missing_salary": candidates,
            "inner_join_rows": len(matched), "outer_join_rows": len(set(c) | set(p))}


def headcount_bridge(dispute: dict) -> dict:
    gap = dispute["hr_active_headcount"] - dispute["admin_active_count"]
    explained = sum(x["effect_on_hr_minus_admin"] for x in dispute["components"])
    hr_true = dispute["hr_active_headcount"] - sum(x["effect_on_hr_minus_admin"] for x in dispute["components"] if x["effect_on_hr_minus_admin"] > 0)
    admin_true = dispute["admin_active_count"] + sum(x["effect_on_hr_minus_admin"] for x in dispute["components"] if x["effect_on_hr_minus_admin"] < 0)
    return {"gap": gap, "explained": explained, "unexplained": gap - explained,
            "hr_corrected": hr_true, "admin_corrected": admin_true, "agree": hr_true == admin_true}


# ------------------------------------------------------------------ institutions
def mercia_mldb(fx: dict) -> dict:
    inst = fx["institutions"]["mercia_mldb"]
    plan_fx = dict(fx, plan={"plan_id": "MLDB", "accrual_denominator": 60}, transfers_in=[], small_cell_threshold=inst["small_cell_threshold"])
    cen = build_census(plan_fx, rows=inst["rows"], transfers=[], plan_rules={"closed_to_accrual": True})
    return {"census": cen, "totals": cohort_totals(cen, plan_fx), "release": release_dashboard(cen, plan_fx)}


def aurelia(fx: dict) -> dict:
    out = {}
    for p in fx["institutions"]["aurelia"]["plans"]:
        pfx = dict(fx, plan={"plan_id": p["plan_id"], "accrual_denominator": 60}, transfers_in=[], small_cell_threshold=p["small_cell_threshold"])
        cen = build_census(pfx, rows=p["rows"], transfers=[], plan_rules={})
        out[p["plan_id"]] = {"currency": p["currency"], "threshold": p["small_cell_threshold"], "census": cen,
                             "totals": cohort_totals(cen, pfx), "release": release_dashboard(cen, pfx)}
    cur = {v["currency"] for v in out.values()}
    out["combined_salary_total"] = "HELD_MIXED_CURRENCY" if len(cur) > 1 else None
    return out


DB_MEASURES = {"accrued_pension_pa", "capitalised_proxy", "funded_ratio", "deficit", "service_years"}


def northbridge(fx: dict, measures: list[str] | None = None) -> dict:
    inst = fx["institutions"]["northbridge"]
    measures = measures or ["contributing_members", "contributions_due", "late_or_missing"]
    bad = sorted(set(measures) & DB_MEASURES)
    if bad:
        raise InapplicableMeasureError(f"INAPPLICABLE_DC_PLAN: {', '.join(bad)} not defined for {inst['plan_id']}")
    rows = inst["rows"]
    contributing = [r for r in rows if r["status"] == "ACTIVE_CONTRIBUTING"]
    due = sum((_frac(r["employee_contribution"]) + _frac(r["employer_contribution"]) for r in contributing), Fraction(0))
    late = [r for r in contributing if r["received_date"] is None or r["received_date"] > r["due_date"]]
    k = inst["small_cell_threshold"]
    n_late = len(late)
    return {"plan_id": inst["plan_id"], "month": inst["month"], "roster": len(rows),
            "by_status": {s: sum(1 for r in rows if r["status"] == s) for s in sorted({r["status"] for r in rows})},
            "contributing_members": len(contributing), "contributions_due": due,
            "late_or_missing": n_late if n_late >= k or n_late == 0 else f"<{k}", "late_or_missing_exact_restricted": n_late}


# ------------------------------------------------------------------ planted teaching bugs
def dedupe_naive_by_name_and_dob(records: list[dict]) -> list[dict]:
    """PLANTED BUG. Keys members on (name, date_of_birth). On a minimised census both are absent, so every
    record shares the key (None, None) and the whole membership collapses to one row - silently."""
    seen, out = set(), []
    for r in records:
        key = (r.get("name"), r.get("date_of_birth"))
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def drop_duplicate_silently(transfers: list[dict]) -> list[dict]:
    """PLANTED BUG. Drops later rows sharing (member_token, source_ref) without comparing amounts and
    without writing any audit entry: a near duplicate with a different amount vanishes unrecorded."""
    seen, out = set(), []
    for t in transfers:
        key = (t["member_token"], t["source_ref"])
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out


# ------------------------------------------------------------------ CLI
def main(argv=None) -> int:
    fx = load_fixture()
    cen = build_census(fx)
    tot = cohort_totals(cen, fx)
    r = cen["reconciliation"]
    print(f"{fx['fixture_id']} {fx['plan']['plan_id']} as at {fx['valuation_date']} known by {fx['known_at_cutoff']}")
    print(f"Rows {r['census_rows_in']} = selected {r['selected']} + superseded {r['superseded']} + future {r['future_effective']} + not yet known {r['not_yet_known']}")
    print(f"Members {r['members_selected']} = accepted {r['members_accepted']} + quarantined {r['members_quarantined']}")
    print(f"Transfers {r['transfers_in']} = accepted {r['transfers_accepted']} + repaired {r['transfers_repaired']} + quarantined {r['transfers_quarantined']}")
    for c in COHORTS:
        t = tot[c]
        print(f"  {c:<9} members {t['members']:>2}  accrued pension {money(t['accrued_pension_pa']):>8} pa  proxy {money(t['capitalised_proxy']):>10}")
    print(f"  TOTAL     members {tot['TOTAL']['members']:>2}  accrued pension {money(tot['TOTAL']['accrued_pension_pa']):>8} pa  proxy {money(tot['TOTAL']['capitalised_proxy']):>10}")
    rel = release_dashboard(cen, fx)
    print(f"Release rows {len(rel['rows'])}; PII check passed; quarantined disclosed as count {rel['data_quality']['members_quarantined']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
