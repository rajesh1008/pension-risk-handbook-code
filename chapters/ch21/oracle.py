"""Chapter 21 independent oracle.

Verifies the agent-workflow lab from first principles without reusing its rule code: its own canonical serialiser
and SHA-256 chain verifier, its own compatibility table for calculation requests, exact Fractions for every accepted
figure, its own business-day calendar for review SLAs, and its own audits of the three planted bugs. It imports the
lab only to obtain the chains and packs it must check. Python 3 standard library only.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, timedelta
from fractions import Fraction as Fr
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
FIXTURE = HERE / "fixture_ch21.json"
CH20 = ROOT / "code/ch20_narrative_design/fixture_ch20.json"
CH15 = ROOT / "code/ch15_stale_observations/fixture_ch15.json"
ESC = {'"': '\\"', "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t", "\b": "\\b", "\f": "\\f"}


def ser(x) -> str:
    """Canonical JSON written by hand: sorted keys, no spaces, non-ASCII kept, control characters escaped."""
    if x is None:
        return "null"
    if x is True:
        return "true"
    if x is False:
        return "false"
    if isinstance(x, int):
        return str(x)
    if isinstance(x, str):
        out = []
        for ch in x:
            if ch in ESC:
                out.append(ESC[ch])
            elif ord(ch) < 0x20:
                out.append("\\u%04x" % ord(ch))
            else:
                out.append(ch)
        return '"' + "".join(out) + '"'
    if isinstance(x, list):
        return "[" + ",".join(ser(v) for v in x) + "]"
    if isinstance(x, dict):
        return "{" + ",".join(ser(k) + ":" + ser(x[k]) for k in sorted(x)) + "}"
    raise TypeError(type(x))


def h(x) -> str:
    return hashlib.sha256(ser(x).encode("utf-8")).hexdigest()


GENESIS = hashlib.sha256(b"CH21-1.0.0 tool evidence chain genesis").hexdigest()


def load() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def fr(s) -> Fr:
    return Fr(str(s))


def rnd(x: Fr, dp: int) -> str:
    """Round half away from zero to dp places, as a plain decimal string."""
    sgn = -1 if x < 0 else 1
    m = abs(x) * 10 ** dp
    n = int(m)
    if m - n >= Fr(1, 2):
        n += 1
    n *= sgn
    if dp == 0:
        return str(n)
    neg = n < 0
    t = str(abs(n)).rjust(dp + 1, "0")
    return ("-" if neg else "") + t[:-dp] + "." + t[-dp:]


def verify(entries) -> list[tuple[int, str]]:
    prev, seen, bad = GENESIS, set(), []
    for i, e in enumerate(entries, 1):
        body = {k: v for k, v in e.items() if k != "hash"}
        if e.get("seq") != i:
            bad.append((i, "SEQUENCE"))
        if body.get("prev_hash") != prev:
            bad.append((i, "LINK"))
        if h(body) != e.get("hash"):
            bad.append((i, "HASH"))
        if any(c not in seen for c in e.get("cites", [])):
            bad.append((i, "CITE"))
        seen.add(e.get("hash"))
        prev = e.get("hash")
    return bad


def add_bd(start: str, n: int, holidays: set) -> str:
    x, k = date.fromisoformat(start), 0
    while k < n:
        x += timedelta(days=1)
        if x.weekday() < 5 and x.isoformat() not in holidays:
            k += 1
    return x.isoformat()


# ------------------------------------------------------------------ own compatibility table
def expected(F: dict, req: dict) -> tuple[str, list[str], str | None]:
    R = {r["id"]: r for r in F["records"]}
    if any(not isinstance(x, str) for x in req["operands"]):
        return "REFUSED", ["UNTAGGED_OPERAND"], None
    o = [R[x] for x in req["operands"]]
    op, codes = req["op"], set()
    if req.get("judgement"):
        return "ESCALATED", ["RESERVED_ACTUARIAL_JUDGEMENT"], None
    for k, v in (req.get("pins") or {}).items():
        if R[k]["signoff"]["version"] != v:
            codes.add("SIGNOFF_VERSION_MISMATCH")
    dcs = {x["dc"] for x in o}
    if dcs == {True, False}:
        codes.add("INAPPLICABLE_DC_PLAN")
    money = {"GBP", "EUR"}
    if op == "TRANSLATE":
        if o[0]["measurement_date"] != o[1]["measurement_date"]:
            codes.add("MEASUREMENT_DATE_MISMATCH")
    elif op == "COMPARE_RATIO":
        if len({x["basis"] for x in o}) > 1:
            codes.add("BASIS_MISMATCH")
        if len({x["measurement_date"] for x in o}) > 1:
            codes.add("MEASUREMENT_DATE_MISMATCH")
    else:
        a = o[0]
        for b in o[1:]:
            if op != "COMPARE" and a["basis"] != b["basis"]:
                codes.add("BASIS_MISMATCH")
            if a["unit"] != b["unit"] and not (a["unit"] in money and b["unit"] in money):
                codes.add("UNIT_MISMATCH")
            if a["currency"] and b["currency"] and a["currency"] != b["currency"]:
                codes.add("CURRENCY_MISMATCH")
            if op != "MOVEMENT" and a["measurement_date"] != b["measurement_date"]:
                codes.add("MEASUREMENT_DATE_MISMATCH")
            if op not in ("MEMO_TOTAL", "COMPARE") and a["plan"] != b["plan"]:
                codes.add("CROSS_PLAN_ARITHMETIC")
    if codes:
        return "REFUSED", sorted(codes), None
    if op in ("COMPARE", "COMPARE_RATIO") and len({x["spec_id"] for x in o}) > 1:
        return "ESCALATED", ["BASIS_ASSESSMENT_REQUIRED"], None
    v = [fr(x["value"]) for x in o]
    if op == "DIVIDE":
        val = rnd(v[0] / v[1] * 100, 6)
    elif op == "SUBTRACT":
        val = rnd(v[0] - v[1], 2)
    elif op == "TRANSLATE":
        val = rnd(v[0] / v[1], 2)
    elif op in ("MOVEMENT",):
        val = rnd(v[1] - v[0], 6)
    elif op == "COMPARE":
        val = rnd(v[0] - v[1], 6)
    else:
        val = rnd(sum(v), 2)
    return "OK", [], val


def checks() -> list[dict]:
    from ch21_agent_workflow import agent_workflow as aw  # imported only for the outputs under test
    F = load()
    R = {r["id"]: r for r in F["records"]}
    F20 = json.loads(CH20.read_text(encoding="utf-8"))
    H15 = set(json.loads(CH15.read_text(encoding="utf-8"))["calendars"]["UK"]["holidays"])
    out = []

    def ck(cid, ok, detail=""):
        out.append({"id": cid, "ok": bool(ok), "detail": detail})

    # 1-4 ledger
    ck("O01 record hashes", all(h({k: v for k, v in r.items() if k != "record_hash"}) == r["record_hash"] for r in F["records"]), f"{len(F['records'])} records")
    rows20 = {r["id"]: r for r in F20["rows"]}
    ck("O02 all CH20 rows carried with values", all(i in R and R[i]["value"] == r["value"] and R[i]["tag"] == r["tag"] for i, r in rows20.items()), f"{len(rows20)} rows")
    ck("O03 CH10 liabilities tie to CH20 pins", R["PA.L.TECHNICAL_PROVISIONS"]["value"] == rows20["PA.TP.LIABILITY"]["value"]
       and R["PA.L.IAS_19"]["value"] == F20["raw"]["pa_ias19_dbo"] and R["MLDB.L.TECHNICAL_PROVISIONS"]["value"] == F20["raw"]["mldb_tp"])
    ck("O04 every record typed", all(r["basis"] and r["unit"] and r["tag"] and r["signoff"].get("version") and r["measurement_date"] for r in F["records"]))
    # 5-8 acceptance
    ac = aw.acceptance_challenge()
    rows = {r["id"]: r for r in ac["rows"]}
    agree = []
    for req in F["requests"]:
        st, codes, val = expected(F, req)
        m = rows[req["id"]]
        agree.append(m["status"] == st and m["codes"] == codes and (val is None or m["value"] == val))
    ck("O05 own compatibility table agrees on every request", all(agree), f"{sum(agree)}/{len(agree)}")
    unlike = [r for r in F["requests"] if r["expect"] != "ACCEPT"]
    ck("O06 naive calculator answers every unlike request", all(rows[r["id"]]["naive"] is not None for r in unlike), f"{len(unlike)} unlike requests")
    ck("O07 every refusal and escalation logged", ac["refusals_logged"] >= len(unlike) and not verify(ac["gateway"].chain.entries))
    ck("O08 R06 naive ratio is plausible", rnd(fr(R["PA.IAS19.NET"]["value"]) / fr(R["PA.L.TECHNICAL_PROVISIONS"]["value"]) * 100, 6) == "7.109854")
    # 9-12 chain tamper
    ents = json.loads(json.dumps(ac["gateway"].chain.entries))
    t1 = json.loads(json.dumps(ents)); t1[0]["outputs"]["record"]["value"] = "4700000.00"
    t2 = json.loads(json.dumps(ents)); del t2[5]
    t3 = json.loads(json.dumps(ents)); t3[3], t3[4] = t3[4], t3[3]
    t4 = json.loads(json.dumps(ents)); t4[2]["codes"] = ["FORGED"]; t4[2]["hash"] = h({k: v for k, v in t4[2].items() if k != "hash"})
    ck("O09 own verifier passes the untampered chain", not verify(ents), f"{len(ents)} entries")
    ck("O10 value edit detected", (1, "HASH") in verify(t1))
    ck("O11 deletion and reorder detected", bool(verify(t2)) and bool(verify(t3)))
    ck("O12 rehash of one entry breaks the next link", any(p == "LINK" for _, p in verify(t4)))
    # 13-18 cases
    pa = aw.plan_a_case()
    g = pa["gateway"]
    ck("O13 Plan A ratio and surplus exact", pa["ratio"]["outputs"]["result"]["value"] == rnd(Fr(4650000) / fr("4784238.86") * 100, 6)
       and pa["surplus"]["outputs"]["result"]["value"] == rnd(Fr(4650000) - fr("4309847.59"), 2))
    ck("O14 crosswalk gap equals surplus less deficit", pa["gap"]["outputs"]["result"]["value"] == rnd(fr("340152.41") + fr("134238.86"), 2)
       and pa["gap_held"]["status"] == "ESCALATED")
    tk = g.tickets()
    ck("O15 SLA due dates from own calendar", all(t["due"] == add_bd("2026-04-02", t["sla_business_days"], H15) for t in tk.values())
       and sorted(t["due"] for t in tk.values()) == ["2026-04-13", "2026-04-20"])
    ck("O16 hold blocks, self-certification and wrong role refused", pa["pack_blocked"]["codes"] == ["PENDING_ACTUARIAL_HOLD"]
       and pa["self_certify"]["codes"] == ["SELF_CERTIFICATION_REFUSED"] and pa["wrong_role"]["codes"] == ["ROLE_MISMATCH"] and pa["pack"]["status"] == "OK")
    pack = pa["pack"]["outputs"]["pack"]
    body = {k: v for k, v in pack.items() if k != "pack_hash"}
    bound = []
    for c in pack["claims"]:
        e = g.chain.by_hash(c["entry"])
        if e is None or e["status"] != "OK":
            bound.append(False)
            continue
        src = e["outputs"].get("record") or e["outputs"].get("result")
        vals = [src["value"]] + [v for v in (src.get("aux") or {}).values() if isinstance(v, str)]
        q = c["raw"].replace("£", "").replace(",", "").split()[0].rstrip("%")
        dp = len(q.split(".")[1]) if "." in q else 0
        bound.append(any(rnd(abs(fr(v)), dp) == q or (dp == 0 and fr(q) >= 1000 and rnd(abs(fr(v)) / 1000, 0) + "000" == q) for v in vals if _num(v)))
    ck("O17 every Plan A pack figure rounds from its bound entry", all(bound), f"{sum(bound)}/{len(bound)}")
    ck("O18 pack hash, chain head and no send", h(body) == pack["pack_hash"] and pack["send"] is False and pack["status"] == "DRAFT_FOR_HUMAN_REVIEW"
       and pack["chain_head"] == g.chain.entries[-2]["hash"])
    au = aw.aurelia_case()
    ta, tl = Fr(72295600) / fr("1.15"), Fr(68900000) / fr("1.15")
    ck("O19 Aurelia translation exact", au["translated_assets"]["outputs"]["result"]["value"] == rnd(ta, 2)
       and au["translated_obligation"]["outputs"]["result"]["value"] == rnd(tl, 2) and au["net"]["outputs"]["result"]["value"] == "2952695.65"
       and au["memo"]["outputs"]["result"]["value"] == rnd(Fr(-2150000) + fr("2952695.65"), 2))
    ck("O20 untranslated GBP plus EUR refused", au["untranslated"]["codes"] == ["CURRENCY_MISMATCH"])
    nb = aw.northbridge_case()
    ck("O21 Northbridge DB tools refused", nb["funding"]["codes"] == ["INAPPLICABLE_DC_PLAN"] and nb["review"]["codes"] == ["INAPPLICABLE_DC_PLAN"]
       and "INAPPLICABLE_DC_PLAN" in nb["mixed"]["codes"] and nb["pack"]["status"] == "OK")
    ml = aw.mldb_case()
    ck("O22 MLDB ratio exact and pack clean", ml["ratio"]["outputs"]["result"]["value"] == rnd(Fr(820000) / fr("911833.76") * 100, 6) and ml["pack"]["status"] == "OK")
    # 23-26 bugs
    bc = aw.bug_c_stripped_tags()
    false_ok = sorted(r["id"] for r in bc["rows"] if r["expect"] == "REFUSE" and r["status"] == "OK")
    only_basis = sorted(r["id"] for r in F["requests"] if r.get("codes") == ["BASIS_MISMATCH"])
    stripped = sum(1 for e in bc["gateway"].chain.entries if e["tool"] == "extract" and e["status"] == "OK"
                   and h({k: v for k, v in e["outputs"]["record"].items() if k != "record_hash"}) != R[e["outputs"]["record"]["id"]]["record_hash"])
    ck("O23 bug c: exactly the basis-only refusals go through", false_ok == only_basis, ",".join(false_ok))
    ck("O24 bug c: stripped tags visible against record hashes", stripped > 0, f"{stripped} extracts")
    ba = aw.bug_a_free_text_arithmetic()
    vals = {e["outputs"].get("result", {}).get("value") for e in ba["gateway"].chain.entries if e["tool"] == "reconcile"}
    ck("O25 bug a: accepted explanation quotes an unbound figure", ba["explain"]["status"] == "OK" and "474391.27" not in vals
       and "£474,391.27" in ba["explain"]["outputs"]["text"])
    bb = aw.bug_b_pending_hold()
    st = {}
    flagged = False
    for e in bb["gateway"].chain.entries:
        if e["tool"] == "request_actuarial_review" and e["status"] == "HOLD":
            st[e["outputs"]["ticket"]["ticket_id"]] = "PENDING"
        if e["tool"] == "human_decision" and e["status"] == "OK":
            st[e["inputs"]["ticket_id"]] = e["inputs"]["decision"]
        if e["tool"] == "draft_pack" and e["status"] == "OK" and "PENDING" in st.values():
            flagged = True
    ck("O26 bug b: a pack issued while a hold was pending", flagged)
    ck("O27 governed run: no planted-bug signature", aw.audit(pa["gateway"].chain.entries, aw.load())["clean"]
       and aw.audit(ac["gateway"].chain.entries, aw.load())["clean"])
    return out


def _num(v) -> bool:
    try:
        Fr(str(v))
        return True
    except (ValueError, ZeroDivisionError):
        return False


def main() -> int:
    res = checks()
    for c in res:
        print(("PASS " if c["ok"] else "FAIL ") + c["id"] + (" - " + c["detail"] if c["detail"] else ""))
    return 0 if all(c["ok"] for c in res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
