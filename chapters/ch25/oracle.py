#!/usr/bin/env python3
"""Independent oracle for Chapter 25 (operating controls). Recomputes from the fixture, by different routes, every figure
and decision the engine reports, and runs the engine with planted bugs (a), (b) and (c) to show each is caught.
Python 3.13 standard library only."""
from __future__ import annotations

import hashlib
import itertools
import json
import re
import sys
from datetime import date, datetime, timedelta
from fractions import Fraction as Fr
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ch25_operating_controls import operating_controls as oc  # noqa: E402


def H(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def F(x: str) -> Fr:
    return Fr(x)


def r2(x: Fr) -> str:
    n = (abs(x) * 100 + Fr(1, 2)).__floor__()
    s = "-" if x < 0 else ""
    return f"{s}{n // 100}.{n % 100:02d}"


def r4(x: Fr) -> str:
    n = (abs(x) * 10000 + Fr(1, 2)).__floor__()
    s = "-" if x < 0 else ""
    return f"{s}{n // 10000}.{n % 10000:04d}"


class Cal:
    def __init__(self, fx):
        self.hol = set(fx["holidays"])
        d, self.days = date(2026, 1, 1), []
        while d.year == 2026:
            if d.weekday() < 5 and d.isoformat() not in self.hol:
                self.days.append(d.isoformat())
            d += timedelta(days=1)
        self.idx = {d: i for i, d in enumerate(self.days)}

    def after(self, a, b):
        return sum(1 for d in self.days if a[:10] < d <= b[:10])

    def nxt(self, a):
        return next(d for d in self.days if d > a[:10])

    def prv(self, a):
        return [d for d in self.days if d < a[:10]][-1]


def raw():
    with open(oc.FIXTURE, encoding="utf-8") as fh:
        return json.load(fh)


def checks(bugs=()) -> list[dict]:
    fx = raw()
    ctx = oc.load()
    cal = Cal(fx)
    out = []

    def chk(name, ok, detail=""):
        out.append({"check": name, "ok": bool(ok), "detail": detail})

    files = {f["file_id"]: f for f in fx["files"]}
    revs = {r["rev_id"]: r for r in fx["revisions"]}
    # 1 file integrity and component sums
    ok = all(H(f["content"]) == f["sha256"] for f in fx["files"])
    sums = all(sum(F(l.split(",")[2]) for l in f["content"].splitlines() if l.startswith("component,")) == F(f["total"]) for f in fx["files"])
    chk("O01 actuarial files hash and sum", ok and sums)
    # 2 both originals and corrections retained in the engine store
    ac = oc.acceptance_challenge(ctx, bugs)
    st = oc.store(ctx, bugs)
    want = set(files)
    chk("O02 every file version retained with its hash", set(st) == want and all(st[k]["sha256"] == files[k]["sha256"] for k in want),
        f"missing {sorted(want - set(st))}")
    # 3 as-known: an independent interval walk over the revisions
    def known(obj, d):
        chain = sorted([r for r in fx["revisions"] if r["object"] == obj and r["object_kind"] == "ACTUARIAL_FILE"], key=lambda r: r["effective_from"])
        cur = files[chain[0]["original"]["file_id"]] if d >= files[chain[0]["original"]["file_id"]]["signed_on"] else None
        for r in chain:
            if d >= r["effective_from"]:
                cur = files[r["corrected"]["file_id"]]
        return cur["total"] if cur else None
    probes = {d: known("PA.L.TECHNICAL_PROVISIONS", d) for d in ("2026-04-01", "2026-06-15", "2026-06-25", "2026-06-30")}
    chk("O03 as-known values agree", probes == ac["probes"], f"{probes} v {ac['probes']}")
    chk("O04 issued pack rebuilds with the figure it carried", probes["2026-06-15"] == fx["pa_v2_in_pack"]["value"] == ac["probes"]["2026-06-15"])
    # 5 restatement arithmetic
    A = F(fx["pa_assets_final"])
    v2, v3 = F(files["AF-PA-TP-2026-03-31-v2"]["total"]), F(files["AF-PA-TP-2026-03-31-v3"]["total"])
    e = oc.restatement_effects(ctx)
    chk("O05 Plan A restated ratio and deficit", (r4(A / v2 * 100), r4(A / v3 * 100), r2(A - v2), r2(A - v3), r2(v3 - v2)) ==
        (str(e["pa_ratio_v2"]), str(e["pa_ratio_v3"]), str(e["pa_net_v2"]), str(e["pa_net_v3"]), str(e["pa_tp_change"]) + ("" if "." in str(e["pa_tp_change"]) else "")))
    fxr = revs["REV-03"]
    eur = F(fxr["eur_net"])
    chk("O06 Aurelia translation restated", (r2(eur / F(fxr["original"]["value"])), r2(eur / F(fxr["corrected"]["value"]))) == (str(e["ace_net_old"]), str(e["ace_net_new"])))
    # 7 roll-forward before and after the rebase
    rf = fx["roll_forward"]
    pre = v3 + F(rf["interest"]) + F(rf["service"]) + F(rf["benefits"])
    post = pre + F(revs[rf["assumption_rev"]]["effect_at_as_at"])
    a, b = oc.roll_forward(ctx, "2026-06-30"), oc.roll_forward(ctx, "2026-07-03")
    chk("O07 roll-forward rebased only once authorised", r2(pre) == str(a["closing"]) and r2(post) == str(b["closing"]) and not a["assumption_applied"])
    # 8 decision rule
    rule = {"ERROR": lambda r: "NO_RESTATEMENT" if r.get("materiality") == "IMMATERIAL" else "RESTATE", "LATE_DATA": lambda r: "SUPERSEDE_PROVISIONAL",
            "ESTIMATE_CHANGE": lambda r: "REBASE", "INPUT_REVISED": lambda r: "REBASE", "TEXT_ERROR": lambda r: "CORRECT_TEXT",
            "FEED_CORRECTION": lambda r: "RESTATE", "POST_PERIOD_EVENT": lambda r: "NO_RESTATEMENT", "CORRECTED_BEFORE_ISSUE": lambda r: "REPLACE_BEFORE_ISSUE"}
    led = oc.ledger(ctx, bugs)
    chk("O08 decisions follow the reason for revision", all(rule[r["reason"]](r) == r["decision"] for r in fx["revisions"]) and all(not x["codes"] for x in led))
    # 9 authority by role, independently
    def auth_ok(r, by):
        key = "TECHNICAL_PROVISIONS" if r["object_kind"] == "ACTUARIAL_FILE" else r["object_kind"]
        groups = fx["authority_rules"].get(key, {}).get(r["decision"])
        roles = {fx["people"].get(p) for p in by}
        return groups is not None and all(set(g) & roles for g in groups)
    gov_ok = all(auth_ok(r, r["authorised_by"]) for r in fx["revisions"])
    cand = {c["id"]: c for c in fx["candidates"]}
    k05 = auth_ok(revs["REV-06"], cand["K05"]["op"]["authorised_by"])
    k22 = auth_ok(revs["REV-05"], cand["K22"]["op"]["authorised_by"])
    rows = {r["id"]: r for r in ac["rows"]}
    chk("O09 authority checked by role", gov_ok and not k05 and not k22 and rows["K05"]["verdict"] == "REFUSE" and rows["K22"]["verdict"] == "REFUSE")
    # 10 candidates against the authored expectations; naive store
    chk("O10 acceptance candidates match expectations", all(rows[c["id"]]["verdict"] == c["expect"] and rows[c["id"]]["primary"] == c["primary"] for c in fx["candidates"]),
        str([i for i in rows if not rows[i]["ok"]]))
    nref = sum(c["expect"] == "REFUSE" for c in fx["candidates"])
    chk("O11 naive last-write-wins store accepts every refused operation and loses originals",
        len(ac["naive"]["false_accepts"]) == nref and set(ac["naive"]["files_kept"]) == {"AF-PA-TP-2026-03-31-v3", "AF-MLDB-TP-2026-03-31-v2"})
    # 12 frozen detection by grouping source timestamps
    mon = oc.monitor_all(ctx, bugs=bugs)
    upto = fx["monitor_window"]["to"] + "T09:00:00"
    det = {}
    for f in fx["feeds"]:
        obs = [o for o in sorted(f["observations"], key=lambda o: o["business_date"]) if o["arrived_at"] <= upto]
        for ts, grp in itertools.groupby(obs, key=lambda o: o["source_ts"]):
            g = list(grp)
            if len(g) >= 3:
                det[f["feed_id"]] = g[2]["arrived_at"]
    eng = {k: next((x["detected_at"] for x in m["findings"] if x["code"] == "FROZEN"), None) for k, m in mon.items()}
    chk("O12 frozen feeds detected from source timestamps", {k: v for k, v in eng.items() if v} == det, f"{det} v {eng}")
    # 13 staleness in business days against the tolerance
    st_ok = True
    for f in fx["feeds"]:
        cur = oc.feed_obs(f, upto)
        gen = [o for o in cur if o["source_ts"][:10] == o["business_date"]]
        exp = cal.prv(upto)
        s = cal.after(gen[-1]["business_date"], exp)
        st_ok &= mon[f["feed_id"]]["stale_bdays"] == s and mon[f["feed_id"]]["breach"] == (s > 2)
    chk("O13 staleness and breach per feed", st_ok)
    # 14 late minutes and gaps
    late = mon["FEED-MLDB-CUST"]["findings"]
    lm = [x for x in late if x["code"] == "LATE"]
    dl = cal.nxt("2026-06-19") + "T09:30:00"
    want_min = int((datetime.fromisoformat("2026-06-22T11:40:00") - datetime.fromisoformat(dl)).total_seconds() // 60)
    gaps = [x["business_date"] for x in mon["FEED-AUK-CUST"]["findings"] if x["code"] == "GAP"]
    chk("O14 late arrival and gap", len(lm) == 1 and lm[0]["minutes_late"] == want_min and gaps == ["2026-06-12"])
    chk("O15 stable-value fund raises no repeat or frozen flag", mon["FEED-NB-CASH"]["codes"] == [])
    # 16 drift with fractions
    d = oc.drift(ctx)
    pol = fx["drift_policy"]
    ok = True
    pcts = {"rolled": [], "proxy": []}
    for t, row in zip(fx["tracking"], d["rows"]):
        for m in ("rolled", "proxy"):
            p = (F(t[m]) - F(t["final"])) / F(t["final"]) * 100
            pcts[m].append(p)
            rag = "RED" if abs(p) > F(pol["red_pct"]) else "AMBER" if abs(p) > F(pol["amber_pct"]) else "GREEN"
            ok &= r4(p) == str(row[m]["pct"]) and rag == row[m]["rag"]
    ok &= r4(sum(pcts["rolled"]) / 4) == str(d["rolled"]["mean_pct"]) and d["rolled"]["bias"] and not d["proxy"]["bias"]
    chk("O16 private-markets estimate drift and bias", ok)
    # 17 change control by an independent rule table
    kinds = {a["artefact_id"]: a["kind"] for a in fx["registry"]}
    active = {a["artefact_id"]: a["version"] for a in fx["registry"] if a["status"] == "ACTIVE"}
    exp_out = {}
    for c in fx["changes"]:
        bad = (c["plan"] in fx["dc_plans"] and c.get("adds_db_measure")) or c["from"] != active[c["artefact_id"]] or \
              not [p for p in c["approved_by"] if p != c["requested_by"]] or \
              not any(fx["people"][p] in fx["approver_roles"][kinds[c["artefact_id"]]] for p in c["approved_by"] if p != c["requested_by"]) or \
              not c["tests_run"] or (c["class"] == "MATERIAL" and c["type"] == "NORMAL" and not c["parallel_run"]) or \
              (c["type"] == "NORMAL" and fx["freeze"]["from"] <= c["requested_on"] <= fx["freeze"]["to"])
        exp_out[c["cr_id"]] = "REFUSED" if bad else ("APPROVED_EMERGENCY" if c["type"] == "EMERGENCY" else "APPROVED")
    chk("O17 change requests", exp_out == {c["cr_id"]: c["outcome"] for c in oc.change_register(ctx)})
    chk("O18 registry: only the edited prompt fails its deployed hash",
        [a["artefact_id"] for a in fx["registry"] if a["status"] == "ACTIVE" and a["deployed_sha256"] != H(a["content"])] ==
        [r["artefact_id"] for r in oc.verify_registry(ctx) if r["code"]] == ["EXPLAIN-PROMPT"])
    # 19 escalation timeliness
    esc = {i["key"]: i for i in oc.escalation_check(ctx, bugs)}
    hm = esc.get("HASH_MISMATCH:EXPLAIN-PROMPT")
    deadline = cal.nxt(fx["registry_check_at"]) + fx["registry_check_at"][10:]
    chk("O19 escalation: prompt mismatch reached operational risk late", hm is not None and hm["status"] == "LATE" and
        fx["escalations"]["HASH_MISMATCH:EXPLAIN-PROMPT"]["ops_risk"] > deadline and
        sum(i["status"] == "LATE" for i in esc.values()) == 1)
    # 20 breakers: open durations and fallback days
    br = oc.breakers(ctx, bugs)
    pa_open = det.get("FEED-PA-CUST")
    close = next(a["at"] for a in fx["breaker_actions"] if a["component"] == "FEED-PA-CUST" and a["action"] == "CLOSE")
    hrs = (datetime.fromisoformat(close) - datetime.fromisoformat(pa_open)).total_seconds() / 3600 if pa_open else None
    chk("O20 Plan A feed breaker open interval", "FEED-PA-CUST" in br and br["FEED-PA-CUST"]["open_hours"] == hrs)
    fb = oc.fallback_days(ctx, bugs)["FEED-PA-CUST"]
    days = [dd for dd in cal.days if fx["monitor_window"]["from"] <= dd <= fx["monitor_window"]["to"]
            and pa_open and pa_open <= dd + "T09:00:00" < close]
    chk("O21 fallback served on every refresh while open", fb["fallback_days"] == days and fb["fallback_cell_days"] == 3 * len(days))
    # 22 audit chain recomputed
    al = oc.audit_log(ctx, bugs)
    prev = "0" * 64
    for x in al["chain"]:
        prev = H(prev + json.dumps(x["event"], sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str))
    chk("O22 audit chain head and tamper detection", prev[:16] == al["verify"]["head"] and al["tamper"]["first_bad"] == al["tampered_seq"]
        and set(al["by_plan"]) >= {"PLAN_A", "MLDB", "AUK", "ACE", "NB_DC"})
    # 23 period words against record dates; regrade; original hash matches the Chapter 24 grading register
    rv = revs["REV-08"]
    opening = date.fromisoformat("2026-03-31") - date.fromisoformat(next(r["period_end"] for r in fx["records"] if r["id"] == "MLDB.TP.RATIO_OPEN"))
    said_q = bool(re.search(r"\bin the quarter to\b", rv["original"]["text"])) and not re.search(r"\b(in|over) the quarter\b", rv["corrected"]["text"])
    g = oc.regrade(rv["corrected"]["text"])
    c24 = json.loads((HERE.parent / "ch24_committee_pack" / "fixture_ch24.json").read_text(encoding="utf-8"))
    gr = next(x for x in c24["gradings"] if x["grading_id"] == "GR-MLDB")
    chk("O23 MLDB period corrected and regraded", opening.days == 365 and said_q and g["verdict"] == "PASS" and H(rv["original"]["text"]) == gr["text_sha256"])
    # 24 attribution rebase recomputed with the Chapter 20 oracle's subset method
    from ch20_narrative_design import narrative_design as nd
    from ch20_narrative_design import oracle as o20
    C = nd.load()
    bi = {it["code"]: it for it in C["plan_a_tp_bridge"]["items"]}
    ov = {"RETURN_ON_ASSETS_EXCESS": {"a": oc.D(bi["RETURN_ON_ASSETS_EXCESS"]["a"]) + oc.D("529700.00") - oc.D("542000.00")}}
    b_ = nd.plan_a_bridge(C, ov)
    eff, tot = o20.shapley_masks(b_["A0"], b_["L0"], b_["items"])
    s, lo, hi = eff["FINANCIAL_ASSUMPTION_DISCOUNT"]
    q6 = lambda x: f"{float(x):.6f}"
    chk("O24 rebased attribution reproduced by subset method", [q6(s), q6(lo), q6(hi)] == revs["REV-05"]["corrected"]["estimate"]["discount"])
    # 25 exam cycles
    ex = oc.exam_cycles(ctx, bugs)
    sc = fx["exam5"]
    ok = True
    m = ex["main"]
    ok &= next(c for c in m["cells"] if c["cell"] == "MLDB.TP.RATIO.2026-06-30")["value"] == r4(F("828600.00") / F("917950.00") * 100)
    ok &= next(c for c in m["cells"] if c["cell"] == "MLDB.TP.NET.2026-06-30")["value"] == r2(F("828600.00") - F("917950.00"))
    for k in ("main", "change", "reassess"):
        s_ = sc[k]
        hm_ = sum(x["human_minutes"] for x in s_["steps"])
        fails = sum(1 for t, r in s_["dependency"]["calls"] if r == "FAIL" and t <= s_["cutoff"])
        ms = sum(x["machine_seconds"] for x in s_["steps"]) + fails * 120
        rec = sum(s_["recovery_minutes"][i["type"]] for i in ex[k]["incidents"])
        cost = Fr(hm_ + rec) * F(s_["cost"]["human_per_minute"]) + ms * F(s_["cost"]["machine_per_second"])
        ok &= r2(cost) == str(ex[k]["cost"]["assisted_cost"]) and ex[k]["deterministic"]["mismatches"] == 0
    ok &= ex["reassess"]["feed"]["stale_bdays"] == cal.after("2026-09-02", cal.prv(sc["reassess"]["cutoff"])) == 4
    ok &= ex["change"]["receipts"]["APPROVAL:TP_ESTIMATE"]["status"] == "RECOVERED" and ex["reassess"]["receipts"]["APPROVAL:TP_ESTIMATE"]["status"] == "UNRECOVERABLE"
    ok &= [m["status"], ex["change"]["status"], ex["reassess"]["status"]] == ["ISSUED", "ISSUED", "BLOCKED"]
    chk("O25 Applied Examination 5 cycles", ok)
    return out


def run(bugs=()) -> dict:
    cs = checks(bugs)
    return {"bugs": list(bugs), "passed": sum(c["ok"] for c in cs), "total": len(cs), "failed": [c["check"] for c in cs if not c["ok"]]}


def main() -> int:
    base = run()
    print(json.dumps(base, indent=1))
    for b in ("a", "b", "c"):
        print(b, run((b,))["failed"])
    return 0 if base["passed"] == base["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
