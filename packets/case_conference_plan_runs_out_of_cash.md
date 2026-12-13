# Expert case conference — The plan that improves on paper and runs out of cash

**Learner and conference packet · ECC-1.0.0 · Final defence**
*The Pension Risk and Dashboard Analysis Handbook · Antigravity · Subject-matter expert edition · Book 03 · Author: Rajesh Ranjan Mahapatra*

> All institutions, people, amounts, dates, times, rates, policies and calendars in this packet are SYNTHETIC. Nothing in it is legal, actuarial, investment or accounting advice. The assessor's answer key is held separately by the assessor and is not part of this packet.

## How this conference works

The book has carried one case since Session 1.8. In Part 1 you valued a single contingent payment and were told that the full case would come later. This packet is the full case. It is run as a conference: you work through five stages, present a written dossier, and then defend it before an examiner who changes one fact at a time while you are speaking.

- **Prerequisites.** Chapters 1, 3, 4, 10, 13, 14 and 17 in full; Chapters 18–20 and 24 for the evidence stage; Chapters 29–30 for the defence. Applied Examinations 1–6 attempted.
- **Time.** Written dossier: 6 hours, which may be split over two sittings. Defence: 40 minutes (10 minutes' briefing, 30 minutes' questions and changes).
- **Permitted aids.** The book; your own code from the labs; the Python 3 standard library; a calculator. Not permitted: the advanced-case walkthrough in the back matter, the code in `code/advanced_case/` or any other person's work. If you have read the walkthrough, say so at the start; the assessor will then use the changed version.
- **What you hand in.** (1) A dossier with the five stage outputs below. (2) Your code and its tests, runnable with `python3 -W error -m unittest`. (3) An independent check of at least the funding ratios, the calls and the bridge, computed by a route that does not reuse your ledger. (4) A one-page briefing note for the trustees. (5) A short dissent note, written as if by a trustee who disagrees with your recommendation.

## The institution

The Calder Valley Staff Pension Scheme is a defined benefit scheme sponsored by Calder Valley Building Society. The sponsor also runs a separate defined contribution plan for newer staff. The trustees have a treasury committee that meets when a collateral call is missed. The specialist reviewer for this conference is the treasury.

## Stage A — the first attempt (Part 1)

A member has been promised 10,000 pounds payable in exactly two years if she is alive then. Conditional survival is 98% for the first year and 97% for the second. Discount at 4% a year, compounded annually.

A1. Value the payment. A2. Value it as if certain. A3. Value 10,000 payable in one year, subject to survival of that year. A4. Value two payments of 5,000, one at the end of each year, each subject to survival. A5. State in one sentence what the first attempt shows and in one sentence what it withholds.

## Stage B — the formal model (Parts 2 and 3)

**Market and bases.** Base date Tuesday 28 April 2026. Flat gilt yield 4.30%. Every liability bucket and every rate-sensitive holding is valued as a single payment at its term t (whole years): amount ÷ (1 + y)^t. Technical provisions discount at the gilt yield + 0.50%; IAS 19 at the gilt yield + 1.10%.

**Liability buckets** (expected benefit cash, pounds).

| Term (years) | 2 | 5 | 10 | 15 | 20 | 25 | 30 | 40 |
|---|---|---|---|---|---|---|---|---|
| Amount | 32,000,000.00 | 160,000,000.00 | 235,000,000.00 | 225,000,000.00 | 180,000,000.00 | 128,000,000.00 | 85,000,000.00 | 55,000,000.00 |

**Holdings.**

| Holding | Terms |
|---|---|
| Trustee bank account | 4,100,000.00 cash |
| Custody cash | 2,100,000.00 cash |
| Money-market fund | 9,800,000.00; deals the same business day if the instruction is received by 11:00, proceeds credited at 14:00; otherwise the next business day at 14:00 |
| Unencumbered gilts | one payment of 60,000,000.00 in 12 years, at the gilt yield; sale settles T+1 at 10:00; no dealing cost |
| Investment-grade credit | one payment of 90,000,000.00 in 7 years, at the gilt yield + 1.40%; sale settles T+2 at 10:00; stressed dealing cost 1.5% of value |
| Listed equities | 282,000,000.00, insensitive to gilt yields; the sale is executed on the business day after the decision and settles T+2 at 10:00; dealing cost 1% |
| Pooled property fund | 38,000,000.00; quarterly dealing; the manager may gate |
| Leveraged LDI fund | holds one payment of 490,000,000.00 in 20 years at the gilt yield, financed by repo of 140,000,000.00; the scheme owns the fund's net asset value |

**LDI policy.** Leverage = fund present value ÷ net asset value, where cash already paid to the fund counts in the net asset value. If leverage exceeds 3.75 the manager calls cash to restore 3.25. Calls are issued at 09:00 and must be paid by 12:00 the same business day. Calls are rounded to the penny, half up.

**Stress path.** Cumulative rise in gilt yields: +60 bp on Wednesday 29 April, +95 bp on Thursday 30 April, +140 bp on Tuesday 5 May 2026. The level holds between those dates.

**Calendar.** England and Wales bank holidays as given in the fixture; within the window, Monday 4 May 2026 is a holiday. Weekends are not business days.

B1. Carry the Stage A member onto the scheme's technical-provisions basis: value her promise at the base date and after the full stress, and state what has happened to the cash the scheme will owe her.
B2. Value assets and liabilities on both bases at the base date and at each path point; give funding ratios to four decimal places, each labelled with its basis and date.
B3. Explain, with a number, why the ratio improves when yields rise.
B4. Compute the LDI fund's calls along the path.

## Stage C — the liquidity investigation (Part 4)

**Window.** Wednesday 29 April to Thursday 7 May 2026. Opening same-day cash is the bank and custody balances above.

**Other obligations.** April pension payroll 2,900,000.00 due Thursday 30 April, cut-off 15:00. A guaranteed transfer value of 1,750,000.00 due Wednesday 6 May, cut-off 16:00.

**Sponsor.** A deficit repair contribution of 12,000,000.00 was promised for Thursday 30 April by 12:00 and credited on Wednesday 6 May at 11:30.

**Trustees' instructions, as executed.**

| Ref | Decided | Time | Source | Proceeds (£) |
|---|---|---|---|---|
| T-01 | Wed 29 Apr | 09:30 | gilts | 12,000,000.00 |
| T-02 | Wed 29 Apr | 11:20 | money-market fund | 9,800,000.00 |
| T-03 | Thu 30 Apr | 09:30 | equities | 8,000,000.00 |
| T-04 | Fri 1 May | 09:30 | credit | 10,000,000.00 |

**Ledger rules.** An inflow is credited at its value date and time. On the same date and time, an inflow is credited before an obligation is paid. An obligation is paid at its cut-off as far as cash allows; any remainder is a missed cut-off and becomes overdue; later inflows pay the oldest overdue item first.

C1. Give the credited date and time of every inflow. C2. Run the intraday ledger and list every missed cut-off with its shortfall and the time it was cured. C3. Size the bridge the scheme needed and the minimum opening cash, and show why your figure is right. C4. Build the best-achievable ladder (every usable source instructed at 09:30 on the first day, valued at the worst point of the path) and say whether better instructions could have met every call. C5. Test at least four counterfactuals of your choice and rank the remedies.

## Stage D — evidence for the committee (Part 5)

The scheme's dashboard team has submitted sixteen draft panels. For each, decide ACCEPT or REFUSE; for each refusal give every reason, in your own words or using the book's refusal codes.

| Ref | Submission (summary) |
|---|---|
| K01 | Full analysis: technical-provisions ratio before and after; each missed call with its shortfall; bridge sized to the largest gap |
| K02 | Liquidity panel that books sale proceeds when the trade is agreed |
| K03 | Buffer tile that adds the property fund and the LDI fund's gilts to usable liquidity |
| K04 | Shortfall panel that counts the sponsor's contribution on the promised Thursday |
| K05 | Shortfall panel whose settlement engine counts weekdays only |
| K06 | Daily net-cash panel that nets each day's receipts and payments at the end of the day |
| K07 | Panel that credits every same-day inflow from the start of the day |
| K08 | Headline funding tile that names no basis |
| K09 | Ratio of the stressed assets to the base-date liabilities |
| K10 | Committee line: funding improved, so no liquidity action is needed |
| K11 | Group tile giving the sponsor's defined contribution plan a funding ratio |
| K12 | Bridge sized from the net cash position at the end of the window |
| K13 | First-call shortfall rounded to the nearest thousand pounds |
| K14 | IAS 19 view before and after, with the first call's shortfall beside it |
| K15 | Bridge sized to the most recent miss rather than the largest |
| K16 | Dashboard using trade-date proceeds and promised sponsor cash together |

D1. Rule on K01–K16. D2. State how many a check that only ties each headline figure to a recomputation would wrongly accept, and why. D3. Name the dashboard rule that would have shown the problem before the first call fell due.

## Stage E — the defence (Part 6)

E1. Recommend what the trustees should put in place, with an owner, a trigger and a size, and say what evidence would change your recommendation. E2. Give a two-minute briefing to the trustees (written as the one-page note). E3. Write the dissent note. E4. State one reusable lesson for any scheme, and say where it does not apply (consider the sponsor's DC plan).

During the defence the examiner will change one fact at a time and ask you to recompute and revise your advice on the spot. You will not be told the changes in advance.

## A short diagnostic

A reader who believes the case is already mastered may attempt this 15-minute diagnostic first; any miss means completing the full conference.

**Q1.** Why can a scheme's funding ratio rise when gilt yields rise? **Q2.** A money-market fund deals the same day; why may it still be too late for a noon call? **Q3.** Two calls are missed a week apart; is the bridge their sum? **Q4.** Why does a bank holiday matter to a T+2 sale decided on a Friday? **Q5.** What does a funding ratio tell you about a defined contribution plan?
