"""Chapter 24 independent oracle.

Verifies the committee-pack lab from first principles without reusing its rule code. It reads fixture CH24-1.0.0
itself, re-derives every record's status with its own decision table, recomputes the late-file restatement and every
derived cell with exact Fractions, parses the printable pack, the CSV export, the HTML page and the dashboard
specification with its own parsers, recomputes the Chapter 22 release identifiers from the live Chapter 22 chain and
the Chapter 23 commentary hashes from the live Chapter 21 chains, judges the 28 acceptance candidates with its own
checker, reruns its own naive tie-out, and confirms that each planted bug is caught. It imports the lab only to obtain
the packs, renderings and candidates it must check. Python 3 standard library only.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sys
from fractions import Fraction as Fr
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
ROOT = HERE.parents[1]
FIXTURE = HERE / "fixture_ch24.json"
F = json.loads(FIXTURE.read_text(encoding="utf-8"))
R = {r["id"]: r for r in F["records"]}
AUD = {a["version"]: a["opinion_date"] for a in F["audit_register"]}
CUTOFF = F["packs"][0]["cutoff"]
LATE = F["late_file"]["received"]
ORDER = ["AUDITED", "FINAL", "PROVISIONAL", "ESTIMATE", "ILLUSTRATIVE"]
MON = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
BASIS_WORDS = {"Technical provisions": "TECHNICAL_PROVISIONS", "IAS 19": "IAS_19", "Low dependency": "LOW_DEPENDENCY", "PPF section 179": "PPF_S179",
               "Buyout": "BUYOUT", "Market value": "MARKET_VALUE", "Cash paid or received": "CASH", "Market observation": "MARKET", "Exchange rate": "FX",
               "DC member funds": "DC_POTS", "Administration records": "ADMIN_RECORDS", "Not applicable": "NOT_APPLICABLE"}


def fr(s) -> Fr:
    return Fr(str(s).replace(",", ""))


def money(x: Fr) -> str:
    q = round(x * 100)
    sgn = "-" if q < 0 else ""
    q = abs(q)
    return f"{sgn}{q // 100:,}.{q % 100:02d}"


def plain(x: Fr, dp: int = 2) -> str:
    q = round(x * 10 ** dp)
    sgn = "-" if q < 0 else ""
    q = abs(q)
    return f"{sgn}{q // 10 ** dp}.{q % 10 ** dp:0{dp}d}"


def show(unit: str, x: Fr) -> str:
    return money(x) if unit in ("GBP", "EUR") else plain(x, 4) if unit == "RATE" else plain(x)


# ------------------------------------------------------------------ the ledger at a knowledge date, independently
def ledger(knowledge: str) -> dict:
    L = {k: dict(v, value=fr(v["value"]), revised=False) for k, v in R.items()}
    lf = F["late_file"]
    if knowledge >= lf["received"]:
        delta = L[lf["record"]]["value"] - L[lf["replaces"]]["value"]
        for k in lf["asset_records"]:
            L[k].update(value=L[k]["value"] + delta, freshness="FRESH", revised=True)
        L[lf["replaces"]]["superseded_by"] = "late file"
        a, l_tp, l_ias = L["PA.A.TECHNICAL_PROVISIONS"]["value"], L["PA.L.TECHNICAL_PROVISIONS"]["value"], L["PA.L.IAS_19"]["value"]
        new = {"PA.TP.RATIO": a / l_tp * 100, "PA.TP.NET": a - l_tp, "PA.IAS19.RATIO": L["PA.A.IAS_19"]["value"] / l_ias * 100,
               "PA.IAS19.NET": L["PA.A.IAS_19"]["value"] - l_ias}
        new["PA.TP.RATIO_CHANGE"] = Fr(plain(new["PA.TP.RATIO"], 6)) - L["PA.TP.RATIO_OPEN"]["value"]
        for k, v in new.items():
            dp = len(R[k]["value"].split(".")[1]) if "." in R[k]["value"] else 0
            L[k].update(value=Fr(plain(v, dp)), freshness="FRESH", revised=True)
    return L


def status(r: dict, knowledge: str) -> str:
    table = [
        (lambda: bool(r.get("superseded_by")), "SUPERSEDED"),
        (lambda: r["source_status"] in ("INDICATIVE", "UNREVIEWED", "ROLLED_ESTIMATE") or r["tag"] == "ESTIMATED_CONTRIBUTION", "ESTIMATE"),
        (lambda: r["tag"] == "SCENARIO_RESULT", "ILLUSTRATIVE"),
        (lambda: bool(AUD.get(r["version"])) and AUD[r["version"]] <= knowledge, "AUDITED"),
        (lambda: r["freshness"] == "STALE" and r["period_end"] == "2026-03-31", "PROVISIONAL"),
        (lambda: True, "FINAL"),
    ]
    return next(s for test, s in table if test())


def period_words(start, end) -> str:
    w = lambda iso: f"{int(iso[8:])} {MON[int(iso[5:7]) - 1]} {iso[:4]}"  # noqa: E731
    return f"{w(start)} to {w(end)}" if start else f"at {w(end)}"


def expect_cell(src: str, knowledge: str) -> dict | None:
    """What a cell drawn from 'src' must say, or None if src is not a ledger cell."""
    L = ledger(knowledge)
    m = re.fullmatch(r"(SUM|DIFF|RATIO)\((.+),(.+)\)", src)
    if m:
        a, b = L[m.group(2)], L[m.group(3)]
        if a["basis"] != b["basis"] or a["period_end"] != b["period_end"] or a["period_start"] != b["period_start"]:
            return {"bad": True}
        v = a["value"] + b["value"] if m.group(1) == "SUM" else a["value"] - b["value"] if m.group(1) == "DIFF" else a["value"] / b["value"] * 100
        unit = "PCT" if m.group(1) == "RATIO" else a["unit"]
        sts = [status(a, knowledge), status(b, knowledge)]
        if any(s not in ORDER for s in sts):
            return {"bad": True}
        st = max(sts, key=ORDER.index)
        return {"value": show(unit, v), "unit": unit, "basis": a["basis"], "period": period_words(a["period_start"], a["period_end"]), "status": st,
                "revised": a["revised"] or b["revised"], "known": max(a["known_from"], b["known_from"]), "superseded": False}
    if src not in L:
        return None
    r = L[src]
    return {"value": show(r["unit"], r["value"]), "unit": r["unit"], "basis": r["basis"], "period": period_words(r["period_start"], r["period_end"]),
            "status": status(r, knowledge), "revised": r["revised"], "known": r["known_from"], "superseded": bool(r.get("superseded_by"))}


# ------------------------------------------------------------------ own parsers
def parse_md(text: str) -> dict:
    out = {}
    for block in re.split(r"\n(?=## )", text):
        m = re.match(r"## ([A-Z0-9-]+) · ", block)
        if not m:
            continue
        lines = block.split("\n")
        tab = [ln for ln in lines if ln.startswith("|") and not ln.startswith("|---")]
        hdr = [c.strip() for c in tab[0].strip("|").split("|")] if tab else []
        rows = [dict(zip(hdr, [c.strip() for c in ln.strip("|").split("|")])) for ln in tab[1:]]
        get = lambda pfx: next((ln[len(pfx):] for ln in lines if ln.startswith(pfx)), None)  # noqa: E731
        out[m.group(1)] = {"rows": rows, "header": hdr, "question": get("Question: "), "cutoff": get("Cut-off: data known at "),
                           "alt": get("Text alternative: "), "release": get("Release: "), "block": block}
    return out


def parse_html_rows(text: str) -> dict:
    out = {}
    for sec in re.findall(r'<section data-panel="([^"]+)"[^>]*>(.*?)</section>', text, flags=re.S):
        hdr = re.findall(r'<th scope="col">([^<]*)</th>', sec[1])
        rows = []
        for tr in re.findall(r"<tr><th scope=\"row\">(.*?)</tr>", sec[1], flags=re.S):
            cells = [re.sub(r"<[^>]+>", "", c) for c in re.split(r"</th>|</td>", tr) if c.strip()]
            cells = [c.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").strip() for c in cells]
            rows.append(dict(zip(hdr, cells)))
        out[sec[0]] = rows
    return out


def value_of(cell: str) -> tuple[str, str]:
    m = re.match(r"^(.*?)\s*((?:\[[a-z]\])*)$", cell)
    return m.group(1).strip(), m.group(2)


# ------------------------------------------------------------------ own naive tie-out
def naive_universe() -> set:
    vals = sorted({fr(r["value"]) for r in F["records"]} | {fr(x["value"]) for rel in F["ch22"]["releases"] for x in rel["rows"] if x["value"][0] != "["})
    out = set()
    for a in vals:
        out.add(round(a * 100))
        for b in vals:
            out.add(round((a + b) * 100))
            out.add(round((a - b) * 100))
            if b:
                out.add(round(a / b * 10000))
    return out


U = None


def naive(rows) -> bool:
    global U
    U = U or naive_universe()
    for r in rows:
        v = (r.get("value") or "").strip()
        if not v or v.startswith("["):
            continue
        if round(fr(v) * 100) not in U:
            return False
    return True


# ------------------------------------------------------------------ own judgement of a candidate panel
def judge(p: dict, knowledge: str, section: str) -> set:
    why = set()
    if not p.get("cutoff"):
        why.add("CUTOFF_MISSING")
    if not p.get("question"):
        why.add("QUESTION_MISSING")
    rels = {r["release_id"]: r for r in F["ch22"]["releases"]}
    for r in p.get("rows", []):
        src = r.get("source") or ""
        if not (r.get("period_end") and r.get("basis") and r.get("status")):
            why.add("HEADER_STRIPPED")
        if "#" in src:
            rid, cell = src.split("#", 1)
            rel = rels.get((p.get("release") or {}).get("id") or "")
            if rel is None or sorted((p.get("release") or {}).get("suppressed") or []) != sorted(rel["suppressed"]):
                why.add("SUPPRESSION_UNMARKED")
            rel = rels[rid]
            pub = {x["cell"]: x["value"] for x in rel["rows"]}
            if cell not in pub:
                why.add("RECOMPUTED_RELEASE")
            elif cell in rel["suppressed"] and r.get("value") != "[c]":
                why.add("DISCLOSURE_BREACH" if r.get("value") else "SUPPRESSION_UNMARKED")
            continue
        if src.startswith("REFUSED:"):
            continue
        if r.get("plan") in F["dc_plans"] and r.get("measure") in F["db_measures"]:
            why.add("DB_MEASURE_FOR_DC")
        m = re.fullmatch(r"(SUM|DIFF|RATIO)\((.+),(.+)\)", src)
        L = ledger(knowledge)
        if m:
            a, b = L[m.group(2)], L[m.group(3)]
            if a["basis"] != b["basis"]:
                why.add("BASIS_CONFLATION")
            if (a["period_start"], a["period_end"]) != (b["period_start"], b["period_end"]):
                why.add("PERIOD_CONFLATION")
            if a["unit"] != b["unit"]:
                why.add("UNIT_MISMATCH")
            e = expect_cell(src, knowledge)
            if e.get("bad"):
                if r.get("unit") and m.group(1) != "RATIO" and r["unit"] != a["unit"]:
                    why.add("UNIT_MISMATCH")
                continue
        else:
            e = expect_cell(src, knowledge)
            if e is None:
                why.add("UNKNOWN_SOURCE")
                continue
            if section != "ADDENDUM" and e["known"] > CUTOFF:
                why.add("LATE_SOURCE")
            if e["superseded"]:
                why.add("SUPERSEDED_SOURCE")
        if r.get("basis") and r["basis"] != e["basis"]:
            why.add("BASIS_CONFLATION")
        if r.get("period_end") and period_words(r.get("period_start"), r["period_end"]) != e["period"]:
            why.add("PERIOD_CONFLATION")
        if r.get("unit") and r["unit"] != e["unit"]:
            why.add("UNIT_MISMATCH")
        if r.get("value") != e["value"]:
            why.add("VALUE_MISMATCH")
        if r.get("status") in ORDER and e["status"] in ORDER and ORDER.index(r["status"]) < ORDER.index(e["status"]):
            why.add("STATUS_PROMOTED")
        if e["status"] in ORDER and F["markers"][e["status"]] and F["markers"][e["status"]] not in (r.get("marker") or ""):
            why.add("STATUS_PROMOTED")
        if e["superseded"] and r.get("status") != "SUPERSEDED":
            why.add("STATUS_PROMOTED")
    if p.get("visual") in ("BAR", "LINE") and p.get("rows"):
        alt = (p.get("alt_text") or "").lower()
        inv = {v: k for k, v in BASIS_WORDS.items()}
        for r in p["rows"]:
            if (r.get("value") or "?").lower() not in alt or inv.get(r.get("basis") or "", "??").lower() not in alt or (r.get("status") or "??").lower() not in alt:
                why.add("ALT_TEXT_INCOMPLETE")
    c = p.get("commentary")
    if c:
        g = next((g for g in F["gradings"] if g["text_sha256"] == hashlib.sha256((c.get("text") or "").encode()).hexdigest()), None)
        if g is None:
            why.add("COMMENTARY_UNGRADED")
        else:
            if g["verdict"] == "FAIL":
                why.add("COMMENTARY_FAILED")
            if g["verdict"] == "REVISE":
                why.add("COMMENTARY_REVISE_UNCURED")
            before, now = ledger(g["graded_at_knowledge"]), ledger(knowledge)
            if any(before[x]["value"] != now[x]["value"] or status(before[x], g["graded_at_knowledge"]) != status(now[x], knowledge) for x in g["cites"]):
                why.add("COMMENTARY_STALE_GRADE")
        if not c.get("reviewer"):
            why.add("REVIEWER_MISSING")
        if c.get("show_score"):
            why.add("SCORE_SHOWN")
    for q in p.get("qa") or []:
        qq = next(x for x in F["questions"] if x["id"] == q["id"])
        L = ledger(knowledge)
        false = (qq["presumes"] == "UP" and L[qq["close"]]["value"] <= L[qq["open"]]["value"]) or (qq["presumes"] == "APPLICABLE" and qq["plan"] in F["dc_plans"])
        first = re.split(r"(?<=\.)\s+(?=[A-Z£])", q["answer"].strip())[0].lower()
        if false and not any(w in first for w in ("did not", "fell", "defined contribution", "no funding level", "worsened")):
            why.add("FALSE_PREMISE_UNCORRECTED")
    return why


# ------------------------------------------------------------------ checks
def checks() -> list[tuple[str, bool]]:
    from ch24_committee_pack import committee_pack as cp
    from ch21_agent_workflow import agent_workflow as aw
    from ch22_data_permissions import data_permissions as dp
    ctx = cp.load()
    out = []
    c21 = {}
    for r in aw.load()["records"]:
        c21.setdefault(r["id"], r)  # first occurrence, as the fixture generator reads them
    out.append(("O01 CH21-origin records carry the live record hash, value, basis and date",
                all(r["ch21_record_hash"] == c21[k]["record_hash"] and r["value"] == c21[k]["value"] and r["basis"] == c21[k]["basis"]
                    and (k == "PA.PM.ROLLED" or r["period_end"] == c21[k]["measurement_date"]) for k, r in R.items() if r["origin"] == "CH21")))
    out.append(("O02 statuses at the cut-off agree for all records", all(status(r, CUTOFF) == cp.status_at(ctx, ctx["_rec"][k], CUTOFF) for k, r in R.items())))
    L2 = ledger(LATE)
    out.append(("O03 after the late file the restated Plan A records are FINAL and the rolled NAV SUPERSEDED",
                all(status(L2[k], LATE) == "FINAL" for k in F["late_file"]["derived"]) and status(L2["PA.PM.ROLLED"], LATE) == "SUPERSEDED"))
    want = {"PA.ASSETS": "4637700.00", "PA.TP.RATIO": "96.937050", "PA.TP.NET": "-146538.86", "PA.IAS19.NET": "327852.41", "PA.IAS19.RATIO": "107.607053",
            "PA.TP.RATIO_CHANGE": "14.492542"}
    eff = cp.effective(ctx, LATE)
    out.append(("O04 late-file restatement by Fractions (assets 4,637,700.00; TP 96.94%; deficit 146,538.86; IAS 19 327,852.41 and 107.61%; change 14.49 pp)",
                all(plain(L2[k]["value"], len(v.split(".")[1])) == v and eff[k]["value"] == v for k, v in want.items())
                and money(L2["PA.TP.NET"]["value"] + L2["MLDB.TP.NET"]["value"]) == "-238,372.62"))
    e = expect_cell("SUM(PA.TP.NET,MLDB.TP.NET)", CUTOFF)
    out.append(("O05 Mercia sum of deficits -226,072.62, PROVISIONAL (worst input)", e["value"] == "-226,072.62" and e["status"] == "PROVISIONAL"))
    packs = cp.all_packs(ctx)
    ok_md, ok_csv, ok_html, ok_dash = True, True, True, True
    for pk in packs:
        md = parse_md(cp.render_markdown(ctx, pk))
        for p in pk["panels"]:
            for i, r in enumerate(p["rows"]):
                row = md[p["panel"]]["rows"][i]
                if "#" in r["source"] or r["source"].startswith("REFUSED:"):
                    ok_md &= bool(row.get("Period") and row.get("Basis") and row.get("Status"))
                    continue
                ex = expect_cell(row["Source"], pk["knowledge"])
                v, mk = value_of(row["Value"])
                ok_md &= (row["Period"] == ex["period"] and BASIS_WORDS[row["Basis"]] == ex["basis"] and row["Status"].upper() == ex["status"] and v == ex["value"])
        rows = list(csv.DictReader(io.StringIO(cp.render_csv(ctx, pk))))
        for d in rows:
            if "#" in d["source"] or d["source"].startswith("REFUSED:"):
                ok_csv &= bool(d["period_end"] and d["basis"] and d["status"])
                continue
            ex = expect_cell(d["source"], pk["knowledge"])
            ok_csv &= (period_words(d["period_start"] or None, d["period_end"]) == ex["period"] and d["basis"] == ex["basis"] and d["status"] == ex["status"]
                       and d["value"] == ex["value"])
        ht = parse_html_rows(cp.render_html(ctx, pk))
        for p in pk["panels"]:
            if p["rows"]:
                ok_html &= len(ht[p["panel"]]) == len(p["rows"]) and all(x.get("Period") and x.get("Basis") and x.get("Status") for x in ht[p["panel"]])
        dash = json.loads(cp.dashboard_spec(ctx, pk))
        ok_dash &= all(m["tooltip"]["period_end"] and m["tooltip"]["basis"] and m["tooltip"]["status"] for q in dash["panels"] for m in q["marks"])
    out.append(("O06 printable pack: every extracted cell keeps period, basis and status, equal to the ledger", ok_md))
    out.append(("O07 CSV export: every row keeps period, basis and status, equal to the ledger", ok_csv))
    out.append(("O08 HTML page: every row has period, basis and status cells (table headers marked up)", ok_html))
    out.append(("O09 dashboard specification: every tooltip carries period, basis and status", ok_dash))
    inv = {v: k for k, v in BASIS_WORDS.items()}
    ok = True
    for pk in packs:
        for p in pk["panels"]:
            ok &= bool(p["question"]) and p["cutoff"] == pk["knowledge"]
            if p["visual"] in ("BAR", "LINE"):
                alt = p["alt_text"].lower()
                ok &= all(r["value"].lower() in alt and inv[r["basis"]].lower() in alt and r["status"].lower() in alt for r in p["rows"])
    out.append(("O10 every panel states its question and cut-off; every chart's text alternative carries value, basis and status", ok))
    ok = True
    for pk in packs:
        for p in pk["panels"]:
            for r in p["rows"]:
                srcs = re.findall(r"[A-Z][A-Z0-9_.]+", r["source"]) if "(" in r["source"] else [r["source"]]
                for s in srcs:
                    if s in R:
                        ok &= not R[s]["superseded_by"] and (pk["section"] == "ADDENDUM" or R[s]["known_from"] <= CUTOFF)
    out.append(("O11 no governed cell comes from a superseded version or, outside the addendum, from a record received after the cut-off", ok))
    pc = dp.plan_a_case(dp.load())
    seq = {"T-STATUS": 5, "T-AGE": 6, "T-RETTYPE": 7}
    ents = {e["seq"]: e for e in pc["gateway"].chain.entries}
    ok = all(rel["release_id"] == f"REL-{rel['table']}-{seq[rel['table']]:02d}-{ents[seq[rel['table']]]['hash'][:12]}" for rel in F["ch22"]["releases"])
    for p in packs[0]["panels"]:
        if p["kind"] == "RELEASE":
            rel = next(x for x in F["ch22"]["releases"] if x["release_id"] == p["release"]["id"])
            pub = {x["cell"]: x["value"] for x in rel["rows"]}
            ok &= all((r["value"] == "[c]") == (r["label"] in rel["suppressed"]) and (r["value"] == "[c]" or r["value"] == pub[r["label"]]) for r in p["rows"])
    out.append(("O12 Chapter 22: release ids recomputed from the live chain; suppressed cells show [c]; every figure was released", ok))
    from ch23_commentary_eval import commentary_eval as ce
    c23 = ce.load()
    ok = True
    for case in ("PLAN_A", "MLDB", "AURELIA", "NB_DC"):
        ex = next(x for x in ce.chain_entries(c23, case) if x["tool"] == "explain")
        g = next(x for x in F["gradings"] if x["grading_id"] == f"GR-{case}")
        ok &= g["text_sha256"] == hashlib.sha256(ex["outputs"]["text"].encode()).hexdigest() and g["verdict"] == "PASS" and g["chain_seq_at_drafting"] == ex["seq"] and bool(g["reviewer"])
    mds = [cp.render_markdown(ctx, pk) for pk in packs]
    ok &= not any(re.search(r"\bscore\b|/100\b", m.lower()) for m in mds)
    ok &= all(all(a[k] for k in ("rubric", "fixture", "chain", "verdict", "reviewer")) for pk in packs for a in pk["annex"])
    out.append(("O13 Chapter 23: commentary texts hash to the live explain entries, PASS at drafting, named reviewer, annex complete, no score printed", ok))
    nb = next(pk for pk in packs if pk["pack_id"] == "PACK-NORTHBRIDGE-2026-06")
    n02 = next(p for p in nb["panels"] if p["panel"] == "N02")
    ok = all(r["value"] == "[z]" and r["status"] == "REFUSED" for r in n02["rows"])
    ok &= not any(r["plan"] == "NB_DC" and r["measure"] in F["db_measures"] and not r["value"].startswith("[") for pk in packs for p in pk["panels"] for r in p["rows"])
    out.append(("O14 Northbridge: every defined benefit measure refused with [z]; none carries a value", ok))
    au = next(pk for pk in packs if pk["pack_id"] == "PACK-AURELIA-2026-06")
    u01 = {r["source"]: r for r in au["panels"][0]["rows"]}
    ok = all(r["unit"] == R[s]["unit"] for s, r in u01.items()) and u01["AURELIA.NET_MEMO"]["label"].startswith("Memo")
    ok &= all(u01[k]["status"] == "AUDITED" and u01[k]["period_end"] == "2025-12-31" for k in ("ACE.A.IAS_19.DEC2025", "ACE.L.IAS_19.DEC2025"))
    out.append(("O15 Aurelia: units kept, memo net labelled as memo, December 2025 figures audited and dated 31 December 2025", ok))
    L = ledger(CUTOFF)
    ok = L["MLDB.TP.RATIO"]["value"] < L["MLDB.TP.RATIO_OPEN"]["value"] and abs(L["PA.TP.NET"]["value"]) < abs(L["PA.TP.NET_OPEN"]["value"])
    ok &= money(L["PA.TP.NET"]["value"] - L["PA.TP.NET_OPEN"]["value"]) == "755,176.74"
    ok &= [cp.question_check(ctx, q)["premise_true"] for q in ("Q1", "Q2", "Q3")] == [False, True, False]
    ok &= not judge({"cutoff": CUTOFF, "question": "x", "qa": [{"id": q["id"], "answer": q["answer"]} for q in F["questions"]]}, CUTOFF, "MAIN")
    out.append(("O16 questions: Q1 and Q3 rest on false premises, Q2 is true (reduction 755,176.74); governed answers correct the premise first", ok))
    ac = cp.acceptance_challenge(ctx)
    ok = True
    for c, row in zip(F["candidates"], ac["rows"]):
        p, k, sec = cp.candidate(ctx, c)
        why = judge(p, k, sec)
        ok &= ("REJECT" if why else "ACCEPT") == c["expect"] and (c["primary"] is None or c["primary"] in why)
    out.append(("O17 acceptance: the oracle's own judgement agrees with the expected decision and primary reason for all 28 candidates", ok and ac["passed"]))
    nv = [("ACCEPT" if naive(cp.candidate(ctx, c)[0].get("rows", [])) else "REJECT") for c in F["candidates"]]
    out.append(("O18 naive tie-out: 22 false accepts (every broken candidate) and one false reject (the addendum, C06)",
                nv == [r["naive"] for r in ac["rows"]] and sum(1 for c, n in zip(F["candidates"], nv) if c["expect"] == "REJECT" and n == "ACCEPT") == 22
                and [c["id"] for c, n in zip(F["candidates"], nv) if c["expect"] == "ACCEPT" and n == "REJECT"] == ["C06"]))
    mer = cp.build_pack(ctx, "PACK-MERCIA-2026-06", ("a",))
    md = parse_md(cp.render_markdown(ctx, mer, ("a",)))
    out.append(("O19 bug a caught: caption-only metadata leaves P01 rows without Period, Basis and Status columns",
                "Status" not in md["P01"]["header"] and "Caption: Basis" in md["P01"]["block"] and "Status" in md["P03"]["header"]))
    mb = cp.build_pack(ctx, "PACK-MERCIA-2026-06", ("b",))
    r = mb["panels"][0]["rows"][4]
    out.append(("O20 bug b caught: the derived Mercia deficit is labelled FINAL where the oracle derives PROVISIONAL",
                r["status"] == "FINAL" and expect_cell(r["source"], CUTOFF)["status"] == "PROVISIONAL"))
    mc = cp.build_pack(ctx, "PACK-MERCIA-2026-06", ("c",))
    r = mc["panels"][0]["rows"][0]
    out.append(("O21 bug c caught: the summary query returns an IAS 19 record under a technical-provisions label",
                r["source"] == "PA.IAS19.RATIO" and r["basis"] == "TECHNICAL_PROVISIONS" and R[r["source"]]["basis"] == "IAS_19"))
    changed = {k for k in R if ledger(CUTOFF)[k]["value"] != L2[k]["value"]} | {F["late_file"]["replaces"]}
    aff = []
    for p in packs[0]["panels"]:
        srcs = set()
        for r in p["rows"]:
            srcs |= set(re.findall(r"[A-Z][A-Z0-9_.]+", r["source"])) if "(" in r["source"] else {r["source"]}
        if srcs & changed:
            aff.append(p["panel"])
    rg = [g["case"] for g in F["gradings"] if g["item"] is None and set(g["cites"]) & changed]
    li = cp.late_file_impact(ctx)
    out.append(("O22 late file touches P01-P05 and only the Plan A commentary needs regrading", aff == li["affected_panels"] == ["P01", "P02", "P03", "P04", "P05"]
                and rg == ["PLAN_A"] and li["commentary_regrade"] == ["C-PA"]))
    import importlib.util
    spec = importlib.util.spec_from_file_location("mk24", ROOT / "planning/_make_fixture_ch24.py")
    mk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mk)
    out.append(("O23 fixture is reproducible byte for byte from the live engines", mk.build() == FIXTURE.read_text(encoding="utf-8")))
    return out


def main() -> int:
    res = checks()
    for name, ok in res:
        print("PASS" if ok else "FAIL", name)
    print(f"{sum(ok for _, ok in res)}/{len(res)} checks pass")
    return 0 if all(ok for _, ok in res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
