#!/usr/bin/env python3
"""Builds code/ch11_asset_data/fixture_ch11.json (CH11-1.0.0). Private planning helper; all values SYNTHETIC.

Valuation series are generated from stated synthetic sub-period returns and dated external cash flows, rounded to
pence, and then pinned to the anchor values carried from CH10-1.0.0 (Plan A 4,650,000 and MLDB 820,000 at
31 March 2026) by solving the opening value; the final sub-period absorbs the penny rounding.
"""
from __future__ import annotations
import json, sys
from datetime import date
from decimal import Decimal as D, getcontext, ROUND_HALF_UP
from pathlib import Path

getcontext().prec = 50
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "code" / "ch11_asset_data" / "fixture_ch11.json"
F10 = json.loads((ROOT / "code/ch10_measurement_bases/fixture_ch10.json").read_text())
sys.path.insert(0, str(ROOT / "code"))
from ch10_measurement_bases import basis_crosswalk as bx  # noqa: E402

P = D("0.01")
def q(x): return x.quantize(P, ROUND_HALF_UP)
def s(x): return format(x, "f")

def series(v0, points, gross, flows_at, fees_at):
    vals = [(points[0], v0)]
    v = v0
    for k in range(1, len(points)):
        d = points[k]
        v = q(v * (1 + gross[k - 1]) - fees_at.get(d, D(0)) + flows_at.get(d, D(0)))
        vals.append((d, v))
    return vals

def solve_v0(points, gross, flows_at, fees_at, target, idx=-1, whole=True):
    # final value is affine in v0: f(v0) = a*v0 + b
    def f(v0):
        v = v0
        for k in range(1, len(points)):
            d = points[k]
            v = v * (1 + gross[k - 1]) - fees_at.get(d, D(0)) + flows_at.get(d, D(0))
            if k == (idx if idx >= 0 else len(points) - 1):
                return v
        return v
    b = f(D(0)); a = f(D(1)) - b
    v0 = (target - b) / a
    return v0.quantize(D("1"), ROUND_HALF_UP) if whole else q(v0)

def month_ends():
    pts = ["2025-03-31", "2025-04-30", "2025-05-31", "2025-06-30", "2025-07-31", "2025-08-31", "2025-09-30",
           "2025-10-31", "2025-11-30", "2025-12-15", "2025-12-31", "2026-01-31", "2026-02-28", "2026-03-31"]
    return pts

# ------------------------------------------------------------------ Plan A
A_ANCHOR = D(F10["assets"]["PLAN_A"]["value"])
assert A_ANCHOR == D("4650000")
pts = month_ends()
regular_dates = [p for p in pts[1:] if p != "2025-12-15"]
ledger = []
def L(i, dt, acct, code, cp, amt, narr, **kw):
    e = {"id": i, "date": dt, "account": acct, "code": code, "counterparty": cp, "amount": s(D(amt)), "narrative": narr}
    e.update(kw); ledger.append(e)
n = 0
for dt in regular_dates:
    n += 1
    if dt == "2026-03-31":
        L(f"A-{n:03d}a", dt, "ACCRUAL", "CONTRIB_ER_ACCRUED", "MERCIA-CB", "8000", "March 2026 employer contribution due; received 14 April 2026")
        L(f"A-{n:03d}b", dt, "ACCRUAL", "CONTRIB_EE_ACCRUED", "MERCIA-PAYROLL", "2500", "March 2026 member contributions deducted from pay; received 14 April 2026")
    else:
        L(f"A-{n:03d}a", dt, "TRUSTEE_BANK", "CONTRIB_ER", "MERCIA-CB", "8000", "Employer regular contribution (schedule of contributions)")
        L(f"A-{n:03d}b", dt, "TRUSTEE_BANK", "CONTRIB_EE", "MERCIA-PAYROLL", "2500", "Member contributions remitted by employer payroll")
    L(f"A-{n:03d}c", dt, "TRUSTEE_BANK", "PENSION", "MEMBERS-PAYROLL", "-9275", "Monthly pensions payroll (8 accepted pensioners; 111,300 a year, as in the CH6-CH7 census)")
for dt in ["2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31"]:
    acct = "ACCRUAL" if dt == "2026-03-31" else "TRUSTEE_BANK"
    code = "ADMIN_EXP_ACCRUED" if dt == "2026-03-31" else "ADMIN_EXP"
    L(f"A-X{dt[2:4]}{dt[5:7]}", dt, acct, code, "ADMINISTRATOR", "-4500", "Scheme administration expenses (quarter)")
L("A-LS01", "2025-06-30", "TRUSTEE_BANK", "LUMPSUM", "FORMER-DEFERRED-MEMBER", "-60000", "Commutation lump sum extinguishing a deferred benefit (member not in the 31 March 2026 census)")
L("A-TO01", "2025-08-31", "TRUSTEE_BANK", "TRANSFER_OUT", "RECEIVING-SCHEME", "-45000", "Cash equivalent transfer value paid (deferred member; benefit extinguished; not in the 31 March 2026 census)")
L("A-DC01", "2025-12-15", "TRUSTEE_BANK", "CONTRIB_DEFICIT", "MERCIA-CB", "350000", "Deficit repair contribution (recovery plan)")
L("A-DC01-T1", "2025-12-15", "TRUSTEE_BANK", "INTERNAL_TFR", "CUSTODIAN", "-350000", "Transfer to custodian for investment")
L("A-DC01-T2", "2025-12-15", "CUSTODIAN", "INTERNAL_TFR", "TRUSTEE_BANK", "350000", "Receipt from trustee bank account")
# internal (non-external) items: fees, income, private-markets cash
for dt in ["2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31"]:
    acct = "ACCRUAL" if dt == "2026-03-31" else "CUSTODIAN"
    code = "MGMT_FEE_ACCRUED" if dt == "2026-03-31" else "MGMT_FEE"
    L(f"A-F{dt[2:4]}{dt[5:7]}", dt, acct, code, "SEGREGATED-MANAGERS", "-3650", "Segregated investment management fees (quarter)")
L("A-PC01", "2025-07-30", "CUSTODIAN", "CAPITAL_CALL", "PM-FUND-I", "-20000", "Private markets capital call")
L("A-PD01", "2025-10-30", "CUSTODIAN", "DISTRIBUTION", "PM-FUND-I", "10000", "Private markets distribution")
L("A-PC02", "2026-02-15", "CUSTODIAN", "CAPITAL_CALL", "PM-FUND-I", "-30000", "Private markets capital call")
L("A-PD02", "2026-03-12", "CUSTODIAN", "DISTRIBUTION", "PM-FUND-I", "8000", "Private markets distribution")
L("A-INC", "2026-03-31", "CUSTODIAN", "INCOME_SUMMARY", "VARIOUS-ISSUERS", "96400", "Dividends and coupons for the year (accrual basis; summary line)")

flows_at = {}
EXTERNAL = {"CONTRIB_ER", "CONTRIB_EE", "CONTRIB_DEFICIT", "CONTRIB_ER_ACCRUED", "CONTRIB_EE_ACCRUED", "PENSION",
            "LUMPSUM", "TRANSFER_OUT", "ADMIN_EXP", "ADMIN_EXP_ACCRUED"}
for e in ledger:
    if e["code"] in EXTERNAL:
        flows_at[e["date"]] = flows_at.get(e["date"], D(0)) + D(e["amount"])
fees_at = {d: D("3650") for d in ["2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31"]}
gross = [D(x) for x in ["0.0120", "0.0080", "-0.0050", "0.0150", "0.0060", "-0.0090", "0.0110", "0.0140", "0.0070",
                        "0.0040", "-0.0180", "-0.0060", "0.0200"]]
v0 = solve_v0(pts, gross, flows_at, fees_at, A_ANCHOR)
vals = series(v0, pts, gross, flows_at, fees_at)
vals[-1] = (vals[-1][0], A_ANCHOR)
net_flows = sum(flows_at.values())
assert net_flows == D("241700"), net_flows

closing_classes = {"EQUITIES": D("1200000"), "GILTS": D("1020000"), "LDI": D("820000"), "CREDIT": D("945600"), "PRIVATE": D("542000")}
cash_other_close = A_ANCHOR - sum(closing_classes.values())
assert cash_other_close == D("122400")
cash_other_open = D("95000")
open_classes = {"EQUITIES": D("1130000"), "GILTS": D("1000000"), "LDI": D("700000"), "PRIVATE": D("495000")}
open_classes["CREDIT"] = v0 - cash_other_open - sum(open_classes.values())
income, seg_fees = D("96400"), D("14600")
ps_needed = (net_flows + income - seg_fees) - (cash_other_close - cash_other_open)
purch = {"EQUITIES": D("210000"), "GILTS": D("150000"), "CREDIT": D("250000"), "PRIVATE": D("50000")}
sales = {"EQUITIES": D("190000"), "GILTS": D("160000"), "LDI": D("60000"), "CREDIT": D("90000"), "PRIVATE": D("18000")}
purch["LDI"] = ps_needed - (sum(purch.values()) - sum(sales.values()))
order = ["EQUITIES", "GILTS", "LDI", "CREDIT", "PRIVATE"]
recon_table = [{"class": c, "opening": s(open_classes[c]), "purchases": s(purch[c]), "sales": s(sales[c]),
                "closing": s(closing_classes[c])} for c in order]

plan_a = {
    "label": "Mercia Staff Plan A — SYNTHETIC scheme-year asset data, 1 April 2025 to 31 March 2026",
    "currency": "GBP", "period_start": pts[0], "period_end": pts[-1],
    "policy": {"flow_timing": "END_OF_DAY", "flow_timing_note": "a valuation dated d includes every external cash flow dated d; the flow is removed before measuring the sub-period ending on d",
               "large_cash_flow_threshold": "0.05", "large_cash_flow_note": "SYNTHETIC total-fund policy: an external flow of 5% or more of the opening value of its sub-period requires a valuation on its date (cf. GIPS for Asset Owners 22.A.20(c))",
               "day_count": "ACT/365F", "admin_expenses": "external outflow (not investment-related)", "segregated_fees": "internal: deducted inside the portfolio; net-of-fee return includes them, gross-of-fee return adds them back",
               "pooled_fund_fees": "embedded in pooled-fund NAVs; cannot be added back (GIPS for Asset Owners 22.A.14)"},
    "valuations": [{"date": d, "value": s(v)} for d, v in vals],
    "gross_returns_used_to_generate": [s(g) for g in gross],
    "segregated_fees": [{"date": d, "amount": s(a)} for d, a in fees_at.items()],
    "ledger": ledger,
    "sponsor_register": ["MERCIA-CB", "MERCIA-PAYROLL"],
    "own_accounts": ["TRUSTEE_BANK", "CUSTODIAN", "ACCRUAL", "LDI-MANAGER"],
    "fund_account": {"investment_income": s(income), "segregated_fees": s(seg_fees)},
    "investment_reconciliation": recon_table,
    "cash_other": {"opening": s(cash_other_open), "closing": s(cash_other_close)},
    "liability_reference": {},
}
# ------------------------------------------------------------------ Plan A closing holdings and statements
plan_a["closing_holdings"] = {
    "valuation_date": "2026-03-31", "pack_date": "2026-04-24",
    "fx": {"pair": "USD per GBP", "custodian_rate": "1.2500", "custodian_source": "SYNTHETIC WM/Reuters-style 4pm London closing spot (custodian book of record)",
           "manager_rate": "1.2480", "manager_source": "SYNTHETIC equity manager's own noon rate"},
    "custodian_statement": [
        {"id": "C-EQ-UK", "class": "EQUITIES", "level": 1, "basis": "SETTLEMENT", "value": "820000", "currency": "GBP", "price_date": "2026-03-31", "label": "UK listed equities (bid)"},
        {"id": "C-EQ-US", "class": "EQUITIES", "level": 1, "basis": "SETTLEMENT", "value": "400000", "currency": "USD", "price_date": "2026-03-31", "label": "US listed equities (bid), translated at the custodian rate"},
        {"id": "C-GILT", "class": "GILTS", "level": 1, "basis": "SETTLEMENT", "value": "1060000", "currency": "GBP", "price_date": "2026-03-31", "label": "UK gilts (bid, clean)"},
        {"id": "C-LDI", "class": "LDI", "level": 2, "basis": "SETTLEMENT", "value": "820000", "currency": "GBP", "price_date": "2026-03-31", "label": "LDI pooled fund units x daily NAV"},
        {"id": "C-CRED", "class": "CREDIT", "level": 2, "basis": "SETTLEMENT", "value": "945600", "currency": "GBP", "price_date": "2026-03-31", "label": "Sterling investment-grade corporate bonds (bid, clean)"},
        {"id": "C-PM", "class": "PRIVATE", "level": 3, "basis": "SETTLEMENT", "value": "520000", "currency": "GBP", "price_date": "2025-12-31", "label": "Private markets fund I: last NAV statement held by the custodian"},
        {"id": "C-CASH", "class": "CASH", "level": 1, "basis": "SETTLEMENT", "value": "85000", "currency": "GBP", "price_date": "2026-03-31", "label": "Custody cash"}],
    "pending_trades": [
        {"id": "T-EQ-BUY", "class": "EQUITIES", "trade_date": "2026-03-30", "settle_date": "2026-04-01", "side": "BUY", "consideration": "60000", "label": "UK equity purchase traded, not settled"},
        {"id": "T-GILT-SELL", "class": "GILTS", "trade_date": "2026-03-31", "settle_date": "2026-04-01", "side": "SELL", "consideration": "40000", "label": "Gilt sale traded, not settled"}],
    "accruals": [
        {"id": "AC-CRED", "kind": "ACCRUED_INTEREST", "class": "CREDIT", "value": "9850", "label": "Accrued coupon on corporate bonds (custodian income-accrual report)"},
        {"id": "AC-DIV", "kind": "DIVIDEND_RECEIVABLE", "class": "EQUITIES", "value": "3200", "label": "Dividends declared, ex-date passed, unpaid"}],
    "private_markets": {"fund": "PM-FUND-I (SYNTHETIC infrastructure and private credit fund)", "level": 3,
        "nav_statements": [{"nav_date": "2025-12-31", "nav": "520000", "received": "2026-02-25"},
                           {"nav_date": "2026-03-31", "nav": "529700", "received": "2026-06-20", "late": True}],
        "cash_since_last_nav": [{"date": "2026-02-15", "kind": "CAPITAL_CALL", "amount": "30000"}, {"date": "2026-03-12", "kind": "DISTRIBUTION", "amount": "8000"}],
        "policy": "latest NAV adjusted for capital calls and distributions since the NAV date (SYNTHETIC valuation policy; cf. GIPS 22.A.18; Pensions SORP NAV practice)"},
    "outside_custodian": [
        {"id": "O-BANK", "kind": "TRUSTEE_BANK", "value": "42000", "label": "Trustee bank account (benefit payments)"},
        {"id": "O-CONTRIB-REC", "kind": "CONTRIBUTIONS_RECEIVABLE", "value": "10500", "label": "March 2026 employer 8,000 and member 2,500 contributions due, received 14 April 2026"},
        {"id": "O-ACCR-EXP", "kind": "CURRENT_LIABILITY", "value": "-8150", "label": "Accrued administration 4,500 and segregated management fee 3,650"}],
    "manager_statements": {
        "EQ": {"manager": "SYNTHETIC equity manager", "basis": "TRADE", "fx_rate": "1.2480", "lines": [
            {"id": "M-EQ-UK", "value": "880000", "currency": "GBP"}, {"id": "M-EQ-US", "value": "400000", "currency": "USD"}]},
        "FI": {"manager": "SYNTHETIC bond manager", "basis": "TRADE", "price_basis": "MID", "lines": [
            {"id": "M-GILT", "value": "1020408", "currency": "GBP", "note": "mid price; bid equivalent 1,020,000"},
            {"id": "M-CRED", "value": "955450", "currency": "GBP", "note": "dirty: clean 945,600 + accrued 9,850"}]},
        "LDI": {"manager": "SYNTHETIC LDI manager", "basis": "TRADE", "lines": [{"id": "M-LDI", "value": "820000", "currency": "GBP"}]},
        "PM": {"manager": "SYNTHETIC private markets manager", "basis": "NAV", "lines": [{"id": "M-PM", "value": "520000", "currency": "GBP", "nav_date": "2025-12-31"}]}},
    "tolerance": {"absolute": "50", "label": "SYNTHETIC: any unexplained custodian-manager residual above 50 pounds per mandate is a BREAK"},
    "freshness": {"fresh_max_days": 1, "lagged_max_days": 31, "label": "SYNTHETIC freshness policy measured as valuation date minus price date"},
}
# liability references from the live CH10 lab
ctx = bx.load(); rows = {v.basis: v for v in bx.crosswalk(ctx)}
plan_a["liability_reference"] = {k: s(q(rows[k].liability)) for k in ["ACCOUNTING_IAS19", "TECHNICAL_PROVISIONS", "LOW_DEPENDENCY", "BUYOUT_SYN"]}
plan_a["liability_reference"]["source"] = "CH10-1.0.0 crosswalk (code/ch10_measurement_bases), rounded to pence"

# ------------------------------------------------------------------ acceptance scenarios (same economics, different presentation)
plan_a["acceptance_scenarios"] = [
    {"id": "A01", "label": "baseline: trustee bank receipt, then internal transfer to custodian", "replace": []},
    {"id": "A02", "label": "custodian receives the deficit contribution directly", "replace": [
        {"remove": ["A-DC01", "A-DC01-T1", "A-DC01-T2"]},
        {"add": {"id": "A02-1", "date": "2025-12-15", "account": "CUSTODIAN", "code": "CONTRIB_DEFICIT", "counterparty": "MERCIA-CB", "amount": "350000", "narrative": "Deficit contribution received at custodian"}}]},
    {"id": "A03", "label": "custodian codes the receipt SUNDRY_CREDIT; counterparty is the sponsor", "replace": [
        {"remove": ["A-DC01", "A-DC01-T1", "A-DC01-T2"]},
        {"add": {"id": "A03-1", "date": "2025-12-15", "account": "CUSTODIAN", "code": "SUNDRY_CREDIT", "counterparty": "MERCIA-CB", "amount": "350000", "narrative": "SUNDRY CREDIT MERCIA CLEARING BANK"}}]},
    {"id": "A04", "label": "custodian codes its leg of the internal transfer as a contribution", "replace": [
        {"remove": ["A-DC01-T2"]},
        {"add": {"id": "A04-1", "date": "2025-12-15", "account": "CUSTODIAN", "code": "CONTRIB_DEFICIT", "counterparty": "TRUSTEE_BANK", "amount": "350000", "narrative": "DEFICIT CONTRIBUTION RECEIVED FROM TRUSTEE A/C"}}]},
    {"id": "A05", "label": "sponsor subscribes directly into the LDI pooled fund", "replace": [
        {"remove": ["A-DC01", "A-DC01-T1", "A-DC01-T2"]},
        {"add": {"id": "A05-1", "date": "2025-12-15", "account": "LDI-MANAGER", "code": "SUBSCRIPTION", "counterparty": "MERCIA-CB", "amount": "350000", "narrative": "Units issued against cash from Mercia Clearing Bank"}}]},
    {"id": "A06", "label": "deficit contribution in two same-day tranches", "replace": [
        {"remove": ["A-DC01", "A-DC01-T1", "A-DC01-T2"]},
        {"add": {"id": "A06-1", "date": "2025-12-15", "account": "CUSTODIAN", "code": "CONTRIB_DEFICIT", "counterparty": "MERCIA-CB", "amount": "200000", "narrative": "Deficit contribution tranche 1"}},
        {"add": {"id": "A06-2", "date": "2025-12-15", "account": "CUSTODIAN", "code": "CONTRIB_DEFICIT", "counterparty": "MERCIA-CB", "amount": "150000", "narrative": "Deficit contribution tranche 2"}}]},
    {"id": "A07", "label": "custodian codes the receipt CAPITAL_ADDITION", "replace": [
        {"remove": ["A-DC01", "A-DC01-T1", "A-DC01-T2"]},
        {"add": {"id": "A07-1", "date": "2025-12-15", "account": "CUSTODIAN", "code": "CAPITAL_ADDITION", "counterparty": "MERCIA-CB", "amount": "350000", "narrative": "CAPITAL ADDITION"}}]},
    {"id": "A08", "label": "sponsor pays the actuary's fee directly (memo line; no scheme cash)", "replace": [
        {"add": {"id": "A08-1", "date": "2025-09-30", "account": "MEMO", "code": "SPONSOR_PAID_EXPENSE", "counterparty": "MERCIA-CB", "amount": "12000", "narrative": "Actuarial fee met directly by sponsor"}}]},
    {"id": "A09", "label": "March contributions shown only as cash received on 14 April 2026", "replace": [
        {"remove_codes": ["CONTRIB_ER_ACCRUED", "CONTRIB_EE_ACCRUED"]},
        {"add": {"id": "A09-1", "date": "2026-04-14", "account": "TRUSTEE_BANK", "code": "CONTRIB_ER", "counterparty": "MERCIA-CB", "amount": "8000", "narrative": "March 2026 employer contribution (late)", "relates_to": "2026-03-31"}},
        {"add": {"id": "A09-2", "date": "2026-04-14", "account": "TRUSTEE_BANK", "code": "CONTRIB_EE", "counterparty": "MERCIA-PAYROLL", "amount": "2500", "narrative": "March 2026 member contributions (late)", "relates_to": "2026-03-31"}}]},
    {"id": "A10", "label": "salary-sacrifice contributions coded by payroll as employer money", "replace": [
        {"recode": {"from": "CONTRIB_EE", "to": "CONTRIB_ER", "narrative_suffix": " (salary sacrifice)"}}]},
]
plan_a["blocked_probes"] = [
    {"id": "B01", "label": "SUNDRY_CREDIT 350,000 from an unknown counterparty", "add": {"id": "B01-1", "date": "2025-12-15", "account": "CUSTODIAN", "code": "SUNDRY_CREDIT", "counterparty": "UNKNOWN-REF-7741", "amount": "350000", "narrative": "SUNDRY CREDIT REF 7741"}, "remove": ["A-DC01", "A-DC01-T1", "A-DC01-T2"], "expect": "UnclassifiedCashFlowError"},
    {"id": "B02", "label": "sponsor money coded as a dividend", "add": {"id": "B02-1", "date": "2025-12-15", "account": "CUSTODIAN", "code": "DIVIDEND", "counterparty": "MERCIA-CB", "amount": "350000", "narrative": "DIVIDEND MERCIA CLEARING BANK"}, "remove": ["A-DC01", "A-DC01-T1", "A-DC01-T2"], "expect": "ContributionInReturnError"},
    {"id": "B03", "label": "deficit contribution dated 16 December (no valuation on that date)", "add": {"id": "B03-1", "date": "2025-12-16", "account": "TRUSTEE_BANK", "code": "CONTRIB_DEFICIT", "counterparty": "MERCIA-CB", "amount": "350000", "narrative": "Deficit contribution"}, "remove": ["A-DC01", "A-DC01-T1", "A-DC01-T2"], "expect": "MissingValuationAtFlowError"},
    {"id": "B04", "label": "internal transfer legs that do not net to zero", "add": {"id": "B04-1", "date": "2025-12-15", "account": "CUSTODIAN", "code": "INTERNAL_TFR", "counterparty": "TRUSTEE_BANK", "amount": "345000", "narrative": "Receipt from trustee bank account"}, "remove": ["A-DC01-T2"], "expect": "InternalTransferMismatchError"},
]

# ------------------------------------------------------------------ MLDB (quarterly)
M_ANCHOR = D(F10["assets"]["MLDB"]["value"])
qpts = ["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31"]
m_flows = {"2025-06-30": D("-7125"), "2025-09-30": D("17875"), "2025-12-31": D("-7125"), "2026-03-31": D("-7125")}
m_gross = [D("0.0200"), D("0.0100"), D("0.0150"), D("-0.0040")]
mv0 = solve_v0(qpts, m_gross, m_flows, {}, M_ANCHOR)
mvals = series(mv0, qpts, m_gross, m_flows, {}); mvals[-1] = (mvals[-1][0], M_ANCHOR)
mldb = {"label": "Mercia Legacy DB Plan five-member teaching extract — SYNTHETIC quarterly asset data", "currency": "GBP",
        "valuations": [{"date": d, "value": s(v)} for d, v in mvals],
        "flows": [{"date": "2025-06-30", "amount": "-7125", "category": "BENEFIT"},
                  {"date": "2025-09-30", "amount": "25000", "category": "SPONSOR_CONTRIBUTION"},
                  {"date": "2025-09-30", "amount": "-7125", "category": "BENEFIT"},
                  {"date": "2025-12-31", "amount": "-7125", "category": "BENEFIT"},
                  {"date": "2026-03-31", "amount": "-7125", "category": "BENEFIT"}],
        "benefit_note": "pensions of M-2004 (15,600) and M-2005 (12,900) a year, paid quarterly, as in the CH6-CH9 MLDB extract",
        "gross_returns_used_to_generate": [s(g) for g in m_gross]}

# ------------------------------------------------------------------ Aurelia (GBP and EUR, quarterly)
fx = {"2025-03-31": "1.1950", "2025-06-30": "1.1800", "2025-09-30": "1.1700", "2025-12-31": "1.1600", "2026-03-31": "1.1500"}
auk_flows = {"2025-06-30": D("-400000"), "2025-09-30": D("1100000"), "2025-12-31": D("-400000"), "2026-03-31": D("-400000")}
auk_g = [D("0.0150"), D("0.0080"), D("0.0120"), D("-0.0060")]
auk_v0 = solve_v0(qpts, auk_g, auk_flows, {}, D("39200000"))
auk_vals = series(auk_v0, qpts, auk_g, auk_flows, {}); auk_vals[-1] = (auk_vals[-1][0], D("39200000"))
ace_flows = {"2025-06-30": D("-650000"), "2025-09-30": D("-650000"), "2025-12-31": D("1350000"), "2026-03-31": D("-650000")}
ace_g = [D("0.0100"), D("0.0050"), D("0.0130"), D("0.0020")]
ace_v0 = solve_v0(qpts, ace_g, ace_flows, {}, D("72800000"), idx=3)
ace_vals = series(ace_v0, qpts, ace_g, ace_flows, {}); ace_vals[3] = (ace_vals[3][0], D("72800000"))
ace_vals[4] = (ace_vals[4][0], q(D("72800000") * (1 + ace_g[3]) + ace_flows["2026-03-31"]).quantize(D("1"), ROUND_HALF_UP))
aurelia = {"label": "Aurelia Holdings — SYNTHETIC quarterly asset data for AUK (GBP) and ACE (EUR)",
    "fx": {"pair": "EUR per GBP", "rates": fx, "source": "SYNTHETIC group treasury 4pm closing reference rates"},
    "AUK": {"currency": "GBP", "valuations": [{"date": d, "value": s(v)} for d, v in auk_vals],
            "flows": [{"date": "2025-06-30", "amount": "-400000", "category": "BENEFIT"}, {"date": "2025-09-30", "amount": "1500000", "category": "SPONSOR_CONTRIBUTION"},
                      {"date": "2025-09-30", "amount": "-400000", "category": "BENEFIT"}, {"date": "2025-12-31", "amount": "-400000", "category": "BENEFIT"},
                      {"date": "2026-03-31", "amount": "-400000", "category": "BENEFIT"}]},
    "ACE": {"currency": "EUR", "valuations": [{"date": d, "value": s(v)} for d, v in ace_vals],
            "flows": [{"date": "2025-06-30", "amount": "-650000", "category": "BENEFIT"}, {"date": "2025-09-30", "amount": "-650000", "category": "BENEFIT"},
                      {"date": "2025-12-31", "amount": "2000000", "category": "SPONSOR_CONTRIBUTION"}, {"date": "2025-12-31", "amount": "-650000", "category": "BENEFIT"},
                      {"date": "2026-03-31", "amount": "-650000", "category": "BENEFIT"}],
            "note": "31 December 2025 value pinned to the 72.8m euro asset figure of the CH4 Aurelia card (TP-AUR-EU-2025)"},
    "rule": "a group asset total in one currency requires a declared rate, source and date; liability bases are never added across GBP and EUR (CH10 rule)"}

# ------------------------------------------------------------------ Northbridge (unitised DC)
nb = {"label": "Northbridge Retail Bank DC arrangement — SYNTHETIC unitised member pots",
      "funds": {"GEF": {"name": "NB Global Equity Fund", "prices": {"2025-03-31": "2.4000", "2025-06-30": "2.4600", "2025-09-30": "2.3800", "2025-12-31": "2.5500", "2026-03-31": "2.5200"}},
                "PRF": {"name": "NB Pre-Retirement Gilt Fund", "prices": {"2025-03-31": "1.5000", "2025-06-30": "1.4850", "2025-09-30": "1.5100", "2025-12-31": "1.5200", "2026-03-31": "1.4950"}}},
      "unit_rounding": "4 dp, ROUND_DOWN (SYNTHETIC administrator rule)",
      "members": [
          {"id": "NB-M01", "age": 25, "alloc": {"GEF": "1"}, "opening_units": {"GEF": "1250.0000"}, "contrib": "450"},
          {"id": "NB-M02", "age": 45, "alloc": {"GEF": "1"}, "opening_units": {"GEF": "18400.0000"}, "contrib": "1200"},
          {"id": "NB-M03", "age": 55, "alloc": {"GEF": "0.6", "PRF": "0.4"}, "opening_units": {"GEF": "21000.0000", "PRF": "16000.0000"}, "contrib": "1500"},
          {"id": "NB-M04", "age": 61, "alloc": {"GEF": "0.25", "PRF": "0.75"}, "opening_units": {"GEF": "9000.0000", "PRF": "30000.0000"}, "contrib": "900",
           "extra": [{"date": "2025-12-31", "amount": "6000", "label": "one-off employer contribution (bonus sacrifice)"}]}],
      "contribution_dates": ["2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31"],
      "in_transit": [{"member": "NB-M01", "amount": "450", "received": "2026-03-31", "invested": "2026-04-02", "label": "March 2026 contribution received by the scheme, invested on 2 April 2026", "replaces_dealing": "2026-03-31"}],
      "rule": "no promise: no liability, no funding ratio and no surplus; pots are units times price, member by member"}

fx_out = {"fixture_id": "CH11-1.0.0", "created": "2026-12-12",
          "description": "SYNTHETIC asset data for Chapter 11 (asset bridge, custodian-manager reconciliation, TWR/MWR/Modified Dietz, fees, freshness) for Plan A, MLDB, Aurelia and Northbridge.",
          "evidence_label": "derived under stated assumptions",
          "synthetic_label": "SYNTHETIC (teaching values; no custodian, manager, market or member data)",
          "consumes": {"fixture": "CH10-1.0.0", "path": "code/ch10_measurement_bases/fixture_ch10.json",
                       "assets": {"PLAN_A": s(A_ANCHOR), "MLDB": s(M_ANCHOR)}, "valuation_date": "2026-03-31"},
          "plan_a": plan_a, "mldb": mldb, "aurelia": aurelia, "northbridge": nb}
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(fx_out, indent=1) + "\n", encoding="utf-8")
print("written", OUT, "v0", v0, "credit open", open_classes["CREDIT"], "LDI purch", purch["LDI"], "mldb v0", mv0, "auk v0", auk_v0, "ace v0", ace_v0, "ace close", ace_vals[4][1])
print([ (d, str(v)) for d, v in vals])
