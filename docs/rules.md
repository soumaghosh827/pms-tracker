# PMS gains: calculation rules

Last updated 24 Dec 2026. This file is the master copy.

The rules behind the calculations. It replaces Rule Book v1.2 and the online rules doc. Sources: Rule Book v1.2, the build plan, the code and the session handoffs. IDs in brackets are Rule Book IDs. **Confirmed**: the data supports it. **Stated**: your instruction or agreement. **Provisional**: strong lead, one more check needed. **Open**: a person must decide. **App gap** marks a rule the new code does not yet apply.

## Matching and holding period

| Rule | Status |
| --- | --- |
| First-In-First-Out per security, inside one PMS only. Lots never mix. (G1, P1) | Confirmed against the workbook. Confirm each PMS has its own demat account. |
| Every figure traces to a lot: security, purchase date, quantity, unit cost. (G5) | In code: each sale lists the lots used, with the source of both sides (q<n>_trail.csv). Gap: S013’s rebuilt lots have no sheet and row. |
| Realised gain = quantity sold × (sale value per unit − lot cost per unit). (G2) | Stated |
| Buys are processed before sells on the same day, and the case is flagged. (O1, O2) | Confirmed: no such case in the data checked |
| Long-term means sold later than purchase date plus 12 calendar months, with month-end clamping. (H1) | Confirmed |
| A lot keeps its original purchase date when carried forward. (H2) | Confirmed |
| FY25-26 is the first year every lot can be classified. FY24-25 has undated opening lots. (H3) | Confirmed. History replay should start at 1 April 2025. |
| Build the live opening register by rolling FY25-26 forward from the statements, not from Main Sheet 26-27, which does not reconcile. | Confirmed (v1.2 check) |
| FIFO matches the workbook’s FY25-26 Q2 to Q4 realised gains on 31 of 31 security-quarters (held securities excluded). (P1) | Confirmed with the old engine |

| Shares you moved into a PMS can be corrected: real purchase date, shares and rate, with a source. Gain and long or short term use these. PMS figures are kept and the correction can be removed. | Stated. In code; no screen yet |
| Corrected shares keep their PMS entry date. By default it sets the sale order; you may choose the purchase date instead. | Stated. Entry-date order follows CBDT Circular 768; CA to confirm under the 2025 Act. |
| Rows from one transfer with the same sale-order date are sold oldest purchase first. | Provisional. CA to confirm. |
| Notional reversal for corrected shares follows the PMS entry date: none for shares that entered after 31 March. | Provisional |
| A quarter cannot run until the previous quarter's latest run has passed and is current. | In code |

## Amounts

| Rule | Status |
| --- | --- |
| Side comes from the Description, never from the sign of Quantity. (I1) | Confirmed |
| Buy cost = Settlement Amount − STT. Sale proceeds = Settlement Amount + STT. (CH3) | Confirmed |
| So cost and sale value include brokerage and exclude STT. (CH2) | Confirmed as workbook practice. Colleague to confirm. |
| Brokerage is a per-unit rate. (CH1) | Confirmed; two real sale rows also agree |
| Flag a row where Settlement Amount and price with brokerage differ by more than ₹1. (CH3) | App gap: brokerage is not read, so this check never runs. The quarter runner flags differences over 1% of quantity × price instead. |
| Do not use the statement’s Net column; rebuild it. (I6) | Confirmed |
| Opening cost is the original purchase cost, not the 31 March rate. (C1) | Confirmed |
| Use the recorded opening cost, and flag lots that differ from the statement purchase by more than 0.5%. (C1a) | Confirmed for matching. Which cost is right is open. App gap: no flag. |
| Exact repeats (same year, security, date, description, quantity and price) are counted once and flagged. (I5) | Confirmed as workbook practice. Two genuine identical trades would be merged. |

## Notional gain and reversal

| Rule | Status |
| --- | --- |
| Notional gain = units held × (quarter-end rate − unit cost). (G3) | Confirmed for Unifi at 30 Sep 2026: rate, quantity and cost agree with the workbook. The workbook has no notional figure to compare directly. |
| Notional gain is cumulative from cost and not reset at year-end, so rises and falls both count. (C2) | Confirmed |
| Closing quantity = opening + bought − sold. (N1) | Confirmed |
| Reversal = quantity sold × (31 Mar rate − unit cost), all year, on units held at 31 Mar. Buys made during the year get none. The 31 Mar rate is for reversal only; notional gain uses each quarter-end’s rate. | Confirmed for Unifi Jul–Sep 2026. Not tested for FY25-26 (12 rows used a different rate) or other PMS. Replaces v1.2 G4 and N2 (previous quarter-end). |
| A blank reversal is not zero; the app calculates it. (N5) | Provisional |
| The closing balance and the quarter’s movement are both calculated. | Open: which is reported |
| Each quarter has its own rate date. The quarter runner uses the calendar quarter-end and has no override. (K3) | Open: calendar date or last trading day |
| The quarter-end rate is the Price in the PMS appraisal statement. | In use. Colleague to confirm the source. |
| A missing rate leaves the figure blank, never zero. (K8) | Stated |

## Corporate actions

| Rule | Status |
| --- | --- |
| Corporate actions are not processed automatically; the security is held until a ruling. (I2) | Stated. Bonus and split are the agreed exceptions below. 7 statement rows from v1.2 have no recorded ruling. |
| Bonus shares: a new lot at zero cost, dated on the bonus date. | Stated; S070’s 1:1 bonus agrees with the workbook. CA to confirm. |
| Split: quantity × ratio, unit cost ÷ ratio. Total cost and purchase date stay the same. | In use. CA to confirm. |
| Splits and bonuses can be typed in the app, per PMS and quarter, and are marked as entered in app. The same entry typed and in a CSV stops the run. | In code |
| Demerger and buyback | Open: no rule yet |

## Data checks and names

| Rule | Status |
| --- | --- |
| One security master with aliases. No ISIN is available, so matching is by name and new spellings need confirmation. (I3) | Stated. Security register built: one permanent ID per security; only capitals, spacing, punctuation and Ltd/Limited are ignored. Run on Jul-Sep 2026 with all checks passed. |
| Bracket notes at the end of a Main Sheet name are removed from the name and kept as a note. Surplus closing brackets are ignored. | In code. 8 notes on real data. |
| A renamed company keeps the older ID and the newer ID is retired (S059 → S003). | Stated |
| Read dates and numbers stored as text; a blank charge is missing, not zero; report the counts. (I4) | App gap: counts not reported. A blank STT holds the security. |
| Check statement completeness by month and by quantity. (I7) | App gap |
| Stop on any quantity difference between statements and the lot register before costing. (K4) | App gap: only an oversell stops a security. To be revisited when needed. |
| Closing lots of one quarter are the next quarter’s opening lots, unchanged. (C3, K2) | Confirmed |
| A sale larger than the quantity held stops that security. (K1) | Stated |
| A security that cannot be run safely is left out, listed, and the total marked provisional. (K7) | Stated |
| Hold triggers: corporate action; blank or unreadable quantity, settlement amount, price, description or STT; opening lot without date, cost or quantity; trade outside the financial year; oversell; held in an earlier run. A row with an unreadable date or name is not held: it fails the run’s checks. | In code |
| Compare realised, notional and reversal with the workbook for an agreed quarter. (K5) | Stated |
| A quarter run passes only when closing quantities match the appraisal. Without an appraisal it is marked not checked. | Stated. In the quarter runner. |
| In the app, an unknown security name stops the run until it is confirmed on screen. Nothing is preselected. | Stated. In code |
| A wrong name is fixed on the Securities screen: join two securities or separate a spelling, then run the listed quarters again. Only the latest name change can be undone, until the app is closed. | Stated. In code |
| At workbook setup, a missing cost is asked for only if some of those shares are still held. The typed cost and its source are saved with the lot. | Stated. In code |
| The same inputs always give the same output. (K6) | Stated |

## Settings to make configurable

Each setting should be held per PMS with an effective-from date. A new option that does not exist yet still needs code.

| Setting | Current value | Other options | In the code now |
| --- | --- | --- | --- |
| Reversal basis | 31 Mar rate (Unifi) | Previous quarter-end | Yes. run_quarter.py defaults to 31 Mar; the core engine and run_q2.py can still default to quarter-end. |
| Long-term holding period | 12 months | Another number of months | Yes |
| Rate date for each quarter | Calendar quarter-end | Last trading day or a chosen date | Core only, not the quarter runner |
| Exact duplicate rows | Counted once | Keep both | Yes |
| Quarter-end rate source | PMS appraisal price | Exchange close or typed value | No |
| Reported notional figure | Both calculated | Closing balance or movement | No |
| Notional includes rises | Yes | Falls only | No |
| Cost and sale value | Brokerage included, STT excluded | Other treatment of charges | No |
| Opening cost source | Recorded cost | Statement purchase cost | No |
| Difference that raises a flag | ₹1 settlement, 0.5% opening cost | Other limits | Neither is active |
| Security aliases | Security register | Add or correct a spelling | In the quarter runner |

## Open items from the data

- S004 and S042: recorded lot cost differs from the statement.

- S042: exact date of the 1:2 split.

- S006 and S087: why the quantities are fractional.

- S013: a 4:1 bonus note, but only 1 of 4,756 shares has zero cost.

- Aliases S084 to S088, and the S062 buy-quantity difference (v1.2). No ruling recorded.

- Does the PMS issue a capital gains statement? It would test FIFO independently, including Q1 FY25-26.

- 12 rows in 2025-26 used a different reversal rate.

- S033: unused cost in the data.

- Cost gaps against the 30 Jun and 30 Sep appraisals. At 30 Jun almost all of the gap is in S026, whose lots are all opening lots from before April 2025. Cause not known; revisit with the 31 Mar 2025 appraisal.

- S013 and S059: why some gain cells are blank in the workbook.

- FY25-26 Q1 has no realised gains in the workbook. Were they reported from elsewhere?

- Main Sheet 26-27 opening lots were not rolled forward from 25-26. Were Q1 and Q2 FY26-27 figures reported from it?

- S012 and S067: why does Settlement Amount differ from price and brokerage?

## Change log

| Date | Change |
| --- | --- |
| 23 Dec 2026 | First version |
| 23 Dec 2026 | Checked against Rule Book v1.2. Brokerage is per unit (was listed as open); opening-cost, reconciliation and completeness rules added. |
| 23 Dec 2026 | Reversal uses the 31 Mar rate, replacing the Rule Book’s previous quarter-end rule. |
| 24 Dec 2026 | Moved to the repo as Markdown. Added traceability, name, hold-trigger and roll-forward rules; corrected code status; added open items from v1.2. |
| 24 Dec 2026 | A blank STT now holds the security instead of counting as zero. |
| 24 Dec 2026 | The quarter runner skips the blank row left for a fully sold security. 31 Mar 2026 appraisal received; its rates match the workbook. |
| 24 Dec 2026 | Added the appraisal match rule for a quarter run. |
| 24 Dec 2026 | Added the app rules for name confirmation and typed splits and bonuses. |
| 28 Dec 2026 | Added the app rule for correcting a wrong name. |
| 31 Dec 2026 | Added the rules for correcting transferred shares. |

## Code defaults

Checked by `tools/check_docs.py`. These are what the code does today, not what the rules require.

| Setting | Where in the code | Default |
| --- | --- | --- |
| Reversal basis, core FIFO | `pmsgains/core/fifo.py:run_fifo.reversal_basis` | `quarter` |
| Reversal basis, engine | `pmsgains/core/engine.py:run_quarters.reversal_basis` | `quarter` |
| Reversal basis, run_q2 | `tools/run_q2.py:main.basis` | `quarter` |
| Reversal basis, quarter runner | `tools/run_quarter.py:--basis` | `year` |
| Long-term months | `pmsgains/core/engine.py:run_quarters.long_months` | `12` |
| Keep duplicate rows | `pmsgains/core/engine.py:run_quarters.keep_duplicates` | `False` |
| Settlement check limit (₹) | `pmsgains/core/checks.py:check_settlement.tolerance` | `1.0` |
| Runner amount gap (share of quantity × price) | `pmsgains/service/quarter.py:AMOUNT_GAP` | `0.01` |
