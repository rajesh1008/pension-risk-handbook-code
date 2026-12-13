# Part 4 Applied Examination — Exam 4 (Chapters 16–20) · Learner packet

*The Pension Risk and Dashboard Analysis Handbook* · Rajesh Ranjan Mahapatra · AI Practitioner Playbooks
Packet version EXAM4-1.0.0 · Case fixtures: synthetic (CH16-1.0.0 to CH20-1.0.0; Mercia Staff Plan A, Mercia Legacy DB Plan, Aurelia Holdings, Northbridge DC) · Do not open `assessor/exam_04_part4_key.md` until you have finished.

## Performance to elicit
**Investigate a disputed outcome.** You are the pensions risk analyst to the Mercia Clearing Bank group risk committee. The committee pack closes on Thursday 9 April 2026 and the committee meets on Thursday 16 April. Plan A's funding level on the technical provisions basis rose from 82.44% to 97.19% in the year to 31 March 2026. Two senior people disagree about why, and each has drafted a sentence for the pack. You must set out competing hypotheses, run a test that discriminates between them, quantify the residuals that remain open, and recommend what the pack may say — including, where the evidence does not support a conclusion, a defensible hold. Part of the way through, the evidence will change.

## Prerequisites
Chapters 16–20 completed, including the exit tasks of Sessions 16.10 to 20.10. You should be able to bridge an IAS 19 charge to an ASC 715 net periodic benefit cost (Chapter 16), test same-day collateral liquidity against a cut-off (Chapter 17), build a non-blended dashboard with tie-outs (Chapter 18), route a movement on the scorecard (Chapter 19), and tag, lint and recompose a committee paragraph, including the competing-hypotheses test (Chapter 20).

## Time and permitted aids
- **Time:** 2 hours 30 minutes (100 minutes for the main case, 20 for the examiner change, 30 for the changed reassessment if your assessor issues it).
- **Permitted:** this packet; the companion code in code/ch16_accounting_bases/, code/ch17_liquidity_contributions/, code/ch18_composite_dashboard/, code/ch19_attribution_outliers/ and code/ch20_narrative_design/, including each chapter's oracle.py as the separate result; a calculator; the Python standard library.
- **Not permitted:** the manuscript, the exercises' model answers, planning/_facts_exam04.py, the assessor key.

## The case packet
Plan: Mercia Staff Plan A (sponsor: Mercia Clearing Bank). Year to 31 March 2026. Technical provisions at 31 March 2026: 4,784,238.86; assets 4,650,000.00, including the private-markets sleeve at 542,000.00, rolled forward from the 31 December 2025 NAV. Opening (31 March 2025): assets 4,176,894.00, technical provisions 5,066,309.60. Observed curve moves over the year: nominal +40 bp, implied inflation −10 bp. Cash in the year: employer 446,000.00, members 30,000.00; benefits 171,300.00 and a transfer out of 45,000.00. All figures synthetic. The Chapter 13 funding bridge and the Chapter 20 fixture CH20-1.0.0 are the evidence base.

**Notes received**
- **W1 (finance director).** Proposed pack sentence: "In the year to 31 March 2026 the 40 basis-point rise in gilt yields, captured by our LDI hedge, delivered the 14.75 percentage-point improvement in Plan A's funding level, and the IAS 19 surplus of £340,152.41 (107.89%) confirms that the plan is fully funded."
- **W2 (committee chair).** Proposed pack sentence: "Plan A's funding level on the technical provisions basis improved by 14.75 percentage points over the year to 31 March 2026 because the sponsor paid £446,000.00 of contributions."
- **W3 (group reporting, US parent).** "Why is Plan A's ASC 715 net periodic benefit cost for the year so much lower than the IAS 19 charge? Can we quote the lower one?"
- **W4 (treasury).** "In our stress week the plan closed with coverage of 48.54, so liquidity is fine and need not be in the pack."
- **W5 (dashboard team).** "To save space we propose one colour per plan, the average of its dimension scores."
- **W6 (scheme actuary's note).** "The valuation system changed its curve interpolation in the quarter; the effect on Plan A is 8,500.00, far below any threshold, so we do not propose to mention it."

## Tasks
1. **Domain model — competing hypotheses (20).** State the finance director's and the chair's claims as two hypotheses about the drivers of the 14.75 pp improvement. For each, classify every figure in W1 and W2 by epistemic tag and basis. Explain the interaction between the two drivers: why the effect of each on a funding *ratio* depends on the other, and where the hedge's loss sits in the bridge.
2. **Quantitative and logical — the discriminating rerun (20).** Design and run a test that could refute each hypothesis. Report each driver's Shapley share and its minimum and maximum marginal contribution over all attribution orders, the verdict and the margin. Report the hedge's offset as the evidence allows and label it. Answer W3 with the full bridge from the IAS 19 charge to the ASC 715 cost.
3. **Reproducible implementation (15).** Show the code, commands and fixture versions; quote the Chapter 18, 19 and 20 fingerprints; show your tests passing with warnings treated as errors.
4. **Independent challenge (15).** Lint W1 and W2 with the Chapter 20 linter and report the codes, and what the naive number check says. Reproduce the Shapley figures with the Chapter 20 oracle's subset method. Answer W5 with the Chapter 18 figures and W6 with the Chapter 19 scorecard route, and say what a quantitative-only filter would have done with W6.
5. **Quantified residuals and controls (15).** List the residuals that remain open after your rerun, each with a figure or a statement of why it cannot yet be quantified, and the evidence that would close it. Answer W4 with the Chapter 17 figures. Name the owners and deadlines for every red item in Plan A's dashboard.
6. **Explanation and defensible hold (15).** Write the Plan A pack paragraph (no more than 300 words) that the Chapter 20 linter accepts in the evidence state after the examiner change. Then, in no more than 100 words, say how the same discipline applies to Aurelia UK's deficit growth in the quarter and to Northbridge.

**Examiner change (issued at 100 minutes).** Two things arrive together. Z1: the private-markets manager's 31 March 2026 NAV is 529,700.00. Z2: the scheme actuary withdraws the 31 March 2025 curve pending a fitting correction; the corrected curve will be available on 24 April 2026, after the committee. Rerun Task 2 for Z1; then decide what the 9 April pack may say given Z2, and revise Task 6.

## Diagnostic bypass route for experienced readers
A reader who believes Chapters 16–20 are already mastered may attempt this 20-minute diagnostic first. Five of five correct, with working, permits moving to Part 5 and taking this examination later as a capstone; any miss means taking the full examination now.
- **D1.** Bridge Plan A's IAS 19 charge of 108,879.96 to the ASC 715 net periodic benefit cost in four steps.
- **D2.** Under the 100 bp scenario, give the same-day coverage and shortfall at the 14:00 cut-off, and the stress-week status.
- **D3.** Give the blended plan colour W5 would show for Plan A, its mean score, and what it hides.
- **D4.** Route W6's line on the movement scorecard and give its reasons.
- **D5.** Lint W2 and give the codes; then say in one sentence what the naive check concludes and why that is not enough.

## Evidence required for progression
Mastery requires 85/100 overall, at least 50% in every dimension, and no critical mistake (see the assessor's rubric). Submit: your hypotheses and tags (Task 1); the rerun output before and after Z1, with commands (Tasks 2–3); the lint and oracle outputs (Task 4); the residual table and the liquidity answer (Task 5); and the paragraph with its lint result and your transfer note (Task 6).
