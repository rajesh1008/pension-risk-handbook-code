#!/usr/bin/env python3
"""Chapter 5 lab: the meeting map.

One funding movement (Mercia Clearing Bank, 90/100 -> 93/106 on FV-2026.1) is routed to the rooms
that must act on it, and proposed changes (assumption changes, recovery plans, liquidity buffers,
asset record corrections, DC default fund changes) are routed to their formal owner.

Design rules (Sessions 5.6 and 5.8):
  * The authority matrix lives in code (AUTHORITY) and is checked against the fixture's rule table
    by an independent oracle; neither reads the other.
  * Anyone may *request* a change. Only the matrix says who advises, decides, agrees, consults,
    reviews and records. A request is never a decision.
  * A workflow is a state machine. Each step names its required actor; a step by anyone else
    raises AuthorityViolationError, a step out of order raises OutOfOrderError.
  * A DB funding decision for a DC plan raises InapplicableDecisionError.

Standard library only. Fixture CH5-1.0.0. All institutions are synthetic.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from fractions import Fraction
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

FIXTURE = Path(__file__).with_name("fixture_ch05.json")
FIXTURE_VERSION = "CH5-1.0.0"

ROLES = ("TRUSTEE_BOARD", "SPONSOR_FINANCE", "TREASURY_ALCO", "SCHEME_ACTUARY", "CUSTODIAN",
         "INVESTMENT_MANAGER", "ACCOUNTING_ACTUARY", "EXTERNAL_AUDITOR", "LOCAL_FIDUCIARY_BOARD",
         "LOCAL_ACTUARY", "DC_GOVERNANCE_COMMITTEE", "INVESTMENT_ADVISER")
STEP_KINDS = ("advise", "decide", "agree", "consult", "review", "record")
DB_FUNDING_TYPES = ("FUNDING_ASSUMPTION_CHANGE", "RECOVERY_PLAN_CHANGE")


# --------------------------------------------------------------------- errors
class MeetingMapError(Exception):
    code = "MEETING_MAP_ERROR"

    def __init__(self, message: str, **detail):
        super().__init__(message)
        self.detail = detail


class AuthorityViolationError(MeetingMapError):
    code = "AUTHORITY_VIOLATION"


class OutOfOrderError(MeetingMapError):
    code = "OUT_OF_ORDER"


class InapplicableDecisionError(MeetingMapError):
    code = "INAPPLICABLE_DECISION"


class UnknownRouteError(MeetingMapError):
    code = "UNKNOWN_ROUTE"


# --------------------------------------------------------------------- authority matrix (in code)
# (regime, decision_type) -> ordered steps (kind, role, legal reference)
_UK = "Pensions Act 2004"
_LOCAL = "synthetic local rule (owner confirmation needed)"
AUTHORITY: dict[tuple[str, str], tuple[tuple[str, str, str], ...]] = {
    ("UK_TRUST_DB", "FUNDING_ASSUMPTION_CHANGE"): (
        ("advise", "SCHEME_ACTUARY", _UK + " s.230(1)(a)"),
        ("decide", "TRUSTEE_BOARD", _UK + " s.222(4)(b), s.223(2)(a)"),
        ("agree", "SPONSOR_FINANCE", _UK + " s.229(1)(a)"),
        ("record", "TRUSTEE_BOARD", _UK + " s.223 (statement of funding principles)")),
    ("UK_TRUST_DB", "RECOVERY_PLAN_CHANGE"): (
        ("advise", "SCHEME_ACTUARY", _UK + " s.230(1)(c)"),
        ("decide", "TRUSTEE_BOARD", _UK + " s.226"),
        ("agree", "SPONSOR_FINANCE", _UK + " s.229(1)(c)"),
        ("record", "TRUSTEE_BOARD", _UK + " s.227 (schedule of contributions)")),
    ("UK_TRUST_DB", "ACCOUNTING_ASSUMPTION_CHANGE"): (
        ("advise", "ACCOUNTING_ACTUARY", "IAS 19 (employer's financial statements); adviser engaged by the sponsor"),
        ("decide", "SPONSOR_FINANCE", "IAS 19: the employer's actuarial assumptions"),
        ("review", "EXTERNAL_AUDITOR", "audit of the sponsor's financial statements"),
        ("record", "SPONSOR_FINANCE", "sponsor accounting policy and assumptions paper")),
    ("UK_TRUST_DB", "LIQUIDITY_BUFFER_CHANGE"): (
        ("decide", "TREASURY_ALCO", "sponsor bank's own liquidity policy (internal governance)"),
        ("record", "TREASURY_ALCO", "ALCO minutes")),
    ("UK_TRUST_DB", "ASSET_RECORD_CORRECTION"): (
        ("decide", "CUSTODIAN", "custody agreement (record of holdings)"),
        ("review", "TRUSTEE_BOARD", "trustee oversight of the custodian"),
        ("record", "CUSTODIAN", "custodian statement reissue")),
    ("EU_LOCAL_BOARD_DB", "FUNDING_ASSUMPTION_CHANGE"): (
        ("advise", "LOCAL_ACTUARY", _LOCAL),
        ("decide", "LOCAL_FIDUCIARY_BOARD", _LOCAL),
        ("consult", "SPONSOR_FINANCE", _LOCAL),
        ("record", "LOCAL_FIDUCIARY_BOARD", _LOCAL)),
    ("EU_LOCAL_BOARD_DB", "ACCOUNTING_ASSUMPTION_CHANGE"): (
        ("advise", "ACCOUNTING_ACTUARY", "IAS 19 (group and local financial statements)"),
        ("decide", "SPONSOR_FINANCE", "IAS 19: the employer's actuarial assumptions"),
        ("review", "EXTERNAL_AUDITOR", "audit of the sponsor's financial statements"),
        ("record", "SPONSOR_FINANCE", "sponsor accounting policy and assumptions paper")),
    ("EU_LOCAL_BOARD_DB", "LIQUIDITY_BUFFER_CHANGE"): (
        ("decide", "TREASURY_ALCO", "sponsor bank's own liquidity policy (internal governance)"),
        ("record", "TREASURY_ALCO", "ALCO minutes")),
    ("DC_GOVERNANCE", "DEFAULT_FUND_CHANGE"): (
        ("advise", "INVESTMENT_ADVISER", "DC governance terms of reference (synthetic)"),
        ("decide", "DC_GOVERNANCE_COMMITTEE", "DC governance terms of reference (synthetic)"),
        ("record", "DC_GOVERNANCE_COMMITTEE", "committee minutes and default fund statement")),
    ("DC_GOVERNANCE", "CONTRIBUTION_REMITTANCE_BREACH"): (
        ("decide", "DC_GOVERNANCE_COMMITTEE", "payment-failure reporting duty (Chapter 2 sources)"),
        ("record", "DC_GOVERNANCE_COMMITTEE", "breach log")),
}


def load_fixture() -> dict:
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if fx.get("fixture_version") != FIXTURE_VERSION:
        raise ValueError(f"fixture version {fx.get('fixture_version')!r} != {FIXTURE_VERSION}")
    return fx


def regime_of(setting: str, plan_id: str, fx: dict | None = None) -> str:
    fx = fx or load_fixture()
    for p in fx["settings"][setting]["plans"]:
        if p["plan_id"] == plan_id:
            return p["regime"]
    raise UnknownRouteError(f"plan {plan_id} not in setting {setting}", setting=setting, plan_id=plan_id)


def steps_for(regime: str, decision_type: str) -> tuple[tuple[str, str, str], ...]:
    if regime == "DC_GOVERNANCE" and decision_type in DB_FUNDING_TYPES + ("ACCOUNTING_ASSUMPTION_CHANGE",):
        raise InapplicableDecisionError(
            f"{decision_type} does not exist for a DC arrangement: there are no technical provisions and no sponsor promise to value",
            regime=regime, decision_type=decision_type,
            replacement="route default-fund or contribution-administration items to DC_GOVERNANCE_COMMITTEE")
    key = (regime, decision_type)
    if key not in AUTHORITY:
        raise UnknownRouteError(f"no authority row for {key}; escalate to the committee secretary", regime=regime,
                                decision_type=decision_type)
    return AUTHORITY[key]


# --------------------------------------------------------------------- routing
@dataclass(frozen=True)
class RoutingDecision:
    case_id: str
    outcome: str                     # "ROUTED" or "REJECTED"
    roles: dict = field(default_factory=dict)       # step kind -> role (first occurrence)
    steps: tuple = ()
    requested_by: str | None = None
    error: str | None = None
    message: str = ""

    def owner(self) -> str | None:
        return self.roles.get("decide")


def route(case: dict, fx: dict | None = None) -> RoutingDecision:
    """Route one proposed change to its owner. Never raises; returns a REJECTED decision instead."""
    fx = fx or load_fixture()
    try:
        regime = regime_of(case["setting"], case["plan_id"], fx)
        steps = steps_for(regime, case["decision_type"])
    except MeetingMapError as e:
        return RoutingDecision(case.get("case_id", ""), "REJECTED", requested_by=case.get("requested_by"),
                               error=e.code, message=str(e))
    roles: dict = {}
    for kind, role, _ref in steps:
        roles.setdefault(kind, role)
    approver = case.get("attempted_approver")
    if approver is not None and approver != roles.get("decide"):
        return RoutingDecision(case.get("case_id", ""), "REJECTED", roles, steps, case.get("requested_by"),
                               AuthorityViolationError.code,
                               f"{approver} may not approve {case['decision_type']}; the owner is {roles.get('decide')}")
    return RoutingDecision(case.get("case_id", ""), "ROUTED", roles, steps, case.get("requested_by"))


# --------------------------------------------------------------------- workflow state machine
@dataclass
class Workflow:
    """A proposed change moving through its required steps. state is the index of the next step."""
    regime: str
    decision_type: str
    requested_by: str
    steps: tuple = ()
    position: int = 0
    log: list = field(default_factory=list)
    status: str = "PROPOSED"

    @classmethod
    def open(cls, regime: str, decision_type: str, requested_by: str) -> "Workflow":
        if requested_by not in ROLES:
            raise UnknownRouteError(f"unknown role {requested_by}")
        wf = cls(regime, decision_type, requested_by, steps_for(regime, decision_type))
        wf.log.append(("PROPOSED", requested_by, "request"))
        return wf

    def expected(self) -> tuple[str, str, str] | None:
        return self.steps[self.position] if self.position < len(self.steps) else None

    def act(self, actor: str, kind: str, outcome: str = "yes") -> str:
        if self.status in ("EFFECTIVE", "DECLINED"):
            raise OutOfOrderError(f"workflow already {self.status}", actor=actor, kind=kind)
        if kind not in STEP_KINDS:
            raise ValueError(f"unknown step kind {kind}")
        exp = self.expected()
        owners_of_kind = {r for k, r, _ in self.steps if k == kind}
        if not owners_of_kind:
            raise OutOfOrderError(f"step {kind} is not part of {self.decision_type}", actor=actor, kind=kind)
        if actor not in owners_of_kind:
            raise AuthorityViolationError(f"{actor} may not {kind} {self.decision_type}; required: {sorted(owners_of_kind)}",
                                          actor=actor, kind=kind, required=sorted(owners_of_kind))
        if exp is None or (kind, actor) != exp[:2]:
            raise OutOfOrderError(f"{actor} {kind} attempted before {exp[0] if exp else 'nothing'} by {exp[1] if exp else '-'}",
                                  actor=actor, kind=kind, expected=exp)
        self.position += 1
        self.log.append((kind.upper(), actor, outcome))
        if kind in ("agree", "decide") and outcome == "no":
            self.status = "DECLINED"
        elif self.position == len(self.steps):
            self.status = "EFFECTIVE"
        else:
            self.status = f"AFTER_{kind.upper()}"
        return self.status


def run_happy_path(regime: str, decision_type: str, requested_by: str) -> Workflow:
    wf = Workflow.open(regime, decision_type, requested_by)
    for kind, role, _ in wf.steps:
        wf.act(role, kind)
    return wf


# --------------------------------------------------------------------- arithmetic used by the agenda
def _frac(x) -> Fraction:
    if isinstance(x, float):
        raise TypeError("floats are not accepted; pass strings or integers")
    return Fraction(str(x))


def fmt_m(x: Fraction, signed: bool = False) -> str:
    d = (Decimal(x.numerator) / Decimal(x.denominator)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    s = f"{d:.2f}m"
    return ("+" + s) if signed and d > 0 else s


def fmt_pct(x: Fraction) -> str:
    d = (Decimal((x * 100).numerator) / Decimal((x * 100).denominator)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{d:.2f}%"


def movement(fx: dict | None = None) -> dict:
    fx = fx or load_fixture()
    m = fx["movement"]
    a0, o0, a1, o1 = (_frac(m["open"]["assets"]), _frac(m["open"]["obligations"]),
                      _frac(m["close"]["assets"]), _frac(m["close"]["obligations"]))
    return {"deficit_open": fmt_m(o0 - a0), "deficit_close": fmt_m(o1 - a1),
            "deficit_change": fmt_m((o1 - a1) - (o0 - a0), True), "ratio_open": fmt_pct(a0 / o0),
            "ratio_close": fmt_pct(a1 / o1), "asset_change": fmt_m(a1 - a0, True),
            "obligation_change": fmt_m(o1 - o0, True), "asset_change_pct": fmt_pct((a1 - a0) / a0),
            "obligation_change_pct": fmt_pct((o1 - o0) / o0), "_exact": (a0, o0, a1, o1)}


def recovery_illustration(fx: dict | None = None) -> dict:
    """What Treasury must plan for if trustees re-spread the estimated deficit over the same years.
    Illustration only: the trustees, not Treasury, decide the recovery plan (s.226) with employer agreement."""
    fx = fx or load_fixture()
    rp = fx["recovery_plan"]
    a0, o0, a1, o1 = movement(fx)["_exact"]
    cur = _frac(rp["annual_contribution"])
    new = (o1 - a1) / rp["years"]
    return {"current_annual": fmt_m(cur), "spread_13_over_4": fmt_m(new), "extra_per_year": fmt_m(new - cur),
            "extra_over_4": fmt_m((new - cur) * rp["years"])}


def mortality_effect(fx: dict | None = None) -> dict:
    fx = fx or load_fixture()
    a0, o0, a1, o1 = movement(fx)["_exact"]
    o2 = o1 * (1 + _frac(fx["mortality_update"]["obligation_uplift"]))
    return {"obligation_after": fmt_m(o2), "ratio_after": fmt_pct(a1 / o2), "deficit_after": fmt_m(o2 - a1)}


# --------------------------------------------------------------------- agenda
ROOM_DECISIONS = {
    "TRUSTEE_BOARD": ("Note the rolled estimate; decide whether to commission an interim valuation or revisit the recovery plan with actuarial advice",
                      ("FUNDING_ASSUMPTION_CHANGE", "RECOVERY_PLAN_CHANGE"), ("ACCOUNTING_ASSUMPTION_CHANGE", "LIQUIDITY_BUFFER_CHANGE")),
    "SPONSOR_FINANCE": ("Request the accounting-basis position; prepare the employer's view on any trustee proposal",
                        ("ACCOUNTING_ASSUMPTION_CHANGE",), ("FUNDING_ASSUMPTION_CHANGE", "RECOVERY_PLAN_CHANGE")),
    "TREASURY_ALCO": ("Size the liquidity buffer for possible higher contributions; do not treat the estimate as a call",
                      ("LIQUIDITY_BUFFER_CHANGE",), ("FUNDING_ASSUMPTION_CHANGE", "RECOVERY_PLAN_CHANGE", "ACCOUNTING_ASSUMPTION_CHANGE")),
    "SCHEME_ACTUARY": ("Confirm the roll-forward stays within method tolerance; advise whether assumptions need review",
                       (), ("FUNDING_ASSUMPTION_CHANGE", "RECOVERY_PLAN_CHANGE")),
}


@dataclass(frozen=True)
class AgendaItem:
    room: str
    plan_id: str
    question: str
    artefact: str
    purpose: str
    decision: str
    may_decide: tuple
    may_not_decide: tuple
    status: str = "ON_AGENDA"


def build_agenda(setting: str, fx: dict | None = None) -> list[AgendaItem]:
    fx = fx or load_fixture()
    items: list[AgendaItem] = []
    qs = fx["role_questions"]
    for p in fx["settings"][setting]["plans"]:
        if p["regime"] == "DC_GOVERNANCE":
            for room in ROOM_DECISIONS:
                items.append(AgendaItem(room, p["plan_id"], "n/a", "n/a", "n/a", "Funding agenda item withdrawn: DC plan",
                                        (), DB_FUNDING_TYPES, "WITHDRAWN_INAPPLICABLE"))
            items.append(AgendaItem("DC_GOVERNANCE_COMMITTEE", p["plan_id"],
                                    "Were contributions remitted on time and is the default fund still suitable for members?",
                                    "contribution remittance log and default fund review", "DC_MEMBER_OUTCOMES",
                                    "Decide default-fund changes; log and report remittance failures",
                                    ("DEFAULT_FUND_CHANGE", "CONTRIBUTION_REMITTANCE_BREACH"), DB_FUNDING_TYPES))
            continue
        for room, (decision, may, may_not) in ROOM_DECISIONS.items():
            r = room
            if p["regime"] == "EU_LOCAL_BOARD_DB" and room in ("TRUSTEE_BOARD", "SCHEME_ACTUARY"):
                r = "LOCAL_FIDUCIARY_BOARD" if room == "TRUSTEE_BOARD" else "LOCAL_ACTUARY"
            q = qs[room]
            may_decide = tuple(dt for (rg, dt), steps in AUTHORITY.items()
                               if rg == p["regime"] and any(k == "decide" and role == r for k, role, _ in steps))
            items.append(AgendaItem(r, p["plan_id"], q["question"], q["artefact"], q["purpose"], decision,
                                    may_decide, tuple(x for x in may_not if x not in may_decide)))
    return items


# --------------------------------------------------------------------- planted teaching bugs
def route_naive_by_sender(case: dict) -> RoutingDecision:
    """PLANTED BUG: routes the change to whoever requested it (the dashboard's audience).
    Treasury asked, so Treasury 'owns' a trustee funding assumption. Never use."""
    return RoutingDecision(case.get("case_id", ""), "ROUTED", {"decide": case["requested_by"]}, (),
                           case["requested_by"])


def approve_on_actuarial_advice(case: dict, fx: dict | None = None) -> RoutingDecision:
    """PLANTED BUG: treats the adviser as the decision-maker (advice mistaken for a decision)."""
    d = route(case, fx)
    if d.outcome != "ROUTED":
        return d
    roles = dict(d.roles)
    if "advise" in roles:
        roles["decide"] = roles["advise"]
    return RoutingDecision(d.case_id, "ROUTED", roles, d.steps, d.requested_by)


# --------------------------------------------------------------------- acceptance challenge and CLI
def acceptance_challenge(fx: dict | None = None) -> dict:
    fx = fx or load_fixture()
    out = {}
    for c in fx["routing_cases"]:
        d = route(c, fx)
        out[c["case_id"]] = {"outcome": d.outcome, "owner": d.owner(), "error": d.error}
    passed = all(_matches(route(c, fx), c["expect"]) for c in fx["routing_cases"])
    out["passed"] = passed
    return out


def _matches(d: RoutingDecision, expect: dict) -> bool:
    if d.outcome != expect["outcome"]:
        return False
    if d.outcome == "REJECTED":
        return d.error == expect["error"]
    return all(d.roles.get(k) == v for k, v in expect.items() if k != "outcome")


def main() -> None:
    fx = load_fixture()
    mv = movement(fx)
    print(f"Movement MLDB: deficit {mv['deficit_open']} -> {mv['deficit_close']} ({mv['deficit_change']}); "
          f"funded {mv['ratio_open']} -> {mv['ratio_close']}")
    print("Recovery illustration:", recovery_illustration(fx))
    print("Mortality update:", mortality_effect(fx))
    for setting in ("MERCIA", "AURELIA", "NORTHBRIDGE"):
        print(f"\nAgenda - {setting}")
        for it in build_agenda(setting, fx):
            print(f"  [{it.status}] {it.room:<24} {it.plan_id:<7} {it.decision}")
    print("\nRouting cases")
    for c in fx["routing_cases"]:
        d = route(c, fx)
        print(f"  {c['case_id']} {c['decision_type']:<30} requested_by={c['requested_by']:<16} -> {d.outcome} "
              f"owner={d.owner()} error={d.error}")
    print("\nAcceptance challenge passed:", acceptance_challenge(fx)["passed"])


if __name__ == "__main__":
    if "--json" in sys.argv:
        fx = load_fixture()
        mv = movement(fx); mv.pop("_exact")
        print(json.dumps({"movement": mv, "recovery": recovery_illustration(fx), "mortality": mortality_effect(fx),
                          "acceptance": acceptance_challenge(fx)}, indent=2))
    else:
        main()
