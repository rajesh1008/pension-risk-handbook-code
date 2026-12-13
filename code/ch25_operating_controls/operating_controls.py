#!/usr/bin/env python3
"""Chapter 25 lab: operating controls for an assisted pension reporting process (SYNTHETIC).

Revision ledger with retained originals and as-known queries; restate / rebase / supersede / correct-and-regrade rules
with named authorities; versioned registry with deployed-hash verification and change control (freeze window, parallel
run, separation of approval); feed monitoring by source timestamp (frozen, late, gap, value repeat) with business-day
staleness against an impact tolerance; private-markets estimate drift; incidents and escalation timeliness; circuit
breakers with deterministic fallback and a role-checked kill switch; overrides; retention; a hash-chained audit log
across all four plans; the acceptance challenge (retain both an original and a corrected actuarial file) against a
last-write-wins store; an assisted-cycle runner for Applied Examination 5; and three planted bugs:
  (a) the revision store overwrites the original in place;
  (b) feed freshness is judged from arrival time, not the source timestamp;
  (c) authority is checked by counting authorisers, not by their roles.
Python 3.13 standard library only.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture_ch25.json"
sys.path.insert(0, str(HERE.parent))

EXPECTED_DECISION = {"CORRECTED_BEFORE_ISSUE": "REPLACE_BEFORE_ISSUE", "LATE_DATA": "SUPERSEDE_PROVISIONAL", "INPUT_REVISED": "REBASE",
                     "ESTIMATE_CHANGE": "REBASE", "TEXT_ERROR": "CORRECT_TEXT", "FEED_CORRECTION": "RESTATE",
                     "POST_PERIOD_EVENT": "NO_RESTATEMENT"}
PRIORITY = ("DC_NOT_APPLICABLE", "ISSUED_PACK_IMMUTABLE", "RETENTION", "HASH_MISMATCH", "ORIGINAL_NOT_RETAINED", "AS_AT_CHANGED",
            "BACKDATED_KNOWLEDGE", "RESTATE_ESTIMATE_CHANGE", "REBASE_ERROR", "NOT_AN_ERROR", "DECISION_MISMATCH", "SELF_AUTHORISED",
            "AUTHORITY_MISMATCH", "UNAUTHORISED_BEFORE_USE", "REGRADE_MISSING")
CODES = {
    "DC_NOT_APPLICABLE": "a defined benefit measure or revision requested for a defined contribution plan",
    "ISSUED_PACK_IMMUTABLE": "an issued pack may not be reissued; corrections go in an addendum or correction notice",
    "RETENTION": "the record is inside its retention period and may not be purged",
    "HASH_MISMATCH": "the recorded hash does not match the content",
    "ORIGINAL_NOT_RETAINED": "the revision would remove or overwrite the original",
    "AS_AT_CHANGED": "a restatement must keep the original as-at date",
    "BACKDATED_KNOWLEDGE": "a revision cannot be known before it was received",
    "RESTATE_ESTIMATE_CHANGE": "a change in an estimate is applied from its effective date, not back to the original as-at date",
    "REBASE_ERROR": "an error in a figure already issued must be restated, not merely rebased forward",
    "NOT_AN_ERROR": "a later event is recorded as new information, not as a restatement of the earlier period",
    "DECISION_MISMATCH": "the decision does not match the reason for revision",
    "SELF_AUTHORISED": "the requester is the only authoriser",
    "AUTHORITY_MISMATCH": "the authorisers do not hold the roles the decision requires",
    "UNAUTHORISED_BEFORE_USE": "the corrected figure would be used before its revision is authorised",
    "REGRADE_MISSING": "corrected commentary must be regraded (and pass the period check) before use",
}
CR_CODES = ("DC_NOT_APPLICABLE", "BASE_NOT_CURRENT", "SELF_APPROVAL", "APPROVER_ROLE", "TESTS_NOT_RUN", "NO_PARALLEL_RUN",
            "FREEZE_WINDOW", "EMERGENCY_UNDERSPECIFIED")
KIND_KEY = {"ACTUARIAL_FILE": "TECHNICAL_PROVISIONS"}


# ------------------------------------------------------------------ basics
def load(path: Path | None = None) -> dict:
    with open(path or FIXTURE, encoding="utf-8") as fh:
        fx = json.load(fh)
    fx["_hol"] = set(fx["holidays"])
    fx["_files"] = {f["file_id"]: f for f in fx["files"]}
    fx["_rev"] = {r["rev_id"]: r for r in fx["revisions"]}
    fx["_rec"] = {r["id"]: r for r in fx["records"]}
    return fx


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def q2(x: D) -> D:
    return x.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def is_bday(ctx: dict, d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in ctx["_hol"]


def next_bday(ctx: dict, iso: str) -> str:
    d = date.fromisoformat(iso[:10]) + timedelta(days=1)
    while not is_bday(ctx, d):
        d += timedelta(days=1)
    return d.isoformat()


def prev_bday(ctx: dict, iso: str) -> str:
    d = date.fromisoformat(iso[:10]) - timedelta(days=1)
    while not is_bday(ctx, d):
        d -= timedelta(days=1)
    return d.isoformat()


def bdays_after(ctx: dict, start: str, end: str) -> int:
    """Business days d with start < d <= end."""
    d, e, n = date.fromisoformat(start[:10]) + timedelta(days=1), date.fromisoformat(end[:10]), 0
    while d <= e:
        n += is_bday(ctx, d)
        d += timedelta(days=1)
    return n


def add_bdays(ctx: dict, iso_dt: str, n: int) -> str:
    d = iso_dt[:10]
    for _ in range(n):
        d = next_bday(ctx, d)
    return d + iso_dt[10:]


def role(ctx: dict, person: str) -> str | None:
    return ctx["people"].get(person)


def minutes(a: str, b: str) -> int:
    return int((datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() // 60)


# ------------------------------------------------------------------ revision ledger
def expected_decision(rev: dict) -> str:
    if rev["reason"] == "ERROR":
        return "NO_RESTATEMENT" if rev.get("materiality") == "IMMATERIAL" else "RESTATE"
    return EXPECTED_DECISION[rev["reason"]]


def required_roles(ctx: dict, rev: dict) -> list[list[str]] | None:
    rules = ctx["authority_rules"].get(KIND_KEY.get(rev["object_kind"], rev["object_kind"]), {})
    return rules.get(rev["decision"])


def corrected_content(ctx: dict, rev: dict) -> str | None:
    c = rev.get("corrected") or {}
    if "file_id" in c:
        f = ctx["_files"][c["file_id"]]
        return f["content"] + ("tampered\n" if rev.get("_tamper") else "")
    if "text" in c:
        return c["text"]
    return None


_GRADE_CACHE: dict = {}


def regrade(text: str) -> dict:
    """Regrade corrected commentary with the Chapter 23 grader against the MLDB chain at drafting time."""
    if text not in _GRADE_CACHE:
        from ch23_commentary_eval import commentary_eval as ce
        g = ce.grade_text(ce.load(), text, "MLDB", (), {}, {"case": "MLDB", "upto": "explain"})
        _GRADE_CACHE[text] = {"verdict": g["verdict"], "score": str(g["score"]), "codes": g["codes"]}
    return _GRADE_CACHE[text]


PERIOD_WORDS = (("in the quarter to", "QUARTER"), ("over the quarter", "QUARTER"), ("in the year to", "YEAR"), ("over the year", "YEAR"))


def period_check(ctx: dict, text: str, cites: list[str], as_at: str = "2026-03-31") -> dict:
    """Compare the period words in a commentary with the dates of the opening records it cites."""
    opens = [ctx["_rec"][c]["period_end"] for c in cites if c in ctx["_rec"] and ctx["_rec"][c]["period_end"]
             and ctx["_rec"][c]["period_end"] < as_at and ctx["_rec"][c]["period_start"] is None]
    span = max((date.fromisoformat(as_at) - date.fromisoformat(o)).days for o in opens) if opens else None
    implied = None if span is None else ("QUARTER" if 80 <= span <= 100 else "YEAR" if 350 <= span <= 380 else "OTHER")
    low = text.lower()
    used = sorted({k for w, k in PERIOD_WORDS if w in low})
    return {"span_days": span, "implied": implied, "used": used, "ok": implied is not None and used == [implied]}


MLDB_CITES = ["MLDB.HEDGE.RATIO", "MLDB.IAS19.NET", "MLDB.TP.NET", "MLDB.TP.NET_OPEN", "MLDB.TP.RATIO", "MLDB.TP.RATIO_OPEN"]


def check_revision(ctx: dict, rev: dict, bugs=()) -> list[str]:
    f: list[str] = []
    dc = rev["plan"] in ctx["dc_plans"] and (rev["object_kind"] in ("ACTUARIAL_FILE", "ASSUMPTION") or ".TP." in rev["object"])
    if dc:
        f.append("DC_NOT_APPLICABLE")
    if rev.get("_retain_original") is False and "a" not in bugs:
        f.append("ORIGINAL_NOT_RETAINED")
    orig = rev.get("original") or {}
    if "file_id" in orig:
        fo = ctx["_files"].get(orig["file_id"])
        if fo is None or sha(fo["content"]) != orig["sha256"] or fo["sha256"] != orig["sha256"]:
            f.append("HASH_MISMATCH")
    cc = corrected_content(ctx, rev)
    if cc is not None and sha(cc) != rev["corrected"]["sha256"]:
        f.append("HASH_MISMATCH")
    if rev.get("_as_at") and rev["_as_at"] != rev["as_at"]:
        f.append("AS_AT_CHANGED")
    if rev.get("_known_from") and rev["_known_from"] < rev["received"]:
        f.append("BACKDATED_KNOWLEDGE")
    exp = expected_decision(rev)
    if rev["decision"] != exp:
        if rev["reason"] in ("ESTIMATE_CHANGE", "INPUT_REVISED") and rev["decision"] == "RESTATE":
            f.append("RESTATE_ESTIMATE_CHANGE")
        elif rev["reason"] == "ERROR" and rev["decision"] == "REBASE":
            f.append("REBASE_ERROR")
        elif rev["reason"] == "POST_PERIOD_EVENT" and rev["decision"] == "RESTATE":
            f.append("NOT_AN_ERROR")
        else:
            f.append("DECISION_MISMATCH")
    if rev["decision"] == "REBASE" and rev["effective_from"] <= rev["as_at"]:
        f.append("RESTATE_ESTIMATE_CHANGE")
    auth = rev["authorised_by"]
    if rev["decision"] != "REPLACE_BEFORE_ISSUE" and rev["requested_by"] in auth and not [a for a in auth if a != rev["requested_by"]]:
        f.append("SELF_AUTHORISED")
    groups = required_roles(ctx, rev)
    if groups is None:
        f.append("AUTHORITY_MISMATCH")
    elif "c" in bugs:  # planted bug (c): count authorisers instead of checking their roles
        if len(set(auth)) < len(groups):
            f.append("AUTHORITY_MISMATCH")
    else:
        held = {role(ctx, a) for a in auth}
        if not all(held & set(g) for g in groups):
            f.append("AUTHORITY_MISMATCH")
    if rev.get("_use_on") and rev["_use_on"] < rev["authorised_on"]:
        f.append("UNAUTHORISED_BEFORE_USE")
    if rev["decision"] == "CORRECT_TEXT":
        if rev.get("_regraded") is False:
            f.append("REGRADE_MISSING")
        else:
            g = regrade(rev["corrected"]["text"])
            pc = period_check(ctx, rev["corrected"]["text"], MLDB_CITES)
            if g["verdict"] != "PASS" or not pc["ok"]:
                f.append("REGRADE_MISSING")
    return sorted(set(f), key=PRIORITY.index)


def ledger(ctx: dict, bugs=()) -> list[dict]:
    """The revision ledger in received order, each entry checked and hash-chained."""
    out, prev = [], "0" * 64
    for rev in sorted(ctx["revisions"], key=lambda r: (r["received"], r["rev_id"])):
        codes = check_revision(ctx, rev, bugs)
        body = {k: rev[k] for k in ("rev_id", "plan", "object", "object_kind", "reason", "decision", "received", "as_at",
                                    "authorised_by", "authorised_on", "effective_from")}
        body |= {"original_sha256": (rev.get("original") or {}).get("sha256"), "corrected_sha256": (rev.get("corrected") or {}).get("sha256"),
                 "expected_decision": expected_decision(rev), "required_roles": required_roles(ctx, rev), "codes": codes}
        h = sha(prev + canon(body))
        out.append(body | {"prev": prev, "hash": h})
        prev = h
    return out


def store(ctx: dict, bugs=()) -> dict:
    """Append-only file store: every version kept. Planted bug (a) overwrites the original in place."""
    st = {}
    for f in sorted(ctx["files"], key=lambda f: (f["signed_on"], f["file_id"])):
        key = f["plan"] + ":" + f["basis"] + ":" + f["as_at"]
        if "a" in bugs:
            st = {k: v for k, v in st.items() if v["_key"] != key}
        st[f["file_id"]] = {"content": f["content"], "sha256": sha(f["content"]), "_key": key}
    return st


def versions(ctx: dict, obj: str) -> list[dict]:
    """Bitemporal versions of an actuarial figure: value, as-at date, and the knowledge interval in which it was current."""
    revs = sorted([r for r in ctx["revisions"] if r["object"] == obj and r["object_kind"] == "ACTUARIAL_FILE"],
                  key=lambda r: r["effective_from"])
    if not revs:
        return []
    first = ctx["_files"][revs[0]["original"]["file_id"]]
    vs = [{"file_id": first["file_id"], "value": first["total"], "as_at": first["as_at"], "known_from": first["signed_on"], "known_to": None}]
    for r in revs:
        vs[-1]["known_to"] = r["effective_from"]
        fc = ctx["_files"][r["corrected"]["file_id"]]
        vs.append({"file_id": fc["file_id"], "value": fc["total"], "as_at": fc["as_at"], "known_from": r["effective_from"], "known_to": None})
    return vs


def as_known(ctx: dict, obj: str, knowledge: str, bugs=()) -> dict | None:
    vs = versions(ctx, obj)
    if "a" in bugs and vs:
        st = store(ctx, bugs)
        live = [v for v in vs if v["file_id"] in st]
        return live[-1] if live and knowledge >= vs[0]["known_from"] else None
    for v in vs:
        if v["known_from"] <= knowledge and (v["known_to"] is None or knowledge < v["known_to"]):
            return v
    return None


def restatement_effects(ctx: dict) -> dict:
    A = D(ctx["pa_assets_final"])
    v2, v3 = D("4784238.86"), D(ctx["_files"]["AF-PA-TP-2026-03-31-v3"]["total"])
    fx = ctx["_rev"]["REV-03"]
    eur = D(fx["eur_net"])
    net_old, net_new = q2(eur / D(fx["original"]["value"])), q2(eur / D(fx["corrected"]["value"]))
    auk = D(ctx["_rec"]["AUK.IAS19.NET"]["value"])
    return {"pa_tp_v2": v2, "pa_tp_v3": v3, "pa_tp_change": v3 - v2,
            "pa_ratio_v2": (A / v2 * 100).quantize(D("0.0001")), "pa_ratio_v3": (A / v3 * 100).quantize(D("0.0001")),
            "pa_net_v2": A - v2, "pa_net_v3": A - v3,
            "ace_net_old": net_old, "ace_net_new": net_new, "ace_change": net_new - net_old,
            "memo_old": net_old + auk, "memo_new": net_new + auk}


def roll_forward(ctx: dict, knowledge: str) -> dict:
    rf = ctx["roll_forward"]
    opening = as_known(ctx, "PA.L.TECHNICAL_PROVISIONS", knowledge)
    o = D(opening["value"])
    pre = o + D(rf["interest"]) + D(rf["service"]) + D(rf["benefits"])
    rev = ctx["_rev"][rf["assumption_rev"]]
    applied = knowledge >= rev["authorised_on"] and rf["closing_as_at"] >= rev["effective_from"]
    eff = D(rev["effect_at_as_at"]) if applied else D(0)
    return {"knowledge": knowledge, "opening_file": opening["file_id"], "opening": o, "before_assumption": pre,
            "assumption_applied": applied, "assumption_effect": eff, "closing": pre + eff}


# ------------------------------------------------------------------ registry and change control
def active_version(ctx: dict, aid: str) -> str | None:
    v = [a["version"] for a in ctx["registry"] if a["artefact_id"] == aid and a["status"] == "ACTIVE"]
    return v[0] if v else None


def verify_registry(ctx: dict) -> list[dict]:
    out = []
    for a in ctx["registry"]:
        ok_reg = sha(a["content"]) == a["sha256"]
        ok_dep = a["status"] != "ACTIVE" or a["deployed_sha256"] == a["sha256"]
        out.append({"artefact_id": a["artefact_id"], "version": a["version"], "status": a["status"], "registered_ok": ok_reg,
                    "deployed_ok": ok_dep, "code": None if ok_reg and ok_dep else "HASH_MISMATCH"})
    return out


def evaluate_change(ctx: dict, cr: dict) -> dict:
    kind = next(a["kind"] for a in ctx["registry"] if a["artefact_id"] == cr["artefact_id"])
    codes = []
    if cr["plan"] in ctx["dc_plans"] and cr.get("adds_db_measure"):
        codes.append("DC_NOT_APPLICABLE")
    if cr["from"] != active_version(ctx, cr["artefact_id"]):
        codes.append("BASE_NOT_CURRENT")
    others = [p for p in cr["approved_by"] if p != cr["requested_by"]]
    if not others:
        codes.append("SELF_APPROVAL")
    if not any(role(ctx, p) in ctx["approver_roles"][kind] for p in others):
        if others:
            codes.append("APPROVER_ROLE")
    if not cr["tests_run"]:
        codes.append("TESTS_NOT_RUN")
    if cr["class"] == "MATERIAL" and cr["type"] == "NORMAL" and not cr["parallel_run"]:
        codes.append("NO_PARALLEL_RUN")
    fz = ctx["freeze"]
    if cr["type"] == "NORMAL" and fz["from"] <= cr["requested_on"] <= fz["to"]:
        codes.append("FREEZE_WINDOW")
    if cr["type"] == "EMERGENCY":
        roles_ = {role(ctx, p) for p in cr["approved_by"]}
        if len(set(cr["approved_by"])) < 2 or "OPERATIONAL_RISK" not in roles_ or not cr.get("pir_due"):
            codes.append("EMERGENCY_UNDERSPECIFIED")
    codes = sorted(set(codes), key=CR_CODES.index)
    return {"cr_id": cr["cr_id"], "artefact_id": cr["artefact_id"], "type": cr["type"], "class": cr["class"],
            "outcome": "REFUSED" if codes else ("APPROVED_EMERGENCY" if cr["type"] == "EMERGENCY" else "APPROVED"),
            "codes": codes, "requested_on": cr["requested_on"]}


def change_register(ctx: dict) -> list[dict]:
    return [evaluate_change(ctx, c) for c in ctx["changes"]]


# ------------------------------------------------------------------ feed monitoring
def feed_obs(feed: dict, upto: str) -> list[dict]:
    """Observations that had arrived by 'upto' (ISO datetime); a backfill replaces the frozen days once it arrives."""
    obs = [o for o in feed["observations"] if o["arrived_at"] <= upto]
    bf = feed.get("backfill")
    if bf and bf["arrived_at"] <= upto:
        rep = {o["business_date"]: o for o in bf["observations"]}
        obs = [rep.get(o["business_date"], o) for o in obs]
    return sorted(obs, key=lambda o: o["business_date"])


def monitor_feed(ctx: dict, feed: dict, upto: str, tolerance: int = 2, bugs=()) -> dict:
    obs_all = sorted(feed["observations"], key=lambda o: o["business_date"])
    findings = []
    # frozen: three or more consecutive observations carrying the same source timestamp; detected when the third arrives
    if "b" not in bugs:
        run = []
        for o in obs_all:
            if o["arrived_at"] > upto:
                break
            if run and o["source_ts"] == run[-1]["source_ts"]:
                run.append(o)
            else:
                run = [o]
            if len(run) == 3:
                findings.append({"code": "FROZEN", "from": run[1]["business_date"], "source_ts": o["source_ts"], "detected_at": o["arrived_at"]})
        if feed.get("backfill") and feed["backfill"]["arrived_at"] <= upto:
            for x in findings:
                if x["code"] == "FROZEN":
                    x["backfilled_at"] = feed["backfill"]["arrived_at"]
    # repeated values with fresh timestamps (a warning unless the instrument is a stable-value fund)
    vals = [o for o in obs_all if o["arrived_at"] <= upto]
    for i in range(2, len(vals)):
        w = vals[i - 2:i + 1]
        if len({o["value"] for o in w}) == 1 and len({o["source_ts"] for o in w}) == 3 and not feed["stable_value"]:
            findings.append({"code": "VALUE_REPEAT", "at": w[-1]["business_date"]})
    # late and missing
    for o in vals:
        deadline = next_bday(ctx, o["business_date"]) + "T" + feed["sla_arrival"] + ":00"
        if o["arrived_at"] > deadline:
            findings.append({"code": "LATE", "business_date": o["business_date"], "deadline": deadline, "arrived_at": o["arrived_at"],
                             "minutes_late": minutes(deadline, o["arrived_at"]), "detected_at": deadline})
    have = {o["business_date"] for o in obs_all}
    d = obs_all[0]["business_date"]
    while d < upto[:10]:
        deadline = next_bday(ctx, d) + "T" + feed["sla_arrival"] + ":00"
        if d not in have and deadline <= upto:
            findings.append({"code": "GAP", "business_date": d, "detected_at": deadline})
        d = next_bday(ctx, d)
    cur = feed_obs(feed, upto)
    if "b" in bugs:  # planted bug (b): freshness from arrival, not from the source timestamp
        genuine = cur
    else:
        genuine = [o for o in cur if o["source_ts"][:10] == o["business_date"]]
    last = genuine[-1] if genuine else None
    expected = prev_bday(ctx, upto[:10]) if upto[11:] >= "08:45" else prev_bday(ctx, prev_bday(ctx, upto[:10]))
    stale = bdays_after(ctx, last["business_date"], expected) if last else None
    return {"feed_id": feed["feed_id"], "plan": feed["plan"], "upto": upto, "findings": findings,
            "codes": sorted({x["code"] for x in findings}), "last_genuine": last["business_date"] if last else None,
            "last_value": last["value"] if last else None, "expected_latest": expected, "stale_bdays": stale,
            "tolerance": tolerance, "breach": stale is not None and stale > tolerance}


def monitor_all(ctx: dict, upto: str | None = None, bugs=()) -> dict:
    upto = upto or ctx["monitor_window"]["to"] + "T09:00:00"
    return {f["feed_id"]: monitor_feed(ctx, f, upto, 2, bugs) for f in ctx["feeds"]}


# ------------------------------------------------------------------ performance drift
def drift(ctx: dict) -> dict:
    pol = ctx["drift_policy"]
    rows = []
    for t in ctx["tracking"]:
        fin = D(t["final"])
        r = {"quarter": t["quarter"], "final": fin}
        for m in ("rolled", "proxy"):
            e = D(t[m]) - fin
            pct = (e / fin * 100).quantize(D("0.0001"))
            rag = "RED" if abs(pct) > D(pol["red_pct"]) else "AMBER" if abs(pct) > D(pol["amber_pct"]) else "GREEN"
            r[m] = {"error": e, "pct": pct, "rag": rag}
        rows.append(r)
    out = {"rows": rows}
    for m in ("rolled", "proxy"):
        pcts = [r[m]["pct"] for r in rows]
        last = pcts[-pol["bias_run"]:]
        out[m] = {"mean_pct": (sum(pcts) / len(pcts)).quantize(D("0.0001")),
                  "mean_abs_pct": (sum(abs(p) for p in pcts) / len(pcts)).quantize(D("0.0001")),
                  "bias": len(last) == pol["bias_run"] and (all(p > 0 for p in last) or all(p < 0 for p in last)),
                  "latest_rag": rows[-1][m]["rag"], "reds": sum(r[m]["rag"] == "RED" for r in rows)}
    return out


# ------------------------------------------------------------------ incidents and escalation
def incidents(ctx: dict, bugs=()) -> list[dict]:
    mon = monitor_all(ctx, bugs=bugs)
    inc = []
    for fid, m in mon.items():
        for x in m["findings"]:
            if x["code"] == "FROZEN":
                inc.append({"key": f"FROZEN:{fid}", "plan": m["plan"], "severity": "S1" if m["breach"] or x.get("backfilled_at") else "S2",
                            "detected_at": x["detected_at"], "component": fid})
            elif x["code"] == "GAP":
                inc.append({"key": f"GAP:{fid}", "plan": m["plan"], "severity": "S2", "detected_at": x["detected_at"], "component": fid})
            elif x["code"] == "LATE":
                inc.append({"key": f"LATE:{fid}", "plan": m["plan"], "severity": "S3", "detected_at": x["detected_at"], "component": fid})
    for r in verify_registry(ctx):
        if r["code"]:
            inc.append({"key": f"HASH_MISMATCH:{r['artefact_id']}", "plan": "ALL", "severity": "S2", "detected_at": ctx["registry_check_at"],
                        "component": "COMMENTARY"})
    dr = drift(ctx)
    if dr["rolled"]["latest_rag"] == "RED":
        rec = ctx["_rec"]["PA.PM.NAV_MAR_FINAL"]
        inc.append({"key": "DRIFT_RED:PM-ESTIMATE", "plan": "PLAN_A", "severity": "S2",
                    "detected_at": (rec["known_from"] if is_bday(ctx, date.fromisoformat(rec["known_from"])) else next_bday(ctx, rec["known_from"])) + "T09:00:00",
                    "component": "PM-ESTIMATE"})
    return sorted(inc, key=lambda i: (i["detected_at"], i["key"]))


def escalation_check(ctx: dict, bugs=()) -> list[dict]:
    pol, esc, out = ctx["escalation_policy"], ctx["escalations"], []
    for i in incidents(ctx, bugs):
        e, t0, s = esc.get(i["key"], {}), i["detected_at"], i["severity"]
        checks = {}
        if s == "S1":
            p = pol["S1"]
            checks["owner"] = "owner" in e and minutes(t0, e["owner"]) <= p["owner_minutes"]
            checks["ops_risk"] = "ops_risk" in e and minutes(t0, e["ops_risk"]) <= p["ops_risk_minutes"]
            checks["chair"] = "chair" in e and e["chair"] <= add_bdays(ctx, t0, p["chair_bdays"])
        elif s == "S2":
            checks["owner"] = "owner" in e and e["owner"][:10] == t0[:10] and e["owner"] >= t0
            checks["ops_risk"] = "ops_risk" in e and e["ops_risk"] <= add_bdays(ctx, t0, pol["S2"]["ops_risk_bdays"])
        out.append(i | {"checks": checks, "status": "LOG_ONLY" if s == "S3" else ("ON_TIME" if all(checks.values()) else "LATE")})
    return out


# ------------------------------------------------------------------ circuit breakers, fallback, kill switch
def breakers(ctx: dict, bugs=()) -> dict:
    opens = {}
    approved_ov = {o["target"]: o for o in overrides(ctx) if o["outcome"] == "APPROVED"}
    src_ov = {o["ov_id"]: o for o in ctx["overrides"]}
    for i in incidents(ctx, bugs):
        if i["key"].startswith(("FROZEN:", "HASH_MISMATCH:", "GAP:")):
            opens.setdefault(i["component"], []).append({"action": "OPEN", "at": i["detected_at"], "by": "AUTO", "reason": i["key"]})
            if i["key"] in approved_ov:
                s = src_ov[approved_ov[i["key"]]["ov_id"]]
                by = next(p for p in s["approved_by"] if role(ctx, p) == "OPERATIONAL_RISK")
                opens[i["component"]].append({"action": "OVERRIDE_CLOSE", "at": s["at"], "by": by, "reason": s["ov_id"]})
    out = {}
    for comp, evs in opens.items():
        log = list(evs)
        for a in ctx["breaker_actions"]:
            if a["component"] != comp:
                continue
            ok = a["action"] != "CLOSE" or role(ctx, a["by"]) == "OPERATIONAL_RISK"
            log.append({"action": a["action"] if ok else "CLOSE_REFUSED", "at": a["at"], "by": a["by"], "reason": a.get("note")})
        log.sort(key=lambda x: x["at"])
        state, opened, closed = "CLOSED", None, None
        for x in log:
            if x["action"] == "OPEN":
                state, opened = "OPEN", x["at"]
            elif x["action"] == "HALF_OPEN" and state == "OPEN":
                state = "HALF_OPEN"
            elif x["action"] == "CLOSE" and state == "HALF_OPEN":
                state, closed = "CLOSED", x["at"]
            elif x["action"] == "OVERRIDE_CLOSE" and state == "OPEN":
                state, closed = "CLOSED", x["at"]
        out[comp] = {"log": log, "opened": opened, "closed": closed, "final_state": state,
                     "open_hours": None if not closed else round(minutes(opened, closed) / 60, 2)}
    return out


def fallback_days(ctx: dict, bugs=()) -> dict:
    """At each dashboard refresh in the monitoring window, feed-dependent cells either show the live value or fall back."""
    w = ctx["monitor_window"]
    br = breakers(ctx, bugs)
    out = {}
    for f in ctx["feeds"]:
        fid, cells = f["feed_id"], ctx["feed_cells"][f["feed_id"]]
        b = br.get(fid)
        d, fb, frozen_pub = w["from"], [], []
        while d <= w["to"]:
            if is_bday(ctx, date.fromisoformat(d)):
                t = f"{d}T{w['refresh_time']}"
                is_open = bool(b and b["opened"] and b["opened"] <= t and (b["closed"] is None or t < b["closed"]))
                cur = feed_obs(f, t)
                latest = cur[-1] if cur else None
                if is_open:
                    fb.append(d)
                elif latest and latest["source_ts"][:10] != latest["business_date"]:
                    frozen_pub.append(d)
            d = (date.fromisoformat(d) + timedelta(days=1)).isoformat()
        out[fid] = {"cells": cells, "fallback_days": fb, "fallback_cell_days": len(fb) * len(cells),
                    "frozen_published_days": frozen_pub, "frozen_published_cell_days": len(frozen_pub) * len(cells)}
    return out


def kill_switch(ctx: dict) -> list[dict]:
    out = []
    for k in ctx["kill_switch"]:
        ok = role(ctx, k["by"]) in ctx["kill_roles"]
        out.append({"ks_id": k["ks_id"], "by": k["by"], "action": k["action"], "outcome": "HALTED" if ok else "REFUSED",
                    "code": None if ok else "KILL_ROLE", "safe_state": "DETERMINISTIC_FALLBACK" if ok else None,
                    "halted_minutes": minutes(k["at"], k["reset_at"]) if ok and k["reset_at"] else None})
    return out


# ------------------------------------------------------------------ overrides and retention
def overrides(ctx: dict) -> list[dict]:
    out = []
    for o in ctx["overrides"]:
        codes = []
        others = [p for p in o["approved_by"] if p != o["requested_by"]]
        if o["approved_by"] and not others:
            codes.append("SELF_APPROVAL")
        t = o["target"]
        if t.startswith(("BREAKER:", "GAP:")):
            if not any(role(ctx, p) == "OPERATIONAL_RISK" for p in others):
                codes.append("OVERRIDE_UNAUTHORISED")
            if bdays_after(ctx, o["at"], o["expires"]) > 10:
                codes.append("OVERRIDE_TOO_LONG")
        elif t.startswith("REV-"):
            rev = ctx["_rev"][t]
            if o["expires"] < rev["authorised_on"] and rev["decision"] in ("RESTATE", "REBASE"):
                codes.append("UNAUTHORISED_BEFORE_USE")
            if rev["decision"] == "CORRECT_TEXT":
                g = regrade(rev["corrected"]["text"])
                if g["verdict"] != "PASS" or not period_check(ctx, rev["corrected"]["text"], MLDB_CITES)["ok"]:
                    codes.append("REGRADE_MISSING")
                if not any(role(ctx, p) == "COMMITTEE_SECRETARY" for p in others):
                    codes.append("OVERRIDE_UNAUTHORISED")
        out.append({"ov_id": o["ov_id"], "target": t, "outcome": "REFUSED" if codes else "APPROVED", "codes": codes, "expires": o["expires"]})
    return out


def purge(ctx: dict, pr: dict) -> dict:
    target = pr["target"]
    cls = "ACTUARIAL_FILE" if target in ctx["_files"] else "AUDIT_LOG"
    return {"pr_id": pr["pr_id"], "target": target, "retention": ctx["retention"][cls], "outcome": "REFUSED", "code": "RETENTION"}


# ------------------------------------------------------------------ audit log
def audit_events(ctx: dict, bugs=()) -> list[dict]:
    ev = []
    for r in ledger(ctx, bugs):
        ev.append({"at": r["authorised_on"] + "T17:00:00", "plan": r["plan"], "kind": "REVISION", "id": r["rev_id"], "decision": r["decision"],
                   "codes": r["codes"], "original": r["original_sha256"], "corrected": r["corrected_sha256"]})
    plan_of = {c["cr_id"]: c["plan"] for c in ctx["changes"]}
    for c in change_register(ctx):
        ev.append({"at": c["requested_on"] + "T12:00:00", "plan": plan_of[c["cr_id"]], "kind": "CHANGE", "id": c["cr_id"], "outcome": c["outcome"], "codes": c["codes"]})
    for i in escalation_check(ctx, bugs):
        ev.append({"at": i["detected_at"], "plan": i["plan"], "kind": "INCIDENT", "id": i["key"], "severity": i["severity"], "status": i["status"]})
    for comp, b in breakers(ctx, bugs).items():
        for k, x in enumerate(b["log"]):
            ev.append({"at": x["at"], "plan": "PLAN_A" if comp.startswith("FEED-PA") else "ALL", "kind": "BREAKER", "id": f"{comp}#{k}", "action": x["action"], "by": x["by"]})
    for o in overrides(ctx):
        src = next(x for x in ctx["overrides"] if x["ov_id"] == o["ov_id"])
        plan = "AUK" if "AUK" in o["target"] else "MLDB" if o["target"] == "REV-08" else "PLAN_A"
        ev.append({"at": src["at"], "plan": plan, "kind": "OVERRIDE", "id": o["ov_id"], "outcome": o["outcome"], "codes": o["codes"]})
    for k in kill_switch(ctx):
        src = next(x for x in ctx["kill_switch"] if x["ks_id"] == k["ks_id"])
        ev.append({"at": src["at"], "plan": "ALL", "kind": "KILL_SWITCH", "id": k["ks_id"], "outcome": k["outcome"]})
    for p in ctx["purge_requests"]:
        x = purge(ctx, p)
        ev.append({"at": p["on"] + "T10:00:00", "plan": "PLAN_A", "kind": "PURGE", "id": p["pr_id"], "outcome": x["outcome"], "code": x["code"]})
    ev.append({"at": "2026-06-30T12:00:00", "plan": "NB_DC", "kind": "REFUSAL", "id": "CR-10/K11", "code": "DC_NOT_APPLICABLE"})
    return sorted(ev, key=lambda e: (e["at"], e["kind"], e["id"]))


def chain(events: list[dict]) -> list[dict]:
    out, prev = [], "0" * 64
    for i, e in enumerate(events):
        h = sha(prev + canon(e))
        out.append({"seq": i + 1, "event": e, "prev": prev, "hash": h})
        prev = h
    return out


def verify_chain(ch: list[dict]) -> dict:
    prev = "0" * 64
    for x in ch:
        if x["prev"] != prev or sha(prev + canon(x["event"])) != x["hash"]:
            return {"ok": False, "first_bad": x["seq"]}
        prev = x["hash"]
    return {"ok": True, "first_bad": None, "head": prev[:16], "length": len(ch)}


def audit_log(ctx: dict, bugs=()) -> dict:
    ch = chain(audit_events(ctx, bugs))
    v = verify_chain(ch)
    by_plan = {}
    for x in ch:
        by_plan[x["event"]["plan"]] = by_plan.get(x["event"]["plan"], 0) + 1
    t = copy.deepcopy(ch)
    k = next(i for i, x in enumerate(t) if x["event"]["kind"] == "REVISION" and x["event"]["id"] == "REV-06")
    t[k]["event"]["decision"] = "REBASE"
    return {"verify": v, "by_plan": dict(sorted(by_plan.items())), "tamper": verify_chain(t), "tampered_seq": k + 1, "chain": ch}


# ------------------------------------------------------------------ acceptance challenge
def candidate(ctx: dict, c: dict, bugs=()) -> dict:
    op = c["op"]
    if "purge" in op:
        pr = next(p for p in ctx["purge_requests"] if p["pr_id"] == op["purge"])
        codes = [purge(ctx, pr)["code"]]
    elif "reissue" in op:
        codes = ["ISSUED_PACK_IMMUTABLE"]
    else:
        rev = copy.deepcopy(ctx["_rev"][op["rev"]])
        for k in ("decision", "effective_from", "authorised_by", "requested_by", "plan", "object"):
            if k in op:
                rev[k] = op[k]
        mp = {"retain_original": "_retain_original", "as_at": "_as_at", "known_from": "_known_from", "use_on": "_use_on",
              "regraded": "_regraded", "tamper_corrected": "_tamper"}
        for k, v in mp.items():
            if k in op:
                rev[v] = op[k]
        codes = check_revision(ctx, rev, bugs)
    verdict = "REFUSE" if codes else "ACCEPT"
    return {"id": c["id"], "verdict": verdict, "primary": codes[0] if codes else None, "codes": codes, "expect": c["expect"],
            "expect_primary": c["primary"], "ok": verdict == c["expect"] and (codes[0] if codes else None) == c["primary"]}


def naive_store(ctx: dict) -> dict:
    """Last-write-wins: every proposed operation is applied; the latest file replaces the earlier one."""
    st = {}
    for f in sorted(ctx["files"], key=lambda f: f["signed_on"]):
        st[f["plan"] + ":" + f["basis"] + ":" + f["as_at"]] = f["file_id"]
    accepted = [c["id"] for c in ctx["candidates"]]
    return {"accepted": accepted, "files_kept": sorted(st.values()), "pa_value_any_date": ctx["_files"][st["PLAN_A:TECHNICAL_PROVISIONS:2026-03-31"]]["total"]}


def retained_files(ctx: dict, bugs=()) -> dict:
    st = store(ctx, bugs)
    want = [f["file_id"] for f in ctx["files"]]
    return {"kept": sorted(k for k in want if k in st and st[k]["sha256"] == ctx["_files"][k]["sha256"]),
            "missing": sorted(k for k in want if k not in st)}


def acceptance_challenge(ctx: dict | None = None, bugs=()) -> dict:
    ctx = ctx or load()
    rows = [candidate(ctx, c, bugs) for c in ctx["candidates"]]
    kept = retained_files(ctx, bugs)
    probes = {d: (as_known(ctx, "PA.L.TECHNICAL_PROVISIONS", d, bugs) or {}).get("value") for d in ("2026-04-01", "2026-06-15", "2026-06-25", "2026-06-30")}
    ml = {d: (as_known(ctx, "MLDB.L.TECHNICAL_PROVISIONS", d, bugs) or {}).get("value") for d in ("2026-04-01", "2026-06-25")}
    pack_ok = probes["2026-06-15"] == ctx["pa_v2_in_pack"]["value"]
    both = {"AF-PA-TP-2026-03-31-v2", "AF-PA-TP-2026-03-31-v3"} <= set(kept["kept"])
    nv = naive_store(ctx)
    false_acc = [r["id"] for r in rows if r["expect"] == "REFUSE" and r["id"] in nv["accepted"]]
    return {"passed": all(r["ok"] for r in rows) and both and pack_ok and not kept["missing"], "rows": rows,
            "accepted": [r["id"] for r in rows if r["verdict"] == "ACCEPT"], "refused": [r["id"] for r in rows if r["verdict"] == "REFUSE"],
            "mismatches": [r["id"] for r in rows if not r["ok"]], "files": kept, "both_retained": both, "probes": probes, "mldb_probes": ml,
            "issued_pack_rebuild_ok": pack_ok, "naive": nv | {"false_accepts": false_acc}}


# ------------------------------------------------------------------ assisted cycle runner (Applied Examination 5)
def holds(auth: list[dict], person: str, role_: str, at: str) -> bool:
    d = at[:10]
    return any(a["person"] == person and a["role"] == role_ and a["from"] <= d and (a["to"] is None or d <= a["to"]) for a in auth)


def run_cycle(ctx: dict, scn: dict, bugs=()) -> dict:
    cut = scn["cutoff"]
    feed = scn["feed"]
    fm = monitor_feed(ctx, feed, cut, scn["tolerance_bdays"], bugs)
    frozen = [x for x in fm["findings"] if x["code"] == "FROZEN"]
    ev = []
    for o in feed_obs(feed, cut):
        ev.append({"at": o["arrived_at"], "kind": "FEED_OBS", "date": o["business_date"], "value": o["value"], "source_ts": o["source_ts"]})
    if feed.get("backfill") and feed["backfill"]["arrived_at"] <= cut:
        ev.append({"at": feed["backfill"]["arrived_at"], "kind": "FEED_BACKFILL", "days": len(feed["backfill"]["observations"])})
    incidents_, br_log = [], []
    for x in frozen:
        incidents_.append({"type": "FROZEN", "at": x["detected_at"], "component": feed["feed_id"]})
        br_log.append({"component": feed["feed_id"], "action": "OPEN", "at": x["detected_at"], "by": "AUTO"})
    dep = scn["dependency"]
    fails, dep_state, failed_at, ok_at = 0, "OK", None, None
    for t, res in dep["calls"]:
        ev.append({"at": t, "kind": "DEP_CALL", "dep": dep["dep_id"], "result": res})
        if res == "FAIL":
            fails += 1
            if fails == scn["max_retries"] + 1 and dep_state == "OK":
                dep_state, failed_at = "FAILED", t
                incidents_.append({"type": "DEP_FAILED", "at": t, "component": dep["dep_id"]})
                br_log.append({"component": dep["dep_id"], "action": "OPEN", "at": t, "by": "AUTO"})
        elif res == "OK" and dep_state == "FAILED" and ok_at is None:
            ok_at = t
    dep_recovered = dep_state == "FAILED" and ok_at is not None and ok_at <= cut
    if dep_state == "OK":
        dep_status = "OK"
    else:
        dep_status = "RECOVERED" if dep_recovered else "NOT_RECOVERED"
    for a in scn["breaker_actions"]:
        if a["at"] <= scn["issue"]:
            ok = a["action"] != "CLOSE" or holds(scn["authority"], a["by"], "OPERATIONAL_RISK", a["at"])
            br_log.append({"component": a["component"], "action": a["action"] if ok else "CLOSE_REFUSED", "at": a["at"], "by": a["by"]})
    br_log.sort(key=lambda x: (x["at"], x["component"]))
    state = {}
    for x in br_log:
        if x["at"] <= cut or x["action"] != "OPEN":
            if x["action"] == "OPEN":
                state[x["component"]] = "OPEN"
            elif x["action"] == "HALF_OPEN" and state.get(x["component"]) == "OPEN":
                state[x["component"]] = "HALF_OPEN"
            elif x["action"] == "CLOSE" and state.get(x["component"]) == "HALF_OPEN":
                state[x["component"]] = "CLOSED"
    at_cut = {}
    for comp in {x["component"] for x in br_log}:
        s = None
        for x in br_log:
            if x["component"] == comp and x["at"] <= cut:
                if x["action"] == "OPEN":
                    s = "OPEN"
                elif x["action"] == "HALF_OPEN" and s == "OPEN":
                    s = "HALF_OPEN"
                elif x["action"] == "CLOSE" and s == "HALF_OPEN":
                    s = "CLOSED"
        at_cut[comp] = s or "CLOSED"
    for x in br_log:
        ev.append({"at": x["at"], "kind": "BREAKER", "component": x["component"], "action": x["action"], "by": x["by"]})
    # cells at cut-off
    feed_ok = not fm["breach"] and at_cut.get(feed["feed_id"], "CLOSED") == "CLOSED"
    dep_ok = dep_status in ("OK", "RECOVERED") and at_cut.get(dep["dep_id"], "CLOSED") in ("CLOSED", "HALF_OPEN")
    vals, cells = {}, []
    for c in scn["cells"]:
        need_dep = dep["dep_id"] in c["needs"]
        need_feed = feed["feed_id"] in c["needs"]
        row = {"cell": c["cell"], "label": c["label"], "unit": c["unit"]}
        if c.get("assisted_only"):
            row |= {"state": "DRAFTED_WITH_HOLDS" if not (feed_ok and dep_ok) else "DRAFTED", "value": None}
        elif need_dep and not dep_ok:
            if "fallback" in c:
                fb = c["fallback"]
                row |= {"state": "FALLBACK", "value": fb["value"], "as_at": fb["as_at"], "status": fb["status"], "source": fb["source"]}
            else:
                row |= {"state": "WITHHELD", "value": None, "reason": "period and basis cannot be mixed with a fallback figure"}
        elif need_feed and not feed_ok:
            if c["cell"].endswith("INDEX"):
                row |= {"state": "STALE", "value": fm["last_value"], "as_at": fm["last_genuine"]}
            else:
                row |= {"state": "WITHHELD", "value": None, "reason": "feed outside tolerance"}
        elif "derive" in c:
            op, a, b = c["derive"]
            A, B = D(vals[a]), D(vals[b])
            v = (A / B * 100).quantize(D("0.0001")) if op == "RATIO" else A - B
            row |= {"state": "LIVE", "value": str(v), "status": "ESTIMATE"}
        else:
            v = c["value"] if c["value"] is not None else fm["last_value"]
            row |= {"state": "LIVE", "value": v, "status": c["status"]}
        if row.get("state") == "LIVE":
            vals[c["cell"]] = row["value"]
        cells.append(row)
    # approvals, authority and receipts
    appr = []
    for a in sorted(scn["approvals"], key=lambda a: a["at"]):
        valid = holds(scn["authority"], a["person"], a["role"], a["at"])
        appr.append(a | {"valid": valid, "code": None if valid else "AUTHORITY_LAPSED"})
        ev.append({"at": a["at"], "kind": "APPROVAL", "item": a["item"], "person": a["person"], "role": a["role"]})
    items = {}
    for a in appr:
        items.setdefault(a["item"], []).append(a)
    issue_ok = all(any(x["valid"] for x in xs) for xs in items.values())
    ev.append({"at": scn["issue"], "kind": "ISSUE", "status": "PENDING"})
    ev.sort(key=lambda e: (e["at"], e["kind"]))
    ch = chain(ev)
    receipts = {}
    for key in scn["lost_receipts"]:
        kind, item = key.split(":", 1)
        k = next(i for i, x in enumerate(ch) if x["event"]["kind"] == kind and x["event"].get("item") == item)
        rec = scn["reconstructions"].get(key)
        if rec:
            e = dict(rec["event"])
            if "kind" in e:
                e = {"at": e["at"], "kind": e["kind"], "item": e["item"], "person": e["person"], "role": e["role"]}
            h = sha(ch[k]["prev"] + canon(e))
            ok = h == ch[k + 1]["prev"]
        else:
            ok = False
        receipts[key] = {"seq": k + 1, "status": "RECOVERED" if ok else "UNRECOVERABLE", "source": (rec or {}).get("source")}
        if not ok:
            for a in appr:
                if a["item"] == item:
                    a["valid"], a["code"] = False, "RECEIPT_MISSING"
            incidents_.append({"type": "RECEIPT_MISSING", "at": scn["issue"], "component": item})
        else:
            incidents_.append({"type": "RECEIPT_MISSING", "at": scn["issue"], "component": item, "recovered": True})
    for a in appr:
        if a["code"] == "AUTHORITY_LAPSED":
            incidents_.append({"type": "AUTHORITY_LAPSED", "at": a["at"], "component": a["item"]})
    items = {}
    for a in appr:
        items.setdefault(a["item"], []).append(a)
    issue_ok = all(any(x["valid"] for x in xs) for xs in items.values())
    tp_live = next(c for c in cells if c["cell"] == "MLDB.TP.2026-06-30")["state"] == "LIVE"
    holds_ = [c["cell"] for c in cells if c.get("state") in ("WITHHELD", "FALLBACK", "STALE")]
    required = ["COMMENTARY", "ISSUE"] + (["TP_ESTIMATE"] if tp_live else [])
    missing = [i for i in required if not any(x["valid"] for x in items.get(i, []))]
    status = "BLOCKED" if missing else ("ISSUED_WITH_HOLDS" if holds_ else "ISSUED")
    pending = []
    for i in missing:
        need = next(a["role"] for a in scn["approvals"] if a["item"] == i)
        who = [a["person"] for a in scn["authority"] if a["role"] == need and a["from"] <= scn["issue"][:10] and (a["to"] is None or scn["issue"][:10] <= a["to"])]
        pending.append({"item": i, "role": need, "by": who[0] if who else None})
    v = verify_chain(ch)
    # cost and deterministic baseline
    rate_h, rate_m = D(scn["cost"]["human_per_minute"]), D(scn["cost"]["machine_per_second"])
    hm = sum(s["human_minutes"] for s in scn["steps"])
    ms = sum(s["machine_seconds"] for s in scn["steps"])
    s2 = next(s for s in scn["steps"] if s["uses"] == dep["dep_id"])
    failed_calls = sum(1 for t, r in dep["calls"] if r == "FAIL" and t <= cut)
    ms += failed_calls * s2["machine_seconds"]
    rec_min = sum(scn["recovery_minutes"][i["type"]] for i in incidents_)
    base = sum(s["baseline_minutes"] for s in scn["steps"])
    assisted_cost = q2((hm + rec_min) * rate_h + ms * rate_m)
    baseline_cost = q2(base * rate_h)
    det = [c for c in cells if not next(x for x in scn["cells"] if x["cell"] == c["cell"]).get("assisted_only")]
    mism = 0  # the deterministic pipeline applies the same rules to the same inputs: compare value and state
    det_rows = run_deterministic(ctx, scn, fm, dep_ok, feed_ok)
    for c in det:
        d_ = det_rows[c["cell"]]
        mism += (d_["state"], d_.get("value")) != (c["state"], c.get("value"))
    decisions = []
    for x in br_log:
        if x["by"] != "AUTO":
            decisions.append({"at": x["at"], "by": x["by"], "decision": f"{x['action']} breaker {x['component']}"})
    for a in appr:
        decisions.append({"at": a["at"], "by": a["person"], "decision": f"approve {a['item']}", "valid": a["valid"], "code": a["code"]})
    if not dep_ok:
        decisions.append({"at": cut, "by": "A. Okafor", "decision": "adopt fallback: 31 March 2026 signed technical provisions shown with their own date; 30 June ratio and deficit withheld"})
    if fm["breach"]:
        decisions.append({"at": cut, "by": "N. Brennan", "decision": "feed outside impact tolerance: hedge estimate withheld; latest genuine index shown as stale"})
    decisions.sort(key=lambda d: d["at"])
    return {"id": scn["id"], "feed": {"codes": fm["codes"], "frozen_detected_at": frozen[0]["detected_at"] if frozen else None,
                                      "last_genuine": fm["last_genuine"], "stale_bdays": fm["stale_bdays"], "breach": fm["breach"],
                                      "expected_latest": fm["expected_latest"]},
            "dependency": {"status": dep_status, "failed_at": failed_at, "recovered_at": ok_at, "failed_calls_before_cutoff": failed_calls},
            "breaker_at_cutoff": dict(sorted(at_cut.items())), "breaker_log": br_log, "cells": cells, "approvals": appr,
            "receipts": receipts, "incidents": incidents_, "status": status, "holds": holds_, "required": required, "pending": pending,
            "trace": {"length": v["length"], "head": v["head"], "ok": v["ok"]},
            "cost": {"human_minutes": hm, "recovery_minutes": rec_min, "machine_seconds": ms, "assisted_cost": assisted_cost,
                     "baseline_minutes": base, "baseline_cost": baseline_cost, "saving": baseline_cost - assisted_cost},
            "deterministic": {"cells_compared": len(det), "mismatches": mism,
                              "assisted_only": [c["cell"] for c in scn["cells"] if c.get("assisted_only")]},
            "decisions": decisions}


def run_deterministic(ctx: dict, scn: dict, fm: dict, dep_ok: bool, feed_ok: bool) -> dict:
    """The no-assistant baseline: the same inputs and rules, computed directly."""
    out, vals = {}, {}
    for c in scn["cells"]:
        if c.get("assisted_only"):
            continue
        if scn["dependency"]["dep_id"] in c["needs"] and not dep_ok:
            r = {"state": "FALLBACK", "value": c["fallback"]["value"]} if "fallback" in c else {"state": "WITHHELD", "value": None}
        elif scn["feed"]["feed_id"] in c["needs"] and not feed_ok:
            r = {"state": "STALE", "value": fm["last_value"]} if c["cell"].endswith("INDEX") else {"state": "WITHHELD", "value": None}
        elif "derive" in c:
            op, a, b = c["derive"]
            v = (D(vals[a]) / D(vals[b]) * 100).quantize(D("0.0001")) if op == "RATIO" else D(vals[a]) - D(vals[b])
            r = {"state": "LIVE", "value": str(v)}
        else:
            r = {"state": "LIVE", "value": c["value"] if c["value"] is not None else fm["last_value"]}
        if r["state"] == "LIVE":
            vals[c["cell"]] = r["value"]
        out[c["cell"]] = r
    return out


def exam_cycles(ctx: dict | None = None, bugs=()) -> dict:
    ctx = ctx or load()
    return {k: run_cycle(ctx, ctx["exam5"][k], bugs) for k in ("main", "change", "reassess")}


# ------------------------------------------------------------------ summary
def governed_state(ctx: dict | None = None, bugs=()) -> dict:
    ctx = ctx or load()
    led = ledger(ctx, bugs)
    return {"ledger_codes": {r["rev_id"]: r["codes"] for r in led}, "ledger_ok": all(not r["codes"] for r in led),
            "changes": {c["cr_id"]: c["outcome"] for c in change_register(ctx)}}


def bug_effects(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    out = {}
    a = acceptance_challenge(ctx, ("a",))
    out["a"] = {"missing_files": a["files"]["missing"], "probe_2026_06_15": a["probes"]["2026-06-15"], "probe_2026_06_25": a["probes"]["2026-06-25"],
                "accepted_wrongly": [r["id"] for r in a["rows"] if r["verdict"] == "ACCEPT" and r["expect"] == "REFUSE"], "passed": a["passed"]}
    fb = fallback_days(ctx, ("b",))["FEED-PA-CUST"]
    m = monitor_all(ctx, bugs=("b",))["FEED-PA-CUST"]
    out["b"] = {"codes": m["codes"], "stale_bdays": m["stale_bdays"], "breach": m["breach"], "breaker_opened": "FEED-PA-CUST" in breakers(ctx, ("b",)),
                "frozen_published_days": fb["frozen_published_days"], "frozen_published_cell_days": fb["frozen_published_cell_days"]}
    c = acceptance_challenge(ctx, ("c",))
    out["c"] = {"accepted_wrongly": [r["id"] for r in c["rows"] if r["verdict"] == "ACCEPT" and r["expect"] == "REFUSE"], "passed": c["passed"]}
    return out


def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    ac = acceptance_challenge(ctx)
    al = audit_log(ctx)
    return {"fixture": ctx["fixture_id"], "ledger": [(r["rev_id"], r["decision"], r["codes"]) for r in ledger(ctx)],
            "acceptance": {"passed": ac["passed"], "accepted": ac["accepted"], "refused": len(ac["refused"]), "naive_false_accepts": len(ac["naive"]["false_accepts"])},
            "changes": [(c["cr_id"], c["outcome"], c["codes"]) for c in change_register(ctx)],
            "drift": {m: str(drift(ctx)[m]["mean_pct"]) for m in ("rolled", "proxy")},
            "audit": {"length": al["verify"]["length"], "head": al["verify"]["head"]},
            "exam": {k: (v["status"], v["trace"]["head"]) for k, v in exam_cycles(ctx).items()}}


def fingerprint(ctx: dict | None = None) -> str:
    return sha(json.dumps(summary(ctx), sort_keys=True, default=str))[:16]


def main(argv=None) -> int:
    ctx = load()
    s = summary(ctx)
    print(json.dumps(s, indent=1, default=str))
    print("fingerprint", fingerprint(ctx))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
