#!/usr/bin/env python3
"""Chapter 20 lab: narrative design -- the governed committee paragraph.

A committee paragraph is a set of claims, and every claim must be tied to its period, plan, basis, uncertainty and
source row. The fixture (CH20-1.0.0, pinned from the live Chapter 12-19 engines) holds the source rows a paragraph
may cite, each carrying one epistemic tag:

  OBSERVED_MARKET        a market movement or price that was observed (the 40 bp rise in nominal gilt yields)
  OBSERVED_CASH          a cash flow that was paid or received (446,000.00 of employer contributions)
  ESTIMATED_CONTRIBUTION a modelled quantity: an attribution share, a proxy value or a hedge ratio, which must carry
                         its method and its uncertainty (the 396,033.21 discount-rate line; 7.22 pp by Shapley)
  ACCOUNTING_BASIS_FACT  a figure that is true on a named measurement basis (IAS 19 surplus; TP deficit)
  SCENARIO_RESULT        a figure that exists only under a hypothetical shock (100 bp, 250 bp)
  ACTION_OWNER           a named owner and deadline for a red item (no number of its own)

The composer writes a paragraph for Plan A, the Mercia Legacy DB Plan, Aurelia Holdings and the Northbridge DC plan.
The linter reads prose: it extracts every significant number, ties it to a source row, and applies the narrative
rules sentence by sentence and across the paragraph. A naive prose-number check (every number matches some ledger
value) is kept for comparison: it accepts paragraphs that conflate an observed rate move with its estimated
contribution. The acceptance challenge ("distinguish an observed rate move from its estimated contribution") runs
26 candidate paragraphs. Planted teaching bugs, never used by the composer: bug_a_estimate_as_observed,
bug_b_cherry_pick and bug_c_causal_certainty.

Python 3.13 standard library only. All institutions, plans, figures, owners, deadlines and policies are SYNTHETIC."""
from __future__ import annotations

import hashlib
import json
import math
import re
from decimal import ROUND_HALF_UP, Decimal as D, getcontext
from fractions import Fraction
from itertools import combinations
from pathlib import Path

getcontext().prec = 50
HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture_ch20.json"

CODES = {
    "NUMBER_NOT_IN_LEDGER": "a quoted figure matches no source row",
    "EVIDENCE_REMOVED": "a quoted figure belongs to evidence withheld from this paper",
    "ESTIMATE_PRESENTED_AS_OBSERVED": "an estimated figure is quoted without saying it is an estimate",
    "ESTIMATE_WITHOUT_METHOD": "an estimated figure is quoted without its method",
    "ESTIMATE_WITHOUT_UNCERTAINTY": "an estimated figure is quoted without its range, band or residual",
    "MIXED_EPISTEMIC_SENTENCE": "an observed market move and an estimated contribution are joined as cause and effect",
    "SCENARIO_AS_OBSERVED": "a stress-scenario figure is quoted as if it had happened",
    "MISSING_BASIS": "a basis-dependent figure is quoted without its measurement basis",
    "BASIS_MISLABELLED": "a figure is quoted under the name of another basis",
    "MISSING_PERIOD": "a movement is quoted without its period, or the paragraph has no date",
    "STALE_NOT_DISCLOSED": "the paragraph omits the stale input behind its figures",
    "RED_ITEM_OMITTED": "a red dashboard item is not mentioned",
    "RED_WITHOUT_OWNER": "a red item is mentioned without its named owner and deadline",
    "CHERRY_PICKED_GREEN": "green items are quoted while a red item is omitted",
    "SELECTIVE_BASIS": "a favourable basis figure is quoted without the governing basis figure",
    "CAUSAL_CERTAINTY": "a causal claim is stated with certainty the evidence cannot carry",
    "OPEN_RESIDUAL_IGNORED": "protection is claimed while a residual or stale input remains open",
    "UNTESTED_CAUSAL_CLAIM": "a cause is asserted (a causal connector, or an observed figure with a direct causal verb) instead of stated as a testable hypothesis",
    "CAUSAL_CLAIM_WITHOUT_EVIDENCE": "a cause is given for a movement whose evidence was removed",
    "ROUNDING_HIDES_BOUNDARY": "rounding moves a figure onto the favourable side of a policy boundary",
    "NETTED_ACROSS_PLANS": "plans without a right of offset are netted into one figure",
    "INAPPLICABLE_DC_PLAN": "a defined benefit measure is claimed for a defined contribution plan",
}

RE_NUM = re.compile(
    r"(?<![\w.,])(£)?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d+)"
    r"(\s?%|\s?per cent\b|\s?basis[ -]points?\b|\s?bp\b|\s?percentage[ -]points?\b|\s?pp\b)?")
RE_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z£])")


# ------------------------------------------------------------------ basics
def dec(x) -> D:
    return x if isinstance(x, D) else D(str(x))


def q2(x) -> D:
    return dec(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def money(x) -> str:
    return "£" + format(abs(q2(x)), ",.2f")


def pct(x, dp: int = 2) -> str:
    return format(abs(dec(x)).quantize(D(1).scaleb(-dp), rounding=ROUND_HALF_UP), "f") + "%"


def num(x, dp: int = 2) -> str:
    return format(abs(dec(x)).quantize(D(1).scaleb(-dp), rounding=ROUND_HALF_UP), ",f")


def load(path: Path | None = None) -> dict:
    ctx = json.loads((path or FIXTURE).read_text(encoding="utf-8"))
    ctx["_rows"] = {r["id"]: r for r in ctx["rows"]}
    ctx["_actions"] = {a["id"]: a for a in ctx["actions"]}
    return ctx


def norm(s: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", s.lower()).strip() + " "


def has(text_norm: str, phrase: str) -> bool:
    p = norm(phrase).strip()
    return re.search(r"(?<![a-z0-9])" + re.escape(p), text_norm) is not None


def any_has(text_norm: str, phrases) -> bool:
    return any(has(text_norm, p) for p in phrases or ())


def value(ctx: dict, rid: str) -> D:
    return dec(ctx["_rows"][rid]["value"])


def aux(ctx: dict, rid: str, name: str) -> D:
    return dec(ctx["_rows"][rid]["aux"][name]["value"])


# ------------------------------------------------------------------ extraction and matching
def sentences(text: str) -> list[str]:
    return [s.strip() for s in RE_SENT.split(text.strip()) if s.strip()]


def extract(sentence: str) -> list[dict]:
    out = []
    for m in RE_NUM.finditer(sentence):
        cur, digits, unit = m.group(1), m.group(2), m.group(3)
        if not (cur or unit or "," in digits or "." in digits):
            continue
        plain = digits.replace(",", "")
        dp = len(plain.split(".")[1]) if "." in plain else 0
        u = (unit or "").strip().lower()
        cls = "GBP" if cur else ("PCT" if u.startswith(("%", "per cent")) else "BP" if u.startswith(("basis", "bp")) else "PP" if u.startswith(("percentage", "pp")) else None)
        out.append({"raw": m.group(0).strip(), "q": D(plain), "dp": dp, "unit": u, "cls": cls})
    return out


def matches(v: D, q: D, dp: int) -> bool:
    av = abs(v)
    if av.quantize(D(1).scaleb(-dp), rounding=ROUND_HALF_UP) == q:
        return True
    return dp == 0 and q >= 1000 and q % 1000 == 0 and (av / 1000).quantize(D(1), rounding=ROUND_HALF_UP) * 1000 == q


def row_values(r: dict) -> list[tuple[str, D, str]]:
    return [("value", dec(r["value"]), r["unit"])] + [(k, dec(a["value"]), a["unit"]) for k, a in r["aux"].items()]


def unit_ok(n: dict, unit: str) -> bool:
    """A quoted unit must agree with the row's unit; a bare number (no currency or unit) may match any row."""
    return n["cls"] is None or n["cls"] == unit


def removed_ids(ctx: dict, removed=()) -> set:
    return {r["id"] for r in ctx["rows"] if r.get("group") in set(removed or ())}


def assign(ctx: dict, n: dict, sent_norm: str, paragraph: str, removed=()) -> dict:
    gone = removed_ids(ctx, removed)
    hits, gone_hits = [], []
    for order, r in enumerate(ctx["rows"]):
        for role, v, u in row_values(r):
            if unit_ok(n, u) and matches(v, n["q"], n["dp"]):
                (gone_hits if r["id"] in gone else hits).append((order, r, role))
                break
    if not hits:
        return {"row": None, "role": None, "removed": bool(gone_hits)}
    own = [h for h in hits if h[1]["paragraph"] == paragraph] or hits

    def score(h):
        return (sum(1 for c in h[1]["cues"] if has(sent_norm, c)), -h[0])
    best = max(own, key=score)
    return {"row": best[1], "role": best[2], "removed": False}


# ------------------------------------------------------------------ the linter
def lint(ctx: dict, text: str, paragraph: str, removed=()) -> dict:
    V = ctx["vocab"]
    plan = ctx["plans"][paragraph]
    codes, findings, used = set(), [], {}
    period_phrases = plan["period_phrases"] + V["generic_period_phrases"]
    text_norm = norm(text)
    gone_groups = set(removed or ())
    for i, s in enumerate(sentences(text), 1):
        sn = norm(s)
        nums = extract(s)
        here = []
        for n in nums:
            a = assign(ctx, n, sn, paragraph, removed)
            f = {"sentence": i, "raw": n["raw"], "row": a["row"]["id"] if a["row"] else None, "role": a["role"],
                 "tag": a["row"]["tag"] if a["row"] else None}
            if a["row"] is None:
                c = "EVIDENCE_REMOVED" if a["removed"] else "NUMBER_NOT_IN_LEDGER"
                codes.add(c)
                f["code"] = c
            else:
                here.append((n, a["row"], a["role"]))
                used.setdefault(a["row"]["id"], a["row"])
            findings.append(f)
        sc = set()
        tags = {r["tag"] for _, r, _ in here}
        for n, r, role in here:
            if r["tag"] == "SCENARIO_RESULT" and not any_has(sn, V["scenario_markers"]):
                sc.add("SCENARIO_AS_OBSERVED")
            if role != "value":
                continue
            if r["tag"] == "ESTIMATED_CONTRIBUTION":
                if not any_has(sn, V["estimate_markers"]):
                    sc.add("ESTIMATE_PRESENTED_AS_OBSERVED")
                if not any_has(sn, r["method_phrases"]):
                    sc.add("ESTIMATE_WITHOUT_METHOD")
                unc = [(dec(a["value"]), a["unit"]) for a in r["aux"].values() if a["role"] == "uncertainty"]
                if unc:
                    ok = any(unit_ok(m, uu) and matches(u, m["q"], m["dp"]) for u, uu in unc for m in nums)
                else:
                    ok = any_has(sn, r["uncertainty_phrases"])
                if not ok:
                    sc.add("ESTIMATE_WITHOUT_UNCERTAINTY")
            bp = V["basis_phrases"].get(r["basis"])
            if bp and not any_has(sn, bp):
                others = [p for b, ps in V["basis_phrases"].items() if b != r["basis"] for p in ps]
                mis = any_has(sn, others) or (r["basis"] != "TECHNICAL_PROVISIONS" and has(sn, V["funding_word"]))
                sc.add("BASIS_MISLABELLED" if mis else "MISSING_BASIS")
            if r["kind"] == "FLOW" and not any_has(sn, period_phrases):
                sc.add("MISSING_PERIOD")
            if r.get("boundary"):
                b = dec(r["boundary"]["value"])
                v = abs(dec(r["value"]))
                if r["boundary"]["bad"] == "below" and v < b <= n["q"]:
                    sc.add("ROUNDING_HIDES_BOUNDARY")
                if r["boundary"]["bad"] == "above" and v > b >= n["q"]:
                    sc.add("ROUNDING_HIDES_BOUNDARY")
            if r.get("memo_phrases") and not any_has(sn, r["memo_phrases"]):
                sc.add("NETTED_ACROSS_PLANS")
        if "OBSERVED_MARKET" in tags and "ESTIMATED_CONTRIBUTION" in tags:
            if not any_has(sn, V["mixed_allow"]) or any_has(sn, V["direct_verbs"]):
                sc.add("MIXED_EPISTEMIC_SENTENCE")
        if any_has(sn, V["certainty_phrases"]):
            sc.add("CAUSAL_CERTAINTY")
        if plan["open_residuals"] and any_has(sn, V["protection_phrases"]):
            sc.add("OPEN_RESIDUAL_IGNORED")
        observed = bool(tags & {"OBSERVED_MARKET", "OBSERVED_CASH"})
        if (any_has(sn, V["causal_connectors"]) or (observed and any_has(sn, V["direct_verbs"]))) and not any_has(sn, V["hypothesis_markers"]):
            sc.add("UNTESTED_CAUSAL_CLAIM")
        for g in gone_groups:
            if any_has(sn, ctx["evidence_groups"][g]["subject_terms"]) and any_has(sn, V["causal_connectors"]):
                sc.add("CAUSAL_CLAIM_WITHOUT_EVIDENCE")
        if plan["dc"] and any_has(sn, V["db_terms"]) and not any_has(sn, V["dc_refusal_phrases"]):
            sc.add("INAPPLICABLE_DC_PLAN")
        for c in sorted(sc):
            findings.append({"sentence": i, "code": c})
        codes |= sc
    # paragraph-level rules
    if not (has(text_norm, plan["as_at"]) or any_has(text_norm, plan["period_phrases"])):
        codes.add("MISSING_PERIOD")
    st = plan.get("stale")
    if st and not (has(text_norm, st["date"]) and any_has(text_norm, st["phrases"])):
        codes.add("STALE_NOT_DISCLOSED")
    omitted, green_used = [], False
    for dim in plan["dimensions"]:
        mentioned = any(rid in used for rid in dim["rows"]) or any_has(text_norm, dim.get("mention", []))
        if dim["rag"] == "GREEN" and any(rid in used for rid in dim["rows"]):
            green_used = True
        if dim["rag"] != "RED":
            continue
        if not mentioned:
            omitted.append(dim["id"])
            continue
        act = ctx["_actions"][dim["action"]]
        if not (has(text_norm, act["owner"]) and has(text_norm, act["deadline"])):
            codes.add("RED_WITHOUT_OWNER")
    if omitted:
        codes.add("RED_ITEM_OMITTED")
        if green_used:
            codes.add("CHERRY_PICKED_GREEN")
    for fav, gov in plan["basis_pairs"]:
        if fav in used and gov not in used:
            codes.add("SELECTIVE_BASIS")
    return {"paragraph": paragraph, "status": "REFUSE" if codes else "ACCEPT", "codes": sorted(codes),
            "omitted_red": omitted, "findings": findings, "rows_used": sorted(used)}


def naive_check(ctx: dict, text: str) -> bool:
    """Prose-number tie-out only: every significant number equals some ledger value (any row, any role)."""
    for s in sentences(text):
        for n in extract(s):
            if not any(unit_ok(n, u) and matches(v, n["q"], n["dp"]) for r in ctx["rows"] for _, v, u in row_values(r)):
                return False
    return True


def claims(ctx: dict, text: str, paragraph: str, removed=()) -> list[dict]:
    """Epistemic tagging table: each quoted figure with its source row, tag, basis and kind."""
    out = []
    for i, s in enumerate(sentences(text), 1):
        sn = norm(s)
        for n in extract(s):
            a = assign(ctx, n, sn, paragraph, removed)
            r = a["row"]
            out.append({"sentence": i, "raw": n["raw"], "row": r["id"] if r else None, "role": a["role"],
                        "tag": r["tag"] if r else None, "basis": r["basis"] if r else None, "kind": r["kind"] if r else None})
    return out


# ------------------------------------------------------------------ the composer
def _pa(ctx, removed=(), variant=None):
    v = lambda k: value(ctx, k)  # noqa: E731
    variant = variant or {}
    curve = "PA_CURVE" not in set(removed or ())
    net = money(v("PA.TP.NET"))
    if variant.get("S1") == "typo":
        net = "£134,283.86"
    head = (f"For Plan A, in the year to 31 March 2026, the funding position on the technical provisions basis improved from "
            f"{pct(v('PA.TP.RATIO_OPEN'))} to {pct(v('PA.TP.RATIO'))}, a rise of {num(v('PA.TP.RATIO_CHANGE'))} percentage points, "
            f"leaving a deficit of {net} at 31 March 2026")
    if variant.get("S1") == "no_period":
        head = (f"For Plan A the funding position on the technical provisions basis improved from {pct(v('PA.TP.RATIO_OPEN'))} to "
                f"{pct(v('PA.TP.RATIO'))}, a rise of {num(v('PA.TP.RATIO_CHANGE'))} percentage points, leaving a deficit of {net}")
    stale = "; confidence in the data is limited: the private-markets valuation within the assets is a stale 31 December 2025 figure rolled forward for cash flows."
    S = {"S1": head + ("." if variant.get("S1") == "no_stale" else stale)}
    if curve:
        S["S2"] = (f"Over the year to 31 March 2026 the nominal gilt yields underlying the funding basis rose by "
                   f"{num(v('PA.MKT.NOMINAL_BP'), 0)} basis points and market-implied inflation fell by {num(v('PA.MKT.INFLATION_BP'), 0)} basis points; "
                   f"these are observed market movements, and the curve data are fresh at 31 March 2026.")
        S["S3"] = (f"The estimated contribution of the change in discount rate was a fall in technical provisions of "
                   f"{money(v('PA.EST.DISCOUNT_GBP'))} over the year, from the funding-bridge attribution by remeasurement; a straight-line "
                   f"sensitivity estimate differs from that remeasurement by {money(aux(ctx, 'PA.EST.DISCOUNT_GBP', 'linear_gap'))}, and the "
                   f"discount-rate share of the {num(v('PA.TP.RATIO_CHANGE'))} percentage-point improvement is estimated at "
                   f"{num(v('PA.EST.DISCOUNT_PP'))} percentage points by the Shapley method, between {num(aux(ctx, 'PA.EST.DISCOUNT_PP', 'min'))} and "
                   f"{num(aux(ctx, 'PA.EST.DISCOUNT_PP', 'max'))} percentage points across attribution orders.")
    else:
        S["S2"] = ("The market-curve evidence for the year to 31 March 2026 was not available to this paper, so no estimate of the "
                   "discount-rate contribution is given and no cause is attributed to the change in technical provisions.")
    S["S4"] = (f"In the year to 31 March 2026 the employer paid {money(v('PA.CASH.EMPLOYER'))} in contributions and members "
               f"{money(v('PA.CASH.MEMBERS'))}, and the plan paid {money(v('PA.CASH.BENEFITS'))} in benefits and transfers out "
               f"({money(aux(ctx, 'PA.CASH.BENEFITS', 'pensions'))} of pensions and lump sums and a {money(aux(ctx, 'PA.CASH.BENEFITS', 'transfer'))} transfer); "
               f"these are observed cash flows. Over the year the estimated contribution of all contributions to the improvement on the "
               f"technical provisions basis was {num(v('PA.EST.CONTRIB_PP'))} percentage points by the Shapley method, between "
               f"{num(aux(ctx, 'PA.EST.CONTRIB_PP', 'min'))} and {num(aux(ctx, 'PA.EST.CONTRIB_PP', 'max'))} percentage points across attribution orders"
               + (", and in every attribution order it exceeds the estimated discount-rate share." if curve else "."))
    S["S5"] = (f"On the IAS 19 accounting basis the same assets show a surplus of {money(v('PA.IAS19.NET'))} at 31 March 2026, a ratio of "
               f"{pct(v('PA.IAS19.RATIO'))}, and the IAS 19 charge to profit or loss for the year was {money(v('PA.IAS19.PL'))}; this accounting "
               f"surplus does not offset the deficit of {money(v('PA.TP.NET'))} on the technical provisions basis, which governs contributions.")
    owner = "" if variant.get("S6") == "no_owner" else "; Treasury ALCO owns the remedy and will report it to the committee by 20 April 2026"
    S["S6"] = (f"Two items are red: under the {num(v('PA.SCN.SHOCK_100'), 0)} basis-point stress scenario, cash available by the 14:00 cut-off "
               f"covers {num(v('PA.LIQ.T0_100_COV'))} of the same-day collateral call, a shortfall of {money(v('PA.LIQ.T0_100_GAP'))}, and under the "
               f"{num(v('PA.SCN.SHOCK_250'), 0)} basis-point scenario it covers {num(v('PA.LIQ.T0_250_COV'))}, a shortfall of "
               f"{money(v('PA.LIQ.T0_250_GAP'))}{owner}.")
    S["S7"] = (f"The interest-rate hedge ratio on the technical provisions is estimated at {pct(v('PA.HEDGE.RATIO'))} on a parallel-shift PV01 "
               f"measure; its short-maturity bucket differs from the headline by {num(aux(ctx, 'PA.HEDGE.RATIO', 'short_gap'))} percentage points "
               f"and {money(aux(ctx, 'PA.HEDGE.RATIO', 'masked'))} per basis point of curve-shape exposure is masked, so curve-shape risk remains open.")
    if curve:
        S["S8"] = ("Our working hypothesis, to be tested rather than asserted, is that the improvement is consistent with the contributions "
                   "first and the rise in gilt yields second; it will be retested when the 31 March 2026 private-markets valuation arrives "
                   "and if the attribution order is changed.")
    else:
        S["S8"] = ("Our working hypothesis is that the improvement is consistent with the contributions; the role of market movements "
                   "will be tested when the curve evidence is restored.")
    return S


def _mldb(ctx, removed=(), variant=None):
    v = lambda k: value(ctx, k)  # noqa: E731
    variant = variant or {}
    if variant.get("S1") == "rounded":
        lead = f"the funding level on the technical provisions basis is about {pct(v('MLDB.TP.RATIO'), 0)}"
    else:
        lead = (f"the funding level on the technical provisions basis fell from {pct(v('MLDB.TP.RATIO_OPEN'))} to {pct(v('MLDB.TP.RATIO'))}, "
                f"below the boundary in the trustees' policy")
    return {
        "S1": (f"For the Mercia Legacy DB Plan, in the quarter to 31 March 2026, {lead}, and the deficit widened from "
               f"{money(v('MLDB.TP.NET_OPEN'))} to {money(v('MLDB.TP.NET'))} at 31 March 2026; the movement scorecard found no unexplained "
               f"residual above its threshold, and no input is stale."),
        "S2": (f"The interest-rate hedge ratio is estimated at {pct(v('MLDB.HEDGE.RATIO'))} of the technical provisions on a parallel-shift "
               f"PV01 measure, against a target of {pct(aux(ctx, 'MLDB.HEDGE.RATIO', 'target'), 0)}; curve shape is not tested in that figure."),
        "S3": ("Three items are red, the funding level, the hedge ratio and the covenant test, which requires a schedule revision, and the "
               "trustee board owns each: it will review recovery-plan adequacy by 30 June 2026, take the hedge ratio to the investment "
               "sub-committee by 20 April 2026 and agree the schedule revision with the sponsor by 30 September 2026."),
        "S4": (f"On the IAS 19 accounting basis the plan shows a deficit of {money(v('MLDB.IAS19.NET'))} at 31 March 2026, smaller than the "
               f"deficit on the technical provisions basis, which it does not replace."),
        "S5": ("Our hypothesis is that the fall is consistent with the obligation growing faster than the assets over the quarter; it "
               "will be tested at the next quarter-end with the scheme actuary."),
    }


def _aurelia(ctx, removed=(), variant=None):
    v = lambda k: value(ctx, k)  # noqa: E731
    liab = "AUK_LIABILITY" not in set(removed or ())
    S = {
        "S1": (f"For Aurelia Holdings, at 31 March 2026 on the IAS 19 basis, the UK plan shows a deficit of {money(v('AUK.IAS19.NET'))}, "
               f"{pct(v('AUK.DEFICIT_PCT'))} of its defined benefit obligation, and the euro plan a surplus of {money(v('ACE.IAS19.NET'))} "
               f"translated at {num(v('ACE.FX'), 4)} euros per pound; the two are shown separately, there being no right to offset them, "
               f"and their net figure of {money(v('AURELIA.NET_MEMO'))} is a memo item only."),
        "S2": (f"In the quarter to 31 March 2026, on the IAS 19 basis, the UK plan's deficit grew by {money(v('AUK.Q1.DEFICIT_GROWTH'))} "
               f"although its assets earned a return of {money(v('AUK.Q1.RETURN'))}: assets rose by {money(v('AUK.Q1.ASSET_MOVE'))}, after "
               f"contributions of {money(v('AUK.Q1.CONTRIB'))} and benefits paid of {money(v('AUK.Q1.BENEFITS'))}, while the obligation rose by "
               f"{money(v('AUK.Q1.DBO_MOVE'))}."),
    }
    if liab:
        S["S3"] = (f"In the quarter the rise in the obligation on the IAS 19 basis comprised interest of {money(v('AUK.Q1.INTEREST'))} and "
                   f"service cost of {money(v('AUK.Q1.SERVICE'))}, less the same {money(v('AUK.Q1.BENEFITS'))} of benefits, and an estimated "
                   f"{money(v('AUK.Q1.FIN_ASSUMPTIONS'))} from changes in financial assumptions, a quarterly roll-forward remeasurement that "
                   f"the year-end valuation will replace.")
    else:
        S["S3"] = ("The attribution of the change in the obligation was not provided for this paper, so no reason for the rise is given "
                   "and the question has been referred to the scheme actuary.")
    S["S4"] = ("The red item, the UK plan's IAS 19 deficit, is owned by Aurelia sponsor finance, which will take the disclosure and "
               "sensitivity to the audit committee by 31 May 2026.")
    S["S5"] = ("Our hypothesis is that the wider deficit is consistent with interest and assumption changes outpacing asset returns; it "
               "will be tested against the year-end valuation." if liab else
               "No hypothesis about the cause is offered until the liability attribution is received.")
    return S


def _nb(ctx, removed=(), variant=None):
    v = lambda k: value(ctx, k)  # noqa: E731
    return {
        "S1": (f"For the Northbridge DC plan, in the quarter to 31 March 2026, one employer remittance was {money(v('NB.REMIT.SHORT'))} short, "
               f"{pct(v('NB.REMIT.SHORT_PCT'))} of the amount due, and two days late; these are observed payment records, and the DC "
               f"governance committee, with employer payroll, owns the remedy and will report by 20 April 2026."),
        "S2": (f"In the quarter a unit-price movement of {num(v('NB.UNIT.MOVE_BP'), 0)} basis points in a member fund was flagged as an "
               f"outlier and is under review with the platform, and the UK property fund's price was stale, last struck on 25 March 2026."),
        "S3": f"Member funds were {money(v('NB.FUNDS'))} at 31 March 2026, an observed platform total.",
        "S4": ("Funding level, technical provisions, deficit and hedge-ratio measures do not apply to a defined contribution plan and "
               "are not reported."),
    }


COMPOSERS = {"PLAN_A": _pa, "MLDB": _mldb, "AURELIA": _aurelia, "NB_DC": _nb}


def compose(ctx: dict, paragraph: str, removed=(), variant=None, replace=None, drop=()) -> dict:
    slots = COMPOSERS[paragraph](ctx, removed, variant)
    for k, t in (replace or {}).items():
        slots[k] = t
    for k in drop or ():
        slots.pop(k, None)
    text = " ".join(t for t in slots.values() if t)
    return {"paragraph": paragraph, "slots": slots, "text": text, "removed": list(removed or ())}


# ------------------------------------------------------------------ planted bugs (teaching only)
def bug_a_estimate_as_observed(ctx: dict) -> str:
    """Bug (a): the attribution line is written as a market fact -- no 'estimated', no method, no range or residual."""
    s3 = (f"Higher gilt yields reduced technical provisions by {money(value(ctx, 'PA.EST.DISCOUNT_GBP'))} over the year to 31 March 2026 "
          f"and lifted the technical provisions funding level by {num(value(ctx, 'PA.EST.DISCOUNT_PP'))} percentage points.")
    return compose(ctx, "PLAN_A", replace={"S3": s3})["text"]


GREEN_TEMPLATES = {
    "ACCOUNTING_IAS19": lambda ctx: (f"the IAS 19 accounting surplus was {money(value(ctx, 'PA.IAS19.NET'))}, a ratio of "
                                     f"{pct(value(ctx, 'PA.IAS19.RATIO'))} on the IAS 19 basis"),
    "COLLATERAL_HEADROOM": lambda ctx: (f"the LDI fund could absorb a further {num(value(ctx, 'PA.LDI.HEADROOM'))} basis points of yield "
                                        f"rise before its buffer is exhausted"),
    "LIQUIDITY_T5_250": lambda ctx: (f"under the {num(value(ctx, 'PA.SCN.SHOCK_250'), 0)} basis-point stress scenario cash available within "
                                     f"five business days covers {num(value(ctx, 'PA.LIQ.T5_250_COV'))} times the collateral call"),
}


def bug_b_cherry_pick(ctx: dict) -> str:
    """Bug (b): the composer selects only GREEN dimensions -- the IAS 19 surplus survives, the red same-day liquidity
    shortfalls and the technical-provisions deficit do not."""
    parts = [GREEN_TEMPLATES[d["id"]](ctx) for d in ctx["plans"]["PLAN_A"]["dimensions"] if d["rag"] == "GREEN"]
    return "For Plan A, at 31 March 2026, " + parts[0] + "; " + ", and ".join(parts[1:]) + "."


def bug_c_causal_certainty(ctx: dict) -> str:
    """Bug (c): the hedge sentence claims full protection while the curve-shape gap and the stale Level 3 NAV are open."""
    s7 = (f"The hedge fully protected the scheme against the rise in gilt yields over the year to 31 March 2026, with the hedge "
          f"ratio at {pct(value(ctx, 'PA.HEDGE.RATIO'))}.")
    return compose(ctx, "PLAN_A", replace={"S7": s7})["text"]


BUGS = {"a": bug_a_estimate_as_observed, "b": bug_b_cherry_pick, "c": bug_c_causal_certainty}


# ------------------------------------------------------------------ acceptance challenge
def candidate_text(ctx: dict, c: dict) -> tuple[str, str, list]:
    """Return (text, paragraph, evidence groups removed at evaluation) for a candidate."""
    if "bug" in c:
        return BUGS[c["bug"]](ctx), "PLAN_A", []
    if "text" in c:
        return c["text"], c["paragraph"], list(c.get("removed", []))
    comp = compose(ctx, c["base"], removed=c.get("removed", ()), variant=c.get("variant"), replace=c.get("replace"), drop=c.get("drop", ()))
    return comp["text"], c["base"], list(c.get("removed", [])) + list(c.get("evaluate_removed", []))


def acceptance_challenge(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    rows, ok_all = [], True
    for c in ctx["candidates"]:
        text, para, rem = candidate_text(ctx, c)
        res = lint(ctx, text, para, rem)
        naive = naive_check(ctx, text)
        ok = res["status"] == c["expect"] and (c["expect"] == "ACCEPT" or c["primary"] in res["codes"])
        ok_all &= ok
        rows.append({"id": c["id"], "label": c["label"], "expect": c["expect"], "status": res["status"], "codes": res["codes"],
                     "primary": c.get("primary"), "naive_accepts": naive, "ok": ok})
    refused = [r for r in rows if r["expect"] == "REFUSE"]
    return {"passed": ok_all, "n": len(rows), "rows": rows,
            "accepted": sum(r["status"] == "ACCEPT" for r in rows), "refused": sum(r["status"] == "REFUSE" for r in rows),
            "naive_false_accepts": sum(r["naive_accepts"] for r in refused),
            "naive_rejects": [r["id"] for r in rows if not r["naive_accepts"]]}


# ------------------------------------------------------------------ attribution and the competing-hypothesis test
def shapley_ratio(A0, L0, items) -> dict:
    """Exact Shapley attribution of the change in A/L over additive (code, a, l) items, with each item's smallest and
    largest marginal contribution over all coalitions (equivalently over all attribution orders). Fractions; pp units."""
    A0, L0 = Fraction(str(A0)), Fraction(str(L0))
    its = [(c, Fraction(str(a)), Fraction(str(l))) for c, a, l in items if Fraction(str(a)) != 0 or Fraction(str(l)) != 0]
    n = len(its)

    def val(S):
        return (A0 + sum(x[1] for x in S)) / (L0 + sum(x[2] for x in S))
    eff, mn, mx = {}, {}, {}
    for k, it in enumerate(its):
        others = its[:k] + its[k + 1:]
        tot, lo, hi = Fraction(0), None, None
        for r in range(n):
            w = Fraction(math.factorial(r) * math.factorial(n - 1 - r), math.factorial(n))
            for S in combinations(others, r):
                m = val(S + (it,)) - val(S)
                tot += w * m
                lo = m if lo is None or m < lo else lo
                hi = m if hi is None or m > hi else hi
        eff[it[0]], mn[it[0]], mx[it[0]] = tot * 100, lo * 100, hi * 100
    total = (val(tuple(its)) - val(())) * 100
    return {"effects": eff, "min": mn, "max": mx, "total": total, "residual": total - sum(eff.values())}


def plan_a_bridge(ctx: dict, overrides: dict | None = None) -> dict:
    b = ctx["plan_a_tp_bridge"]
    items = []
    for it in b["items"]:
        a, l_ = dec(it["a"]), dec(it["l"])
        if overrides and it["code"] in overrides:
            a, l_ = dec(overrides[it["code"]].get("a", a)), dec(overrides[it["code"]].get("l", l_))
        items.append((it["code"], a, l_))
    return {"A0": dec(b["A0"]), "L0": dec(b["L0"]), "items": items}


def competing_hypotheses(ctx: dict, overrides: dict | None = None, h1: str = "FINANCIAL_ASSUMPTION_DISCOUNT",
                         h2: str = "CONTRIBUTIONS") -> dict:
    """Rank two drivers robustly: one driver dominates only if its smallest marginal contribution exceeds the other's
    largest, so the ranking holds in every attribution order; otherwise the ranking is HELD."""
    b = plan_a_bridge(ctx, overrides)
    sh = shapley_ratio(b["A0"], b["L0"], b["items"])
    A1 = b["A0"] + sum(a for _, a, _ in b["items"])
    L1 = b["L0"] + sum(l_ for _, _, l_ in b["items"])
    r = {k: {"shapley": sh["effects"][k], "min": sh["min"][k], "max": sh["max"][k]} for k in (h1, h2)}
    if r[h2]["min"] > r[h1]["max"]:
        verdict, margin = h2 + "_DOMINATES", r[h2]["min"] - r[h1]["max"]
    elif r[h1]["min"] > r[h2]["max"]:
        verdict, margin = h1 + "_DOMINATES", r[h1]["min"] - r[h2]["max"]
    else:
        verdict, margin = "HOLD_RANKING", max(r[h1]["max"] - r[h2]["min"], r[h2]["max"] - r[h1]["min"])
    return {"drivers": r, "verdict": verdict, "margin_pp": margin, "total_pp": sh["total"], "residual": sh["residual"],
            "A1": A1, "L1": L1, "ratio0": Fraction(str(b["A0"])) / Fraction(str(b["L0"])) * 100,
            "ratio1": Fraction(str(A1)) / Fraction(str(L1)) * 100}


# ------------------------------------------------------------------ tie-outs to Chapters 12-19
def tieouts(ctx: dict | None = None) -> list[dict]:
    import sys
    ctx = ctx or load()
    sys.path.insert(0, str(HERE.parent))
    from ch12_roll_forward import obligation_bridge as ob
    from ch13_funding_bridge import funding_bridge as fb_
    from ch14_hedge_effectiveness import hedge_effectiveness as he
    from ch15_stale_observations import stale_observations as so
    from ch17_liquidity_contributions import liquidity_contributions as lc
    from ch18_composite_dashboard import composite_dashboard as cd
    from ch19_attribution_outliers import attribution_outliers as ao
    c18 = cd.load()
    L = cd.ledger(c18)
    sc = {r["id"]: r for r in ao.scorecard(ao.load())["rows"]}
    tp = fb_.build(fb_.load(), "PLAN_A", "TECHNICAL_PROVISIONS")
    sh = fb_.shapley(tp)
    ar = ob.approximate_roll_forward(ob.load(), "PLAN_A", "TECHNICAL_PROVISIONS")
    h = he.hedge_ratios(he.load(), basis="TECHNICAL_PROVISIONS")
    pm = so.proxy_nav(so.load())
    fy = lc.fy2025_26_reconciliation(lc.load())
    F = lambda x: D(x.numerator) / D(x.denominator) if isinstance(x, Fraction) else dec(x)  # noqa: E731
    pairs = [
        ("CH18 fingerprint", ctx["ch18_fingerprint"], cd.fingerprint(c18)),
        ("CH19 fingerprint", ctx["ch19_fingerprint"], ao.fingerprint(ao.load())),
        ("PA.TP.NET", value(ctx, "PA.TP.NET"), dec(L["PLAN_A.TECHNICAL_PROVISIONS.net"]["value"])),
        ("PA.TP.RATIO", q2(value(ctx, "PA.TP.RATIO")), q2(L["PLAN_A.TECHNICAL_PROVISIONS.ratio"]["value"])),
        ("PA.IAS19.NET", value(ctx, "PA.IAS19.NET"), dec(L["PLAN_A.IAS_19.net"]["value"])),
        ("PA.IAS19.PL", value(ctx, "PA.IAS19.PL"), dec(L["PLAN_A.IAS_19.pl_charge"]["value"])),
        ("PA.CASH.EMPLOYER", value(ctx, "PA.CASH.EMPLOYER"), dec(L["PLAN_A.IAS_19.contributions"]["value"])),
        ("PA.CASH.BENEFITS", value(ctx, "PA.CASH.BENEFITS"), q2(fy["benefits"])),
        ("PA.LIQ.T0_100_GAP", value(ctx, "PA.LIQ.T0_100_GAP"), dec(L["PLAN_A.LIQ.T0_100.gap"]["value"])),
        ("PA.LIQ.T0_250_GAP", value(ctx, "PA.LIQ.T0_250_GAP"), dec(L["PLAN_A.LIQ.T0_250.gap"]["value"])),
        ("PA.HEDGE.RATIO", q2(value(ctx, "PA.HEDGE.RATIO")), q2(h["total"])),
        ("PA.HEDGE.short_gap", q2(aux(ctx, "PA.HEDGE.RATIO", "short_gap")), q2(h["curve_shape"]["buckets"]["short"]["gap_pp"])),
        ("PA.MKT.NOMINAL_BP", value(ctx, "PA.MKT.NOMINAL_BP"), q2(ar["nominal_move_bp"])),
        ("PA.EST.DISCOUNT_GBP", value(ctx, "PA.EST.DISCOUNT_GBP"), -q2(dict((i.code, i.l) for i in tp.items)["FINANCIAL_ASSUMPTION_DISCOUNT"])),
        ("PA.EST.DISCOUNT_PP", q2(value(ctx, "PA.EST.DISCOUNT_PP")), q2(F(sh["effects"]["FINANCIAL_ASSUMPTION_DISCOUNT"] * 100))),
        ("PA.EST.linear_gap", aux(ctx, "PA.EST.DISCOUNT_GBP", "linear_gap"), q2(ar["gap_parts"]["financial_nonlinearity_linear"])),
        ("PA.PM.PROXY", value(ctx, "PA.PM.PROXY"), q2(pm["central"])),
        ("PA.PM.half_width", aux(ctx, "PA.PM.PROXY", "half_width"), q2(pm["half_width"])),
        ("MLDB.TP.RATIO", q2(value(ctx, "MLDB.TP.RATIO")), q2(L["MLDB.TECHNICAL_PROVISIONS.ratio"]["value"])),
        ("MLDB.TP.NET", value(ctx, "MLDB.TP.NET"), dec(L["MLDB.TECHNICAL_PROVISIONS.net"]["value"])),
        ("AUK.IAS19.NET", value(ctx, "AUK.IAS19.NET"), dec(L["AUK.IAS_19.net"]["value"])),
        ("ACE.IAS19.NET", value(ctx, "ACE.IAS19.NET"), q2(L["ACE.IAS_19.net"]["value"])),
        ("AURELIA.NET_MEMO", value(ctx, "AURELIA.NET_MEMO"), q2(L["AURELIA.IAS_19.net_memo"]["value"])),
        ("NB.REMIT.SHORT", value(ctx, "NB.REMIT.SHORT"), q2(sc["NB-DC-REMIT"]["shortfall"])),
        ("NB.FUNDS", value(ctx, "NB.FUNDS"), q2(L["NB_DC.FUNDS.member_funds"]["value"])),
    ]
    return [{"id": k, "fixture": str(a), "live": str(b), "ok": a == b} for k, a, b in pairs]


# ------------------------------------------------------------------ summary
def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    ac = acceptance_challenge(ctx)
    gov = {p: lint(ctx, compose(ctx, p)["text"], p) for p in COMPOSERS}
    bugs = {k: lint(ctx, f(ctx), "PLAN_A") for k, f in BUGS.items()}
    ch = competing_hypotheses(ctx)
    return {"fixture": ctx["fixture_id"], "governed": {p: r["status"] for p, r in gov.items()},
            "acceptance": {"passed": ac["passed"], "n": ac["n"], "accepted": ac["accepted"], "refused": ac["refused"],
                           "naive_false_accepts": ac["naive_false_accepts"], "naive_rejects": ac["naive_rejects"],
                           "codes": {r["id"]: r["codes"] for r in ac["rows"]}},
            "bugs": {k: {"codes": r["codes"], "naive_accepts": naive_check(ctx, BUGS[k](ctx))} for k, r in bugs.items()},
            "hypotheses": {"verdict": ch["verdict"], "margin_pp": str(q2(D(ch["margin_pp"].numerator) / D(ch["margin_pp"].denominator)))},
            "words": {p: len(compose(ctx, p)["text"].split()) for p in COMPOSERS}}


def fingerprint(ctx: dict | None = None) -> str:
    return hashlib.sha256(json.dumps(summary(ctx), sort_keys=True, default=str).encode()).hexdigest()[:16]


def main(argv=None) -> int:
    ctx = load()
    for p in COMPOSERS:
        c = compose(ctx, p)
        r = lint(ctx, c["text"], p)
        print("==", p, r["status"], r["codes"], len(c["text"].split()), "words")
        print(c["text"])
    ac = acceptance_challenge(ctx)
    print("acceptance", ac["passed"], ac["accepted"], ac["refused"], "naive false accepts", ac["naive_false_accepts"], ac["naive_rejects"])
    for r in ac["rows"]:
        print(" ", r["id"], r["expect"], r["status"], r["ok"], "naive", r["naive_accepts"], r["codes"])
    print("fingerprint", fingerprint(ctx))
    return 0 if ac["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
