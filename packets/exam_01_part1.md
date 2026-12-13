# Part 1 Applied Examination — Exam 1 (Chapters 1–5) · Learner packet

*The Pension Risk and Dashboard Analysis Handbook* · Rajesh Ranjan Mahapatra · AI Practitioner Playbooks
Packet version EXAM1-1.0.0 · Case fixture: synthetic (Mercia Clearing Bank, Northbridge Retail Bank) · Do not open `assessor/exam_01_part1_key.md` until you have finished.

## Performance to elicit
**Explain the desk decision to a new joiner using a hand trace.** You are the analyst who prepared Mercia's September pack. A new joiner, intelligent but new to pensions and banking, must be able to follow your explanation of what moved, what the figures mean, who decides what next and what the evidence cannot tell us.

## Prerequisites
Chapters 1–5 completed, including the readiness gates in Sessions 3.9, 4.9 and 5.9. You should be able to build a funding card (Session 4.9), route a decision with the meeting map (Session 5.6) and state the difference between a certified valuation and a rolled estimate (Session 1.4).

## Time and permitted aids
- **Time:** 90 minutes (60 minutes for the main case, 30 for the changed reassessment if your assessor issues it).
- **Permitted:** pencil and paper or a plain text editor, a basic calculator, this packet. You may run `python3 code/ch04_funding_card/funding_card.py` and `python3 code/ch05_meeting_map/meeting_map.py` to inspect the labs but **not** to compute the case figures; the point is a hand trace.
- **Not permitted:** the book's manuscript, the exercises' model answers, the assessor key.

## The case packet
All figures GBP millions, synthetic. Plan: Mercia Legacy DB Plan (MLDB), closed to future accrual. Funding basis FV-2026.1 unless stated. Recovery plan agreed after the March valuation: £2.50m a year for four years.

| Item | Date | Status | Assets | Obligations | Basis |
|---|---|---|---|---|---|
| E1 | 2026-03-31 | certified valuation | 90.0 | 100.0 | FV-2026.1 |
| E2 | 2026-06-30 | rolled estimate (RF-METHOD-MLDB-2026-01) | 93.0 | 106.0 | FV-2026.1 |
| E3 | 2026-09-30 | rolled estimate (RF-METHOD-MLDB-2026-01) | 91.8 | 102.0 | FV-2026.1 |
| E4 | 2026-09-30 | sponsor accounting figure (IAS 19) | 91.8 | 96.4 | ACC-HQCB |

Events between 30 June and 30 September 2026 (from the custodian, the investment manager and Treasury):
- **V1.** Long-term gilt yields rose; the Scheme Actuary's roll-forward lowered the obligation from 106.0 to 102.0.
- **V2.** The plan's liability hedge lost value as yields rose; the plan met a collateral call of 2.4 from its own cash. Growth assets rose slightly. Custodian total at 30 September: 91.8.
- **V3.** On 6 October Treasury emailed: "On our market curve the deficit is only 6.1m. ALCO approves showing 6.1m as the plan deficit in all October packs."
- **V4.** Northbridge's DC governance committee secretary asks for "the same funding tile as Mercia's" for NB-DC.

## Tasks
1. **Drawing (structured).** Draw the funding card for 30 June and 30 September in the eight-part layout of Session 4.9 (ASCII boxes or a structured list). Draw the meeting map for the September movement: four rooms, each with its question, evidence artefact, valuation purpose and decision right.
2. **Arithmetic or event sequence.** Compute, June to September: the change in assets (amount and per cent), in obligations (amount and per cent), the deficit and its change, and the funded ratio and its change in points. Explain, as an event sequence V1 → V2, why the ratio rose although assets fell. Compare the September ratio with March and say whether the position is "back where it was".
3. **Glossary in your own words.** Define, without copying the book: *rolled estimate*, *technical provisions*, *funded ratio*, *signed position*, *recovery plan*, *authority violation*. For each give the easily confused neighbour.
4. **Route V3 and V4.** State the outcome of each request with the meeting map (owner, steps, error if any) and draft the one-paragraph reply to Treasury.
5. **Named owner and one limitation.** Name the owner of the next funding decision and the instrument through which it would act; state one limitation of the September evidence that a sceptical reviewer would raise.
6. **Explanation to the new joiner.** In no more than 250 words, explain the desk decision as you would across the desk.

## Diagnostic bypass route for experienced readers
If you already work with DB funding packs, take this 20-minute diagnostic first. Answer all five without aids:
- D1. 91.8/102.0 as a percentage, and the deficit.
- D2. Which body decides a change from FV-2026.1 to FV-2027.1 at a UK trust-based plan, and which two other acts must surround that decision?
- D3. What the funding card shows for NB-DC.
- D4. Why the 2.4 collateral call is not a sponsor cash outflow.
- D5. One reason 6.1m may not be shown as "the plan deficit".
If all five are correct and your answers name the statutory sections or display states, you may go straight to Part 2 and take only the **changed reassessment version** your assessor issues (30 minutes). If any is wrong, take the full examination.

## Evidence required for progression
A correct drawing, a glossary in your own words, the arithmetic or event sequence, a named owner and one limitation. The assessor marks against a 100-point rubric; mastery is 85/100 with no critical mistake.
