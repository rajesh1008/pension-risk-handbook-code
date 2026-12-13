#!/usr/bin/env python3
"""Independent oracle for the Chapter 6 census lab (fixture CH6-1.0.0).

It never imports the lab. Different encodings throughout: rows are sorted once and scanned as a
stream; dates are compared as ISO strings; completed years are counted by stepping anniversaries;
pension arithmetic is integer pounds with an exactness check; rules are a flat table of lambdas;
transfer de-duplication is done with a canonical-signature counter rather than grouping.
"""
from __future__ import annotations

import json
from pathlib import Path

FIXTURE = Path(__file__).with_name("fixture_ch06.json")


def fx() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def years_between(start: str, end: str) -> int:
    y0, m0, d0 = (int(x) for x in start.split("-"))
    n = 0
    while True:
        y = y0 + n + 1
        if f"{y:04d}-{m0:02d}-{d0:02d}" <= end:
            n += 1
        else:
            return n


def snapshot(rows, vd, cutoff):
    disp, chosen = {}, {}
    for r in sorted(rows, key=lambda r: (r["member_token"], r["effective_from"], r["known_at"], r["row_id"])):
        if r["known_at"] > cutoff:
            disp[r["row_id"]] = "NOT_YET_KNOWN"
        elif r["effective_from"] > vd:
            disp[r["row_id"]] = "FUTURE_EFFECTIVE"
        else:
            prev = chosen.get(r["member_token"])
            if prev is not None:
                disp[prev["row_id"]] = "SUPERSEDED"
            chosen[r["member_token"]] = r
            disp[r["row_id"]] = "SELECTED"
    return chosen, disp


def rule_table(data, closed_from=None, closed_to_accrual=False):
    vd, mina = data["valuation_date"], data["min_entry_age_years"]
    amt = {"ACTIVE": "pensionable_salary", "DEFERRED": "preserved_pension", "RETIRED": "pension_in_payment"}
    return [
        ("DQ01", lambda r: not r["service_start"] or int(r["service_start"][:4]) - r["birth_year"] < mina),
        ("DQ02", lambda r: bool(r["status_date"] and r["service_start"] and r["status_date"] < r["service_start"])),
        ("DQ03", lambda r: r["status"] == "ACTIVE" and (r["pension_in_payment"] or 0) > 0),
        ("DQ04", lambda r: r[amt[r["status"]]] is None or r[amt[r["status"]]] < 0
                 or (r["status"] != "DEFERRED" and r[amt[r["status"]]] == 0)),
        ("DQ05", lambda r: bool((r["service_start"] and r["service_start"] > vd) or (r["status_date"] and r["status_date"] > vd))),
        ("DQ06", lambda r: bool(closed_from and r["status"] == "ACTIVE" and r["service_start"] >= closed_from)),
        ("DQ07", lambda r: closed_to_accrual and r["status"] == "ACTIVE"),
        ("DQ08", lambda r: r["status"] != "ACTIVE" and not r["status_date"]),
    ]


def transfers(trs, valid_tokens):
    sig_first, out, near = {}, {}, []
    keys = {}
    for t in trs:
        keys.setdefault((t["source_ref"], t["received_date"]), set()).add((t["amount_gbp"], t["credited_pension_pa"]))
    for t in sorted(trs, key=lambda t: t["transfer_id"]):
        k = (t["source_ref"], t["received_date"])
        if len(keys[k]) > 1:
            out[t["transfer_id"]] = "QUARANTINED"
            continue
        if k not in sig_first:
            sig_first[k] = t
            out[t["transfer_id"]] = "ACCEPTED" if t["member_token"] in valid_tokens else "QUARANTINED"
        elif sig_first[k]["member_token"] == t["member_token"]:
            out[t["transfer_id"]] = "REPAIRED_DUPLICATE"
        else:
            out[t["transfer_id"]] = "QUARANTINED_CROSS"
    for k, v in keys.items():
        if len(v) > 1:
            cr = sorted(x[1] for x in v)
            near.append((k[0], cr[0], cr[-1]))
    return out, near


def census(data, rows=None, trs=None, closed_from="__plan__", closed_to_accrual=False, cutoff=None):
    rows = data["census_rows"] if rows is None else rows
    trs = data["transfers_in"] if trs is None else trs
    if closed_from == "__plan__":
        closed_from = data["plan"].get("closed_to_new_entrants_from")
    chosen, disp = snapshot(rows, data["valuation_date"], cutoff or data["known_at_cutoff"])
    table = rule_table(data, closed_from, closed_to_accrual)
    q, valid = {}, {}
    for tok, r in chosen.items():
        hits = [c for c, f in table if f(r)]
        (q.__setitem__(tok, hits) if hits else valid.__setitem__(tok, r))
    tdisp, near = transfers(trs, set(valid))
    credit = {}
    for t in trs:
        if tdisp[t["transfer_id"]] == "ACCEPTED":
            credit[t["member_token"]] = credit.get(t["member_token"], 0) + t["credited_pension_pa"]
    for t in trs:
        tok = t["member_token"]
        if tdisp[t["transfer_id"]] == "QUARANTINED_CROSS" and tok in valid and not valid[tok]["preserved_pension"] \
                and not valid[tok]["pensionable_salary"] and tok not in credit:
            q[tok] = ["DQ09"]
            del valid[tok]
    tdisp = {k: ("QUARANTINED" if v == "QUARANTINED_CROSS" else v) for k, v in tdisp.items()}
    acc = {}
    for tok, r in valid.items():
        if r["status"] == "ACTIVE":
            n, rem = divmod(r["pensionable_salary"] * years_between(r["service_start"], data["valuation_date"]), 60)
            assert rem == 0, "fixture chosen so that 60ths are exact"
            own = n
        elif r["status"] == "DEFERRED":
            own = r["preserved_pension"]
        else:
            own = r["pension_in_payment"]
        acc[tok] = (r["status"], r["birth_year"], own + (credit.get(tok, 0) if r["status"] != "RETIRED" else 0),
                    r["pensionable_salary"] if r["status"] == "ACTIVE" else 0, r.get("dependant_data"))
    return {"disp": disp, "quarantined": q, "accepted": acc, "transfers": tdisp, "near": near}


def totals(c, factors):
    out = {}
    for s in ("ACTIVE", "DEFERRED", "RETIRED"):
        ms = [v for v in c["accepted"].values() if v[0] == s]
        p = sum(v[2] for v in ms)
        out[s] = (len(ms), p, p * factors[s], sum(v[3] for v in ms))
    out["TOTAL"] = (sum(v[0] for v in out.values()), sum(v[1] for v in out.values()), sum(v[2] for v in out.values()))
    return out


def cells(c, data, k):
    vy = int(data["valuation_date"][:4])
    grid = {}
    for s, by, *_ in c["accepted"].values():
        age = vy - by
        band = next(b[0] for b in data["age_bands"] if b[1] <= age <= b[2])
        grid[(s, band)] = grid.get((s, band), 0) + 1
    shown = {}
    for s in ("ACTIVE", "DEFERRED", "RETIRED"):
        row = {b[0]: grid.get((s, b[0]), 0) for b in data["age_bands"]}
        small = [b for b, n in row.items() if 0 < n < k]
        if len(small) == 1:
            others = sorted((n, b) for b, n in row.items() if n >= k)
            if others:
                small.append(others[0][1])
        for b, n in row.items():
            shown[(s, b)] = f"<{k}" if b in small else n
    return shown


def expected() -> dict:
    data = fx()
    c = census(data)
    t = totals(c, data["capitalisation_factors"])
    c2 = census(data, cutoff="2026-06-30")
    t2 = totals(c2, data["capitalisation_factors"])
    ml = data["institutions"]["mercia_mldb"]
    cm = census(data, rows=ml["rows"], trs=[], closed_from=None, closed_to_accrual=True)
    au = {p["plan_id"]: census(data, rows=p["rows"], trs=[], closed_from=None) for p in data["institutions"]["aurelia"]["plans"]}
    nb = data["institutions"]["northbridge"]["rows"]
    contrib = [r for r in nb if r["status"] == "ACTIVE_CONTRIBUTING"]
    act = {tok for tok, r in snapshot(data["census_rows"], data["valuation_date"], data["known_at_cutoff"])[0].items() if r["status"] == "ACTIVE"}
    pay = {r["member_token"] for r in data["payroll_feed"]["rows"]}
    d = data["headcount_dispute"]
    return {
        "dispositions": c["disp"], "quarantined": c["quarantined"], "accepted_tokens": sorted(c["accepted"]),
        "transfers": c["transfers"], "near_duplicates": c["near"], "totals": t, "totals_cutoff_2026_06_30": t2,
        "cells": cells(c, data, data["small_cell_threshold"]),
        "payroll": {"matched": sorted(act & pay), "census_only": sorted(act - pay), "payroll_only": sorted(pay - act)},
        "dispute_gap": d["hr_active_headcount"] - d["admin_active_count"],
        "dispute_explained": sum(x["effect_on_hr_minus_admin"] for x in d["components"]),
        "mldb": {"quarantined": cm["quarantined"], "totals": totals(cm, data["capitalisation_factors"])},
        "aurelia": {k: totals(v, data["capitalisation_factors"]) for k, v in au.items()},
        "northbridge": {"contributing": len(contrib),
                        "due": sum(r["employee_contribution"] + r["employer_contribution"] for r in contrib),
                        "late": sum(1 for r in contrib if not r["received_date"] or r["received_date"] > r["due_date"])},
    }


if __name__ == "__main__":
    e = expected()
    print(json.dumps({k: e[k] for k in ("quarantined", "transfers", "near_duplicates")}, indent=1))
    print({k: v for k, v in e["totals"].items()})
