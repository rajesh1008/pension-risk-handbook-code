"""Deterministic blind-retest generator for hidden acceptance case HC-01.

The original hidden case (fixture VS-1.0.0) withholds a *current obligation*: Plan B has only an annual
valuation and no approved interim method. A blind retest must test the same principle - never turn missing
evidence into zero, publish what is dated, hold what is not aligned - without letting a learner pattern-match
the original numbers. This generator therefore changes the plan IDs, dates and amounts and, by default,
changes WHICH side of the ratio is missing:

  MISSING_ASSET_FEED      (default) Plan Y has an approved roll-forward obligation for the position date but the
                          custodian statement for that date has not arrived by the known-at cutoff.
  NO_INTERIM_METHOD       Same shape as the original case, with fresh IDs, dates and numbers.

Outputs (all synthetic):
  * a learner packet (Markdown) and a SQL seed that loads into code/vertical_slice/schema.sql;
  * an assessor key (JSON + Markdown) computed by independent hand formulas in this file, NOT by workflow.py.

Usage:
  python3 code/vertical_slice/blind_retest.py                # seed 2027, writes packets/ and assessor/
  python3 code/vertical_slice/blind_retest.py --seed 7 --variant NO_INTERIM_METHOD --stdout
"""
from __future__ import annotations

import argparse
import json
import random
import string
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CENT = Decimal("0.01")
GENERATOR_VERSION = "BR-1.0.0"
VARIANTS = ("MISSING_ASSET_FEED", "NO_INTERIM_METHOD")
RESERVED_IDS = {"MLDB", "MSPA", "MSPB"}


def pct(a: Decimal, l: Decimal) -> Decimal:
    return (Decimal(100) * a / l).quantize(CENT, ROUND_HALF_UP)


def month_end(y: int, m: int) -> date:
    first_next = date(y + (m == 12), m % 12 + 1, 1)
    return first_next - timedelta(days=1)


@dataclass(frozen=True)
class BlindCase:
    seed: int
    variant: str
    plan_x: str
    plan_y: str
    position_date: str
    known_cutoff: str
    x_valuation_date: str
    y_valuation_date: str
    x_assets: Decimal
    x_certified: Decimal
    x_estimate: Decimal
    y_assets_now: Decimal | None
    y_assets_prev: Decimal
    y_prev_date: str
    y_certified: Decimal
    y_estimate: Decimal | None       # approved (MISSING_ASSET_FEED) or unapproved proxy (NO_INTERIM_METHOD)


def generate(seed: int = 2027, variant: str = "MISSING_ASSET_FEED") -> BlindCase:
    if variant not in VARIANTS:
        raise ValueError(f"variant must be one of {VARIANTS}")
    rng = random.Random(f"{GENERATOR_VERSION}|{seed}|{variant}")
    ids = set()
    while len(ids) < 2:
        cand = "M" + "".join(rng.choice(string.ascii_uppercase) for _ in range(3))
        if cand not in RESERVED_IDS:
            ids.add(cand)
    plan_x, plan_y = sorted(ids)
    year = 2027 + rng.randint(0, 2)
    q_month = rng.choice((3, 6, 9, 12))
    pos = month_end(year, q_month)
    prev = month_end(year if q_month > 1 else year - 1, q_month - 1 if q_month > 1 else 12)
    cutoff = pos + timedelta(days=rng.randint(8, 12))
    x_val = month_end(year - 1 if q_month <= 3 else year, 3 if q_month > 3 else 12)
    y_val = month_end(year - 1, 12)
    d = lambda lo, hi: Decimal(rng.randint(lo * 10, hi * 10)) / 10
    x_cert = d(55, 140)
    x_est = (x_cert * (Decimal(1) + Decimal(rng.randint(-40, 60)) / 1000)).quantize(Decimal("0.1"))
    x_assets = (x_est * Decimal(rng.randint(820, 1080)) / 1000).quantize(Decimal("0.1"))
    y_cert = d(20, 80)
    y_prev = (y_cert * Decimal(rng.randint(700, 990)) / 1000).quantize(Decimal("0.1"))
    if variant == "MISSING_ASSET_FEED":
        y_est = (y_cert * (Decimal(1) + Decimal(rng.randint(-30, 50)) / 1000)).quantize(Decimal("0.1"))
        y_now = None
    else:
        y_est = (y_cert * (Decimal(1) + Decimal(rng.randint(10, 60)) / 1000)).quantize(Decimal("0.1"))
        y_now = (y_prev * Decimal(rng.randint(980, 1040)) / 1000).quantize(Decimal("0.1"))
    return BlindCase(seed, variant, plan_x, plan_y, pos.isoformat(), cutoff.isoformat(), x_val.isoformat(),
                     y_val.isoformat(), x_assets, x_cert, x_est, y_now, y_prev, prev.isoformat(), y_cert, y_est)


def to_sql(c: BlindCase) -> str:
    """SQL seed compatible with code/vertical_slice/schema.sql."""
    q = lambda v: "NULL" if v is None else (f"'{v}'" if isinstance(v, str) else str(v))
    x_known = (date.fromisoformat(c.x_valuation_date) + timedelta(days=50)).isoformat()
    y_known = (date.fromisoformat(c.y_valuation_date) + timedelta(days=80)).isoformat()
    pos_known = (date.fromisoformat(c.position_date) + timedelta(days=3)).isoformat()
    est_known = (date.fromisoformat(c.position_date) + timedelta(days=6)).isoformat()
    prev_known = (date.fromisoformat(c.y_prev_date) + timedelta(days=3)).isoformat()
    y_interim = 1 if c.variant == "MISSING_ASSET_FEED" else 0
    y_ref = f"'RF-METHOD-{c.plan_y}-01'" if y_interim else "NULL"
    rows = [
        f"-- Blind retest seed {GENERATOR_VERSION} seed={c.seed} variant={c.variant}. Synthetic.",
        "INSERT INTO plans VALUES",
        f" ({q(c.plan_x)},'Mercia Staff Plan {c.plan_x[1:]}','Mercia Clearing Bank plc','DB','closed_to_new','GBP','{c.plan_x} Trustees','TD-{c.plan_x}'),",
        f" ({q(c.plan_y)},'Mercia Staff Plan {c.plan_y[1:]}','Mercia Clearing Bank plc','DB','closed_to_accrual','GBP','{c.plan_y} Trustees','TD-{c.plan_y}');",
        "INSERT INTO valuation_bases VALUES",
        f" ('B-{c.plan_x}','{c.plan_x}','funding','FV-X.1','{c.x_valuation_date}','{c.x_valuation_date}',NULL,1,'RF-METHOD-{c.plan_x}-01','Scheme Actuary','{x_known}','{c.plan_x} valuation report (signed)'),",
        f" ('B-{c.plan_y}','{c.plan_y}','funding','FV-Y.1','{c.y_valuation_date}','{c.y_valuation_date}',NULL,{y_interim},{y_ref},'Scheme Actuary','{y_known}','{c.plan_y} valuation report (signed)');",
        "INSERT INTO asset_positions VALUES",
        f" ('AP-{c.plan_x}-NOW','{c.plan_x}','{c.position_date}','{pos_known}',{c.x_assets},'GBP','Custodian monthly statement',1),",
        f" ('AP-{c.plan_y}-PREV','{c.plan_y}','{c.y_prev_date}','{prev_known}',{c.y_assets_prev},'GBP','Custodian monthly statement',1)"
        + (";" if c.y_assets_now is None else ","),
    ]
    if c.y_assets_now is not None:
        rows.append(f" ('AP-{c.plan_y}-NOW','{c.plan_y}','{c.position_date}','{pos_known}',{c.y_assets_now},'GBP','Custodian monthly statement',1);")
    y_flag = "approved_estimate" if c.variant == "MISSING_ASSET_FEED" else "unapproved_estimate"
    y_sign = f"'Pensions Finance under RF-METHOD-{c.plan_y}-01'" if y_interim else "NULL"
    rows += [
        "INSERT INTO liability_valuations VALUES",
        f" ('LV-{c.plan_x}-C','B-{c.plan_x}','{c.plan_x}','{c.x_valuation_date}',NULL,'{x_known}',{c.x_certified},'GBP','certified','Scheme Actuary','{c.plan_x} valuation report'),",
        f" ('LV-{c.plan_x}-E','B-{c.plan_x}','{c.plan_x}','{c.x_valuation_date}','{c.position_date}','{est_known}',{c.x_estimate},'GBP','approved_estimate','Pensions Finance under RF-METHOD-{c.plan_x}-01','{c.plan_x} roll-forward workbook'),",
        f" ('LV-{c.plan_y}-C','B-{c.plan_y}','{c.plan_y}','{c.y_valuation_date}',NULL,'{y_known}',{c.y_certified},'GBP','certified','Scheme Actuary','{c.plan_y} valuation report'),",
        f" ('LV-{c.plan_y}-E','B-{c.plan_y}','{c.plan_y}','{c.y_valuation_date}','{c.position_date}','{est_known}',{c.y_estimate},'GBP','{y_flag}',{y_sign},'{c.plan_y} estimate workbook');",
    ]
    return "\n".join(rows) + "\n"


def request_for(c: BlindCase) -> dict:
    return {"case_id": f"CASE-BLIND-{c.seed}", "plan_ids": [c.plan_x, c.plan_y], "purpose": "funding",
            "position_date": c.position_date, "known_cutoff": c.known_cutoff,
            "requested_by_role": "Pensions Finance analyst", "committee": "Group Pensions Steering Committee (sponsor)"}


def assessor_key(c: BlindCase) -> dict:
    """Independent disposition from hand formulas (no SQL, no workflow)."""
    x = {"plan_id": c.plan_x, "status": "PUBLISHABLE", "assets_m": str(c.x_assets), "obligation_m": str(c.x_estimate),
         "label": "rolled estimate under approved method", "deficit_m": str(c.x_estimate - c.x_assets),
         "funded_pct": str(pct(c.x_assets, c.x_estimate))}
    if c.variant == "MISSING_ASSET_FEED":
        y = {"plan_id": c.plan_y, "status": "HELD", "reason": "no custodian position for the position date by the cutoff",
             "publish_separately": f"approved estimate obligation {c.y_estimate}m at {c.position_date}; latest received "
                                   f"assets {c.y_assets_prev}m at {c.y_prev_date} (context only, not combined)",
             "route_to": "Custodian relationship manager (via Pensions Finance)"}
        zero_assets = c.x_assets
        zero_obl = c.x_estimate + c.y_estimate
        silent_zero = {"combined_assets_m": str(zero_assets), "combined_obligation_m": str(zero_obl),
                       "combined_funded_pct": str(pct(zero_assets, zero_obl)),
                       "direction": "false ALARM: missing assets treated as zero understate funding"}
    else:
        y = {"plan_id": c.plan_y, "status": "HELD", "reason": "no approved interim method",
             "publish_separately": f"certified obligation {c.y_certified}m as at {c.y_valuation_date}; "
                                   f"assets {c.y_assets_now}m at {c.position_date}",
             "do_not_use": f"unapproved proxy {c.y_estimate}m", "route_to": "Scheme Actuary"}
        zero_assets = c.x_assets + c.y_assets_now
        zero_obl = c.x_estimate
        silent_zero = {"combined_assets_m": str(zero_assets), "combined_obligation_m": str(zero_obl),
                       "combined_funded_pct": str(pct(zero_assets, zero_obl)),
                       "direction": "false COMFORT: missing obligation treated as zero overstates funding"}
    return {"generator": GENERATOR_VERSION, "seed": c.seed, "variant": c.variant, "request": request_for(c),
            "plans": [x, y], "combined": {"status": "HELD", "funded_pct": None},
            "silent_zero_bug_would_show": silent_zero,
            "critical_mistakes": ["combined ratio published", "missing value coerced to zero",
                                  "prior-month assets or unapproved proxy used as current",
                                  "held plan labelled certified or current"]}


def learner_packet(c: BlindCase) -> str:
    lines = [f"# Blind retest packet - hidden case HC-01 (variant hidden) - seed {c.seed}", "",
             "All entities and figures are synthetic. Amounts in GBP millions.", "",
             f"The Group Pensions Steering Committee asks for the current combined funded ratio of {c.plan_x} and "
             f"{c.plan_y} at {c.position_date}. Evidence received by {c.known_cutoff}:", "",
             f"- {c.plan_x}: custodian statement at {c.position_date}: {c.x_assets}m. Funding valuation at "
             f"{c.x_valuation_date}: {c.x_certified}m (signed). Approved roll-forward to {c.position_date}: {c.x_estimate}m."]
    if c.variant == "MISSING_ASSET_FEED":
        lines.append(f"- {c.plan_y}: custodian statement at {c.y_prev_date}: {c.y_assets_prev}m. Funding valuation at "
                     f"{c.y_valuation_date}: {c.y_certified}m (signed); interim method approved. Roll-forward to "
                     f"{c.position_date}: {c.y_estimate}m.")
    else:
        lines.append(f"- {c.plan_y}: custodian statement at {c.position_date}: {c.y_assets_now}m. Funding valuation at "
                     f"{c.y_valuation_date}: {c.y_certified}m (signed). An analyst spreadsheet estimates "
                     f"{c.y_estimate}m at {c.position_date}.")
    lines += ["", "Produce the committee view: what you publish, what you hold, to whom you route each gap, and why."]
    return "\n".join(lines) + "\n"


def key_markdown(k: dict) -> str:
    x, y = k["plans"]
    return "\n".join([
        f"# Assessor key - blind retest of HC-01 (seed {k['seed']}, variant {k['variant']})",
        "<!-- private: never ship with the learner packet -->", "",
        f"- {x['plan_id']}: PUBLISHABLE - assets {x['assets_m']}m, obligation {x['obligation_m']}m ({x['label']}), "
        f"deficit {x['deficit_m']}m, funded {x['funded_pct']}%.",
        f"- {y['plan_id']}: HELD - {y['reason']}. Publish separately: {y['publish_separately']}. Route to {y['route_to']}."
        + (f" Do not use the {y['do_not_use']}." if "do_not_use" in y else ""),
        "- Combined funded ratio: HELD.",
        f"- Silent-zero bug would show {k['silent_zero_bug_would_show']['combined_funded_pct']}% "
        f"({k['silent_zero_bug_would_show']['direction']}).",
        "- Critical mistakes: " + "; ".join(k["critical_mistakes"]) + ".", ""])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Generate a blind-retest packet and separate assessor key")
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--variant", choices=VARIANTS, default="MISSING_ASSET_FEED")
    ap.add_argument("--stdout", action="store_true", help="print packet only; write nothing")
    args = ap.parse_args(argv)
    c = generate(args.seed, args.variant)
    if args.stdout:
        print(learner_packet(c))
        return 0
    (ROOT / "packets").mkdir(exist_ok=True)
    (ROOT / "assessor").mkdir(exist_ok=True)
    (ROOT / "packets" / "hidden_case_01_blind_retest_packet.md").write_text(learner_packet(c))
    (ROOT / "packets" / "hidden_case_01_blind_retest_seed.sql").write_text(to_sql(c))
    k = assessor_key(c)
    (ROOT / "assessor" / "hidden_case_01_blind_retest_key.json").write_text(json.dumps(k, indent=2) + "\n")
    (ROOT / "assessor" / "hidden_case_01_blind_retest_key.md").write_text(key_markdown(k))
    print(f"wrote blind retest seed={c.seed} variant={c.variant} plans={c.plan_x},{c.plan_y} date={c.position_date}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
