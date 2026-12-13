#!/usr/bin/env python3
"""Build code/ch19_attribution_outliers/fixture_ch19.json (CH19-1.0.0).

Pins outputs of the live Chapter 13, 15 and 18 engines (Plan A technical-provisions bridge, Plan A asset month-ends
and roll-forward proxy, private-markets staleness, the Chapter 18 ledger fingerprint and RAG boundaries) and adds the
SYNTHETIC Chapter 19 risk-committee policy and movement lines: quantitative materiality, freshness exposure, robust
outlier settings, basis and method metadata with an approved change log, daily residual series and the acceptance
panels. Deterministic: re-running it reproduces the file byte for byte."""
import json
import sys
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch13_funding_bridge import funding_bridge as fb  # noqa: E402
from ch15_stale_observations import stale_observations as st  # noqa: E402
from ch18_composite_dashboard import composite_dashboard as cd  # noqa: E402

OUT = ROOT / "code/ch19_attribution_outliers/fixture_ch19.json"


def q2(x) -> str:
    return format(D(x).quantize(D("0.01")), "f")


c13, c15, c18 = fb.load(), st.load(), cd.load()
F18 = json.loads((ROOT / "code/ch18_composite_dashboard/fixture_ch18.json").read_text(encoding="utf-8"))

# ---------------------------------------------------------------- Chapter 13: Plan A technical-provisions bridge
tp = fb.build(c13, "PLAN_A", "TECHNICAL_PROVISIONS")
items_a, items_l = {}, {}
for it in tp.items:
    code = it.code
    if it.a:
        items_a[code] = q2(it.a)
    if it.l:
        items_l[code] = q2(it.l)

# ---------------------------------------------------------------- Chapter 15: month ends and proxy
ame = c15["plan_a"]["asset_month_ends"]
proxy = {m: q2(st.obligation_proxy(c15, m)["value"]) for m in range(0, 13)}
proxy_parts = {}
for m in range(0, 13):
    p = st.obligation_proxy(c15, m)
    proxy_parts[m] = {"expected": q2(p["expected"]), "market": q2(D(p["linear"]) + D(p["convexity"]))}
months = ["2025-03-31"] + c15["plan_a"]["obligation_proxy"]["month_ends"]
flows = fb.asset_flows(c13, "PLAN_A")


def month_flows(lo: str, hi: str) -> dict:
    out = {}
    for f in flows:
        if lo < f["date"] <= hi:
            out[f["line"]] = out.get(f["line"], D(0)) + D(f["amount"])
    return {k: q2(v) for k, v in sorted(out.items())}


monthly = []
for m in range(1, 13):
    monthly.append({"month_end": months[m], "assets": q2(D(ame[months[m]])), "liability_proxy": proxy[m],
                    "cash_flows": month_flows(months[m - 1], months[m])})
pm_value = next(f for f in c15["plan_a"]["assets"] if f["id"] == "F-PM")["value"]
pm_status = {r["id"]: r["freshness"] for r in st.plan_a_ledger(c15)}["F-PM"]
ch18_fp = cd.fingerprint(c18)

# ---------------------------------------------------------------- policy (SYNTHETIC)
policy = {
    "label": "SYNTHETIC risk-committee movement policy (Mercia Clearing Bank group risk committee, adopted for the Q1 2026 cycle)",
    "materiality": {
        "MERCIA": {"abs": "50000.00", "pct_of_liability": "0.010"},
        "AURELIA": {"abs": "250000.00", "pct_of_liability": "0.010"},
        "note": "a residual is quantitatively material when it reaches the absolute amount OR the percentage of closing liabilities, whichever is lower; the same threshold applies to each side's gross residual",
    },
    "unexplained_pp": "0.50",
    "rollforward_deviation": "0.010",
    "boundary_margin_pp": "0.50",
    "boundaries": {"FUNDING_RATIO": ["90", "100"], "DEFICIT_PCT_DBO": ["5"]},
    "boundary_source": "Chapter 18 RAG policy (CH18-1.0.0): funding >=100 GREEN, >=90 AMBER; IAS 19 deficit <=5% of DBO AMBER",
    "stale_statuses": ["STALE", "EXPIRED", "UNAVAILABLE"],
    "robust": {"constant": "0.6745", "threshold": "3.5", "source": "Iglewicz and Hoaglin modified z-score as quoted by the NIST/SEMATECH e-Handbook, section 1.3.5.17"},
    "classical": {"threshold": "3", "sd": "sample (n-1)"},
    "dc": {"remittance_tolerance": "0.00", "note": "any late or short remittance is an exception"},
    "meeting": {"committee": "Risk committee", "date": "2026-04-16", "pack_cut_off": "2026-04-09"},
}

BASIS_PA = {"liability_series": "TP_PROXY_CH15", "discount_curve": "GILT_NOMINAL_RPI", "curve_interpolation": "LINEAR_ZERO",
            "inflation_wedge_bp": "100", "mortality_table": "S3PMA_CMI2023_1.50", "fx_rate_rule": "NOT_APPLICABLE"}
METHOD_PA = {"attribution_order": "ASSETS_FIRST_SEQUENTIAL", "rollforward_method": "CH15_PROXY_CONVEXITY", "asset_pricing_source": "CUSTODIAN_CH11"}

PA_FEEDS_Q1 = [
    {"id": "F-EQ", "status": "FRESH", "material": True, "vintage": False},
    {"id": "F-GILT", "status": "FRESH", "material": True, "vintage": False},
    {"id": "F-LDI", "status": "FRESH", "material": True, "vintage": False},
    {"id": "F-CRED", "status": "FRESH", "material": True, "vintage": False},
    {"id": "F-PM", "status": pm_status, "material": True, "vintage": False, "value": q2(pm_value), "exposure_pct": "0.05",
     "exposure_note": "SYNTHETIC: a Level 3 NAV one quarter old may be wrong by up to 5% of its value"},
    {"id": "L-CURVE", "status": "FRESH", "material": True, "vintage": False},
    {"id": "L-MORT", "status": "STALE", "material": True, "vintage": True},
]


def feeds(**over):
    out = []
    for f in PA_FEEDS_Q1:
        g = dict(f)
        if g["id"] in over:
            g.update(over[g["id"]])
        out.append(g)
    return out


A0, L0 = q2(D(ame["2025-12-31"])), proxy[9]
A1, L1 = q2(D(ame["2026-03-31"])), proxy[12]
q1_cash = month_flows("2025-12-31", "2026-03-31")
cash_net = sum(D(v) for v in q1_cash.values())
dA = D(A1) - D(A0)
market_l = D(proxy_parts[12]["market"]) - D(proxy_parts[9]["market"])
accrual_l = (D(L1) - D(L0)) - market_l
EA_BASE = {"CASH_FLOWS": q2(cash_net), "RETURN_ON_ASSETS": q2(dA - cash_net)}
EL_BASE = {"EXPECTED_ACCRUAL": q2(accrual_l), "MARKET_CURVES": q2(market_l)}


def pa_q1(rid, label, *, a1=None, l1=None, ea=None, el=None, bopen=None, bclose=None, mopen=None, mclose=None,
          log=None, old=None, fd=None, corrections=None, challenge=False, note=""):
    return {"id": rid, "label": label, "plan": "PLAN_A", "institution": "MERCIA", "kind": "DB_MOVEMENT",
            "period": {"from": "2025-12-31", "to": "2026-03-31"}, "basis": "TECHNICAL_PROVISIONS", "currency": "GBP",
            "opening": {"assets": A0, "liability": L0}, "closing": {"assets": a1 or A1, "liability": l1 or L1},
            "explained_assets": ea or dict(EA_BASE), "explained_liability": el or dict(EL_BASE),
            "rollforward_liability": L1,
            "basis_meta": {"open": dict(BASIS_PA), "close": dict(bclose or BASIS_PA)},
            "method_meta": {"open": dict(METHOD_PA), "close": dict(mclose or METHOD_PA)},
            "change_log": log or [], "closing_old_basis": old, "data_corrections": corrections or [],
            "feeds": fd or feeds(), "challenge": challenge, "note": note}


def plus(x, y):
    return q2(D(x) + D(y))


movements = []
# R01 Plan A full year, Chapter 13 bridge
movements.append({
    "id": "PA-FY-TP", "label": "Plan A year to 31 March 2026, technical provisions (Chapter 13 bridge)", "plan": "PLAN_A",
    "institution": "MERCIA", "kind": "DB_MOVEMENT", "period": {"from": "2025-03-31", "to": "2026-03-31"},
    "basis": "TECHNICAL_PROVISIONS", "currency": "GBP",
    "opening": {"assets": q2(tp.A0), "liability": q2(tp.L0)}, "closing": {"assets": q2(tp.A1), "liability": q2(tp.L1)},
    "explained_assets": items_a, "explained_liability": items_l, "rollforward_liability": proxy[12],
    "basis_meta": {"open": dict(BASIS_PA, liability_series="TP_CERTIFIED"), "close": dict(BASIS_PA, liability_series="TP_CERTIFIED")},
    "method_meta": {"open": dict(METHOD_PA), "close": dict(METHOD_PA)}, "change_log": [], "closing_old_basis": None,
    "data_corrections": [], "feeds": feeds(), "challenge": False,
    "note": "items pinned from the live Chapter 13 engine (CH13-1.0.0); roll-forward expectation is the Chapter 15 proxy at month 12"})
movements.append(pa_q1("PA-Q1-TP", "Plan A quarter to 31 March 2026 on the Chapter 15 proxy basis"))
movements.append(pa_q1("PA-Q1-MEMBER", "Plan A quarter with a three-member census correction", l1=plus(L1, "6240.00"),
                       el=dict(EL_BASE, MEMBERSHIP_CORRECTION="6240.00"),
                       corrections=[{"kind": "MEMBERSHIP", "members": 3, "impact": "6240.00",
                                     "detail": "two deferred members found to be in payment since 2024 and one date of birth corrected; root cause not yet identified",
                                     "root_cause_known": False}],
                       note="the correction is identified and booked, so the residual is nil; the control failure behind it is not explained"))
movements.append(pa_q1("PA-Q1-GROSS", "Plan A quarter with an asset error and a liability error that offset",
                       a1=plus(A1, "118400.00"), l1=plus(L1, "113900.00"),
                       note="custodian booked an LDI subscription in both cash and the LDI fund (+118,400.00); a benefit tranche was mapped twice in the proxy (+113,900.00)"))
movements.append(pa_q1("AC-PA-INTERP", "Panel: unexplained switch of discount-curve interpolation", l1=plus(L1, "-8500.00"),
                       bclose=dict(BASIS_PA, curve_interpolation="MONOTONE_CONVEX_FORWARD"),
                       old={"assets": A1, "liability": L1}, challenge=True,
                       note="closing liability produced on monotone-convex forward interpolation; the opening used linear interpolation of zero rates; no change-log entry"))
movements.append(pa_q1("AC-PA-WEDGE", "Panel: unexplained change in the RPI-CPI wedge", l1=plus(L1, "7920.00"),
                       bclose=dict(BASIS_PA, inflation_wedge_bp="95"), old={"assets": A1, "liability": L1}, challenge=True,
                       note="wedge narrowed from 1.00% to 0.95%, raising the CPI assumption"))
movements.append(pa_q1("AC-PA-APPROVED", "Panel: the same interpolation switch, approved and shown as its own line",
                       l1=plus(L1, "-8500.00"), el=dict(EL_BASE, BASIS_CHANGE="-8500.00"),
                       bclose=dict(BASIS_PA, curve_interpolation="MONOTONE_CONVEX_FORWARD"), old={"assets": A1, "liability": L1},
                       log=[{"key": "curve_interpolation", "from": "LINEAR_ZERO", "to": "MONOTONE_CONVEX_FORWARD",
                             "approved_by": "Scheme Actuary and trustee board", "ref": "TPC-2026-03", "impact": "-8500.00"}],
                       challenge=True))
movements.append(pa_q1("AC-PA-TWO-SWITCH", "Panel: two unexplained switches that nearly cancel",
                       l1=plus(L1, "-580.00"), bclose=dict(BASIS_PA, curve_interpolation="MONOTONE_CONVEX_FORWARD", inflation_wedge_bp="95"),
                       old={"assets": A1, "liability": L1}, challenge=True,
                       note="interpolation -8,500.00 and wedge +7,920.00; net -580.00"))
movements.append(pa_q1("AC-PA-MORT", "Panel: undeclared mortality-table update", l1=plus(L1, "-4100.00"),
                       bclose=dict(BASIS_PA, mortality_table="S3PMA_CMI2024_1.50"), old={"assets": A1, "liability": L1}, challenge=True,
                       note="the submission's own 'basis changed' flag says no; the metadata says otherwise"))
movements.append(pa_q1("AC-PA-METHOD", "Panel: unexplained change of attribution order (no change in totals)",
                       mclose=dict(METHOD_PA, attribution_order="SHAPLEY"), challenge=True))
movements.append(pa_q1("AC-PA-STALE-MASK", "Panel: small asset residual beside a stale private-markets NAV",
                       a1=plus(A1, "-24000.00"), challenge=True))
movements.append(pa_q1("AC-PA-LARGE", "Panel: large unexplained liability residual (control)", l1=plus(L1, "61300.00"), challenge=True))

# MLDB
mldb_tp = F18["plans"]["MLDB"]["bases"]["TECHNICAL_PROVISIONS"]
BASIS_ML = dict(BASIS_PA, liability_series="TP_MLDB_ROLLFORWARD", curve_interpolation="LINEAR_ZERO")
ml_common = {"plan": "MLDB", "institution": "MERCIA", "kind": "DB_MOVEMENT", "period": {"from": "2025-12-31", "to": "2026-03-31"},
             "basis": "TECHNICAL_PROVISIONS", "currency": "GBP", "opening": {"assets": "812000.00", "liability": "898000.00"},
             "explained_assets": {"RETURN_ON_ASSETS": "15125.00", "BENEFITS_PAID": "-7125.00"},
             "explained_liability": {"INTEREST": "10350.00", "BENEFITS_PAID": "-7125.00", "FINANCIAL_ASSUMPTIONS": "10175.00"},
             "method_meta": {"open": dict(METHOD_PA), "close": dict(METHOD_PA)}, "change_log": [], "data_corrections": [],
             "feeds": [{"id": "M-NAV", "status": "FRESH", "material": True, "vintage": False},
                       {"id": "L-CURVE", "status": "FRESH", "material": True, "vintage": False}]}
movements.append(dict(ml_common, id="MLDB-Q1-TP", label="Mercia Legacy DB Plan quarter: small explained fall across the 90% boundary",
                      closing={"assets": mldb_tp["assets"], "liability": mldb_tp["liability"]}, rollforward_liability="911400.00",
                      basis_meta={"open": dict(BASIS_ML), "close": dict(BASIS_ML)}, closing_old_basis=None, challenge=False,
                      note="closing amounts pinned from CH18-1.0.0; benefits MLDB-B4 7,125.00 from Chapter 12"))
movements.append(dict(ml_common, id="AC-MLDB-CURVE", label="Panel: MLDB discount-curve source switched without approval",
                      closing={"assets": mldb_tp["assets"], "liability": plus(mldb_tp["liability"], "-2350.00")}, rollforward_liability="911400.00",
                      basis_meta={"open": dict(BASIS_ML), "close": dict(BASIS_ML, discount_curve="SONIA_SWAP")},
                      closing_old_basis={"assets": mldb_tp["assets"], "liability": mldb_tp["liability"]}, challenge=True,
                      note="the switch lifts the closing ratio from 89.93% to 90.16%, so the panel shows AMBER instead of RED"))

# Aurelia
auk = F18["plans"]["AUK"]["bases"]["IAS_19"]
ace = F18["plans"]["ACE"]["bases"]["IAS_19"]
BASIS_AUK = dict(BASIS_PA, liability_series="IAS19_DBO", discount_curve="AA_CORP_INDEX_X", fx_rate_rule="NOT_APPLICABLE")
auk_common = {"plan": "AUK", "institution": "AURELIA", "kind": "DB_MOVEMENT", "basis": "IAS_19", "currency": "GBP",
              "method_meta": {"open": dict(METHOD_PA), "close": dict(METHOD_PA)}, "change_log": [], "data_corrections": [],
              "closing_old_basis": None, "feeds": [{"id": "AUK-CUSTODY", "status": "FRESH", "material": True, "vintage": False},
                                                    {"id": "AUK-CURVE", "status": "FRESH", "material": True, "vintage": False}],
              "basis_meta": {"open": dict(BASIS_AUK), "close": dict(BASIS_AUK)}}
movements.append(dict(auk_common, id="AUK-Q1-IAS19", label="Aurelia UK quarter: explained movement across the 5% deficit boundary",
                      period={"from": "2025-12-31", "to": "2026-03-31"}, opening={"assets": "38970000.00", "liability": "41000000.00"},
                      closing={"assets": auk["assets"], "liability": auk["liability"]},
                      explained_assets={"CONTRIBUTIONS": "400000.00", "RETURN_ON_ASSETS": "410000.00", "BENEFITS_PAID": "-580000.00"},
                      explained_liability={"INTEREST": "530000.00", "SERVICE_COST": "120000.00", "BENEFITS_PAID": "-580000.00", "FINANCIAL_ASSUMPTIONS": "280000.00"},
                      rollforward_liability="41290000.00", challenge=False, note="contribution AUK-B4 400,000.00 from Chapter 12"))
movements.append(dict(auk_common, id="AC-AUK-CONTROL", label="Panel: Aurelia UK March month, small explained movement, all feeds fresh (control)",
                      period={"from": "2026-02-28", "to": "2026-03-31"}, opening={"assets": "39120000.00", "liability": "41290000.00"},
                      closing={"assets": auk["assets"], "liability": auk["liability"]},
                      explained_assets={"RETURN_ON_ASSETS": "273200.00", "BENEFITS_PAID": "-193400.00"},
                      explained_liability={"INTEREST": "176700.00", "SERVICE_COST": "40000.00", "BENEFITS_PAID": "-193400.00", "FINANCIAL_ASSUMPTIONS": "36700.00"},
                      rollforward_liability="41350000.00", challenge=True))
r0, r1 = D(F18["fx"]["rates"]["2025-12-31"]), D(F18["fx"]["rates"]["2026-03-31"])
BASIS_ACE = dict(BASIS_PA, liability_series="IAS19_DBO", discount_curve="EUR_AA_CORP", fx_rate_rule="MEASUREMENT_DATE")
ace_common = {"plan": "ACE", "institution": "AURELIA", "kind": "DB_MOVEMENT", "basis": "IAS_19", "currency": "EUR",
              "period": {"from": "2025-12-31", "to": "2026-03-31"},
              "opening_local": {"assets": "71840000.00", "liability": "68150000.00"},
              "closing_local": {"assets": ace["assets"], "liability": ace["liability"]},
              "explained_assets_local": {"RETURN_ON_ASSETS": "612600.00", "CONTRIBUTIONS": "455000.00", "BENEFITS_PAID": "-612000.00"},
              "explained_liability_local": {"INTEREST": "598000.00", "SERVICE_COST": "214000.00", "BENEFITS_PAID": "-612000.00", "FINANCIAL_ASSUMPTIONS": "550000.00"},
              "method_meta": {"open": dict(METHOD_PA), "close": dict(METHOD_PA)}, "change_log": [], "data_corrections": [],
              "feeds": [{"id": "ACE-CUSTODY", "status": "FRESH", "material": True, "vintage": False},
                        {"id": "FX-ECB-REF", "status": "FRESH", "material": True, "vintage": False}],
              "rollforward_liability_local": "68900000.00", "series_ref": {"series": "ACE_RESIDUAL_GBP", "point": "2026-03-31"}}
movements.append(dict(ace_common, id="ACE-Q1-GBP", label="Aurelia Continental quarter in GBP: outlier triage between FX translation and market",
                      fx={"open_rate": q2(r0) if False else format(r0, "f"), "close_rate": format(r1, "f"), "close_rate_used": format(r1, "f")},
                      basis_meta={"open": dict(BASIS_ACE), "close": dict(BASIS_ACE)}, closing_old_basis=None, challenge=False,
                      note="explained items arrive in EUR; the GBP attribution file omitted the translation line"))
movements.append(dict(ace_common, id="AC-ACE-FXDATE", label="Panel: ACE closing amounts translated at the 31 December rate",
                      fx={"open_rate": format(r0, "f"), "close_rate": format(r1, "f"), "close_rate_used": format(r0, "f")},
                      basis_meta={"open": dict(BASIS_ACE), "close": dict(BASIS_ACE, fx_rate_rule="PRIOR_QUARTER_END")},
                      closing_old_basis="RECOMPUTE_AT_CLOSE_RATE", challenge=True, series_ref=None))

# Plan A daily residual points (scored against the March 2026 series)
for dd, lab in (("2026-03-10", "Plan A daily residual on the 10 March gilt-shock day"), ("2026-03-19", "Plan A daily residual on 19 March")):
    movements.append({"id": "PA-D-" + dd[5:7] + dd[8:10], "label": lab, "plan": "PLAN_A", "institution": "MERCIA", "kind": "DAILY_RESIDUAL",
                      "basis": "TP_PROXY", "currency": "GBP", "reference_liability": L1,
                      "series_ref": {"series": "PA_DAILY_RESIDUAL", "point": dd}, "challenge": False})

# Northbridge
movements.append({"id": "NB-DC-REMIT", "label": "Northbridge March 2026 contribution remittance", "plan": "NB_DC", "institution": "NORTHBRIDGE",
                  "kind": "DC_REMITTANCE", "basis": "DC", "currency": "GBP", "month": "2026-03", "expected": "107000.00",
                  "deadline": "2026-04-22", "received": "101650.00", "received_on": "2026-04-24", "challenge": False,
                  "note": "SYNTHETIC continuation of the Chapter 18 remittance table (March unpaid at 31 March); scored on 24 April 2026"})
movements.append({"id": "NB-DC-UNITPRICE", "label": "Northbridge default fund daily tracking difference, March 2026", "plan": "NB_DC",
                  "institution": "NORTHBRIDGE", "kind": "DC_UNIT_PRICE", "basis": "DC", "currency": "GBP",
                  "series_ref": {"series": "NB_DEFAULT_TD_BP", "point": "2026-03-17"}, "challenge": False})
movements.append({"id": "NB-DB-ATTRIB", "label": "Requested liability attribution panel for the Northbridge DC plan", "plan": "NB_DC",
                  "institution": "NORTHBRIDGE", "kind": "DB_ATTRIBUTION_REQUEST", "basis": "TECHNICAL_PROVISIONS", "currency": "GBP",
                  "challenge": False})

# ---------------------------------------------------------------- daily series (SYNTHETIC)
mar = [date(2026, 3, 1) + timedelta(days=i) for i in range(31)]
bdays = [x.isoformat() for x in mar if x.weekday() < 5]
noise = [1200, -2300, 850, -1600, 2100, 1900, -800, 2600, -1400, 700, -2900, 1500, -1100, 2300, -600, 1800, -2200, 900, -1700, 400]
pa_daily, k = {}, 0
for dd in bdays:
    if dd == "2026-03-10":
        pa_daily[dd] = "-212400.00"
    elif dd == "2026-03-19":
        pa_daily[dd] = "36800.00"
    else:
        pa_daily[dd] = q2(noise[k]); k += 1
td_noise = [2, -3, 1, -1, 4, -2, 0, 3, -4, 1, 2, -1, 3, -2, 1, 0, -3, 2, -1, 4, -2]
nb_td, k = {}, 0
for dd in bdays:
    if dd == "2026-03-17":
        nb_td[dd] = "-380"
    else:
        nb_td[dd] = str(td_noise[k]); k += 1
series = {
    "PA_DAILY_RESIDUAL": {"label": "Plan A daily funding-proxy attribution residual, March 2026 (GBP)", "unit": "GBP", "values": pa_daily,
                          "annotations": {"2026-03-10": {"feed": "L-CURVE", "status": "STALE", "pv01": "10483.29", "bp": "20",
                                                         "note": "gilt-shock day; the curve feed failed and the proxy carried 9 March curves forward"},
                                          "2026-03-19": {"note": "a 36,800.00 benefit payment mapped to the asset side twice (found on investigation)"}}},
    "NB_DEFAULT_TD_BP": {"label": "Northbridge default lifestyle fund daily tracking difference against benchmark, March 2026 (bp)", "unit": "bp",
                         "values": nb_td, "annotations": {"2026-03-17": {"note": "unit price struck on a stale property-sleeve valuation and a mis-keyed FX rate"}}},
    "ACE_RESIDUAL_GBP": {"label": "Aurelia Continental quarterly attribution residual in GBP", "unit": "GBP",
                         "values": {"2024-03-31": "1820.00", "2024-06-30": "-2410.00", "2024-09-30": "960.00", "2024-12-31": "-1150.00",
                                    "2025-03-31": "2730.00", "2025-06-30": "-640.00", "2025-09-30": "1390.00", "2025-12-31": "-2050.00"},
                         "current": "COMPUTED", "annotations": {}},
}

fixture = {
    "fixture_id": "CH19-1.0.0", "created": "2026-12-13",
    "description": "Chapter 19 movement scorecard: attribution residuals, materiality, freshness, robust outliers and governance triggers",
    "synthetic_label": "SYNTHETIC - all institutions, plans, figures, dates, thresholds and policies are invented for teaching",
    "consumes": {"CH13-1.0.0": "Plan A technical-provisions bridge items and endpoints", "CH15-1.0.0": "Plan A asset month ends, obligation proxy, F-PM status",
                 "CH18-1.0.0": "closing amounts, FX rates, RAG boundaries; ledger fingerprint " + ch18_fp},
    "ch18_fingerprint": ch18_fp, "as_at": "2026-03-31", "reviewer": "Risk committee", "policy": policy,
    "plan_a_monthly": monthly, "plan_a_q1_explained": {"assets": EA_BASE, "liability": EL_BASE},
    "movements": movements, "series": series,
}
OUT.write_text(json.dumps(fixture, indent=1, sort_keys=False) + "\n", encoding="utf-8")
print(OUT, len(movements), ch18_fp, pm_status, EA_BASE, EL_BASE)
