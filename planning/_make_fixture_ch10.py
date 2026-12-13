#!/usr/bin/env python3
"""Build code/ch10_measurement_bases/fixture_ch10.json (CH10-1.0.0).

Consumes CH9-1.0.0 (curves, caps, wedge, per-member unit survival weights under DASHBOARD and SB1) and adds:
  - two-year setback (SB2) unit weights for Plan A, and SB1/SB2 weights for MLDB, produced from the live
    CH8-1.0.0 pipeline exactly as CH9 produced DASHBOARD and SB1;
  - five SYNTHETIC measurement bases on the common valuation date 31 March 2026;
  - purpose cards (purpose, question, owner, assumption setter, method, statutory frame, audience);
  - synthetic asset values on the same date;
  - the PPF A12-style expense scale (structure observed in a named source; applied as a teaching template).
Every spread, margin, loading and asset value here is SYNTHETIC and labelled so.
"""
import json
import sys
from decimal import localcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from ch08_mortality import mortality_engine as me  # noqa: E402
from ch09_curves import curve_grid as cg  # noqa: E402

fx8 = me.load_fixture()
fx9 = cg.load_fixture()
CTX = me.CTX


def unit_weights(h, b):
    u = dict(h)
    u["segments"] = {"S1": "1"}
    cf = me.member_cash_flows(u, fx8, b, b, "CUMULATIVE", True)
    with localcontext(CTX):
        return {str(py): str(+(r["member"] + r["spouse"])) for py, r in sorted(cf["rows"].items())}


sb1 = me.shocked_basis(fx8, "SB1")
sb2 = me.basis(fx8, "DASHBOARD", setback=2)
plan_a_sb2 = {h["member_token"]: unit_weights(h, sb2) for h in sorted(fx8["handoff"], key=lambda z: z["member_token"])}
mldb_extra = {h["member_token"]: {"SB1": unit_weights(h, sb1), "SB2": unit_weights(h, sb2)}
              for h in sorted(fx8["mldb_handoff"], key=lambda z: z["member_token"])}

# consistency: the SB1 weights rebuilt here must equal CH9's stored SB1 weights for Plan A
check = {h["member_token"]: unit_weights(h, sb1) for h in fx8["handoff"]}
for m in fx9["plan_a"]:
    assert check[m["member_token"]] == m["weights"]["SB1"], m["member_token"]

ref = cg.headline(fx9)
bt = {r["basis"]: r["pv"] for r in cg.bases_table(fx9)}

SYN = "SYNTHETIC (teaching value; not a market observation, regulator figure or insurer quote)"

cards = {
    "ACCOUNTING_IAS19": {
        "purpose_label": "ACCOUNTING", "short": "IAS 19 (sponsor accounts)",
        "question": "What defined benefit obligation does the sponsor recognise in its financial statements at its reporting date?",
        "owner": "Sponsor finance (Mercia Group Reporting), reviewed by the external auditor",
        "assumption_setter": "Sponsor's directors, on actuarial advice", "method": "projected unit credit; best-estimate (unbiased) demographic assumptions; discount rate from high-quality corporate bond yields (IAS 19 para 83)",
        "frame": "IAS 19 Employee Benefits (UK-adopted IFRS); US GAAP analogue ASC 715-30-35-43 (settlement rate)",
        "audience": "investors, auditor, ALCO capital planning", "cadence": "each reporting date",
        "not_for": "setting contributions; judging whether the plan can buy out"},
    "TECHNICAL_PROVISIONS": {
        "purpose_label": "FUNDING", "short": "Technical provisions (scheme funding)",
        "question": "What assets must the plan hold to meet the statutory funding objective, given the trustees' funding and investment strategy?",
        "owner": "Trustees of the plan; Scheme Actuary certifies the calculation",
        "assumption_setter": "Trustees, after taking the Scheme Actuary's advice (and agreement with the employer where required)",
        "method": "accrued benefits funding method; prudent economic and actuarial assumptions; discount rate prudently chosen (Scheme Funding Regulations 2005 reg. 5(4))",
        "frame": "Pensions Act 2004 s.222 (statutory funding objective); SI 2005/3377 reg. 5; TPR DB funding code (technical provisions module)",
        "audience": "trustees, employer, The Pensions Regulator", "cadence": "triennial valuation, with annual updates",
        "not_for": "the sponsor's balance sheet; the PPF levy; an insurer's price"},
    "LOW_DEPENDENCY": {
        "purpose_label": "FUNDING_LONG_TERM", "short": "Low dependency funding basis",
        "question": "How much would the plan need, invested in a low dependency allocation, to be expected to need no further employer contributions?",
        "owner": "Trustees (long-term objective in the statement of strategy); Scheme Actuary advises",
        "assumption_setter": "Trustees, on the Scheme Actuary's advice", "method": "accrued benefits; prudent mortality; discount rate risk-free plus a modest margin consistent with a low dependency investment allocation",
        "frame": "TPR DB funding code (low dependency funding basis module; valuations with effective dates on or after 22 September 2024)",
        "audience": "trustees, employer, The Pensions Regulator", "cadence": "each valuation (journey-plan end point)",
        "not_for": "the accounts; settlement"},
    "PPF_S179_SYN": {
        "purpose_label": "PROTECTION_LEVY", "short": "PPF s.179-style (synthetic)",
        "question": "Roughly what would it cost to secure PPF-level compensation, the quantity used for the risk-based levy?",
        "owner": "Scheme Actuary signs the s.179 valuation for the trustees; the PPF Board sets the assumptions guidance",
        "assumption_setter": "PPF Board guidance under s.179(4) (here: a SYNTHETIC teaching approximation, not the guidance)",
        "method": "PPF compensation (synthetic: 90% for non-pensioners, increases CPI capped at 2.5%) valued at a single gilt-plus rate with prudent mortality and an A12-shaped expense scale",
        "frame": "Pensions Act 2004 s.179; PPF Valuation Regulations 2005 reg. 6; PPF s.179 assumptions guidance (version depends on the effective date)",
        "audience": "PPF levy, trustees (protection context)", "cadence": "as prescribed for the levy",
        "not_for": "the accounts; scheme funding; an insurer's price"},
    "BUYOUT_SYN": {
        "purpose_label": "SETTLEMENT", "short": "Buyout / solvency (synthetic insurer pricing)",
        "question": "What premium might an insurer charge today to take on every benefit in full?",
        "owner": "Trustees decide whether to transact; the insurer prices; the Scheme Actuary advises on the estimate",
        "assumption_setter": "The insurer's pricing (here: a SYNTHETIC estimate, not a quote)",
        "method": "full scheme benefits; gilt curve less a synthetic pricing margin; tighter (two-year setback) mortality; proportional expense and profit loading",
        "frame": "insurer pricing under the PRA's Solvency UK regime (matching adjustment, CP19/23); ASOP No. 4 s.3.11 LDROM is the US low-default-risk disclosure analogue",
        "audience": "trustees, employer, insurer", "cadence": "on request (feasibility, quotation)",
        "not_for": "the accounts; the PPF levy"},
}

bases = {
    "ACCOUNTING_IAS19": {"curve": ["GBP_GILT_NOMINAL", "GBP_AA_SPREAD"], "margin": "0", "mortality": "DASHBOARD",
                         "benefits": {"non_pensioner_level": "1", "caps_override": {}, "label": "full scheme benefits"},
                         "expenses": {"kind": "NONE"}, "label": "teaching IAS 19-style basis: gilts plus SYNTHETIC AA spread; best-estimate mortality"},
    "TECHNICAL_PROVISIONS": {"curve": ["GBP_GILT_NOMINAL"], "margin": "3/400", "mortality": "SB1",
                             "benefits": {"non_pensioner_level": "1", "caps_override": {}, "label": "full scheme benefits"},
                             "expenses": {"kind": "NONE"}, "label": "teaching technical provisions: gilts + 0.75% (SYNTHETIC prudent margin, pre-relevant-date journey plan); one-year setback (prudent)"},
    "LOW_DEPENDENCY": {"curve": ["GBP_GILT_NOMINAL"], "margin": "1/200", "mortality": "SB1",
                       "benefits": {"non_pensioner_level": "1", "caps_override": {}, "label": "full scheme benefits"},
                       "expenses": {"kind": "NONE"}, "label": "teaching low dependency basis: gilts + 0.50% (SYNTHETIC modest margin); one-year setback"},
    "PPF_S179_SYN": {"curve": ["GBP_GILT_NOMINAL"], "margin": "3/1000", "mortality": "SB1",
                     "benefits": {"non_pensioner_level": "9/10", "caps_override": {"S2": {"cap": "1/40"}},
                                  "label": "SYNTHETIC PPF-style compensation: non-pensioners at 90%; every increasing segment CPI capped 2.5%, floor 0; no compensation cap modelled; pre-1997 split not modelled"},
                     "expenses": {"kind": "PPF_A12_SCALE"},
                     "label": "SYNTHETIC s.179-style teaching approximation: one gilt + 0.30% curve (the guidance uses several index yields); one-year setback; A12-shaped expenses"},
    "BUYOUT_SYN": {"curve": ["GBP_GILT_NOMINAL"], "margin": "-1/500", "mortality": "SB2",
                   "benefits": {"non_pensioner_level": "1", "caps_override": {}, "label": "full scheme benefits"},
                   "expenses": {"kind": "PROPORTIONAL", "rate": "1/40"},
                   "label": "SYNTHETIC insurer-style pricing: gilts - 0.20%; two-year setback; 2.5% expense and profit loading"},
}

fx = {
    "fixture_id": "CH10-1.0.0",
    "created": "2026-12-12",
    "description": "Five SYNTHETIC measurement bases on one valuation date (31 March 2026) applied to the CH9-1.0.0 cash flows and curves, with purpose cards, synthetic assets and the extra mortality weights (SB2; MLDB SB1/SB2) from the live CH8-1.0.0 pipeline.",
    "evidence_label": "derived under stated assumptions",
    "synthetic_label": SYN,
    "consumes": {"fixture": "CH9-1.0.0", "path": "code/ch09_curves/fixture_ch09.json", "valuation_date": "2026-03-31",
                 "reference": {"plan_a_pv_aa": str(ref["pv"]), "plan_a_pv_gilt": str(bt["GILT"]), "plan_a_pv_gilts_plus_50": str(bt["GILTS_PLUS_50"]),
                               "plan_a_pv01_aa": str(ref["pv01"]), "plan_a_ie01_aa": str(ref["ie01"])}},
    "valuation_date": "2026-03-31",
    "order": ["ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS", "LOW_DEPENDENCY", "PPF_S179_SYN", "BUYOUT_SYN"],
    "bases": bases,
    "purpose_cards": cards,
    "mortality_bases": {"DASHBOARD": "best estimate (CH8 dashboard basis: SYN-U26, LTR15, generational, spouse 1/2 x 80%)",
                        "SB1": "prudent: one-year age setback on member and spouse (CH8 shock SB1)",
                        "SB2": "insurer-style: two-year age setback on member and spouse (SYNTHETIC; built from the CH8 pipeline)"},
    "ppf_a12_scale": {"label": "structure observed in PPF s.179 assumptions guidance A12 (October 2026, effective for valuations on or after 30 November 2026), Part 5.2; applied here as a TEACHING TEMPLATE to a 31 March 2026 date, for which A12 would not apply",
                      "bands": [["0", "4000000", "1/20"], ["4000000", "20000000", "3/200"], ["20000000", "340000000", "1/125"]],
                      "wind_up_max": "3000000", "non_pensioner_per_member": "750",
                      "pensioner_age_bands": [[0, 60, "650"], [60, 70, "550"], [70, 80, "500"], [80, 200, "400"]],
                      "age_band_convention": "lower bound inclusive, upper bound exclusive (owner confirmation needed)"},
    "assets": {"PLAN_A": {"value": "4650000", "currency": "GBP", "label": "SYNTHETIC market value of Plan A assets at 31 March 2026 (custodian statement, bid basis); the same asset figure is used on every basis"},
               "MLDB": {"value": "820000", "currency": "GBP", "label": "SYNTHETIC market value of the five-member MLDB teaching extract at 31 March 2026"}},
    "weights_extra": {"plan_a": {"SB2": plan_a_sb2}, "mldb": mldb_extra},
    "bridge_order": ["curve", "mortality", "benefits", "expenses"],
    "scalar_bug": {"calibrated_on": "PLAN_A", "from": "ACCOUNTING_IAS19", "to": "BUYOUT_SYN",
                   "label": "planted bug (c): one buyout/IAS 19 multiplier calibrated on Plan A and reused elsewhere"},
    "aurelia_rule": "AUK (GBP, UK trust) may be shown on UK statutory bases; ACE (EUR) has no Pensions Act 2004 Part 3 technical provisions and no PPF s.179 valuation; a group crosswalk never adds GBP and EUR",
    "northbridge_rule": "NB-DC is a defined contribution plan: no measurement basis applies; member pots are valued at unit prices",
}
out = ROOT / "code" / "ch10_measurement_bases" / "fixture_ch10.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(fx, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print("wrote", out, out.stat().st_size)
