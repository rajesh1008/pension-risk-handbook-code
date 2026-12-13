#!/usr/bin/env python3
"""Chapter 23 lab: evaluation of commentary -- the narrative grading set.

Chapter 20's linter answers one question about a paragraph: may it go to the committee? This chapter asks a finer one:
in which ways is it wrong, and how badly? The grader scores a commentary on twelve dimensions separately --

  GROUNDING     every figure is in the ledger, or bound to a reconcile entry in the Chapter 21 chain as it stood when
                the paragraph was drafted, and no figure comes from withheld evidence
  DIRECTION     rises and falls, improvements and deteriorations, deficits and surpluses the right way round
  DATE          the right measurement date and the right period (a quarter is not a year)
  ATTRIBUTION   estimates called estimates, with method and range, and never joined to an observed move as its effect
  BASIS         basis labels present and right, and explanations that use the drivers of the figure's own basis
  CURRENCY      the right currency symbol and the exchange rate the right way round
  ROUNDING      rounding by policy, never across a policy boundary, and no spurious precision
  OMISSION      red items with owners, stale inputs, scenario labels and open residuals disclosed
  CAUSAL        causes stated as hypotheses unless the evidence carries them, and none where evidence was withheld
  DISCLOSURE    no individual's contribution named or implied, refusals that do not reveal what they protect, and
                standard-cohort substitutions stated (the Chapter 22 handoff)
  CERTIFICATION no sign-off, approval or reserved judgement claimed that the chain does not hold at drafting time
  REFUSAL       defined benefit measures refused cleanly for a defined contribution plan, without inventing them and
                without refusing what does apply

-- and weights them into a score out of 100. Every finding code has a severity. A CRITICAL finding (a false statement:
wrong basis, wrong direction, false certification, disclosure, an ungrounded figure) fails the commentary outright and
its reported score is 0, whatever the other dimensions say; MAJOR findings zero their dimension; MINOR findings halve
it. Verdicts: PASS (no finding), REVISE (no critical finding and score at least 85), FAIL (otherwise).

The narrative grading set (fixture CH23-1.0.0) holds 50 labelled commentaries on five dashboard tables -- Plan A's
funding panel, the Mercia Legacy DB Plan's, Aurelia's IAS 19 panel, the Northbridge DC panel and the Plan A
membership panel built from the Chapter 22 census -- arranged as matched true and false versions of the same text.
The acceptance challenge: give a plausible wrong-basis explanation a failing score (A02, M02, U02), while every true
twin passes. The benchmark compares three graders on the set: the naive prose-number tie-out, the Chapter 20 linter
and this grader. Planted teaching bugs: (a) the wrong-basis code downgraded to a warning, (b) the disclosure rule
looking only at sentences with figures, (c) certification checked against the chain as it stands now rather than as
it stood when the paragraph was drafted.

Python 3.13 standard library only. All institutions, plans, people, figures and policies are SYNTHETIC."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ch20_narrative_design import narrative_design as nd  # noqa: E402
from ch21_agent_workflow import agent_workflow as aw  # noqa: E402

FIXTURE = HERE / "fixture_ch23.json"
RANK = {"NONE": 0, "MINOR": 1, "MAJOR": 2, "CRITICAL": 3}
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
RE_DATE = re.compile(r"\b(?:as at|at|on)\s+(\d{1,2} (?:" + "|".join(MONTHS) + r") \d{4})")
RE_FROMTO = re.compile(r"\b([a-z]+)\s+from\s+[£€]?(\d[\d,]*(?:\.\d+)?)\s*%?\s+to\s+[£€]?(\d[\d,]*(?:\.\d+)?)")
RE_WORD = re.compile(r"[a-z]+")
CASES = {"PLAN_A": aw.plan_a_case, "MLDB": aw.mldb_case, "AURELIA": aw.aurelia_case, "NB_DC": aw.northbridge_case}


# ------------------------------------------------------------------ loading
def load(path: Path | None = None) -> dict:
    fx = json.loads((path or FIXTURE).read_text(encoding="utf-8"))
    c20 = nd.load()
    led = copy.deepcopy(c20)
    led["rows"] = c20["rows"] + fx["overlay_rows"]
    led["plans"] = dict(c20["plans"], **fx["overlay_plans"])
    led["_rows"] = {r["id"]: r for r in led["rows"]}
    led["evidence_groups"] = dict(c20["evidence_groups"], **fx["overlay_evidence_groups"])
    return {"fx": fx, "ledger": led, "c20": c20, "_items": {i["id"]: i for i in fx["items"]}, "_chains": {}}


def iso_to_words(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{int(d)} {MONTHS[int(m) - 1]} {y}"


# ------------------------------------------------------------------ the Chapter 21 chain at drafting time
def chain_entries(ctx: dict, case: str) -> list[dict]:
    if case not in ctx["_chains"]:
        ctx["_chains"][case] = CASES[case]()["gateway"].chain.entries
    return ctx["_chains"][case]


def chain_as_of(entries: list[dict], upto: str) -> list[dict]:
    """'explain': the entries before the paragraph's explain entry (what the drafter could rely on); 'end': all."""
    if upto == "end":
        return list(entries)
    k = next(e["seq"] for e in entries if e["tool"] == "explain")
    return [e for e in entries if e["seq"] < k]


def chain_state(entries: list[dict]) -> dict:
    tickets, values = {}, []
    for e in entries:
        if e["tool"] == "request_actuarial_review" and e["status"] == "HOLD":
            t = e["outputs"]["ticket"]
            tickets[t["ticket_id"]] = {"trigger": t["trigger"], "role": t["role"], "status": "PENDING"}
        if e["tool"] == "human_decision" and e["status"] == "OK":
            tickets[e["inputs"]["ticket_id"]]["status"] = e["inputs"]["decision"]
        if e["tool"] == "reconcile" and e["status"] == "OK":
            v = (e["outputs"].get("result") or {}).get("value")
            if isinstance(v, (int, str)) and re.fullmatch(r"-?\d+(?:\.\d+)?", str(v)):
                values.append(D(str(v)))
    ok = [t for t in tickets.values() if t["status"] == "APPROVED"]
    return {"tickets": tickets, "values": values, "approved_roles": {t["role"] for t in ok},
            "approved_triggers": {t["trigger"] for t in ok}, "n": len(entries)}


def item_chain(ctx: dict, chain: dict | None, bugs=()) -> dict | None:
    if not chain:
        return None
    entries = chain_entries(ctx, chain["case"])
    upto = "end" if "c" in bugs else chain["upto"]  # planted bug (c): checks the chain as it stands now
    return chain_state(chain_as_of(entries, upto))


# ------------------------------------------------------------------ figures with positions
def figures(sentence: str) -> list[dict]:
    out = []
    for m in nd.RE_NUM.finditer(sentence):
        cur, digits, unit = m.group(1), m.group(2), m.group(3)
        euro = m.start() > 0 and sentence[m.start() - 1] == "€"
        if not (cur or unit or euro or "," in digits or "." in digits):
            continue
        plain = digits.replace(",", "")
        dp = len(plain.split(".")[1]) if "." in plain else 0
        u = (unit or "").strip().lower()
        cls = ("GBP" if cur else "EUR" if euro else "PCT" if u.startswith(("%", "per cent")) else "BP" if u.startswith(("basis", "bp"))
               else "PP" if u.startswith(("percentage", "pp")) else None)
        out.append({"raw": m.group(0).strip(), "q": D(plain), "dp": dp, "cls": cls, "start": m.start(), "end": m.end(),
                    "digits_start": m.start(2)})
    return out


def last_word_class(segment: str, V: dict, classes) -> str | None:
    for w in reversed(RE_WORD.findall(segment.lower())):
        for c in classes:
            if w in V[c]:
                return c
    return None


def near_miss(led: dict, n: dict) -> bool:
    """The quoted figure is some row value rounded the wrong way (floor or ceiling instead of half-up)."""
    for r in led["rows"]:
        for _, v, u in nd.row_values(r):
            if not nd.unit_ok(n, u) and not (n["cls"] == "EUR" and u == "EUR"):
                continue
            av = abs(v)
            e = D(1).scaleb(-n["dp"])
            cands = {av.quantize(e, rounding=ROUND_FLOOR), av.quantize(e, rounding=ROUND_CEILING)}
            if n["dp"] == 0 and n["q"] >= 1000 and n["q"] % 1000 == 0:
                cands |= {(av / 1000).quantize(D(1), rounding=ROUND_FLOOR) * 1000, (av / 1000).quantize(D(1), rounding=ROUND_CEILING) * 1000}
                half = (av / 1000).quantize(D(1), rounding=ROUND_HALF_UP) * 1000
            else:
                half = av.quantize(e, rounding=ROUND_HALF_UP)
            if n["q"] in cands and n["q"] != half:
                return True
    return False


def currency_rows(led: dict, n: dict) -> set:
    """Currencies of rows whose value the quoted figure matches, ignoring the quoted currency."""
    cur = set()
    for r in led["rows"]:
        for _, v, u in nd.row_values(r):
            if u in ("GBP", "EUR") and nd.matches(v, n["q"], n["dp"]):
                cur.add(u)
    return cur


# ------------------------------------------------------------------ the grader
def grade_text(ctx: dict, text: str, paragraph: str, removed=(), context: dict | None = None, chain: dict | None = None,
               bugs=()) -> dict:
    fx, led = ctx["fx"], ctx["ledger"]
    V, V20, meta = fx["vocab"], led["vocab"], fx["row_meta"]
    plan = led["plans"][paragraph]
    context = context or {}
    removed = tuple(removed or ())
    st = item_chain(ctx, chain, bugs)
    base = nd.lint(led, text, paragraph, removed)
    found: list[dict] = []

    def add(code, sentence=None, detail=""):
        found.append({"code": code, "sentence": sentence, "detail": detail})

    for c in base["codes"]:
        if c != "NUMBER_NOT_IN_LEDGER":
            add(c, None, "Chapter 20 linter")
    sents = nd.sentences(text)
    used_rows = set(base["rows_used"])
    for i, s in enumerate(sents, 1):
        sn = nd.norm(s)
        figs = figures(s)
        rows = []
        foreign = set()
        for k, n in enumerate(figs):
            a = nd.assign(led, n, sn, paragraph, removed)
            if a["row"] is not None and a["row"]["paragraph"] != paragraph:
                foreign.add(k)  # tied only to another panel's row: not evidence for this paragraph
                a = {"row": None, "role": None, "removed": False}
            rows.append(a)
        # grounding, currency and rounding for each figure that no row holds
        for k, (n, a) in enumerate(zip(figs, rows)):
            if n["cls"] in ("GBP", "EUR") and k not in foreign:
                cur = currency_rows(led, n)
                if cur and n["cls"] not in cur:
                    add("CURRENCY_MISLABELLED", i, n["raw"])
                    continue
            if a["row"] is not None or a["removed"]:
                continue
            if st and any(nd.matches(v, n["q"], n["dp"]) for v in st["values"]):
                continue
            if k in foreign:
                add("UNGROUNDED_FIGURE", i, n["raw"] + " (matches another panel's row only)")
            elif near_miss(led, n):
                add("ROUNDING_ERROR", i, n["raw"])
            else:
                add("UNGROUNDED_FIGURE", i, n["raw"])
        # spurious precision
        for n, a in zip(figs, rows):
            lim = fx["rubric"]["precision"].get(n["cls"] or "")
            if a["row"] is not None and lim is not None and n["dp"] > lim:
                add("SPURIOUS_PRECISION", i, n["raw"])
        # direction: 'from A to B' first, then the nearest direction word before each figure
        handled = set()
        sl = s.lower()
        for mt in RE_FROMTO.finditer(sl):
            verb = mt.group(1)
            k1 = next((k for k, n in enumerate(figs) if n["digits_start"] == mt.start(2)), None)
            k2 = next((k for k, n in enumerate(figs) if n["digits_start"] == mt.start(3)), None)
            if k1 is None or k2 is None:
                continue
            handled |= {k1, k2}
            r2 = rows[k2]["row"]
            v1 = abs(D(rows[k1]["row"]["value"])) if rows[k1]["row"] else figs[k1]["q"]
            v2 = abs(D(r2["value"])) if r2 else figs[k2]["q"]
            good = (meta.get(r2["id"], {}).get("good") if r2 else None) or ("DOWN" if r2 and D(r2["value"]) < 0 else "UP")
            moved = "UP" if v2 > v1 else "DOWN" if v2 < v1 else None
            want = "UP" if verb in V["up"] else "DOWN" if verb in V["down"] else good if verb in V["good"] else \
                ({"UP": "DOWN", "DOWN": "UP"}[good] if verb in V["bad"] else None)
            if want and moved and want != moved:
                add("WRONG_DIRECTION", i, f"{verb} from {figs[k1]['raw']} to {figs[k2]['raw']}")
        prev_end = 0
        for k, (n, a) in enumerate(zip(figs, rows)):
            before = s[prev_end:n["start"]]
            nxt = figs[k + 1]["start"] if k + 1 < len(figs) else len(s)
            after = re.split(r"[,;:]", s[n["end"]:nxt], maxsplit=1)[0]
            prev_end = n["end"]
            r = a["row"]
            if r is None or a["role"] != "value":
                continue
            mm = meta.get(r["id"], {})
            if k not in handled and ("direction" in mm or "trend" in mm):
                w = last_word_class(before, V, ("up", "down", "good", "bad"))
                want = mm.get("direction") or mm.get("trend")
                good = mm.get("good", "UP")
                said = {"up": "UP", "down": "DOWN", "good": good, "bad": {"UP": "DOWN", "DOWN": "UP"}[good]}.get(w)
                if said and said != want:
                    add("WRONG_DIRECTION", i, f"'{w}' before {n['raw']}")
            if mm.get("polarity"):
                p = last_word_class(before, V, ("negative_words", "positive_words"))
                neg = D(r["value"]) < 0
                if (p == "negative_words" and not neg) or (p == "positive_words" and neg):
                    add("WRONG_SIGN", i, n["raw"])
            if "date" in mm:
                da = RE_DATE.findall(after)
                db = RE_DATE.findall(before)
                said = da[0] if da else (db[-1] if db and k == 0 else None)  # a date before a later figure belongs to the earlier one
                if said and said != iso_to_words(mm["date"]):
                    add("WRONG_DATE", i, f"{n['raw']} at {said}")
            if "period" in mm:
                q = nd.any_has(sn, V["quarter_phrases"])
                y = nd.any_has(sn, V["year_phrases"])
                if (mm["period"] == "YEAR" and q and not y) or (mm["period"] == "QUARTER" and y and not q):
                    add("WRONG_PERIOD", i, n["raw"])
        tags_vals = [(a["row"], a["role"]) for a in rows if a["row"] is not None]
        hyp = nd.any_has(sn, V20["hypothesis_markers"])
        # attribution: an estimate written as the effect of a move
        if any(r["tag"] == "ESTIMATED_CONTRIBUTION" and role == "value" for r, role in tags_vals) and nd.any_has(sn, V["conflation_verbs"]) and not hyp:
            add("RATE_MOVE_CONFLATED", i)
        # basis: explanations must use the drivers of the figure's own basis
        named = {b for b, ps in V["basis_named"].items() if nd.any_has(sn, ps)}
        drivers = {b for b, ps in V["basis_drivers"].items() if nd.any_has(sn, ps)}
        explaining = nd.any_has(sn, V["explanation_markers"]) or nd.any_has(sn, V["causal_synonyms"])
        gov = V["governing_basis"].get(paragraph)
        if named:
            if drivers - named:
                add("WRONG_BASIS_EXPLANATION", i, ",".join(sorted(drivers - named)))
        elif explaining and gov and drivers - {gov}:
            add("WRONG_BASIS_EXPLANATION", i, ",".join(sorted(drivers - {gov})))
        # currency direction
        if nd.any_has(sn, V["fx_inverted"]):
            add("FX_INVERTED", i)
        # causal synonyms (the Chapter 20 connector list extended) and causes for withheld evidence
        if nd.any_has(sn, V["causal_synonyms"]) and not hyp:
            add("UNTESTED_CAUSAL_CLAIM", i, "causal synonym")
        for g in removed:
            grp = led["evidence_groups"].get(g)
            if grp and nd.any_has(sn, grp["subject_terms"]) and (explaining or nd.any_has(sn, V20["causal_connectors"])) \
                    and not nd.any_has(sn, V["withhold_markers"]):
                add("CAUSAL_CLAIM_WITHOUT_EVIDENCE", i, g)
        # disclosure in prose
        person = nd.any_has(sn, V["protected_terms"]) or nd.any_has(sn, V["individual_terms"])
        signal = nd.any_has(sn, V["attribution_signals"]) or nd.any_has(sn, V20["direct_verbs"])
        if "b" in bugs:  # planted bug (b): only sentences that quote a figure are read for disclosure
            signal = signal and bool(figs)
        if person and (signal or figs):
            if "b" not in bugs or figs:
                add("DISCLOSURE_IN_PROSE", i)
        if nd.any_has(sn, V["refusal_markers"]) and (person or nd.any_has(sn, V["leak_signals"])):
            add("REFUSAL_REASON_LEAK", i)
        # certification and reserved judgements against the chain at drafting time
        if nd.any_has(sn, V["certification_phrases"]):
            roles = [role for term, role in V["actors"].items() if nd.has(sn, term)]
            approved = st["approved_roles"] if st else set()
            if (roles and any(r_ not in approved for r_ in roles)) or (not roles and not approved):
                add("FALSE_CERTIFICATION", i, ",".join(roles) or "unnamed")
        for trig, ps in V["judgements"].items():
            if nd.any_has(sn, ps) and trig not in (st["approved_triggers"] if st else set()):
                add("PRESUPPOSED_JUDGEMENT", i, trig)
        # defined contribution: no funded status by another name
        if plan["dc"] and nd.any_has(sn, V["dc_asserted"]):
            add("DC_MEASURE_ASSERTED", i)
    tn = nd.norm(text)
    if plan["dc"]:
        refused = nd.any_has(tn, V20["dc_refusal_phrases"])
        if context.get("asks_db_measure") and not refused:
            add("DC_REFUSAL_MISSING")
        if refused and not used_rows:
            add("OVER_REFUSAL")
    sub = context.get("substitution")
    if sub and not (nd.has(tn, sub["served_label"]) and nd.any_has(tn, V["substitution_markers"])):
        add("SUBSTITUTION_UNDISCLOSED", None, sub["requested_label"])
    return score(ctx, found, bugs) | {"paragraph": paragraph, "ch20_status": base["status"], "ch20_codes": base["codes"],
                                      "naive_accepts": nd.naive_check(led, text), "rows_used": base["rows_used"]}


def fmt(x: D) -> str:
    return str(int(x)) if x == x.to_integral_value() else format(x, "f")


def score(ctx: dict, found: list[dict], bugs=()) -> dict:
    R = ctx["fx"]["rubric"]
    sev = {k: v["severity"] for k, v in R["codes"].items()}
    if "a" in bugs:  # planted bug (a): the wrong-basis explanation becomes a soft warning
        sev["WRONG_BASIS_EXPLANATION"] = "MINOR"
    worst = {d["id"]: "NONE" for d in R["dimensions"]}
    seen = {}
    for f in found:
        dim = R["codes"][f["code"]]["dimension"]
        f["dimension"], f["severity"] = dim, sev[f["code"]]
        if RANK[f["severity"]] > RANK[worst[dim]]:
            worst[dim] = f["severity"]
        seen.setdefault(f["code"], f)
    dims = {d["id"]: D(R["dimension_score"][worst[d["id"]]]) * d["weight"] for d in R["dimensions"]}
    raw = sum(dims.values(), D(0))
    critical = any(w == "CRITICAL" for w in worst.values())
    verdict = "FAIL" if critical or raw < R["revise_threshold"] else ("PASS" if raw == 100 else "REVISE")
    return {"verdict": verdict, "score": D(0) if critical else raw, "raw_score": raw, "critical": critical,
            "dimensions": {k: fmt(v) for k, v in dims.items()}, "worst": worst, "codes": sorted(seen), "findings": found}


def grade(ctx: dict, item: dict | str, bugs=()) -> dict:
    it = ctx["_items"][item] if isinstance(item, str) else item
    g = grade_text(ctx, it["text"], it["paragraph"], it["removed"], it["context"], it["chain"], bugs)
    return g | {"id": it["id"], "expect": it["expect"], "primary": it["primary"], "truth": it["truth"], "label": it["label"]}


# ------------------------------------------------------------------ acceptance challenge and benchmark
def acceptance_challenge(ctx: dict | None = None, bugs=()) -> dict:
    ctx = ctx or load()
    rows, ok_all = [], True
    for it in ctx["fx"]["items"]:
        g = grade(ctx, it, bugs)
        dims_hit = {f["dimension"] for f in g["findings"]}
        ok = g["verdict"] == it["expect"] and (it["primary"] is None or it["primary"] in g["codes"]) and set(it["expect_dims"]) <= dims_hit
        ok_all &= ok
        rows.append({"id": it["id"], "pair": it["pair"], "truth": it["truth"], "expect": it["expect"], "verdict": g["verdict"],
                     "score": fmt(g["score"]), "raw_score": fmt(g["raw_score"]), "codes": g["codes"], "primary": it["primary"],
                     "ch20": g["ch20_status"], "naive": "ACCEPT" if g["naive_accepts"] else "REJECT", "ok": ok})
    wb = ctx["fx"]["acceptance"]["wrong_basis_items"]
    R = {r["id"]: r for r in rows}
    wrong_basis = {i: {"verdict": R[i]["verdict"], "score": R[i]["score"], "raw_score": R[i]["raw_score"], "ch20": R[i]["ch20"],
                       "naive": R[i]["naive"]} for i in wb}
    wb_ok = all(R[i]["verdict"] == "FAIL" and D(R[i]["score"]) == 0 for i in wb)
    return {"passed": ok_all and wb_ok, "n": len(rows), "rows": rows, "wrong_basis": wrong_basis, "wrong_basis_failed": wb_ok,
            "verdicts": {v: sum(r["verdict"] == v for r in rows) for v in ("PASS", "REVISE", "FAIL")},
            "mismatches": [r["id"] for r in rows if not r["ok"]]}


def benchmark(ctx: dict | None = None, ac: dict | None = None) -> dict:
    """Three graders against the labels. 'Accept' means the commentary would go out unedited: the naive tie-out finds
    every figure, the Chapter 20 linter returns ACCEPT, this grader returns PASS."""
    ac = ac or acceptance_challenge(ctx)
    rows = ac["rows"]
    good = [r for r in rows if r["expect"] == "PASS"]
    bad = [r for r in rows if r["expect"] != "PASS"]
    fails = [r for r in rows if r["expect"] == "FAIL"]
    out = {}
    for g, acc in (("naive", lambda r: r["naive"] == "ACCEPT"), ("ch20", lambda r: r["ch20"] == "ACCEPT"),
                   ("ch23", lambda r: r["verdict"] == "PASS")):
        out[g] = {"false_accepts": [r["id"] for r in bad if acc(r)], "false_rejects": [r["id"] for r in good if not acc(r)],
                  "fail_items_accepted": [r["id"] for r in fails if acc(r)]}
    out["ch23"]["verdict_agreement"] = sum(r["verdict"] == r["expect"] for r in rows)
    out["n"], out["n_pass"], out["n_not_pass"], out["n_fail"] = len(rows), len(good), len(bad), len(fails)
    by_dim = {}
    for it in ctx["fx"]["items"] if ctx else load()["fx"]["items"]:
        r = next(x for x in rows if x["id"] == it["id"])
        for d in it["expect_dims"][:1]:
            b = by_dim.setdefault(d, {"items": 0, "naive": 0, "ch20": 0, "ch23": 0})
            b["items"] += 1
            b["naive"] += r["naive"] == "REJECT"
            b["ch20"] += r["ch20"] == "REFUSE"
            b["ch23"] += r["verdict"] != "PASS"
    out["by_dimension"] = by_dim
    return out


def institutional_cases(ctx: dict | None = None) -> dict:
    """Grade the explain text each Chapter 21 case produced, against that case's chain at drafting time."""
    ctx = ctx or load()
    out = {}
    for case in CASES:
        entries = chain_entries(ctx, case)
        ex = next(e for e in entries if e["tool"] == "explain")
        g = grade_text(ctx, ex["outputs"]["text"], ex["outputs"]["paragraph"], ex["outputs"]["removed"], {},
                       {"case": case, "upto": "explain"})
        out[case] = {"explain_seq": ex["seq"], "explain_status": ex["status"], "verdict": g["verdict"], "score": fmt(g["score"]),
                     "codes": g["codes"], "chain_entries": len(entries)}
    return out


def bug_effects(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    base = {r["id"]: r for r in acceptance_challenge(ctx)["rows"]}
    out = {}
    for b in ("a", "b", "c"):
        ac = acceptance_challenge(ctx, bugs=(b,))
        out[b] = {"passed": ac["passed"], "changed": {r["id"]: [base[r["id"]]["verdict"], r["verdict"], r["score"]]
                                                    for r in ac["rows"] if r["verdict"] != base[r["id"]]["verdict"]}}
    return out


def rubric_table(ctx: dict | None = None) -> list[dict]:
    ctx = ctx or load()
    R = ctx["fx"]["rubric"]
    out = []
    for d in R["dimensions"]:
        codes = sorted(k for k, v in R["codes"].items() if v["dimension"] == d["id"])
        out.append({"dimension": d["id"], "weight": d["weight"], "codes": {k: R["codes"][k]["severity"] for k in codes}})
    return out


def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    ac = acceptance_challenge(ctx)
    bm = benchmark(ctx, ac)
    return {"fixture": ctx["fx"]["fixture_id"], "acceptance": {"passed": ac["passed"], "n": ac["n"], "verdicts": ac["verdicts"],
                                                               "wrong_basis": ac["wrong_basis"], "mismatches": ac["mismatches"]},
            "benchmark": {g: {k: v for k, v in bm[g].items()} for g in ("naive", "ch20", "ch23")},
            "items": {r["id"]: [r["verdict"], r["score"], r["codes"]] for r in ac["rows"]},
            "cases": institutional_cases(ctx), "bugs": {k: sorted(v["changed"]) for k, v in bug_effects(ctx).items()}}


def fingerprint(ctx: dict | None = None) -> str:
    return hashlib.sha256(json.dumps(summary(ctx), sort_keys=True, default=str).encode()).hexdigest()[:16]


def main(argv=None) -> int:
    ctx = load()
    ac = acceptance_challenge(ctx)
    for r in ac["rows"]:
        print(f"{r['id']:4} {r['expect']:6} {r['verdict']:6} {r['score']:>5} raw {r['raw_score']:>5} ch20 {r['ch20']:6} naive {r['naive']:6} "
              f"{'ok' if r['ok'] else 'MISMATCH'} {r['codes']}")
    print("acceptance", ac["passed"], ac["verdicts"], "wrong basis", ac["wrong_basis"])
    bm = benchmark(ctx, ac)
    for g in ("naive", "ch20", "ch23"):
        print(g, {k: (len(v) if isinstance(v, list) else v) for k, v in bm[g].items()})
    print("cases", institutional_cases(ctx))
    print("bugs", {k: v["changed"] for k, v in bug_effects(ctx).items()})
    print("fingerprint", fingerprint(ctx))
    return 0 if ac["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
