"""Auditable reference workflow for the first vertical slice.

    read_plan_basis -> align_dates -> reconcile_sides -> project_cash -> request_actuary_review -> draft_pack

Every transition records its observable inputs, state change, authority, retry rule and
postcondition. Validation, rejection and escalation paths sit beside the successful path.
The workflow drafts; it never publishes. Publication is a human decision (Committee Secretary
after the chair's approval) recorded outside this module.

Standard library only. All data synthetic. Evidence label: proposed design, measured in the
teaching environment by tests/test_vertical_slice.py.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from dataclasses import dataclass, field, asdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from fractions import Fraction
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
CENT = Decimal("0.01")
FIXTURE_VERSION = "VS-1.0.0"


class State(str, Enum):
    RECEIVED = "RECEIVED"
    BASIS_READ = "BASIS_READ"
    DATES_ALIGNED = "DATES_ALIGNED"
    SIDES_RECONCILED = "SIDES_RECONCILED"
    CASH_PROJECTED = "CASH_PROJECTED"
    REVIEW_REQUESTED = "REVIEW_REQUESTED"
    PACK_DRAFTED = "PACK_DRAFTED"
    REJECTED = "REJECTED"
    ESCALATED = "ESCALATED"


class WorkflowError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message


class Rejected(WorkflowError):
    """Request is invalid as stated; nothing downstream may run."""


class Escalated(WorkflowError):
    """Request is valid but cannot proceed without a named human owner."""


# Authority, retry rule and postcondition for each teaching interface.
STEP_RULES = {
    "read_plan_basis": ("Workflow may read; basis approved by Scheme Actuary", "retry read up to 2x on transient DB error",
                        "every requested plan has exactly one in-force basis for the purpose, known by the cutoff"),
    "align_dates": ("Workflow may read and classify; may not create estimates", "retry read up to 2x on transient DB error",
                    "every plan is ALIGNED, DATED_ONLY or NO_ASSETS; no obligation is invented"),
    "reconcile_sides": ("Workflow may calculate from aligned evidence only", "no retry: deterministic",
                        "ALIGNED plans have deficit and ratio; others have None; combined ratio only if all ALIGNED"),
    "project_cash": ("Workflow may calculate; bridge decisions belong to trustees and sponsor", "retry read up to 2x",
                     "each plan has a ladder or explicit NO_CASH_DATA; missing cash is never zero"),
    "request_actuary_review": ("Workflow may request; only the evidence owner (Scheme Actuary for obligations, custodian for positions) may answer", "idempotent: same key returns same request",
                               "every non-certified or unaligned plan has exactly one open request, addressed to the owner of the missing evidence"),
    "draft_pack": ("Workflow may draft; Committee Secretary publishes after chair approval", "no retry: deterministic",
                   "pack status DRAFT; held items visibly held; every figure carries an evidence reference"),
}


@dataclass(frozen=True)
class CaseRequest:
    case_id: str
    plan_ids: tuple
    purpose: str
    position_date: str
    known_cutoff: str
    requested_by_role: str
    committee: str
    cash_horizon_days: int = 5


@dataclass
class PlanBasis:
    plan_id: str
    plan_name: str
    currency: str
    basis_id: str
    basis_version: str
    purpose: str
    valuation_date: str
    interim_method_approved: bool
    interim_method_ref: Optional[str]
    approved_by_role: str
    source_document: str


@dataclass
class AlignedPlan:
    plan_id: str
    position_date: str
    alignment: str                       # ALIGNED | DATED_ONLY | NO_ASSETS
    asset_value_m: Optional[Decimal]
    asset_ref: Optional[str]
    obligation_value_m: Optional[Decimal]
    obligation_ref: Optional[str]
    estimate_flag: Optional[str]
    last_formal_date: Optional[str]
    last_formal_obligation_m: Optional[Decimal]
    last_formal_ref: Optional[str]
    excluded_candidates: list = field(default_factory=list)
    last_asset_date: Optional[str] = None      # latest custodian position before the date, for context only
    last_asset_value_m: Optional[Decimal] = None
    last_asset_ref: Optional[str] = None


@dataclass
class PlanResult:
    plan_id: str
    status: str                          # PUBLISHABLE | HELD
    measure_label: str
    deficit_m: Optional[Decimal]
    funded_ratio: Optional[Fraction]
    funded_pct: Optional[Decimal]
    dated_obligation_m: Optional[Decimal] = None
    dated_obligation_date: Optional[str] = None


@dataclass
class CombinedResult:
    status: str                          # PUBLISHABLE | HELD
    assets_m: Optional[Decimal]
    obligations_m: Optional[Decimal]
    funded_pct: Optional[Decimal]
    reasons: list


@dataclass
class CashLadder:
    plan_id: str
    status: str                          # LADDER | NO_CASH_DATA
    rows: list
    minimum_m: Optional[Decimal]
    bridge_m: Optional[Decimal]


@dataclass
class ReviewRequest:
    request_id: str
    idempotency_key: str
    addressed_to_role: str
    plan_id: str
    kind: str                            # CONFIRM_ROLL_FORWARD | NO_APPROVED_INTERIM_METHOD
    question: str
    evidence_refs: list


@dataclass
class Transition:
    step: str
    from_state: str
    to_state: str
    inputs: dict
    authority: str
    retry_rule: str
    postcondition: str
    outcome: str
    attempts: int = 1


@dataclass
class Case:
    request: CaseRequest
    state: State = State.RECEIVED
    transitions: list = field(default_factory=list)
    bases: dict = field(default_factory=dict)
    aligned: dict = field(default_factory=dict)
    results: dict = field(default_factory=dict)
    combined: Optional[CombinedResult] = None
    cash: dict = field(default_factory=dict)
    reviews: dict = field(default_factory=dict)
    pack: Optional[dict] = None


def money(x) -> Optional[Decimal]:
    return None if x is None else Decimal(str(x))


def pct(assets: Decimal, obligations: Decimal) -> Decimal:
    return (Decimal(100) * assets / obligations).quantize(CENT, ROUND_HALF_UP)


def connect(seed: bool = True) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript((HERE / "schema.sql").read_text())
    if seed:
        conn.executescript((HERE / "seed_data.sql").read_text())
    return conn


def load_queries() -> dict:
    text = (HERE / "queries.sql").read_text()
    out, name, buf = {}, None, []
    for line in text.splitlines():
        if line.startswith("-- name:"):
            if name:
                out[name] = "\n".join(buf).strip().rstrip(";")
            name, buf = line.split(":", 1)[1].strip(), []
        else:
            buf.append(line)
    if name:
        out[name] = "\n".join(buf).strip().rstrip(";")
    base = out["plan_funded_status"]
    for k in list(out):
        out[k] = out[k].replace("{{plan_funded_status}}", base.replace("ORDER BY r.plan_id", ""))
    return out


def _with_retry(fn, attempts: int = 3):
    last = None
    for i in range(1, attempts + 1):
        try:
            return fn(), i
        except sqlite3.OperationalError as exc:  # transient in a real store; deterministic here
            last = exc
    raise WorkflowError("READ_FAILED", f"read failed after {attempts} attempts: {last}")


def _record(case: Case, step: str, to_state: State, inputs: dict, outcome: str, attempts: int = 1):
    authority, retry_rule, post = STEP_RULES[step]
    case.transitions.append(Transition(step, case.state.value, to_state.value, inputs, authority, retry_rule, post, outcome, attempts))
    case.state = to_state


def _fail(case: Case, step: str, err: WorkflowError, inputs: dict):
    to = State.REJECTED if isinstance(err, Rejected) else State.ESCALATED
    _record(case, step, to, inputs, f"{err.code}: {err.message}")
    raise err


# ---------------------------------------------------------------- step 1
def read_plan_basis(conn: sqlite3.Connection, case: Case) -> Case:
    req = case.request
    inputs = {"plan_ids": list(req.plan_ids), "purpose": req.purpose, "position_date": req.position_date,
              "known_cutoff": req.known_cutoff}
    if case.state is not State.RECEIVED:
        _fail(case, "read_plan_basis", Rejected("BAD_STATE", f"expected RECEIVED, got {case.state.value}"), inputs)
    if req.known_cutoff < req.position_date:
        _fail(case, "read_plan_basis", Rejected("CUTOFF_BEFORE_POSITION", "known-at cutoff precedes position date"), inputs)
    if req.purpose not in ("funding", "accounting", "risk_estimate", "settlement"):
        _fail(case, "read_plan_basis", Rejected("UNKNOWN_PURPOSE", req.purpose), inputs)
    if not req.plan_ids:
        _fail(case, "read_plan_basis", Rejected("NO_PLANS", "empty perimeter"), inputs)

    def q():
        rows = {}
        for pid in req.plan_ids:
            plan = conn.execute("SELECT * FROM plans WHERE plan_id = ?", (pid,)).fetchone()
            bases = conn.execute(
                """SELECT * FROM valuation_bases WHERE plan_id = ? AND purpose = ? AND approved_known_at <= ?
                   AND effective_from <= ? AND (effective_to IS NULL OR effective_to >= ?)""",
                (pid, req.purpose, req.known_cutoff, req.position_date, req.position_date)).fetchall()
            rows[pid] = (plan, bases)
        return rows

    rows, attempts = _with_retry(q)
    for pid, (plan, bases) in rows.items():
        if plan is None:
            _fail(case, "read_plan_basis", Rejected("UNKNOWN_PLAN", pid), inputs)
        if plan["plan_type"] != "DB":
            _fail(case, "read_plan_basis", Rejected("DB_MEASURE_ON_DC_PLAN",
                  f"{pid} is a DC plan; funded status does not apply"), inputs)
        if len(bases) == 0:
            _fail(case, "read_plan_basis", Escalated("NO_BASIS_FOR_PURPOSE",
                  f"{pid} has no in-force {req.purpose} basis known by {req.known_cutoff}; route to Head of Pensions Finance"), inputs)
        if len(bases) > 1:
            _fail(case, "read_plan_basis", Escalated("AMBIGUOUS_BASIS", f"{pid} has {len(bases)} in-force bases"), inputs)
        b = bases[0]
        case.bases[pid] = PlanBasis(pid, plan["plan_name"], plan["reporting_currency"], b["basis_id"], b["basis_version"],
                                    b["purpose"], b["valuation_date"], bool(b["interim_method_approved"]),
                                    b["interim_method_ref"], b["approved_by_role"], b["source_document"])
    assert set(case.bases) == set(req.plan_ids)
    _record(case, "read_plan_basis", State.BASIS_READ, inputs,
            "bases: " + ", ".join(f"{k}={v.basis_id}" for k, v in case.bases.items()), attempts)
    return case


# ---------------------------------------------------------------- step 2
def align_dates(conn: sqlite3.Connection, case: Case) -> Case:
    req = case.request
    inputs = {"position_date": req.position_date, "known_cutoff": req.known_cutoff, "bases": sorted(case.bases)}
    if case.state is not State.BASIS_READ:
        _fail(case, "align_dates", Rejected("BAD_STATE", case.state.value), inputs)
    sql = load_queries()["plan_funded_status"]
    params = {"plan_ids": json.dumps(list(req.plan_ids)), "purpose": req.purpose,
              "position_date": req.position_date, "known_cutoff": req.known_cutoff}
    rows, attempts = _with_retry(lambda: conn.execute(sql, params).fetchall())
    for r in rows:
        pid = r["plan_id"]
        excluded = [x["liability_id"] + " (" + x["estimate_flag"] + ")" for x in conn.execute(
            """SELECT liability_id, estimate_flag FROM liability_valuations l JOIN valuation_bases b USING (basis_id)
               WHERE l.plan_id = ? AND COALESCE(l.projection_as_of, l.valuation_date) = ? AND l.known_at <= ?
               AND NOT (l.estimate_flag = 'certified' OR (l.estimate_flag = 'approved_estimate' AND b.interim_method_approved = 1))""",
            (pid, req.position_date, req.known_cutoff)).fetchall()]
        alignment = {"ALIGNED": "ALIGNED", "HOLD_NO_ALIGNED_OBLIGATION": "DATED_ONLY", "HOLD_NO_ASSETS": "NO_ASSETS"}[r["status"]]
        case.aligned[pid] = AlignedPlan(pid, req.position_date, alignment, money(r["asset_value_m"]), r["position_id"],
                                        money(r["obligation_value_m"]), r["liability_id"], r["estimate_flag"],
                                        r["last_formal_date"], money(r["last_formal_obligation_m"]),
                                        r["last_formal_liability_id"], excluded)
    for pid, a in case.aligned.items():  # context for missing feeds: never substituted into the ratio
        if a.alignment == "NO_ASSETS":
            prev = conn.execute(
                """SELECT position_id, position_date, asset_value_m FROM asset_positions
                   WHERE plan_id = ? AND position_date < ? AND known_at <= ?
                   ORDER BY position_date DESC, feed_version DESC LIMIT 1""",
                (pid, req.position_date, req.known_cutoff)).fetchone()
            if prev:
                a.last_asset_date, a.last_asset_value_m, a.last_asset_ref = (
                    prev["position_date"], money(prev["asset_value_m"]), prev["position_id"])
    for a in case.aligned.values():  # postcondition: nothing invented
        if a.alignment != "ALIGNED":
            assert a.obligation_value_m is None or a.asset_value_m is None
    _record(case, "align_dates", State.DATES_ALIGNED, inputs,
            "; ".join(f"{k}:{v.alignment}" for k, v in case.aligned.items()), attempts)
    return case


# ---------------------------------------------------------------- step 3
def reconcile_sides(conn: sqlite3.Connection, case: Case) -> Case:
    inputs = {"aligned": {k: v.alignment for k, v in case.aligned.items()}}
    if case.state is not State.DATES_ALIGNED:
        _fail(case, "reconcile_sides", Rejected("BAD_STATE", case.state.value), inputs)
    reasons = []
    for pid, a in case.aligned.items():
        basis = case.bases[pid]
        if a.alignment == "ALIGNED":
            label = ("measured: certified valuation" if a.estimate_flag == "certified"
                     else f"rolled estimate under approved method {basis.interim_method_ref}")
            case.results[pid] = PlanResult(pid, "PUBLISHABLE", label, a.obligation_value_m - a.asset_value_m,
                                           Fraction(a.asset_value_m) / Fraction(a.obligation_value_m),
                                           pct(a.asset_value_m, a.obligation_value_m))
        elif a.alignment == "DATED_ONLY":
            why = ("no approved interim method" if not basis.interim_method_approved
                   else "no approved estimate for this date")
            case.results[pid] = PlanResult(pid, "HELD", why, None, None, None,
                                           a.last_formal_obligation_m, a.last_formal_date)
            reasons.append(f"{pid}: obligation available only at {a.last_formal_date} ({why})")
        else:
            case.results[pid] = PlanResult(pid, "HELD", "no asset position for date", None, None, None,
                                           a.last_formal_obligation_m, a.last_formal_date)
            reasons.append(f"{pid}: no custodian position for {a.position_date}")
    currencies = {case.bases[p].currency for p in case.aligned}
    if len(currencies) > 1:
        reasons.append("plans report in different currencies; FX basis required")
    if reasons:
        case.combined = CombinedResult("HELD", None, None, None, reasons)
    else:
        A = sum((a.asset_value_m for a in case.aligned.values()), Decimal(0))
        L = sum((a.obligation_value_m for a in case.aligned.values()), Decimal(0))
        case.combined = CombinedResult("PUBLISHABLE", A, L, pct(A, L), [])
    for r in case.results.values():  # postcondition
        assert (r.status == "PUBLISHABLE") == (r.funded_pct is not None)
    _record(case, "reconcile_sides", State.SIDES_RECONCILED, inputs, f"combined {case.combined.status}")
    return case


# ---------------------------------------------------------------- step 4
def project_cash(conn: sqlite3.Connection, case: Case) -> Case:
    req = case.request
    start = date.fromisoformat(req.position_date)
    end = (start + timedelta(days=req.cash_horizon_days)).isoformat()
    inputs = {"window": [req.position_date, end], "known_cutoff": req.known_cutoff}
    if case.state is not State.SIDES_RECONCILED:
        _fail(case, "project_cash", Rejected("BAD_STATE", case.state.value), inputs)
    for pid in req.plan_ids:
        rows, attempts = _with_retry(lambda: conn.execute(
            """SELECT * FROM cash_obligations WHERE plan_id = ? AND value_date > ? AND value_date <= ? AND known_at <= ?
               ORDER BY liquidity_cutoff, CASE flow_type WHEN 'opening_cash' THEN 0 WHEN 'outflow' THEN 1 ELSE 2 END""",
            (pid, req.position_date, end, req.known_cutoff)).fetchall())
        opening = [r for r in rows if r["flow_type"] == "opening_cash"]
        if not opening:
            case.cash[pid] = CashLadder(pid, "NO_CASH_DATA", [], None, None)
            continue
        balance, minimum, ladder = Decimal(0), None, []
        for r in rows:
            amt = money(r["cash_due_m"])
            balance += amt if r["flow_type"] in ("opening_cash", "inflow") else -amt
            minimum = balance if minimum is None else min(minimum, balance)
            ladder.append({"cutoff": r["liquidity_cutoff"], "event": r["description"], "flow": r["flow_type"],
                           "amount_m": str(amt), "balance_m": str(balance), "ref": r["cash_id"]})
        case.cash[pid] = CashLadder(pid, "LADDER", ladder, minimum, max(Decimal(0), -minimum))
    _record(case, "project_cash", State.CASH_PROJECTED, inputs,
            "; ".join(f"{k}:{v.status}" + (f" min {v.minimum_m}m bridge {v.bridge_m}m" if v.status == "LADDER" else "")
                      for k, v in case.cash.items()))
    return case


# ---------------------------------------------------------------- step 5
def request_actuary_review(conn: sqlite3.Connection, case: Case) -> Case:
    inputs = {"results": {k: v.status for k, v in case.results.items()}}
    if case.state not in (State.CASH_PROJECTED, State.REVIEW_REQUESTED):
        _fail(case, "request_actuary_review", Rejected("BAD_STATE", case.state.value), inputs)
    for pid, a in case.aligned.items():
        basis = case.bases[pid]
        if a.alignment == "ALIGNED" and a.estimate_flag == "certified":
            continue
        if a.alignment == "ALIGNED":
            kind = "CONFIRM_ROLL_FORWARD"
            question = (f"Please confirm the {a.position_date} roll-forward of {pid} ({a.obligation_value_m}m, "
                        f"{basis.interim_method_ref}) may be presented as an approved estimate on basis {basis.basis_version}.")
            refs = [a.asset_ref, a.obligation_ref, basis.basis_id]
        elif a.alignment == "NO_ASSETS":
            kind = "MISSING_ASSET_FEED"
            question = (f"No custodian position for {pid} at {a.position_date} was received by {case.request.known_cutoff}. "
                        f"Please confirm when the statement will arrive; the latest received is "
                        f"{a.last_asset_value_m}m at {a.last_asset_date}.")
            refs = [x for x in (a.last_asset_ref, a.obligation_ref, basis.basis_id) if x]
            key = hashlib.sha256(f"{case.request.case_id}|{pid}|{kind}|{basis.basis_version}".encode()).hexdigest()[:16]
            if key not in case.reviews:
                case.reviews[key] = ReviewRequest(f"RR-{key[:8]}", key, "Custodian relationship manager (via Pensions Finance)",
                                                  pid, kind, question, refs)
            continue
        else:
            kind = "NO_APPROVED_INTERIM_METHOD" if not basis.interim_method_approved else "MISSING_ESTIMATE"
            question = (f"{pid} has assets at {a.position_date} but its latest obligation is the {a.last_formal_date} "
                        f"valuation ({a.last_formal_obligation_m}m). Is there an approved interim method, or should the "
                        f"committee see only the dated obligation?")
            refs = [x for x in (a.asset_ref, a.last_formal_ref, basis.basis_id) if x] + list(a.excluded_candidates)
        key = hashlib.sha256(f"{case.request.case_id}|{pid}|{kind}|{basis.basis_version}".encode()).hexdigest()[:16]
        if key not in case.reviews:
            case.reviews[key] = ReviewRequest(f"RR-{key[:8]}", key, "Scheme Actuary", pid, kind, question, refs)
    _record(case, "request_actuary_review", State.REVIEW_REQUESTED, inputs,
            f"{len(case.reviews)} open review request(s)")
    return case


# ---------------------------------------------------------------- step 6
def draft_pack(conn: sqlite3.Connection, case: Case) -> Case:
    req = case.request
    inputs = {"results": sorted(case.results), "reviews": sorted(case.reviews)}
    if case.state is not State.REVIEW_REQUESTED:
        _fail(case, "draft_pack", Rejected("BAD_STATE", case.state.value), inputs)
    lines = [f"# DRAFT committee note - {req.committee}",
             f"Case {req.case_id} | purpose: {req.purpose} | position date {req.position_date} | "
             f"evidence known by {req.known_cutoff} | fixture {FIXTURE_VERSION}",
             "Status: DRAFT. Not for circulation until approved by the Committee Secretary on the chair's instruction.", ""]
    panels = []
    for pid in req.plan_ids:
        b, a, r = case.bases[pid], case.aligned[pid], case.results[pid]
        if r.status == "PUBLISHABLE":
            text = (f"{b.plan_name}: assets {a.asset_value_m}m [{a.asset_ref}], obligation {a.obligation_value_m}m "
                    f"[{a.obligation_ref}; {r.measure_label}], deficit {r.deficit_m}m, funded {r.funded_pct}% "
                    f"({b.purpose} basis {b.basis_version}).")
        elif a.alignment == "NO_ASSETS":
            prior = (f"latest received position {a.last_asset_value_m}m at {a.last_asset_date} [{a.last_asset_ref}]"
                     if a.last_asset_ref else "no earlier position received")
            obl = (f"obligation {a.obligation_value_m}m at {a.position_date} [{a.obligation_ref}]" if a.obligation_ref
                   else f"obligation {r.dated_obligation_m}m as at {r.dated_obligation_date} [{a.last_formal_ref}]")
            text = (f"{b.plan_name}: no custodian position for {a.position_date} by {req.known_cutoff}; {prior}; {obl} "
                    f"({b.purpose} basis {b.basis_version}). Current funded ratio HELD - {r.measure_label}.")
        else:
            text = (f"{b.plan_name}: assets {a.asset_value_m}m at {a.position_date} [{a.asset_ref}]. Obligation "
                    f"{r.dated_obligation_m}m as at {r.dated_obligation_date} [{a.last_formal_ref}] "
                    f"({b.purpose} basis {b.basis_version}). Current funded ratio HELD - {r.measure_label}.")
        panels.append({"plan_id": pid, "status": r.status, "text": text})
        lines.append("- " + text)
    c = case.combined
    if c.status == "PUBLISHABLE":
        combined_text = f"Combined: assets {c.assets_m}m, obligations {c.obligations_m}m, funded {c.funded_pct}%."
    else:
        combined_text = "Combined funded ratio HELD: " + "; ".join(c.reasons) + "."
    lines += ["", combined_text]
    for pid, ladder in case.cash.items():
        if ladder.status == "NO_CASH_DATA":
            lines.append(f"Cash ({pid}): no cash ladder supplied for the window; liquidity not assessed.")
        else:
            lines.append(f"Cash ({pid}): lowest projected balance {ladder.minimum_m}m; bridge needed {ladder.bridge_m}m.")
    if case.reviews:
        lines += ["", "Open actuary review requests:"]
        lines += [f"- {rr.request_id} ({rr.kind}, {rr.plan_id}) to {rr.addressed_to_role}" for rr in case.reviews.values()]
    case.pack = {"status": "DRAFT", "panels": panels, "combined": combined_text, "markdown": "\n".join(lines)}
    for p in panels:  # postcondition: every panel cites evidence, held items say HELD
        assert "[" in p["text"] and (p["status"] == "PUBLISHABLE" or "HELD" in p["text"])
    _record(case, "draft_pack", State.PACK_DRAFTED, inputs, "pack drafted (DRAFT)")
    return case


PIPELINE = (read_plan_basis, align_dates, reconcile_sides, project_cash, request_actuary_review, draft_pack)


def run(conn: sqlite3.Connection, request: CaseRequest) -> Case:
    case = Case(request)
    for step in PIPELINE:
        try:
            step(conn, case)
        except WorkflowError:
            return case
    return case


OPENING = CaseRequest("CASE-OPEN-2026Q2", ("MLDB",), "funding", "2026-06-30", "2026-07-10",
                      "Pensions Finance analyst", "Mercia Legacy DB Plan Trustee Board - funding sub-committee")
HIDDEN = CaseRequest("CASE-HIDDEN-01", ("MSPA", "MSPB"), "funding", "2026-09-30", "2026-10-10",
                     "Pensions Finance analyst", "Group Pensions Steering Committee (sponsor)")


def _jsonable(o):
    if isinstance(o, (Decimal, Fraction)):
        return str(o)
    if isinstance(o, Enum):
        return o.value
    raise TypeError(type(o))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Run the reference workflow on a seeded case")
    ap.add_argument("--case", choices=("opening", "hidden"), default="opening")
    ap.add_argument("--trace", action="store_true", help="print the transition trace as JSON")
    args = ap.parse_args(argv)
    conn = connect()
    try:
        case = run(conn, OPENING if args.case == "opening" else HIDDEN)
    finally:
        conn.close()
    print(f"final state: {case.state.value}")
    if case.pack:
        print(case.pack["markdown"])
    if args.trace:
        print(json.dumps([asdict(t) for t in case.transitions], indent=2, default=_jsonable))
    return 0 if case.state is State.PACK_DRAFTED else 1


if __name__ == "__main__":
    raise SystemExit(main())
