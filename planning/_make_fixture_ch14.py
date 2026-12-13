#!/usr/bin/env python3
"""Build code/ch14_hedge_effectiveness/fixture_ch14.json (CH14-1.0.0). Deterministic: re-running reproduces the file.

Everything here is SYNTHETIC teaching data: instrument splits, tenors, swap spreads, repo amounts, fund buffer
policy, liquidity waterfall, hedge policy, Aurelia bucket sensitivities and the MLDB hedge sleeve. Amounts that
tie to earlier chapters are copied from them and checked by the tests (Ch 10 liabilities, Ch 11 asset classes,
Ch 13 bridge lines).
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "code/ch14_hedge_effectiveness/fixture_ch14.json"


def build() -> dict:
    return {
        "fixture_id": "CH14-1.0.0",
        "created": "2026-12-12",
        "description": "SYNTHETIC hedge-effectiveness data for Chapter 14: Plan A's gilt, LDI and credit sleeves decomposed into "
                       "zero-coupon teaching instruments; a leveraged pooled LDI fund with a buffer policy; candidate hedges; "
                       "MLDB, Aurelia (GBP and EUR) and Northbridge (DC).",
        "evidence_label": "derived under stated assumptions",
        "synthetic_label": "SYNTHETIC (teaching instruments, spreads, leverage, buffers and shocks; no manager, custodian or market data)",
        "valuation_date": "2026-03-31",
        "consumes": {
            "ch09": {"fixture": "CH9-1.0.0", "path": "code/ch09_curves/fixture_ch09.json"},
            "ch10": {"fixture": "CH10-1.0.0", "path": "code/ch10_measurement_bases/fixture_ch10.json",
                     "liabilities": {"PLAN_A/ACCOUNTING_IAS19": "4309847.59", "PLAN_A/TECHNICAL_PROVISIONS": "4784238.86",
                                     "MLDB/ACCOUNTING_IAS19": "846647.12", "MLDB/TECHNICAL_PROVISIONS": "911833.76"}},
            "ch11": {"fixture": "CH11-1.0.0", "path": "code/ch11_asset_data/fixture_ch11.json",
                     "categories": {"EQUITIES": "1200000.00", "GILTS": "1020000", "LDI": "820000", "CREDIT": "945600",
                                    "PRIVATE": "542000", "CASH_ACCRUED": "140050", "PENDING": "-20000", "OTHER_NET": "2350"},
                     "total": "4650000.00"},
            "ch13": {"fixture": "CH13-1.0.0", "path": "code/ch13_funding_bridge/fixture_ch13.json",
                     "lines": {"ACCOUNTING_IAS19": {"FINANCIAL_ASSUMPTION_DISCOUNT": "-336201.48", "FINANCIAL_ASSUMPTION_INFLATION": "-13525.40"},
                               "TECHNICAL_PROVISIONS": {"FINANCIAL_ASSUMPTION_DISCOUNT": "-396033.21", "FINANCIAL_ASSUMPTION_INFLATION": "-15704.82"}},
                     "actual_return": "231406.00", "assets_opening": "4176894.00"},
        },
        "conventions": {
            "instruments": "every hedge instrument is a zero-coupon teaching instrument at a Chapter 9 node tenor, so its key-rate PV01 sits at one node (real gilts pay coupons; a coupon gilt is a bundle of these)",
            "nominal_shift": "a nominal shift moves the gilt spot nodes; the AA credit curve and the swap curve are built on the gilt curve and move with it; the liability curve on each basis moves with it",
            "spread_shift": "a credit-spread shift moves only the AA spread: it moves corporate bonds and the IAS 19 obligation, not gilts, swaps or technical provisions",
            "swap_shift": "a swap-spread shift moves only the swap curve over gilts",
            "inflation_shift": "an inflation shift moves the RPI breakeven nodes; index-linked gilts are RPI-linked, the obligation's increases follow the Chapter 9 CPI forwards with LPI caps",
            "swap_valuation": "receiver swap = fixed leg (zero-coupon, notional sized from its stated fixed-leg present value on the swap curve) less a floating leg treated as rate-insensitive; value 0 at 31 March 2026",
            "repo": "repo borrowing is short-dated and treated as rate-insensitive (SYNTHETIC simplification)",
            "pv01": "PV01 = (V(-1bp) - V(+1bp)) / 2, symmetric; IE01 = (V(+1bp inflation) - V(-1bp inflation)) / 2; CS01 likewise on the AA spread",
            "buckets": "short: nodes 1-10y; mid: 15y (Chapter 9 'belly'); long: 20-50y",
            "hedge_ratio_total": "asset PV01 / liability PV01",
            "hedge_ratio_funded": "asset PV01 / (liability PV01 x assets / liability) = total ratio / funding ratio",
            "precision": "Decimal, Chapter 9 context (50 significant digits, half up); money displayed to the penny",
        },
        "buckets": {"short": [1, 10], "mid": [11, 19], "long": [20, 50]},
        "curve_shape_policy": {"tolerance_pp": "10", "materiality_share": "5", "label": "SYNTHETIC dashboard policy: flag any bucket holding at least 5% of liability PV01 whose hedge ratio differs from the headline ratio by more than 10 percentage points"},
        "swap_spread": {"label": "SYNTHETIC SONIA-swap minus gilt spot spread (negative at the long end); not market data",
                        "spot": {"1": "0.0005", "2": "0.0003", "3": "0", "5": "-0.0005", "7": "-0.001", "10": "-0.0015", "15": "-0.0025",
                                 "20": "-0.003", "25": "-0.0035", "30": "-0.004", "40": "-0.0045", "50": "-0.0045"}},
        "hedge_policy": {"basis": "TECHNICAL_PROVISIONS", "interest_target": "80", "inflation_target": "75",
                         "label": "SYNTHETIC trustee policy: hedge targets stated on the technical-provisions (gilts-based) liability, total-liability basis"},
        "plan_a": {
            "sleeves": {
                "GILTS": [
                    {"id": "G-10", "kind": "NOMINAL_GILT", "tenor": 10, "value": "320000", "label": "conventional gilt strip, 10y"},
                    {"id": "G-20", "kind": "NOMINAL_GILT", "tenor": 20, "value": "300000", "label": "conventional gilt strip, 20y"},
                    {"id": "ILG-30", "kind": "INDEX_LINKED_GILT", "tenor": 30, "value": "400000", "label": "index-linked gilt (RPI), 30y"}],
                "LDI": [
                    {"id": "L-15", "kind": "NOMINAL_GILT", "tenor": 15, "value": "500000", "label": "fund gilt holding, 15y"},
                    {"id": "L-25", "kind": "NOMINAL_GILT", "tenor": 25, "value": "520000", "label": "fund gilt holding, 25y"},
                    {"id": "L-SW40", "kind": "RECEIVER_SWAP", "tenor": 40, "fixed_leg_pv": "400000", "value": "0", "label": "receive-fixed SONIA swap, 40y"},
                    {"id": "L-REPO", "kind": "REPO", "tenor": 0, "value": "-200000", "label": "gilt repo borrowing (short-dated)"}],
                "CREDIT": [
                    {"id": "C-10", "kind": "CORPORATE", "tenor": 10, "value": "500000", "label": "sterling AA-curve corporate bonds, 10y bucket"},
                    {"id": "C-20", "kind": "CORPORATE", "tenor": 20, "value": "445600", "label": "sterling AA-curve corporate bonds, 20y bucket"}],
                "EQUITIES": [{"id": "EQ", "kind": "UNHEDGED", "tenor": 0, "value": "1200000.00", "label": "listed equities (rate sensitivity not modelled)"}],
                "PRIVATE": [{"id": "PM", "kind": "UNHEDGED", "tenor": 0, "value": "542000", "label": "private markets, rolled-forward NAV (not modelled)"}],
                "CASH_ACCRUED": [{"id": "CASH", "kind": "UNHEDGED", "tenor": 0, "value": "140050", "label": "cash 127,000 and accrued income 13,050"}],
                "PENDING": [{"id": "PEND", "kind": "UNHEDGED", "tenor": 0, "value": "-20000", "label": "due to brokers less due from brokers"}],
                "OTHER_NET": [{"id": "ONET", "kind": "UNHEDGED", "tenor": 0, "value": "2350", "label": "contributions receivable less current liabilities"}]},
            "ldi_fund": {"sleeve": "LDI", "operational_buffer_bp": 100, "market_stress_buffer_bp": 250, "rebalance_target_bp": 450,
                         "label": "SYNTHETIC pooled-fund policy: minimum headroom = operational 100bp + market-stress 250bp = 350bp (the TPR example); recapitalise to 450bp"},
            "waterfall": [
                {"step": 1, "source": "cash", "ids": [], "amount": "127000", "days": 0, "label": "custody cash 85,000 + trustee bank 42,000"},
                {"step": 2, "source": "physical gilts", "ids": ["G-10", "G-20", "ILG-30"], "days": 1, "label": "unencumbered gilts, sold or transferred T+1"},
                {"step": 3, "source": "credit", "ids": ["C-10", "C-20"], "days": 2, "haircut": "0.02", "label": "corporate bonds, T+2, 2% stressed dealing cost (SYNTHETIC)"},
                {"step": 4, "source": "equities", "ids": ["EQ"], "days": 3, "haircut": "0.01", "label": "listed equities, T+3 including decision time (SYNTHETIC); equity value held flat"}],
            "call_deadline_days": 5,
        },
        "candidates": [
            {"id": "H-NAIVE-10Y", "rule": "SINGLE", "nodes": [10], "ratio": "80", "label": "80% of total PV01 in a 10-year instrument"},
            {"id": "H-KRM", "rule": "KEY_RATE", "ratio": "80", "label": "80% of the liability's PV01 at every node"},
            {"id": "H-BKT3", "rule": "BUCKET", "nodes": {"short": 10, "mid": 15, "long": 30}, "ratio": "80", "label": "80% of each bucket at one tenor per bucket"},
            {"id": "H-LONG-30Y", "rule": "SINGLE", "nodes": [30], "ratio": "80", "label": "80% of total PV01 in a 30-year instrument"},
            {"id": "H-BARBELL", "rule": "SPLIT", "nodes": [5, 50], "weights": ["1/2", "1/2"], "ratio": "80", "label": "80% of total PV01 split equally between 5 and 50 years"}],
        "shocks_bp": {"parallel": 50, "twist": 50, "long_end": 50, "credit": 50, "swap": 10, "inflation": 50, "stress": 250},
        "mldb": {"assets": "820000", "hedge_basis": "TECHNICAL_PROVISIONS", "claimed_hedge_ratio": "100",
                 "instruments": [{"id": "M-10", "kind": "NOMINAL_GILT", "tenor": 10, "value": "197300"},
                                 {"id": "M-15", "kind": "NOMINAL_GILT", "tenor": 15, "value": "622700"}],
                 "label": "SYNTHETIC: the MLDB extract's adviser sized its gilts to '100% hedged' measured on the funded (assets) basis"},
        "aurelia": {
            "label": "SYNTHETIC aggregate sensitivities (no member data): bucket PV01 per 1bp in plan currency",
            "fx": {"pair": "EUR per GBP", "rate": "1.1500", "date": "2026-03-31"},
            "AUK": {"currency": "GBP", "dbo": "41350000.00", "assets": "39200000.00",
                    "liability_kr": {"short": "8700", "mid": "13000", "long": "50650"},
                    "hedge": {"currency": "GBP", "kr": {"short": "7400", "mid": "10900", "long": "39300"}, "label": "gilts and SONIA swaps"}},
            "ACE": {"currency": "EUR", "dbo": "68900000.00", "assets": "72295600.00",
                    "liability_kr": {"short": "16500", "mid": "21800", "long": "58100"},
                    "hedge": {"currency": "EUR", "kr": {"short": "15900", "mid": "19700", "long": "26400"}, "label": "EUR receiver swaps (ESTR)"}}},
        "northbridge": {"plan_id": "NBDC", "rule": "INAPPLICABLE_DC_PLAN: NB-DC is defined contribution; with no promised benefit there is no liability PV01 to hedge"},
    }


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
