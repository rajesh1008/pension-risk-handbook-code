# The Pension Risk and Dashboard Analysis Handbook — Companion Code

**Author:** Rajesh Ranjan Mahapatra · **Series:** AI Practitioner Playbooks (Book 03)

Zero-dependency Python 3 standard-library companion repository for all 30 chapters, independent Fraction/Decimal oracles, synthetic fixtures, learner examination packets, advanced intraday liquidity case, and developmental-edit verification suite.

> **Learner safety:** Separate assessor answer keys are deliberately omitted from this public learner repository so every examination, blind retest, and case conference preserves assessment integrity.

## Quickstart (Blank Machine, No Pip Installs Needed)

```bash
python3 code/starter.py
python3 code/starter_oracle.py
python3 code/editorial_verification.py
python3 code/vertical_slice/workflow.py --case opening --trace
python3 code/vertical_slice/workflow.py --case hidden
python3 -W error -m unittest discover -s tests -q
```

## Chapter-Wise Code Index (Chapters 1–30)

| Ch | Chapter Title & Folder | Core Package |
|---|---|---|
| 01 | [A promise payable in future](chapters/ch01/) | `code/starter.py`, `code/starter_oracle.py`, `code/vertical_slice/` |
| 02 | [Defined benefit and defined contribution](chapters/ch02/) | `code/ch02_plan_comparison/` |
| 03 | [Today's value of a future benefit](chapters/ch03/) | `code/ch03_present_value/` |
| 04 | [Assets, obligations and funded status](chapters/ch04/) | `code/ch04_funding_card/` |
| 05 | [Who uses the dashboard](chapters/ch05/) | `code/ch05_meeting_map/` |
| 06 | [Membership data](chapters/ch06/) | `code/ch06_membership_data/` |
| 07 | [Benefit cash-flow projections](chapters/ch07/) | `code/ch07_benefit_schedule/` |
| 08 | [Mortality and longevity](chapters/ch08/) | `code/ch08_mortality/` |
| 09 | [Discount curves and inflation](chapters/ch09/) | `code/ch09_curves/` |
| 10 | [Measurement bases](chapters/ch10/) | `code/ch10_measurement_bases/` |
| 11 | [Asset data and performance](chapters/ch11/) | `code/ch11_asset_data/` |
| 12 | [Liability roll-forward](chapters/ch12/) | `code/ch12_roll_forward/` |
| 13 | [Funding bridge](chapters/ch13/) | `code/ch13_funding_bridge/` |
| 14 | [Hedge effectiveness](chapters/ch14/) | `code/ch14_hedge_effectiveness/` |
| 15 | [Stale observations](chapters/ch15/) | `code/ch15_stale_observations/` |
| 16 | [Accounting presentation](chapters/ch16/) | `code/ch16_accounting_presentation/` |
| 17 | [Liquidity and contributions](chapters/ch17/) | `code/ch17_liquidity_contributions/` |
| 18 | [Composite dashboard](chapters/ch18/) | `code/ch18_composite_dashboard/` |
| 19 | [Attribution and outliers](chapters/ch19/) | `code/ch19_attribution_outliers/` |
| 20 | [Narrative design](chapters/ch20/) | `code/ch20_narrative_design/` |
| 21 | [Agent workflow](chapters/ch21/) | `code/ch21_agent_workflow/` |
| 22 | [Data permission boundaries](chapters/ch22/) | `code/ch22_data_permissions/` |
| 23 | [Evaluation of commentary](chapters/ch23/) | `code/ch23_commentary_eval/` |
| 24 | [Committee pack](chapters/ch24/) | `code/ch24_committee_pack/` |
| 25 | [Operating controls](chapters/ch25/) | `code/ch25_operating_controls/` |
| 26 | [Small plan adaptation](chapters/ch26/) | `code/ch26_small_plan/` |
| 27 | [Comparing jurisdictions](chapters/ch27/) | `code/ch27_jurisdictions/` |
| 28 | [Incident exercise](chapters/ch28/) | `code/ch28_incident_exercise/` |
| 29 | [Independent challenge](chapters/ch29/) | `code/ch29_independent_challenge/` |
| 30 | [Capstone funding review](chapters/ch30/) | `code/ch30_capstone_funding/` |

## Additional Modules & Learner Packets
- **Advanced Intraday Liquidity Case (`ADV-1.0.0` / `ADV-2.0.0`):** [`code/advanced_case/`](code/advanced_case/)
- **Editorial & Technical Verification Suite (Covariance Identity, Equal-Payment Algebra, Strict `PA_CURVE` Pruning, `REV-05`, `NGS-1.1` Period Boundaries):** [`code/editorial_verification.py`](code/editorial_verification.py)
- **Learner Examination & Case-Conference Packets:** [`packets/`](packets/)
