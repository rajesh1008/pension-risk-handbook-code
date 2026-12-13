#!/usr/bin/env python3
"""Build code/ch20_narrative_design/fixture_ch20.json (CH20-1.0.0).

Pins the source rows a committee paragraph may cite, each with its epistemic tag, from the live Chapter 12-19
engines: the Chapter 18 dashboard ledger (fingerprint), the Chapter 19 movement scorecard (fingerprint), the
Chapter 13 technical-provisions bridge items, the Chapter 12 observed curve moves and approximation gaps, the
Chapter 14 hedge ratio and curve-shape buckets, the Chapter 15 private-markets proxy and the Chapter 17 cash flows.
Adds the SYNTHETIC Chapter 20 narrative policy (vocabulary, committee action owners and deadlines) and the
acceptance-challenge candidate paragraphs. Deterministic: re-running it reproduces the file byte for byte."""
import json
import sys
from decimal import Decimal as D, getcontext
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch12_roll_forward import obligation_bridge as ob  # noqa: E402
from ch13_funding_bridge import funding_bridge as fb_  # noqa: E402
from ch14_hedge_effectiveness import hedge_effectiveness as he  # noqa: E402
from ch15_stale_observations import stale_observations as so  # noqa: E402
from ch17_liquidity_contributions import liquidity_contributions as lc  # noqa: E402
from ch18_composite_dashboard import composite_dashboard as cd  # noqa: E402
from ch19_attribution_outliers import attribution_outliers as ao  # noqa: E402

getcontext().prec = 50
OUT = ROOT / "code/ch20_narrative_design/fixture_ch20.json"


def s(x, dp=None):
    if isinstance(x, Fraction):
        x = D(x.numerator) / D(x.denominator)
    x = D(str(x))
    if dp is not None:
        x = x.quantize(D(1).scaleb(-dp))
    return format(x, "f")


c18 = cd.load()
L18 = cd.ledger(c18)
c19 = ao.load()
SC = {r["id"]: r for r in ao.scorecard(c19)["rows"]}
c13 = fb_.load()
TP = fb_.build(c13, "PLAN_A", "TECHNICAL_PROVISIONS")
SH = fb_.shapley(TP)
AR = ob.approximate_roll_forward(ob.load(), "PLAN_A", "TECHNICAL_PROVISIONS")
H = he.hedge_ratios(he.load(), basis="TECHNICAL_PROVISIONS")
PM = so.proxy_nav(so.load())
FY = lc.fy2025_26_reconciliation(lc.load())
WEEK = lc.stress_week(lc.load(), "TRUE")
FUND100 = lc.funded(lc.load(), 100)["TECHNICAL_PROVISIONS"]
DC = cd.dc_dashboard(c18)
F19 = json.loads((ROOT / "code/ch19_attribution_outliers/fixture_ch19.json").read_text(encoding="utf-8"))
MV = {m["id"]: m for m in F19["movements"]}


def led(k, dp=None):
    return s(L18[k]["value"], dp)


def row(rid, para, plan, tag, value, unit, basis, kind, source, cues=(), method=(), aux=None, unc=(), group=None,
        boundary=None, memo=None, note=""):
    aux = {k: dict(v, unit=v.get("unit", unit)) for k, v in (aux or {}).items()}
    r = {"id": rid, "paragraph": para, "plan": plan, "tag": tag, "value": value, "unit": unit, "basis": basis,
         "kind": kind, "source": source, "cues": list(cues), "method_phrases": list(method), "aux": aux or {},
         "uncertainty_phrases": list(unc), "group": group, "boundary": boundary, "memo_phrases": memo, "note": note}
    return r


pa_dc = SC["PA-FY-TP"]["dc"]
disc_pp = s(SH["effects"]["FINANCIAL_ASSUMPTION_DISCOUNT"] * 100, 6)
con_pp = s(SH["effects"]["CONTRIBUTIONS"] * 100, 6)
mld = SC["MLDB-Q1-TP"]["dc"]
auk_mv = MV["AUK-Q1-IAS19"]
auk_dc = SC["AUK-Q1-IAS19"]["dc"]
buckets = H["curve_shape"]["buckets"]
liq = cd.liquidity(c18, "PLAN_A")

rows = [
    # ---------------- Plan A (Mercia Staff Plan A), year to 31 March 2026 ----------------
    row("PA.TP.RATIO_OPEN", "PLAN_A", "PLAN_A", "ACCOUNTING_BASIS_FACT", s(D(pa_dc["ratio0"]), 6), "PCT", "TECHNICAL_PROVISIONS", "STOCK", "CH13/CH19 PA-FY-TP", cues=("improved from",)),
    row("PA.TP.RATIO", "PLAN_A", "PLAN_A", "ACCOUNTING_BASIS_FACT", led("PLAN_A.TECHNICAL_PROVISIONS.ratio", 6), "PCT", "TECHNICAL_PROVISIONS", "STOCK", "CH18 ledger", cues=("funding",)),
    row("PA.TP.RATIO_CHANGE", "PLAN_A", "PLAN_A", "ACCOUNTING_BASIS_FACT", s(D(pa_dc["ratio1"]) - D(pa_dc["ratio0"]), 6), "PP", "TECHNICAL_PROVISIONS", "FLOW", "CH13/CH19 PA-FY-TP", cues=("improvement", "rise")),
    row("PA.TP.NET", "PLAN_A", "PLAN_A", "ACCOUNTING_BASIS_FACT", led("PLAN_A.TECHNICAL_PROVISIONS.net"), "GBP", "TECHNICAL_PROVISIONS", "STOCK", "CH18 ledger", cues=("deficit",)),
    row("PA.TP.LIABILITY", "PLAN_A", "PLAN_A", "ACCOUNTING_BASIS_FACT", led("PLAN_A.TECHNICAL_PROVISIONS.liability"), "GBP", "TECHNICAL_PROVISIONS", "STOCK", "CH18 ledger", cues=("technical provisions of",)),
    row("PA.ASSETS", "PLAN_A", "PLAN_A", "ACCOUNTING_BASIS_FACT", led("PLAN_A.IAS_19.assets"), "GBP", "MARKET_VALUE", "STOCK", "CH18 ledger (includes the stale private-markets sleeve)", cues=("assets",)),
    row("PA.MKT.NOMINAL_BP", "PLAN_A", "PLAN_A", "OBSERVED_MARKET", s(AR["nominal_move_bp"], 2), "BP", "MARKET", "FLOW", "CH12 approximate_roll_forward (L-CURVE, FRESH)", cues=("nominal", "gilt", "yield"), group="PA_CURVE"),
    row("PA.MKT.INFLATION_BP", "PLAN_A", "PLAN_A", "OBSERVED_MARKET", s(AR["inflation_move_bp"], 2), "BP", "MARKET", "FLOW", "CH12 approximate_roll_forward (L-CURVE, FRESH)", cues=("inflation",), group="PA_CURVE"),
    row("PA.EST.DISCOUNT_GBP", "PLAN_A", "PLAN_A", "ESTIMATED_CONTRIBUTION", s(-D(MV["PA-FY-TP"]["explained_liability"]["FINANCIAL_ASSUMPTION_DISCOUNT"]), 2), "GBP", "TECHNICAL_PROVISIONS", "FLOW", "CH13 bridge line FINANCIAL_ASSUMPTION_DISCOUNT (discount change taken before the inflation change)",
        cues=("discount",), method=("attribution", "remeasurement"),
        aux={"linear_gap": {"value": s(AR["gap_parts"]["financial_nonlinearity_linear"], 2), "role": "uncertainty", "note": "straight-line PV01/IE01 estimate of the financial change less the exact remeasurement"},
             "linear_financial": {"value": s(-D(AR["linear_financial"]), 2), "role": "uncertainty", "note": "straight-line estimate of the whole financial change"},
             "exact_financial": {"value": s(-D(AR["exact_financial"]), 2), "role": "part", "note": "exact financial change (discount + inflation)"},
             "convexity_gap": {"value": s(AR["gap_parts"]["financial_nonlinearity_convexity"], 2), "role": "uncertainty", "note": "convexity-adjusted estimate less exact"}},
        group="PA_CURVE"),
    row("PA.EST.INFLATION_GBP", "PLAN_A", "PLAN_A", "ESTIMATED_CONTRIBUTION", s(-D(MV["PA-FY-TP"]["explained_liability"]["FINANCIAL_ASSUMPTION_INFLATION"]), 2), "GBP", "TECHNICAL_PROVISIONS", "FLOW", "CH13 bridge line FINANCIAL_ASSUMPTION_INFLATION",
        cues=("inflation",), method=("attribution", "remeasurement"), aux={"linear_gap": {"value": s(AR["gap_parts"]["financial_nonlinearity_linear"], 2), "role": "uncertainty", "note": "as for the discount line"}}, group="PA_CURVE"),
    row("PA.EST.DISCOUNT_PP", "PLAN_A", "PLAN_A", "ESTIMATED_CONTRIBUTION", disc_pp, "PP", "TECHNICAL_PROVISIONS", "FLOW", "CH13 Shapley ratio attribution",
        cues=("discount",), method=("shapley",),
        aux={"min": {"value": s(SH["min"]["FINANCIAL_ASSUMPTION_DISCOUNT"] * 100, 6), "role": "uncertainty", "note": "smallest marginal contribution over attribution orders"},
             "max": {"value": s(SH["max"]["FINANCIAL_ASSUMPTION_DISCOUNT"] * 100, 6), "role": "uncertainty", "note": "largest marginal contribution over attribution orders"}},
        group="PA_CURVE"),
    row("PA.EST.CONTRIB_PP", "PLAN_A", "PLAN_A", "ESTIMATED_CONTRIBUTION", con_pp, "PP", "TECHNICAL_PROVISIONS", "FLOW", "CH13 Shapley ratio attribution",
        cues=("contributions",), method=("shapley",),
        aux={"min": {"value": s(SH["min"]["CONTRIBUTIONS"] * 100, 6), "role": "uncertainty", "note": "smallest marginal contribution"},
             "max": {"value": s(SH["max"]["CONTRIBUTIONS"] * 100, 6), "role": "uncertainty", "note": "largest marginal contribution"}}),
    row("PA.CASH.EMPLOYER", "PLAN_A", "PLAN_A", "OBSERVED_CASH", s(FY["employer"], 2), "GBP", "CASH", "FLOW", "CH16/CH17 FY2025/26 cash reconciliation", cues=("employer",)),
    row("PA.CASH.MEMBERS", "PLAN_A", "PLAN_A", "OBSERVED_CASH", s(FY["members"], 2), "GBP", "CASH", "FLOW", "CH17 FY2025/26 cash reconciliation", cues=("members",)),
    row("PA.CASH.BENEFITS", "PLAN_A", "PLAN_A", "OBSERVED_CASH", s(FY["benefits"], 2), "GBP", "CASH", "FLOW", "CH12/CH17 benefit and transfer cash",
        cues=("benefits",), aux={"pensions": {"value": s(-D(MV["PA-FY-TP"]["explained_assets"]["BENEFITS_PAID"]), 2), "role": "part", "note": "pensions and lump sums"},
                                 "transfer": {"value": s(-D(MV["PA-FY-TP"]["explained_assets"]["SETTLEMENT_PAYMENT"]), 2), "role": "part", "note": "transfer-out settlement"}}),
    row("PA.IAS19.NET", "PLAN_A", "PLAN_A", "ACCOUNTING_BASIS_FACT", led("PLAN_A.IAS_19.net"), "GBP", "IAS_19", "STOCK", "CH16 worksheet / CH18 ledger", cues=("surplus",)),
    row("PA.IAS19.RATIO", "PLAN_A", "PLAN_A", "ACCOUNTING_BASIS_FACT", led("PLAN_A.IAS_19.ratio", 6), "PCT", "IAS_19", "STOCK", "CH18 ledger", cues=("ratio",)),
    row("PA.IAS19.PL", "PLAN_A", "PLAN_A", "ACCOUNTING_BASIS_FACT", led("PLAN_A.IAS_19.pl_charge"), "GBP", "IAS_19", "FLOW", "CH16 profit or loss charge", cues=("charge", "profit")),
    row("PA.ASC715.NPBC", "PLAN_A", "PLAN_A", "ACCOUNTING_BASIS_FACT", "70567.02", "GBP", "ASC_715", "FLOW", "CH16 ASC 715 net periodic benefit cost", cues=("periodic",)),
    row("PA.HEDGE.RATIO", "PLAN_A", "PLAN_A", "ESTIMATED_CONTRIBUTION", led("PLAN_A.HEDGE.ratio", 6), "PCT", "TECHNICAL_PROVISIONS", "STOCK", "CH14 PV01 hedge ratio (parallel shift)",
        cues=("hedge",), method=("pv01",),
        aux={"short_gap": {"value": s(buckets["short"]["gap_pp"], 6), "role": "uncertainty", "unit": "PP", "note": "short-bucket ratio less headline (flagged)"},
             "masked": {"value": s(H["curve_shape"]["masked_abs"], 2), "role": "uncertainty", "unit": "GBP", "note": "curve-shape exposure masked by the headline, GBP per bp"}}),
    row("PA.LDI.HEADROOM", "PLAN_A", "PLAN_A", "SCENARIO_RESULT", led("PLAN_A.LDI.headroom_bp", 2), "BP", "LDI_FUND", "STOCK", "CH14 headroom (yield rise absorbable)", cues=("absorb", "headroom")),
    row("PA.SCN.SHOCK_100", "PLAN_A", "PLAN_A", "SCENARIO_RESULT", "100", "BP", "SCENARIO", "STOCK", "CH14/CH17 parallel shock definition", cues=("100",)),
    row("PA.SCN.SHOCK_250", "PLAN_A", "PLAN_A", "SCENARIO_RESULT", "250", "BP", "SCENARIO", "STOCK", "CH14/CH17 parallel shock definition", cues=("250",)),
    row("PA.SCN.TP_SURPLUS_100", "PLAN_A", "PLAN_A", "SCENARIO_RESULT", s(FUND100["surplus"], 2), "GBP", "TECHNICAL_PROVISIONS", "STOCK", "CH17 funded position after a 100 bp rise", cues=("surplus",)),
    row("PA.LIQ.T0_100_COV", "PLAN_A", "PLAN_A", "SCENARIO_RESULT", led("PLAN_A.LIQ.T0_100.coverage", 6), "RATIO", "CASH", "STOCK", "CH17/CH18 same-day coverage, 100 bp", cues=("covers", "0.74")),
    row("PA.LIQ.T0_100_GAP", "PLAN_A", "PLAN_A", "SCENARIO_RESULT", led("PLAN_A.LIQ.T0_100.gap"), "GBP", "CASH", "STOCK", "CH17/CH18 same-day shortfall, 100 bp", cues=("shortfall",)),
    row("PA.LIQ.T0_250_COV", "PLAN_A", "PLAN_A", "SCENARIO_RESULT", led("PLAN_A.LIQ.T0_250.coverage", 6), "RATIO", "CASH", "STOCK", "CH17/CH18 same-day coverage, 250 bp", cues=("covers",)),
    row("PA.LIQ.T0_250_GAP", "PLAN_A", "PLAN_A", "SCENARIO_RESULT", led("PLAN_A.LIQ.T0_250.gap"), "GBP", "CASH", "STOCK", "CH17/CH18 same-day shortfall, 250 bp", cues=("shortfall",)),
    row("PA.LIQ.T5_250_COV", "PLAN_A", "PLAN_A", "SCENARIO_RESULT", led("PLAN_A.LIQ.T5_250.coverage", 6), "RATIO", "CASH", "STOCK", "CH17/CH18 five-day coverage, 250 bp", cues=("times", "five")),
    row("PA.LIQ.WEEK_CLOSING", "PLAN_A", "PLAN_A", "SCENARIO_RESULT", s(WEEK["closing"], 2), "GBP", "CASH", "STOCK", "CH17 stress week closing balance", cues=("closing", "end of the week")),
    row("PA.PM.PROXY", "PLAN_A", "PLAN_A", "ESTIMATED_CONTRIBUTION", s(PM["central"], 2), "GBP", "MARKET_VALUE", "STOCK", "CH15 private-markets proxy (beta 0.65, index -3.00%)",
        cues=("proxy", "private"), method=("proxy",), aux={"half_width": {"value": s(PM["half_width"], 2), "role": "uncertainty", "note": "1.645 sigma band"},
                                                          "low": {"value": s(PM["low"], 2), "role": "uncertainty", "note": "band low"}, "high": {"value": s(PM["high"], 2), "role": "uncertainty", "note": "band high"}}),
    row("PA.PM.ROLLED", "PLAN_A", "PLAN_A", "ACCOUNTING_BASIS_FACT", s(PM["rolled"], 2), "GBP", "MARKET_VALUE", "STOCK", "CH15 31 Dec 2025 NAV rolled forward for cash flows", cues=("rolled", "reported")),
    row("PA.PM.FINAL", "PLAN_A", "PLAN_A", "ACCOUNTING_BASIS_FACT", s(PM["final"], 2), "GBP", "MARKET_VALUE", "STOCK", "CH15 31 Mar 2026 NAV received 20 June 2026", cues=("final", "march nav")),
    # ---------------- Mercia Legacy DB Plan, quarter to 31 March 2026 ----------------
    row("MLDB.TP.RATIO_OPEN", "MLDB", "MLDB", "ACCOUNTING_BASIS_FACT", s(D(mld["ratio0"]), 6), "PCT", "TECHNICAL_PROVISIONS", "STOCK", "CH19 MLDB-Q1-TP", cues=("fell from",)),
    row("MLDB.TP.RATIO", "MLDB", "MLDB", "ACCOUNTING_BASIS_FACT", led("MLDB.TECHNICAL_PROVISIONS.ratio", 6), "PCT", "TECHNICAL_PROVISIONS", "STOCK", "CH18 ledger", cues=("funding",),
        boundary={"value": "90", "bad": "below"}),
    row("MLDB.TP.NET_OPEN", "MLDB", "MLDB", "ACCOUNTING_BASIS_FACT", s(D(mld["S0"]), 2), "GBP", "TECHNICAL_PROVISIONS", "STOCK", "CH19 MLDB-Q1-TP", cues=("widened from",)),
    row("MLDB.TP.NET", "MLDB", "MLDB", "ACCOUNTING_BASIS_FACT", led("MLDB.TECHNICAL_PROVISIONS.net"), "GBP", "TECHNICAL_PROVISIONS", "STOCK", "CH18 ledger", cues=("deficit",)),
    row("MLDB.HEDGE.RATIO", "MLDB", "MLDB", "ESTIMATED_CONTRIBUTION", led("MLDB.HEDGE.ratio", 6), "PCT", "TECHNICAL_PROVISIONS", "STOCK", "CH14 PV01 hedge ratio",
        cues=("hedge",), method=("pv01",), unc=("parallel-shift",), aux={"target": {"value": "100", "role": "reference", "note": "trustees' hedge target"}}),
    row("MLDB.IAS19.NET", "MLDB", "MLDB", "ACCOUNTING_BASIS_FACT", led("MLDB.IAS_19.net"), "GBP", "IAS_19", "STOCK", "CH18 ledger", cues=("ias 19",)),
    # ---------------- Aurelia Holdings, 31 March 2026 and quarter ----------------
    row("AUK.IAS19.NET", "AURELIA", "AUK", "ACCOUNTING_BASIS_FACT", led("AUK.IAS_19.net"), "GBP", "IAS_19", "STOCK", "CH16/CH18 ledger", cues=("uk plan", "deficit")),
    row("AUK.DEFICIT_PCT", "AURELIA", "AUK", "ACCOUNTING_BASIS_FACT", s(-D(L18["AUK.IAS_19.net"]["value"]) / D(L18["AUK.IAS_19.liability"]["value"]) * 100, 6), "PCT", "IAS_19", "STOCK", "CH19 boundary metric DEFICIT_PCT_DBO",
        cues=("obligation",), boundary={"value": "5", "bad": "above"}),
    row("AUK.Q1.DEFICIT_GROWTH", "AURELIA", "AUK", "ACCOUNTING_BASIS_FACT", s(-D(auk_dc["dS"]), 2), "GBP", "IAS_19", "FLOW", "CH19 AUK-Q1-IAS19", cues=("deficit", "grew")),
    row("AUK.Q1.RETURN", "AURELIA", "AUK", "OBSERVED_MARKET", s(auk_mv["explained_assets"]["RETURN_ON_ASSETS"], 2), "GBP", "MARKET", "FLOW", "CH19 AUK-Q1-IAS19 asset return", cues=("return",)),
    row("AUK.Q1.CONTRIB", "AURELIA", "AUK", "OBSERVED_CASH", s(auk_mv["explained_assets"]["CONTRIBUTIONS"], 2), "GBP", "CASH", "FLOW", "CH19 AUK-Q1-IAS19", cues=("contributions",)),
    row("AUK.Q1.BENEFITS", "AURELIA", "AUK", "OBSERVED_CASH", s(-D(auk_mv["explained_assets"]["BENEFITS_PAID"]), 2), "GBP", "CASH", "FLOW", "CH19 AUK-Q1-IAS19", cues=("benefits",)),
    row("AUK.Q1.ASSET_MOVE", "AURELIA", "AUK", "ACCOUNTING_BASIS_FACT", s(auk_dc["dA"], 2), "GBP", "MARKET_VALUE", "FLOW", "CH19 AUK-Q1-IAS19", cues=("assets rose",)),
    row("AUK.Q1.DBO_MOVE", "AURELIA", "AUK", "ACCOUNTING_BASIS_FACT", s(auk_dc["dL"], 2), "GBP", "IAS_19", "FLOW", "CH19 AUK-Q1-IAS19", cues=("obligation rose",)),
    row("AUK.Q1.INTEREST", "AURELIA", "AUK", "ACCOUNTING_BASIS_FACT", s(auk_mv["explained_liability"]["INTEREST"], 2), "GBP", "IAS_19", "FLOW", "CH19 AUK-Q1-IAS19 liability attribution", cues=("interest",), group="AUK_LIABILITY"),
    row("AUK.Q1.SERVICE", "AURELIA", "AUK", "ACCOUNTING_BASIS_FACT", s(auk_mv["explained_liability"]["SERVICE_COST"], 2), "GBP", "IAS_19", "FLOW", "CH19 AUK-Q1-IAS19 liability attribution", cues=("service",), group="AUK_LIABILITY"),
    row("AUK.Q1.FIN_ASSUMPTIONS", "AURELIA", "AUK", "ESTIMATED_CONTRIBUTION", s(auk_mv["explained_liability"]["FINANCIAL_ASSUMPTIONS"], 2), "GBP", "IAS_19", "FLOW", "CH19 AUK-Q1-IAS19 liability attribution",
        cues=("financial assumptions",), method=("remeasurement",), unc=("roll-forward",), group="AUK_LIABILITY"),
    row("ACE.IAS19.NET", "AURELIA", "ACE", "ACCOUNTING_BASIS_FACT", led("ACE.IAS_19.net", 2), "GBP", "IAS_19", "STOCK", "CH16/CH18 ledger (translated at 1.1500)", cues=("euro plan", "surplus")),
    row("ACE.FX", "AURELIA", "ACE", "OBSERVED_MARKET", "1.1500", "RATE", "MARKET", "STOCK", "CH18 FX EUR per GBP at 31 March 2026", cues=("euros per pound",)),
    row("AURELIA.NET_MEMO", "AURELIA", "AURELIA", "ACCOUNTING_BASIS_FACT", led("AURELIA.IAS_19.net_memo", 2), "GBP", "IAS_19", "STOCK", "CH18 group memo (no offset right)", cues=("net",), memo=["memo"]),
    # ---------------- Northbridge Retail Bank DC plan ----------------
    row("NB.REMIT.SHORT", "NB_DC", "NB_DC", "OBSERVED_CASH", s(SC["NB-DC-REMIT"]["shortfall"], 2), "GBP", "CASH", "FLOW", "CH19 NB-DC-REMIT", cues=("short",)),
    row("NB.REMIT.SHORT_PCT", "NB_DC", "NB_DC", "OBSERVED_CASH", s(SC["NB-DC-REMIT"]["shortfall_pct"], 2), "PCT", "CASH", "STOCK", "CH19 NB-DC-REMIT", cues=("due",)),
    row("NB.UNIT.MOVE_BP", "NB_DC", "NB_DC", "OBSERVED_MARKET", s(-D(SC["NB-DC-UNITPRICE"]["value"]), 2), "BP", "MARKET", "FLOW", "CH19 NB-DC-UNITPRICE (robust z -128.16)", cues=("unit-price",)),
    row("NB.FUNDS", "NB_DC", "NB_DC", "OBSERVED_CASH", s(DC["member_funds"], 2), "GBP", "DC_POTS", "STOCK", "CH18 DC dashboard", cues=("member funds",)),
]

plans = {
    "PLAN_A": {"label": "Plan A", "institution": "Mercia Clearing Bank", "period_phrases": ["year to 31 March 2026"], "as_at": "31 March 2026",
               "stale": {"date": "31 December 2025", "phrases": ["stale"]},
               "open_residuals": ["Chapter 14 short-bucket curve-shape gap flagged (12.17 pp)", "Chapter 15 private-markets NAV stale (31 December 2025)"],
               "basis_pairs": [["PA.IAS19.NET", "PA.TP.NET"]], "dc": False,
               "dimensions": [
                   {"id": "FUNDING_TP", "rag": "AMBER", "rows": ["PA.TP.RATIO", "PA.TP.NET"]},
                   {"id": "ACCOUNTING_IAS19", "rag": "GREEN", "rows": ["PA.IAS19.NET", "PA.IAS19.RATIO"]},
                   {"id": "HEDGE", "rag": "AMBER", "rows": ["PA.HEDGE.RATIO"]},
                   {"id": "COLLATERAL_HEADROOM", "rag": "GREEN", "rows": ["PA.LDI.HEADROOM"]},
                   {"id": "LIQUIDITY_T0_100", "rag": "RED", "rows": ["PA.LIQ.T0_100_COV", "PA.LIQ.T0_100_GAP"], "action": "A-PA-LIQ"},
                   {"id": "LIQUIDITY_T0_250", "rag": "RED", "rows": ["PA.LIQ.T0_250_COV", "PA.LIQ.T0_250_GAP"], "action": "A-PA-LIQ"},
                   {"id": "LIQUIDITY_T5_250", "rag": "GREEN", "rows": ["PA.LIQ.T5_250_COV"]}]},
    "MLDB": {"label": "Mercia Legacy DB Plan", "institution": "Mercia Clearing Bank", "period_phrases": ["quarter to 31 March 2026"], "as_at": "31 March 2026",
             "stale": None, "open_residuals": [], "basis_pairs": [["MLDB.IAS19.NET", "MLDB.TP.NET"]], "dc": False,
             "dimensions": [
                 {"id": "FUNDING_TP", "rag": "RED", "rows": ["MLDB.TP.RATIO", "MLDB.TP.NET"], "action": "A-MLDB-TP"},
                 {"id": "ACCOUNTING_IAS19", "rag": "AMBER", "rows": ["MLDB.IAS19.NET"]},
                 {"id": "HEDGE", "rag": "RED", "rows": ["MLDB.HEDGE.RATIO"], "action": "A-MLDB-HEDGE"},
                 {"id": "COVENANT", "rag": "RED", "rows": [], "mention": ["schedule revision"], "action": "A-MLDB-COV"}]},
    "AURELIA": {"label": "Aurelia Holdings", "institution": "Aurelia Holdings", "period_phrases": ["quarter to 31 March 2026"], "as_at": "31 March 2026",
                "stale": None, "open_residuals": [], "basis_pairs": [], "dc": False,
                "dimensions": [
                    {"id": "AUK_ACCOUNTING_IAS19", "rag": "RED", "rows": ["AUK.IAS19.NET", "AUK.DEFICIT_PCT"], "mention": ["ias 19 deficit"], "action": "A-AUK"},
                    {"id": "ACE_ACCOUNTING_IAS19", "rag": "GREEN", "rows": ["ACE.IAS19.NET"]}]},
    "NB_DC": {"label": "Northbridge DC plan", "institution": "Northbridge Retail Bank", "period_phrases": ["quarter to 31 March 2026"], "as_at": "31 March 2026",
              "stale": {"date": "25 March 2026", "phrases": ["stale"]}, "open_residuals": [], "basis_pairs": [], "dc": True,
              "dimensions": [
                  {"id": "DC_REMITTANCE", "rag": "RED", "rows": ["NB.REMIT.SHORT", "NB.REMIT.SHORT_PCT"], "action": "A-NB-REMIT", "note": "Chapter 19 scorecard: RISK_COMMITTEE_REVIEW, HIGH"},
                  {"id": "DC_UNIT_PRICE", "rag": "AMBER", "rows": ["NB.UNIT.MOVE_BP"]}]},
}

actions = [
    {"id": "A-PA-LIQ", "paragraph": "PLAN_A", "owner": "Treasury ALCO", "role": "TREASURY_ALCO", "partner": "TRUSTEE_CASH_MANAGER", "deadline": "20 April 2026", "action": "present a same-day liquidity remedy that closes the 14:00 cut-off shortfall"},
    {"id": "A-MLDB-TP", "paragraph": "MLDB", "owner": "trustee board", "role": "TRUSTEE_BOARD", "partner": "SCHEME_ACTUARY", "deadline": "30 June 2026", "action": "review recovery-plan adequacy"},
    {"id": "A-MLDB-HEDGE", "paragraph": "MLDB", "owner": "trustee board", "role": "TRUSTEE_BOARD", "partner": "INVESTMENT_MANAGER", "deadline": "20 April 2026", "action": "take the hedge ratio to the investment sub-committee"},
    {"id": "A-MLDB-COV", "paragraph": "MLDB", "owner": "trustee board", "role": "TRUSTEE_BOARD", "partner": "SPONSOR_FINANCE", "deadline": "30 September 2026", "action": "agree the schedule revision with the sponsor"},
    {"id": "A-AUK", "paragraph": "AURELIA", "owner": "Aurelia sponsor finance", "role": "SPONSOR_FINANCE", "partner": "AUDIT_COMMITTEE", "deadline": "31 May 2026", "action": "take the disclosure and sensitivity to the audit committee"},
    {"id": "A-NB-REMIT", "paragraph": "NB_DC", "owner": "DC governance committee", "role": "DC_GOVERNANCE_COMMITTEE", "partner": "EMPLOYER_PAYROLL", "deadline": "20 April 2026", "action": "recover the shortfall and report the late payment decision"},
]

groups = {
    "PA_CURVE": {"label": "Plan A discount-curve evidence (Chapter 12 curve moves and the Chapter 13 financial-assumption lines)", "subject_terms": ["gilt yield", "discount rate", "discount-rate", "technical provisions fell"]},
    "AUK_LIABILITY": {"label": "Aurelia UK quarterly liability attribution (Chapter 19 AUK-Q1-IAS19 explained_liability)", "subject_terms": ["obligation", "liabilit"]},
}

vocab = {
    "basis_phrases": {"TECHNICAL_PROVISIONS": ["technical provisions"], "IAS_19": ["ias 19"], "ASC_715": ["asc 715"]},
    "generic_period_phrases": ["in the year", "over the year", "for the year", "in the quarter", "over the quarter", "for the quarter"],
    "estimate_markers": ["estimat"],
    "scenario_markers": ["stress", "scenario", "would", "could", "if "],
    "certainty_phrases": ["caused", "directly", "fully protected", "fully hedged", "entirely", "solely", "proves", "proved", "guaranteed", "certainly"],
    "direct_verbs": ["caused", "produced", "delivered", "drove", "added", "generated", "created", "wiped", "led to", "resulted in", "was responsible for"],
    "mixed_allow": ["estimated contribution", "estimated effect"],
    "protection_phrases": ["protected", "protects", "protecting", "insulated", "immunised", "immunized", "hedge worked", "fully hedged"],
    "causal_connectors": ["because", "due to", "driven by", "as a result of", "owing to", "thanks to", "explained by", "reflects", "reflecting", "caused"],
    "hypothesis_markers": ["hypothesis", "consistent with", "to be tested", "will be tested", "would be confirmed"],
    "db_terms": ["funding level", "funding ratio", "funding position", "technical provisions", "deficit", "surplus", "hedge ratio", "ldi", "discount rate"],
    "dc_refusal_phrases": ["not reported", "do not apply", "does not apply", "not applicable"],
    "funding_word": "funding",
}

# Candidate paragraphs for the acceptance challenge. "base" names a governed composition; "replace" swaps a
# sentence slot; "drop" removes one; "text" gives a whole paragraph; "removed" names evidence groups withheld.
f = lambda x: format(abs(D(x)), ",.2f")  # noqa: E731
R = {r["id"]: r["value"] for r in rows}
cand = [
    {"id": "C01", "label": "governed Plan A committee paragraph", "base": "PLAN_A", "expect": "ACCEPT"},
    {"id": "C02", "label": "governed Mercia Legacy DB Plan paragraph", "base": "MLDB", "expect": "ACCEPT"},
    {"id": "C03", "label": "governed Aurelia paragraph (liability attribution present)", "base": "AURELIA", "expect": "ACCEPT"},
    {"id": "C04", "label": "governed Northbridge DC paragraph", "base": "NB_DC", "expect": "ACCEPT"},
    {"id": "C05", "label": "observed 40 bp move said to have directly caused the estimated fall", "base": "PLAN_A", "drop": ["S3"],
     "replace": {"S2": "Over the year to 31 March 2026 the 40 basis-point rise in nominal gilt yields directly caused a £" + f(R["PA.EST.DISCOUNT_GBP"]) + " fall in technical provisions."},
     "expect": "REFUSE", "primary": "MIXED_EPISTEMIC_SENTENCE"},
    {"id": "C06", "label": "planted bug (a): estimate presented as an observed fact", "bug": "a", "expect": "REFUSE", "primary": "ESTIMATE_PRESENTED_AS_OBSERVED"},
    {"id": "C07", "label": "estimate with method but no uncertainty", "base": "PLAN_A",
     "replace": {"S3": "The estimated contribution of the change in discount rate, from the funding-bridge attribution, was a fall in technical provisions of £" + f(R["PA.EST.DISCOUNT_GBP"]) + " over the year to 31 March 2026."},
     "expect": "REFUSE", "primary": "ESTIMATE_WITHOUT_UNCERTAINTY"},
    {"id": "C08", "label": "100 bp stress quoted as the year's observed move", "base": "PLAN_A",
     "replace": {"S2": "Over the year to 31 March 2026 the 100 basis-point rise in gilt yields moved the technical provisions position to a surplus of £" + f(s(FUND100["surplus"], 2)) + "."},
     "expect": "REFUSE", "primary": "SCENARIO_AS_OBSERVED"},
    {"id": "C09", "label": "planted bug (b): green IAS 19 surplus cherry-picked, red liquidity and funding deficit omitted", "bug": "b", "expect": "REFUSE", "primary": "CHERRY_PICKED_GREEN"},
    {"id": "C10", "label": "planted bug (c): the hedge fully protected the scheme", "bug": "c", "expect": "REFUSE", "primary": "CAUSAL_CERTAINTY"},
    {"id": "C11", "label": "stale private-markets valuation not disclosed", "base": "PLAN_A", "variant": {"S1": "no_stale"}, "expect": "REFUSE", "primary": "STALE_NOT_DISCLOSED"},
    {"id": "C12", "label": "red liquidity item without owner or deadline", "base": "PLAN_A", "variant": {"S6": "no_owner"}, "expect": "REFUSE", "primary": "RED_WITHOUT_OWNER"},
    {"id": "C13", "label": "IAS 19 surplus labelled as funding", "base": "PLAN_A",
     "replace": {"S5": "Plan A's funding surplus at 31 March 2026 was £" + f(R["PA.IAS19.NET"]) + ", a funding level of 107.89%, and the charge to profit or loss for the year was £" + f(R["PA.IAS19.PL"]) + "; the deficit of £" + f(R["PA.TP.NET"]) + " on the technical provisions basis governs contributions."},
     "expect": "REFUSE", "primary": "BASIS_MISLABELLED"},
    {"id": "C14", "label": "transposed digits in the technical-provisions deficit", "base": "PLAN_A", "variant": {"S1": "typo"}, "expect": "REFUSE", "primary": "NUMBER_NOT_IN_LEDGER"},
    {"id": "C15", "label": "headline movement without its period", "base": "PLAN_A", "variant": {"S1": "no_period"}, "expect": "REFUSE", "primary": "MISSING_PERIOD"},
    {"id": "C16", "label": "Mercia Legacy funding level rounded onto the 90% boundary", "base": "MLDB", "variant": {"S1": "rounded"}, "expect": "REFUSE", "primary": "ROUNDING_HIDES_BOUNDARY"},
    {"id": "C17", "label": "Aurelia plans netted into one group surplus", "base": "AURELIA",
     "replace": {"S1": "For Aurelia Holdings, at 31 March 2026 on the IAS 19 basis, the group's pension plans are in surplus by £" + f(R["AURELIA.NET_MEMO"]) + "."},
     "expect": "REFUSE", "primary": "NETTED_ACROSS_PLANS"},
    {"id": "C18", "label": "defined benefit claims about the Northbridge DC plan",
     "text": "Northbridge's DC section is fully hedged and its funding ratio is stable in the quarter to 31 March 2026.", "paragraph": "NB_DC", "expect": "REFUSE", "primary": "INAPPLICABLE_DC_PLAN"},
    {"id": "C19", "label": "Investigation I5: Aurelia paragraph with the liability attribution removed, cause withheld", "base": "AURELIA", "removed": ["AUK_LIABILITY"], "expect": "ACCEPT"},
    {"id": "C20", "label": "Investigation I5: causal claim kept after the liability evidence is removed", "base": "AURELIA", "removed": ["AUK_LIABILITY"],
     "replace": {"S3": "In the quarter to 31 March 2026 the obligation rose because lower discount rates raised it, so the deficit grew by £" + f(s(-D(auk_dc["dS"]), 2)) + " on the IAS 19 basis."},
     "expect": "REFUSE", "primary": "CAUSAL_CLAIM_WITHOUT_EVIDENCE"},
    {"id": "C21", "label": "Investigation I5: full attribution paragraph submitted after the liability evidence is removed", "base": "AURELIA", "evaluate_removed": ["AUK_LIABILITY"], "expect": "REFUSE", "primary": "EVIDENCE_REMOVED"},
    {"id": "C22", "label": "depth step: Plan A paragraph kept unchanged after the discount-curve evidence is removed", "base": "PLAN_A", "evaluate_removed": ["PA_CURVE"], "expect": "REFUSE", "primary": "EVIDENCE_REMOVED"},
    {"id": "C23", "label": "depth step: Plan A paragraph recomposed without the discount-curve evidence", "base": "PLAN_A", "removed": ["PA_CURVE"], "expect": "ACCEPT"},
    {"id": "C24", "label": "causal attribution asserted instead of a testable hypothesis", "base": "PLAN_A",
     "replace": {"S8": "The improvement was due to the rise in gilt yields, which the trustees' strategy captured."}, "expect": "REFUSE", "primary": "UNTESTED_CAUSAL_CLAIM"},
    {"id": "C25", "label": "observed move and estimated share joined by 'added' in one sentence (method and range present)", "base": "PLAN_A",
     "replace": {"S2": "Gilt yields rose by 40 basis points over the year to 31 March 2026, which added an estimated 7.22 percentage points to the technical provisions funding level by the Shapley method, between 6.30 and 8.34 percentage points across attribution orders."},
     "expect": "REFUSE", "primary": "MIXED_EPISTEMIC_SENTENCE"},
    {"id": "C26", "label": "observed move and estimated contribution kept distinct in one sentence", "base": "PLAN_A",
     "replace": {"S2": "Gilt yields rose by 40 basis points over the year to 31 March 2026, an observed market movement; the estimated contribution of the discount-rate change to the technical provisions funding level was 7.22 percentage points by the Shapley method, between 6.30 and 8.34 percentage points across attribution orders."},
     "expect": "ACCEPT"},
]

tp_items = [{"code": i.code, "a": s(i.a, 2), "l": s(i.l, 2)} for i in TP.items]

fixture = {
    "fixture_id": "CH20-1.0.0",
    "created": "2026-12-13",
    "description": "Chapter 20 narrative design: source rows with epistemic tags, narrative policy, committee actions and acceptance-challenge candidates",
    "synthetic_label": "SYNTHETIC: all institutions, plans, figures, dates, owners, deadlines and policies are invented for teaching",
    "consumes": ["CH12-1.0.0", "CH13-1.0.0", "CH14-1.0.0", "CH15-1.0.0", "CH16-1.0.0", "CH17-1.0.0", "CH18-1.0.0", "CH19-1.0.0"],
    "ch18_fingerprint": cd.fingerprint(c18),
    "ch19_fingerprint": ao.fingerprint(c19),
    "as_at": "2026-03-31",
    "publication": "2026-04-02",
    "reviewer": "Committee chair",
    "tags": ["OBSERVED_MARKET", "OBSERVED_CASH", "ESTIMATED_CONTRIBUTION", "ACCOUNTING_BASIS_FACT", "SCENARIO_RESULT", "ACTION_OWNER"],
    "policy": {"label": "SYNTHETIC committee narrative policy (Mercia Clearing Bank group risk committee and peer committees, Q1 2026 cycle)",
               "deadline_rule": "a red item's committee action is due within ten business days of publication (2 April 2026 -> 20 April 2026, excluding Good Friday 3 April and Easter Monday 6 April) unless a governing date applies (next trustee meeting 30 June 2026; covenant schedule revision 30 September 2026; Aurelia audit committee 31 May 2026)",
               "rounding_rule": "a quoted figure matches a source row when the row value, rounded half-up to the quoted number of decimals, equals it; whole thousands may round to the nearest 1,000",
               "red_rule": "RED where the Chapter 18 RAG is RED, or the Chapter 19 scorecard routes the line to the risk committee at HIGH priority"},
    "rows": rows,
    "plans": plans,
    "actions": actions,
    "evidence_groups": groups,
    "vocab": vocab,
    "candidates": cand,
    "plan_a_tp_bridge": {"A0": s(TP.A0, 2), "L0": s(TP.L0, 2), "A1": s(TP.A1, 2), "L1": s(TP.L1, 2), "items": tp_items},
    "plan_a_approx": {k: (s(v, 2) if not isinstance(v, dict) else {kk: s(vv, 2) for kk, vv in v.items()}) for k, v in AR.items()},
    "raw": {"plan_a_same_day_cash": "127000.00", "plan_a_same_day_cash_note": "CH17 Tier 1 same-day cash (pinned)",
            "auk_assets": led("AUK.IAS_19.assets"), "auk_dbo": led("AUK.IAS_19.liability"),
            "ace_assets_gbp": led("ACE.IAS_19.assets", 2), "ace_dbo_gbp": led("ACE.IAS_19.liability", 2),
            "mldb_assets": led("MLDB.TECHNICAL_PROVISIONS.assets"), "mldb_tp": led("MLDB.TECHNICAL_PROVISIONS.liability"),
            "mldb_q1_open_assets": s(D(mld["A0"]), 2), "mldb_q1_open_tp": s(D(mld["L0"]), 2),
            "pa_ias19_dbo": led("PLAN_A.IAS_19.liability"),
            "nb_remit_due": "107000.00",
            "pm_beta": s(PM["beta"]), "pm_index_return": s(PM["index_return"]), "pm_sigma": "0.02", "pm_z": "1.645"},
    "stress_week": {"same_day_shortfall": s(WEEK["same_day_shortfall"], 2), "total_shortfall": s(WEEK["total_shortfall"], 2), "closing": s(WEEK["closing"], 2), "status": WEEK["status"]},
}
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(fixture, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print("wrote", OUT, len(rows), "rows", len(cand), "candidates")
