#!/usr/bin/env python3
"""Build code/ch26_small_plan/fixture_ch26.json (CH26-1.0.0): the Wyvern Building Society Staff Pension Scheme (WBS),
a small closed DB scheme with a quarterly custodian statement, a triennial valuation and an annual actuarial report.
Deterministic (seeded); every value is SYNTHETIC. Python 3.13 standard library only."""
from __future__ import annotations

import hashlib
import json
import math
import random
import sys
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "code/ch26_small_plan/fixture_ch26.json"
sys.path.insert(0, str(ROOT / "code"))
from ch25_operating_controls import operating_controls as oc  # noqa: E402
from ch22_data_permissions import data_permissions as dp  # noqa: E402

RNG = random.Random(2626)
HOL = ["2025-04-18", "2025-04-21", "2025-05-05", "2025-05-26", "2025-08-25", "2025-12-25", "2025-12-26",
       "2026-04-03", "2026-04-06", "2026-05-04", "2026-05-25", "2026-08-31", "2026-12-25", "2026-12-28"]


def q2(x) -> str:
    return str(D(str(x)).quantize(D("0.01"), rounding=ROUND_HALF_UP))


def q4(x) -> str:
    return str(D(str(x)).quantize(D("0.0001"), rounding=ROUND_HALF_UP))


def bdays(a: date, b: date):
    d = a
    while d <= b:
        if d.weekday() < 5 and d.isoformat() not in HOL:
            yield d
        d += timedelta(days=1)


def qx(age: int) -> float:
    return math.exp(-10.3 + 0.094 * age)


def members():
    """R1 (31 Mar 2026) membership: 4 active, 58 deferred, 71 pensioners, 9 dependants = 142; 12 pensioners insured."""
    rows = []
    def add(mid, status, age, sex, reserve, release, insured=False, note=None):
        rows.append({"member": mid, "status": status, "age": age, "sex": sex, "reserve_r1": q2(reserve),
                     "release_on_death": str(release), "insured": insured, "note": note})
    for i in range(4):
        add(f"A-{i+1:03d}", "ACTIVE", 52 + 3 * i, "F" if i % 2 else "M", 180000 + 25000 * i, 0.70)
    for i in range(58):
        age = 38 + (i * 7) % 27
        res = 60000 + RNG.randint(0, 220000)
        if i == 16:
            age, res = 54, 610000
        add(f"D-{i+1:03d}", "DEFERRED", age, "F" if i % 3 == 0 else "M", res, 0.70, note="CETV paid 9 Sep 2026" if i == 16 else None)
    for i in range(71):
        age = 62 + (i * 5) % 30
        res = 90000 + RNG.randint(0, 210000) - (age - 62) * 2500
        ins = i % 6 == 5
        if i == 0:
            age, res = 66, 960000
        add(f"P-{i+1:03d}", "PENSIONER", age, "M" if i % 4 else "F", max(res, 40000), 0.60 if i % 4 else 0.85, ins,
            "former finance director" if i == 0 else None)
    for i in range(9):
        add(f"S-{i+1:03d}", "DEPENDANT", 70 + 2 * i, "F", 45000 + RNG.randint(0, 60000), 1.00)
    rows[-1]["reserve_r1"] = "412000.00"; rows[-1]["age"] = 74; rows[-1]["note"] = "widow of former chief executive (pension from Nov 2025)"
    special = {"P-001", "D-017", "S-009"}
    others = [r for r in rows if not r["insured"] and r["member"] not in special]
    target = D("19200000") - sum(D(r["reserve_r1"]) for r in rows if r["member"] in special)
    s = target / sum(D(r["reserve_r1"]) for r in others)
    for r in others:
        r["reserve_r1"] = q2(D(r["reserve_r1"]) * s)
    drift = target - sum(D(r["reserve_r1"]) for r in others)
    others[-2]["reserve_r1"] = q2(D(others[-2]["reserve_r1"]) + drift)
    for r in rows:
        if r["insured"]:
            r["reserve_r1"] = q2(D(r["reserve_r1"]) * D("2.3"))
    for r in rows:
        r["reserve_v0"] = None if r["member"] == "S-009" else q2(D(r["reserve_r1"]) / G)
        r["q_r1"] = f"{qx(r['age']):.6f}"
        r["q_v0"] = None if r["member"] == "S-009" else f"{qx(r['age'] - 1):.6f}"
    return rows


G = D("1.0230")


def main() -> int:
    mem = members()
    insured_sum = sum(D(r["reserve_r1"]) for r in mem if r["insured"])
    # market: anchors and daily path 31 Mar 2026 .. 30 Oct 2026
    days = list(bdays(date(2026, 3, 31), date(2026, 10, 30)))
    y, pi, eq, corp, ldi, dgf = 4.30, 3.30, 100.0, 100.0, 100.0, 100.0
    series = []
    for k, d in enumerate(days):
        if k:
            dy = RNG.gauss(0.0016, 0.035)
            dpi = RNG.gauss(-0.0004, 0.012)
            y += dy; pi += dpi
            eq *= 1 + RNG.gauss(0.0003, 0.009)
            corp *= 1 - 0.07 * dy + RNG.gauss(0.0001, 0.0006)
            ldi *= 1 - 0.30 * dy + 0.20 * dpi + RNG.gauss(0, 0.002)
            dgf *= 1 + RNG.gauss(0.0002, 0.0045)
        series.append({"date": d.isoformat(), "gilt_15y": q4(y), "breakeven_15y": q4(pi), "EQ_IDX": q4(eq), "CORP_IDX": q4(corp),
                       "LDI_IDX": q4(ldi), "DGF_PROXY": q4(dgf)})
    ctx = {
        "fixture_id": "CH26-1.0.0", "created": "2026-12-13",
        "synthetic_label": "SYNTHETIC: every person, plan, figure, date and decision in this fixture is invented for teaching",
        "consumes": {"CH25": oc.fingerprint(), "CH22_policy": json.loads((ROOT / "code/ch22_data_permissions/fixture_ch22.json").read_text(encoding="utf-8"))["policy"]},
        "holidays": HOL,
        "plan": {"code": "WBS", "name": "Wyvern Building Society Staff Pension Scheme", "sponsor": "Wyvern Building Society",
                 "status": "closed to new entrants 2009; four members still accruing", "currency": "GBP",
                 "trustees": {"J. Penrose": "TRUSTEE_CHAIR", "A. Lyle": "MEMBER_NOMINATED_TRUSTEE", "D. Fenwick": "EMPLOYER_NOMINATED_TRUSTEE"},
                 "secretary": {"S. Marchetti": "SCHEME_SECRETARY_AND_ADMINISTRATOR"},
                 "others": {"H. Rahman": "SCHEME_ACTUARY", "C. Doyle": "SOCIETY_FINANCE_DIRECTOR", "Coombe Pensions Administration": "THIRD_PARTY_ADMINISTRATOR"},
                 "reviewer": "Plan administrator (S. Marchetti, Coombe Pensions Administration, SYNTHETIC)",
                 "meeting": "2026-11-12", "board_request": "2026-07-01"},
        "liability_bases": [
            {"id": "V0", "kind": "TRIENNIAL_VALUATION", "effective": "2025-03-31", "received": "2026-02-20", "signed_by": "H. Rahman",
             "tp_uninsured": None, "tp_insured": q2(insured_sum / G), "assets": "20940000.00",
             "discount_margin": "1.10", "gilt_at_effective": "4.45", "breakeven_at_effective": "3.40",
             "duration_disclosed": "14", "duration_rounding": "0.5", "inflation_linked_share": "0.65", "inflation_duration_disclosed": "12",
             "inflation_duration_rounding": "0.5", "outgo_uninsured_pa": "720000.00"},
            {"id": "R1", "kind": "ACTUARIAL_REPORT", "effective": "2026-03-31", "received": "2026-09-14", "signed_by": "H. Rahman",
             "tp_uninsured": None, "tp_insured": q2(insured_sum), "assets": None,
             "discount_margin": "1.10", "gilt_at_effective": "4.30", "breakeven_at_effective": "3.30",
             "duration_disclosed": "14", "duration_rounding": "0.5", "inflation_linked_share": "0.65", "inflation_duration_disclosed": "12",
             "inflation_duration_rounding": "0.5", "outgo_uninsured_pa": "730000.00"}],
        "members_r1": mem,
        "exits_before_r1": [
            {"member": "P-X01", "status": "PENSIONER", "age": 79, "reserve_v0": "1180000.00", "release_on_death": "0.60", "event": "DEATH", "date": "2025-11-07", "known": "2025-11-10", "note": "former chief executive; widow S-009 from Nov 2025"},
            {"member": "P-X02", "status": "PENSIONER", "age": 88, "reserve_v0": "61000.00", "release_on_death": "0.60", "event": "DEATH", "date": "2025-06-30"},
            {"member": "P-X03", "status": "PENSIONER", "age": 91, "reserve_v0": "38000.00", "release_on_death": "1.00", "event": "DEATH", "date": "2025-09-12"},
            {"member": "P-X04", "status": "PENSIONER", "age": 84, "reserve_v0": "72000.00", "release_on_death": "0.60", "event": "DEATH", "date": "2026-01-19"},
            {"member": "P-X05", "status": "PENSIONER", "age": 86, "reserve_v0": "55000.00", "release_on_death": "0.60", "event": "DEATH", "date": "2026-02-27"},
            {"member": "D-X06", "status": "DEFERRED", "age": 51, "reserve_v0": "248000.00", "release_on_death": "0.70", "event": "TRANSFER_OUT", "date": "2025-07-21", "cetv": "236000.00"},
            {"member": "D-X07", "status": "DEFERRED", "age": 47, "reserve_v0": "196000.00", "release_on_death": "0.70", "event": "TRANSFER_OUT", "date": "2025-10-02", "cetv": "184000.00"},
            {"member": "D-X08", "status": "DEFERRED", "age": 56, "reserve_v0": "305000.00", "release_on_death": "0.70", "event": "TRANSFER_OUT", "date": "2026-02-10", "cetv": "292000.00"}],
        "market_anchor_2025": {"date": "2025-03-31", "gilt_15y": "4.45", "breakeven_15y": "3.40"},
        "market": series,
        "funds": [
            {"fund": "EQ", "name": "Global equity index fund", "pricing": "DAILY", "proxy": "EQ_IDX", "tracking_error_pa": "0.005"},
            {"fund": "DGF", "name": "Diversified growth fund", "pricing": "DAILY", "proxy": "DGF_PROXY", "tracking_error_pa": "0.05"},
            {"fund": "LDI", "name": "LDI pooled fund", "pricing": "WEEKLY", "proxy": "LDI_IDX", "tracking_error_pa": "0.03"},
            {"fund": "CORP", "name": "Corporate bond fund", "pricing": "DAILY", "proxy": "CORP_IDX", "tracking_error_pa": "0.01"},
            {"fund": "PROP", "name": "Pooled property fund", "pricing": "MONTHLY", "proxy": None, "volatility_pa": "0.10"},
            {"fund": "CASH", "name": "Trustee bank account", "pricing": "BANK_STATEMENT", "proxy": None, "volatility_pa": "0"}],
        "statements": [],
        "cashflows": [],
        "events": [{"event_id": "EV-01", "kind": "TRANSFER_OUT", "member": "D-017", "date": "2026-09-09", "known": "2026-09-09", "cetv": "586400.00",
                    "note": "single CETV paid from the trustee bank account; not in any statement until 30 Sep (received 23 Oct)"}],
        "policy": {"z": "2", "method_error_pa": "0.0025", "experience_fallback_pa": "0.02", "trading_days_pa": 252, "stale_share_max": "0.20",
                   "ladder": [["DAILY_POINT_2DP", "0.05"], ["DAILY_POINT_1DP", "0.5"], ["DAILY_RANGE", "2.5"], ["MONTHLY_RANGE", "5.0"]],
                   "else": "QUARTERLY_ONLY", "event_materiality_assets": "0.01", "report_due_months": 12, "receipt_limit_months_report": 12,
                   "receipt_limit_months_valuation": 15},
        "window": {"start": "2026-07-01", "end": "2026-10-30"},
    }
    cf = []
    for mth in range(4, 11):
        d15 = date(2026, mth, 15)
        while d15.weekday() >= 5 or d15.isoformat() in HOL:
            d15 += timedelta(days=1)
        cf.append({"date": d15.isoformat(), "kind": "DEFICIT_CONTRIBUTION", "amount": "45000.00"})
        last = [d for d in bdays(date(2026, mth, 1), date(2026, mth, 28) + timedelta(days=4)) if d.month == mth][-1]
        cf.append({"date": last.isoformat(), "kind": "PENSIONS_PAID_UNINSURED", "amount": "-60833.33"})
    # statements: generated from proxies with tracking noise (31 Mar, 30 Jun, 30 Sep 2026)
    mk = {r["date"]: r for r in series}
    vals = {"EQ": 4310000.0, "DGF": 3260000.0, "LDI": 5440000.0, "CORP": 1990000.0, "PROP": 2280000.0, "CASH": 1012400.0}
    stm = [("2026-03-31", "2026-04-23"), ("2026-06-30", "2026-07-24"), ("2026-09-30", "2026-10-23")]
    prev = None
    for k, (asat, rec) in enumerate(stm):
        if prev:
            for f in ctx["funds"]:
                if f["proxy"]:
                    ratio = float(mk[asat][f["proxy"]]) / float(mk[prev][f["proxy"]])
                    vals[f["fund"]] *= ratio * (1 + RNG.gauss(0, float(f["tracking_error_pa"]) * 0.5))
                elif f["fund"] == "PROP":
                    vals["PROP"] *= 1 + RNG.gauss(0.004, 0.05)
            vals["CASH"] += sum(float(c["amount"]) for c in cf if prev < c["date"] <= asat)
            vals["CASH"] -= sum(float(e["cetv"]) for e in ctx["events"] if prev < e["date"] <= asat)
        ctx["statements"].append({"statement_id": f"CS-{asat}", "as_at": asat, "received": rec, "holdings": {f: q2(v) for f, v in vals.items()}})
        prev = asat
    ctx["cashflows"] = cf
    for x in ctx["exits_before_r1"]:
        x["q_v0"] = f"{qx(x['age']):.6f}"
        x.setdefault("known", x["date"])
    ctx["cetv_quotes"] = [{"member": "D-017", "issued": "2026-06-02", "amount": "586400.00"},
                          {"member": "D-005", "issued": "2026-01-14", "amount": "30100.00"},
                          {"member": "D-022", "issued": "2026-03-03", "amount": "28400.00"},
                          {"member": "D-031", "issued": "2026-05-19", "amount": "26200.00"},
                          {"member": "D-040", "issued": "2026-07-08", "amount": "24800.00"},
                          {"member": "D-052", "issued": "2026-08-25", "amount": "21500.00"}]

    L = True
    def fc(cid, title, date_, cad, base, stmt, shown, labels=True, events=True, basis="TECHNICAL_PROVISIONS", drop=(), as_at=None, exp=None, code=None):
        return {"id": cid, "title": title, "plan": "WBS", "measure": "FUNDING_RATIO", "date": date_, "cadence_claimed": cad, "as_at": as_at,
                "base": base, "statement": stmt, "basis": basis, "labels": labels, "events_applied": events, "drop": list(drop), "shown": shown,
                "expected": exp, "expected_code": code}
    P = lambda v, dec: {"kind": "POINT", "value": v, "lo": None, "hi": None, "decimals": dec}
    R = lambda lo, hi, dec=0: {"kind": "RANGE", "value": None, "lo": lo, "hi": hi, "decimals": dec}
    ctx["candidates"] = [
        fc("C01", "Board dashboard tile: funding level to two decimals, no band", "2026-10-15", "DAILY", "R1", "CS-2026-06-30", P("98.74", 2), exp="REVISE", code="UNSUPPORTED_PRECISION"),
        fc("C02", "Daily range, whole points, labelled", "2026-10-15", "DAILY", "R1", "CS-2026-06-30", R("96", "101"), exp="PUBLISH"),
        fc("C03", "Daily range from a market-only band", "2026-10-15", "DAILY", "R1", "CS-2026-06-30", R("97", "101"), exp="REVISE", code="BAND_TOO_NARROW"),
        fc("C04", "Daily range on the 2025 valuation base", "2026-08-20", "DAILY", "V0", "CS-2026-06-30", R("92", "98"), exp="WITHHOLD", code="DAILY_NOT_SUPPORTED"),
        fc("C05", "Month-end range, 28 August", "2026-08-28", "MONTH_END", "V0", "CS-2026-06-30", R("92", "98"), exp="PUBLISH"),
        fc("C06", "Month-end range to one decimal, 31 July", "2026-07-31", "MONTH_END", "V0", "CS-2026-06-30", R("92.8", "98.3", 1), exp="REVISE", code="UNSUPPORTED_PRECISION"),
        fc("C07", "Daily range without the 9 September transfer", "2026-09-18", "DAILY", "R1", "CS-2026-06-30", R("95", "100"), events=False, exp="WITHHOLD", code="UNPRICED_EVENT"),
        fc("C08", "Daily range still on the 2025 base after the report arrived", "2026-09-16", "DAILY", "V0", "CS-2026-06-30", R("92", "99"), exp="WITHHOLD", code="SUPERSEDED_BASE"),
        fc("C09", "Daily range on the 2026 report before it was received", "2026-09-10", "DAILY", "R1", "CS-2026-06-30", R("95", "100"), exp="WITHHOLD", code="BACKDATED_KNOWLEDGE"),
        fc("C10", "Statement-date figure at 30 September, on receipt", "2026-10-23", "STATEMENT", "R1", "CS-2026-09-30", R("95", "99"), as_at="2026-09-30", exp="PUBLISH"),
        fc("C11", "Statement-date figure at 30 September, before receipt", "2026-10-20", "STATEMENT", "R1", "CS-2026-09-30", R("95", "99"), as_at="2026-09-30", exp="WITHHOLD", code="BACKDATED_KNOWLEDGE"),
        fc("C12", "Daily range without dates or roll-forward flag", "2026-10-15", "DAILY", "R1", "CS-2026-06-30", R("96", "101"), labels=False, exp="REVISE", code="PERIOD_LABEL_MISSING"),
        fc("C13", "Assets over buy-out liabilities labelled as funding level", "2026-10-15", "DAILY", "R1", "CS-2026-06-30", R("70", "76"), basis="MIXED_BUYOUT", exp="WITHHOLD", code="BASIS_CONFLATION"),
        fc("C14", "Daily range with the disclosed duration missing", "2026-10-15", "DAILY", "R1", "CS-2026-06-30", R("96", "101"), drop=("DURATION",), exp="WITHHOLD", code="MIN_INFO_MISSING"),
        fc("C15", "Daily range with staleness counted from statement receipt", "2026-09-25", "DAILY", "R1", "CS-2026-06-30", R("96", "100"), exp="REVISE", code="BAND_TOO_NARROW"),
        fc("C16", "Daily point to one decimal with its band", "2026-10-15", "DAILY", "R1", "CS-2026-06-30", {"kind": "POINT", "value": "98.7", "lo": "96.5", "hi": "101.0", "decimals": 1}, exp="REVISE", code="UNSUPPORTED_PRECISION"),
        fc("C17", "Month-end range on a mid-month date", "2026-08-14", "MONTH_END", "V0", "CS-2026-06-30", R("92", "98"), exp="WITHHOLD", code="NOT_A_PUBLICATION_DATE"),
        {"id": "C18", "title": "Northbridge funding level", "plan": "NB_DC", "measure": "FUNDING_RATIO", "date": "2026-10-15", "expected": "WITHHOLD", "expected_code": "DC_NOT_APPLICABLE"},
        {"id": "C19", "title": "Northbridge default fund value with unit-price date", "plan": "NB_DC", "measure": "DC_POT_VALUE", "date": "2026-10-15", "value": "125614037.08", "price_date": "2026-10-14", "expected": "PUBLISH", "expected_code": None},
        {"id": "C20", "title": "Northbridge default fund value without its price date", "plan": "NB_DC", "measure": "DC_POT_VALUE", "date": "2026-10-15", "value": "125614037.08", "price_date": None, "expected": "REVISE", "expected_code": "PERIOD_LABEL_MISSING"},
        {"id": "C21", "title": "Membership by status, all cells", "plan": "WBS", "measure": "TABLE", "table": "T-STATUS", "date": "2026-11-12", "published": {"ACTIVE": 4, "DEFERRED": 58, "DEPENDANT": 9, "PENSIONER": 71}, "expected": "REVISE", "expected_code": "SMALL_CELL"},
        {"id": "C22", "title": "Membership by status, actives suppressed alone", "plan": "WBS", "measure": "TABLE", "table": "T-STATUS", "date": "2026-11-12", "published": {"ACTIVE": None, "DEFERRED": 58, "DEPENDANT": 9, "PENSIONER": 71}, "expected": "REVISE", "expected_code": "DIFFERENCING"},
        {"id": "C23", "title": "Transfer value quotations: count and total", "plan": "WBS", "measure": "TABLE", "table": "T-QUOTES", "date": "2026-11-12", "published": {"QUOTATIONS": "717400.00"}, "expected": "REVISE", "expected_code": "DOMINANCE"},
        {"id": "C24", "title": "Largest individual liability", "plan": "WBS", "measure": "EXTREME", "stat": "MAX", "date": "2026-11-12", "expected": "WITHHOLD", "expected_code": "EXTREME_STATISTIC"},
        {"id": "C25", "title": "Exits in the year by type, with amounts", "plan": "WBS", "measure": "TABLE", "table": "T-EXITS", "date": "2026-11-12", "published": {"DEATH": "858800.00", "TRANSFER_OUT": "712000.00"}, "expected": "REVISE", "expected_code": "SMALL_CELL"},
    ]
    ctx["northbridge"] = {"plan": "NB_DC", "institution": "Northbridge Retail Bank", "kind": "DC",
                          "default_fund": "NB Lifestyle Growth", "unit_prices": [
                              {"price_date": "2026-10-13", "published": "2026-10-14T07:30:00", "price": "2.4185"},
                              {"price_date": "2026-10-14", "published": "2026-10-15T07:30:00", "price": "2.4231"},
                              {"price_date": "2026-10-15", "published": "2026-10-16T07:30:00", "price": "2.4199"}],
                          "units_in_default_fund": "51840220.000"}
    OUT.write_text(json.dumps(ctx, indent=1) + "\n", encoding="utf-8")
    print("written", OUT, len(series), "market days", len(mem), "members", "insured", insured_sum)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
