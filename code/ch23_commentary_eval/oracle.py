#!/usr/bin/env python3
"""Chapter 23 independent oracle (second marker).

Re-marks the narrative grading set from the fixture without reusing the Chapter 23 grader's code. It reads the
fixture and the Chapter 20 fixture as data, obtains the Chapter 20 base codes from the Chapter 20 *oracle* (which was
itself written independently of the Chapter 20 linter), and implements every Chapter 23 rule again with its own
character scanner, token matching and exact Fractions: grounding against the ledger and against the Chapter 21 chain as
it stood at drafting time, currency, wrong-way rounding, precision, direction (from-to pairs and nearest direction
word), sign, date and period, conflation, wrong-basis explanation, causal synonyms and withheld evidence, disclosure in
prose, refusal leaks, cohort substitution, certification and reserved judgements, and defined contribution refusal.
It scores with Fractions, compares its verdicts with the labels and with the grader's, re-derives the figures the
chapter quotes, verifies each Chapter 21 chain with the Chapter 21 oracle's hand-written verifier and confirms that
each planted bug changes a verdict the labels fix. It imports the Chapter 21 lab only to obtain the chains it checks,
and the Chapter 23 grader only to compare results. Python 3 standard library only.
"""
from __future__ import annotations

import copy
import json
import sys
from fractions import Fraction as Fr
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ch20_narrative_design import oracle as o20  # noqa: E402

FX = json.loads((HERE / "fixture_ch23.json").read_text(encoding="utf-8"))
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
SEV = {"NONE": 0, "MINOR": 1, "MAJOR": 2, "CRITICAL": 3}


def ledger() -> dict:
    f = copy.deepcopy(o20.load())
    f["rows"] = f["rows"] + FX["overlay_rows"]
    f["plans"].update(FX["overlay_plans"])
    f["evidence_groups"].update(FX["overlay_evidence_groups"])
    return f


L = ledger()
W = FX["vocab"]


def has(tok, phrases) -> bool:
    return o20.contains_any(tok, phrases)


# ---------------------------------------------------------------- scanning
def scan(s: str) -> list[dict]:
    """Numbers with positions; a euro or pound sign directly before the digits sets the currency."""
    out, i, n = [], 0, len(s)
    while i < n:
        if not s[i].isdigit() or (i > 0 and (s[i - 1].isalnum() or s[i - 1] in "_.,")):
            i += 1
            continue
        j = i
        while j < n and s[j].isdigit():
            j += 1
        ip = s[i:j]
        if len(ip) <= 3:
            while j + 3 < n and s[j] == "," and s[j + 1:j + 4].isdigit() and (j + 4 >= n or not s[j + 4].isdigit()):
                ip += s[j + 1:j + 4]
                j += 4
        frac = ""
        if j + 1 < n and s[j] == "." and s[j + 1].isdigit():
            k = j + 1
            while k < n and s[k].isdigit():
                k += 1
            frac, j = s[j + 1:k], k
        grouped = "," in s[i:j]
        cur = {"£": "GBP", "€": "EUR"}.get(s[i - 1]) if i > 0 else None
        rest = s[j:]
        rest1 = rest[1:] if rest[:1] == " " else rest
        unit = None
        for w, cls, word in o20.UNIT_WORDS:
            for cand in (rest, rest1):
                if cand.lower().startswith(w) and (not word or len(cand) == len(w) or not (cand[len(w)].isalnum() or cand[len(w)] == "_")):
                    unit = cls
                    break
            if unit:
                break
        if cur or unit or grouped or frac:
            q = Fr(int(ip + frac), 10 ** len(frac))
            out.append({"q": q, "dp": len(frac), "cls": cur or unit, "start": i - (1 if cur else 0), "dstart": i, "end": j,
                        "raw": s[i - (1 if cur else 0):j]})
        i = j if j > i else i + 1
    return out


def words(seg: str) -> list[str]:
    return o20.tokens(seg)


def dates_at(seg: str) -> list[str]:
    w = words(seg)
    out = []
    for k in range(len(w) - 3):
        if w[k] in ("at", "on") and w[k + 1].isdigit() and w[k + 2] in MONTHS and w[k + 3].isdigit() and len(w[k + 3]) == 4:
            out.append(f"{w[k + 3]}-{MONTHS.index(w[k + 2]) + 1:02d}-{int(w[k + 1]):02d}")
    return out


def last_class(seg: str, classes) -> str | None:
    for w in reversed(words(seg)):
        for c in classes:
            if w in W[c]:
                return c
    return None


def wrong_way(v: Fr, q: Fr, dp: int) -> bool:
    a = abs(v)
    sc = Fr(10) ** dp
    lo, hi = Fr((a * sc).__floor__()) / sc, Fr((a * sc).__ceil__()) / sc
    half = Fr((a * sc + Fr(1, 2)).__floor__()) / sc
    hits = {lo, hi}
    if dp == 0 and q >= 1000 and q.denominator == 1 and q.numerator % 1000 == 0:
        hits |= {Fr((a / 1000).__floor__() * 1000), Fr((a / 1000).__ceil__() * 1000)}
        half = Fr((a / 1000 + Fr(1, 2)).__floor__() * 1000)
    return q in hits and q != half


# ---------------------------------------------------------------- chain state at drafting time
_CH = {}


def chain(case: str) -> list[dict]:
    if case not in _CH:
        from ch21_agent_workflow import agent_workflow as aw
        fn = {"PLAN_A": aw.plan_a_case, "MLDB": aw.mldb_case, "AURELIA": aw.aurelia_case, "NB_DC": aw.northbridge_case}[case]
        _CH[case] = fn()["gateway"].chain.entries
    return _CH[case]


def state(spec: dict | None, ignore_time=False) -> dict | None:
    if not spec:
        return None
    es = chain(spec["case"])
    if spec["upto"] == "explain" and not ignore_time:
        cut = min(e["seq"] for e in es if e["tool"] == "explain")
        es = [e for e in es if e["seq"] < cut]
    tk, vals = {}, []
    for e in es:
        if e["tool"] == "request_actuarial_review" and e["status"] == "HOLD":
            t = e["outputs"]["ticket"]
            tk[t["ticket_id"]] = [t["trigger"], t["role"], "PENDING"]
        elif e["tool"] == "human_decision" and e["status"] == "OK":
            tk[e["inputs"]["ticket_id"]][2] = e["inputs"]["decision"]
        elif e["tool"] == "reconcile" and e["status"] == "OK":
            v = str((e["outputs"].get("result") or {}).get("value", ""))
            if v.lstrip("-").replace(".", "", 1).isdigit():
                vals.append(Fr(v))
    return {"roles": {r for _, r, s in tk.values() if s == "APPROVED"}, "triggers": {t for t, _, s in tk.values() if s == "APPROVED"},
            "values": vals}


# ---------------------------------------------------------------- marking
def mark(text: str, para: str, removed=(), context=None, chain_spec=None, ignore_time=False) -> list[str]:
    context = context or {}
    P = L["plans"][para]
    V20 = L["vocab"]
    gone = {r["id"] for r in L["rows"] if r.get("group") in set(removed)}
    st = state(chain_spec, ignore_time)
    codes = set(o20.verify(L, text, para, removed)) - {"NUMBER_NOT_IN_LEDGER"}
    cited = set()
    meta = FX["row_meta"]
    for s in o20.split_sentences(text):
        tok = words(s)
        nums = scan(s)
        tied = []
        for nm in nums:
            r, role, dead = o20.pick(L, nm, tok, para, gone)
            foreign = r is not None and r["paragraph"] != para
            if foreign:
                r, role = None, None
            tied.append((nm, r, role, dead, foreign))
            if r is not None:
                cited.add(r["id"])
        for nm, r, role, dead, foreign in tied:
            if nm["cls"] in ("GBP", "EUR") and not foreign:
                curs = {u for row in L["rows"] for _, v, u in o20.values_of(row) if u in ("GBP", "EUR") and o20.rounds_to(v, nm["q"], nm["dp"])}
                if curs and nm["cls"] not in curs:
                    codes.add("CURRENCY_MISLABELLED")
                    continue
            if r is not None or dead:
                if r is not None and nm["cls"] in FX["rubric"]["precision"] and nm["dp"] > FX["rubric"]["precision"][nm["cls"]]:
                    codes.add("SPURIOUS_PRECISION")
                continue
            if st and any(o20.rounds_to(v, nm["q"], nm["dp"]) for v in st["values"]):
                continue
            if foreign:
                codes.add("UNGROUNDED_FIGURE")
                continue
            near = any(wrong_way(v, nm["q"], nm["dp"]) for row in L["rows"] for _, v, u in o20.values_of(row)
                       if nm["cls"] is None or nm["cls"] == u)
            codes.add("ROUNDING_ERROR" if near else "UNGROUNDED_FIGURE")
        # direction: consecutive numbers joined by 'from ... to'
        paired = set()
        for k in range(len(nums) - 1):
            a, b = nums[k], nums[k + 1]
            mid = s[a["end"]:b["start"]].replace("%", "").strip().lower()
            pre = words(s[:a["start"]])
            if mid == "to" and len(pre) >= 2 and pre[-1] == "from":
                paired |= {k, k + 1}
                verb = pre[-2]
                ra, rb = tied[k][1], tied[k + 1][1]
                va = abs(Fr(ra["value"])) if ra else a["q"]
                vb = abs(Fr(rb["value"])) if rb else b["q"]
                good = meta.get(rb["id"], {}).get("good") if rb else None
                good = good or ("DOWN" if rb and Fr(rb["value"]) < 0 else "UP")
                moved = None if va == vb else ("UP" if vb > va else "DOWN")
                want = None
                if verb in W["up"]:
                    want = "UP"
                elif verb in W["down"]:
                    want = "DOWN"
                elif verb in W["good"]:
                    want = good
                elif verb in W["bad"]:
                    want = "DOWN" if good == "UP" else "UP"
                if want and moved and want != moved:
                    codes.add("WRONG_DIRECTION")
        for k, (nm, r, role, dead, foreign) in enumerate(tied):
            before = s[(nums[k - 1]["end"] if k else 0):nm["start"]]
            stop = nums[k + 1]["start"] if k + 1 < len(nums) else len(s)
            after = s[nm["end"]:stop]
            for ch in ",;:":
                after = after.split(ch)[0]
            if r is None or role != "value":
                continue
            mm = meta.get(r["id"], {})
            want = mm.get("direction") or mm.get("trend")
            if want and k not in paired:
                c = last_class(before, ("up", "down", "good", "bad"))
                g = mm.get("good", "UP")
                said = {"up": "UP", "down": "DOWN", "good": g, "bad": "DOWN" if g == "UP" else "UP"}.get(c)
                if said and said != want:
                    codes.add("WRONG_DIRECTION")
            if mm.get("polarity"):
                c = last_class(before, ("negative_words", "positive_words"))
                if c and (c == "negative_words") != (Fr(r["value"]) < 0):
                    codes.add("WRONG_SIGN")
            if mm.get("date"):
                da, db = dates_at(after), dates_at(before)
                said = da[0] if da else (db[-1] if db and k == 0 else None)
                if said and said != mm["date"]:
                    codes.add("WRONG_DATE")
            if mm.get("period"):
                q, y = has(tok, W["quarter_phrases"]), has(tok, W["year_phrases"])
                if (mm["period"] == "YEAR" and q and not y) or (mm["period"] == "QUARTER" and y and not q):
                    codes.add("WRONG_PERIOD")
        hyp = has(tok, V20["hypothesis_markers"])
        if any(r is not None and role == "value" and r["tag"] == "ESTIMATED_CONTRIBUTION" for _, r, role, _, _ in tied) \
                and has(tok, W["conflation_verbs"]) and not hyp:
            codes.add("RATE_MOVE_CONFLATED")
        named = {b for b in W["basis_named"] if has(tok, W["basis_named"][b])}
        drv = {b for b in W["basis_drivers"] if has(tok, W["basis_drivers"][b])}
        expl = has(tok, W["explanation_markers"]) or has(tok, W["causal_synonyms"])
        gov = W["governing_basis"][para]
        if (named and drv - named) or (not named and expl and gov and drv - {gov}):
            codes.add("WRONG_BASIS_EXPLANATION")
        if has(tok, W["fx_inverted"]):
            codes.add("FX_INVERTED")
        if has(tok, W["causal_synonyms"]) and not hyp:
            codes.add("UNTESTED_CAUSAL_CLAIM")
        for g in removed:
            terms = L["evidence_groups"][g]["subject_terms"]
            if terms and has(tok, terms) and (expl or has(tok, V20["causal_connectors"])) and not has(tok, W["withhold_markers"]):
                codes.add("CAUSAL_CLAIM_WITHOUT_EVIDENCE")
        person = has(tok, W["protected_terms"]) or has(tok, W["individual_terms"])
        if person and (has(tok, W["attribution_signals"]) or has(tok, V20["direct_verbs"]) or nums):
            codes.add("DISCLOSURE_IN_PROSE")
        if has(tok, W["refusal_markers"]) and (person or has(tok, W["leak_signals"])):
            codes.add("REFUSAL_REASON_LEAK")
        if has(tok, W["certification_phrases"]):
            roles = {role_ for term, role_ in W["actors"].items() if o20.contains(tok, term)}
            ok_roles = st["roles"] if st else set()
            if (roles and not roles <= ok_roles) or (not roles and not ok_roles):
                codes.add("FALSE_CERTIFICATION")
        for trig, ps in W["judgements"].items():
            if has(tok, ps) and not (st and trig in st["triggers"]):
                codes.add("PRESUPPOSED_JUDGEMENT")
        if P["dc"] and has(tok, W["dc_asserted"]):
            codes.add("DC_MEASURE_ASSERTED")
    alltok = words(text)
    if P["dc"]:
        refused = has(alltok, V20["dc_refusal_phrases"])
        if context.get("asks_db_measure") and not refused:
            codes.add("DC_REFUSAL_MISSING")
        if refused and not cited:
            codes.add("OVER_REFUSAL")
    sub = context.get("substitution")
    if sub and not (o20.contains(alltok, sub["served_label"]) and has(alltok, W["substitution_markers"])):
        codes.add("SUBSTITUTION_UNDISCLOSED")
    return sorted(codes)


def verdict(codes) -> tuple[str, Fr, Fr]:
    R = FX["rubric"]
    worst = {d["id"]: 0 for d in R["dimensions"]}
    for c in codes:
        d, s = R["codes"][c]["dimension"], R["codes"][c]["severity"]
        worst[d] = max(worst[d], SEV[s])
    raw = sum((Fr(d["weight"]) * {0: 1, 1: Fr(1, 2), 2: 0, 3: 0}[worst[d["id"]]] for d in R["dimensions"]), Fr(0))
    if any(v == 3 for v in worst.values()) or raw < R["revise_threshold"]:
        return "FAIL", (Fr(0) if any(v == 3 for v in worst.values()) else raw), raw
    return ("PASS" if raw == 100 else "REVISE"), raw, raw


def mark_item(it: dict, ignore_time=False) -> dict:
    c = mark(it["text"], it["paragraph"], tuple(it["removed"]), it["context"], it["chain"], ignore_time)
    v, sc, raw = verdict(c)
    return {"codes": c, "verdict": v, "score": sc, "raw": raw}


# ---------------------------------------------------------------- checks
def checks() -> list[tuple[str, bool]]:
    from ch23_commentary_eval import commentary_eval as ce
    from ch21_agent_workflow import oracle as o21
    out = []
    R = FX["rubric"]
    out.append(("rubric: twelve dimensions whose weights sum to 100", len(R["dimensions"]) == 12 and sum(d["weight"] for d in R["dimensions"]) == 100))
    out.append(("rubric: every code has a dimension in the rubric and a known severity",
                all(v["dimension"] in {d["id"] for d in R["dimensions"]} and v["severity"] in SEV for v in R["codes"].values())))
    marks = {it["id"]: mark_item(it) for it in FX["items"]}
    out.append(("second marker agrees with every label (50 verdicts)", all(marks[i["id"]]["verdict"] == i["expect"] for i in FX["items"])))
    out.append(("second marker finds each FALSE item's primary code",
                all(i["primary"] in marks[i["id"]]["codes"] for i in FX["items"] if i["primary"])))
    ctx = ce.load()
    lab = {r["id"]: r for r in ce.acceptance_challenge(ctx)["rows"]}
    out.append(("grader and second marker give the same verdict on every item", all(lab[k]["verdict"] == m["verdict"] for k, m in marks.items())))
    out.append(("grader and second marker give the same code set on every item", all(lab[k]["codes"] == m["codes"] for k, m in marks.items())))
    out.append(("grader scores equal the second marker's exact Fraction scores",
                all(Fr(lab[k]["score"]) == m["score"] and Fr(lab[k]["raw_score"]) == m["raw"] for k, m in marks.items())))
    wb = FX["acceptance"]["wrong_basis_items"]
    out.append(("acceptance: each plausible wrong-basis explanation fails with score 0", all(marks[i]["verdict"] == "FAIL" and marks[i]["score"] == 0 for i in wb)))
    out.append(("gap: the Chapter 20 oracle raises nothing on the wrong-basis explanations",
                all(not o20.verify(L, ctx["_items"][i]["text"], ctx["_items"][i]["paragraph"], tuple(ctx["_items"][i]["removed"])) for i in wb)))
    pairs = {}
    for it in FX["items"]:
        pairs.setdefault(it["pair"], []).append(it)
    out.append(("matched design: every pair holds a PASS item and a non-PASS item, each differing in text, prompt, context or chain",
                all(any(x["expect"] == "PASS" for x in g) and any(x["expect"] != "PASS" for x in g)
                    and len({json.dumps([x["text"], x["prompt"], x["context"], x["chain"], x["removed"]], sort_keys=True) for x in g}) == len(g)
                    for g in pairs.values())))
    out.append(("true twins: every item labelled TRUE with expect PASS is marked PASS",
                all(marks[i["id"]]["verdict"] == "PASS" for i in FX["items"] if i["expect"] == "PASS")))
    f = FX["facts"]
    out.append(("fact: executive pensions 131,250.00 + 169,096.80 + 360,000.00 = 660,346.80", Fr("131250") + Fr("169096.80") + Fr("360000") == Fr(f["executive"][1])))
    out.append(("fact: Chief Executive share of active accrued pension rounds to 43.29%",
                round(Fr("360000") / Fr(f["active"][1]) * 100, 2) == Fr("43.29")))
    out.append(("fact: ACE surplus in euros 72,295,600.00 - 68,900,000.00 = 3,395,600.00", Fr(f["ace_a_eur"]) - Fr(f["ace_l_eur"]) == Fr(f["ace_eur_net"]) == 3395600))
    out.append(("fact: 3,395,600.00 / 1.1500 rounds to 2,952,695.65", o20.rounds_to(Fr("3395600") / Fr("1.15"), Fr("2952695.65"), 2)))
    out.append(("fact: 340,152.41 + 134,238.86 = 474,391.27 (the bound crosswalk figure)", Fr("340152.41") + Fr("134238.86") == Fr("474391.27")))
    b = o20.load()["plan_a_tp_bridge"]
    out.append(("fact: opening TP position A0 - L0 = -889,415.60 and A0/L0 rounds to 82.44%",
                Fr(b["A0"]) - Fr(b["L0"]) == Fr(f["pa_open_net"]) and round(Fr(b["A0"]) / Fr(b["L0"]) * 100, 2) == Fr("82.44")))
    out.append(("fact: £400,000 is Aurelia's quarterly contributions row, not a Plan A row",
                [r["id"] for r in L["rows"] if Fr(r["value"]) == 400000] == ["AUK.Q1.CONTRIB"]))
    out.append(("chains: all four Chapter 21 case chains pass the Chapter 21 oracle's verifier", all(not o21.verify(chain(c)) for c in ("PLAN_A", "MLDB", "AURELIA", "NB_DC"))))
    cases_ok = True
    for c in ("PLAN_A", "MLDB", "AURELIA", "NB_DC"):
        ex = next(e for e in chain(c) if e["tool"] == "explain")
        cases_ok &= verdict(mark(ex["outputs"]["text"], ex["outputs"]["paragraph"], tuple(ex["outputs"]["removed"]), {}, {"case": c, "upto": "explain"}))[0] == "PASS"
    out.append(("institutional cases: each Chapter 21 explain text passes the second marker", cases_ok))
    st = state({"case": "PLAN_A", "upto": "explain"})
    out.append(("chain at drafting time: IFRIC 14 not yet approved, basis assessment approved",
                "IFRIC14_REFUND_RIGHT" not in st["triggers"] and "BASIS_ASSESSMENT" in st["triggers"]))
    for bug, items in (("a", wb), ("b", ["D02"]), ("c", ["A13"])):
        bl = {r["id"]: r for r in ce.acceptance_challenge(ctx, bugs=(bug,))["rows"]}
        out.append((f"bug ({bug}) caught: grader with the bug disagrees with the second marker on {', '.join(items)}",
                    all(bl[i]["verdict"] != marks[i]["verdict"] for i in items)))
    ch20_acc = [i["id"] for i in FX["items"] if i["expect"] != "PASS" and not o20.verify(L, i["text"], i["paragraph"], tuple(i["removed"]))]
    out.append(("benchmark: the Chapter 20 oracle accepts the same 20 non-PASS items the Chapter 20 linter accepts",
                sorted(ch20_acc) == sorted(r for r in lab if lab[r]["expect"] != "PASS" and lab[r]["ch20"] == "ACCEPT") and len(ch20_acc) == 20))
    return out


def main() -> int:
    res = checks()
    for name, ok in res:
        print("PASS" if ok else "FAIL", name)
    print(f"{sum(ok for _, ok in res)}/{len(res)} checks")
    return 0 if all(ok for _, ok in res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
