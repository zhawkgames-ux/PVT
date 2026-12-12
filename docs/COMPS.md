# Comparable companies

A comparison ("comps") asks: what does the market pay for similar businesses, and what would this
company be worth at the same price? It complements the DCF, which looks only at the company itself.

The calculation is in `backend/app/finance/comps.py`. The figures come from `app/finance/latest.py`,
which the DCF uses too, so both models work with the same debt, cash and share count.

## The calculation

1. **Market value** = share price × diluted shares.
2. **Enterprise value** = market value + debt + preferred stock + outside owners' part of subsidiaries
   − cash − investments. It's the price of the whole business, however it's financed.
3. **Multiples** divide one of the two by a result of the last twelve reported months, or by book equity:

   | Multiple | Divides | By |
   | --- | --- | --- |
   | EV / Revenue, EV / EBITDA, EV / EBIT | enterprise value | a figure before interest, which belongs to lenders and owners |
   | P / E, P / B | market value | net income or common book equity, which belong to the owners alone |

4. **Statistics** of the peers: 25th percentile, median, average and 75th percentile. The company itself
   is left out, otherwise it would be compared with itself.
5. **Value per share** = the company's own figure × the peers' multiple. For the three EV multiples the
   result is an enterprise value, so debt and the other items are taken off before dividing by shares.

The median matters more than the average: one extreme company can pull the average far away.

## When there is no multiple

- **NM, not meaningful:** the figure is zero or negative, a profit multiple is above 100, or the company
  has more cash than its shares and debt are worth. A loss would give a negative multiple that looks
  cheap. These cases stay out of the statistics.
- **Banks and insurers** get only P / E and P / B. Borrowing is their business, so enterprise value says
  nothing.
- **A dash** means that something is unknown. If a report shows no debt, you can enter it, or 0.
- **No market value** if price × shares is below 3% of book equity. Then the two almost certainly don't
  belong together.

## Share prices

Prices come from Finnhub's free plan, and each one shows its time. You can replace any price with your
own, which is then marked "yours". Without an API key all prices are entered by hand.

For companies that report in another currency or file a 20-F, the app doesn't use the US price. One
depositary share can stand for several ordinary shares, and the currencies differ. Enter the price of one
ordinary share in the currency of the reports.

**Finnhub's terms** allow personal use only. Prices, and results derived from them, may not be shared with
others without approval. Keep that in mind for screenshots and before putting the app online.

## Known limits

- **The choice of peers decides the result.** Finnhub's suggestions are only a start. Look for a similar
  business, size, growth and margin.
- **Results aren't adjusted for one-off items.** The page warns when net income is higher than operating
  income, but a writedown or a lawsuit isn't detected.
- **Diluted shares are the average of the latest reported period.** Splits, offerings and buybacks since
  then are missing. After a split, multiples are wrong until the next report.
- **Several share classes** are all valued at the price of the one chosen.
- **Fiscal years differ.** Each company's twelve months end at its own latest report.
- **Only the past counts.** Analysts often use forecasts for the next year, which aren't free.
- **P / E is slightly too low with preferred stock,** because its dividends aren't taken off.
