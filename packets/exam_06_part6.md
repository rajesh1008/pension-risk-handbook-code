# Part 6 Applied Examination — Exam 6 (Chapters 26–30) · Learner packet

*The Pension Risk and Dashboard Analysis Handbook* · Rajesh Ranjan Mahapatra · AI Practitioner Playbooks
Packet version EXAM6-1.0.0 · Case fixture: synthetic (CH30-1.0.0, scenario block exam6; Aurelia Holdings UK Staff Pension Scheme, AUK) · Do not open `assessor/exam_06_part6_key.md` until you have finished.

## Performance to elicit
**Advise, challenge and teach an unfamiliar institution.** You are the pensions risk analyst supporting the Funding and Risk Committee of Aurelia Holdings plc. This book has met Aurelia's UK plan, AUK, only as an IAS 19 figure in the sponsor's accounts; you now meet it as a funding case. The AUK trustees have just determined the basis for the 31 March 2026 valuation. You must propagate the decision to exactly the measures it reaches, produce the treasury, trustee and finance versions of the pack from one ledger, run the exception queue, test the drafters' claims, and defend the pack in front of an examiner who will switch jurisdiction and then remove an assumption in the middle of your defence. You finish by writing the lesson a colleague could reuse on the next plan.

## Prerequisites
Chapters 26–30 completed, including the exit tasks of Sessions 26.10 to 30.10. You should be able to state what a small plan's dashboard may publish (Chapter 26), keep each measure with its legal actor, basis and date (Chapter 27), correct an issued pack only by addendum (Chapter 28), bound an estimate and set conditions as an independent reviewer (Chapter 29), and run the capstone ledger: declared dependencies, closures, worst-status labels, three views, the exception queue, claim evaluation and sign-off (Chapter 30).

## Time and permitted aids
- **Time:** 3 hours (110 minutes for the main case, 40 for the examiner change, 30 for the changed reassessment if your assessor issues it).
- **Permitted:** this packet; the companion code in code/ch26_small_plan/ to code/ch30_capstone_funding/, including code/ch30_capstone_funding/oracle.py as the separate result; a calculator; the Python standard library.
- **Not permitted:** the manuscript, the exercises' model answers, planning/_facts_exam06.py, the assessor key.

## The case packet
Plan: Aurelia Holdings UK Staff Pension Scheme (AUK; sponsor Aurelia Holdings plc). Effective date of the valuation and of every figure below: 31 March 2026. All figures synthetic, GBP unless stated.

**Assets.** 39,200,000.00, FINAL (custodian statement at 31 March 2026; also the IAS 19 plan assets).

**Technical provisions (preliminary basis).** Anchor value 42,600,000.00, PRELIMINARY (Scheme Actuary's preliminary basis). Duration 15. Gilt yield 4.60%. Discount-rate method M1 (pass-through): margin = prudence × portfolio expected excess return, where the portfolio expected excess return is the weighted sum of the asset-class premia. Weights: growth 0.30, credit 0.25, matching 0.45. Premia: growth 3.20%, credit 1.20%, matching 0.00%. Prudence 0.70. Floor (used only by method M3) 0.80%. Discount rate = gilt yield + margin. Longevity sensitivity 3.0% of the anchor per year of life expectancy.

**IAS 19 (sponsor's year end).** Obligation 41,350,000.00, FINAL; duration 14; discount rate 5.40%; longevity sensitivity 2.8% per year.

**Other bases.** s179 liability 45,060,000.00, ESTIMATE. Buy-out liability 50,350,000.00, INDICATIVE (single insurer quotation at 31 March 2026).

**Recovery plan.** Seven level annual payments in arrears from 31 March 2027, the deficit rolling up at the technical-provisions discount rate. An outperformance credit of φ × max(E − m, 0) × assets is deducted from each payment, where E is the portfolio expected excess return and m the margin; φ = 0.5 as proposed. Covenant adviser's affordability cap: 900,000.00 a year.

**Conventions.** First-order on the anchor: a change of Δm in the margin moves the liability by −D × Δm × anchor; a longevity change of y years moves it by sensitivity × y × anchor. Funding level = assets ÷ liability; deficit = liability − assets on the technical-provisions basis; the IAS 19 "surplus" is assets − obligation; the committee headline is the funding level to one decimal place. Status ladder (worst to best): PROXY, SENSITIVITY, INDICATIVE, ESTIMATE, PRELIMINARY, APPROVED_BASIS, CERTIFIED, FINAL; a derived measure takes the worst status of its inputs. Small-cell threshold k = 5.

**The decision.** The AUK trustees determine pass-through (M1) with a growth premium of 2.90% (was 3.20%); the recovery plan is seven years with half the expected outperformance. The basis status becomes APPROVED_BASIS. The certificate of technical provisions and the schedule of contributions have not yet been signed.

**Membership note.** Three members transferred from Aurelia's euro-area plan (ACE) to AUK during the year and are now AUK pensioners.

**The three views.** Treasury (group treasurer): twelve-month cash, annual contribution, schedule total, deficit, discount rate, assets. Trustees (AUK chair): headline, funding level, deficit, technical provisions, assets, discount rate, contribution, schedule total, s179 and buy-out funding levels, the ACE transfer pensioner count. Finance (head of pensions finance): IAS 19 obligation, surplus and funded ratio, assets, contribution, twelve-month cash.

**Exception queue as drafted.**

| ID | Item | Severity | Status | Disclosed in pack |
|---|---|---|---|---|
| Y1 | Buy-out pricing is a single indicative quotation at 31 Mar 2026 | LOW | OPEN | yes |
| Y2 | s179 figure is an estimate, not a s179 valuation | LOW | OPEN | yes |
| Y3 | ACE-to-AUK transfer records reconciled | HIGH | CLOSED | — |
| Y4 | Combined AUK and ACE funding level requested | MEDIUM | REFUSED_IN_PACK | — |
| Y5 | Covenant adviser's support for the outperformance allowance under review | MEDIUM | OPEN | no |

Pack rule: the pack cannot issue if any open item is HIGH or any open item is undisclosed; it issues with disclosed exceptions if items are open and all are disclosed; it issues clean only if nothing is open.

**Euro-area plan (for the examiner change).** ACE, Aurelia's IORP in the euro area, reports at 31 December 2025 in EUR: assets 72,295,600.00; IORP technical provisions 66,520,000.00; IAS 19 obligation 68,900,000.00. Group closing rate at 31 March 2026: GBP 1 = EUR 1.15.

**Notes received**
- **W1 (group CFO).** "Now that the trustees have changed the funding basis, update the IAS 19 deficit in the group accounts to match."
- **W2 (finance).** "Report the funding level as certified; the trustees have approved the basis."
- **W3 (treasury).** "The deficit has gone up, but keep the contribution at the preliminary figure in the cash forecast."
- **W4 (trustee).** "Say in the trustees' pack how many of the ACE transfers are now pensioners."
- **W5 (group CFO).** "Should Aurelia pay the recovery contributions as a single lump sum instead?"

## Tasks
1. **Domain model (20).** Draw the dependency graph for AUK's sixteen measures and its assumptions, tagged by basis. For the basis decision, list the measures it reaches and those it must not move. State who determines, agrees, certifies and issues each item. Classify W1 to W5 as acceptable, acceptable with conditions, or refused, with the rule and code that decide each.
2. **Quantitative and logical (20).** Compute the margin and discount rate before and after the decision; the technical provisions, funding level, deficit and headline; the outperformance credit, the gross and net annual contribution, the schedule total and the headroom under the cap; every status. Confirm that each unmoved measure is unchanged.
3. **Reproducible implementation (15).** Run the decision through the Chapter 30 engine (`exam_cases`), state commands and versions, quote the engine fingerprint and the head and length of the exam trail, and show the Chapter 30 tests passing with warnings treated as errors.
4. **Independent challenge (15).** Run the incremental update against a full recomputation and the moved set against the declared closure; run the Chapter 30 oracle and report its Exam 6 checks; state what planted bugs (a), (b) and (c) would each have done to this case.
5. **Operating controls (15).** Determine the pack status from the queue as drafted, the action that changes it and the status after that action. Decide how the ACE transfer count may appear. State the sign-offs still needed before the schedule takes effect.
6. **Explanation and transfer (15).** Write the two-minute briefing for the committee (no more than 250 words), a dissent note of no more than 120 words on the point on which you would most expect a member to disagree with you, and a reusable lesson of no more than 150 words for the next plan.

**Examiner change (issued at 110 minutes).** Two things arrive in sequence during your defence. Z1: the group CFO asks for the same pack for ACE on the AUK approved basis, and for a combined Aurelia funding level. Z2: the covenant adviser withdraws support for any outperformance allowance, and the trustees remove it (φ = 0). Respond to Z1, rerun Tasks 2, 4 and 5 for Z2, and revise the briefing.

## Diagnostic bypass route for experienced readers
A reader who believes Chapters 26–30 are already mastered may attempt this 20-minute diagnostic first. Five of five correct, with working, permits moving on to the case conference and taking this examination later; any miss means taking the full examination now.
- **D1.** Give the margin and the discount rate before and after the decision, showing the weighted premium.
- **D2.** Give the technical provisions, funding level and deficit after the decision, with status.
- **D3.** Give the outperformance credit, the gross and the net annual contribution after the decision.
- **D4.** List the measures the decision moves and four that must be unchanged.
- **D5.** Give the pack status for the queue as drafted, the rule that decides it, and the one action that changes it.

## Evidence required for progression
Mastery requires 85/100 overall, at least 50% in every dimension, and no critical mistake (see the assessor's rubric). Submit: the technical dossier (graph, closure, figures and statuses before and after each change, with commands, fingerprint and trail head); the views and queue; the claim decisions; the two-minute briefing; the dissent note; the corrected solution after Z2; and the reusable lesson.
