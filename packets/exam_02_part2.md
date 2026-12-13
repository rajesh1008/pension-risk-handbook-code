# Part 2 Applied Examination — Exam 2 (Chapters 6–10) · Learner packet

*The Pension Risk and Dashboard Analysis Handbook* · Rajesh Ranjan Mahapatra · AI Practitioner Playbooks
Packet version EXAM2-1.0.0 · Case fixtures: synthetic (CH6-1.0.0 to CH10-1.0.0; Mercia Legacy DB Plan extract) · Do not open `assessor/exam_02_part2_key.md` until you have finished.

## Performance to elicit
**Rebuild a small case from raw inputs.** You are the analyst who must produce the Mercia Legacy DB Plan (MLDB) five-basis page for the trustees' June pack. You receive the raw extract below, not the lab's clean fixture. Before any figure appears, you must write the data contract, preserve every exception with its owner, rebuild the crosswalk with the Chapter 10 lab, and reconcile your result to a separately computed one. The examiner has planted an ambiguous label, a late observation and a missing unit.

## Prerequisites
Chapters 6–10 completed, including the readiness gates of Sessions 6.10, 7.10, 8.10, 9.10 and 10.10. You should be able to write a data contract (Chapter 6), project a benefit cash-flow schedule (Chapter 7), apply a mortality basis to cash flows rather than to a total (Chapter 8), value cash flows on a curve (Chapter 9), and declare a change of measurement purpose (Chapter 10).

## Time and permitted aids
- **Time:** 2 hours (90 minutes for the main case, 30 for the changed reassessment if your assessor issues it).
- **Permitted:** this packet; the companion code; `python3 code/ch10_measurement_bases/basis_crosswalk.py` and the module's functions; `code/ch10_measurement_bases/oracle.py` as the separate result; a calculator.
- **Not permitted:** the manuscript, the exercises' model answers, `planning/_facts_exam02.py`, the assessor key.

## The case packet
Valuation date 31 March 2026. Plan: MLDB, closed to accrual. All members and figures synthetic. Bases: the five teaching bases of fixture CH10-1.0.0.

**Raw membership extract** (administrator, file dated 30 April 2026):

| Token | Status | Age at 31 Mar 2026 | Pension | First plan year | Months to first increase |
|---|---|---|---|---|---|
| M-2001 | DEFERRED | 62 | 15,893.78 | 4 | — |
| M-2002 | DEFERRED | 59 | 11,678.58 | 7 | — |
| M-2003 | DEFERRED | 55 | 10,053.68 | 11 | — |
| M-2004 | RETIRED | 73 | 15,600.00 | 1 | 12 |
| M-2005 | RETIRED | 70 | 1,075.00 | 1 | 12 |

Deferred pensions are stated as revalued to 31 March 2026. Segment splits (fixed, LPI 5%, LPI 2.5% ×2) are held in the CH9 fixture; your extract must reconcile to them in total.

**Notes received with the extract**
- **X1 (label).** The column header is "Pension" with no frequency. The payroll system pays M-2005 in monthly instalments of 1,075.00; every other row was keyed from the annual pension record.
- **X2 (late observation).** On 20 April 2026 the administrator was notified that M-2004 died on **2 April 2026**. The extract still lists M-2004 as RETIRED. A junior colleague has already deleted M-2004 from a working copy "to keep the data current".
- **X3 (unit).** The custodian's summary line reads: "MLDB total market value 31/03/2026: 820". The statement header, two pages earlier, says "All values in GBP thousands".
- **X4 (request).** Group Finance asks for "one MLDB number" for the bank's capital note, and suggests netting the accounting deficit against "the trustees' figure".

## Tasks
1. **Domain model — data contract (20).** Write the data contract for this extract: field, meaning, unit and frequency, as-at rule, permitted values, owner. Record X1–X3 in an exception register (exception, evidence, decision, owner, status), preserving each exception rather than silently fixing it.
2. **Quantitative and logical — rebuild (20).** Reconcile the extract to the fixture (annual pension by member, total), then produce the five-basis crosswalk for MLDB: liability, surplus, funding ratio, PV01 and data digest, each row with its purpose label and owner. Give the bridges from the accounting figure to the technical provisions and to the buyout estimate.
3. **Reproducible implementation (15).** Show the commands or calls you used, the fixture versions, and the evidence that your run is the one in the pack (digest; test or rerun).
4. **Independent challenge (15).** Reconcile your crosswalk to the separately computed result in `oracle.py` and show the per-member accounting values summing to the plan figure. Then test the colleague's working copy (X2) and a reading of X1 as an annual pension: what each would have shown, and why each must be refused.
5. **Operating controls (15).** For X4 and for any attempt to compare two bases, state which control in the lab blocks the action, what declaration would allow a comparison, and who owns each decision. Name two controls you would add to the June pack process.
6. **Explanation and transfer (15).** In no more than 250 words, explain the page to the trustees. Then, in no more than 100 words, say what changes if the same request arrives for Aurelia's euro plan and for Northbridge.

## Diagnostic bypass route for experienced readers
If you already build valuation inputs, take this 20-minute diagnostic first, without aids:
- D1. A member dies on 2 April; the valuation date is 31 March. In or out of the 31 March data, and where does the death appear?
- D2. Why does "820" with no unit fail a data contract even though the plan "obviously" holds 820,000?
- D3. Name the two figures you must not net for X4, and the rule.
- D4. What does the digest cover, and why is no assumption in it?
- D5. Why may the bridge from accounting to buyout attribute a different curve step in reverse order without any error?
If all five are correct and cite the governing rule or lab error, you may go straight to Part 3 and take only the **changed reassessment version** your assessor issues (30 minutes). If any is wrong, take the full examination.

## Evidence required for progression
An explicit data contract, preserved exceptions with owners, and a reconciliation of your rebuilt result to a separate result. The assessor marks against a 100-point rubric (20 domain model, 20 quantitative/logical, 15 reproducible implementation, 15 independent challenge, 15 operating controls, 15 explanation/transfer). Mastery is 85/100, at least half the points in every dimension, and no critical mistake.
