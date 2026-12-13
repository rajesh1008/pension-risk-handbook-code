#!/usr/bin/env python3
"""Chapter 4 funding card (fixture CH4-1.0.0).

Turns one plan's assets (A) and obligations (O), with their provenance, into the three
figures a funding card shows and the display state that governs whether they may be shown:

    signed net funding position   P = A - O            (negative = deficit, positive = surplus)
    deficit                       D = max(0, O - A)
    surplus                       S = max(0, A - O)
    funded ratio                  R = A / O            (shown as a percentage, 2 dp = 1 basis point)

Sign convention. This book shows the *signed position* as assets less obligations, so a deficit
is a negative number. IAS 19 para 8 defines "deficit or surplus" the other way round (present value
of the obligation less fair value of plan assets). Cards therefore always label the sign.

Display contract. A board pack never shows 0%, 100% or NaN in place of a ratio that cannot be
computed. Every refusal is a named state from DISPLAY_STATES with a reason and the next action.

Standard library only. Arithmetic is exact (fractions.Fraction) until the display step; display
rounding is explicit (HALF_UP or HALF_EVEN) and the unrounded ratio is retained for trigger tests.

Planted teaching bugs (kept on purpose, never used by the card): naive_average_ratio,
coerce_zero_denominator_to_100, deficit_as_absolute_gap.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path

FIXTURE = Path(__file__).with_name("fixture_ch04.json")
FIXTURE_VERSION = "CH4-1.0.0"

DISPLAY_STATES = {
    "OK": "All figures may be shown with their provenance line.",
    "INAPPLICABLE_DC_PLAN": "Defined contribution arrangement: there is no sponsor promise, so no funded ratio or deficit. Show the contribution administration card instead.",
    "HELD_MISSING_OBLIGATION": "No usable obligation for the position date. Show the dated obligation separately; do not compute a ratio.",
    "UNAVAILABLE_ZERO_DENOMINATOR": "Obligation is exactly zero (for example after buy-out and wind-up). The ratio is undefined; the signed position may be shown.",
    "INVALID_NEGATIVE_DENOMINATOR": "Obligation is negative: a sign or extraction error. Hold every figure and return the record to its owner.",
    "HELD_MISSING_ASSETS": "No asset figure for the position date. Hold the ratio and the position; never treat missing as zero.",
    "HELD_BASIS_MISMATCH": "Assets and obligations carry different basis identifiers. Hold every figure until both sides are on one basis.",
    "REVIEW_NEGATIVE_ASSETS": "Net assets are negative (for example an uncollateralised derivative liability). Show the signed position with a review flag; withhold the ratio.",
}
STATE_ORDER = ["INAPPLICABLE_DC_PLAN", "HELD_MISSING_OBLIGATION", "INVALID_NEGATIVE_DENOMINATOR",
               "UNAVAILABLE_ZERO_DENOMINATOR", "HELD_MISSING_ASSETS", "HELD_BASIS_MISMATCH",
               "REVIEW_NEGATIVE_ASSETS", "OK"]
ROUNDING = {"HALF_UP": ROUND_HALF_UP, "HALF_EVEN": ROUND_HALF_EVEN}
RATIO_SHOWN = {"OK"}
POSITION_SHOWN = {"OK", "UNAVAILABLE_ZERO_DENOMINATOR", "REVIEW_NEGATIVE_ASSETS"}


def to_fraction(x) -> Fraction | None:
    """Exact conversion; strings and Decimals are parsed without binary floating point."""
    if x is None:
        return None
    if isinstance(x, float):
        raise TypeError("pass amounts as strings, ints, Decimals or Fractions, not floats")
    return Fraction(Decimal(x)) if isinstance(x, (str, Decimal)) else Fraction(x)


def round_fraction(value: Fraction, places: int, mode: str = "HALF_UP") -> Decimal:
    """Round an exact fraction to a fixed number of decimal places with a named rule.

    Pure integer arithmetic on the magnitude, so 87.745 is a true tie and 87.7449999... is not.
    HALF_UP rounds ties away from zero; HALF_EVEN (banker's rounding) rounds ties to the even digit.
    """
    if mode not in ROUNDING:
        raise ValueError(f"unknown rounding mode {mode!r}")
    sign = -1 if value < 0 else 1
    scaled = abs(value) * (10 ** places)
    floor = scaled.numerator // scaled.denominator
    rem = scaled - floor
    if rem > Fraction(1, 2) or (rem == Fraction(1, 2) and (mode == "HALF_UP" or floor % 2 == 1)):
        floor += 1
    return (Decimal(sign * floor).scaleb(-places)).quantize(Decimal(1).scaleb(-places))


def fmt_pct(ratio: Fraction, mode: str = "HALF_UP") -> str:
    return f"{round_fraction(ratio * 100, 2, mode)}%"


def fmt_amount(x: Fraction, unit: str = "m", signed: bool = True, mode: str = "HALF_UP") -> str:
    d = round_fraction(x, 2, mode)
    if signed:
        return ("+" if d >= 0 else "") + f"{d}{unit}"
    return f"{d}{unit}"


@dataclass(frozen=True)
class FundingInputs:
    plan_id: str
    plan_type: str                 # "DB", "DC" or "HYBRID"
    position_date: str
    valuation_date: str | None
    asset_basis: str | None
    obligation_basis: str | None
    estimate_flag: str             # "CERTIFIED", "ROLLED_ESTIMATE" or "NONE"
    currency: str
    unit: str
    assets: Fraction | None
    obligations: Fraction | None
    method_id: str | None = None
    case_id: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "FundingInputs":
        return cls(plan_id=d["plan_id"], plan_type=d.get("plan_type", "DB"), position_date=d["position_date"],
                   valuation_date=d.get("valuation_date"), asset_basis=d.get("asset_basis"),
                   obligation_basis=d.get("obligation_basis"), estimate_flag=d.get("estimate_flag", "NONE"),
                   currency=d.get("currency", "GBP"), unit=d.get("unit", "m"),
                   assets=to_fraction(d.get("assets")), obligations=to_fraction(d.get("obligations")),
                   method_id=d.get("method_id"), case_id=d.get("case_id", ""))


@dataclass(frozen=True)
class FundingCard:
    inputs: FundingInputs
    state: str
    reason: str
    position: Fraction | None = None      # A - O, signed
    deficit: Fraction | None = None       # max(0, O - A)
    surplus: Fraction | None = None       # max(0, A - O)
    ratio: Fraction | None = None         # A / O, exact, unrounded
    warnings: tuple = field(default_factory=tuple)

    def ratio_display(self, mode: str = "HALF_UP") -> str:
        return fmt_pct(self.ratio, mode) if self.ratio is not None else "n/a"

    def ratio_bp(self, mode: str = "HALF_UP") -> int | None:
        """Ratio in whole basis points of 100% (8774 means 87.74%)."""
        return int(round_fraction(self.ratio * 10000, 0, mode)) if self.ratio is not None else None

    def position_display(self, mode: str = "HALF_UP") -> str:
        return fmt_amount(self.position, self.inputs.unit, True, mode) if self.position is not None else "n/a"

    def deficit_display(self, mode: str = "HALF_UP") -> str:
        return fmt_amount(self.deficit, self.inputs.unit, False, mode) if self.deficit is not None else "n/a"

    def provenance(self) -> str:
        i = self.inputs
        flag = {"CERTIFIED": "certified valuation", "ROLLED_ESTIMATE": f"rolled estimate ({i.method_id})",
                "NONE": "no valuation status"}.get(i.estimate_flag, i.estimate_flag)
        return (f"{i.plan_id} | position {i.position_date} | valuation {i.valuation_date} | basis "
                f"{i.obligation_basis} | {flag} | {i.currency} {i.unit}")

    def render(self, mode: str = "HALF_UP") -> str:
        lines = [f"[{self.state}] {self.inputs.plan_id}",
                 f"  funded ratio        {self.ratio_display(mode)}",
                 f"  net position (A-O)  {self.position_display(mode)}",
                 f"  deficit             {self.deficit_display(mode)}",
                 f"  provenance          {self.provenance()}"]
        if self.state != "OK":
            lines.append(f"  reason              {self.reason}")
        for w in self.warnings:
            lines.append(f"  warning             {w}")
        return "\n".join(lines)


def classify(i: FundingInputs) -> str:
    """Return the first applicable display state in STATE_ORDER."""
    if i.plan_type == "DC":
        return "INAPPLICABLE_DC_PLAN"
    if i.obligations is None:
        return "HELD_MISSING_OBLIGATION"
    if i.obligations < 0:
        return "INVALID_NEGATIVE_DENOMINATOR"
    if i.obligations == 0:
        return "UNAVAILABLE_ZERO_DENOMINATOR" if i.assets is not None and i.assets >= 0 else "HELD_MISSING_ASSETS" if i.assets is None else "REVIEW_NEGATIVE_ASSETS"
    if i.assets is None:
        return "HELD_MISSING_ASSETS"
    if i.asset_basis != i.obligation_basis or not i.obligation_basis:
        return "HELD_BASIS_MISMATCH"
    if i.assets < 0:
        return "REVIEW_NEGATIVE_ASSETS"
    return "OK"


def funding_card(i: FundingInputs) -> FundingCard:
    state = classify(i)
    reason = DISPLAY_STATES[state]
    warnings = []
    if i.estimate_flag == "ROLLED_ESTIMATE":
        warnings.append("ESTIMATE: rolled forward from the valuation date under an approved method; not a certified valuation")
    if state in POSITION_SHOWN:
        pos = i.assets - i.obligations
        deficit, surplus = max(Fraction(0), -pos), max(Fraction(0), pos)
    else:
        pos = deficit = surplus = None
    ratio = (i.assets / i.obligations) if state in RATIO_SHOWN else None
    if state == "REVIEW_NEGATIVE_ASSETS":
        warnings.append("NEGATIVE_NET_ASSETS: deficit exceeds the obligation; check derivative collateral and sign conventions")
    return FundingCard(i, state, reason, pos, deficit, surplus, ratio, tuple(warnings))


def card_from_dict(d: dict) -> FundingCard:
    return funding_card(FundingInputs.from_dict(d))


# --------------------------------------------------------------------- changes and sensitivities
def ratio_change_denominator_only(a, o0, o1) -> dict:
    """Exact and first-order changes in A/O when only O moves from o0 to o1."""
    a, o0, o1 = map(to_fraction, (a, o0, o1))
    exact = a / o1 - a / o0
    linear = -a / (o0 * o0) * (o1 - o0)          # d(A/O)/dO = -A/O^2
    return {"before": a / o0, "after": a / o1, "exact_change": exact, "linear_estimate": linear,
            "relative_change": (a / o1) / (a / o0) - 1, "linear_error": linear - exact}


def ratio_bridge(a0, o0, a1, o1) -> dict:
    """Split a ratio change into an assets-only step, an obligations-only step and the remainder.

    The two one-at-a-time effects do not add up to the total: the remainder is the interaction.
    """
    a0, o0, a1, o1 = map(to_fraction, (a0, o0, a1, o1))
    total = a1 / o1 - a0 / o0
    assets_only = a1 / o0 - a0 / o0
    obligations_only = a0 / o1 - a0 / o0
    return {"total": total, "assets_only": assets_only, "obligations_only": obligations_only,
            "interaction": total - assets_only - obligations_only,
            "position_total": (a1 - o1) - (a0 - o0), "position_assets": a1 - a0, "position_obligations": -(o1 - o0)}


def pay_benefit(a, o, b) -> dict:
    """Thought Experiment 2: pay benefit b from assets and discharge b of obligation."""
    a, o, b = map(to_fraction, (a, o, b))
    if not (0 < b < o) or b > a:
        raise ValueError("domain: 0 < B < O and B <= A")
    before, after = a / o, (a - b) / (o - b)
    formula = b * (a - o) / (o * (o - b))
    return {"position_before": a - o, "position_after": (a - b) - (o - b), "ratio_before": before,
            "ratio_after": after, "ratio_change": after - before, "formula_change": formula,
            "direction": "falls" if a < o else "rises" if a > o else "unchanged"}


# --------------------------------------------------------------------- aggregation
@dataclass(frozen=True)
class Aggregate:
    state: str
    plans: tuple
    total_assets: Fraction | None = None
    total_obligations: Fraction | None = None
    ratio: Fraction | None = None
    gross_deficit: Fraction | None = None
    gross_surplus: Fraction | None = None
    net_position: Fraction | None = None
    warnings: tuple = ()


def aggregate(cards: list[FundingCard]) -> Aggregate:
    """Sum amounts first, then divide. Refuse unlike currencies or bases; always report gross figures."""
    ids = tuple(c.inputs.plan_id for c in cards)
    if any(c.state != "OK" for c in cards):
        return Aggregate("HELD_COMPONENT_NOT_OK", ids)
    if len({c.inputs.currency for c in cards}) > 1:
        return Aggregate("HELD_MIXED_CURRENCY", ids)
    if len({c.inputs.obligation_basis for c in cards}) > 1:
        return Aggregate("HELD_UNLIKE_BASES", ids)
    ta = sum((c.inputs.assets for c in cards), Fraction(0))
    to = sum((c.inputs.obligations for c in cards), Fraction(0))
    gd = sum((c.deficit for c in cards), Fraction(0))
    gs = sum((c.surplus for c in cards), Fraction(0))
    warnings = []
    if gd > 0 and gs > 0:
        warnings.append("RING_FENCED_SURPLUS_NOT_OFFSET")
    if any(c.inputs.estimate_flag == "ROLLED_ESTIMATE" for c in cards):
        warnings.append("CONTAINS_ESTIMATES")
    return Aggregate("OK", ids, ta, to, ta / to, gd, gs, ta - to, tuple(warnings))


def obligation_weighted_average(cards: list[FundingCard]) -> Fraction:
    """Identity check: the aggregate ratio equals the obligation-weighted mean of plan ratios."""
    to = sum((c.inputs.obligations for c in cards), Fraction(0))
    return sum((c.inputs.obligations / to * c.ratio for c in cards), Fraction(0))


def convert(amount, rate, direction: str) -> Fraction:
    """FX with a named direction. rate is quote units per base unit (EUR per GBP)."""
    amount, rate = to_fraction(amount), to_fraction(rate)
    if direction == "base_to_quote":
        return amount * rate
    if direction == "quote_to_base":
        return amount / rate
    raise ValueError("direction must be base_to_quote or quote_to_base")


# --------------------------------------------------------------------- triggers
def trigger_check(card: FundingCard, threshold, mode: str = "HALF_UP") -> dict:
    """Compare the exact ratio, never the rounded display, with a trigger level."""
    if card.ratio is None:
        return {"state": card.state, "met": None, "display_says_met": None, "rounding_masks_breach": False}
    t = to_fraction(threshold)
    met = card.ratio >= t
    shown = to_fraction(round_fraction(card.ratio * 100, 2, mode)) / 100
    return {"state": "OK", "met": met, "display_says_met": shown >= t,
            "rounding_masks_breach": (not met) and shown >= t, "gap_bp": (card.ratio - t) * 10000}


# --------------------------------------------------------------------- planted teaching bugs
def naive_average_ratio(cards: list[FundingCard]) -> Fraction:
    """PLANTED BUG: unweighted mean of plan ratios. Ignores plan size; never use for a group figure."""
    return sum((c.inputs.assets / c.inputs.obligations for c in cards), Fraction(0)) / len(cards)


def coerce_zero_denominator_to_100(a, o) -> Fraction:
    """PLANTED BUG: the spreadsheet habit IFERROR(A/O, 1). Shows 100% for a wound-up plan and for a
    missing obligation, and 0% would be its twin. Never use."""
    a, o = to_fraction(a), to_fraction(o)
    if o is None or o == 0:
        return Fraction(1)
    return a / o


def deficit_as_absolute_gap(a, o) -> Fraction:
    """PLANTED BUG: abs(A - O) labelled 'deficit'. Reports a surplus as a deficit."""
    return abs(to_fraction(a) - to_fraction(o))


# --------------------------------------------------------------------- fixture and CLI
def load_fixture() -> dict:
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if fx.get("fixture_version") != FIXTURE_VERSION:
        raise ValueError(f"fixture version {fx.get('fixture_version')!r} != {FIXTURE_VERSION}")
    return fx


def acceptance_challenge() -> dict:
    fx = load_fixture()
    cards = {c["case_id"]: card_from_dict(c) for c in fx["cards"]}
    opening, june, denom = cards["MLDB-OPEN"], cards["MLDB-JUN"], cards["MLDB-DENOM-ONLY"]
    return {"opening_ratio": opening.ratio_display(), "opening_deficit": opening.deficit_display(),
            "june_ratio": june.ratio_display(), "june_deficit": june.deficit_display(),
            "june_position": june.position_display(), "june_state": june.state,
            "denominator_only_ratio": denom.ratio_display(), "denominator_only_deficit": denom.deficit_display(),
            "passed": june.ratio_display() == "87.74%" and june.deficit_display() == "13.00m"}


def main() -> None:
    fx = load_fixture()
    for c in fx["cards"]:
        print(card_from_dict(c).render())
        print()
    print("Acceptance challenge:", acceptance_challenge())


if __name__ == "__main__":
    main()
