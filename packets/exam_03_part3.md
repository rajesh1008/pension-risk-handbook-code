# Part 3 Applied Examination — Exam 3 (Chapters 11–15) · Learner packet

*The Pension Risk and Dashboard Analysis Handbook* · Rajesh Ranjan Mahapatra · AI Practitioner Playbooks
Packet version EXAM3-1.0.0 · Case fixtures: synthetic (CH11-1.0.0 to CH15-1.0.0; Mercia Staff Plan A) · Do not open `assessor/exam_03_part3_key.md` until you have finished.

## Performance to elicit
**Implement a mechanism and assess an alternative.** You are the analyst asked, on 1 October 2026, to give Plan A's trustees a daily obligation line for the year ahead. The 31 March 2026 valuation was signed by the Scheme Actuary on 30 September 2026. You must implement a daily proxy of the technical provisions from the valuation's sensitivities, test it against the independent full-revaluation engine of Chapter 14, assess the linear proxy against the gamma-adjusted one, and recommend one, with its validity range, label and controls. Part of the way through, the examiner will move the scenario to a boundary where the simple approximation fails. You will also be asked to integrate the asset, obligation, funding-bridge and hedge evidence of Chapters 11 to 14, and to keep every estimate visibly distinct from a measurement.

## Prerequisites
Chapters 11–15 completed, including the exit tasks of Sessions 11.10 to 15.10. You should be able to separate investment return from contributions (Chapter 11), trace benefit outflows through an obligation bridge (Chapter 12), reconcile a funded-status bridge (Chapter 13), compute PV01, IE01 and gamma by repricing and a hedge ratio (Chapter 14), and maintain a three-date freshness ledger, composite badge and decision gate (Chapter 15).

## Time and permitted aids
- **Time:** 2 hours 30 minutes (100 minutes for the main case, 20 for the examiner change, 30 for the changed reassessment if your assessor issues it).
- **Permitted:** this packet; the companion code in `code/ch11_asset_data/`, `code/ch12_roll_forward/`, `code/ch13_funding_bridge/`, `code/ch14_hedge_effectiveness/` and `code/ch15_stale_observations/`, including each chapter's `oracle.py` as the separate result; a calculator; the Python standard library.
- **Not permitted:** the manuscript, the exercises' model answers, `planning/_facts_exam03.py`, the assessor key.

## The case packet
Plan: Mercia Staff Plan A (sponsor: Mercia Clearing Bank). Valuation date 31 March 2026; technical provisions 4,784,238.86, signed 30 September 2026. Assets at 31 March 2026 as reported in the Chapter 11 pack: 4,650,000.00, including the private-markets sleeve at 542,000 (rolled forward from the 31 December 2025 NAV). All figures synthetic.

**Reference engine.** The Chapter 14 full-revaluation engine (`code/ch14_hedge_effectiveness/`) prices Plan A's technical provisions on the 31 March 2026 basis under any parallel shock to the nominal curve. Treat it as the reference ("full revaluation") for this examination.

**Replay path.** The fixture CH15-1.0.0 holds a synthetic path of daily cumulative changes in nominal gilt yields for the UK business days of April 2026 (`plan_a.april_2026_daily`). Because the valuation was signed in September, April is a **replay with hindsight**: a test of the method, not a record of what the trustees saw.

**Tolerance.** The trustees' synthetic policy treats a proxy error within 0.25% of the technical provisions as immaterial.

**Notes received**
- **W1 (Chapter 11).** The April 2026 performance report gave Plan A's time-weighted return for the scheme year as 5.6379%. The June report gives 5.3587%. The sponsor's treasury asks why the year "got worse after it ended", and a colleague suggests showing 11.3267% instead, "because it includes the contributions we paid".
- **W2 (Chapter 12).** A junior colleague's prototype daily line rolls the obligation forward for interest and service cost only. The administrator's ledger shows benefits paid of 171,300.00 and a transfer-out settlement of 45,000.00 in the scheme year.
- **W3 (Chapters 13–14).** The trustees want the interest-rate hedge ratio on technical provisions shown beside the daily line, and the LDI fund's daily NAV shown on the same panel. The LDI fund was worth 820,000 at 31 March 2026.
- **W4 (Chapter 15).** The private-markets sleeve last reported a NAV of 520,000 at 31 December 2025, received 25 February 2026; a capital call of 30,000 (15 February) and a distribution of 8,000 (12 March) followed. The synthetic proxy index returned −3.00% over the quarter; the sleeve's synthetic beta is 0.65 and its idiosyncratic quarterly volatility 2.00%; the policy band is 1.645 σ. The March NAV, 529,700, arrived on 20 June 2026.
- **W5 (Chapter 15).** The treasury team asks for the private-markets rebalancing rule (range 8–12% of assets) to fire automatically off the daily line.

## Tasks
1. **Domain model — mechanism specification (20).** Specify the daily proxy: its inputs, each with measurement date, receipt date, state and service-level class; the linear and the gamma-adjusted formulas; the label, display rounding and band; the validity-range rule; and the composite badge for a daily funding level that uses it. State how the estimate and the actuarial figure are kept as separate series.
2. **Quantitative and logical — implement and measure (20).** Implement both proxies from the valuation's sensitivities (compute them by repricing with the Chapter 14 engine). For parallel shocks of ±25, ±50 and ±100 bp give the full-revaluation change, each proxy's error (proxy − full) and whether it is within tolerance; find each proxy's validity range in whole basis points; replay April 2026 and give the largest daily gamma-proxy error. For W4, give the rolled-forward value, the proxy-adjusted value and band, and the three errors against the final NAV. Complete Investigation I4 for the 31 March 2026 estimate rolled forward from the 2025 anchor.
3. **Reproducible implementation (15).** Show the code, commands and fixture versions; quote the Chapter 15 summary fingerprint (`stale_hash`); show your tests passing with warnings treated as errors.
4. **Independent challenge (15).** Reconcile your boundary figures and private-markets figures to the separately computed results in the Chapter 14 and Chapter 15 oracles. Decompose the I4 error. Then show what a reviewer who validated the linear proxy only at ±25 bp would have concluded, and why that conclusion fails.
5. **Operating controls (15).** For W5 and for the daily funding level, state what the decision gate returns and why; list the controls that keep the daily line honest (at least the validity-range monitor, retention and the presentation checker), with owners. Run the Chapter 15 acceptance challenge and report the result and what a numbers-only review would have passed.
6. **Explanation and transfer (15).** In no more than 250 words, recommend a method to the trustees, answering W1 to W3 in passing, with every figure labelled observed or estimated. Then, in no more than 100 words, say what changes for Aurelia Holdings' group dashboard on 1 May 2026 and for Northbridge Retail Bank's DC arrangement.

**Examiner change (issued at 100 minutes).** "The sponsor's risk function asks for the daily line to be used in its ±150 bp stress report." Extend Task 2 to ±150 bp, and revise your recommendation in Task 6 if the result requires it.

## Diagnostic bypass route for experienced readers
If you already build daily liability proxies, take this 20-minute diagnostic first, without aids:
- D1. A 31 March figure stamped "as at 31 March" rests on a 31 December NAV and a year-old actuarial anchor. What does the badge show, and why is the rule worst-not-average?
- D2. The linear proxy's I4 error was smaller than the convexity proxy's. Why is the convexity proxy still the better method?
- D3. Why does a stale NAV flatter the funding level after a market fall, and what must the rebalancing rule do?
- D4. Why is the validity range checked on the cumulative move since the anchor and not on the daily move?
- D5. Name two dashboard defects that pass a numbers-only review, and the checker code for each.
If all five are correct and cite the governing rule, figure or lab code, you may go straight to Part 4 and take only the **changed reassessment version** your assessor issues (30 minutes). If any is wrong, take the full examination.

## Evidence required for progression
Tested code; an independent oracle comparison; an error analysis of both proxies against full revaluation, including the examiner's boundary; and a reasoned method choice with its validity range, label and controls. The assessor marks against a 100-point rubric (20 domain model, 20 quantitative/logical, 15 reproducible implementation, 15 independent challenge, 15 operating controls, 15 explanation/transfer). Mastery is 85/100, at least half the points in every dimension, and no critical mistake.
