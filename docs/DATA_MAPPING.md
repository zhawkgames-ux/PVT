# From SEC tags to standard metrics

Companies file their statements with the SEC as tagged numbers ("XBRL"). The tags come from a list
of thousands, and each company chooses its own. This document explains how the app turns them into
thirteen metrics that mean the same thing for every company, how we checked the result, and where it's
still wrong.

The code is in `backend/app/financials/`: the rules in `rules.py`, the rule for debt in `debt.py`.

## The principle

1. **Every metric has a rule, not a tag.** The rule looks at all tags of one report for one period
   and picks the best figure. It's applied separately to every company and every year, because
   companies change tags over time.
2. **The choice is recorded.** Each figure carries the tags used, their filed values, the formula if
   several were added, and a link to the filing.
3. **Nothing found means blank, with a reason.** Never zero, and never an estimate.
4. **A doubtful figure is shown with a caution**, and so is everything calculated from it.

The rules rest on two measurements: which tags 5,156 companies used in their 2025 filings, and how
the results compare with the printed statements of 134 companies.

## The thirteen metrics

| Metric | What we look for | Why it isn't simple |
| --- | --- | --- |
| Revenue | `Revenues`, then the contract revenue and older sales tags | The most common tag covers 49% of companies. Many tag several totals. |
| Operating income | `OperatingIncomeLoss` only | 19% of companies don't report it. |
| Income before tax | Two tags, then domestic + foreign income from the tax note | Oracle tags it only by region. |
| Income tax | `IncomeTaxExpenseBenefit` | 93% use this tag. The rest mostly pay no income tax. |
| Net income | `NetIncomeLoss`, then `ProfitLoss` | 96% use the main tag. |
| Depreciation and amortization | The largest combined tag, or depreciation + amortization | Combined tags are also used for parts of the total. |
| Operating cash flow | `NetCashProvidedByUsedInOperatingActivities` | Close to universal. |
| Capital expenditures | Eight tags in order of preference, plus three for drilling | Amazon, Verizon and Eli Lilly each use a different one. |
| Cash | `CashAndCashEquivalentsAtCarryingValue`, then the total with restricted cash | 418 companies tag only the total. |
| Debt | Current part + long-term part, then totals, then separate lines | No tag covers more than 36% of companies. |
| Shareholders' equity | `StockholdersEquity`, then the total with outside owners | 94% use the main tag. |
| Total equity | The total with outside owners, or the two parts added | Matters when others own part of a subsidiary (Walmart). |
| Shares outstanding | Balance sheet count, then cover page, then the period's average | Some companies tag all shares ever issued. |

### Revenue
When a report tags several totals, arithmetic decides: only the true total satisfies *operating
income + all costs = revenue*. If that settles nothing, the larger figure is used, because the
smaller is normally a part of it, with a caution if it isn't clear. For banks, revenue is net
interest income plus noninterest income, which banks themselves call net revenue.

### Operating income
Only as reported. We tested pre-tax income plus interest expense as a stand-in. It missed the real
figure by more than 24% at one company in four, so a missing value stays missing. Some companies tag
the sum of their segments under this name. A figure that looks like one gets a caution, which was
right in about half of the cases we checked.

### Depreciation and amortization
The larger combined tag wins: McDonald's tags $457M and $2,199M, and the second is the total. If the
combined tag leaves out amortization of intangible assets, that is added. If only depreciation is
found, a note says so, and it's a caution when the company has large intangible assets.

### Capital expenditures
Always shown as a positive number. Software development costs on a line of their own are mentioned
but not included.

### Cash
Subtracting restricted cash from the larger total sounds better, but the plain total matched 24 of 35
balance sheets and the subtraction 8. So the total is used, with a note.

### Debt
Borrowings of every maturity. Operating leases are never included; finance leases only where the
company's own debt line contains them. In this order:

1. A noncurrent line plus everything due within a year.
2. A tag for debt as a whole.
3. A line for "notes and loans" of every kind (Oracle).
4. Separate lines added up, always with a caution.

Around that, the rule guards against two mistakes. *Counting twice:* identical amounts count once,
and lines that only add up to the total are recognized as parts of it. *Missing a part:* a total
can't be smaller than one of its parts. 69 of 1,053 companies had a year in which it was.

For banks and insurers a note says that their debt isn't comparable.

### Equity
There are two figures, because they answer different questions. *Shareholders' equity* belongs to the
company's own shareholders and goes with net income. *Total equity* adds the share of outside owners
in subsidiaries. It goes with operating income, which includes all of those subsidiaries' profit.
Where a report has both and the outside owners' share, they added up in all 360 cases.

### Shares outstanding
Counts stay as reported at the time, so a stock split shows up as a jump, with a note. If the
balance sheet count equals all shares ever issued (Boeing: 1,012M, of which 785M are in investors'
hands) or was filed in the wrong scale, the cover page count is used.

## Periods

- **Only annual and quarterly reports count** (10-K, 10-Q, 20-F, 40-F and their amendments). The
  SEC's file also has numbers from merger and proxy documents, which can describe another company or
  be in the wrong scale.
- **Periods come from dates.** The SEC's `fy` and `fp` labels describe the filing, not the number.
- **Cash flow quarters are differences**, because those statements run from the start of the year.
- **The fourth quarter is calculated:** full year minus first nine months. Nobody files a report for
  it. Both numbers must use the same tags, otherwise the quarter stays blank.
- **Each year cites its own report**, unless a later report corrected the figure by more than
  rounding, or fills a gap in a doubtful one. Corrected figures are marked, and the original is kept.
- **One currency:** the one the company reports in. Nothing is converted.

## Ratios

The formulas are in `ratios.py`. The app shows each one with the amounts that went into it.

| Ratio | Formula |
| --- | --- |
| Effective tax rate | Income tax ÷ income before tax |
| Return on equity | Net income ÷ average shareholders' equity |
| Return on invested capital | Operating income × (1 - tax rate) ÷ average of (debt + total equity - cash) |
| Debt to equity | Debt ÷ shareholders' equity |
| Net debt to EBITDA | (Debt - cash) ÷ (operating income + depreciation and amortization) |

- **Average balances.** Income builds up over a year, so returns use the average of the balance at the
  end of the year and the one a year before. The first year therefore has no return.
- **Quarters** use the income of the last four quarters, so they compare directly with full years.
- **Blank when meaningless**, with the reason: a return on negative equity, a multiple of negative
  EBITDA, or return on invested capital in a year with a loss or a tax rate below 0% or above 50%.
  Banks have only return on equity.
- **Extreme values get a note.** Buybacks leave some companies with hardly any equity: AbbVie's return
  on equity for 2025 is above 15,000%, which says nothing about its business.
- **Only cash is subtracted from invested capital**, not other investments. For a company like Apple,
  which holds large amounts of securities, the return would otherwise be even higher.

Across 485 large companies, the typical (median) return on equity is 15%, return on invested capital
12%, debt to equity 0.75 and net debt to EBITDA 2.2.

## Checks on the result

The checks never change a number. They attach a note to it.

| Check | Example |
| --- | --- |
| Negative amounts that can't be negative | Sign errors in the filing |
| Operating income above revenue | One of the two is incomplete |
| A figure 100 times its neighbours (30 for shares) | Insperity's 2012 share count |
| The tag changed and the amount moved a lot | A different line may have been used |
| Share count jumps | Stock splits, mergers |
| Interest above half of the debt | Ford's 2019 report tags $0.6B of debt and $5.4B of interest |
| Debt falls by over 95% in a year without a matching repayment | Ford 2018: $154B became $0.6B when the tags changed |
| Equity above total assets | Mixed-up balance sheets after a reverse merger (SBC Medical, 2023) |
| Four quarters that don't add up to the year | A quarterly report uses another definition |

## How well it works

**Against printed statements.** For 134 companies we compared the app's annual figures with the
statements in their reports. Revenue matched at all 129 companies where the app shows one. Debt
equals a sum of printed lines at 110 of 134, and is blank at 10. Figures that didn't match
automatically were reviewed by hand, and the real errors among them are listed below.

Income before tax, income tax and both equity figures were compared with the latest reports of 64
companies. Every figure the app showed was right. Income before tax was blank at two, income tax at one.

**In the test suite.** `backend/tests/test_real_companies.py` compares all thirteen metrics with the
printed amounts for Apple, JPMorgan Chase, Walmart, IBM and ASML.

**Blank and doubtful figures**, over the full history of 407 companies:

| Metric | Annual: blank | caution | Quarterly: blank | caution |
| --- | ---: | ---: | ---: | ---: |
| Revenue | 3.9% | 0.7% | 4.5% | 0.7% |
| Operating income | 23.8% | 2.6% | 24.9% | 2.8% |
| Income before tax | 9.7% | 0.1% | 13.5% | 0.1% |
| Income tax | 7.7% | 0.1% | 10.3% | 0.1% |
| Net income | 0.3% | 0.3% | 0.1% | 0.2% |
| Depreciation and amortization | 4.2% | 2.5% | 8.5% | 1.2% |
| Operating cash flow | 0.5% | 0.4% | 1.8% | 0.1% |
| Capital expenditures | 12.6% | 1.1% | 16.7% | 0.5% |
| Cash | 6.5% | 0.4% | 0.7% | 0.0% |
| Debt | 18.6% | 16.0% | 14.6% | 14.5% |
| Shareholders' equity | 6.1% | 1.1% | 0.3% | 1.3% |
| Total equity | 6.1% | 0.0% | 0.3% | 0.0% |
| Shares outstanding | 14.1% | 7.2% | 1.8% | 8.0% |

## Known limits

**What the SEC's file leaves out.** Company-specific tags and figures per division or share class
aren't in it. Debt is therefore blank for Berkshire Hathaway, recent years of Ford and Deere, and
capital expenditures for recent years of ConocoPhillips.

**Not supported yet.** Companies that report under IFRS (most foreign companies) get a message
instead of figures. Foreign companies that do use US rules have annual figures only.

**Figures that are known to be off**, in millions:

| Company | Figure | App | Report | Warned? |
| --- | --- | ---: | ---: | --- |
| Ford | Debt FY2018 to FY2020 | 600, 600, 471 | far higher | Yes |
| IBM | Debt FY2019 | 70,421 | about 62,900 | Yes |
| Saul Centers | Debt FY2025 | 1,815.5 | about 1,600 | Yes |
| Cisco | D&A FY2026 | 1,616 | 2,540 | Yes |
| Brown-Forman | Revenue before FY2019, includes excise tax (FY2018) | 4,201 | 3,248 | **No** |
| PG&E | Debt FY2019, reclassified during bankruptcy | 0 | far higher | Yes |
| Ford | D&A FY2025, includes write-downs | 15,974 | lower | **No** |
| GE | D&A FY2025, amortization of 357 left out | 863 | 1,220 | **No** |
| Microsoft | D&A FY2026 | 39,000 | 38,534 | **No** |
| Home Depot | D&A FY2025 | 4,059 | 4,121 | **No** |

Others like these surely exist among the companies we didn't check. Before relying on a figure,
open the filing linked next to it.

## Changing a rule

1. Find the printed figure in the report itself, not on a data website.
2. Write a test with the real tags and amounts (`test_rules.py`), then change the rule.
3. Compare old and new results over many companies. A fix for one company often breaks another:
   the first fix for one real-estate company's debt changed three others that had been right.
