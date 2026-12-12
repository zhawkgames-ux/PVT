# The DCF model

A discounted cash flow model (DCF) asks: how much cash will this business produce for everyone who
financed it, and what is that cash worth today? This document explains the formulas, where the
starting assumptions come from, and what the model can't do.

The calculation is in `backend/app/finance/dcf.py`, the starting assumptions in `starting_point.py`
next to it, and the rules for the extra balance sheet items in `app/financials/valuation_items.py`.

## The calculation

1. **Project free cash flow** for 5 or 10 years. Each year:

   > operating income × (1 − tax rate) + D&A − capital expenditures − increase in working capital

   This is *unlevered* cash flow: before interest, so it belongs to lenders and owners together. A loss
   costs no tax but brings no refund either.
2. **Discount** each year at the WACC, the yearly return that lenders and owners together require. By
   default the cash counts as arriving in the middle of the year, because it comes in all year long.
3. **Value all later years** with the Gordon growth formula:

   > free cash flow of the first later year ÷ (WACC − terminal growth)

4. **Add both up.** The result is the *enterprise value*: what the business is worth, however it's
   financed.
5. **Go from the business to a share.** Enterprise value + cash + investments − debt − preferred stock
   − outside owners' part of subsidiaries = *equity value*. Divided by the diluted shares, that is the
   value per share.

### The first year after the projection
It gets a column of its own in the table, because the terminal value rests on it. It isn't just the
last year plus growth, for two reasons:

- **Working capital** has to grow at the slower terminal rate.
- **D&A and capital expenditures** can't stay far apart forever, so the larger one moves to the smaller.
  If spending is higher, it's an expansion that ends. If D&A is higher, it's normally the amortization
  of past acquisitions, which runs out; operating profit then rises by the same amount.

We tried the simpler version, where today's rates continue forever. It valued Amazon's later years at
2.4 times EBITDA and Walmart's at 4.0, because their current building programs never ended.

## Starting assumptions

They're a starting point for your own judgment, not a forecast. Every one can be changed, and the page
shows where it comes from.

| Assumption | Starting value |
| --- | --- |
| Base revenue | The last four quarters, or the last fiscal year if that is newest |
| Revenue growth | Average yearly growth over three years, limited to −10% to 25%, then in equal steps to terminal growth |
| Operating margin | Average of the last three fiscal years |
| Tax rate | The same average. 21%, the US federal rate, if it's outside 10% to 40% or a year had a loss |
| D&A, capital expenditures | Average share of revenue over three years |
| Working capital | Receivables + inventory − payables, as a share of revenue. 10% if that is unavailable or unusual |
| WACC | **9% for every company.** A general value, not calculated |
| Terminal growth | 2.5% for every company |
| Later D&A ÷ capital expenditures | 85%: a slowly growing company invests a bit more than its assets lose in value |
| Cash, debt, investments, preferred stock, outside owners, shares | The latest report |

- **General values are marked "general".** The reports can't tell how risky a company is, so the WACC
  needs your judgment. It also moves the result more than any other number.
- **What can't be found stays blank.** If operating income is missing, the model waits for a margin. If
  debt is missing, it shows the enterprise value but no value per share.
- **Some items are zero when a report doesn't show them:** investments, preferred stock and outside
  owners. Companies without them don't mention them. The page says so next to the zero.

## Checks

**Formulas.** The tests contain a small example worked out by hand, and properties that always have to
hold. For example, if growth never changes, the length of the projection can't change the value.

**Balance sheet items.** Compared with the printed reports of Apple and Walmart.

**Plausibility.** We ran the starting assumptions of about 850 companies. For large ones the terminal
value is mostly 7 to 13 times EBITDA, a normal range for mature companies.

The page also comments on the result itself, for example when most of the value comes from later years,
or when the discount rate is close to terminal growth.

## The Valuation page

It shows three kinds of ranges, all per share. Bars start at the low and end at the high value.

| Row | Low to high | Middle |
| --- | --- | --- |
| DCF, other rates | Lowest and highest result with a WACC up to 1 point and a terminal growth up to 0.5 points away. The inner 3 × 3 part of the sensitivity table | The base DCF |
| DCF, bear to bull | Lowest and highest of the three scenarios | The base DCF |
| Multiples | The company's figures at the peers' 25th and 75th percentile ([COMPS.md](COMPS.md)) | The peers' median |

**Scenarios** are the base DCF with changes in percentage points. Until you enter your own, bear and bull
use a general rule: 2 points of growth per year, a tenth of the average margin (at least 0.5 points) and
1 point of WACC. They aren't a forecast, a probability, or the worst and best that can happen.

**Your entries** count once they are saved. A debt entered on either the DCF or the Comps page is used for
both, if the report shows none. There is no average of all methods (decision D33).

## Known limits

- **Not for banks and insurers,** where borrowing is part of the business, and not for companies
  without revenue.
- **Averages can mislead.** Kraft Heinz wrote down goodwill in 2025, which pulls its average margin to
  2%. The page warns when the margin moved by more than 8 percentage points.
- **Fast growers start out low.** Growth is limited to 25% and fades within the projection.
- **The date of the value is the last reported quarter,** not today. Shares issued, bought back or split
  since then aren't included.
- **Stock-based pay counts as a cost,** because operating income already contains it and the model
  doesn't add it back. Some analysts do, and get higher values.
- **Not deducted:** pension deficits and operating leases. The rent for those leases is already in
  operating income.
- **Book values** are used for investments, preferred stock and outside owners. Market values can differ.
- **Foreign companies:** the value is per ordinary share in the reporting currency. A share traded in
  the US (ADS) can stand for several ordinary shares.
- **Capitalized software** that a company reports on its own line isn't part of capital expenditures.
