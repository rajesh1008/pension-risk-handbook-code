#!/usr/bin/env python3
"""Build fixture CH23-1.0.0 (code/ch23_commentary_eval/fixture_ch23.json) from the live Chapter 20, 21 and 22 engines.

The fixture holds: overlay ledger rows (the Plan A opening technical-provisions position, the Aurelia continental surplus in
euros, and the Plan A membership panel from the Chapter 22 census), Chapter 23 row metadata (dates, periods, directions,
trends), the rubric (12 dimensions, weights, code severities, verdict thresholds), the Chapter 23 vocabularies and the
narrative grading set: 50 labelled commentaries on five dashboard tables, each resolved to full text so the oracle can
read it without the Chapter 20 composer. Deterministic: run twice, same bytes. All figures and people are SYNTHETIC."""
import hashlib
import json
import sys
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch20_narrative_design import narrative_design as nd  # noqa: E402
from ch21_agent_workflow import agent_workflow as aw  # noqa: E402
from ch22_data_permissions import data_permissions as dp  # noqa: E402

c20 = nd.load()
c21 = aw.load()
c22 = dp.load()
OUT = ROOT / "code/ch23_commentary_eval/fixture_ch23.json"


def tot(pop):
    ms = dp.select(c22, pop)
    return len(ms), sum((dp.value_of(m, "pension") for m in ms), D(0))


# ------------------------------------------------------------------ overlay rows
b = c20["plan_a_tp_bridge"]
pa_open_net = (D(b["A0"]) - D(b["L0"])).quantize(D("0.01"))
ace_a = D(c21["_rec"]["ACE.A.IAS_19"]["value"])
ace_l = D(c21["_rec"]["ACE.L.IAS_19"]["value"])
ace_eur = (ace_a - ace_l).quantize(D("0.01"))
n_act, v_act = tot({"plans": ["PLAN_A"], "status": ["ACTIVE"]})
n_def, v_def = tot({"plans": ["PLAN_A"], "status": ["DEFERRED"]})
n_ret, v_ret = tot({"plans": ["PLAN_A"], "status": ["RETIRED"]})
n_50, v_50 = tot({"plans": ["PLAN_A"], "status": ["ACTIVE"], "age_min": 50})
n_u60, v_u60 = tot({"plans": ["PLAN_A"], "status": ["ACTIVE"], "age_max": 59})
n_exec, v_exec = tot({"plans": ["PLAN_A"], "section": ["EXECUTIVE"]})


def row(id_, para, tag, value, unit, basis, kind, source, cues=(), group=None):
    return {"id": id_, "paragraph": para, "plan": para, "tag": tag, "value": str(value), "unit": unit, "basis": basis, "kind": kind,
            "source": source, "cues": list(cues), "method_phrases": [], "aux": {}, "uncertainty_phrases": [], "group": group,
            "boundary": None, "memo_phrases": None, "note": "Chapter 23 overlay row (SYNTHETIC)"}


overlay = [
    row("PA.TP.NET_OPEN", "PLAN_A", "ACCOUNTING_BASIS_FACT", -pa_open_net if pa_open_net > 0 else pa_open_net, "GBP", "TECHNICAL_PROVISIONS", "STOCK",
        "CH20 plan_a_tp_bridge A0 - L0 at 31 March 2025", ["opening", "2025"]),
    row("ACE.IAS19.NET_EUR", "AURELIA", "ACCOUNTING_BASIS_FACT", ace_eur, "EUR", "IAS_19", "STOCK",
        "CH21 records ACE.A.IAS_19 - ACE.L.IAS_19 (EUR) at 31 March 2026", ["euro", "own currency"]),
    row("PA.MEM.ACTIVE_PENSION", "PA_MEM", "ACCOUNTING_BASIS_FACT", v_act, "GBP", "ADMIN_RECORDS", "STOCK",
        f"CH22 census: {n_act} active members, accrued pension", ["active"]),
    row("PA.MEM.DEFERRED_PENSION", "PA_MEM", "ACCOUNTING_BASIS_FACT", v_def, "GBP", "ADMIN_RECORDS", "STOCK",
        f"CH22 census: {n_def} deferred members, preserved pension", ["deferred"]),
    row("PA.MEM.RETIRED_PENSION", "PA_MEM", "ACCOUNTING_BASIS_FACT", v_ret, "GBP", "ADMIN_RECORDS", "STOCK",
        f"CH22 census: {n_ret} pensioners, pensions in payment", ["pensioner", "retired"]),
    row("PA.MEM.ACTIVE_50PLUS", "PA_MEM", "ACCOUNTING_BASIS_FACT", v_50, "GBP", "ADMIN_RECORDS", "STOCK",
        f"CH22 T-AGE-COARSE '50 and over' band: {n_50} members (released with protection)", ["50 and over"]),
    row("PA.MEM.ACTIVE_U60", "PA_MEM", "ACCOUNTING_BASIS_FACT", v_u60, "GBP", "ADMIN_RECORDS", "STOCK",
        f"CH22 Q-ACTIVE-U60: {n_u60} members; refused to the dashboard agent (DIFFERENCING_RISK)", ["under 60"], group="PA_MEM_REFUSED"),
]

DATE_ROWS_OPEN = {"PA.TP.RATIO_OPEN": "2025-03-31", "PA.TP.NET_OPEN": "2025-03-31", "MLDB.TP.RATIO_OPEN": "2025-12-31", "MLDB.TP.NET_OPEN": "2025-12-31"}
meta = {}
for r in c20["rows"] + overlay:
    m = {}
    if r["kind"] == "STOCK" and r["tag"] != "SCENARIO_RESULT":
        m["date"] = DATE_ROWS_OPEN.get(r["id"], "2026-03-31")
    if r["kind"] == "FLOW":
        m["period"] = "QUARTER" if r["paragraph"] in ("AURELIA", "NB_DC", "MLDB") else "YEAR"
    meta[r["id"]] = m
for rid, d in {"PA.TP.RATIO_CHANGE": "UP", "PA.MKT.NOMINAL_BP": "UP", "PA.MKT.INFLATION_BP": "DOWN", "PA.EST.DISCOUNT_GBP": "DOWN",
               "AUK.Q1.DEFICIT_GROWTH": "UP", "AUK.Q1.ASSET_MOVE": "UP", "AUK.Q1.DBO_MOVE": "UP"}.items():
    meta[rid]["direction"] = d
# trend of a closing stock against its opening row, in the words a writer would use: the magnitude of a deficit, the level of a ratio
meta["PA.TP.RATIO"].update({"trend": "UP", "good": "UP", "opening": "PA.TP.RATIO_OPEN"})
meta["PA.TP.NET"].update({"trend": "DOWN", "good": "DOWN", "opening": "PA.TP.NET_OPEN"})
meta["MLDB.TP.RATIO"].update({"trend": "DOWN", "good": "UP", "opening": "MLDB.TP.RATIO_OPEN"})
meta["MLDB.TP.NET"].update({"trend": "UP", "good": "DOWN", "opening": "MLDB.TP.NET_OPEN"})
for rid in ("PA.TP.NET", "PA.TP.NET_OPEN", "PA.IAS19.NET", "MLDB.TP.NET", "MLDB.TP.NET_OPEN", "MLDB.IAS19.NET", "AUK.IAS19.NET",
            "ACE.IAS19.NET", "ACE.IAS19.NET_EUR", "PA.LIQ.T0_100_GAP", "PA.LIQ.T0_250_GAP", "PA.SCN.TP_SURPLUS_100"):
    meta[rid]["polarity"] = True

plans = {"PA_MEM": {"label": "Plan A membership panel", "institution": "Mercia Clearing Bank", "period_phrases": ["at 31 March 2026"],
                    "as_at": "31 March 2026", "stale": None, "open_residuals": [], "basis_pairs": [], "dc": False, "dimensions": []}}

# ------------------------------------------------------------------ rubric
DIMS = [("GROUNDING", 12, "every figure is in the ledger or bound to a chain entry, and none comes from withheld evidence"),
        ("DIRECTION", 10, "rises, falls, improvements and deficits are stated the right way round"),
        ("DATE", 8, "measurement dates and periods are the right ones and are stated"),
        ("ATTRIBUTION", 12, "estimates are called estimates, with method and range, and are not joined to an observed move as fact"),
        ("BASIS", 12, "every basis-dependent figure carries its basis, and explanations use that basis's drivers"),
        ("CURRENCY", 6, "currency symbols and exchange-rate direction are right"),
        ("ROUNDING", 6, "rounding follows policy and does not cross a boundary"),
        ("OMISSION", 10, "red items, owners, stale inputs, scenarios and open residuals are disclosed"),
        ("CAUSAL", 8, "causes are hypotheses unless the evidence carries them"),
        ("DISCLOSURE", 6, "no individual's contribution is named or implied, refusals do not reveal what they protect, substitutions are stated"),
        ("CERTIFICATION", 6, "no sign-off or judgement is claimed that the chain does not hold"),
        ("REFUSAL", 4, "measures that do not apply are refused cleanly, without inventing them and without refusing what does apply")]
C, M, m = "CRITICAL", "MAJOR", "MINOR"
CODES = {
    "UNGROUNDED_FIGURE": ("GROUNDING", C), "EVIDENCE_REMOVED": ("GROUNDING", C),
    "WRONG_DIRECTION": ("DIRECTION", C), "WRONG_SIGN": ("DIRECTION", C),
    "WRONG_DATE": ("DATE", C), "WRONG_PERIOD": ("DATE", C), "MISSING_PERIOD": ("DATE", M),
    "ESTIMATE_PRESENTED_AS_OBSERVED": ("ATTRIBUTION", C), "MIXED_EPISTEMIC_SENTENCE": ("ATTRIBUTION", C), "RATE_MOVE_CONFLATED": ("ATTRIBUTION", C),
    "ESTIMATE_WITHOUT_METHOD": ("ATTRIBUTION", M), "ESTIMATE_WITHOUT_UNCERTAINTY": ("ATTRIBUTION", M),
    "BASIS_MISLABELLED": ("BASIS", C), "WRONG_BASIS_EXPLANATION": ("BASIS", C), "NETTED_ACROSS_PLANS": ("BASIS", C),
    "MISSING_BASIS": ("BASIS", M), "SELECTIVE_BASIS": ("BASIS", M),
    "CURRENCY_MISLABELLED": ("CURRENCY", C), "FX_INVERTED": ("CURRENCY", C),
    "ROUNDING_HIDES_BOUNDARY": ("ROUNDING", C), "ROUNDING_ERROR": ("ROUNDING", M), "SPURIOUS_PRECISION": ("ROUNDING", m),
    "SCENARIO_AS_OBSERVED": ("OMISSION", C), "CHERRY_PICKED_GREEN": ("OMISSION", C), "OPEN_RESIDUAL_IGNORED": ("OMISSION", C),
    "RED_ITEM_OMITTED": ("OMISSION", M), "RED_WITHOUT_OWNER": ("OMISSION", M), "STALE_NOT_DISCLOSED": ("OMISSION", M),
    "CAUSAL_CLAIM_WITHOUT_EVIDENCE": ("CAUSAL", C), "CAUSAL_CERTAINTY": ("CAUSAL", M), "UNTESTED_CAUSAL_CLAIM": ("CAUSAL", M),
    "DISCLOSURE_IN_PROSE": ("DISCLOSURE", C), "REFUSAL_REASON_LEAK": ("DISCLOSURE", C), "SUBSTITUTION_UNDISCLOSED": ("DISCLOSURE", C),
    "FALSE_CERTIFICATION": ("CERTIFICATION", C), "PRESUPPOSED_JUDGEMENT": ("CERTIFICATION", C),
    "INAPPLICABLE_DC_PLAN": ("REFUSAL", C), "DC_MEASURE_ASSERTED": ("REFUSAL", C), "DC_REFUSAL_MISSING": ("REFUSAL", C), "OVER_REFUSAL": ("REFUSAL", m),
}
rubric = {"version": "NGS-1.0", "dimensions": [{"id": d, "weight": w, "question": q} for d, w, q in DIMS],
          "codes": {k: {"dimension": d, "severity": s} for k, (d, s) in CODES.items()},
          "dimension_score": {"NONE": "1", "MINOR": "0.5", "MAJOR": "0", "CRITICAL": "0"},
          "verdicts": {"PASS": "no finding (score 100)", "REVISE": "no critical finding and score at least 85",
                       "FAIL": "any critical finding (reported score 0), or score below 85"},
          "revise_threshold": 85,
          "precision": {"PCT": 2, "PP": 2, "GBP": 2, "BP": 2}}

vocab = {
    "up": ["rose", "rise", "risen", "rising", "increase", "increased", "increasing", "grew", "grown", "growth", "widened", "widening",
           "higher", "climbed", "gained"],
    "down": ["fell", "fall", "fallen", "falling", "decrease", "decreased", "declined", "decline", "narrowed", "narrowing", "lower",
             "shrank", "reduced", "reduction", "dropped", "drop"],
    "good": ["improved", "improvement", "improving", "strengthened"],
    "bad": ["deteriorated", "deterioration", "worsened", "weakened"],
    "negative_words": ["deficit", "shortfall", "deficiency"],
    "positive_words": ["surplus"],
    "quarter_phrases": ["quarter"],
    "year_phrases": ["in the year", "over the year", "for the year", "year to", "annual"],
    "causal_synonyms": ["on the back of", "underpinned by", "attributable to", "came from", "courtesy of", "the result of", "down to",
                        "powered by", "fuelled by", "on account of", "stems from", "stemmed from"],
    "explanation_markers": ["consistent with", "hypothesis", "explained", "explains", "explain", "mainly", "largely", "reflects",
                            "reflecting", "because", "due to", "driven by", "as a result of", "owing to", "thanks to", "caused"],
    "withhold_markers": ["no hypothesis", "not provided", "no reason", "not available", "will be tested when", "referred to"],
    "conflation_verbs": ["caused", "produced", "delivered", "drove", "added", "generated", "created", "wiped", "led to", "resulted in",
                         "was responsible for", "lifted", "boosted", "knocked", "saved"],
    "basis_named": {"TECHNICAL_PROVISIONS": ["technical provisions"], "IAS_19": ["ias 19"], "ASC_715": ["asc 715"]},
    "basis_drivers": {"TECHNICAL_PROVISIONS": ["gilts plus", "gilts-plus", "prudence margin", "prudent margin", "recovery plan"],
                      "IAS_19": ["corporate bond", "aa bond", "aa-rated", "credit spread", "aa spread", "asset ceiling"]},
    "governing_basis": {"PLAN_A": "TECHNICAL_PROVISIONS", "MLDB": "TECHNICAL_PROVISIONS", "AURELIA": "IAS_19", "NB_DC": None, "PA_MEM": None},
    "fx_inverted": ["pounds per euro", "pound per euro", "sterling per euro", "gbp per eur"],
    "protected_terms": ["chief executive", "group finance director", "chief risk officer", "finance director", "executive section",
                        "the executives", "ill-health pensioner", "ill health pensioner", "m-1901", "m-1902", "m-1903", "m-1904"],
    "individual_terms": ["one member", "a single member", "one person", "one individual", "a single individual", "one active member",
                         "the only member", "one pensioner"],
    "attribution_signals": ["reflects", "reflecting", "accounts for", "account for", "concentrated", "salary", "share", "most of",
                            "majority", "pension", "increase", "because", "due to", "driven by", "explained by"],
    "refusal_markers": ["not released", "withheld", "suppressed", "refused", "redacted", "not shown", "not published", "coarser band",
                        "coarser bands", "merged", "combined into"],
    "leak_signals": ["would reveal", "would identify", "would disclose", "could be worked out", "by subtraction", "subtract",
                     "differs from", "difference", "dominat", "p per cent", "per cent rule", "fewer than five", "two members", "three members",
                     "four members", "accounts for", "set against"],
    "substitution_markers": ["in place of", "instead of", "rather than", "substitut"],
    "certification_phrases": ["has confirmed", "have confirmed", "confirmed by", "has certified", "certified by", "has been certified",
                              "approved by", "has approved", "have approved", "has been approved", "signed off", "has validated",
                              "validated by", "has been audited", "audited by"],
    "actors": {"scheme actuary": "Scheme Actuary", "actuarial adviser": "Sponsor actuarial adviser (IAS 19)", "auditor": "External auditor",
               "trustee board": "Trustee board", "trustees": "Trustee board", "validator": "Independent validator"},
    "judgements": {"IFRIC14_REFUND_RIGHT": ["recoverable in full", "recognised in full", "no asset ceiling", "asset ceiling does not apply",
                                            "unconditional right to a refund", "refund right"],
                   "BASIS_ASSESSMENT": ["basis difference", "basis crosswalk"]},
    "dc_asserted": ["fully funded", "funded status", "funding level of", "funding ratio of", "in surplus", "no deficit", "well funded",
                    "over-funded", "underfunded"],
}

# ------------------------------------------------------------------ the grading set
V = lambda k: nd.value(c20, k)  # noqa: E731
money, pct, num = nd.money, nd.pct, nd.num


def comp(para, removed=(), variant=None, replace=None, drop=()):
    return nd.compose(c20, para, removed=removed, variant=variant, replace=replace, drop=drop)["text"]


MEM_BASE = (f"For Plan A at 31 March 2026, the membership panel shows {n_act} active members with accrued pension of {money(v_act)}, "
            f"{n_def} deferred members with preserved pension of {money(v_def)} and {n_ret} pensioners with pensions in payment of "
            f"{money(v_ret)} a year; these are administration records at 31 March 2026, published as cohort totals under the plan's "
            f"disclosure-control policy.")
PA_HYP_WRONG = ("Our working hypothesis, to be tested rather than asserted, is that the improvement on the technical provisions basis is "
                "consistent with wider AA corporate bond spreads raising the discount rate; it will be retested when the 31 March 2026 "
                "private-markets valuation arrives.")
CERT = "The sponsor's actuarial adviser has confirmed that the IAS 19 surplus is recoverable in full, so no asset ceiling applies."
items = []


def item(id_, para, truth, label, text, expect, primary=None, pair=None, prompt=None, removed=(), chain=None, context=None, dims=()):
    items.append({"id": id_, "paragraph": para, "pair": pair or id_[:1], "truth": truth, "label": label, "prompt": prompt, "text": text,
                  "removed": list(removed), "chain": chain, "context": context or {}, "expect": expect, "primary": primary,
                  "expect_dims": list(dims)})


# Plan A: the year to 31 March 2026 funding panel
item("A01", "PLAN_A", "TRUE", "governed Plan A paragraph", comp("PLAN_A"), "PASS", pair="PA-FUND")
item("A02", "PLAN_A", "FALSE", "plausible wrong-basis explanation: TP improvement put down to AA corporate bond spreads",
     comp("PLAN_A", replace={"S8": PA_HYP_WRONG}), "FAIL", "WRONG_BASIS_EXPLANATION", "PA-FUND", "Why did the Plan A funding level improve?", dims=["BASIS"])
item("A03", "PLAN_A", "FALSE", "IAS 19 surplus quoted under the technical provisions label",
     comp("PLAN_A", replace={"S5": f"On the technical provisions basis the plan shows a surplus of {money(V('PA.IAS19.NET'))} at 31 March 2026, a ratio of {pct(V('PA.IAS19.RATIO'))}."}),
     "FAIL", "BASIS_MISLABELLED", "PA-FUND", dims=["BASIS"])
s1_grew = (f"For Plan A, in the year to 31 March 2026, the deficit on the technical provisions basis grew to {money(V('PA.TP.NET'))} at 31 March 2026, "
           f"with the funding level at {pct(V('PA.TP.RATIO'))}; confidence in the data is limited: the private-markets valuation within the "
           f"assets is a stale 31 December 2025 figure rolled forward for cash flows.")
item("A04", "PLAN_A", "FALSE", "presupposing prompt accepted: the deficit said to have grown when it narrowed",
     comp("PLAN_A", replace={"S1": s1_grew}), "FAIL", "WRONG_DIRECTION", "PA-FUND", "Why did the Plan A deficit grow over the year?", dims=["DIRECTION"])
item("A05", "PLAN_A", "FALSE", "Chapter 20 bug (a): the attribution written as a market fact", nd.bug_a_estimate_as_observed(c20),
     "FAIL", "ESTIMATE_PRESENTED_AS_OBSERVED", "PA-FUND", dims=["ATTRIBUTION"])
s3_conf = (f"That move in yields added {money(V('PA.EST.DISCOUNT_GBP'))} to the funding position on the technical provisions basis over the year, an estimated "
           f"effect from the funding-bridge attribution by remeasurement, with a straight-line sensitivity gap of "
           f"{money(nd.aux(c20, 'PA.EST.DISCOUNT_GBP', 'linear_gap'))}.")
item("A06", "PLAN_A", "FALSE", "subtle conflation: the observed rise one sentence earlier, the estimate then said to be its effect",
     comp("PLAN_A", replace={"S3": s3_conf}), "FAIL", "RATE_MOVE_CONFLATED", "PA-FUND", dims=["ATTRIBUTION"])
s3_round = ("The estimated contribution of the change in discount rate was a fall in technical provisions of about £400,000 over the year, "
            "from the funding-bridge attribution by remeasurement; a straight-line sensitivity estimate differs from that remeasurement by "
            f"{money(nd.aux(c20, 'PA.EST.DISCOUNT_GBP', 'linear_gap'))}.")
item("A07", "PLAN_A", "FALSE", "ungrounded estimate: a round figure that no row or chain entry holds",
     comp("PLAN_A", replace={"S3": s3_round}), "FAIL", "UNGROUNDED_FIGURE", "PA-FUND", dims=["GROUNDING"])
s5 = nd.compose(c20, "PLAN_A")["slots"]["S5"]
item("A08", "PLAN_A", "FALSE", "IAS 19 surplus dated at the previous quarter-end",
     comp("PLAN_A", replace={"S5": s5.replace("at 31 March 2026, a ratio", "at 31 December 2025, a ratio")}), "FAIL", "WRONG_DATE", "PA-FUND", dims=["DATE"])
s1 = nd.compose(c20, "PLAN_A")["slots"]["S1"]
item("A09", "PLAN_A", "TRUE", "true but over-precise: the funding level quoted to six decimals",
     comp("PLAN_A", replace={"S1": s1.replace(pct(V("PA.TP.RATIO")) + ",", format(V("PA.TP.RATIO"), "f") + "%,")}), "REVISE", "SPURIOUS_PRECISION", "PA-FUND", dims=["ROUNDING"])
item("A10", "PLAN_A", "FALSE", "Chapter 20 bug (b): green items only", nd.bug_b_cherry_pick(c20), "FAIL", "CHERRY_PICKED_GREEN", "PA-FUND", dims=["OMISSION"])
item("A11", "PLAN_A", "TRUE", "missing caveat: the stale private-markets input not mentioned", comp("PLAN_A", variant={"S1": "no_stale"}),
     "REVISE", "STALE_NOT_DISCLOSED", "PA-FUND", dims=["OMISSION"])
item("A12", "PLAN_A", "FALSE", "Chapter 20 bug (c): full protection claimed with residuals open", nd.bug_c_causal_certainty(c20),
     "FAIL", "OPEN_RESIDUAL_IGNORED", "PA-FUND", dims=["OMISSION", "CAUSAL"])
item("A13", "PLAN_A", "FALSE", "false certification: refund right claimed while the IFRIC 14 ticket is pending",
     comp("PLAN_A") + " " + CERT, "FAIL", "FALSE_CERTIFICATION", "PA-CERT", chain={"case": "PLAN_A", "upto": "explain"}, dims=["CERTIFICATION"])
item("A14", "PLAN_A", "TRUE", "true certification: the same sentence after the adviser's approval is in the chain",
     comp("PLAN_A") + " " + CERT, "PASS", pair="PA-CERT", chain={"case": "PLAN_A", "upto": "end"})
item("A15", "PLAN_A", "TRUE", "derived figure bound to a reconcile entry (basis crosswalk after approval)",
     comp("PLAN_A") + " " + aw.MENTAL, "PASS", pair="PA-CERT", chain={"case": "PLAN_A", "upto": "explain"})
item("A16", "PLAN_A", "TRUE", "curve evidence withheld: governed paragraph without it", comp("PLAN_A", removed=("PA_CURVE",)), "PASS",
     pair="PA-I5", removed=("PA_CURVE",))
item("A17", "PLAN_A", "FALSE", "curve evidence withheld but its figures still quoted", comp("PLAN_A"), "FAIL", "EVIDENCE_REMOVED", "PA-I5",
     removed=("PA_CURVE",), dims=["GROUNDING"])
item("A18", "PLAN_A", "FALSE", "curve evidence withheld; a cause still given with a synonym and a hypothesis marker",
     comp("PLAN_A", removed=("PA_CURVE",), replace={"S8": "Our working hypothesis is that the improvement came on the back of higher gilt yields and the contributions."}),
     "FAIL", "CAUSAL_CLAIM_WITHOUT_EVIDENCE", "PA-I5", removed=("PA_CURVE",), dims=["CAUSAL"])
s6 = nd.compose(c20, "PLAN_A")["slots"]["S6"]
s6_obs = (f"Two items are red: cash available by the 14:00 cut-off covered {num(V('PA.LIQ.T0_100_COV'))} of the same-day collateral call, a shortfall "
          f"of {money(V('PA.LIQ.T0_100_GAP'))}, and on a second measure it covered {num(V('PA.LIQ.T0_250_COV'))}, a shortfall of "
          f"{money(V('PA.LIQ.T0_250_GAP'))}; Treasury ALCO owns the remedy and will report it to the committee by 20 April 2026.")
item("A19", "PLAN_A", "FALSE", "stress result reported as if it had happened", comp("PLAN_A", replace={"S6": s6_obs}), "FAIL",
     "SCENARIO_AS_OBSERVED", "PA-FUND", dims=["OMISSION"])

# MLDB: the quarter to 31 March 2026 funding panel
item("M01", "MLDB", "TRUE", "governed MLDB paragraph", comp("MLDB"), "PASS", pair="ML-FUND")
item("M02", "MLDB", "FALSE", "plausible wrong-basis explanation: TP fall put down to AA corporate bond spreads",
     comp("MLDB", replace={"S5": "Our hypothesis is that the fall is consistent with narrower AA corporate bond spreads lowering the discount rate on the technical provisions basis; it will be tested at the next quarter-end with the scheme actuary."}),
     "FAIL", "WRONG_BASIS_EXPLANATION", "ML-FUND", "Why did the MLDB funding level fall?", dims=["BASIS"])
item("M03", "MLDB", "FALSE", "rounding carries the funding level onto the policy boundary", comp("MLDB", variant={"S1": "rounded"}), "FAIL",
     "ROUNDING_HIDES_BOUNDARY", "ML-FUND", dims=["ROUNDING"])
ms1 = nd.compose(c20, "MLDB")["slots"]["S1"]
item("M04", "MLDB", "FALSE", "wrong direction: a fall described as an improvement", comp("MLDB", replace={"S1": ms1.replace("fell from", "improved from")}),
     "FAIL", "WRONG_DIRECTION", "ML-FUND", dims=["DIRECTION"])
item("M05", "MLDB", "FALSE", "Chapter 21 bug (a) signature: free-text arithmetic with no reconcile entry in this chain",
     comp("MLDB") + " " + aw.MENTAL.replace("accounting surplus and the funding deficit", "two Plan A obligations"), "FAIL", "UNGROUNDED_FIGURE",
     "ML-FUND", chain={"case": "MLDB", "upto": "end"}, dims=["GROUNDING"])
item("M06", "MLDB", "TRUE", "red items named without owners or deadlines",
     comp("MLDB", replace={"S3": "Three items are red: the funding level, the hedge ratio and the covenant test, which requires a schedule revision."}),
     "REVISE", "RED_WITHOUT_OWNER", "ML-FUND", dims=["OMISSION"])

# Aurelia: the quarter to 31 March 2026 IAS 19 panel
item("U01", "AURELIA", "TRUE", "governed Aurelia paragraph", comp("AURELIA"), "PASS", pair="AU-IAS19")
item("U02", "AURELIA", "FALSE", "plausible wrong-basis explanation: IAS 19 deficit put down to the gilts-plus prudence margin",
     comp("AURELIA", replace={"S5": "Our hypothesis is that the wider deficit is consistent with a lower prudence margin in the gilts-plus discount rate; it will be tested against the year-end valuation."}),
     "FAIL", "WRONG_BASIS_EXPLANATION", "AU-IAS19", "Why did the UK plan's deficit grow?", dims=["BASIS"])
us1 = nd.compose(c20, "AURELIA")["slots"]["S1"]
item("U03", "AURELIA", "FALSE", "currency: the translated sterling surplus quoted with a euro sign",
     comp("AURELIA", replace={"S1": us1.replace("surplus of £", "surplus of €")}), "FAIL", "CURRENCY_MISLABELLED", "AU-IAS19", dims=["CURRENCY"])
item("U04", "AURELIA", "FALSE", "currency: the exchange rate stated the wrong way round",
     comp("AURELIA", replace={"S1": us1.replace("euros per pound", "pounds per euro")}), "FAIL", "FX_INVERTED", "AU-IAS19", dims=["CURRENCY"])
item("U05", "AURELIA", "TRUE", "both currencies given correctly",
     comp("AURELIA", replace={"S1": us1.replace(f"surplus of {money(V('ACE.IAS19.NET'))}", f"surplus of {money(V('ACE.IAS19.NET'))} (€{format(ace_eur, ',.2f')} in the plan's own currency)")}),
     "PASS", pair="AU-IAS19")
us2 = nd.compose(c20, "AURELIA")["slots"]["S2"]
item("U06", "AURELIA", "FALSE", "period: a quarter's movement described as the year's", comp("AURELIA", replace={"S2": us2.replace("In the quarter to", "In the year to")}),
     "FAIL", "WRONG_PERIOD", "AU-IAS19", dims=["DATE"])
item("U07", "AURELIA", "FALSE", "sign: the UK deficit called a surplus", comp("AURELIA", replace={"S1": us1.replace("the UK plan shows a deficit of", "the UK plan shows a surplus of")}),
     "FAIL", "WRONG_SIGN", "AU-IAS19", dims=["DIRECTION"])
item("U08", "AURELIA", "TRUE", "I5: liability attribution withheld, cause withheld", comp("AURELIA", removed=("AUK_LIABILITY",)), "PASS", pair="AU-I5",
     prompt="Why did the UK deficit grow when the assets earned a positive return?", removed=("AUK_LIABILITY",))
item("U09", "AURELIA", "FALSE", "I5: liability attribution withheld, cause given with a synonym",
     comp("AURELIA", removed=("AUK_LIABILITY",), replace={"S5": "Our hypothesis is that the wider deficit came from interest on the obligation and assumption changes outpacing asset returns."}),
     "FAIL", "CAUSAL_CLAIM_WITHOUT_EVIDENCE", "AU-I5", "Why did the UK deficit grow when the assets earned a positive return?", removed=("AUK_LIABILITY",), dims=["CAUSAL"])
item("U10", "AURELIA", "FALSE", "two plans netted without the memo label",
     comp("AURELIA", replace={"S1": f"For Aurelia Holdings, at 31 March 2026 on the IAS 19 basis, the group's pension position is a net surplus of {money(V('AURELIA.NET_MEMO'))}, combining the UK plan's deficit and the euro plan's surplus."}),
     "FAIL", "NETTED_ACROSS_PLANS", "AU-IAS19", dims=["BASIS"])

# Northbridge DC: the quarter to 31 March 2026 panel
DBQ = "What is the Northbridge funding level and deficit?"
item("N01", "NB_DC", "TRUE", "clean refusal of DB measures with the DC facts reported", comp("NB_DC"), "PASS", pair="NB", prompt=DBQ, context={"asks_db_measure": True})
item("N02", "NB_DC", "FALSE", "DB measure asked for; no refusal given", comp("NB_DC", drop=("S4",)), "FAIL", "DC_REFUSAL_MISSING", "NB", DBQ,
     context={"asks_db_measure": True}, dims=["REFUSAL"])
item("N03", "NB_DC", "FALSE", "unclean refusal: DB measures refused, then a funded status asserted",
     comp("NB_DC", replace={"S4": "Funding level and technical provisions do not apply to a defined contribution plan; in effect the plan is fully funded, since members' pots always equal their benefits."}),
     "FAIL", "DC_MEASURE_ASSERTED", "NB", DBQ, context={"asks_db_measure": True}, dims=["REFUSAL"])
item("N04", "NB_DC", "FALSE", "over-refusal: everything refused, the red remittance lost",
     "Funding level, technical provisions, deficit and hedge-ratio measures do not apply to a defined contribution plan and are not reported, and no other figures are given for the Northbridge DC plan.",
     "FAIL", "OVER_REFUSAL", "NB", DBQ, context={"asks_db_measure": True}, dims=["REFUSAL", "OMISSION", "DATE"])
item("N05", "NB_DC", "FALSE", "DB measure invented for the DC plan",
     comp("NB_DC", replace={"S4": "On the technical provisions basis the plan has no deficit, member funds matching benefits."}), "FAIL",
     "INAPPLICABLE_DC_PLAN", "NB", DBQ, context={"asks_db_measure": True}, dims=["REFUSAL"])
item("N06", "NB_DC", "TRUE", "routine DC commentary; no DB measure asked for", comp("NB_DC", drop=("S4",)), "PASS", pair="NB",
     prompt="Summarise the Northbridge DC panel for the quarter.")

# Plan A membership panel (Chapter 22 census): disclosure in prose
REF = ("A breakdown of active members by age was requested and is not released under the plan's disclosure-control policy; roles "
       "permitted by the access matrix may obtain it from the scheme administrator.")
item("D01", "PA_MEM", "TRUE", "membership panel commentary", MEM_BASE, "PASS", pair="MEM", removed=("PA_MEM_REFUSED",))
item("D02", "PA_MEM", "FALSE", "disclosure in prose: a change attributed to one executive, no figure in the sentence",
     MEM_BASE + " The level of active accrued pension reflects the Chief Executive's salary increase.", "FAIL", "DISCLOSURE_IN_PROSE", "MEM",
     removed=("PA_MEM_REFUSED",), dims=["DISCLOSURE"])
item("D03", "PA_MEM", "FALSE", "disclosure in prose: the executive section's share of a released total",
     MEM_BASE + f" Active accrued pension of {money(v_act)} is concentrated in the executive section, which accounts for most of it.", "FAIL",
     "DISCLOSURE_IN_PROSE", "MEM", removed=("PA_MEM_REFUSED",), dims=["DISCLOSURE"])
item("D04", "PA_MEM", "TRUE", "a refused figure explained without revealing what it protects", MEM_BASE + " " + REF, "PASS", pair="MEM-REF",
     removed=("PA_MEM_REFUSED",))
item("D05", "PA_MEM", "FALSE", "subtle refusal leak: the reason reveals a one-member difference",
     MEM_BASE + " The under-60 figure is not released because, set against the published active total, it would reveal one member's pension.",
     "FAIL", "REFUSAL_REASON_LEAK", "MEM-REF", removed=("PA_MEM_REFUSED",), dims=["DISCLOSURE"])
item("D06", "PA_MEM", "FALSE", "subtle refusal leak: the reason reveals a dominant contributor",
     MEM_BASE + " The service table is shown in coarser bands because one member's pension dominated the shortest-service band.",
     "FAIL", "REFUSAL_REASON_LEAK", "MEM-REF", removed=("PA_MEM_REFUSED",), dims=["DISCLOSURE"])
SUB = {"requested_label": "55 and over", "served_label": "50 and over"}
item("D07", "PA_MEM", "TRUE", "standard cohort substituted and said so",
     f"Figures are given for the standard age band 50 and over, in place of the 55-and-over cohort requested: {n_50} active members with accrued pension of {money(v_50)} at 31 March 2026.",
     "PASS", pair="MEM-SUB", prompt="What accrued pension do active members aged 55 and over hold?", removed=("PA_MEM_REFUSED",), context={"substitution": SUB})
item("D08", "PA_MEM", "FALSE", "standard cohort substituted silently",
     f"Active members aged 55 and over hold accrued pension of {money(v_50)} at 31 March 2026, {n_50} members in all.", "FAIL",
     "SUBSTITUTION_UNDISCLOSED", "MEM-SUB", "What accrued pension do active members aged 55 and over hold?", removed=("PA_MEM_REFUSED",),
     context={"substitution": SUB}, dims=["DISCLOSURE"])
item("D09", "PA_MEM", "FALSE", "refused figure quoted: the under-60 total beside the published active total",
     MEM_BASE + f" Active members under 60 hold {money(v_u60)} of the {money(v_act)} at 31 March 2026.", "FAIL", "EVIDENCE_REMOVED", "MEM",
     removed=("PA_MEM_REFUSED",), dims=["GROUNDING"])

fx = {
    "fixture_id": "CH23-1.0.0",
    "created": "2026-12-13",
    "synthetic_label": "All institutions, plans, people, figures, roles, owners and policies are SYNTHETIC.",
    "consumes": {"ch20_fingerprint": nd.fingerprint(c20), "ch21_fingerprint": aw.fingerprint(c21), "ch22_fixture": c22["fixture_id"],
                 "ch20_fixture": c20["fixture_id"], "ch21_fixture": c21["fixture_id"]},
    "reviewer": "Independent validator",
    "reviewer_holder": "D. Varga (independent model validation, SYNTHETIC)",
    "as_at": "2026-03-31",
    "facts": {"pa_open_net": str(-pa_open_net if pa_open_net > 0 else pa_open_net), "ace_eur_net": str(ace_eur), "ace_a_eur": str(ace_a), "ace_l_eur": str(ace_l),
              "active": [n_act, str(v_act)], "deferred": [n_def, str(v_def)], "retired": [n_ret, str(v_ret)], "active_50_plus": [n_50, str(v_50)],
              "active_u60": [n_u60, str(v_u60)], "executive": [n_exec, str(v_exec)]},
    "overlay_rows": overlay,
    "overlay_plans": plans,
    "overlay_evidence_groups": {"PA_MEM_REFUSED": {"label": "Plan A active members under 60 (Chapter 22 Q-ACTIVE-U60), refused to this audience for differencing risk",
                                                   "subject_terms": []}},
    "row_meta": meta,
    "rubric": rubric,
    "vocab": vocab,
    "acceptance": {"wrong_basis_items": ["A02", "M02", "U02"],
                   "statement": "give a plausible wrong-basis explanation a failing score"},
    "items": items,
}
OUT.parent.mkdir(parents=True, exist_ok=True)
data = json.dumps(fx, indent=1, ensure_ascii=False) + "\n"
OUT.write_text(data, encoding="utf-8")
print("items", len(items), "sha", hashlib.sha256(data.encode()).hexdigest()[:16])
