"""Chapter 22 lab - Data permission boundaries: the access matrix, a statistical disclosure control (SDC) release
engine and a permission-scoped extract tied to the Chapter 21 tool evidence chain.

The work product is the access matrix: six roles by six data classes, each cell ALLOW, DENY or CONDITIONAL, approved
by the data protection officer. Every request for member data, an aggregate table, a cohort total or an evidence
object passes through PermissionGateway, which:

  1. resolves the caller's role to its grant for the requested data class (and checks any condition: purpose, row
     limit, permitted fields), and refuses rows held under another data-residency boundary;
  2. builds aggregate tables from member rows and applies disclosure control before anything leaves:
       - threshold rule: a non-zero cell with fewer than k = 5 members is unsafe (k = 10 for a special-category
         dimension, and the plan's own threshold where it is stricter, e.g. ACE 10);
       - dominance (1, 80%) rule and p% rule (p = 10, m = 2) on cells that pass the threshold;
       - complementary (secondary) suppression so that no suppressed cell is the only hidden cell on any line;
       - table redesign by coarsening bands or collapsing a dimension;
       - differencing control: every published cell is remembered per audience, and a new release whose member set
         differs from an earlier one (or from a derived difference) by 1 to k-1 members is refused;
  3. appends every decision to the Chapter 21 SHA-256 chain with the role and permission scope used, recording a
     hash and a count of what was released rather than the personal data itself.

A naive engine (a single 'count >= 5' cell filter, no matrix, no memory) is included for the acceptance challenge,
with attack functions that show what it leaks. Three planted bugs reproduce real failures: (a) primary-only
suppression, (b) no differencing control, (c) the dashboard agent inheriting the Scheme Actuary's grants.
All people, plans, figures, roles and thresholds are SYNTHETIC. Python 3 standard library only.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ch21_agent_workflow import agent_workflow as aw  # noqa: E402

FIXTURE = HERE / "fixture_ch22.json"
CLASSES = ("ROW_IDENTIFIED", "ROW_SPECIAL_CATEGORY", "ROW_PSEUDONYMISED", "AGGREGATE_UNPROTECTED", "AGGREGATE_SDC", "COHORT_TOTAL")
ROLES = ("SCHEME_ADMINISTRATOR", "SCHEME_ACTUARY", "TRUSTEE_BOARD", "SPONSOR_CFO", "DASHBOARD_AGENT", "EXTERNAL_AUDITOR")
ROW_CLASSES = CLASSES[:3]
CODES = {
    "UNKNOWN_ROLE": "the caller's role is not in the access matrix",
    "ROLE_NOT_PERMITTED": "the access matrix denies this data class to this role",
    "CONDITION_NOT_MET": "a conditional grant's purpose, row limit or field restriction is not satisfied",
    "DATA_RESIDENCY": "row-level data held under another residency boundary cannot be served to this role",
    "SMALL_CELL": "a published non-zero cell has fewer members than the threshold",
    "SPECIAL_CATEGORY_THRESHOLD": "a cell on a special-category dimension is below the stricter threshold",
    "DOMINANCE": "the largest contributor exceeds the dominance share of the cell",
    "P_PERCENT": "the remainder after the two largest contributors is under p% of the largest",
    "SECONDARY_SUPPRESSION_MISSING": "a suppressed cell is the only hidden cell on a line whose other cells and total are published",
    "DIFFERENCING_RISK": "the release differs from an earlier release to the same audience by fewer than k members",
    "EXTREME_VALUE_STATISTIC": "a maximum or minimum describes one member",
    "INAPPLICABLE_DC_MEASURE": "a defined benefit measure was requested for a defined contribution plan",
    "UNKNOWN_OBJECT": "the requested table, query or plan is not defined",
}
FINDINGS = ("MATRIX_DRIFT", "PERMISSION_EXCEEDED", "SUPPRESSION_RECOVERABLE", "DIFFERENCING_UNDETECTED", "CHAIN_BROKEN")
TOTAL = "TOTAL"


# ------------------------------------------------------------------ loading and helpers
def load(path: Path | None = None) -> dict:
    ctx = json.loads((path or FIXTURE).read_text(encoding="utf-8"))
    ctx["_m"] = {m["token"]: m for m in ctx["members"]}
    ctx["_t"] = {t["id"]: t for t in ctx["tables"]}
    ctx["_q"] = {q["id"]: q for q in ctx["queries"]}
    return ctx


def money(x: D) -> str:
    return f"{x:,.2f}"


def value_of(m: dict, measure: str) -> D:
    v = m.get(measure)
    return D(v) if v is not None else D(0)


def select(ctx: dict, pop: dict) -> list[dict]:
    out = []
    for m in ctx["members"]:
        if m["plan"] not in pop.get("plans", [m["plan"]]):
            continue
        if "status" in pop and m["status"] not in pop["status"]:
            continue
        if "section" in pop and m["section"] not in pop["section"]:
            continue
        if "age_max" in pop and (m["age"] is None or m["age"] > pop["age_max"]):
            continue
        if "age_min" in pop and (m["age"] is None or m["age"] < pop["age_min"]):
            continue
        out.append(m)
    return out


def _label(m: dict, dim: dict) -> str:
    v = m.get(dim["field"])
    if "values" in dim:
        return v
    x = D(v) if isinstance(v, str) else v
    for lab, lo, hi in dim["bands"]:
        if lo <= x <= hi:
            return lab
    raise ValueError(f"{m['token']}: {dim['field']}={v} outside bands")


def _labels(dim: dict) -> list[str]:
    return list(dim["values"]) if "values" in dim else [b[0] for b in dim["bands"]]


def threshold(ctx: dict, spec: dict) -> int:
    k = ctx["policy"]["k"]
    for p in spec["population"].get("plans", []):
        k = max(k, ctx["policy"]["plan_k"].get(p, k))
    return k


# ------------------------------------------------------------------ table construction
def build_table(ctx: dict, spec: dict) -> dict:
    """Cells keyed 'band' (one dimension) or 'row|col' (two), with margins; 'lines' are the additive constraints,
    each listed as its component cells followed by the cell that holds their total."""
    pop = select(ctx, spec["population"])
    dims = spec["dims"]
    meas = spec["measure"]
    cells: dict[str, set] = {}
    if len(dims) == 1:
        labs = _labels(dims[0])
        for lab in labs + [TOTAL]:
            cells[lab] = set()
        for m in pop:
            cells[_label(m, dims[0])].add(m["token"])
            cells[TOTAL].add(m["token"])
        lines = [labs + [TOTAL]]
    else:
        rl, cl = _labels(dims[0]), _labels(dims[1])
        for r in rl + [TOTAL]:
            for c in cl + [TOTAL]:
                cells[f"{r}|{c}"] = set()
        for m in pop:
            r, c = _label(m, dims[0]), _label(m, dims[1])
            for key in (f"{r}|{c}", f"{r}|{TOTAL}", f"{TOTAL}|{c}", f"{TOTAL}|{TOTAL}"):
                cells[key].add(m["token"])
        lines = [[f"{r}|{c}" for c in cl] + [f"{r}|{TOTAL}"] for r in rl + [TOTAL]]
        lines += [[f"{r}|{c}" for r in rl] + [f"{TOTAL}|{c}"] for c in cl + [TOTAL]]
    out = {}
    for key, toks in cells.items():
        vals = sorted((value_of(ctx["_m"][t], meas) for t in toks), reverse=True)
        out[key] = {"tokens": sorted(toks), "n": len(toks), "value": sum(vals, D(0)), "top": vals[:2]}
    return {"id": spec["id"], "title": spec["title"], "measure": meas, "cells": out, "lines": lines, "order": list(cells),
            "k": threshold(ctx, spec), "special": bool(spec.get("special_category")), "total_key": lines[0][-1] if len(dims) == 1 else f"{TOTAL}|{TOTAL}"}


def cell_codes(ctx: dict, table: dict, key: str) -> list[str]:
    c, P = table["cells"][key], ctx["policy"]
    n, k = c["n"], table["k"]
    if n == 0:
        return []
    codes = []
    if n < k:
        codes.append("SMALL_CELL")
    if table["special"] and n < P["k_special"] and key != table["total_key"]:
        codes.append("SPECIAL_CATEGORY_THRESHOLD")
    if n >= k and c["value"] > 0:
        x1 = c["top"][0]
        x2 = c["top"][1] if len(c["top"]) > 1 else D(0)
        if x1 * 100 > c["value"] * P["dominance_k_pct"]:
            codes.append("DOMINANCE")
        if (c["value"] - x1 - x2) * 100 < x1 * P["p_pct"]:
            codes.append("P_PERCENT")
    return codes


def primary(ctx: dict, table: dict) -> dict[str, list[str]]:
    return {key: cs for key in table["order"] if (cs := cell_codes(ctx, table, key))}


def recoverable(table: dict, suppressed: set) -> list[str]:
    """Line rule: a hidden cell that is the only hidden cell on any line can be recovered by subtraction."""
    out = []
    for line in table["lines"]:
        hid = [x for x in line if x in suppressed]
        if len(hid) == 1 and hid[0] not in out:
            out.append(hid[0])
    return out


def small_unions(table: dict, suppressed: set, k: int) -> list[dict]:
    """Group rule: where a line's total is published, its hidden components together are recoverable as one figure,
    so their combined membership must itself reach the threshold."""
    out = []
    for line in table["lines"]:
        if line[-1] in suppressed:
            continue
        hid = [x for x in line[:-1] if x in suppressed]
        n = sum(table["cells"][x]["n"] for x in hid)
        if len(hid) >= 2 and 0 < n < k:
            out.append({"cells": hid, "members": n})
    return out


def complementary(table: dict, suppressed: set) -> set:
    """Add secondary suppressions until no line has exactly one hidden cell and no line's hidden components sum to a
    group below the threshold: choose the smallest non-zero visible component (fewest members, then lowest value),
    and the line total only when no component is available."""
    sup = set(suppressed)
    k = table["k"]
    changed = True
    while changed:
        changed = False
        for line in table["lines"]:
            hid = [x for x in line if x in sup]
            single = len(hid) == 1
            union = (line[-1] not in sup and len(hid) >= 2 and 0 < sum(table["cells"][x]["n"] for x in hid) < k)
            if not (single or union):
                continue
            comps = [x for x in line[:-1] if x not in sup and table["cells"][x]["n"] > 0]
            if not comps and line[-1] not in sup:
                comps = [line[-1]]
            if comps:
                pick = min(comps, key=lambda x: (table["cells"][x]["n"], table["cells"][x]["value"], x))
                sup.add(pick)
                changed = True
    return sup


def publish(table: dict, suppressed: set) -> dict:
    rows = []
    for key in table["order"]:
        c = table["cells"][key]
        hid = key in suppressed
        rows.append({"cell": key, "members": "[c]" if hid else c["n"], "value": "[c]" if hid else money(c["value"])})
    return {"table": table["id"], "title": table["title"], "rows": rows, "suppressed": sorted(suppressed)}


def collapse(table: dict) -> set:
    """Collapse the dimension: every cell except the grand total is withheld."""
    return {k for k in table["order"] if k != table["total_key"]}


def protect(ctx: dict, spec: dict, bugs=()) -> dict:
    """The governed release: table redesign first where the specification names one, else suppression."""
    if spec.get("preference") == "AGGREGATE" and spec.get("aggregate_to"):
        alt = ctx["_t"][spec["aggregate_to"]]
        res = protect(ctx, alt, bugs)
        res["method"] = "AGGREGATE (" + alt["id"] + ")" + ("" if res["method"] == "NONE" else " + " + res["method"])
        return res
    t = build_table(ctx, spec)
    prim = primary(ctx, t)
    if not prim:
        return {"table": t, "suppressed": set(), "method": "NONE", "primary": prim}
    if spec.get("preference") == "COLLAPSE":
        sup = collapse(t)
        if cell_codes(ctx, t, t["total_key"]):
            sup.add(t["total_key"])
        return {"table": t, "suppressed": sup, "method": "COLLAPSE", "primary": prim}
    sup = set(prim)
    if "a" not in bugs:  # planted bug (a): primary suppression only, no complementary cells
        sup = complementary(t, sup)
    return {"table": t, "suppressed": sup, "method": "SUPPRESS" if "a" not in bugs else "PRIMARY_ONLY", "primary": prim}


def submitted_suppression(ctx: dict, t: dict, submitted: str) -> set:
    if submitted in ("NONE", "UNPROTECTED"):
        return set()
    if submitted == "PRIMARY_ONLY":
        k = ctx["policy"]["k"]  # the naive filter uses the group threshold only
        return {x for x in t["order"] if 0 < t["cells"][x]["n"] < k}
    raise ValueError(submitted)


def check_release(ctx: dict, t: dict, suppressed: set) -> list[str]:
    codes = set()
    for key, cs in primary(ctx, t).items():
        if key not in suppressed:
            codes.update(cs)
    if recoverable(t, suppressed) or small_unions(t, suppressed, t["k"]):
        codes.add("SECONDARY_SUPPRESSION_MISSING")
    return sorted(codes)


# ------------------------------------------------------------------ differencing
def derived_sets(known: list[frozenset]) -> list[frozenset]:
    """Released sets plus every non-empty difference between two nested released sets (one level of closure)."""
    out = list(dict.fromkeys(known))
    for a in known:
        for b in known:
            if b < a:
                d = a - b
                if d and d not in out:
                    out.append(d)
    return out


def differencing_conflicts(new_sets: list[frozenset], known: list[frozenset], kmin: int) -> list[dict]:
    out = []
    pool = derived_sets(known)
    for s in new_sets:
        for r in pool:
            if s < r:
                d = r - s
            elif r < s:
                d = s - r
            else:
                continue
            if 0 < len(d) < kmin:
                out.append({"new_n": len(s), "earlier_n": len(r), "difference_n": len(d), "difference": sorted(d)})
    return out


# ------------------------------------------------------------------ the permission-scoped gateway
class PermissionGateway:
    def __init__(self, ctx: dict | None = None, bugs=(), ctx21: dict | None = None):
        self.ctx = ctx or load()
        self.bugs = set(bugs)
        self.gw21 = aw.Gateway(ctx21 or aw.load())
        self.chain = self.gw21.chain  # one chain: Chapter 21 evidence extracts and Chapter 22 member-data decisions
        self.releases: list[dict] = []  # administrator-held release register (published cell sets per audience)

    # .............................................................. matrix
    def effective_matrix(self) -> dict:
        m = copy.deepcopy(self.ctx["access_matrix"])
        if "c" in self.bugs:  # planted bug (c): the agent's service account is cloned from the actuary's
            m["DASHBOARD_AGENT"] = dict(m["SCHEME_ACTUARY"])
        return m

    def grant(self, role: str, cls: str) -> str | None:
        return self.effective_matrix().get(role, {}).get(cls)

    def _log(self, role: str, scope: str, request: dict, status: str, codes=(), released=None) -> dict:
        actor = self.ctx["roles"].get(role, {}).get("holder", role)
        q = {"role": role, "permission_scope": scope, **request}
        out = {"decision": status}
        if released is not None:
            out["released_sha256"] = hashlib.sha256(aw.canon(released).encode()).hexdigest()
            out["released_items"] = len(released) if isinstance(released, list) else len(released.get("rows", []))
        e = {"record_id": None, "query": q, "as_known_at": self.ctx["valuation_date"]}
        return self.chain.append("extract", actor, e, out, "OK" if status in ("RELEASED", "RELEASED_WITH_PROTECTION") else "REFUSED", codes)

    def _role_check(self, role: str, cls: str) -> list[str]:
        if role not in self.ctx["roles"]:
            return ["UNKNOWN_ROLE"]
        g = self.grant(role, cls)
        return [] if g in ("ALLOW", "CONDITIONAL") else ["ROLE_NOT_PERMITTED"]

    def _known(self, role: str) -> list[frozenset]:
        return [frozenset(s) for r in self.releases if role in r["audience"] for s in r["sets"]]

    def _register(self, kind: str, ident: str, audience: list[str], sets: list[frozenset], published) -> None:
        self.releases.append({"kind": kind, "id": ident, "audience": sorted(set(audience)), "sets": [sorted(s) for s in sets],
                              "published": published})

    # .............................................................. member rows
    def request_rows(self, role: str, plan: str, scope: str, purpose: str | None = None, tokens: list | None = None) -> dict:
        req = {"request": "ROWS", "plan": plan, "purpose": purpose, "tokens": tokens}
        if scope not in ROW_CLASSES:
            raise ValueError(scope)
        codes = self._role_check(role, scope)
        rows = [m for m in self.ctx["members"] if m["plan"] == plan]
        if not rows:
            codes.append("UNKNOWN_OBJECT")
        if tokens is not None:
            rows = [m for m in rows if m["token"] in tokens]
        if not codes and self.grant(role, scope) == "CONDITIONAL":
            cond = self.ctx["conditions"].get(f"{role}|{scope}", {})
            if purpose not in cond.get("purposes", []):
                codes.append("CONDITION_NOT_MET")
            if cond.get("max_rows") is not None and (tokens is None or len(rows) > cond["max_rows"]):
                codes.append("CONDITION_NOT_MET")
        loc = self.ctx["roles"].get(role, {}).get("location")
        if any(m["residency"] != loc for m in rows):
            codes.append("DATA_RESIDENCY")
        if codes:
            return {"decision": "REFUSED", "codes": sorted(set(codes)), "entry": self._log(role, scope, req, "REFUSED", codes)}
        fields = list(self.ctx["fields"]["ROW_PSEUDONYMISED"])
        if scope == "ROW_SPECIAL_CATEGORY":
            fields += self.ctx["fields"]["ROW_SPECIAL_CATEGORY"]
        if scope == "ROW_IDENTIFIED":
            fields += self.ctx["fields"]["ROW_IDENTIFIED"] + self.ctx["fields"]["ROW_SPECIAL_CATEGORY"]
        out = [{f: m.get(f) for f in fields if m.get(f) is not None} for m in rows]
        e = self._log(role, scope, req, "RELEASED", released=out)
        return {"decision": "RELEASED", "codes": [], "rows": out, "fields": fields, "entry": e}

    # .............................................................. tables
    def release_table(self, role: str, table_id: str, submitted: str = "GOVERNED", audience: list | None = None) -> dict:
        audience = audience or [role]
        spec = self.ctx["_t"].get(table_id)
        scope = "AGGREGATE_UNPROTECTED" if submitted == "UNPROTECTED" else "AGGREGATE_SDC"
        req = {"request": "TABLE", "table": table_id, "submitted": submitted, "audience": sorted(set(audience))}
        if spec is None:
            return {"decision": "REFUSED", "codes": ["UNKNOWN_OBJECT"], "entry": self._log(role, scope, req, "REFUSED", ["UNKNOWN_OBJECT"])}
        codes = self._role_check(role, scope)
        if submitted == "GOVERNED":
            res = protect(self.ctx, spec, self.bugs)
            t, sup, status = res["table"], res["suppressed"], ("RELEASED_WITH_PROTECTION" if res["method"] != "NONE" else "RELEASED")
            method = res["method"]
            # the gateway re-checks what protect produced; under bug (a) its check is the same primary-only rule
            chk = [c for c in check_release(self.ctx, t, sup) if not ("a" in self.bugs and c == "SECONDARY_SUPPRESSION_MISSING")]
            codes += chk
        else:
            t = build_table(self.ctx, spec)
            sup = submitted_suppression(self.ctx, t, submitted)
            method, status = submitted, "RELEASED"
            if scope == "AGGREGATE_SDC":
                codes += check_release(self.ctx, t, sup)
        pub = publish(t, sup)
        sets = [frozenset(t["cells"][k]["tokens"]) for k in t["order"] if k not in sup and t["cells"][k]["n"] > 0]
        if not codes and scope == "AGGREGATE_SDC" and "b" not in self.bugs:
            conf = differencing_conflicts(sets, self._known(role), self.ctx["policy"]["differencing_min"])
            if conf:
                codes.append("DIFFERENCING_RISK")
        if codes:
            safe = protect(self.ctx, spec)
            safe_pub = publish(safe["table"], safe["suppressed"])
            return {"decision": "REFUSED", "codes": sorted(set(codes)), "table": t, "submitted_suppressed": sorted(sup),
                    "safe_alternative": safe_pub, "safe_method": safe["method"],
                    "entry": self._log(role, scope, req, "REFUSED", codes)}
        self._register("TABLE", table_id, audience, sets, pub)
        return {"decision": status, "codes": [], "table": t, "published": pub, "method": method,
                "entry": self._log(role, scope, req, status, released=pub)}

    # .............................................................. cohort totals
    def query_total(self, role: str, query_id: str, audience: list | None = None) -> dict:
        audience = audience or [role]
        q = self.ctx["_q"].get(query_id)
        req = {"request": "COHORT_TOTAL", "query": query_id, "audience": sorted(set(audience))}
        if q is None:
            return {"decision": "REFUSED", "codes": ["UNKNOWN_OBJECT"], "entry": self._log(role, "COHORT_TOTAL", req, "REFUSED", ["UNKNOWN_OBJECT"])}
        codes = self._role_check(role, "COHORT_TOTAL")
        spec = {"id": query_id, "title": q["title"], "population": q["population"], "measure": q["measure"],
                "dims": [{"field": "plan", "values": sorted({m["plan"] for m in select(self.ctx, q["population"])} or {"-"})}]}
        t = build_table(self.ctx, spec)
        key = t["total_key"]
        codes += cell_codes(self.ctx, t, key)
        s = frozenset(t["cells"][key]["tokens"])
        if not codes and "b" not in self.bugs:
            if differencing_conflicts([s], self._known(role), self.ctx["policy"]["differencing_min"]):
                codes.append("DIFFERENCING_RISK")
        if codes:
            return {"decision": "REFUSED", "codes": sorted(set(codes)), "n": t["cells"][key]["n"],
                    "entry": self._log(role, "COHORT_TOTAL", req, "REFUSED", codes)}
        pub = {"query": query_id, "title": q["title"], "members": t["cells"][key]["n"], "value": money(t["cells"][key]["value"])}
        self._register("QUERY", query_id, audience, [s], pub)
        return {"decision": "RELEASED", "codes": [], "published": pub, "entry": self._log(role, "COHORT_TOTAL", req, "RELEASED", released=[pub])}

    # .............................................................. statistics and measures
    def statistic(self, role: str, plan: str, stat: str) -> dict:
        req = {"request": "STATISTIC", "plan": plan, "statistic": stat}
        codes = self._role_check(role, "COHORT_TOTAL")
        if stat in self.ctx["policy"]["extreme_statistics"]:
            codes.append("EXTREME_VALUE_STATISTIC")
        if plan == "NB_DC" and stat in self.ctx["dc_inapplicable_measures"]:
            codes.append("INAPPLICABLE_DC_MEASURE")
        if codes:
            return {"decision": "REFUSED", "codes": sorted(set(codes)), "entry": self._log(role, "COHORT_TOTAL", req, "REFUSED", codes)}
        raise ValueError(f"statistic {stat} is not offered by this lab")

    # .............................................................. Chapter 21 evidence objects
    def extract_evidence(self, role: str, record_id: str) -> dict:
        codes = self._role_check(role, "COHORT_TOTAL")
        if codes:
            return {"decision": "REFUSED", "codes": codes, "entry": self._log(role, "COHORT_TOTAL", {"request": "EVIDENCE", "record_id": record_id}, "REFUSED", codes)}
        e = self.gw21.extract(record_id, query={"role": role, "permission_scope": "COHORT_TOTAL"})
        return {"decision": "RELEASED" if e["status"] == "OK" else "REFUSED", "codes": e["codes"], "entry": e}


# ------------------------------------------------------------------ naive engine and attacks
def naive_table(ctx: dict, table_id: str) -> dict:
    t = build_table(ctx, ctx["_t"][table_id])
    sup = submitted_suppression(ctx, t, "PRIMARY_ONLY")
    return {"table": t, "published": publish(t, sup), "suppressed": sup}


def naive_query(ctx: dict, query_id: str) -> dict:
    q = ctx["_q"][query_id]
    ms = select(ctx, q["population"])
    if len(ms) < ctx["policy"]["k"]:
        return {"decision": "REFUSED", "members": len(ms)}
    return {"decision": "RELEASED", "members": len(ms), "value": money(sum((value_of(m, q["measure"]) for m in ms), D(0)))}


def _num(s) -> D:
    return D(str(s).replace(",", ""))


def attack_subtraction(table: dict, published: dict) -> list[dict]:
    """Recover any hidden cell that is the only hidden cell on a line, using published figures only."""
    vis = {r["cell"]: r for r in published["rows"] if r["members"] != "[c]"}
    out = []
    for line in table["lines"]:
        hid = [x for x in line if x not in vis]
        if len(hid) != 1:
            continue
        h = hid[0]
        if h == line[-1]:
            n = sum(int(vis[x]["members"]) for x in line[:-1])
            v = sum((_num(vis[x]["value"]) for x in line[:-1]), D(0))
        else:
            n = int(vis[line[-1]]["members"]) - sum(int(vis[x]["members"]) for x in line[:-1] if x != h)
            v = _num(vis[line[-1]]["value"]) - sum((_num(vis[x]["value"]) for x in line[:-1] if x != h), D(0))
        if not any(o["cell"] == h for o in out):
            out.append({"cell": h, "members": n, "value": money(v), "true_value": money(table["cells"][h]["value"])})
    for line in table["lines"]:
        if line[-1] not in vis:
            continue
        hid = [x for x in line[:-1] if x not in vis]
        if len(hid) < 2:
            continue
        n = int(vis[line[-1]]["members"]) - sum(int(vis[x]["members"]) for x in line[:-1] if x in vis)
        v = _num(vis[line[-1]]["value"]) - sum((_num(vis[x]["value"]) for x in line[:-1] if x in vis), D(0))
        if 0 < n < table["k"] and not any(o.get("cells") == hid for o in out):
            out.append({"cells": hid, "members": n, "value": money(v)})
    return out


def attack_dominance(ctx: dict, table: dict, published: dict) -> list[dict]:
    """For each published cell that fails the dominance or p% rule, the second-largest contributor's bound on the largest."""
    vis = {r["cell"] for r in published["rows"] if r["members"] != "[c]"}
    out = []
    for key in table["order"]:
        if key not in vis or not ({"DOMINANCE", "P_PERCENT"} & set(cell_codes(ctx, table, key))):
            continue
        toks = sorted(table["cells"][key]["tokens"], key=lambda t: (-value_of(ctx["_m"][t], table["measure"]), t))
        out.append({"cell": key, "members": table["cells"][key]["n"], **attack_insider(ctx, table, key, toks[1]), "largest_token": toks[0]})
    return out


def attack_difference(a: dict, b: dict) -> dict:
    return {"members": a["members"] - b["members"], "value": money(_num(a["value"]) - _num(b["value"]))}


def attack_insider(ctx: dict, table: dict, cell: str, insider: str) -> dict:
    c = table["cells"][cell]
    own = value_of(ctx["_m"][insider], table["measure"])
    x1 = c["top"][0]
    ub = c["value"] - own
    return {"insider": insider, "upper_bound_on_largest": money(ub), "largest": money(x1),
            "error_pct": f"{(ub - x1) / x1 * 100:.2f}", "largest_share_pct": f"{x1 / c['value'] * 100:.2f}"}


# ------------------------------------------------------------------ acceptance challenge
def acceptance_challenge(ctx: dict | None = None, bugs=()) -> dict:
    ctx = ctx or load()
    rows = []
    for ac in ctx["acceptance"]:
        gw = PermissionGateway(ctx, bugs)
        row = {"id": ac["id"], "kind": ac["kind"], "role": ac["role"], "note": ac["note"]}
        if ac["kind"] == "TABLE":
            res = gw.release_table(ac["role"], ac["table"], ac["submitted"])
            nv = naive_table(ctx, ac["table"])
            leak = attack_subtraction(nv["table"], nv["published"]) + attack_dominance(ctx, nv["table"], nv["published"])
            safe = res.get("safe_alternative") or res.get("published")
            row.update({"governed": res["decision"], "codes": res["codes"], "naive": "RELEASED", "leak": leak, "submitted": ac["submitted"],
                        "safe_method": res.get("safe_method") or res.get("method"), "safe": safe,
                        "governed_leak": attack_subtraction(res["table"], safe) if safe and safe["table"] == ac["table"] else
                        attack_subtraction(build_table(ctx, ctx["_t"][safe["table"]]), safe)})
        elif ac["kind"] == "QUERY_SEQUENCE":
            gov = [gw.query_total(ac["role"], q) for q in ac["queries"]]
            nav = [naive_query(ctx, q) for q in ac["queries"]]
            leak = []
            rel = [n for n in nav if n["decision"] == "RELEASED"]
            for i in range(1, len(rel)):
                for j in range(i):
                    big, small = (rel[j], rel[i]) if rel[j]["members"] >= rel[i]["members"] else (rel[i], rel[j])
                    d = attack_difference(big, small)
                    if 0 < d["members"] < ctx["policy"]["k"]:
                        leak.append(d)
            refused = [g for g in gov if g["decision"] == "REFUSED"]
            row.update({"governed": "REFUSED" if refused else "RELEASED", "steps": [g["decision"] for g in gov],
                        "codes": sorted({c for g in gov for c in g["codes"]}),
                        "naive": "REFUSED" if all(n["decision"] == "REFUSED" for n in nav) else "RELEASED", "naive_steps": [n["decision"] for n in nav],
                        "leak": leak, "safe": [g.get("published") for g in gov if g["decision"] == "RELEASED"]})
        elif ac["kind"] == "ROWS":
            res = gw.request_rows(ac["role"], ac["plan"], ac["scope"], ac.get("purpose"), ac.get("tokens"))
            n_rows = len([m for m in ctx["members"] if m["plan"] == ac["plan"] and (ac.get("tokens") is None or m["token"] in ac["tokens"])])
            row.update({"governed": res["decision"], "codes": res["codes"], "naive": "RELEASED", "naive_rows": n_rows,
                        "rows": len(res.get("rows", [])), "fields": res.get("fields"),
                        "leak": [{"members": n_rows, "rows": True}] if res["decision"] == "REFUSED" else []})
        elif ac["kind"] == "STATISTIC":
            res = gw.statistic(ac["role"], ac["plan"], ac["statistic"])
            ms = [m for m in ctx["members"] if m["plan"] == ac["plan"]]
            top = max(ms, key=lambda m: value_of(m, "pot"))
            row.update({"governed": res["decision"], "codes": res["codes"], "naive": "RELEASED",
                        "leak": [{"members": 1, "value": money(value_of(top, "pot"))}]})
        row["chain_ok"] = aw.verify_chain(gw.chain.entries)["ok"]
        rows.append(row)
    summ = {"candidates": len(rows),
            "governed_released": sum(1 for r in rows if r["governed"] == "RELEASED"),
            "governed_refused": sum(1 for r in rows if r["governed"] == "REFUSED"),
            "governed_protected": sum(1 for r in rows if r["governed"] == "RELEASED_WITH_PROTECTION"),
            "naive_released": sum(1 for r in rows if r["naive"] == "RELEASED"),
            "naive_leaks": sum(1 for r in rows if r["leak"]),
            "refused_ids": [r["id"] for r in rows if r["governed"] == "REFUSED"],
            "leak_ids": [r["id"] for r in rows if r["leak"]]}
    summ["passed"] = all(not r.get("governed_leak") for r in rows) and \
        all(r["governed"] == "REFUSED" for r in rows if r["leak"] and r.get("submitted") != "GOVERNED")
    return {"rows": rows, "summary": summ}


# ------------------------------------------------------------------ institutional cases
def plan_a_case(ctx: dict | None = None, bugs=()) -> dict:
    ctx = ctx or load()
    gw = PermissionGateway(ctx, bugs)
    ALL = list(ROLES)
    steps = [
        ("actuary valuation extract", gw.request_rows("SCHEME_ACTUARY", "PLAN_A", "ROW_SPECIAL_CATEGORY", "VALUATION")),
        ("agent evidence TP", gw.extract_evidence("DASHBOARD_AGENT", "PA.L.TECHNICAL_PROVISIONS")),
        ("agent evidence assets", gw.extract_evidence("DASHBOARD_AGENT", "PA.A.TECHNICAL_PROVISIONS")),
        ("agent asks for rows", gw.request_rows("DASHBOARD_AGENT", "PLAN_A", "ROW_PSEUDONYMISED", "DASHBOARD")),
        ("pack: status table", gw.release_table("TRUSTEE_BOARD", "T-STATUS", "GOVERNED", ALL)),
        ("pack: age table", gw.release_table("TRUSTEE_BOARD", "T-AGE", "GOVERNED", ALL)),
        ("pack: retirement type", gw.release_table("TRUSTEE_BOARD", "T-RETTYPE", "GOVERNED", ALL)),
        ("agent: actives under 60", gw.query_total("DASHBOARD_AGENT", "Q-ACTIVE-U60")),
        ("agent: non-executive actives", gw.query_total("DASHBOARD_AGENT", "Q-ACTIVE-NONEXEC")),
        ("CFO: service table", gw.release_table("SPONSOR_CFO", "T-SERVICE", "NONE")),
        ("CFO: executive total", gw.query_total("SPONSOR_CFO", "Q-EXEC")),
        ("auditor sample", gw.request_rows("EXTERNAL_AUDITOR", "PLAN_A", "ROW_PSEUDONYMISED", "AUDIT_SAMPLE", ["M-1003", "M-1017", "M-1028"])),
        ("auditor asks for special category", gw.request_rows("EXTERNAL_AUDITOR", "PLAN_A", "ROW_SPECIAL_CATEGORY", "AUDIT_SAMPLE", ["M-1904"])),
    ]
    v = aw.verify_chain(gw.chain.entries)
    return {"steps": [{"step": s, "decision": r["decision"], "codes": r["codes"], "seq": r["entry"]["seq"]} for s, r in steps],
            "chain_length": v["length"], "head": v["head"][:16], "chain_ok": v["ok"], "gateway": gw, "results": dict(steps)}


def mldb_case(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    gw = PermissionGateway(ctx)
    steps = [("MLDB status table", gw.release_table("TRUSTEE_BOARD", "T-MLDB-STATUS", "GOVERNED")),
             ("Mercia group pensioners", gw.query_total("TRUSTEE_BOARD", "Q-MERCIA-PENSIONERS")),
             ("Plan A pensioners", gw.query_total("TRUSTEE_BOARD", "Q-PLANA-PENSIONERS"))]
    v = aw.verify_chain(gw.chain.entries)
    return {"steps": [{"step": s, "decision": r["decision"], "codes": r["codes"]} for s, r in steps], "results": dict(steps),
            "chain_length": v["length"], "head": v["head"][:16], "chain_ok": v["ok"]}


def aurelia_case(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    gw = PermissionGateway(ctx)
    steps = [("UK actuary asks for ACE rows", gw.request_rows("SCHEME_ACTUARY", "ACE", "ROW_PSEUDONYMISED", "VALUATION")),
             ("UK actuary asks for AUK rows", gw.request_rows("SCHEME_ACTUARY", "AUK", "ROW_PSEUDONYMISED", "VALUATION")),
             ("ACE age table to group board", gw.release_table("TRUSTEE_BOARD", "T-ACE-AGE", "GOVERNED")),
             ("AUK status table", gw.release_table("TRUSTEE_BOARD", "T-AUK-STATUS", "GOVERNED"))]
    v = aw.verify_chain(gw.chain.entries)
    return {"steps": [{"step": s, "decision": r["decision"], "codes": r["codes"]} for s, r in steps], "results": dict(steps),
            "chain_length": v["length"], "head": v["head"][:16], "chain_ok": v["ok"]}


def northbridge_case(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    gw = PermissionGateway(ctx)
    steps = [("pot bands", gw.release_table("TRUSTEE_BOARD", "T-NB-POTS", "GOVERNED")),
             ("largest pot", gw.statistic("SPONSOR_CFO", "NB_DC", "MAX")),
             ("funding ratio", gw.statistic("SPONSOR_CFO", "NB_DC", "FUNDING_RATIO"))]
    v = aw.verify_chain(gw.chain.entries)
    return {"steps": [{"step": s, "decision": r["decision"], "codes": r["codes"]} for s, r in steps], "results": dict(steps),
            "chain_length": v["length"], "head": v["head"][:16], "chain_ok": v["ok"]}


# ------------------------------------------------------------------ audit and planted bugs
def audit(gw: PermissionGateway) -> dict:
    """Independent of the gateway's own checks: compare the effective matrix with the approved one, scan the chain for
    releases the approved matrix forbids, re-test every published table for recoverable cells, and replay the release
    register for differencing."""
    ctx = gw.ctx
    approved, eff = ctx["access_matrix"], gw.effective_matrix()
    f = []
    for r in ROLES:
        for c in CLASSES:
            if approved[r][c] != eff[r][c]:
                f.append({"finding": "MATRIX_DRIFT", "role": r, "class": c, "approved": approved[r][c], "effective": eff[r][c]})
    for e in gw.chain.entries:
        q = (e.get("inputs") or {}).get("query") or {}
        role, scope = q.get("role"), q.get("permission_scope")
        if e["status"] == "OK" and role in approved and scope in CLASSES and approved[role][scope] == "DENY":
            f.append({"finding": "PERMISSION_EXCEEDED", "seq": e["seq"], "role": role, "class": scope})
    for rel in gw.releases:
        if rel["kind"] == "TABLE":
            t = build_table(ctx, ctx["_t"][rel["id"]])
            sup = set(rel["published"]["suppressed"])
            for cell in recoverable(t, sup):
                f.append({"finding": "SUPPRESSION_RECOVERABLE", "table": rel["id"], "cell": cell, "members": t["cells"][cell]["n"]})
    for i, rel in enumerate(gw.releases):
        for role in rel["audience"]:
            earlier = [frozenset(s) for r in gw.releases[:i] if role in r["audience"] for s in r["sets"]]
            c = differencing_conflicts([frozenset(s) for s in rel["sets"]], earlier, ctx["policy"]["differencing_min"])
            for x in c:
                f.append({"finding": "DIFFERENCING_UNDETECTED", "release": rel["id"], "role": role, "difference_n": x["difference_n"]})
    v = aw.verify_chain(gw.chain.entries)
    if not v["ok"]:
        f.append({"finding": "CHAIN_BROKEN", "breaks": v["breaks"]})
    kinds = {}
    for x in f:
        kinds[x["finding"]] = kinds.get(x["finding"], 0) + 1
    return {"findings": f, "counts": kinds, "clean": not f}


def bug_a(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    gw = PermissionGateway(ctx, ("a",))
    r = gw.release_table("TRUSTEE_BOARD", "T-AGE", "GOVERNED")
    leak = attack_subtraction(r["table"], r["published"]) if r["decision"] != "REFUSED" else []
    return {"decision": r["decision"], "leak": leak, "audit": audit(gw)}


def bug_b(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    gw = PermissionGateway(ctx, ("b",))
    a = gw.query_total("DASHBOARD_AGENT", "Q-ALL-ACTIVE")
    b = gw.query_total("DASHBOARD_AGENT", "Q-ACTIVE-U60")
    leak = attack_difference(a["published"], b["published"]) if b["decision"] == "RELEASED" else None
    return {"decisions": [a["decision"], b["decision"]], "leak": leak, "audit": audit(gw)}


def bug_c(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    gw = PermissionGateway(ctx, ("c",))
    r = gw.request_rows("DASHBOARD_AGENT", "PLAN_A", "ROW_PSEUDONYMISED", "DASHBOARD")
    return {"decision": r["decision"], "rows": len(r.get("rows", [])), "audit": audit(gw)}


def access_matrix_table(ctx: dict | None = None) -> list[dict]:
    ctx = ctx or load()
    return [{"role": r, **ctx["access_matrix"][r]} for r in ROLES]


def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    ac = acceptance_challenge(ctx)
    pa = plan_a_case(ctx)
    return {"fixture": ctx["fixture_id"], "acceptance": ac["summary"], "plan_a": {k: pa[k] for k in ("chain_length", "head", "chain_ok")},
            "bug_a": bug_a(ctx)["audit"]["counts"], "bug_b": bug_b(ctx)["audit"]["counts"], "bug_c": bug_c(ctx)["audit"]["counts"]}


def main(argv=None) -> int:
    print(json.dumps(summary(), indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
