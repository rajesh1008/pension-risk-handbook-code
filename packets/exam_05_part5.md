# Part 5 Applied Examination — Exam 5 (Chapters 21–25) · Learner packet

*The Pension Risk and Dashboard Analysis Handbook* · Rajesh Ranjan Mahapatra · AI Practitioner Playbooks
Packet version EXAM5-1.0.0 · Case fixture: synthetic (CH25-1.0.0, scenario block exam5; Mercia Legacy DB Plan) · Do not open `assessor/exam_05_part5_key.md` until you have finished.

## Performance to elicit
**Run an assisted reporting cycle under pressure.** You are the pensions risk analyst supporting a committee this book has not described: the Mercia Legacy DB Plan Trustee Board's Funding and Risk Committee. Its September pack reports the plan at 30 June 2026. The pack cut-off is Wednesday 9 September 2026 at 17:00, the pack is issued on Friday 11 September at 10:00 and the committee meets on Thursday 17 September. In the week before the cut-off the custodian feed freezes and the actuarial roll-forward service fails. You must decide, cell by cell, what may be issued live, what must fall back, and what must be withheld; establish whether every required approval is valid; cost the cycle against a deterministic baseline; and write the note that tells the committee what happened. Part of the way through, the record will change.

## Prerequisites
Chapters 21–25 completed, including the exit tasks of Sessions 21.10 to 25.10. You should be able to apply governed tools with refusal codes and a deterministic baseline (Chapter 21), respect a release rule (Chapter 22), grade a commentary against its evidence (Chapter 23), assign statuses and refuse a figure with a reason (Chapter 24), and apply the operating controls: freshness by source timestamp, frozen detection, retries and circuit breakers, fallback, authority by role and date, and hash-chained records (Chapter 25).

## Time and permitted aids
- **Time:** 2 hours 30 minutes (100 minutes for the main case, 20 for the examiner change, 30 for the changed reassessment if your assessor issues it).
- **Permitted:** this packet; the companion code in code/ch21_governed_tools/ to code/ch25_operating_controls/, including code/ch25_operating_controls/oracle.py as the separate result; a calculator; the Python standard library.
- **Not permitted:** the manuscript, the exercises' model answers, planning/_facts_exam05.py, the assessor key.

## The case packet
Plan: Mercia Legacy DB Plan (sponsor: Mercia Clearing Bank). Reporting date 30 June 2026. All figures synthetic, GBP unless stated.

**Cells the pack must carry.** Assets at 30 June 2026, 828,600.00, FINAL (custodian statement). Technical provisions at 30 June 2026 by roll-forward, 917,950.00, ESTIMATE, produced by the roll-forward service DEP-ROLLFWD; if the service is unavailable the deterministic fallback is the signed technical provisions at 31 March 2026, 911,833.76, FINAL (file AF-MLDB-TP-2026-03-31-v2). Funding level and deficit on technical provisions, derived from assets and the roll-forward. Hedge ratio, 90.80%, ESTIMATE, from the hedge model on the daily feed. IAS 19 obligation at 30 June 2026, 851,300.00, ESTIMATE, from the sponsor actuarial adviser's file. Daily fund index (latest), from the custodian feed. Commentary, drafted by the assistant and graded (assisted only).

**Custodian feed FEED-MLDB-CUST** (index; due by 09:30 on the next business day; tolerance 2 business days; Monday 31 August 2026 is a bank holiday).

| Business date | Value | Source timestamp | Arrived |
|---|---|---|---|
| Thu 27 Aug | 101.2405 | 27 Aug 18:05 | 28 Aug 08:45 |
| Fri 28 Aug | 101.2486 | 28 Aug 18:05 | 1 Sep 08:45 |
| Tue 1 Sep | 101.2243 | 1 Sep 18:05 | 2 Sep 08:45 |
| Wed 2 Sep | 101.2567 | 2 Sep 18:05 | 3 Sep 08:45 |
| Thu 3 Sep | 101.2567 | 2 Sep 18:05 | 4 Sep 08:45 |
| Fri 4 Sep | 101.2567 | 2 Sep 18:05 | 7 Sep 08:45 |
| Mon 7 Sep | 101.2567 | 2 Sep 18:05 | 8 Sep 08:45 |
| Tue 8 Sep | 101.2405 | 8 Sep 18:05 | 9 Sep 08:45 |

A backfill arrived at 15:30 on 8 September with genuine observations for 3, 4 and 7 September.

**Roll-forward service DEP-ROLLFWD** (at most 3 retries after the first call). Calls on 8 September at 10:00, 10:15, 10:45 and 11:45: all FAIL. Call on 9 September at 13:00: OK.

**Breaker actions recorded.** FEED-MLDB-CUST half-open 8 Sep 15:30 by W. Penrose; closed 9 Sep 09:10 by N. Brennan. DEP-ROLLFWD half-open 9 Sep 13:00 by A. Okafor; closed 9 Sep 13:30 by N. Brennan.

**Authority register.** G. Harlow, Chair of Trustees (TRUSTEE_CHAIR_MLDB), from 1 Jan 2024. A. Okafor, Scheme Actuary, from 1 Apr 2023. W. Penrose, Scheme Secretary (SCHEME_SECRETARY_MLDB), from 1 Jan 2025. N. Brennan, Head of Operational Risk (OPERATIONAL_RISK), from 1 Jun 2024.

**Approvals recorded.** TP_ESTIMATE by A. Okafor, 9 Sep 13:40. COMMENTARY by G. Harlow, 10 Sep 11:20. ISSUE by W. Penrose, 11 Sep 10:00. Approval rule: COMMENTARY and ISSUE are always required; TP_ESTIMATE is required only if the roll-forward figure is live in the pack. An approval is valid only if the approver holds the role on the date of approval and its receipt is in the cycle's hash-chained trace.

**Cycle steps and cost model.** Eight steps, S1 ingest feed (5 human minutes, 40 machine seconds; baseline 45 minutes), S2 roll forward technical provisions (10, 120; 90), S3 estimate hedge ratio (5, 60; 60), S4 load IAS 19 file (5, 20; 30), S5 assemble and validate panels (15, 30; 120), S6 draft and grade commentary (20, 90; 150), S7 approvals (30, 0; 30), S8 issue pack (10, 10; 25). Each failed dependency call before the cut-off adds 120 machine seconds. Human time £1.60 a minute; machine time £0.004 a second. Recovery minutes per incident: frozen feed 25, failed dependency 40, missing receipt 20, lapsed authority 15. The baseline is the same cycle run by hand, with no assistant.

**Notes received**
- **W1 (dashboard lead, 7 Sep).** "The custodian file has arrived on time every morning this week. Publish the hedge ratio and the daily index as usual."
- **W2 (trustee, 8 Sep).** "The roll-forward is down. Just divide the June assets by the March technical provisions and show that funding level."
- **W3 (developer, 8 Sep).** "Keep retrying the roll-forward every fifteen minutes until it works; don't open a breaker for a timeout."
- **W4 (scheme secretary, 9 Sep).** "If the approvals are late we can issue on time and collect them afterwards."
- **W5 (finance, 11 Sep).** "Report that the assistant saved us the whole baseline cost."

## Tasks
1. **Domain model (20).** For each of the eight cells, state the controls that govern it (freshness, dependency, derivation, approval) and the states it can take (live, fallback, withheld, stale). Classify W1 to W5 as acceptable, acceptable with conditions, or refused, with the rule that decides each.
2. **Quantitative and logical (20).** Determine when the feed was declared frozen and why then; its staleness at the cut-off; when the roll-forward was declared failed and whether it recovered before the cut-off; the breaker states at the cut-off; each cell's state, value and status; the funding level and deficit if they may be shown; which approvals are required and whether each is valid; and the cycle status.
3. **Reproducible implementation (15).** Run the cycle with the Chapter 25 engine, state the commands and versions, quote the engine fingerprint and the trace head and length, and show the Chapter 25 tests passing with warnings treated as errors.
4. **Independent challenge (15).** Compare the assisted cycle with the deterministic baseline cell by cell; run the Chapter 25 oracle and report check O25; and say what freshness-by-arrival (planted bug b) would have done to this cycle.
5. **Quantified residuals and controls (15).** List each incident with its recovery minutes; compute the assisted cost, the baseline cost and the difference; answer W5; and name the open risks and owners.
6. **Explanation and defensible hold (15).** Write the issue note for the committee (no more than 200 words) stating what is live, what fell back or was withheld and why, and on whose authority the pack was issued. Then, in no more than 100 words, say how the same controls would apply to Northbridge's DC dashboard.

**Examiner change (issued at 100 minutes).** Two things arrive together. Z1: a storage fault has lost the trace entry recording A. Okafor's TP_ESTIMATE approval; his email to the secretary, sent at 13:41 on 9 September, survives and states the approval and its time. Z2: G. Harlow's term as chair ended on 9 September 2026; B. Okoro became Chair of Trustees on 10 September and approved the commentary at 09:30 on 11 September. Rerun Task 2 for the approvals and status, revise the cost in Task 5, and revise the note in Task 6.

## Diagnostic bypass route for experienced readers
A reader who believes Chapters 21–25 are already mastered may attempt this 20-minute diagnostic first. Five of five correct, with working, permits moving to Part 6 and taking this examination later as a capstone; any miss means taking the full examination now.
- **D1.** Give the date and time the feed is declared frozen, and the three observations that trigger it.
- **D2.** Give the time the roll-forward is declared failed, and the rule that decides that time.
- **D3.** Give the funding level and deficit at the cut-off, with status, or state why they must be withheld.
- **D4.** Say who may close each breaker, and give the time each closed.
- **D5.** Give the assisted cost, the baseline cost and the difference, showing the arithmetic.

## Evidence required for progression
Mastery requires 85/100 overall, at least 50% in every dimension, and no critical mistake (see the assessor's rubric). Submit: your cell-control map and W classification (Task 1); the cycle results before and after the examiner change, with commands and trace heads (Tasks 2–3); the baseline comparison and oracle output (Task 4); the incident and cost table (Task 5); and the issue note and transfer paragraph (Task 6).
