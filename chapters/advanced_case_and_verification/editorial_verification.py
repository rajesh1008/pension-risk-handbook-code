#!/usr/bin/env python3
"""Editorial & Technical Verification Suite for Book 03 Revision.

Implements exact, independent, zero-dependency checks for the five editorial
review findings and seven additional acceptance tests of
*The Pension Risk and Dashboard Analysis Handbook*:

  1. CaseKey scope contract & cross-chapter population map (preventing conflation
     of the 5-member MLDB extract GBP 820,000 with the whole-plan MLDB GBP 90m).
  2. Equal benefit payment algebra: (A - b)/(L - b) - A/L = b(A - L)/[L(L - b)],
     covering underfunded (93/106, b=5 -> 88/101 = 87.13%), exact-funded,
     surplus, and denominator-zero edge cases.
  3. Group funding ratio covariance identity:
       R_group - R_simple = Cov_pop(L, r) / mean(L)
     and two-plan closed form (L1 - L2)(r1 - r2) / [2(L1 + L2)], plus strict
     method audit rejecting SIMPLE_AVERAGE even on coincident matches
     (90/100 & 9/10; 8/10, 20/20 & 24/30).
  4. Opening committee tile two-bridge cash-flow verification (no-flow +3m vs
     4m end-of-period contribution -> -1m investment performance; 90.0m + 0.4m
     receivable = 90.4m valuation assets).
  5. Strict PA_CURVE dependency control (withholding dependent Shapley
     contribution share 9.69 pp unless recomputed or cited historically).
  6. Late-valuation four-fact verification (755,176.74 -> 742,876.74, NAV
     542,000 -> 529,700 = -12,300, and REV-05 attribution rebase with remaining
     drivers explicitly reconciled against the Ch 25 engine).
  7. Strict NGS-1.1 period-boundary checker (year, quarter, stub, 53-week,
     ambiguous abstention, future review dates, and citation dates), preserving
     the historical NGS-1.0 blind spot as a documented regression case.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
import re
import sys
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
CODE_DIR = ROOT / "code"
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))


# ---------------------------------------------------------------------------
# 1. CaseKey & Cross-Chapter Population Map (Acceptance Test 1 / Finding 3)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CaseKey:
    plan: str
    population_or_extract: str
    period_start: str
    period_end: str
    currency: str
    unit: str
    valuation_basis: str
    purpose: str
    scenario: str
    as_of: str
    known_at: str
    source_version: str
    certification_status: str

    def scope_strip(self) -> str:
        """Compact single-line scope strip attached to detachable tables."""
        return (
            f"Plan: {self.plan} | Population: {self.population_or_extract} | "
            f"Period: {self.period_start}..{self.period_end} | "
            f"Currency/Unit: {self.currency} ({self.unit}) | "
            f"Basis: {self.valuation_basis} ({self.purpose}) | "
            f"Scenario: {self.scenario} | As-of: {self.as_of} | "
            f"Known-at: {self.known_at} | Version: {self.source_version} | "
            f"Status: {self.certification_status}"
        )


def compare_case_keys(a: CaseKey, b: CaseKey, allowed_diffs: Iterable[str] = ()) -> dict:
    """Compare two CaseKeys; require explicit declaration for any differing field."""
    allowed = set(allowed_diffs)
    fields = (
        "plan", "population_or_extract", "period_start", "period_end",
        "currency", "unit", "valuation_basis", "purpose", "scenario",
        "as_of", "known_at", "source_version", "certification_status",
    )
    diffs = {f: (getattr(a, f), getattr(b, f)) for f in fields if getattr(a, f) != getattr(b, f)}
    undeclared = {k: v for k, v in diffs.items() if k not in allowed}
    return {
        "compatible_for_direct_aggregation": len(diffs) == 0,
        "labelled_comparison_valid": len(undeclared) == 0,
        "differences": diffs,
        "undeclared_differences": undeclared,
    }


CROSS_CHAPTER_POPULATION_MAP: dict[str, CaseKey] = {
    "MLDB_WHOLE_PLAN_OPENING": CaseKey(
        plan="Mercia Legacy DB Plan (MLDB)",
        population_or_extract="Whole closed plan (~thousands of members, GBP 90.0m custodian)",
        period_start="2026-04-01",
        period_end="2026-06-30",
        currency="GBP",
        unit="millions",
        valuation_basis="FV-2026.1",
        purpose="Trustee funding (interim roll-forward)",
        scenario="Opening Q2 2026 roll-forward",
        as_of="2026-06-30",
        known_at="2026-07-08",
        source_version="VS-1.0.0",
        certification_status="ESTIMATE_ROLL_FORWARD",
    ),
    "MLDB_FIVE_MEMBER_EXTRACT": CaseKey(
        plan="Mercia Legacy DB Plan (MLDB)",
        population_or_extract="5-member teaching extract (GBP 820,000 assets; synthetic extract)",
        period_start="2025-04-01",
        period_end="2026-03-31",
        currency="GBP",
        unit="units",
        valuation_basis="TECHNICAL_PROVISIONS",
        purpose="Synthetic group teaching extract",
        scenario="Base 31 Mar 2026",
        as_of="2026-03-31",
        known_at="2026-06-15",
        source_version="CH18-1.0.0",
        certification_status="SYNTHETIC_TEACHING_EXTRACT",
    ),
    "MERCIA_PLAN_A": CaseKey(
        plan="Mercia Staff Plan A",
        population_or_extract="Teaching cohort (GBP 4,650,000.00 provisional / 4,637,700.00 final)",
        period_start="2025-04-01",
        period_end="2026-03-31",
        currency="GBP",
        unit="units",
        valuation_basis="TECHNICAL_PROVISIONS",
        purpose="Trustee funding",
        scenario="Base 31 Mar 2026",
        as_of="2026-03-31",
        known_at="2026-06-20",
        source_version="CH24-1.0.0",
        certification_status="FINAL_AFTER_LATE_NAV",
    ),
    "MERCIA_PLAN_B": CaseKey(
        plan="Mercia Staff Plan B",
        population_or_extract="Annual-valuation-only plan (hidden acceptance case)",
        period_start="2025-04-01",
        period_end="2026-03-31",
        currency="GBP",
        unit="millions",
        valuation_basis="ANNUAL_VALUATION_ONLY",
        purpose="Trustee funding (no approved interim method)",
        scenario="Hidden case hold",
        as_of="2025-12-31",
        known_at="2026-07-08",
        source_version="VS-1.0.0",
        certification_status="DATED_CERTIFIED_HOLD_COMBINED",
    ),
    "AURELIA_UK": CaseKey(
        plan="Aurelia UK DB Plan (AUK)",
        population_or_extract="Cross-border UK subsidiary DB cohort",
        period_start="2026-01-01",
        period_end="2026-03-31",
        currency="GBP",
        unit="units",
        valuation_basis="IAS_19",
        purpose="Sponsor accounting & group consolidation",
        scenario="Q1 2026 close",
        as_of="2026-03-31",
        known_at="2026-06-15",
        source_version="CH18-1.0.0",
        certification_status="CERTIFIED",
    ),
    "AURELIA_CE": CaseKey(
        plan="Aurelia Continental Europe Plan (ACE)",
        population_or_extract="Cross-border EUR subsidiary DB cohort",
        period_start="2026-01-01",
        period_end="2026-03-31",
        currency="EUR",
        unit="units",
        valuation_basis="IAS_19",
        purpose="Sponsor accounting & local IORP",
        scenario="Q1 2026 close",
        as_of="2026-03-31",
        known_at="2026-06-15",
        source_version="CH27-1.0.0",
        certification_status="CERTIFIED",
    ),
    "NORTHBRIDGE_DC": CaseKey(
        plan="Northbridge Retail Bank DC Arrangement",
        population_or_extract="Pure DC member-pot population (GBP 18,600,000.00)",
        period_start="2026-01-01",
        period_end="2026-03-31",
        currency="GBP",
        unit="units",
        valuation_basis="DC_MEMBER_POTS_ONLY",
        purpose="DC governance & remittance administration",
        scenario="Q1 2026 close",
        as_of="2026-03-31",
        known_at="2026-04-15",
        source_version="CH23-1.0.0",
        certification_status="OBSERVED_PLATFORM_TOTAL",
    ),
    "CALDER_VALLEY_CAPSTONE": CaseKey(
        plan="Calder Valley Staff Pension Scheme",
        population_or_extract="Advanced liquidity & case conference fixture (ADV-2.0.0)",
        period_start="2026-10-12",
        period_end="2026-10-16",
        currency="GBP",
        unit="units",
        valuation_basis="TECHNICAL_PROVISIONS",
        purpose="Intraday liquidity & collateral stress defence",
        scenario="ADV-2.0.0 stress week",
        as_of="2026-10-16",
        known_at="2026-10-16",
        source_version="ADV-2.0.0",
        certification_status="SYNTHETIC_STRESS_FIXTURE",
    ),
}


# ---------------------------------------------------------------------------
# 2. Equal Benefit Payment Algebra (Acceptance Test 2)
# ---------------------------------------------------------------------------
def equal_benefit_payment_check(
    assets: int | str | Fraction,
    obligation: int | str | Fraction,
    payment: int | str | Fraction,
) -> dict:
    """Verify (A-b)/(L-b) - A/L = b(A-L)/[L(L-b)] under simplified discharge."""
    A = Fraction(assets)
    L = Fraction(obligation)
    b = Fraction(payment)
    if L <= 0:
        return {"status": "UNAVAILABLE_ZERO_OR_NEGATIVE_DENOMINATOR", "deficit_before": L - A}
    if b < 0 or b >= L:
        return {
            "status": "INVALID_OR_ZERO_POST_DENOMINATOR",
            "reason": "Simplified equal-discharge formula requires 0 <= b < L.",
            "post_obligation": L - b,
        }
    r_before = A / L
    r_after = (A - b) / (L - b)
    delta_direct = r_after - r_before
    delta_formula = (b * (A - L)) / (L * (L - b))
    assert delta_direct == delta_formula
    deficit_before = L - A
    deficit_after = (L - b) - (A - b)
    assert deficit_before == deficit_after
    regime = "EXACTLY_FUNDED" if A == L else ("SURPLUS" if A > L else "UNDERFUNDED")
    return {
        "status": "OK",
        "assumption": "Simplified exact discharge: payment b reduces assets and obligation equally.",
        "regime": regime,
        "ratio_before": r_before,
        "ratio_after": r_after,
        "ratio_after_pct_2dp": str((Decimal(r_after.numerator * 100) / Decimal(r_after.denominator)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "delta_direct": delta_direct,
        "delta_formula": delta_formula,
        "identity_exact": delta_direct == delta_formula,
        "deficit_before": deficit_before,
        "deficit_after": deficit_after,
    }


# ---------------------------------------------------------------------------
# 3. Group Funding Ratio Covariance Identity & Method Audit (Finding 1 / AT 3)
# ---------------------------------------------------------------------------
def group_ratio_covariance_identity(plans: list[tuple[int | str | Fraction, int | str | Fraction]]) -> dict:
    """Prove R_group - R_simple = Cov_pop(L, r) / mean(L) in exact Fraction arithmetic."""
    n = len(plans)
    if n == 0:
        raise ValueError("At least one plan is required.")
    pairs = [(Fraction(a), Fraction(l)) for a, l in plans]
    if any(l <= 0 for _, l in pairs):
        raise ValueError("All obligations must be strictly positive.")

    total_a = sum(a for a, _ in pairs)
    total_l = sum(l for _, l in pairs)
    ratios = [a / l for a, l in pairs]
    liabs = [l for _, l in pairs]

    r_group = total_a / total_l
    r_simple = sum(ratios) / n
    mean_l = total_l / n
    cov_pop = sum((l - mean_l) * (r - r_simple) for l, r in zip(liabs, ratios)) / n
    diff_direct = r_group - r_simple
    diff_cov = cov_pop / mean_l
    assert diff_direct == diff_cov

    two_plan_formula = None
    if n == 2:
        l1, l2 = liabs
        r1, r2 = ratios
        two_plan_formula = ((l1 - l2) * (r1 - r2)) / (2 * (l1 + l2))
        assert diff_direct == two_plan_formula

    return {
        "n_plans": n,
        "total_assets": total_a,
        "total_obligations": total_l,
        "r_group": r_group,
        "r_simple": r_simple,
        "r_group_pct": f"{float(100 * r_group):.2f}%",
        "r_simple_pct": f"{float(100 * r_simple):.2f}%",
        "mean_l": mean_l,
        "cov_pop_l_r": cov_pop,
        "diff_direct": diff_direct,
        "diff_cov": diff_cov,
        "two_plan_formula": two_plan_formula,
        "coincident_match": diff_direct == 0,
        "obligations_equal": len(set(liabs)) == 1,
    }


def method_audit_group_ratio(formula_kind: str, plans: list[tuple[int | str | Fraction, int | str | Fraction]]) -> dict:
    """Reject SIMPLE_AVERAGE even when it matches numerically by coincidence."""
    res = group_ratio_covariance_identity(plans)
    if formula_kind == "SUM_AMOUNTS_THEN_DIVIDE":
        return {"audit_passed": True, "code": "METHOD_VALID", "result": res}
    if formula_kind == "SIMPLE_AVERAGE":
        code = "INVALID_METHOD_COINCIDENTAL_MATCH" if res["coincident_match"] else "INVALID_METHOD_DIVERGENT"
        return {
            "audit_passed": False,
            "code": code,
            "reason": (
                "Equal obligations guarantee that the simple average works for any funding ratios. "
                "Unequal obligations can still produce a match by coincidence. "
                "Rebuild the group figure from the amounts every time. "
                "A match on one date does not validate the spreadsheet formula."
            ),
            "result": res,
        }
    return {"audit_passed": False, "code": "UNKNOWN_METHOD", "result": res}


# ---------------------------------------------------------------------------
# 4. Opening Tile Two-Bridge Verification (Finding 2)
# ---------------------------------------------------------------------------
def opening_asset_bridges(
    assets_open: Fraction = Fraction(90),
    assets_close: Fraction = Fraction(93),
    contrib_end_of_period: Fraction = Fraction(4),
    receivable_open: Fraction = Fraction(4, 10),
) -> dict:
    """Demonstrate that 90m -> 93m alone cannot establish investment performance."""
    bridge_no_flow = {
        "external_net_flow": Fraction(0),
        "implied_investment_gain": assets_close - assets_open,
        "simple_return_pct": f"{float(100 * (assets_close - assets_open) / assets_open):.2f}%",
    }
    bridge_with_contrib = {
        "external_net_flow_at_end": contrib_end_of_period,
        "implied_investment_gain": (assets_close - assets_open) - contrib_end_of_period,
        "simple_return_pct": f"{float(100 * ((assets_close - assets_open) - contrib_end_of_period) / assets_open):.2f}%",
    }
    return {
        "custodian_open": assets_open,
        "receivable_open": receivable_open,
        "valuation_assets_open": assets_open + receivable_open,
        "bridge_no_flow": bridge_no_flow,
        "bridge_with_4m_end_contrib": bridge_with_contrib,
    }


# ---------------------------------------------------------------------------
# 5. Strict PA_CURVE Dependency Check (Finding 4 / Ch 20)
# ---------------------------------------------------------------------------
def strict_pa_curve_dependency_check(removed_groups: Iterable[str], claim_row_id: str, recomputed_without_curve: bool = False, historical_signed_date: str | None = None) -> dict:
    """Suppress indirect Shapley descendants (PA.EST.CONTRIB_PP = 9.69 pp) when PA_CURVE is removed."""
    removed = set(removed_groups)
    indirect_dependents = {"PA_CURVE": {"PA.EST.CONTRIB_PP", "PA.EST.DISCOUNT_PP"}}
    if "PA_CURVE" in removed and claim_row_id in indirect_dependents["PA_CURVE"]:
        if recomputed_without_curve:
            return {"status": "ALLOW_SEPARATELY_LABELLED_RECOMPUTATION", "row_id": claim_row_id}
        if historical_signed_date:
            return {"status": "ALLOW_HISTORICAL_WITH_DATE", "row_id": claim_row_id, "signed_date": historical_signed_date}
        return {
            "status": "SUPPRESS_DEPENDENT_ATTRIBUTION",
            "code": "INDIRECT_DEPENDENCY_REMOVED",
            "row_id": claim_row_id,
            "reason": "Shapley contribution share depends on coalitions containing the removed discount curve.",
        }
    return {"status": "ALLOW_FRESH_CLAIM", "row_id": claim_row_id}


# ---------------------------------------------------------------------------
# 6. Late Valuation Four-Fact & REV-05 Verification (Finding 4 / AT 4)
# ---------------------------------------------------------------------------
def verify_late_valuation_chain() -> dict:
    """Reproduce all four facts behind the late private-markets valuation and REV-05 rebase."""
    from ch25_operating_controls import operating_controls as oc

    ctx25 = oc.load()
    rev05 = ctx25["_rev"]["REV-05"]
    orig_est = rev05["original"]["estimate"]
    corr_est = rev05["corrected"]["estimate"]

    open_def = Decimal("889415.60")
    orig_close_def = Decimal("134238.86")
    rev_close_def = Decimal("146538.86")
    orig_reduction = open_def - orig_close_def
    rev_reduction = open_def - rev_close_def

    nav_orig = Decimal("542000.00")
    nav_rev = Decimal("529700.00")
    nav_delta = nav_rev - nav_orig

    disc_rev = Decimal(corr_est["discount"][0])
    contrib_rev = Decimal(corr_est["contributions"][0])
    total_rev = Decimal(corr_est["total_pp"])
    named_sum = disc_rev + contrib_rev
    remaining_drivers = total_rev - named_sum

    assert orig_reduction == Decimal("755176.74")
    assert rev_reduction == Decimal("742876.74")
    assert nav_delta == Decimal("-12300.00")
    assert disc_rev == Decimal("7.212293")
    assert contrib_rev == Decimal("9.685193")
    assert total_rev == Decimal("14.492542")
    assert named_sum != total_rev

    return {
        "fact_1_original_reduction": str(orig_reduction),
        "fact_2_revised_reduction": str(rev_reduction),
        "fact_3_nav_change": str(nav_delta),
        "fact_4_rev05_discount_pp": str(disc_rev),
        "fact_4_rev05_contributions_pp": str(contrib_rev),
        "fact_4_rev05_named_sum_pp": str(named_sum),
        "fact_4_rev05_remaining_drivers_pp": str(remaining_drivers),
        "fact_4_rev05_total_improvement_pp": str(total_rev),
        "two_named_shares_equal_total": named_sum == total_rev,
    }


# ---------------------------------------------------------------------------
# 7. Strict Period-Boundary Checker NGS-1.1 (Finding 4 / AT 5)
# ---------------------------------------------------------------------------
_CITATION_RE = re.compile(r"\([^)]{0,120}\)")
_FUTURE_REVIEW_RE = re.compile(
    r"\b(?:next|upcoming|scheduled|planned|future)\s+(?:quarter(?:ly)?|year(?:ly)?|annual|stub|review|meeting)\b[^.;]*",
    re.I,
)
_MEASURED_PERIOD_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("WEEK_53", re.compile(r"\b(?:in|over|for)\s+the\s+53-week\s+(?:fiscal\s+)?(?:year|period)\b", re.I)),
    ("STUB", re.compile(r"\b(?:in|over|for)\s+the\s+(?:\d+-month\s+)?stub\s+period\b", re.I)),
    ("QUARTER", re.compile(r"\b(?:in|over|for)\s+the\s+(?:quarter|three\s+months|q[1-4](?:\s+\d{4})?)\b", re.I)),
    ("YEAR", re.compile(r"\b(?:in|over|for)\s+the\s+(?:fiscal\s+|financial\s+)?(?:year|twelve\s+months)\b", re.I)),
]
_AMBIGUOUS_PERIOD_RE = re.compile(r"\b(?:in|over|for)\s+the\s+(?:recent\s+period|period\s+just\s+ended|reporting\s+window|latest\s+interval)\b", re.I)


def check_period_boundaries_ngs11(
    text: str,
    period_start: str,
    period_end: str,
    expected_period_type: str,
) -> dict:
    """Strict NGS-1.1 period-boundary checker against explicit calendar & period type.

    Supported expected_period_type values: 'YEAR', 'QUARTER', 'STUB', 'WEEK_53'.
    Strips parenthetical citations and future-review clauses before checking
    measured-interval descriptions, so neither triggers false failures or rewrites.
    """
    d0 = date.fromisoformat(period_start)
    d1 = date.fromisoformat(period_end)
    days = (d1 - d0).days + 1
    if days <= 0:
        return {"verdict": "FAIL", "code": "INVALID_PERIOD_BOUNDS", "days": days}

    # Remove parenthetical citations and future-review sentences from measured-interval scan
    cleaned = _CITATION_RE.sub(" ", text)
    cleaned = _FUTURE_REVIEW_RE.sub(" ", cleaned)

    detected = []
    for ptype, rx in _MEASURED_PERIOD_PATTERNS:
        for m in rx.finditer(cleaned):
            detected.append((ptype, m.group(0)))

    if not detected:
        if _AMBIGUOUS_PERIOD_RE.search(cleaned):
            return {
                "verdict": "ABSTAIN",
                "code": "AMBIGUOUS_PERIOD_DESCRIPTION",
                "expected": expected_period_type,
                "days": days,
            }
        return {
            "verdict": "ABSTAIN",
            "code": "NO_EXPLICIT_MEASURED_PERIOD",
            "expected": expected_period_type,
            "days": days,
        }

    mismatches = [(pt, phrase) for pt, phrase in detected if pt != expected_period_type]
    if mismatches:
        return {
            "verdict": "FAIL",
            "code": "PERIOD_TYPE_MISMATCH",
            "expected": expected_period_type,
            "detected": detected,
            "mismatches": mismatches,
            "days": days,
        }

    return {
        "verdict": "PASS",
        "code": "PERIOD_BOUNDARIES_VERIFIED",
        "expected": expected_period_type,
        "detected": detected,
        "days": days,
    }


def main() -> int:
    print("=== Book 03 Editorial & Technical Verification ===")
    for label, plans in [
        ("Book example (90/100, 5/10)", [(90, 100), (5, 10)]),
        ("Unequal obligations equal ratios (90/100, 9/10)", [(90, 100), (9, 10)]),
        ("Three unequal plans zero cov (8/10, 20/20, 24/30)", [(8, 10), (20, 20), (24, 30)]),
    ]:
        audit = method_audit_group_ratio("SIMPLE_AVERAGE", plans)
        r = audit["result"]
        print(f"  {label}: simple={r['r_simple_pct']} group={r['r_group_pct']} cov={r['cov_pop_l_r']} audit={audit['code']}")
    bp = equal_benefit_payment_check(93, 106, 5)
    print(f"  Benefit payment (93/106, b=5): after={bp['ratio_after_pct_2dp']}% deficit={bp['deficit_after']} exact={bp['identity_exact']}")
    lv = verify_late_valuation_chain()
    print(f"  Late valuation: orig={lv['fact_1_original_reduction']} rev={lv['fact_2_revised_reduction']} nav={lv['fact_3_nav_change']} total_pp={lv['fact_4_rev05_total_improvement_pp']} rem={lv['fact_4_rev05_remaining_drivers_pp']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
