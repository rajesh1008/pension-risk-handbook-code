"""Independent oracle for starter.py.

Written without importing starter.py and without fractions: it uses decimal
arithmetic with explicit rounding so that a disagreement between the two
implementations localises a fault rather than repeating it.

Units: all amounts are millions of the plan's reporting currency (GBP m for the
Mercia Legacy DB Plan). Funded percentage = 100 x assets / obligations.
Evidence label: derived under stated assumptions (synthetic teaching fixture).
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, asdict
from decimal import Decimal, ROUND_HALF_UP, getcontext

getcontext().prec = 28
CENT = Decimal("0.01")


@dataclass(frozen=True)
class Position:
    label: str
    assets_m: Decimal
    obligations_m: Decimal

    def __post_init__(self):
        if self.obligations_m <= 0:
            raise ValueError(f"{self.label}: obligation must be positive; got {self.obligations_m}")
        if self.assets_m < 0:
            raise ValueError(f"{self.label}: assets cannot be negative; got {self.assets_m}")

    @property
    def deficit_m(self) -> Decimal:
        return self.obligations_m - self.assets_m

    @property
    def funded_pct(self) -> Decimal:
        return (Decimal(100) * self.assets_m / self.obligations_m).quantize(CENT, ROUND_HALF_UP)


def d(x) -> Decimal:
    return Decimal(str(x))


BEFORE = Position("31 Mar 2026 (certified)", d(90), d(100))
AFTER = Position("30 Jun 2026 (rolled estimate)", d(93), d(106))


def headline(before: Position = BEFORE, after: Position = AFTER) -> dict:
    asset_return_pct = ((after.assets_m - before.assets_m) * 100 / before.assets_m).quantize(CENT, ROUND_HALF_UP)
    obligation_growth_pct = ((after.obligations_m - before.obligations_m) * 100 / before.obligations_m).quantize(CENT, ROUND_HALF_UP)
    return {
        "deficit_before_m": str(before.deficit_m),
        "deficit_after_m": str(after.deficit_m),
        "deficit_change_m": str(after.deficit_m - before.deficit_m),
        "funded_before_pct": str(before.funded_pct),
        "funded_after_pct": str(after.funded_pct),
        "asset_change_pct": str(asset_return_pct),
        "obligation_change_pct": str(obligation_growth_pct),
        "line": f"Deficit {after.deficit_m}m; funded {after.funded_pct}%",
    }


def sensitivities(before: Position = BEFORE, after: Position = AFTER) -> list[dict]:
    """Vary ONE assumption at a time from the 'after' position."""
    rows = []
    # 1. Asset return: what if assets had risen to 96 instead of 93?
    for assets in (d(93), d(96), d("95.4")):
        p = Position(f"assets {assets}", assets, after.obligations_m)
        rows.append({"varied": "asset value", "assets_m": str(assets), "obligations_m": str(after.obligations_m),
                     "deficit_m": str(p.deficit_m), "funded_pct": str(p.funded_pct)})
    # 2. Obligation change: what if obligations had risen to 103 instead of 106?
    for obl in (d(106), d(103), d("103.33")):
        p = Position(f"obligations {obl}", after.assets_m, obl)
        rows.append({"varied": "obligation value", "assets_m": str(after.assets_m), "obligations_m": str(obl),
                     "deficit_m": str(p.deficit_m), "funded_pct": str(p.funded_pct)})
    # 3. Equal benefit payment of 5m paid from assets and discharging 5m of obligation.
    for pay in (d(0), d(5)):
        p = Position(f"pay {pay}", after.assets_m - pay, after.obligations_m - pay)
        rows.append({"varied": "equal benefit payment", "payment_m": str(pay), "assets_m": str(p.assets_m),
                     "obligations_m": str(p.obligations_m), "deficit_m": str(p.deficit_m), "funded_pct": str(p.funded_pct)})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true", help="emit machine-readable output")
    args = ap.parse_args(argv)
    h, s = headline(), sensitivities()
    if args.json:
        print(json.dumps({"headline": h, "sensitivities": s}, indent=2))
    else:
        print(h["line"])
        print(f"Asset change {h['asset_change_pct']}%; obligation change {h['obligation_change_pct']}%; "
              f"funded {h['funded_before_pct']}% -> {h['funded_after_pct']}%")
        for r in s:
            print(" | ".join(f"{k}={v}" for k, v in r.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
