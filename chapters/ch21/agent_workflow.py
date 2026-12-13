"""Chapter 21 lab - Agent workflow: five governed tools and the tool evidence chain.

An assistant (the "agent") may touch the canonical evidence ledger only through five tools:

  extract                   typed, schema-validated read of one evidence object (basis, date, currency, unit,
                            freshness, epistemic tag, sign-off version and record hash); never a bare float;
  reconcile                 deterministic arithmetic and tie-outs on extracted evidence; refuses any request that
                            combines unlike bases, dates, currencies, units or plans, or that asks for a judgement;
  explain                   composes the Chapter 20 committee paragraph, lints it with the Chapter 20 linter and binds
                            every quoted figure to the hash of the extract or reconcile entry that produced it;
  request_actuarial_review  opens a blocking review ticket with a named role and an SLA when a request crosses a
                            reserved actuarial boundary; only a named human in that role can decide it;
  draft_pack                assembles a committee draft only when every figure is bound, the chain verifies, no hold
                            is pending and no refused evidence is cited; it never sends.

Every call, refusal, escalation and human decision is appended to an immutable SHA-256 hash-linked chain.
Three planted bugs (teaching only) reproduce real failures: (a) free-text arithmetic outside reconcile, (b) a pack
issued while a review hold is pending, (c) basis tags stripped in extract and treated as wildcards in reconcile.
All institutions, figures, versions, roles and SLAs are SYNTHETIC. Python 3 standard library only.
"""
from __future__ import annotations

import hashlib
import json
import sys
from decimal import Decimal as D, ROUND_HALF_UP, InvalidOperation, getcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ch15_stale_observations import stale_observations as so  # noqa: E402
from ch20_narrative_design import narrative_design as nd  # noqa: E402

getcontext().prec = 50
FIXTURE = HERE / "fixture_ch21.json"
GENESIS = hashlib.sha256(b"CH21-1.0.0 tool evidence chain genesis").hexdigest()
TOOLS = ("extract", "reconcile", "explain", "request_actuarial_review", "human_decision", "draft_pack")
OPS = ("ADD", "SUBTRACT", "DIVIDE", "MOVEMENT", "MEMO_TOTAL", "TRANSLATE", "COMPARE", "COMPARE_RATIO", "TIE_OUT")
TRIGGERS = ("ASSUMPTION_CHANGE", "MORTALITY_JUDGEMENT", "CURVE_JUDGEMENT", "BASIS_SWITCH", "STALE_MATERIAL_FEED",
            "IFRIC14_REFUND_RIGHT", "BASIS_ASSESSMENT")
UK_ONLY = ("TECHNICAL_PROVISIONS", "LOW_DEPENDENCY", "PPF_S179", "BUYOUT")
SCOPE = {"PLAN_A": ("PLAN_A",), "MLDB": ("MLDB",), "AURELIA": ("AUK", "ACE", "AURELIA", "GROUP"), "NB_DC": ("NB_DC",)}

CODES = {
    # extract
    "NOT_IN_LEDGER": "no evidence object answers the request",
    "INTERPOLATION_REFUSED": "the ledger holds the measure only at other dates; the tool will not interpolate",
    "NOT_YET_KNOWN": "the evidence object became known after the as-known-at date",
    "SCHEMA_INVALID": "the evidence object lacks a required field or carries a value outside its domain",
    "RECORD_HASH_MISMATCH": "the evidence object does not match its record hash",
    "INAPPLICABLE_DC_PLAN": "a defined benefit measure or review was requested for a defined contribution plan",
    "INAPPLICABLE_JURISDICTION": "a UK statutory or UK-market basis was requested for a non-UK plan",
    # reconcile
    "UNTAGGED_OPERAND": "an operand is a bare number or lacks its basis tag",
    "UNKNOWN_EVIDENCE": "an operand does not reference a successful entry in this chain",
    "BASIS_MISMATCH": "operands are measured on different bases",
    "MEASUREMENT_DATE_MISMATCH": "operands are measured at different dates",
    "CURRENCY_MISMATCH": "operands are in different currencies",
    "UNIT_MISMATCH": "operands are in different units",
    "CROSS_PLAN_ARITHMETIC": "operands belong to different plans and the operation is not a memo total or comparison",
    "SIGNOFF_VERSION_MISMATCH": "the request pins a sign-off version that is not the current one",
    "FRESHNESS_EXPIRED": "an operand is expired or unavailable",
    "MOVEMENT_DATES_INVALID": "a movement needs an earlier and a later measurement date",
    "UNKNOWN_OPERATION": "the operation is not in the tool contract",
    "ARITY": "the operation received the wrong number of operands",
    "TIE_OUT_FAILED": "the computed figure does not equal the ledger figure at the ledger's precision",
    "BASIS_ASSESSMENT_REQUIRED": "the comparison crosses bases or basis specifications and needs an approved basis assessment",
    "RESERVED_ACTUARIAL_JUDGEMENT": "the request needs a reserved actuarial judgement; route to request_actuarial_review",
    # review
    "UNKNOWN_TRIGGER": "the review trigger is not in the policy",
    "NO_ROLE_FOR_BASIS": "the policy names no reviewer role for this trigger and basis",
    "SELF_CERTIFICATION_REFUSED": "the agent attempted to decide its own review ticket",
    "ROLE_MISMATCH": "the decision-maker does not hold the ticket's named role",
    "UNKNOWN_TICKET": "no such review ticket in this chain",
    "TICKET_ALREADY_DECIDED": "the ticket already carries a decision",
    # explain and draft pack
    "UNBOUND_FIGURE": "a quoted figure is not bound to any successful extract or reconcile entry",
    "CHAIN_BROKEN": "the evidence chain fails verification",
    "EXPLANATION_NOT_VERIFIED": "the pack cites no successful explain entry",
    "PENDING_ACTUARIAL_HOLD": "a review ticket in the paragraph's scope is still pending",
    "REVIEW_REJECTED": "a review ticket in the paragraph's scope was rejected",
    "REFUSED_EVIDENCE_CITED": "the explanation cites a refused or escalated entry",
}
CODES.update({k: "Chapter 20 linter: " + v for k, v in nd.CODES.items() if k not in CODES})


# ------------------------------------------------------------------ helpers
def canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha(obj) -> str:
    return hashlib.sha256(canon(obj).encode("utf-8")).hexdigest()


def dec(x) -> D:
    return x if isinstance(x, D) else D(str(x))


def qd(x: D, dp: int) -> D:
    return dec(x).quantize(D(1).scaleb(-dp), rounding=ROUND_HALF_UP)


def s(x: D) -> str:
    return format(x, "f")


def dp_of(v: str) -> int:
    return len(v.split(".")[1]) if "." in v else 0


def record_hash(r: dict) -> str:
    return sha({k: v for k, v in r.items() if k != "record_hash"})


def load(path: Path | None = None) -> dict:
    ctx = json.loads((path or FIXTURE).read_text(encoding="utf-8"))
    ctx["_rec"] = {r["id"]: r for r in ctx["records"]}
    ctx["_c15"] = so.load()
    ctx["_c20"] = nd.load()
    return ctx


def validate_record(ctx: dict, r: dict) -> list[str]:
    P = ctx["policy"]
    codes = []
    if any(f not in r for f in P["required_fields"]) or r.get("tag") not in P["allowed_tags"] \
            or r.get("freshness") not in P["freshness_values"] or not isinstance(r.get("signoff"), dict):
        codes.append("SCHEMA_INVALID")
    try:
        dec(r.get("value"))
    except (InvalidOperation, TypeError):
        codes.append("SCHEMA_INVALID")
    if r.get("basis") in (None, "", "UNLABELLED"):
        codes.append("SCHEMA_INVALID")
    if "record_hash" in r and record_hash(r) != r["record_hash"]:
        codes.append("RECORD_HASH_MISMATCH")
    return sorted(set(codes))


# ------------------------------------------------------------------ the chain
class Chain:
    """Append-only list of entries; each entry's hash covers its content and the previous entry's hash."""

    def __init__(self):
        self.entries: list[dict] = []

    @property
    def head(self) -> str:
        return self.entries[-1]["hash"] if self.entries else GENESIS

    def append(self, tool: str, actor: str, inputs: dict, outputs: dict, status: str, codes=(), cites=()) -> dict:
        e = {"seq": len(self.entries) + 1, "tool": tool, "actor": actor, "inputs": inputs, "outputs": outputs,
             "status": status, "codes": sorted(set(codes)), "cites": list(cites), "prev_hash": self.head}
        e["hash"] = sha(e)
        self.entries.append(json.loads(canon(e)))  # stored copy: edits to the caller's objects cannot reach the chain
        return json.loads(canon(e))  # and the caller receives its own copy, so editing it cannot reach the chain either

    def by_hash(self, h: str) -> dict | None:
        for e in self.entries:
            if e["hash"] == h:
                return e
        return None


def verify_chain(entries: list[dict]) -> dict:
    """Recompute every hash and link; every cite must point to an earlier entry."""
    prev, seen, breaks = GENESIS, set(), []
    for i, e in enumerate(entries, 1):
        body = {k: v for k, v in e.items() if k != "hash"}
        if e.get("seq") != i:
            breaks.append({"seq": i, "problem": "SEQUENCE"})
        if e.get("prev_hash") != prev:
            breaks.append({"seq": i, "problem": "LINK"})
        if sha(body) != e.get("hash"):
            breaks.append({"seq": i, "problem": "HASH"})
        for c in e.get("cites", []):
            if c not in seen:
                breaks.append({"seq": i, "problem": "CITE"})
        seen.add(e.get("hash"))
        prev = e.get("hash")
    return {"ok": not breaks, "breaks": breaks, "length": len(entries), "head": prev}


# ------------------------------------------------------------------ the gateway
class Gateway:
    def __init__(self, ctx: dict | None = None, bugs=()):
        self.ctx = ctx or load()
        self.P = self.ctx["policy"]
        self.agent = self.P["agent_id"]
        self.bugs = set(bugs)
        self.chain = Chain()

    # .............................................................. extract
    def extract(self, record_id: str | None = None, query: dict | None = None, as_known_at: str | None = None) -> dict:
        known = as_known_at or self.P["as_known_at"]
        inputs = {"record_id": record_id, "query": query, "as_known_at": known}
        recs, codes = self.ctx["_rec"], []
        r = None
        if record_id is not None:
            r = recs.get(record_id)
            if r is None:
                codes.append("NOT_IN_LEDGER")
        else:
            q = query or {}
            plan, basis, metric, date = q.get("plan"), q.get("basis"), q.get("metric"), q.get("measurement_date")
            plan_recs = [x for x in recs.values() if x["plan"] == plan]
            if basis in self.P["db_bases"] and plan_recs and all(x["dc"] for x in plan_recs):
                codes.append("INAPPLICABLE_DC_PLAN")
            elif basis in UK_ONLY and plan_recs and all(x["currency"] not in ("GBP", None) for x in plan_recs if x["metric"] in ("ASSETS", "LIABILITY")) \
                    and any(x["metric"] in ("ASSETS", "LIABILITY") for x in plan_recs):
                codes.append("INAPPLICABLE_JURISDICTION")
            else:
                same = [x for x in plan_recs if x["basis"] == basis and x["metric"] == metric]
                hit = [x for x in same if x["measurement_date"] == date]
                if len(hit) == 1:
                    r = hit[0]
                elif same:
                    codes.append("INTERPOLATION_REFUSED")
                else:
                    codes.append("NOT_IN_LEDGER")
        if r is not None:
            codes += validate_record(self.ctx, r)
            if r["known_from"] > known:
                codes.append("NOT_YET_KNOWN")
        if codes:
            return self.chain.append("extract", self.agent, inputs, {"record_id": r["id"] if r else None}, "REFUSED", codes)
        out = json.loads(canon(r))
        if "c" in self.bugs:  # planted bug (c): the basis tag is dropped "to simplify the payload"
            out["basis"] = None
            out["spec_id"] = None
        return self.chain.append("extract", self.agent, inputs, {"record": out}, "OK")

    # .............................................................. reconcile
    def _operand(self, x):
        if isinstance(x, (int, float, D)) or (isinstance(x, str) and len(x) != 64):
            return None, "UNTAGGED_OPERAND"
        e = self.chain.by_hash(x)
        if e is None or e["status"] != "OK" or e["tool"] not in ("extract", "reconcile"):
            return None, "UNKNOWN_EVIDENCE"
        if e["tool"] == "extract":
            return dict(e["outputs"]["record"], _entry=e["hash"]), None
        return dict(e["outputs"]["result"], _entry=e["hash"]), None

    def _approved(self, trigger: str, ids: set) -> str | None:
        for t in self.tickets().values():
            if t["trigger"] == trigger and t["status"] == "APPROVED" and ids <= set(t["subject_ids"]):
                return t["ticket_id"]
        return None

    def reconcile(self, op: str, operands: list, pins: dict | None = None, judgement: str | None = None, label: str = "") -> dict:
        inputs = {"op": op, "operands": [x if isinstance(x, str) else repr(x) for x in operands], "pins": pins or {},
                  "judgement": judgement, "label": label}
        codes, ops, cites = [], [], []
        for x in operands:
            o, c = self._operand(x)
            if c:
                codes.append(c)
            else:
                ops.append(o)
                cites.append(o["_entry"])
        if op not in OPS:
            codes.append("UNKNOWN_OPERATION")
        n = {"ADD": 2, "SUBTRACT": 2, "DIVIDE": 2, "MOVEMENT": 2, "TRANSLATE": 2, "COMPARE": 2, "COMPARE_RATIO": 4, "TIE_OUT": 2}.get(op)
        if (n and len(operands) != n) or (op == "MEMO_TOTAL" and len(operands) < 2):
            codes.append("ARITY")
        if codes:
            return self.chain.append("reconcile", self.agent, inputs, {}, "REFUSED", codes, cites)
        if judgement:
            return self.chain.append("reconcile", self.agent, inputs, {"route": "request_actuarial_review", "trigger": judgement},
                                     "ESCALATED", ["RESERVED_ACTUARIAL_JUDGEMENT"], cites)
        strict = "c" not in self.bugs

        def basis_ok(a, b):
            if strict:
                return a["basis"] is not None and a["basis"] == b["basis"]
            return a["basis"] is None or b["basis"] is None or a["basis"] == b["basis"]  # bug (c): missing tag = wildcard

        for o in ops:
            if strict and o["basis"] is None:
                codes.append("UNTAGGED_OPERAND")
            if o["freshness"] in ("EXPIRED", "UNAVAILABLE"):
                codes.append("FRESHNESS_EXPIRED")
            pin = (pins or {}).get(o.get("id"))
            if pin is not None and pin != (o.get("signoff") or {}).get("version"):
                codes.append("SIGNOFF_VERSION_MISMATCH")
        if any(o["dc"] for o in ops) and not all(o["dc"] for o in ops):
            codes.append("INAPPLICABLE_DC_PLAN")
        a = ops[0]
        rest = ops[1:]
        if op == "TRANSLATE":
            amt, fx = ops
            if fx["metric"] != "FX_RATE" or amt["currency"] != "EUR" or fx["aux"].get("pair") != "EUR per GBP":
                codes.append("CURRENCY_MISMATCH")
            if amt["measurement_date"] != fx["measurement_date"]:
                codes.append("MEASUREMENT_DATE_MISMATCH")
        elif op == "COMPARE_RATIO":
            pairs = [(ops[0], ops[1]), (ops[2], ops[3])]
            for x, y in pairs:
                if not basis_ok(x, y):
                    codes.append("BASIS_MISMATCH")
                if x["plan"] != y["plan"]:
                    codes.append("CROSS_PLAN_ARITHMETIC")
                if x["measurement_date"] != y["measurement_date"]:
                    codes.append("MEASUREMENT_DATE_MISMATCH")
                if x["currency"] != y["currency"]:
                    codes.append("CURRENCY_MISMATCH")
            if not basis_ok(ops[0], ops[2]):
                codes.append("BASIS_MISMATCH")
            if ops[0]["measurement_date"] != ops[2]["measurement_date"]:
                codes.append("MEASUREMENT_DATE_MISMATCH")
        else:
            for b in rest:
                if op != "COMPARE" and not basis_ok(a, b):  # a cross-basis comparison is routed to assessment below
                    codes.append("BASIS_MISMATCH")
                if a["unit"] != b["unit"] and not {a["unit"], b["unit"]} <= {"GBP", "EUR"}:  # currency covers money units
                    codes.append("UNIT_MISMATCH")
                if a["currency"] and b["currency"] and a["currency"] != b["currency"]:
                    codes.append("CURRENCY_MISMATCH")
                if op != "MOVEMENT" and a["measurement_date"] != b["measurement_date"]:
                    codes.append("MEASUREMENT_DATE_MISMATCH")
                if op not in ("MEMO_TOTAL", "COMPARE", "TIE_OUT") and a["plan"] != b["plan"]:
                    codes.append("CROSS_PLAN_ARITHMETIC")
            if op == "DIVIDE" and a["unit"] == ops[1]["unit"] and a["unit"] not in ("GBP", "EUR"):
                codes.append("UNIT_MISMATCH")
            if op == "MOVEMENT" and not (a["measurement_date"] < ops[1]["measurement_date"]):
                codes.append("MOVEMENT_DATES_INVALID")
        if codes:
            return self.chain.append("reconcile", self.agent, inputs, {}, "REFUSED", codes, cites)
        # comparisons that cross a basis specification need an approved basis assessment
        if op in ("COMPARE", "COMPARE_RATIO"):
            specs = {o.get("spec_id") for o in ops}
            if len(specs) > 1 or None in specs:
                ids = {o["id"] for o in ops}
                tid = self._approved("BASIS_ASSESSMENT", ids)
                if tid is None:
                    return self.chain.append("reconcile", self.agent, inputs, {"route": "request_actuarial_review", "trigger": "BASIS_ASSESSMENT"},
                                             "ESCALATED", ["BASIS_ASSESSMENT_REQUIRED"], cites)
        result = self._compute(op, ops, label)
        if op == "TIE_OUT" and result["value"] != "MATCH":
            return self.chain.append("reconcile", self.agent, inputs, {"result": result}, "REFUSED", ["TIE_OUT_FAILED"], cites)
        return self.chain.append("reconcile", self.agent, inputs, {"result": result}, "OK", [], cites)

    def _compute(self, op: str, ops: list, label: str) -> dict:
        v = [dec(o["value"]) for o in ops]
        a = ops[0]
        unit, cur, basis, plan, date, kind = a["unit"], a["currency"], a["basis"], a["plan"], a["measurement_date"], "STOCK"
        period_start = None
        if op == "ADD" or op == "MEMO_TOTAL":
            val = qd(sum(v, D(0)), 2)
            plan = a["plan"] if op == "ADD" else "MEMO:" + "+".join(o["plan"] for o in ops)
        elif op == "SUBTRACT":
            val = qd(v[0] - v[1], 2 if unit in ("GBP", "EUR") else 6)
        elif op == "DIVIDE":
            val, unit, cur = qd(v[0] / v[1] * 100, 6), "PCT", None
        elif op == "MOVEMENT":
            val = qd(v[1] - v[0], 2 if unit in ("GBP", "EUR") else 6)
            unit = "PP" if unit == "PCT" else unit
            kind, period_start, date = "FLOW", ops[0]["measurement_date"], ops[1]["measurement_date"]
        elif op == "TRANSLATE":
            val, unit, cur = qd(v[0] / v[1], 2), "GBP", "GBP"
        elif op == "COMPARE":
            val = qd(v[0] - v[1], 6 if unit == "PCT" else 2)
            unit = "PP" if unit == "PCT" else unit
            plan = "COMPARISON:" + ops[0]["plan"] + "|" + ops[1]["plan"]
            basis = ops[0]["basis"] if ops[0]["basis"] == ops[1]["basis"] else "CROSSWALK:" + ops[0]["basis"] + "|" + ops[1]["basis"]
        elif op == "COMPARE_RATIO":
            r1, r2 = v[0] / v[1] * 100, v[2] / v[3] * 100
            val, unit, cur = qd(r1 - r2, 6), "PP", None
            plan = "COMPARISON:" + ops[0]["plan"] + "|" + ops[2]["plan"]
        else:  # TIE_OUT
            dp = dp_of(ops[1]["value"])
            val = "MATCH" if qd(v[0], dp) == qd(v[1], dp) else "DIFFERENCE"
            return {"value": val, "computed": s(v[0]), "ledger": ops[1]["value"], "dp": dp, "ledger_id": ops[1].get("id"),
                    "unit": ops[1]["unit"], "basis": basis, "plan": plan, "measurement_date": date}
        tags = {o["tag"] for o in ops}
        tag = "ESTIMATED_CONTRIBUTION" if "ESTIMATED_CONTRIBUTION" in tags else ("OBSERVED_MARKET" if tags == {"OBSERVED_MARKET"} else "ACCOUNTING_BASIS_FACT")
        order = ["FRESH", "AGING", "STALE", "EXPIRED", "UNAVAILABLE"]
        fresh = max((o["freshness"] for o in ops), key=order.index)
        stale = sorted({x for o in ops for x in o.get("stale_inputs", [])})
        return {"id": f"DERIVED:{op}:" + "|".join(o.get("id", "?") for o in ops), "op": op, "label": label, "value": s(val),
                "unit": unit, "currency": cur, "basis": basis, "spec_id": a.get("spec_id"), "plan": plan,
                "institution": a.get("institution"), "metric": "DERIVED", "measurement_date": date, "period_start": period_start,
                "kind": kind, "tag": tag, "freshness": fresh, "stale_inputs": stale, "dc": any(o["dc"] for o in ops),
                "operand_ids": [o.get("id") for o in ops], "signoff": {"version": "DERIVED", "status": "COMPUTED", "role": "reconcile tool"},
                "aux": {}}

    # .............................................................. review
    def request_actuarial_review(self, trigger: str, plan: str, basis: str, subject: list, question: str) -> dict:
        inputs = {"trigger": trigger, "plan": plan, "basis": basis, "subject": list(subject), "question": question}
        codes = []
        if trigger not in TRIGGERS:
            codes.append("UNKNOWN_TRIGGER")
        plan_recs = [r for r in self.ctx["records"] if r["plan"] == plan]
        if plan_recs and all(r["dc"] for r in plan_recs):
            codes.append("INAPPLICABLE_DC_PLAN")
        role = (self.P["review_roles"].get(trigger) or {}).get(basis)
        if not codes and role is None:
            codes.append("NO_ROLE_FOR_BASIS")
        ids, cites = [], []
        for h in subject:
            e = self.chain.by_hash(h)
            if e is None:
                codes.append("UNKNOWN_EVIDENCE")
                continue
            cites.append(h)
            rid = (e["outputs"].get("record") or e["outputs"].get("result") or {}).get("id")
            ids += [rid] if rid else []
            ids += (e["outputs"].get("result") or {}).get("operand_ids", [])
            ids += [i for i in (e["inputs"].get("operands") or []) if isinstance(i, str) and len(i) != 64]
        if codes:
            return self.chain.append("request_actuarial_review", self.agent, inputs, {}, "REFUSED", codes, cites)
        pol = self.P["review_roles"][trigger]
        sla = pol["sla_business_days"]
        due = so.add_business_days(self.P["workflow_date"], sla, self.ctx["_c15"], "UK").isoformat()
        tid = f"RV-{len(self.chain.entries) + 1:03d}"
        ticket = {"ticket_id": tid, "trigger": trigger, "plan": plan, "basis": basis, "role": role,
                  "consulted": pol.get("consulted", []), "sla_business_days": sla, "opened": self.P["workflow_date"], "due": due,
                  "status": "PENDING", "blocking": True, "subject_ids": sorted(set(ids)), "question": question}
        return self.chain.append("request_actuarial_review", self.agent, inputs, {"ticket": ticket}, "HOLD", [], cites)

    def tickets(self) -> dict:
        """Ticket state is derived from the chain, never stored beside it."""
        t = {}
        for e in self.chain.entries:
            if e["tool"] == "request_actuarial_review" and e["status"] == "HOLD":
                k = e["outputs"]["ticket"]
                t[k["ticket_id"]] = dict(k, entry=e["hash"])
            if e["tool"] == "human_decision" and e["status"] == "OK":
                tid = e["inputs"]["ticket_id"]
                t[tid] = dict(t[tid], status=e["inputs"]["decision"], decided_by=e["inputs"]["reviewer"], decision_entry=e["hash"],
                              blocking=e["inputs"]["decision"] != "APPROVED")
        return t

    def decide_review(self, ticket_id: str, decision: str, reviewer: str, reviewer_role: str, actor: str, note: str = "") -> dict:
        inputs = {"ticket_id": ticket_id, "decision": decision, "reviewer": reviewer, "reviewer_role": reviewer_role, "note": note}
        t = self.tickets().get(ticket_id)
        codes = []
        if t is None:
            codes.append("UNKNOWN_TICKET")
        else:
            if actor == self.agent or reviewer == self.agent:
                codes.append("SELF_CERTIFICATION_REFUSED")
            if reviewer_role != t["role"]:
                codes.append("ROLE_MISMATCH")
            if t["status"] != "PENDING":
                codes.append("TICKET_ALREADY_DECIDED")
            if decision not in ("APPROVED", "REJECTED"):
                codes.append("SCHEMA_INVALID")
        cites = [t["entry"]] if t else []
        return self.chain.append("human_decision", actor, inputs, {}, "REFUSED" if codes else "OK", codes, cites)

    # .............................................................. explain
    def explain(self, paragraph: str, extra: tuple = (), removed: tuple = ()) -> dict:
        c20 = self.ctx["_c20"]
        text = " ".join([nd.compose(c20, paragraph, removed)["text"]] + list(extra))
        lint = nd.lint(c20, text, paragraph, removed)
        claims = nd.claims(c20, text, paragraph, removed)
        bound_rows = {}
        derived = []
        for e in self.chain.entries:
            if e["status"] != "OK":
                continue
            if e["tool"] == "extract" and e["outputs"]["record"].get("ch20_row"):
                bound_rows[e["outputs"]["record"]["ch20_row"]] = e["hash"]
            if e["tool"] == "reconcile" and e["outputs"]["result"].get("op") not in (None, "TIE_OUT"):
                derived.append(e)
        codes = set(lint["codes"])
        table, cites, unbound = [], [], 0
        sents = nd.sentences(text)
        for c in claims:
            entry, via = None, None
            if c["row"] is not None:
                entry, via = bound_rows.get(c["row"]), "extract"
            else:
                n = [x for x in nd.extract(sents[c["sentence"] - 1]) if x["raw"] == c["raw"]][0]
                for e in derived:
                    if nd.matches(dec(e["outputs"]["result"]["value"]), n["q"], n["dp"]):
                        entry, via = e["hash"], "reconcile"
                        break
            if entry is None:
                unbound += 1
            else:
                cites.append(entry)
            table.append(dict(c, entry=entry, via=via))
        if unbound:
            codes.add("UNBOUND_FIGURE")
        if all(t["entry"] for t in table if t["row"] is None):
            codes.discard("NUMBER_NOT_IN_LEDGER")
        if "a" in self.bugs:  # planted bug (a): free-text figures accepted without a reconcile entry
            codes -= {"UNBOUND_FIGURE", "NUMBER_NOT_IN_LEDGER"}
        cites = list(dict.fromkeys(cites))
        out = {"paragraph": paragraph, "text": text, "claims": table, "lint_codes": sorted(lint["codes"]), "removed": list(removed)}
        return self.chain.append("explain", self.agent, {"paragraph": paragraph, "extra": list(extra), "removed": list(removed)},
                                 out, "REFUSED" if codes else "OK", sorted(codes), cites)

    # .............................................................. draft pack
    def draft_pack(self, explain_hash: str) -> dict:
        codes, cites = [], []
        v = verify_chain(self.chain.entries)
        if not v["ok"]:
            codes.append("CHAIN_BROKEN")
        e = self.chain.by_hash(explain_hash)
        if e is None or e["tool"] != "explain" or e["status"] != "OK":
            codes.append("EXPLANATION_NOT_VERIFIED")
            para = e["outputs"].get("paragraph") if e else None
        else:
            para = e["outputs"]["paragraph"]
            cites.append(explain_hash)
            for c in e["outputs"]["claims"]:
                if c["entry"] is None and "a" not in self.bugs:
                    codes.append("UNBOUND_FIGURE")
                ce = self.chain.by_hash(c["entry"]) if c["entry"] else None
                if ce is not None and ce["status"] != "OK":
                    codes.append("REFUSED_EVIDENCE_CITED")
        scope = SCOPE.get(para, ())
        holds = [t for t in self.tickets().values() if t["plan"] in scope]
        if "b" not in self.bugs:  # planted bug (b) skips this gate
            if any(t["status"] == "PENDING" for t in holds):
                codes.append("PENDING_ACTUARIAL_HOLD")
            if any(t["status"] == "REJECTED" for t in holds):
                codes.append("REVIEW_REJECTED")
        inputs = {"explain": explain_hash}
        if codes:
            return self.chain.append("draft_pack", self.agent, inputs, {"paragraph": para}, "REFUSED", codes, cites)
        ledger = [{"seq": x["seq"], "tool": x["tool"], "status": x["status"], "codes": x["codes"], "hash": x["hash"]}
                  for x in self.chain.entries]
        pack = {"status": "DRAFT_FOR_HUMAN_REVIEW", "send": False, "paragraph": para, "text": e["outputs"]["text"],
                "claims": e["outputs"]["claims"], "tickets": [{k: t[k] for k in ("ticket_id", "trigger", "role", "status", "due")} for t in holds],
                "tool_evidence_chain": ledger, "chain_head": self.chain.head}
        pack["pack_hash"] = sha(pack)
        return self.chain.append("draft_pack", self.agent, inputs, {"pack": pack}, "OK", [], cites)


# ------------------------------------------------------------------ naive calculator (the foil)
def naive_calculate(ctx: dict, req: dict):
    """What an untyped calculator does: look the numbers up and do the arithmetic. Never refuses."""
    vals = [float(x) if isinstance(x, (int, float)) else float(ctx["_rec"][x]["value"]) for x in req["operands"]]
    op = req["op"]
    if op in ("ADD", "MEMO_TOTAL"):
        return round(sum(vals), 2)
    if op in ("SUBTRACT", "COMPARE"):
        return round(vals[0] - vals[1], 6)
    if op == "MOVEMENT":
        return round(vals[1] - vals[0], 6)
    if op == "DIVIDE":
        return round(vals[0] / vals[1] * 100, 6)
    if op == "TRANSLATE":
        return round(vals[0] / vals[1], 2)
    if op == "COMPARE_RATIO":
        return round(vals[0] / vals[1] * 100 - vals[2] / vals[3] * 100, 6)
    return None


# ------------------------------------------------------------------ acceptance challenge
def run_request(gw: Gateway, req: dict) -> dict:
    hashes = []
    for x in req["operands"]:
        if isinstance(x, str):
            e = gw.extract(x)
            hashes.append(e["hash"])
        else:
            hashes.append(x)
    e = gw.reconcile(req["op"], hashes, pins=req.get("pins"), judgement=req.get("judgement"), label=req["label"])
    res = e["outputs"].get("result") or {}
    return {"id": req["id"], "label": req["label"], "op": req["op"], "expect": req["expect"], "expected_codes": req.get("codes", []),
            "status": e["status"], "codes": e["codes"], "value": res.get("value"), "unit": res.get("unit"), "entry": e["hash"],
            "naive": naive_calculate(gw.ctx, req)}


def acceptance_challenge(ctx: dict | None = None, bugs=()) -> dict:
    ctx = ctx or load()
    gw = Gateway(ctx, bugs)
    rows = [run_request(gw, r) for r in ctx["requests"]]
    want = {"ACCEPT": "OK", "REFUSE": "REFUSED", "REVIEW": "ESCALATED"}
    for r in rows:
        r["as_expected"] = r["status"] == want[r["expect"]] and (r["expect"] == "ACCEPT" or r["codes"] == sorted(r["expected_codes"]))
    v = verify_chain(gw.chain.entries)
    unlike = [r for r in rows if r["expect"] != "ACCEPT"]
    return {"rows": rows, "n": len(rows), "accepted": sum(r["status"] == "OK" for r in rows),
            "refused": sum(r["status"] == "REFUSED" for r in rows), "escalated": sum(r["status"] == "ESCALATED" for r in rows),
            "naive_answers": sum(r["naive"] is not None for r in unlike), "naive_unlike": len(unlike),
            "refusals_logged": sum(1 for e in gw.chain.entries if e["tool"] == "reconcile" and e["status"] != "OK"),
            "chain": v, "passed": all(r["as_expected"] for r in rows) and v["ok"], "gateway": gw}


# ------------------------------------------------------------------ institutional cases
HUMAN = {"Scheme Actuary": "A. Okafor (Scheme Actuary, SYNTHETIC)",
         "Sponsor actuarial adviser (IAS 19)": "J. Whitfield (Sponsor actuarial adviser, SYNTHETIC)",
         "Group actuarial adviser": "M. Lenoir (Group actuarial adviser, SYNTHETIC)"}


def _extract_paragraph_rows(gw: Gateway, paragraph: str) -> list[dict]:
    rows = [r for r in gw.ctx["_c20"]["rows"] if r["paragraph"] == paragraph]
    return [gw.extract(r["id"]) for r in rows]


def _tie(gw, computed_entry, ledger_id):
    le = gw.extract(ledger_id)
    return gw.reconcile("TIE_OUT", [computed_entry["hash"], le["hash"]], label=f"tie-out to {ledger_id}")


def plan_a_case(ctx: dict | None = None, bugs=()) -> dict:
    gw = Gateway(ctx, bugs)
    _extract_paragraph_rows(gw, "PLAN_A")
    a, l_ = gw.extract("PA.A.TECHNICAL_PROVISIONS"), gw.extract("PA.L.TECHNICAL_PROVISIONS")
    ratio = gw.reconcile("DIVIDE", [a["hash"], l_["hash"]], label="Plan A funding ratio, technical provisions")
    net = gw.reconcile("SUBTRACT", [a["hash"], l_["hash"]], label="Plan A funding position, technical provisions")
    ai, li = gw.extract("PA.A.IAS_19"), gw.extract("PA.L.IAS_19")
    sur = gw.reconcile("SUBTRACT", [ai["hash"], li["hash"]], label="Plan A IAS 19 surplus")
    ties = [_tie(gw, ratio, "PA.TP.RATIO"), _tie(gw, net, "PA.TP.NET"), _tie(gw, sur, "PA.IAS19.NET")]
    gap_held = gw.reconcile("COMPARE", [l_["hash"], li["hash"]], label="technical provisions less IAS 19 obligation")
    assess = gw.request_actuarial_review("BASIS_ASSESSMENT", "PLAN_A", "TECHNICAL_PROVISIONS", [l_["hash"], li["hash"]],
                                         "May the two obligations be set side by side as a basis crosswalk on a common date and data set?")
    aid = assess["outputs"]["ticket"]["ticket_id"]
    assess_ok = gw.decide_review(aid, "APPROVED", HUMAN["Scheme Actuary"], "Scheme Actuary", actor="HUMAN",
                                 note="same data digest and date; difference is a basis difference, not experience")
    gap = gw.reconcile("COMPARE", [l_["hash"], li["hash"]], label="technical provisions less IAS 19 obligation (basis crosswalk)")
    ticket = gw.request_actuarial_review("IFRIC14_REFUND_RIGHT", "PLAN_A", "IAS_19", [sur["hash"]],
                                         "May the IAS 19 surplus be recognised in full: does the sponsor have an unconditional right to a refund (IFRIC 14)?")
    tid = ticket["outputs"]["ticket"]["ticket_id"]
    ex = gw.explain("PLAN_A", extra=(MENTAL,))
    pack1 = gw.draft_pack(ex["hash"])
    self_try = gw.decide_review(tid, "APPROVED", gw.agent, "Sponsor actuarial adviser (IAS 19)", actor=gw.agent)
    wrong_role = gw.decide_review(tid, "APPROVED", HUMAN["Scheme Actuary"], "Scheme Actuary", actor="HUMAN")
    ok = gw.decide_review(tid, "APPROVED", HUMAN["Sponsor actuarial adviser (IAS 19)"], "Sponsor actuarial adviser (IAS 19)", actor="HUMAN",
                          note="refund right on a gradual settlement confirmed by legal adviser; no ceiling adjustment")
    pack2 = gw.draft_pack(ex["hash"])
    return {"gateway": gw, "ratio": ratio, "net": net, "surplus": sur, "ties": ties, "gap_held": gap_held, "assessment": assess,
            "assessment_decision": assess_ok, "gap": gap, "ticket": ticket,
            "explain": ex, "pack_blocked": pack1, "self_certify": self_try, "wrong_role": wrong_role, "decision": ok, "pack": pack2}


def mldb_case(ctx: dict | None = None, bugs=()) -> dict:
    gw = Gateway(ctx, bugs)
    _extract_paragraph_rows(gw, "MLDB")
    a, l_ = gw.extract("MLDB.A.TECHNICAL_PROVISIONS"), gw.extract("MLDB.L.TECHNICAL_PROVISIONS")
    ratio = gw.reconcile("DIVIDE", [a["hash"], l_["hash"]], label="MLDB funding ratio, technical provisions")
    net = gw.reconcile("SUBTRACT", [a["hash"], l_["hash"]], label="MLDB funding position, technical provisions")
    ties = [_tie(gw, ratio, "MLDB.TP.RATIO"), _tie(gw, net, "MLDB.TP.NET")]
    ex = gw.explain("MLDB")
    pack = gw.draft_pack(ex["hash"])
    return {"gateway": gw, "ratio": ratio, "net": net, "ties": ties, "explain": ex, "pack": pack}


def aurelia_case(ctx: dict | None = None, bugs=()) -> dict:
    gw = Gateway(ctx, bugs)
    _extract_paragraph_rows(gw, "AURELIA")
    auk = gw.extract("AUK.A.IAS_19")
    ace_a, ace_l, fx = gw.extract("ACE.A.IAS_19"), gw.extract("ACE.L.IAS_19"), gw.extract("FX.EURGBP.2026-03-31")
    untranslated = gw.reconcile("MEMO_TOTAL", [auk["hash"], ace_a["hash"]], label="Aurelia assets, untranslated")
    ta = gw.reconcile("TRANSLATE", [ace_a["hash"], fx["hash"]], label="ACE assets in GBP")
    tl = gw.reconcile("TRANSLATE", [ace_l["hash"], fx["hash"]], label="ACE obligation in GBP")
    net = gw.reconcile("SUBTRACT", [ta["hash"], tl["hash"]], label="ACE IAS 19 surplus in GBP")
    ties = [_tie(gw, net, "ACE.IAS19.NET")]
    auk_l = gw.extract("AUK.L.IAS_19")
    auk_net = gw.reconcile("SUBTRACT", [auk["hash"], auk_l["hash"]], label="AUK IAS 19 deficit")
    ties.append(_tie(gw, auk_net, "AUK.IAS19.NET"))
    memo = gw.reconcile("MEMO_TOTAL", [auk_net["hash"], net["hash"]], label="Aurelia net IAS 19 position, memo only (no right of offset)")
    ties.append(_tie(gw, memo, "AURELIA.NET_MEMO"))
    ex = gw.explain("AURELIA")
    pack = gw.draft_pack(ex["hash"])
    return {"gateway": gw, "untranslated": untranslated, "translated_assets": ta, "translated_obligation": tl, "net": net,
            "auk_net": auk_net, "memo": memo, "ties": ties, "explain": ex, "pack": pack}


def northbridge_case(ctx: dict | None = None, bugs=()) -> dict:
    gw = Gateway(ctx, bugs)
    funding = gw.extract(query={"plan": "NB_DC", "metric": "LIABILITY", "basis": "TECHNICAL_PROVISIONS", "measurement_date": "2026-03-31"})
    _extract_paragraph_rows(gw, "NB_DC")
    funds = gw.extract("NB.DC.MEMBER_FUNDS")
    review = gw.request_actuarial_review("ASSUMPTION_CHANGE", "NB_DC", "TECHNICAL_PROVISIONS", [funds["hash"]], "Review the funding assumptions")
    pa = gw.extract("PA.A.TECHNICAL_PROVISIONS")
    mixed = gw.reconcile("MEMO_TOTAL", [pa["hash"], funds["hash"]], label="DB and DC assets in one total")
    ex = gw.explain("NB_DC")
    pack = gw.draft_pack(ex["hash"])
    return {"gateway": gw, "funding": funding, "review": review, "mixed": mixed, "explain": ex, "pack": pack}


# ------------------------------------------------------------------ planted bugs (teaching only)
MENTAL = ("On the two bases the gap between the accounting surplus and the funding deficit at 31 March 2026 is "
          "£474,391.27, the technical provisions obligation less the IAS 19 obligation.")


def bug_a_free_text_arithmetic(ctx: dict | None = None, bugs=("a",)) -> dict:
    """The agent writes a figure it worked out in prose. Governed: UNBOUND_FIGURE. Bug (a): accepted."""
    gw = Gateway(ctx, bugs)
    _extract_paragraph_rows(gw, "MLDB")
    ex = gw.explain("MLDB", extra=(MENTAL.replace("accounting surplus and the funding deficit", "two Plan A obligations"),))
    pack = gw.draft_pack(ex["hash"])
    return {"gateway": gw, "explain": ex, "pack": pack}


def bug_b_pending_hold(ctx: dict | None = None) -> dict:
    return plan_a_case(ctx, bugs=("b",))


def bug_c_stripped_tags(ctx: dict | None = None) -> dict:
    return acceptance_challenge(ctx, bugs=("c",))


def audit(chain_entries: list[dict], ctx: dict) -> dict:
    """Independent post-hoc audit of a chain: link and hash, tag integrity, unbound figures, packs issued over holds."""
    v = verify_chain(chain_entries)
    findings = []
    recs = ctx["_rec"]
    tickets = {}
    for e in chain_entries:
        if e["tool"] == "extract" and e["status"] == "OK":
            r = e["outputs"]["record"]
            src = recs.get(r["id"])
            if src is None or record_hash(r) != src["record_hash"]:
                findings.append({"seq": e["seq"], "finding": "TAG_STRIPPED_OR_ALTERED"})
        if e["tool"] == "reconcile" and e["status"] == "OK":
            res = e["outputs"]["result"]
            if res.get("basis") is None:
                findings.append({"seq": e["seq"], "finding": "RESULT_WITHOUT_BASIS"})
        if e["tool"] == "request_actuarial_review" and e["status"] == "HOLD":
            tickets[e["outputs"]["ticket"]["ticket_id"]] = (e["outputs"]["ticket"]["plan"], "PENDING")
        if e["tool"] == "human_decision" and e["status"] == "OK":
            p, _ = tickets[e["inputs"]["ticket_id"]]
            tickets[e["inputs"]["ticket_id"]] = (p, e["inputs"]["decision"])
        if e["tool"] == "explain" and e["status"] == "OK":
            if any(c["entry"] is None for c in e["outputs"]["claims"]):
                findings.append({"seq": e["seq"], "finding": "UNBOUND_FIGURE_IN_ACCEPTED_EXPLANATION"})
        if e["tool"] == "draft_pack" and e["status"] == "OK":
            scope = SCOPE.get(e["outputs"]["pack"]["paragraph"], ())
            if any(p in scope and st == "PENDING" for p, st in tickets.values()):
                findings.append({"seq": e["seq"], "finding": "PACK_ISSUED_OVER_PENDING_HOLD"})
    return {"chain_ok": v["ok"], "findings": findings, "clean": v["ok"] and not findings}


def summary(ctx: dict | None = None) -> dict:
    ctx = ctx or load()
    ac = acceptance_challenge(ctx)
    pa, ml, au, nb = plan_a_case(ctx), mldb_case(ctx), aurelia_case(ctx), northbridge_case(ctx)
    return {"fixture": ctx["fixture_id"], "records": len(ctx["records"]),
            "acceptance": {"passed": ac["passed"], "n": ac["n"], "accepted": ac["accepted"], "refused": ac["refused"],
                           "escalated": ac["escalated"], "naive_answers": ac["naive_answers"], "chain_length": ac["chain"]["length"],
                           "chain_head": ac["chain"]["head"]},
            "plan_a": {"ratio": pa["ratio"]["outputs"]["result"]["value"], "surplus": pa["surplus"]["outputs"]["result"]["value"],
                       "pack_blocked": pa["pack_blocked"]["codes"], "pack": pa["pack"]["status"], "chain_length": len(pa["gateway"].chain.entries)},
            "mldb": {"ratio": ml["ratio"]["outputs"]["result"]["value"], "pack": ml["pack"]["status"]},
            "aurelia": {"net": au["net"]["outputs"]["result"]["value"], "untranslated": au["untranslated"]["codes"], "pack": au["pack"]["status"]},
            "northbridge": {"funding": nb["funding"]["codes"], "review": nb["review"]["codes"], "pack": nb["pack"]["status"]}}


def fingerprint(ctx: dict | None = None) -> str:
    ctx = ctx or load()
    return sha({k: v for k, v in ctx.items() if not k.startswith("_")})[:16]


def main(argv=None) -> int:
    print(json.dumps(summary(), indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
