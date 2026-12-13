#!/usr/bin/env python3
"""Independent oracle for Chapter 20 (narrative design).

Written separately from narrative_design.py and sharing no code with it. It reads the fixture JSON directly and
re-implements, from the written rules, (1) a character-level number scanner and sentence splitter, (2) token-sequence
phrase matching, (3) exact Fraction matching of quoted figures to source rows with half-up rounding, and (4) every
narrative rule, sentence by sentence and across the paragraph. It also recomputes the key source rows from first
principles: funding ratios from amounts, the Plan A Shapley shares by a subset-mask table, the straight-line gap,
same-day coverage, the Aurelia quarter identity, the group memo and the private-markets proxy band."""
from __future__ import annotations

import json
from fractions import Fraction as Fr
from math import factorial
from pathlib import Path

HERE = Path(__file__).resolve().parent
UNIT_WORDS = [("%", "PCT", False), ("per cent", "PCT", True), ("basis points", "BP", True), ("basis point", "BP", True),
              ("basis-points", "BP", True), ("basis-point", "BP", True), ("bp", "BP", True),
              ("percentage points", "PP", True), ("percentage point", "PP", True), ("percentage-points", "PP", True),
              ("percentage-point", "PP", True), ("pp", "PP", True)]


def load(path: Path | None = None) -> dict:
    return json.loads((path or HERE / "fixture_ch20.json").read_text(encoding="utf-8"))


def F(x) -> Fr:
    return Fr(str(x))


# ---------------------------------------------------------------- text handling
def split_sentences(text: str) -> list[str]:
    out, cur, i, t = [], [], 0, text.strip()
    while i < len(t):
        ch = t[i]
        cur.append(ch)
        if ch in ".!?" and i + 1 < len(t) and t[i + 1].isspace():
            j = i + 1
            while j < len(t) and t[j].isspace():
                j += 1
            if j < len(t) and (t[j].isupper() or t[j] == "£"):
                out.append("".join(cur).strip())
                cur, i = [], j
                continue
        i += 1
    if "".join(cur).strip():
        out.append("".join(cur).strip())
    return out


def scan_numbers(s: str) -> list[dict]:
    out, i, n = [], 0, len(s)
    while i < n:
        if not s[i].isdigit() or (i > 0 and (s[i - 1].isalnum() or s[i - 1] in "_.,")):
            i += 1
            continue
        j = i
        while j < n and s[j].isdigit():
            j += 1
        intpart = s[i:j]
        if len(intpart) <= 3:
            while j + 3 < n + 0 and s[j] == "," and s[j + 1:j + 4].isdigit() and (j + 4 >= n or not s[j + 4].isdigit()):
                intpart += s[j + 1:j + 4]
                j += 4
        frac = ""
        if j + 1 < n and s[j] == "." and s[j + 1].isdigit():
            k = j + 1
            while k < n and s[k].isdigit():
                k += 1
            frac, j = s[j + 1:k], k
        grouped = "," in s[i:j]
        cur = i > 0 and s[i - 1] == "£"
        rest = s[j:]
        rest1 = rest[1:] if rest[:1] == " " else rest
        unit = None
        for w, cls, word in UNIT_WORDS:
            for cand in ((rest, rest1) if w != "%" else (rest, rest1)):
                if cand.lower().startswith(w) and (not word or len(cand) == len(w) or not (cand[len(w)].isalnum() or cand[len(w)] == "_")):
                    unit = cls
                    break
            if unit:
                break
        if cur or unit or grouped or frac:
            out.append({"q": Fr(intpart + ("." + frac if frac else "")) if not frac else Fr(int(intpart + frac), 10 ** len(frac)),
                        "dp": len(frac), "cls": "GBP" if cur else unit})
        i = j if j > i else i + 1
    return out


def tokens(s: str) -> list[str]:
    out, cur = [], []
    for ch in s.lower():
        if ch.isascii() and ch.isalnum():
            cur.append(ch)
        elif cur:
            out.append("".join(cur))
            cur = []
    if cur:
        out.append("".join(cur))
    return out


def contains(tok: list[str], phrase: str) -> bool:
    pt = tokens(phrase)
    if not pt:
        return False
    k = len(pt)
    for i in range(len(tok) - k + 1):
        if tok[i:i + k - 1] == pt[:-1] and tok[i + k - 1].startswith(pt[-1]):
            return True
    return False


def contains_any(tok, phrases) -> bool:
    return any(contains(tok, p) for p in phrases or [])


# ---------------------------------------------------------------- matching
def rounds_to(v: Fr, q: Fr, dp: int) -> bool:
    a = abs(v) * 10 ** dp
    r = (a + Fr(1, 2)).__floor__()
    if Fr(r) == q * 10 ** dp:
        return True
    if dp == 0 and q >= 1000 and q.denominator == 1 and q.numerator % 1000 == 0:
        return Fr((abs(v) / 1000 + Fr(1, 2)).__floor__() * 1000) == q
    return False


def values_of(r: dict):
    yield "value", F(r["value"]), r["unit"]
    for k in sorted(r["aux"]):
        yield k, F(r["aux"][k]["value"]), r["aux"][k]["unit"]


def compatible(num: dict, unit: str) -> bool:
    return num["cls"] is None or num["cls"] == unit


def pick(fx: dict, num: dict, tok: list[str], para: str, gone: set):
    live, dead = [], False
    for idx, r in enumerate(fx["rows"]):
        hit = None
        for role, v, u in values_of(r):
            if compatible(num, u) and rounds_to(v, num["q"], num["dp"]):
                hit = role if role == "value" else hit or role
                if role == "value":
                    break
        if hit is None:
            continue
        if r["id"] in gone:
            dead = True
        else:
            live.append((idx, r, hit))
    if not live:
        return None, None, dead
    mine = [x for x in live if x[1]["paragraph"] == para]
    pool = mine if mine else live
    best = None
    for idx, r, role in pool:
        sc = sum(1 for c in r["cues"] if contains(tok, c))
        if best is None or sc > best[0]:
            best = (sc, r, role)
    return best[1], best[2], False


# ---------------------------------------------------------------- rules
def verify(fx: dict, text: str, para: str, removed=()) -> list[str]:
    V, P = fx["vocab"], fx["plans"][para]
    gone_groups = set(removed or [])
    gone = {r["id"] for r in fx["rows"] if r.get("group") in gone_groups}
    acts = {a["id"]: a for a in fx["actions"]}
    found, cited = set(), set()
    periods = P["period_phrases"] + V["generic_period_phrases"]
    alltok = tokens(text)
    for s in split_sentences(text):
        tok = tokens(s)
        nums = scan_numbers(s)
        tied = []
        for nm in nums:
            r, role, dead = pick(fx, nm, tok, para, gone)
            if r is None:
                found.add("EVIDENCE_REMOVED" if dead else "NUMBER_NOT_IN_LEDGER")
            else:
                tied.append((nm, r, role))
                cited.add(r["id"])
        kinds = {r["tag"] for _, r, _ in tied}
        for nm, r, role in tied:
            if r["tag"] == "SCENARIO_RESULT" and not contains_any(tok, V["scenario_markers"]):
                found.add("SCENARIO_AS_OBSERVED")
            if role != "value":
                continue
            if r["tag"] == "ESTIMATED_CONTRIBUTION":
                if not contains_any(tok, V["estimate_markers"]):
                    found.add("ESTIMATE_PRESENTED_AS_OBSERVED")
                if not contains_any(tok, r["method_phrases"]):
                    found.add("ESTIMATE_WITHOUT_METHOD")
                bands = [(F(a["value"]), a["unit"]) for a in r["aux"].values() if a["role"] == "uncertainty"]
                if bands:
                    good = False
                    for other in nums:
                        for bv, bu in bands:
                            if compatible(other, bu) and rounds_to(bv, other["q"], other["dp"]):
                                good = True
                else:
                    good = contains_any(tok, r["uncertainty_phrases"])
                if not good:
                    found.add("ESTIMATE_WITHOUT_UNCERTAINTY")
            need = V["basis_phrases"].get(r["basis"])
            if need is not None and not contains_any(tok, need):
                wrong = False
                for b, ps in V["basis_phrases"].items():
                    if b != r["basis"] and contains_any(tok, ps):
                        wrong = True
                if r["basis"] != "TECHNICAL_PROVISIONS" and contains(tok, V["funding_word"]):
                    wrong = True
                found.add("BASIS_MISLABELLED" if wrong else "MISSING_BASIS")
            if r["kind"] == "FLOW" and not contains_any(tok, periods):
                found.add("MISSING_PERIOD")
            bd = r.get("boundary")
            if bd:
                b, tv = F(bd["value"]), abs(F(r["value"]))
                if (bd["bad"] == "below" and tv < b and nm["q"] >= b) or (bd["bad"] == "above" and tv > b and nm["q"] <= b):
                    found.add("ROUNDING_HIDES_BOUNDARY")
            if r.get("memo_phrases") and not contains_any(tok, r["memo_phrases"]):
                found.add("NETTED_ACROSS_PLANS")
        if {"OBSERVED_MARKET", "ESTIMATED_CONTRIBUTION"} <= kinds:
            if contains_any(tok, V["direct_verbs"]) or not contains_any(tok, V["mixed_allow"]):
                found.add("MIXED_EPISTEMIC_SENTENCE")
        if contains_any(tok, V["certainty_phrases"]):
            found.add("CAUSAL_CERTAINTY")
        if P["open_residuals"] and contains_any(tok, V["protection_phrases"]):
            found.add("OPEN_RESIDUAL_IGNORED")
        connector = contains_any(tok, V["causal_connectors"])
        pushes = contains_any(tok, V["direct_verbs"]) and ("OBSERVED_MARKET" in kinds or "OBSERVED_CASH" in kinds)
        if (connector or pushes) and not contains_any(tok, V["hypothesis_markers"]):
            found.add("UNTESTED_CAUSAL_CLAIM")
        if connector and any(contains_any(tok, fx["evidence_groups"][g]["subject_terms"]) for g in gone_groups):
            found.add("CAUSAL_CLAIM_WITHOUT_EVIDENCE")
        if P["dc"] and contains_any(tok, V["db_terms"]) and not contains_any(tok, V["dc_refusal_phrases"]):
            found.add("INAPPLICABLE_DC_PLAN")
    if not contains(alltok, P["as_at"]) and not contains_any(alltok, P["period_phrases"]):
        found.add("MISSING_PERIOD")
    if P.get("stale") and not (contains(alltok, P["stale"]["date"]) and contains_any(alltok, P["stale"]["phrases"])):
        found.add("STALE_NOT_DISCLOSED")
    missing_red = False
    greens = False
    for d in P["dimensions"]:
        quoted = bool(set(d["rows"]) & cited)
        if d["rag"] == "GREEN" and quoted:
            greens = True
        if d["rag"] == "RED":
            if not (quoted or contains_any(alltok, d.get("mention"))):
                missing_red = True
            else:
                a = acts[d["action"]]
                if not (contains(alltok, a["owner"]) and contains(alltok, a["deadline"])):
                    found.add("RED_WITHOUT_OWNER")
    if missing_red:
        found.add("RED_ITEM_OMITTED")
        if greens:
            found.add("CHERRY_PICKED_GREEN")
    for fav, gov in P["basis_pairs"]:
        if fav in cited and gov not in cited:
            found.add("SELECTIVE_BASIS")
    return sorted(found)


def naive(fx: dict, text: str) -> bool:
    for s in split_sentences(text):
        for nm in scan_numbers(s):
            if not any(compatible(nm, u) and rounds_to(v, nm["q"], nm["dp"]) for r in fx["rows"] for _, v, u in values_of(r)):
                return False
    return True


# ---------------------------------------------------------------- first principles
def shapley_masks(A0, L0, items):
    """Shapley shares by a value table over all 2^n coalitions (bit masks), with min/max marginal contributions."""
    its = [(c, F(a), F(l)) for c, a, l in items if F(a) != 0 or F(l) != 0]
    n = len(its)
    A0, L0 = F(A0), F(L0)
    val = []
    for mask in range(1 << n):
        a = A0 + sum(its[k][1] for k in range(n) if mask >> k & 1)
        l_ = L0 + sum(its[k][2] for k in range(n) if mask >> k & 1)
        val.append(a / l_)
    w = [Fr(factorial(s) * factorial(n - 1 - s), factorial(n)) for s in range(n)]
    res = {}
    for k in range(n):
        tot, lo, hi = Fr(0), None, None
        for mask in range(1 << n):
            if mask >> k & 1:
                continue
            m = val[mask | 1 << k] - val[mask]
            tot += w[bin(mask).count("1")] * m
            lo = m if lo is None or m < lo else lo
            hi = m if hi is None or m > hi else hi
        res[its[k][0]] = (tot * 100, lo * 100, hi * 100)
    return res, (val[-1] - val[0]) * 100


def first_principles(fx: dict) -> list[tuple[str, bool]]:
    R = {r["id"]: r for r in fx["rows"]}
    raw, b = fx["raw"], fx["plan_a_tp_bridge"]
    v = lambda k: F(R[k]["value"])  # noqa: E731
    ax = lambda k, a: F(R[k]["aux"][a]["value"])  # noqa: E731
    close6 = lambda x, y: abs(x - y) < Fr(1, 10 ** 6)  # noqa: E731
    A1, L1 = F(b["A1"]), F(b["L1"])
    sh, total = shapley_masks(b["A0"], b["L0"], [(i["code"], i["a"], i["l"]) for i in b["items"]])
    ap = fx["plan_a_approx"]
    lin = F(ap["pv01"]) * F(ap["nominal_move_bp"]) - F(ap["ie01"]) * F(ap["inflation_move_bp"])
    cash = F(raw["plan_a_same_day_cash"])
    call100, call250 = cash - v("PA.LIQ.T0_100_GAP"), cash - v("PA.LIQ.T0_250_GAP")
    dA = v("AUK.Q1.CONTRIB") + v("AUK.Q1.RETURN") - v("AUK.Q1.BENEFITS")
    dL = v("AUK.Q1.INTEREST") + v("AUK.Q1.SERVICE") - v("AUK.Q1.BENEFITS") + v("AUK.Q1.FIN_ASSUMPTIONS")
    ace_net = F(raw["ace_assets_gbp"]) - F(raw["ace_dbo_gbp"])
    rolled = v("PA.PM.ROLLED")
    proxy = rolled * (1 + F(raw["pm_beta"]) * F(raw["pm_index_return"]))
    half = rolled * F(raw["pm_z"]) * F(raw["pm_sigma"])
    return [
        ("TP ratio from amounts", close6(A1 / L1 * 100, v("PA.TP.RATIO"))),
        ("TP deficit from amounts", A1 - L1 == v("PA.TP.NET")),
        ("TP opening ratio", close6(F(b["A0"]) / F(b["L0"]) * 100, v("PA.TP.RATIO_OPEN"))),
        ("TP ratio change = Shapley total", close6(total, v("PA.TP.RATIO_CHANGE")) and close6(A1 / L1 * 100 - F(b["A0"]) / F(b["L0"]) * 100, total)),
        ("Shapley efficiency", sum(x[0] for x in sh.values()) == total),
        ("discount Shapley share", close6(sh["FINANCIAL_ASSUMPTION_DISCOUNT"][0], v("PA.EST.DISCOUNT_PP"))),
        ("discount min/max", close6(sh["FINANCIAL_ASSUMPTION_DISCOUNT"][1], ax("PA.EST.DISCOUNT_PP", "min")) and close6(sh["FINANCIAL_ASSUMPTION_DISCOUNT"][2], ax("PA.EST.DISCOUNT_PP", "max"))),
        ("contributions Shapley share", close6(sh["CONTRIBUTIONS"][0], v("PA.EST.CONTRIB_PP"))),
        ("contributions dominate in every order", sh["CONTRIBUTIONS"][1] > sh["FINANCIAL_ASSUMPTION_DISCOUNT"][2]),
        ("discount line = bridge item", -F(next(i["l"] for i in b["items"] if i["code"] == "FINANCIAL_ASSUMPTION_DISCOUNT")) == v("PA.EST.DISCOUNT_GBP")),
        ("straight-line estimate", lin == ax("PA.EST.DISCOUNT_GBP", "linear_financial")),
        ("straight-line gap", lin - ax("PA.EST.DISCOUNT_GBP", "exact_financial") == ax("PA.EST.DISCOUNT_GBP", "linear_gap")),
        ("exact financial = discount + inflation", v("PA.EST.DISCOUNT_GBP") + v("PA.EST.INFLATION_GBP") == ax("PA.EST.DISCOUNT_GBP", "exact_financial")),
        ("IAS 19 ratio", close6(A1 / F(raw["pa_ias19_dbo"]) * 100, v("PA.IAS19.RATIO"))),
        ("IAS 19 surplus", A1 - F(raw["pa_ias19_dbo"]) == v("PA.IAS19.NET")),
        ("same-day coverage 100 bp", close6(cash / call100, v("PA.LIQ.T0_100_COV")) and call100 == F("171627.41")),
        ("same-day coverage 250 bp", close6(cash / call250, v("PA.LIQ.T0_250_COV")) and call250 == F("277176.46")),
        ("cash flows", v("PA.CASH.BENEFITS") == ax("PA.CASH.BENEFITS", "pensions") + ax("PA.CASH.BENEFITS", "transfer")),
        ("bridge contributions = employer + members", next(F(i["a"]) for i in b["items"] if i["code"] == "CONTRIBUTIONS") == v("PA.CASH.EMPLOYER") + v("PA.CASH.MEMBERS")),
        ("MLDB ratio", close6(F(raw["mldb_assets"]) / F(raw["mldb_tp"]) * 100, v("MLDB.TP.RATIO")) and v("MLDB.TP.RATIO") < 90),
        ("MLDB opening ratio", close6(F(raw["mldb_q1_open_assets"]) / F(raw["mldb_q1_open_tp"]) * 100, v("MLDB.TP.RATIO_OPEN"))),
        ("AUK deficit share", close6(-F(raw["auk_assets"]) / F(raw["auk_dbo"]) * 100 + 100, v("AUK.DEFICIT_PCT")) and v("AUK.DEFICIT_PCT") > 5),
        ("AUK asset movement", dA == v("AUK.Q1.ASSET_MOVE")),
        ("AUK obligation movement", dL == v("AUK.Q1.DBO_MOVE")),
        ("AUK deficit growth despite positive return", dL - dA == v("AUK.Q1.DEFICIT_GROWTH") and v("AUK.Q1.RETURN") > 0),
        ("Aurelia memo = ACE surplus - AUK deficit", abs(ace_net + v("AUK.IAS19.NET") - v("AURELIA.NET_MEMO")) <= Fr(1, 100)),
        ("PM proxy", proxy == v("PA.PM.PROXY")),
        ("PM band", half == ax("PA.PM.PROXY", "half_width") and proxy - half == ax("PA.PM.PROXY", "low") and proxy + half == ax("PA.PM.PROXY", "high")),
        ("NB shortfall 5%", v("NB.REMIT.SHORT") == F(raw["nb_remit_due"]) * v("NB.REMIT.SHORT_PCT") / 100),
    ]


def summary(fx: dict | None = None) -> dict:
    fx = fx or load()
    checks = first_principles(fx)
    return {"checks": checks, "all_ok": all(ok for _, ok in checks)}


if __name__ == "__main__":
    s = summary()
    for name, ok in s["checks"]:
        print("OK " if ok else "BAD", name)
    raise SystemExit(0 if s["all_ok"] else 1)
