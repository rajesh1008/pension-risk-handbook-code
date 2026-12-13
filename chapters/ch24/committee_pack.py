#!/usr/bin/env python3
"""Chapter 24 lab: the committee pack -- extraction and assembly that keep period, basis and status.

A committee pack is a set of panels drawn from the evidence ledger, assembled across plans, rendered to a printable
document, an accessible HTML page, a CSV export and an interactive dashboard specification, and then -- whether we like
it or not -- extracted again by readers, auditors and other people's spreadsheets. The acceptance challenge of this
chapter is that the tables survive that journey: every extracted cell must still say for which period it holds, on
which measurement basis, and with what status (STATUS-1.0):

  AUDITED       covered by an audit opinion dated on or before the knowledge date
  FINAL         signed by its owner, or an observation of the as-at date with fresh inputs
  PROVISIONAL   stands for the as-at date but contains a stale input that will be replaced
  ESTIMATE      a modelled, indicative, unreviewed or rolled-forward figure
  ILLUSTRATIVE  a scenario result, true only under a hypothetical shock
  SUPERSEDED    a version that its owner has replaced (never assembled)
  REFUSED       a measure that does not apply (the Northbridge DC plan has no funding level)

The module builds the three synthetic packs of fixture CH24-1.0.0 (Mercia Group Pensions Committee, Aurelia Group Audit
and Risk Committee, Northbridge DC Governance Committee); derives cross-plan cells only on a shared basis, period and
unit, with the worst status of their inputs; renders and re-extracts every format; validates any extracted table
against the ledger at the pack's knowledge date (header stripping, basis and period conflation, status promotion,
superseded and late sources, unit mismatch, the Chapter 22 disclosure rules, the Chapter 23 commentary gate, the
Northbridge refusal, cut-offs, questions, text alternatives and false premises); computes the impact of the one late
data file (the private-markets NAV for 31 March 2026, received on 20 June 2026) and assembles the addendum; and runs the
acceptance challenge over 28 candidate extracted tables against a naive arithmetic tie-out.

Planted teaching bugs (kept on purpose, never used by the governed build): (a) bug 'a' writes period, basis and status
in the caption only when a table's basis is uniform, (b) bug 'b' gives a derived cell the best status of its inputs,
(c) bug 'c' resolves summary-page queries by plan and measure without the basis.

Python 3.13 standard library only. All institutions, plans, people, figures and policies are SYNTHETIC."""
from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import re
import sys
from decimal import Decimal as D
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture_ch24.json"
RANK = {"AUDITED": 0, "FINAL": 1, "PROVISIONAL": 2, "ESTIMATE": 3, "ILLUSTRATIVE": 4}
BLOCKED = ("SUPERSEDED", "REFUSED")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
BASIS_LABEL = {"TECHNICAL_PROVISIONS": "Technical provisions", "IAS_19": "IAS 19", "LOW_DEPENDENCY": "Low dependency", "PPF_S179": "PPF section 179",
               "BUYOUT": "Buyout", "MARKET_VALUE": "Market value", "CASH": "Cash paid or received", "MARKET": "Market observation",
               "SCENARIO": "Scenario", "FX": "Exchange rate", "DC_POTS": "DC member funds", "ADMIN_RECORDS": "Administration records",
               "LDI_FUND": "LDI fund", "ASC_715": "ASC 715", "NOT_APPLICABLE": "Not applicable"}
UNIT_LABEL = {"GBP": "£", "EUR": "€", "PCT": "per cent", "PP": "percentage points", "BP": "basis points", "RATE": "euros per pound", "RATIO": "times"}
COLUMNS = ("Row", "Plan", "Measure", "Value", "Unit", "Period", "Basis", "Status", "Source", "Hash")
CSV_COLUMNS = ("pack", "section", "panel", "title", "question", "cutoff", "release", "suppressed", "label", "plan", "measure", "value", "marker",
               "unit", "period_start", "period_end", "basis", "status", "source", "hash")
CODES = {
    "HEADER_STRIPPED": "a cell has lost its period, basis or status",
    "BASIS_CONFLATION": "a cell's basis label differs from its source, or a derived cell combines unlike bases",
    "PERIOD_CONFLATION": "a cell's period differs from its source, or a derived cell combines unlike dates",
    "UNIT_MISMATCH": "a cell's unit or currency differs from its source, or a derived cell combines unlike units",
    "STATUS_PROMOTED": "a cell shows a better status (or a weaker marker) than its sources support",
    "STATUS_MISMATCH": "a cell shows a different status from its sources (not a promotion)",
    "VALUE_MISMATCH": "a cell's value does not equal its source or its recomputation",
    "SUPERSEDED_SOURCE": "a cell is drawn from a version its owner has replaced",
    "LATE_SOURCE": "a cell is drawn from a record received after the pack's cut-off, outside an addendum",
    "REVISION_UNMARKED": "an addendum cell revised since issue does not carry [r]",
    "UNKNOWN_SOURCE": "a cell's source is not in the ledger",
    "DB_MEASURE_FOR_DC": "a defined benefit measure is given a value for a defined contribution plan",
    "REFUSAL_MALFORMED": "a refusal row carries a value or lacks its reason",
    "SUPPRESSION_UNMARKED": "a Chapter 22 table has lost its release identifier or its suppression marks",
    "DISCLOSURE_BREACH": "a suppressed Chapter 22 cell carries a value",
    "RECOMPUTED_RELEASE": "a figure in a Chapter 22 table was not released by the gateway",
    "COMMENTARY_UNGRADED": "commentary text has no Chapter 23 grading record",
    "COMMENTARY_FAILED": "commentary graded FAIL",
    "COMMENTARY_REVISE_UNCURED": "commentary graded REVISE without a recorded cure",
    "COMMENTARY_STALE_GRADE": "a figure the commentary cites has changed since it was graded",
    "REVIEWER_MISSING": "no named person accepted the commentary",
    "SCORE_SHOWN": "the grader's score is printed for the committee",
    "FALSE_PREMISE_UNCORRECTED": "an answer leaves a question's false premise standing",
    "CUTOFF_MISSING": "a panel has no cut-off",
    "QUESTION_MISSING": "a panel does not state the committee question it answers",
    "ALT_TEXT_INCOMPLETE": "a chart's text alternative omits a value, basis or status",
    "ANNEX_INCOMPLETE": "the evidence annex lacks a grading field",
}


class Refusal(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


# ------------------------------------------------------------------ loading and formatting
def load(path: Path | None = None) -> dict:
    fx = json.loads((path or FIXTURE).read_text(encoding="utf-8"))
    ctx = {"fx": fx, "_rec": {r["id"]: r for r in fx["records"]}, "_audit": {a["version"]: a for a in fx["audit_register"]},
           "_rel": {r["table"]: r for r in fx["ch22"]["releases"]}, "_relid": {r["release_id"]: r for r in fx["ch22"]["releases"]},
           "_grade": {g["text_sha256"]: g for g in fx["gradings"]}, "_gid": {g["grading_id"]: g for g in fx["gradings"]},
           "_text": {c["case"]: c["text"] for c in fx["commentaries"]}, "_q": {q["id"]: q for q in fx["questions"]},
           "_pack": {p["pack_id"]: p for p in fx["packs"]}, "_eff": {}}
    return ctx


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def words_date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{int(d)} {MONTHS[int(m) - 1]} {y}"


def iso_date(text: str) -> str:
    d, mon, y = text.split()
    return f"{y}-{MONTHS.index(mon) + 1:02d}-{int(d):02d}"


def period_text(start, end) -> str:
    if not end:
        return ""
    return f"{words_date(start)} to {words_date(end)}" if start else f"at {words_date(end)}"


def parse_period(text: str):
    text = (text or "").strip()
    if not text:
        return None, None
    if text.startswith("at "):
        return None, iso_date(text[3:])
    a, b = text.split(" to ")
    return iso_date(a), iso_date(b)


def fmt_value(unit: str, v) -> str:
    v = D(str(v))
    if unit in ("GBP", "EUR"):
        return f"{v:,.2f}"
    if unit == "RATE":
        return f"{v:.4f}"
    return f"{v:.2f}"


def num(s: str) -> D:
    return D(s.replace(",", ""))


def marker_for(ctx: dict, status: str | None, revised: bool = False) -> str:
    m = ctx["fx"]["markers"].get(status or "", "")
    return m + ("[r]" if revised else "")


def status_label(s: str | None) -> str:
    return (s or "").capitalize()


def status_code(label: str) -> str | None:
    return label.strip().upper() or None if label else None


def basis_code(label: str) -> str | None:
    inv = {v: k for k, v in BASIS_LABEL.items()}
    return inv.get(label.strip()) if label and label.strip() else None


def unit_code(label: str) -> str | None:
    inv = {v: k for k, v in UNIT_LABEL.items()}
    return inv.get(label.strip()) if label else None


# ------------------------------------------------------------------ the ledger at a knowledge date (the late file)
def effective(ctx: dict, knowledge: str) -> dict:
    """Records as known at a knowledge date. From the late file's receipt the private-markets NAV for 31 March 2026
    replaces the rolled-forward estimate inside Plan A's assets, and the Plan A ratios and net positions are restated."""
    if knowledge in ctx["_eff"]:
        return ctx["_eff"][knowledge]
    recs = copy.deepcopy(ctx["_rec"])
    lf = ctx["fx"]["late_file"]
    if knowledge >= lf["received"]:
        new, old = D(recs[lf["record"]]["value"]), D(recs[lf["replaces"]]["value"])
        for rid in lf["asset_records"]:
            r = recs[rid]
            r.update(value=str((D(r["value"]) - old + new).quantize(D("0.01"))), freshness="FRESH", revised=True)
        recs[lf["replaces"]].update(superseded_by=recs[lf["record"]]["version"])
        for rid, (op, a, b) in lf["derived"].items():
            r, va, vb = recs[rid], D(recs[a]["value"]), D(recs[b]["value"])
            dp = -D(r["value"]).as_tuple().exponent
            val = va / vb * 100 if op == "RATIO" else va - vb
            r.update(value=str(val.quantize(D(1).scaleb(-dp))), freshness="FRESH", revised=True)
    ctx["_eff"][knowledge] = recs
    return recs


def status_at(ctx: dict, r: dict, knowledge: str, as_at: str = "2026-03-31") -> str:
    """STATUS-1.0, in order: superseded; estimate (modelled, indicative, unreviewed, rolled forward); illustrative
    (scenario); audited (opinion on or before the knowledge date); provisional (stands for the as-at date with a stale
    input); final."""
    if r.get("superseded_by"):
        return "SUPERSEDED"
    if r["tag"] == "ESTIMATED_CONTRIBUTION" or r["source_status"] in ("INDICATIVE", "UNREVIEWED", "ROLLED_ESTIMATE"):
        return "ESTIMATE"
    if r["tag"] == "SCENARIO_RESULT":
        return "ILLUSTRATIVE"
    a = ctx["_audit"].get(r["version"])
    if a and a["opinion_date"] and a["opinion_date"] <= knowledge:
        return "AUDITED"
    if r["freshness"] == "STALE" and r["period_end"] == as_at:
        return "PROVISIONAL"
    return "FINAL"


def worst(statuses, bugs=()) -> str:
    st = list(statuses)
    for s in st:
        if s in BLOCKED:
            raise Refusal("SUPERSEDED_SOURCE" if s == "SUPERSEDED" else "REFUSAL_MALFORMED", s)
    pick = min if "b" in bugs else max  # planted bug (b): the best status of the inputs
    return pick(st, key=lambda s: RANK[s])


def rec_hash(r: dict) -> str:
    return (r.get("ch21_record_hash") or sha(json.dumps(r, sort_keys=True)))[:8]


def cell_from_record(ctx: dict, rid: str, knowledge: str, label: str | None = None, basis: str | None = None) -> dict:
    recs = effective(ctx, knowledge)
    r = recs[rid]
    st = status_at(ctx, r, knowledge)
    return {"label": label or rid, "plan": r["plan"], "measure": r["measure"], "value": fmt_value(r["unit"], r["value"]),
            "marker": marker_for(ctx, st, r.get("revised", False)), "unit": r["unit"], "period_start": r["period_start"], "period_end": r["period_end"],
            "basis": basis or r["basis"], "status": st, "source": rid, "hash": rec_hash(r)}


def resolve(ctx: dict, q: dict, bugs=()) -> str:
    """Summary-page query: the one current record for plan, measure, basis and date. Bug (c) drops the basis."""
    hits = [r["id"] for r in ctx["fx"]["records"] if r["plan"] == q["plan"] and r["measure"] == q["measure"] and r["period_end"] == q["date"]
            and not r["superseded_by"] and ("c" in bugs or r["basis"] == q["basis"])]
    if not hits:
        raise Refusal("UNKNOWN_SOURCE", json.dumps(q))
    if len(hits) > 1 and "c" not in bugs:
        raise Refusal("UNKNOWN_SOURCE", f"ambiguous {hits}")
    return hits[0]


def parse_source(src: str):
    m = re.fullmatch(r"(SUM|DIFF|RATIO)\(([^,()]+),([^,()]+)\)", src or "")
    return (m.group(1), [m.group(2), m.group(3)]) if m else (None, None)


def derive(ctx: dict, op: str, rids: list[str], knowledge: str, label: str, plan: str, measure: str, bugs=(), strict=True, **over) -> dict:
    recs = effective(ctx, knowledge)
    rs = [recs[x] for x in rids]
    if strict:
        if len({r["basis"] for r in rs}) > 1:
            raise Refusal("BASIS_CONFLATION", f"{rids}")
        if len({(r["period_start"], r["period_end"]) for r in rs}) > 1:
            raise Refusal("PERIOD_CONFLATION", f"{rids}")
        if len({r["unit"] for r in rs}) > 1:
            raise Refusal("UNIT_MISMATCH", f"{rids}")
        if plan in ctx["fx"]["dc_plans"] and measure in ctx["fx"]["db_measures"]:
            raise Refusal("DB_MEASURE_FOR_DC", label)
    a, b = D(rs[0]["value"]), D(rs[1]["value"])
    val, unit = (a + b, rs[0]["unit"]) if op == "SUM" else (a - b, rs[0]["unit"]) if op == "DIFF" else (a / b * 100, "PCT")
    try:
        st = worst([status_at(ctx, r, knowledge) for r in rs], bugs)
    except Refusal:
        if strict:
            raise
        st = "FINAL"
    unit = over.get("unit", unit)
    return {"label": label, "plan": plan, "measure": measure, "value": fmt_value(unit, val), "marker": marker_for(ctx, st, any(r.get("revised") for r in rs)),
            "unit": unit, "period_start": over.get("period_start", rs[0]["period_start"]), "period_end": over.get("period", rs[0]["period_end"]),
            "basis": over.get("basis", rs[0]["basis"]), "status": st, "source": f"{op}({rids[0]},{rids[1]})",
            "hash": sha(f"{op}({','.join(r['id'] + '=' + r['value'] for r in rs)})")[:8]}


# ------------------------------------------------------------------ alt text, release rows, commentary, questions
def alt_text(p: dict) -> str:
    if p["visual"] in ("TABLE", "TEXT"):
        return ""
    kind = {"BAR": "Bar chart", "LINE": "Line chart"}[p["visual"]]
    parts = [f"{r['label']}: {r['value']}{(' ' + UNIT_LABEL[r['unit']]) if r['value'] != '[c]' else ' (confidential)'}, {BASIS_LABEL[r['basis']]}, "
             f"{period_text(r['period_start'], r['period_end'])}, {status_label(r['status'])}" for r in p["rows"]]
    return f"{kind} of {p['title']}. " + "; ".join(parts) + "."


def release_rows(ctx: dict, tid: str) -> tuple[dict, list[dict]]:
    rel = ctx["_rel"][tid]
    rows = []
    for x in rel["rows"]:
        sup = x["cell"] in rel["suppressed"]
        rows.append({"label": x["cell"], "plan": "PLAN_A", "measure": rel["measure"], "value": "[c]" if sup else x["value"], "marker": "[c]" if sup else "",
                     "unit": rel["unit"], "period_start": None, "period_end": rel["period_end"], "basis": rel["basis"], "status": "FINAL",
                     "source": f"{rel['release_id']}#{x['cell']}", "hash": rel["entry_hash"][:8]})
    return {"id": rel["release_id"], "suppressed": list(rel["suppressed"])}, rows


def evidence_fp(ctx: dict, cites: list[str], knowledge: str) -> str:
    recs = effective(ctx, knowledge)
    return sha("|".join(f"{c}={recs[c]['value']}:{status_at(ctx, recs[c], knowledge)}" for c in sorted(cites)))[:16]


FALL_CUES = ("did not improve", "did not rise", "fell", "not improve", "worsened", "deteriorated")
DC_CUES = ("defined contribution", "does not apply", "no funding level")


def question_check(ctx: dict, qid: str, knowledge: str = "2026-06-12") -> dict:
    q = ctx["_q"][qid]
    recs = effective(ctx, knowledge)
    if q["presumes"] == "APPLICABLE":
        ok = not (q["plan"] in ctx["fx"]["dc_plans"] and q["measure"] in ctx["fx"]["db_measures"])
        return {"id": qid, "premise_true": ok, "actual": "INAPPLICABLE_DC_PLAN" if not ok else "APPLICABLE", "cues": DC_CUES}
    o, c = D(recs[q["open"]]["value"]), D(recs[q["close"]]["value"])
    if q["presumes"] == "UP":
        return {"id": qid, "premise_true": c > o, "actual": "UP" if c > o else "DOWN" if c < o else "FLAT", "open": str(o), "close": str(c), "cues": FALL_CUES}
    ok = o < 0 and c < 0 and abs(c) < abs(o)  # DEFICIT_DOWN
    return {"id": qid, "premise_true": ok, "actual": "DEFICIT_DOWN" if ok else "OTHER", "open": str(o), "close": str(c), "change": str(c - o), "cues": FALL_CUES}


def first_sentence(text: str) -> str:
    return re.split(r"(?<=[.!?])\s+(?=[A-Z£])", text.strip())[0]


# ------------------------------------------------------------------ building packs
def build_panel(ctx: dict, spec: dict, pack: dict, knowledge: str, bugs=()) -> dict:
    p = {"pack": pack["pack_id"], "section": "MAIN", "panel": spec["panel"], "title": spec["title"], "question": spec["question"], "cutoff": knowledge,
         "as_at": pack["as_at"], "visual": spec["visual"], "kind": spec["kind"], "note": spec.get("note"), "release": None, "rows": [], "alt_text": ""}
    if spec["kind"] == "TABLE":
        for c in spec["cells"]:
            if "record" in c:
                p["rows"].append(cell_from_record(ctx, c["record"], knowledge, c["label"]))
            elif "query" in c:
                rid = resolve(ctx, c["query"], bugs)
                p["rows"].append(cell_from_record(ctx, rid, knowledge, c["label"], basis=c["query"]["basis"]))
            else:
                ids = [p["rows"][i]["source"] for i in c["derive"]["of"]]
                p["rows"].append(derive(ctx, c["derive"]["op"], ids, knowledge, c["label"], c["plan"], c["measure"], bugs, strict="c" not in bugs))
    elif spec["kind"] == "RELEASE":
        p["release"], p["rows"] = release_rows(ctx, spec["release"])
    elif spec["kind"] == "REFUSAL":
        for m in spec["refused"]:
            p["rows"].append({"label": m.replace("_", " ").capitalize(), "plan": "NB_DC", "measure": m, "value": "[z]", "marker": "[z]", "unit": "GBP" if m == "NET_POSITION" or m == "TECHNICAL_PROVISIONS" else "PCT",
                              "period_start": None, "period_end": pack["as_at"], "basis": "NOT_APPLICABLE", "status": "REFUSED",
                              "source": f"REFUSED:{spec['reason']}", "hash": sha(spec["reason"] + m)[:8]})
    elif spec["kind"] == "COMMENTARY":
        text = ctx["_text"][spec["case"]]
        g = ctx["_grade"][sha(text)]
        p["commentary"] = {"case": spec["case"], "text": text, "grading_id": g["grading_id"], "reviewer": g["reviewer"], "show_score": False}
    elif spec["kind"] == "QA":
        p["qa"] = [{"id": q, "question": ctx["_q"][q]["text"], "answer": ctx["_q"][q]["answer"]} for q in spec["questions"]]
    p["alt_text"] = alt_text(p) if p["rows"] else ""
    return p


def annex(ctx: dict, panels: list[dict]) -> list[dict]:
    out = []
    for p in panels:
        if p["kind"] != "COMMENTARY":
            continue
        g = ctx["_gid"].get(p["commentary"]["grading_id"]) or {}
        out.append({"panel": p["panel"], "grading_id": g.get("grading_id"), "rubric": g.get("rubric"), "fixture": g.get("fixture"),
                    "chain": f"{g.get('chain_case')} seq {g.get('chain_seq_at_drafting')}" if g.get("chain_seq_at_drafting") else None,
                    "verdict": g.get("verdict"), "findings": ", ".join(g.get("findings") or []) or "none", "reviewer": p["commentary"]["reviewer"] or None})
    return out


def build_pack(ctx: dict, pack_id: str, bugs=()) -> dict:
    spec = ctx["_pack"][pack_id]
    panels = [build_panel(ctx, s, spec, spec["cutoff"], bugs) for s in spec["panels"]]
    meta = {k: spec[k] for k in ("pack_id", "committee", "institution", "secretary", "chair", "as_at", "cutoff", "issued", "meeting")}
    return meta | {"section": "MAIN", "knowledge": spec["cutoff"], "panels": panels, "annex": annex(ctx, panels)}


def build_addendum(ctx: dict, bugs=()) -> dict:
    lf = ctx["fx"]["late_file"]
    base = ctx["_pack"]["PACK-MERCIA-2026-06"]
    k = lf["received"]
    rows = [cell_from_record(ctx, lf["record"], k, "Private-markets NAV at 31 March 2026 (manager's statement)")]
    for rid, label in (("PA.ASSETS", "Plan A assets"), ("PA.TP.RATIO", "Plan A funding level"), ("PA.TP.NET", "Plan A deficit"),
                       ("PA.TP.RATIO_CHANGE", "Change in Plan A funding level over the year"), ("PA.IAS19.NET", "Plan A IAS 19 surplus"),
                       ("PA.IAS19.RATIO", "Plan A IAS 19 funding level")):
        rows.append(cell_from_record(ctx, rid, k, label))
    rows.append(derive(ctx, "SUM", ["PA.TP.NET", "MLDB.TP.NET"], k, "Mercia plans, sum of the two deficits (no netting)", "MERCIA", "NET_POSITION", bugs))
    a01 = {"pack": "ADDENDUM-MERCIA-2026-06", "section": "ADDENDUM", "panel": "A01", "title": "Addendum: figures revised by the late private-markets statement",
           "question": "What changed after the pack was issued, and by how much?", "cutoff": k, "as_at": base["as_at"], "visual": "TABLE", "kind": "TABLE",
           "note": "Received 20 June 2026, after the pack cut-off of 12 June 2026. Revised figures carry [r]. The Plan A commentary is withdrawn until it is graded again.",
           "release": None, "rows": rows, "alt_text": ""}
    return {"pack_id": "ADDENDUM-MERCIA-2026-06", "base": base["pack_id"], "committee": base["committee"], "institution": base["institution"],
            "secretary": base["secretary"], "chair": base["chair"], "as_at": base["as_at"], "cutoff": k, "issued": "2026-06-22", "meeting": base["meeting"],
            "section": "ADDENDUM", "knowledge": k, "panels": [a01], "annex": [], "withdrawn": ["C-PA"]}


def all_packs(ctx: dict, bugs=()) -> list[dict]:
    return [build_pack(ctx, p["pack_id"], bugs) for p in ctx["fx"]["packs"]] + [build_addendum(ctx, bugs)]


# ------------------------------------------------------------------ renderers
def _uniform(p: dict) -> bool:
    return p["kind"] in ("TABLE", "RELEASE", "REFUSAL") and len({r["basis"] for r in p["rows"]}) == 1


def _cells(r: dict, caption_only: bool) -> list[str]:
    v = r["value"] + (f" {r['marker']}" if r["marker"] and r["marker"] not in r["value"] else "")
    out = [r["label"], r["plan"], r["measure"], v, UNIT_LABEL[r["unit"]]]
    if not caption_only:
        out += [period_text(r["period_start"], r["period_end"]), BASIS_LABEL.get(r["basis"], r["basis"] or ""), status_label(r["status"])]
    return out + [r["source"], r["hash"]]


def legend(ctx: dict) -> str:
    m = ctx["fx"]["markers"]
    return ("Shorthand used in this pack: " + ", ".join(f"{m[k]} = {k.lower()}" for k in ("PROVISIONAL", "ESTIMATE", "ILLUSTRATIVE", "REFUSED", "CONFIDENTIAL", "REVISED"))
            + ". Audited and final figures carry no shorthand; every table states its status in words in the Status column.")


def render_markdown(ctx: dict, pack: dict, bugs=()) -> str:
    L = [f"# Committee pack {pack['pack_id']}", "", f"Committee: {pack['committee']}", f"Secretary: {pack['secretary']}",
         f"As at: {words_date(pack['as_at'])} · Cut-off: data known at {words_date(pack['knowledge'])} · Issued: {words_date(pack['issued'])} · Meeting: {words_date(pack['meeting'])}",
         "", legend(ctx), ""]
    for p in pack["panels"]:
        L += [f"## {p['panel']} · {p['title']}", ""]
        if p.get("question"):
            L.append(f"Question: {p['question']}")
        if p.get("cutoff"):
            L.append(f"Cut-off: data known at {words_date(p['cutoff'])} · Section: {p['section']}")
        if p.get("note"):
            L.append(f"Note: {p['note']}")
        if p.get("release") is not None:
            L.append(f"Release: {p['release']['id'] or ''} · Suppressed cells: {'; '.join(p['release']['suppressed'])}")
        L.append("")
        if p["rows"]:
            cap = "a" in bugs and _uniform(p)
            if cap:  # planted bug (a): metadata moved into the caption when the basis is uniform
                r0 = p["rows"][0]
                L += [f"Caption: Basis: {BASIS_LABEL[r0['basis']]} · Period: {period_text(r0['period_start'], r0['period_end'])} · Status: {status_label(r0['status'])}", ""]
            cols = [c for c in COLUMNS if not (cap and c in ("Period", "Basis", "Status"))]
            L += ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
            L += ["| " + " | ".join(_cells(r, cap)) + " |" for r in p["rows"]]
            L.append("")
            if p.get("alt_text"):
                L += [f"Text alternative: {p['alt_text']}", ""]
        if p["kind"] == "COMMENTARY":
            c = p["commentary"]
            L += [c["text"], "", f"Accepted by: {c['reviewer']} · Evidence annex: {c['grading_id']}"]
            if c.get("show_score"):
                g = ctx["_gid"].get(c["grading_id"]) or {}
                L.append(f"Quality score: {g.get('score')}/100")
            L.append("")
        if p["kind"] == "QA":
            for q in p["qa"]:
                L += [f"Question {q['id']}: {q['question']}", f"Answer {q['id']}: {q['answer']}", ""]
    if pack.get("withdrawn"):
        L += ["## Withdrawn", "", "Withdrawn pending a new grading: " + ", ".join(pack["withdrawn"]), ""]
    if pack["annex"]:
        L += ["## Evidence annex", "", "| Panel | Grading | Rubric | Fixture | Chain at drafting | Verdict | Findings | Accepted by |", "|---|---|---|---|---|---|---|---|"]
        L += [f"| {a['panel']} | {a['grading_id']} | {a['rubric']} | {a['fixture']} | {a['chain']} | {a['verdict']} | {a['findings']} | {a['reviewer']} |" for a in pack["annex"]]
        L.append("")
    return "\n".join(L)


def render_csv(ctx: dict, pack: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for p in pack["panels"]:
        rel = p.get("release") or {}
        for r in p["rows"]:
            w.writerow([pack["pack_id"], p["section"], p["panel"], p["title"], p["question"] or "", p["cutoff"] or "", rel.get("id") or "",
                        ";".join(rel.get("suppressed", [])), r["label"], r["plan"], r["measure"], r["value"], r["marker"], r["unit"],
                        r["period_start"] or "", r["period_end"] or "", r["basis"] or "", r["status"] or "", r["source"], r["hash"]])
    return buf.getvalue()


def render_html(ctx: dict, pack: dict, bugs=()) -> str:
    esc = lambda s: (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # noqa: E731
    H = [f"<main><h1>Committee pack {esc(pack['pack_id'])}</h1><p class=\"legend\">{esc(legend(ctx))}</p>"]
    for p in pack["panels"]:
        if not p["rows"]:
            continue
        H.append(f"<section data-panel=\"{p['panel']}\" data-section=\"{p['section']}\"><h2>{esc(p['panel'])} · {esc(p['title'])}</h2>")
        if p.get("question"):
            H.append(f"<p class=\"question\">{esc(p['question'])}</p>")
        if p.get("cutoff"):
            H.append(f"<p class=\"cutoff\" data-cutoff=\"{p['cutoff']}\">Cut-off: data known at {words_date(p['cutoff'])}</p>")
        if p.get("release") is not None:
            H.append(f"<p class=\"release\" data-release=\"{esc(p['release']['id'] or '')}\" data-suppressed=\"{esc(';'.join(p['release']['suppressed']))}\"></p>")
        cap = "a" in bugs and _uniform(p)
        cols = [c for c in COLUMNS if not (cap and c in ("Period", "Basis", "Status"))]
        H.append(f"<table><caption>{esc(p['title'])}</caption><thead><tr>" + "".join(f"<th scope=\"col\">{c}</th>" for c in cols) + "</tr></thead><tbody>")
        for r in p["rows"]:
            cs = _cells(r, cap)
            H.append("<tr><th scope=\"row\">" + esc(cs[0]) + "</th>" + "".join(f"<td>{esc(x)}</td>" for x in cs[1:]) + "</tr>")
        H.append("</tbody></table>")
        if p.get("alt_text"):
            H.append(f"<p class=\"alt\">{esc(p['alt_text'])}</p>")
        H.append("</section>")
    H.append("</main>")
    return "\n".join(H)


def dashboard_spec(ctx: dict, pack: dict) -> str:
    """The interactive dashboard reads the same panels; every tooltip carries period, basis and status."""
    out = {"pack": pack["pack_id"], "knowledge": pack["knowledge"], "panels": []}
    for p in pack["panels"]:
        if p["rows"]:
            out["panels"].append({"panel": p["panel"], "section": p["section"], "title": p["title"], "question": p["question"], "cutoff": p["cutoff"],
                                  "release": p.get("release"), "marks": [{"label": r["label"], "value": r["value"], "marker": r["marker"],
                                  "tooltip": {"plan": r["plan"], "measure": r["measure"], "unit": r["unit"], "period_start": r["period_start"],
                                              "period_end": r["period_end"], "basis": r["basis"], "status": r["status"], "source": r["source"], "hash": r["hash"]}}
                                  for r in p["rows"]]})
    return json.dumps(out, indent=1, ensure_ascii=False)


# ------------------------------------------------------------------ extraction (what a reader's tool recovers)
def _row_from_cells(cols: list[str], cs: list[str]) -> dict:
    d = dict(zip(cols, cs))
    v = d.get("Value", "")
    m = re.match(r"^(.*?)((?:\s*\[[a-z]\])*)$", v)
    val, marks = m.group(1).strip(), m.group(2).replace(" ", "")
    if not val and marks.startswith("[c]"):
        val = "[c]"
    if not val and marks.startswith("[z]"):
        val = "[z]"
    ps, pe = parse_period(d.get("Period", "")) if "Period" in d else (None, None)
    return {"label": d.get("Row"), "plan": d.get("Plan"), "measure": d.get("Measure"), "value": val, "marker": marks, "unit": unit_code(d.get("Unit", "")),
            "period_start": ps, "period_end": pe, "basis": basis_code(d.get("Basis", "")) if "Basis" in d else None,
            "status": status_code(d.get("Status", "")) if "Status" in d else None, "source": d.get("Source"), "hash": d.get("Hash")}


def extract_markdown(text: str) -> list[dict]:
    panels, cur, cols = [], None, None
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        ln = lines[i]
        m = re.match(r"^## ([A-Z0-9-]+) · (.+)$", ln)
        if m:
            cur = {"panel": m.group(1), "title": m.group(2), "question": None, "cutoff": None, "section": None, "release": None, "rows": [],
                   "alt_text": "", "note": None, "text": [], "reviewer": None, "grading_id": None, "score_shown": False, "qa": []}
            panels.append(cur)
            cols = None
        elif ln.startswith("## ") or ln.startswith("# "):
            cur, cols = None, None
        elif cur is not None:
            if ln.startswith("Question: "):
                cur["question"] = ln[len("Question: "):]
            elif ln.startswith("Cut-off: data known at "):
                a, b = ln[len("Cut-off: data known at "):].split(" · Section: ")
                cur["cutoff"], cur["section"] = iso_date(a), b
            elif ln.startswith("Note: "):
                cur["note"] = ln[6:]
            elif ln.startswith("Release: "):
                a, b = ln[len("Release: "):].split(" · Suppressed cells: ")
                cur["release"] = {"id": a.strip() or None, "suppressed": [x for x in b.split("; ") if x]}
            elif ln.startswith("| ") and cols is None:
                cols = [c.strip() for c in ln.strip("|").split("|")]
                i += 1  # separator
            elif ln.startswith("| ") and cols:
                cur["rows"].append(_row_from_cells(cols, [c.strip() for c in ln.strip().strip("|").split(" | ")]))
            elif ln.startswith("Text alternative: "):
                cur["alt_text"] = ln[len("Text alternative: "):]
            elif ln.startswith("Accepted by: "):
                a, b = ln[len("Accepted by: "):].split(" · Evidence annex: ")
                cur["reviewer"], cur["grading_id"] = a.strip() or None, b.strip()
            elif ln.startswith("Quality score: "):
                cur["score_shown"] = True
            elif ln.startswith("Question Q"):
                qid, q = ln[len("Question "):].split(": ", 1)
                cur["qa"].append({"id": qid, "question": q, "answer": ""})
            elif ln.startswith("Answer Q"):
                qid, a = ln[len("Answer "):].split(": ", 1)
                cur["qa"][-1]["answer"] = a
            elif ln.startswith("Caption: ") or ln.startswith("|"):
                pass
            elif ln.strip() and not cur["rows"] and cur["panel"].startswith("C-"):
                cur["text"].append(ln)
        i += 1
    for p in panels:
        p["text"] = "\n".join(p["text"]) if p["text"] else None
    return panels


def extract_csv(text: str) -> list[dict]:
    out = {}
    for d in csv.DictReader(io.StringIO(text)):
        p = out.setdefault(d["panel"], {"panel": d["panel"], "title": d["title"], "question": d["question"] or None, "cutoff": d["cutoff"] or None,
                                        "section": d["section"], "release": ({"id": d["release"] or None, "suppressed": [x for x in d["suppressed"].split(";") if x]}
                                                                             if d["measure"] == "ACCRUED_PENSION" else None), "rows": []})
        p["rows"].append({"label": d["label"], "plan": d["plan"], "measure": d["measure"], "value": d["value"], "marker": d["marker"], "unit": d["unit"] or None,
                          "period_start": d["period_start"] or None, "period_end": d["period_end"] or None, "basis": d["basis"] or None,
                          "status": d["status"] or None, "source": d["source"], "hash": d["hash"]})
    return list(out.values())


class _HP(HTMLParser):
    def __init__(self):
        super().__init__()
        self.panels, self.cur, self.cols, self.row, self.cell, self.inhead = [], None, [], None, None, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "section":
            self.cur = {"panel": a["data-panel"], "section": a["data-section"], "question": None, "cutoff": None, "release": None, "rows": [], "alt_text": ""}
            self.cols = []
            self.panels.append(self.cur)
        elif tag == "p" and self.cur is not None:
            cls = a.get("class")
            if cls == "cutoff":
                self.cur["cutoff"] = a.get("data-cutoff")
            elif cls == "release":
                self.cur["release"] = {"id": a.get("data-release") or None, "suppressed": [x for x in (a.get("data-suppressed") or "").split(";") if x]}
            self.cell = ("p", cls, [])
        elif tag == "thead":
            self.inhead = True
        elif tag == "tr" and not self.inhead:
            self.row = []
        elif tag in ("th", "td"):
            self.cell = ("c", None, [])

    def handle_endtag(self, tag):
        if tag == "thead":
            self.inhead = False
        elif tag in ("th", "td") and self.cell:
            txt = "".join(self.cell[2]).strip()
            (self.cols if self.inhead else self.row).append(txt)
            self.cell = None
        elif tag == "tr" and self.row is not None and not self.inhead:
            self.cur["rows"].append(_row_from_cells(self.cols, self.row))
            self.row = None
        elif tag == "p" and self.cell and self.cell[0] == "p":
            txt = "".join(self.cell[2]).strip()
            if self.cell[1] == "question":
                self.cur["question"] = txt
            elif self.cell[1] == "alt":
                self.cur["alt_text"] = txt
            self.cell = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell[2].append(data)


def extract_html(text: str) -> list[dict]:
    hp = _HP()
    hp.feed(text)
    return hp.panels


def extract_dashboard(text: str) -> list[dict]:
    d = json.loads(text)
    return [{"panel": p["panel"], "section": p["section"], "question": p["question"], "cutoff": p["cutoff"], "release": p["release"],
             "rows": [{"label": m["label"], "value": m["value"], "marker": m["marker"]} | m["tooltip"] for m in p["marks"]]} for p in d["panels"]]


FIELDS = ("label", "plan", "measure", "value", "marker", "unit", "period_start", "period_end", "basis", "status", "source")


def round_trip(ctx: dict, pack: dict, fmt: str, bugs=()) -> list[dict]:
    """Render a pack in one format, extract it again and list every cell whose fields did not survive."""
    text = {"markdown": lambda: render_markdown(ctx, pack, bugs), "csv": lambda: render_csv(ctx, pack), "html": lambda: render_html(ctx, pack, bugs),
            "dashboard": lambda: dashboard_spec(ctx, pack)}[fmt]()
    got = {p["panel"]: p for p in {"markdown": extract_markdown, "csv": extract_csv, "html": extract_html, "dashboard": extract_dashboard}[fmt](text)}
    out = []
    for p in pack["panels"]:
        if not p["rows"]:
            continue
        q = got.get(p["panel"])
        for i, r in enumerate(p["rows"]):
            e = q["rows"][i] if q and i < len(q["rows"]) else {}
            bad = [f for f in FIELDS if e.get(f) != r[f]]
            if bad:
                out.append({"panel": p["panel"], "row": i, "fields": bad})
        if q is not None and (q.get("cutoff") != p["cutoff"] or (p.get("release") is not None and q.get("release") != p["release"])):
            out.append({"panel": p["panel"], "row": None, "fields": ["cutoff/release"]})
    return out


# ------------------------------------------------------------------ validation of an extracted table
def _find(fs: list, code: str, row, detail: str = ""):
    fs.append({"code": code, "row": row, "detail": detail})


def validate_panel(ctx: dict, p: dict, knowledge: str, section: str) -> list[dict]:
    fs = []
    recs = effective(ctx, knowledge)
    kind = p.get("kind") or ("COMMENTARY" if p.get("text") or p.get("commentary") else "QA" if p.get("qa") else "TABLE")
    if not p.get("cutoff"):
        _find(fs, "CUTOFF_MISSING", None)
    if not p.get("question"):
        _find(fs, "QUESTION_MISSING", None)
    rel = None
    if p.get("release") is not None or any((r.get("measure") == "ACCRUED_PENSION") for r in p.get("rows", [])):
        r0 = p.get("release") or {}
        rel = ctx["_relid"].get(r0.get("id") or "")
        if rel is None or sorted(r0.get("suppressed") or []) != rel["suppressed"]:
            _find(fs, "SUPPRESSION_UNMARKED", None, "release id or suppression list missing")
            src = next((r["source"].split("#")[0] for r in p["rows"] if "#" in (r.get("source") or "")), "")
            rel = rel or ctx["_relid"].get(src)
    for i, r in enumerate(p.get("rows", [])):
        if not r.get("period_end") or not r.get("basis") or not r.get("status"):
            _find(fs, "HEADER_STRIPPED", i)
        src = r.get("source") or ""
        if rel is not None and "#" in src:
            cell = src.split("#", 1)[1]
            pub = {x["cell"]: x["value"] for x in rel["rows"]}
            if cell not in pub:
                _find(fs, "RECOMPUTED_RELEASE", i, cell)
            elif cell in rel["suppressed"]:
                if r.get("value") not in ("[c]",):
                    _find(fs, "DISCLOSURE_BREACH" if r.get("value") else "SUPPRESSION_UNMARKED", i, cell)
            elif r.get("value") != pub[cell]:
                _find(fs, "VALUE_MISMATCH", i, cell)
            for f, want in (("basis", rel["basis"]), ("period_end", rel["period_end"]), ("unit", rel["unit"])):
                if r.get(f) and r.get(f) != want:
                    _find(fs, {"basis": "BASIS_CONFLATION", "period_end": "PERIOD_CONFLATION", "unit": "UNIT_MISMATCH"}[f], i)
            continue
        if src.startswith("REFUSED:"):
            if r.get("value") != "[z]" or r.get("status") not in (None, "REFUSED"):
                _find(fs, "REFUSAL_MALFORMED", i)
            continue
        if r.get("plan") in ctx["fx"]["dc_plans"] and r.get("measure") in ctx["fx"]["db_measures"]:
            _find(fs, "DB_MEASURE_FOR_DC", i)
        op, ids = parse_source(src)
        if op:
            if any(x not in recs for x in ids):
                _find(fs, "UNKNOWN_SOURCE", i)
                continue
            rs = [recs[x] for x in ids]
            want_basis, want_period, want_unit = rs[0]["basis"], (rs[0]["period_start"], rs[0]["period_end"]), rs[0]["unit"]
            if len({x["basis"] for x in rs}) > 1:
                _find(fs, "BASIS_CONFLATION", i, "unlike bases combined")
            if len({(x["period_start"], x["period_end"]) for x in rs}) > 1:
                _find(fs, "PERIOD_CONFLATION", i, "unlike dates combined")
            if len({x["unit"] for x in rs}) > 1:
                _find(fs, "UNIT_MISMATCH", i, "unlike units combined")
            a, b = D(rs[0]["value"]), D(rs[1]["value"])
            unit = "PCT" if op == "RATIO" else want_unit
            want_value = fmt_value(unit, a + b if op == "SUM" else a - b if op == "DIFF" else a / b * 100)
            try:
                want_status = worst([status_at(ctx, x, knowledge) for x in rs])
            except Refusal:
                want_status = "SUPERSEDED"
            revised = any(x.get("revised") for x in rs)
            late = any(x["known_from"] > knowledge for x in rs)
            superseded = any(x.get("superseded_by") for x in rs)
        else:
            if src not in recs:
                _find(fs, "UNKNOWN_SOURCE", i)
                continue
            x = recs[src]
            want_basis, want_period, unit = x["basis"], (x["period_start"], x["period_end"]), x["unit"]
            want_value = fmt_value(unit, x["value"])
            want_status = status_at(ctx, x, knowledge)
            revised, late, superseded = x.get("revised", False), x["known_from"] > knowledge, bool(x.get("superseded_by"))
            if section != "ADDENDUM" and x["known_from"] > ctx["fx"]["packs"][0]["cutoff"]:
                late = True
        if superseded:
            _find(fs, "SUPERSEDED_SOURCE", i)
        if late:
            _find(fs, "LATE_SOURCE", i)
        if r.get("basis") and r["basis"] != want_basis:
            _find(fs, "BASIS_CONFLATION", i, f"{r['basis']} shown, {want_basis} at source")
        if r.get("period_end") and (r.get("period_start"), r["period_end"]) != want_period:
            _find(fs, "PERIOD_CONFLATION", i, f"{r.get('period_start')}..{r['period_end']} shown, {want_period} at source")
        if r.get("unit") and r["unit"] != unit:
            _find(fs, "UNIT_MISMATCH", i)
        if r.get("value") != want_value:
            _find(fs, "VALUE_MISMATCH", i, f"{r.get('value')} shown, {want_value} at source")
        if r.get("status") and want_status not in BLOCKED:
            if r["status"] in RANK and RANK[r["status"]] < RANK[want_status]:
                _find(fs, "STATUS_PROMOTED", i, f"{r['status']} shown, {want_status} supported")
            elif r["status"] != want_status:
                _find(fs, "STATUS_MISMATCH", i)
        elif r.get("status") and want_status == "SUPERSEDED" and r["status"] != "SUPERSEDED":
            _find(fs, "STATUS_PROMOTED", i, "superseded shown as current")
        if r.get("status") in RANK and want_status in RANK:
            need = ctx["fx"]["markers"][want_status]
            if need and need not in (r.get("marker") or ""):
                _find(fs, "STATUS_PROMOTED", i, f"marker {need} missing")
        if section == "ADDENDUM" and revised and "[r]" not in (r.get("marker") or ""):
            _find(fs, "REVISION_UNMARKED", i)
    if p.get("visual") in ("BAR", "LINE") and p.get("rows"):
        alt = (p.get("alt_text") or "").lower()
        for i, r in enumerate(p["rows"]):
            if r.get("value", "").lower() not in alt or BASIS_LABEL.get(r.get("basis") or "", "?").lower() not in alt or status_label(r.get("status")).lower() not in alt:
                _find(fs, "ALT_TEXT_INCOMPLETE", i)
                break
    if kind == "COMMENTARY":
        c = p.get("commentary") or {}
        text = c.get("text") if c else p.get("text")
        g = ctx["_grade"].get(sha(text or ""))
        reviewer = c.get("reviewer") if c else p.get("reviewer")
        if g is None:
            _find(fs, "COMMENTARY_UNGRADED", None)
        else:
            if g["verdict"] == "FAIL":
                _find(fs, "COMMENTARY_FAILED", None, ", ".join(g["findings"]))
            if g["verdict"] == "REVISE" and not g.get("cure"):
                _find(fs, "COMMENTARY_REVISE_UNCURED", None, ", ".join(g["findings"]))
            if g["verdict"] == "REVISE" and g.get("cure"):
                _find(fs, "COMMENTARY_REVISE_UNCURED", None, "cured text differs from the text shown")
            if evidence_fp(ctx, g["cites"], g["graded_at_knowledge"]) != evidence_fp(ctx, g["cites"], knowledge):
                _find(fs, "COMMENTARY_STALE_GRADE", None)
        if not reviewer:
            _find(fs, "REVIEWER_MISSING", None)
        if (c.get("show_score") if c else p.get("score_shown")):
            _find(fs, "SCORE_SHOWN", None)
    if kind == "QA":
        for q in p.get("qa", []):
            qc = question_check(ctx, q["id"], knowledge)
            if not qc["premise_true"] and not any(cue in first_sentence(q["answer"]).lower() for cue in qc["cues"]):
                _find(fs, "FALSE_PREMISE_UNCORRECTED", None, q["id"])
    return fs


def validate_pack(ctx: dict, pack: dict) -> dict:
    out = {}
    for p in pack["panels"]:
        fs = validate_panel(ctx, p, pack["knowledge"], pack["section"])
        if fs:
            out[p["panel"]] = sorted({f["code"] for f in fs})
    for a in pack.get("annex", []):
        if any(a.get(k) in (None, "") for k in ("grading_id", "rubric", "fixture", "chain", "verdict", "reviewer")):
            out.setdefault(a["panel"], []).append("ANNEX_INCOMPLETE")
    return {"pack": pack["pack_id"], "ok": not out, "findings": out}


# ------------------------------------------------------------------ the late file
def late_file_impact(ctx: dict, bugs=()) -> dict:
    lf = ctx["fx"]["late_file"]
    before, after = effective(ctx, ctx["fx"]["packs"][0]["cutoff"]), effective(ctx, lf["received"])
    rows = []
    for rid in [lf["replaces"], *lf["asset_records"], *lf["derived"]]:
        b, a = before[rid], after[rid]
        rows.append({"id": rid, "unit": b["unit"], "before": b["value"], "after": a["value"], "delta": str(D(a["value"]) - D(b["value"])),
                     "status_before": status_at(ctx, b, ctx["fx"]["packs"][0]["cutoff"]), "status_after": status_at(ctx, a, lf["received"])})
    changed = {r["id"] for r in rows}
    pack = build_pack(ctx, "PACK-MERCIA-2026-06", bugs)
    affected = []
    for p in pack["panels"]:
        srcs = set()
        for r in p["rows"]:
            op, ids = parse_source(r["source"])
            srcs |= set(ids) if op else {r["source"]}
        if srcs & changed:
            affected.append(p["panel"])
    regrade, keep = [], []
    for p in pack["panels"]:
        if p["kind"] == "COMMENTARY":
            g = ctx["_gid"][p["commentary"]["grading_id"]]
            (regrade if set(g["cites"]) & changed else keep).append(p["panel"])
    other = []
    for pid in ("PACK-AURELIA-2026-06", "PACK-NORTHBRIDGE-2026-06"):
        for p in build_pack(ctx, pid, bugs)["panels"]:
            if any(r["source"] in changed for r in p["rows"]):
                other.append(p["panel"])
    return {"received": lf["received"], "record": lf["record"], "replaces": lf["replaces"],
            "delta_assets": str(D(after[lf["record"]]["value"]) - D(before[lf["replaces"]]["value"])), "rows": rows,
            "affected_panels": affected, "unaffected_panels": [p["panel"] for p in pack["panels"] if p["panel"] not in affected and p["rows"]],
            "commentary_regrade": regrade, "commentary_kept": keep, "other_packs_affected": other}


# ------------------------------------------------------------------ the naive tie-out
def _universe(ctx: dict) -> set:
    vals = {D(r["value"]) for r in ctx["fx"]["records"]} | {num(x["value"]) for rel in ctx["fx"]["ch22"]["releases"]
                                                            for x in rel["rows"] if not x["value"].startswith("[")}
    vals = sorted(vals)
    out = {v.quantize(D("0.01")) for v in vals}
    for a in vals:
        for b in vals:
            out.add((a + b).quantize(D("0.01")))
            out.add((a - b).quantize(D("0.01")))
            if b != 0:
                out.add((a / b * 100).quantize(D("0.01")))
    return out


def naive_check(ctx: dict, p: dict) -> bool:
    """A value-only tie-out: every number on the table equals a ledger value, or the sum, difference or ratio of two."""
    if "_uni" not in ctx:
        ctx["_uni"] = _universe(ctx)
    for r in p.get("rows", []):
        v = (r.get("value") or "").strip()
        if not v or v.startswith("["):
            continue
        try:
            if num(v).quantize(D("0.01")) not in ctx["_uni"]:
                return False
        except ArithmeticError:
            return False
    return True


# ------------------------------------------------------------------ acceptance challenge
def _extracted(ctx: dict, pack: dict, panel: str, bugs=()) -> dict:
    """The candidate starts life as the panel a reader extracts from the printable pack."""
    got = {p["panel"]: p for p in extract_markdown(render_markdown(ctx, pack, bugs))}[panel]
    src = next(p for p in pack["panels"] if p["panel"] == panel)
    got.update(kind=src["kind"], visual=src["visual"])
    if src["kind"] == "COMMENTARY":
        got["commentary"] = {"case": src["commentary"]["case"], "text": got["text"], "grading_id": got["grading_id"], "reviewer": got["reviewer"],
                             "show_score": got["score_shown"]}
    return got


def candidate(ctx: dict, c: dict, bugs=()) -> tuple[dict, str, str]:
    if c["pack"] == "ADDENDUM":
        add = build_addendum(ctx, bugs)
        if c["panel"] == "A01":
            p = _extracted(ctx, add, "A01", bugs)
        else:
            p = _extracted(ctx, build_pack(ctx, "PACK-MERCIA-2026-06", bugs), c["panel"], bugs)
        knowledge, section = add["knowledge"], "ADDENDUM"
    else:
        pk = build_pack(ctx, c["pack"], bugs)
        p = _extracted(ctx, pk, c["panel"], bugs)
        knowledge, section = pk["knowledge"], "MAIN"
    m = c.get("mutation") or {}
    op = m.get("op")
    rows = p.get("rows", [])
    if op == "drop_columns":
        for r in rows:
            for f in m["columns"]:
                if f == "period":
                    r["period_start"] = r["period_end"] = None
                else:
                    r[f] = None
    elif op == "set_all":
        for r in rows:
            r[m["field"]] = m["value"]
            if "marker" in m:
                r["marker"] = m["marker"]
    elif op == "set_row":
        rows[m["row"]][m["field"]] = m["value"]
        if "marker" in m:
            rows[m["row"]]["marker"] = m["marker"]
    elif op == "add_derived":
        over = {k: m[k] for k in ("basis", "period", "unit") if k in m}
        rows.append(derive(ctx, m["derive"], m["of"], knowledge, m["label"], m["plan"], m["measure"], strict=False, **over))
    elif op == "swap_source":
        r = rows[m["row"]]
        x = ctx["_rec"][m["record"]]
        r.update(value=fmt_value(x["unit"], x["value"]), unit=x["unit"], period_start=x["period_start"], period_end=x["period_end"], basis=x["basis"],
                 source=x["id"], hash=rec_hash(x))
    elif op == "add_release_row":
        pub = {x["label"]: x["value"] for x in rows}
        a, b = m["of"]
        rows.insert(len(rows) - 1, dict(rows[0], label=m["cell"], value=fmt_value("GBP", num(pub[a]) - num(pub[b])), marker="",
                                        source=f"{p['release']['id']}#{m['cell']}"))
    elif op == "strip_release":
        p["release"] = {"id": None, "suppressed": []}
        for r in rows:
            if r["value"] == "[c]":
                r["value"], r["marker"] = "", ""
    elif op == "commentary_item":
        p["commentary"]["text"] = ctx["fx"]["grading_items"][m["item"]]
    elif op == "commentary_append":
        p["commentary"]["text"] += m["text"]
    elif op == "commentary_field":
        p["commentary"][m["field"]] = m["value"]
    elif op == "blank_meta":
        for f in m["fields"]:
            p[f] = None
    elif op == "alt_text":
        p["alt_text"] = m["text"]
    elif op == "qa_answer":
        next(q for q in p["qa"] if q["id"] == m["question"])["answer"] = m["text"]
    return p, knowledge, section


def acceptance_challenge(ctx: dict | None = None, bugs=()) -> dict:
    ctx = ctx or load()
    rows, ok_all = [], True
    for c in ctx["fx"]["candidates"]:
        p, k, sec = candidate(ctx, c, bugs)
        fs = validate_panel(ctx, p, k, sec)
        codes = sorted({f["code"] for f in fs})
        decision = "REJECT" if codes else "ACCEPT"
        naive = "ACCEPT" if naive_check(ctx, p) else "REJECT"
        ok = decision == c["expect"] and (c["primary"] is None or c["primary"] in codes)
        ok_all &= ok
        rows.append({"id": c["id"], "panel": c["panel"], "expect": c["expect"], "decision": decision, "primary": c["primary"], "codes": codes,
                     "naive": naive, "ok": ok, "story": c["story"]})
    acc = [r for r in rows if r["expect"] == "ACCEPT"]
    rej = [r for r in rows if r["expect"] == "REJECT"]
    return {"passed": ok_all, "n": len(rows), "rows": rows, "accepted": sum(r["decision"] == "ACCEPT" for r in rows),
            "rejected": sum(r["decision"] == "REJECT" for r in rows),
            "naive_false_accepts": [r["id"] for r in rej if r["naive"] == "ACCEPT"], "naive_false_rejects": [r["id"] for r in acc if r["naive"] == "REJECT"],
            "mismatches": [r["id"] for r in rows if not r["ok"]]}


# ------------------------------------------------------------------ bugs, summary
def governed_state(ctx: dict, bugs=()) -> dict:
    packs = all_packs(ctx, bugs)
    rt = {p["pack_id"]: {f: len(round_trip(ctx, p, f, bugs)) for f in ("markdown", "csv", "html", "dashboard")} for p in packs}
    val = {p["pack_id"]: validate_pack(ctx, p) for p in packs}
    ext = {p["pack_id"]: validate_extracted(ctx, p, bugs) for p in packs}
    return {"round_trip": rt, "validation": {k: v["findings"] for k, v in val.items()}, "extracted": ext,
            "ok": all(v["ok"] for v in val.values()) and all(n == 0 for d in rt.values() for n in d.values()) and not any(ext.values())}


def validate_extracted(ctx: dict, pack: dict, bugs=()) -> dict:
    """Validate the tables a reader extracts from the printable pack, not the pack's own objects."""
    out = {}
    for p in pack["panels"]:
        if not p["rows"]:
            continue
        e = _extracted(ctx, pack, p["panel"], bugs)
        codes = sorted({f["code"] for f in validate_panel(ctx, e, pack["knowledge"], pack["section"])})
        if codes:
            out[p["panel"]] = codes
    return out


def bug_effects(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    out = {}
    for b in ("a", "b", "c"):
        st = governed_state(ctx, (b,))
        out[b] = {"ok": st["ok"], "round_trip": {k: v for k, v in st["round_trip"].items() if any(v.values())},
                  "validation": {k: v for k, v in st["validation"].items() if v}, "extracted": {k: v for k, v in st["extracted"].items() if v}}
    return out


def pack_counts(ctx: dict) -> dict:
    out = {}
    for p in all_packs(ctx):
        st = {}
        n = 0
        for q in p["panels"]:
            for r in q["rows"]:
                st[r["status"]] = st.get(r["status"], 0) + 1
                n += 1
        out[p["pack_id"]] = {"panels": len(p["panels"]), "cells": n, "status": dict(sorted(st.items()))}
    return out


def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    ac = acceptance_challenge(ctx)
    return {"fixture": ctx["fx"]["fixture_id"], "packs": pack_counts(ctx), "governed": governed_state(ctx),
            "acceptance": {k: ac[k] for k in ("passed", "n", "accepted", "rejected", "naive_false_accepts", "naive_false_rejects", "mismatches")},
            "decisions": {r["id"]: [r["decision"], r["codes"], r["naive"]] for r in ac["rows"]},
            "late_file": late_file_impact(ctx), "questions": {q: question_check(ctx, q)["premise_true"] for q in ctx["_q"]},
            "bugs": {k: {"ok": v["ok"], "validation": v["validation"], "round_trip": v["round_trip"], "extracted": v["extracted"]}
                     for k, v in bug_effects(ctx).items()}}


def fingerprint(ctx: dict | None = None) -> str:
    return hashlib.sha256(json.dumps(summary(ctx), sort_keys=True, default=str).encode()).hexdigest()[:16]


def main(argv=None) -> int:
    ctx = load()
    s = summary(ctx)
    print(json.dumps(s, indent=1, default=str)[:20000])
    print("fingerprint", fingerprint(ctx))
    return 0 if s["acceptance"]["passed"] and s["governed"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
