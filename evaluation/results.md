# Evaluation results

Client: recorded, model claude-opus-5-5, run 2026-12-01T12:20:26+00:00.

| Measure | Result |
|---|---|
| Documents sorted and split correctly | 20/20 |
| Quoted fields extracted correctly | 522/536 |
| Photo labels correct | 28/28 |
| Quotes verified on a text layer | 499/501 |
| Wrong values that passed as verified (target 0) | 0 |
| Wrong values caught by the checks | 2 |
| Facts sent to a reviewer | 22 |
| Reconciliation figures correct after review | 21/24 |
| Packages blocked exactly when they should be | yes |
| Citations in answers | 7 |
| Answer parts dropped for lack of a source | 1 |
| Unsupported figures reaching a reviewer (target 0) | 0 |
| Draft sections rejected by the guard | 1 |

## CLM-26-0871

- Fields: 262/262 quoted correct; missed or wrong: none.
- Sent to a reviewer: 15 facts (15 confirmed, 0 corrected in the simulation).
- Figures after review: rcv ok, recoverable ok, non_recoverable ok, acv ok, deductible ok, amount_due ok, paid ok, still_owed ok.
- Blocked: no.
- Supplements: expected none; found none.
- Draft: passed damage_summary, reconciliation, cover_letter, photo_log, missing_documents; rejected none.

## CLM-26-0944

- Fields: 148/150 quoted correct; missed or wrong: declarations.pdf#1-2/coverage_b, engineer_report.pdf#1-2/finding.2.text.
- Sent to a reviewer: 2 facts (0 confirmed, 2 corrected in the simulation).
- Figures after review: rcv ok, recoverable ok, non_recoverable ok, acv ok, deductible ok, amount_due ok, paid ok, still_owed ok.
- Blocked: no.
- Supplements: expected overhead_profit, gutters/rear, skylight/roof; found overhead_profit, gutters/rear, skylight/roof.
- Draft: passed damage_summary, reconciliation, photo_log, missing_documents; rejected cover_letter: contains the figure 5200, which is not in the claim file: "The rear gutter and the skylight flashing found by the engineer are not in the estimate and would add about $5,200.".

## CLM-26-1012

- Fields: 112/124 quoted correct; missed or wrong: BENTON_H_HAIL.pdf#1-3/line.6.room, BENTON_H_HAIL.pdf#1-3/line.6.category, BENTON_H_HAIL.pdf#1-3/line.6.description, BENTON_H_HAIL.pdf#1-3/line.6.quantity, BENTON_H_HAIL.pdf#1-3/line.6.unit, BENTON_H_HAIL.pdf#1-3/line.6.unit_price, BENTON_H_HAIL.pdf#1-3/line.6.tax, BENTON_H_HAIL.pdf#1-3/line.6.overhead_profit, BENTON_H_HAIL.pdf#1-3/line.6.rcv, BENTON_H_HAIL.pdf#1-3/line.6.depreciation, BENTON_H_HAIL.pdf#1-3/line.6.depreciation_type, BENTON_H_HAIL.pdf#1-3/line.6.acv.
- Sent to a reviewer: 5 facts (5 confirmed, 0 corrected in the simulation).
- Figures after review: rcv expected 18252.58, got 17943.18, recoverable expected 2457.08, got 2413.76, non_recoverable ok, acv expected 15795.50, got 15529.42, deductible ok, amount_due ok, paid ok, still_owed ok.
- Blocked: yes (Totals disagree with the estimate summary on page 3: line item total 14,481.38 from the lines, 14,729.98 on the summary; tax 471.26 from the lines, 480.49 on the summary; O&P 2,990.54 from the lines, 3,042.11 on the summary; RCV 17,943.18 from the lines, 18,252.58 on the summary; recoverable depreciation 2,413.76 from the lines, 2,457.08 on the summary; ACV 15,529.42 from the lines, 15,795.50 on the summary. Check that every line item was read; There are no policy declarations in the claim file, so the deductible and the coverage limits are unknown).
- Supplements: expected none; found none.
- Draft: not drafted (The package is blocked: Totals disagree with the estimate summary on page 3: line item total 14,481.38 from the lines, 14,729.98 on the summary; tax 471.26 from the lines, 480.49 on the summary; O&P 2,990.54 from the lines, 3,042.11 on the summary; RCV 17,943.18 from the lines, 18,252.58 on the summary; recoverable depreciation 2,413.76 from the lines, 2,457.08 on the summary; ACV 15,529.42 from the lines, 15,795.50 on the summary. Check that every line item was read; There are no policy declarations in the claim file, so the deductible and the coverage limits are unknown).
