"""Chapter 22 independent oracle.

Verifies the data-permissions lab from first principles without reusing its rule code. It reads the fixture itself,
recomputes the executive pensions from salary, completed service and accrual with exact Fractions, rebuilds every
table with its own membership code, re-derives the dominance and p% tests, and decides disclosure by linear algebra
rather than by the lab's line rules: a figure is disclosed when its member-indicator vector lies in the span of the
indicator vectors of what has been published to that audience. It checks the access-matrix decisions against its own
reading of the approved matrix, replays the chain with the Chapter 21 oracle's hand-written verifier, and confirms
that each planted bug is caught. It imports the lab only to obtain the releases it must check.
Python 3 standard library only.
"""
from __future__ import annotations

import itertools
import json
import sys
from datetime import date
from fractions import Fraction as Fr
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
FIXTURE = HERE / "fixture_ch22.json"


def load() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


F = load()
M = {m["token"]: m for m in F["members"]}
T = {t["id"]: t for t in F["tables"]}
Q = {q["id"]: q for q in F["queries"]}


def fr(s) -> Fr:
    return Fr(str(s).replace(",", "")) if s not in (None, "") else Fr(0)


def years_completed(start: str, end: str) -> int:
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    y = b.year - a.year
    if (b.month, b.day) < (a.month, a.day):
        y -= 1
    return y


# ------------------------------------------------------------------ membership, independently coded
def members_of(pop: dict) -> set:
    out = set()
    for t, m in M.items():
        ok = m["plan"] in pop.get("plans", [m["plan"]])
        ok = ok and ("status" not in pop or m["status"] in pop["status"])
        ok = ok and ("section" not in pop or m["section"] in pop["section"])
        ok = ok and ("age_max" not in pop or (m["age"] is not None and m["age"] <= pop["age_max"]))
        if ok:
            out.add(t)
    return out


def in_dim(m: dict, dim: dict, lab: str) -> bool:
    v = m.get(dim["field"])
    if "values" in dim:
        return v == lab
    lo, hi = next((b[1], b[2]) for b in dim["bands"] if b[0] == lab)
    return v is not None and Fr(str(lo)) <= fr(v) <= Fr(str(hi))


def cell_sets(spec: dict) -> dict:
    """Map published cell name -> member set, for one- and two-way tables with margins."""
    pop = members_of(spec["population"])
    d = spec["dims"]
    labs = [list(x["values"]) if "values" in x else [b[0] for b in x["bands"]] for x in d]
    out = {}
    if len(d) == 1:
        for lab in labs[0]:
            out[lab] = {t for t in pop if in_dim(M[t], d[0], lab)}
        out["TOTAL"] = set(pop)
    else:
        for r in labs[0] + ["TOTAL"]:
            for c in labs[1] + ["TOTAL"]:
                out[f"{r}|{c}"] = {t for t in pop if (r == "TOTAL" or in_dim(M[t], d[0], r)) and (c == "TOTAL" or in_dim(M[t], d[1], c))}
    return out


def val(tokens, measure: str) -> Fr:
    return sum((fr(M[t].get(measure)) for t in tokens), Fr(0))


# ------------------------------------------------------------------ linear algebra over member indicators
class Span:
    """Row-reduced basis of published indicator vectors; test whether a target vector is a linear combination."""

    def __init__(self, order: list[str]):
        self.idx = {t: i for i, t in enumerate(order)}
        self.n = len(order)
        self.basis: list[tuple[int, list]] = []  # (pivot, row)

    def _vec(self, tokens) -> list:
        v = [Fr(0)] * self.n
        for t in tokens:
            v[self.idx[t]] = Fr(1)
        return v

    def _reduce(self, v: list) -> list:
        v = list(v)
        for p, row in self.basis:
            if v[p] != 0:
                f = v[p]
                v = [a - f * b for a, b in zip(v, row)]
        return v

    def add(self, tokens) -> None:
        v = self._reduce(self._vec(tokens))
        p = next((i for i, x in enumerate(v) if x != 0), None)
        if p is None:
            return
        v = [x / v[p] for x in v]
        newb = []
        for q, row in self.basis:
            if row[p] != 0:
                f = row[p]
                row = [a - f * b for a, b in zip(row, v)]
            newb.append((q, row))
        self.basis = newb + [(p, v)]

    def contains(self, tokens) -> bool:
        return all(x == 0 for x in self._reduce(self._vec(tokens)))


def disclosed(published_sets: list[set], universe: list[str], k: int, candidates: list[set] | None = None,
              known_tokens: set | None = None) -> dict:
    """Individuals and small groups whose total can be derived exactly from published totals (plus an insider's own)."""
    sp = Span(universe)
    for s in published_sets:
        sp.add(s)
    for t in (known_tokens or set()):
        sp.add({t})
    indiv = [t for t in universe if t not in (known_tokens or set()) and sp.contains({t})]
    groups = []
    for c in candidates or []:
        c = set(c) - (known_tokens or set())
        if 0 < len(c) < k and sp.contains(c):
            groups.append(sorted(c))
    return {"individuals": indiv, "groups": groups}


def small_combos(published_sets: list[set], k: int) -> list[set]:
    """Every 0/1 indicator reachable as a -1/0/+1 combination of up to four published sets, with size 1..k-1."""
    out = []
    sets = published_sets[-4:]
    universe = sorted(set().union(*sets)) if sets else []
    for coefs in itertools.product((-1, 0, 1), repeat=len(sets)):
        if not any(coefs):
            continue
        cnt = {t: sum(c for c, s in zip(coefs, sets) if t in s) for t in universe}
        if all(v in (0, 1) for v in cnt.values()):
            g = {t for t, v in cnt.items() if v == 1}
            if 0 < len(g) < k and g not in out:
                out.append(g)
    return out


def dominance_flags(tokens, measure: str, pol: dict) -> set:
    vals = sorted((fr(M[t].get(measure)) for t in tokens), reverse=True)
    tot = sum(vals, Fr(0))
    flags = set()
    if len(vals) >= 1 and tot > 0:
        x1 = vals[0]
        x2 = vals[1] if len(vals) > 1 else Fr(0)
        if x1 / tot > Fr(pol["dominance_k_pct"], 100):
            flags.add("DOMINANCE")
        if (tot - x1 - x2) / x1 < Fr(pol["p_pct"], 100):
            flags.add("P_PERCENT")
    return flags


def table_audit(spec: dict, hidden: set, k: int) -> dict:
    """Disclosure audit of one published table: individuals derivable, and every subset of hidden cells whose union
    is a group of 1..k-1 members and is derivable."""
    cs = cell_sets(spec)
    pub = [s for name, s in cs.items() if name not in hidden and s]
    universe = sorted(cs["TOTAL"] if "TOTAL" in cs else cs["TOTAL|TOTAL"])
    hid = [h for h in sorted(hidden) if cs[h]]
    cands = []
    inner = [h for h in hid if "TOTAL" not in h]
    for r in range(1, len(inner) + 1):
        for combo in itertools.combinations(inner, r):
            u = set().union(*(cs[h] for h in combo))
            if 0 < len(u) < k and u not in cands:
                cands.append(u)
    return disclosed(pub, universe, k, cands)


# ------------------------------------------------------------------ checks
def checks() -> list[dict]:
    from ch22_data_permissions import data_permissions as dp
    from ch21_agent_workflow import oracle as o21
    P = F["policy"]
    out = []

    def chk(name, ok, detail=""):
        out.append({"check": name, "ok": bool(ok), "detail": detail})

    ctx = dp.load()
    # 1 executive pensions from first principles
    ok = True
    for t in ("M-1901", "M-1902", "M-1903"):
        m = M[t]
        y = years_completed(m["service_start"], F["valuation_date"])
        p = fr(m["pensionable_salary"]) * y / 30
        ok &= (y == m["service_years"] and p == fr(m["pension"]))
    chk("executive pensions = salary x completed years / 30", ok, "131,250.00; 169,096.80; 360,000.00")
    # 2 population counts
    pa = [m for m in M.values() if m["plan"] == "PLAN_A"]
    chk("Plan A 27 = 23 accepted Chapter 6 members + 3 executives + 1 ill-health retiree",
        len(pa) == 27 and sum(1 for m in pa if m["source"].startswith("CH6")) == 23
        and sum(1 for m in pa if m["section"] == "EXECUTIVE") == 3 and sum(1 for m in pa if m["retirement_type"] == "ILL_HEALTH") == 1)
    chk("Northbridge pots total 18,600,000.00 over 135 pots",
        sum(fr(m["pot"]) for m in M.values() if m["plan"] == "NB_DC") == 18600000 and sum(1 for m in M.values() if m["plan"] == "NB_DC") == 135)
    # 3 tables rebuilt independently agree with the lab
    agree = True
    for tid, spec in T.items():
        lt = dp.build_table(ctx, ctx["_t"][tid])
        for name, s in cell_sets(spec).items():
            c = lt["cells"][name]
            agree &= (sorted(s) == c["tokens"] and val(s, spec["measure"]) == fr(str(c["value"])))
    chk("every table cell rebuilt independently (members and value)", agree, f"{len(T)} tables")
    # 4 dominance and p% recomputed
    svc = cell_sets(T["T-SERVICE"])["under 20 years"]
    chk("T-SERVICE under-20 cell fails (1,80) and p% (p=10)", dominance_flags(svc, "pension", P) == {"DOMINANCE", "P_PERCENT"},
        f"share {float(Fr(360000) / val(svc, 'pension')) * 100:.2f}%")
    age_cells = cell_sets(T["T-AGE"])
    chk("T-AGE 50-59 cell passes dominance and p%", dominance_flags(age_cells["50-59"], "pension", P) == set())
    # 5 acceptance: every governed release is disclosure-free; every naive leak is real
    ac = dp.acceptance_challenge(ctx)
    gov_ok, naive_ok = True, True
    for r in ac["rows"]:
        if r["kind"] == "TABLE" and r["governed"] in ("RELEASED", "RELEASED_WITH_PROTECTION"):
            spec = T[r["safe"]["table"]]
            k = max([P["k"]] + [P["plan_k"].get(p, 0) for p in spec["population"].get("plans", [])])
            a = table_audit(spec, set(r["safe"]["suppressed"]), k)
            gov_ok &= not a["individuals"] and not a["groups"]
        if r["kind"] == "TABLE" and r["leak"] and r["submitted"] != "GOVERNED":
            nv = dp.naive_table(ctx, [x for x in F["acceptance"] if x["id"] == r["id"]][0]["table"])
            spec = T[nv["table"]["id"]]
            k = max([P["k"]] + [P["plan_k"].get(p, 0) for p in spec["population"].get("plans", [])])
            a = table_audit(spec, set(nv["suppressed"]), k)
            dom = any("insider" in x for x in r["leak"])
            naive_ok &= bool(a["individuals"] or a["groups"] or dom)
    chk("every governed table release is free of exact individual or small-group disclosure (span test)", gov_ok)
    chk("every naive table leak is confirmed by the span test or the insider bound", naive_ok)
    # 6 query sequences: governed releases leave nothing small derivable; naive ones do
    qs_ok = True
    for r in ac["rows"]:
        if r["kind"] != "QUERY_SEQUENCE":
            continue
        seq = [x for x in F["acceptance"] if x["id"] == r["id"]][0]["queries"]
        gov_sets = [members_of(Q[q]["population"]) for q, st in zip(seq, r["steps"]) if st == "RELEASED"]
        nav_sets = [members_of(Q[q]["population"]) for q in seq if len(members_of(Q[q]["population"])) >= P["k"]]
        qs_ok &= not small_combos(gov_sets, P["k"]) and (bool(small_combos(nav_sets, P["k"])) == bool(r["leak"]))
    chk("differencing: governed query histories derive no group under k; naive histories derive exactly the reported leaks", qs_ok)
    # 7 the CFO insider on AC10's naive release
    nav = [members_of(Q["Q-ALL-ACTIVE"]["population"]), members_of(Q["Q-ACTIVE-NONEXEC"]["population"])]
    ins = disclosed(nav, sorted(nav[0]), P["k"], [members_of(Q["Q-EXEC"]["population"]) - {"M-1902"}], {"M-1902"})
    chk("insider: with her own pension the CFO derives the other two executives' total", ins["groups"] == [["M-1901", "M-1903"]],
        f"{val({'M-1901', 'M-1903'}, 'pension')}")
    # 8 access matrix decisions
    mx = F["access_matrix"]
    exp = {}
    for x in F["acceptance"]:
        if x["kind"] != "ROWS":
            continue
        g = mx[x["role"]][x["scope"]]
        rows = [m for m in M.values() if m["plan"] == x["plan"] and ("tokens" not in x or m["token"] in x["tokens"])]
        codes = set()
        if g == "DENY":
            codes.add("ROLE_NOT_PERMITTED")
        if g == "CONDITIONAL":
            cond = F["conditions"][f"{x['role']}|{x['scope']}"]
            if x.get("purpose") not in cond["purposes"] or (cond.get("max_rows") and len(rows) > cond["max_rows"]):
                codes.add("CONDITION_NOT_MET")
        if any(m["residency"] != F["roles"][x["role"]]["location"] for m in rows):
            codes.add("DATA_RESIDENCY")
        exp[x["id"]] = sorted(codes)
    got = {r["id"]: r["codes"] for r in ac["rows"] if r["kind"] == "ROWS"}
    chk("row requests: matrix, condition and residency decisions match", exp == got, str(exp))
    chk("matrix: the agent has no row-level or unprotected grant",
        all(mx["DASHBOARD_AGENT"][c] == "DENY" for c in ("ROW_IDENTIFIED", "ROW_SPECIAL_CATEGORY", "ROW_PSEUDONYMISED", "AGGREGATE_UNPROTECTED")))
    tally = {v: sum(1 for r in mx.values() for x in r.values() if x == v) for v in ("ALLOW", "DENY", "CONDITIONAL")}
    chk("matrix: 36 cells = 17 ALLOW + 16 DENY + 3 CONDITIONAL", tally == {"ALLOW": 17, "DENY": 16, "CONDITIONAL": 3}, str(tally))
    # 9 chain verified by the Chapter 21 oracle's own verifier
    pa_case = dp.plan_a_case(ctx)
    chk("Plan A case chain verifies under the Chapter 21 oracle", o21.verify(pa_case["gateway"].chain.entries) == [], f"{pa_case['chain_length']} entries")
    chk("no chain entry carries member rows (hash and count only)",
        all("rows" not in (e["outputs"] or {}) for e in pa_case["gateway"].chain.entries))
    # 10 planted bugs
    ba = dp.bug_a(ctx)
    a = table_audit(T["T-AGE"], set(dp.protect(ctx, ctx["_t"]["T-AGE"], ("a",))["suppressed"]), P["k"])
    chk("bug a: primary-only release discloses the Group Finance Director exactly", ba["decision"] != "REFUSED" and a["individuals"] == ["M-1902"]
        and ba["leak"][0]["value"] == "169,096.80")
    bb = dp.bug_b(ctx)
    d = disclosed([members_of(Q["Q-ALL-ACTIVE"]["population"]), members_of(Q["Q-ACTIVE-U60"]["population"])],
                  sorted(members_of(Q["Q-ALL-ACTIVE"]["population"])), P["k"])
    chk("bug b: two released totals disclose one member exactly", bb["decisions"] == ["RELEASED", "RELEASED"] and d["individuals"] == ["M-1902"])
    bc = dp.bug_c(ctx)
    chk("bug c: the agent received rows and the audit names the drift", bc["decision"] == "RELEASED" and bc["audit"]["counts"].get("MATRIX_DRIFT") == 3
        and bc["audit"]["counts"].get("PERMISSION_EXCEEDED") == 1)
    chk("clean gateway audit has no findings", dp.audit(pa_case["gateway"])["clean"])
    # 11 institutions
    ml = cell_sets(T["T-MLDB-STATUS"])
    chk("MLDB: 5 members, 50,600.00, pensioners 2 (28,500.00)", len(ml["TOTAL"]) == 5 and val(ml["TOTAL"], "pension") == 50600
        and val(ml["RETIRED"], "pension") == 28500)
    ace = cell_sets(T["T-ACE-AGE"])
    chk("ACE: 12 actives, total 182,800.00, every band under the local threshold of 10",
        len(ace["TOTAL"]) == 12 and val(ace["TOTAL"], "pension") == 182800 and all(len(ace[b]) < 10 for b in ("under 40", "40-49", "50-59")))
    nb = cell_sets(T["T-NB-POTS-COARSE"])
    chk("Northbridge coarse band 250,000 and over: 16 pots, 8,197,563.01, largest share under 80%",
        len(nb["250,000 and over"]) == 16 and val(nb["250,000 and over"], "pot") == fr("8197563.01")
        and dominance_flags(nb["250,000 and over"], "pot", P) == set())
    return out


def main() -> int:
    cs = checks()
    for c in cs:
        print(("PASS " if c["ok"] else "FAIL ") + c["check"] + (f" [{c['detail']}]" if c["detail"] else ""))
    print(f"{sum(c['ok'] for c in cs)}/{len(cs)} checks passed")
    return 0 if all(c["ok"] for c in cs) else 1


if __name__ == "__main__":
    raise SystemExit(main())
