# Test data from the SEC

Everything in this folder is real data published by the SEC, trimmed to what the tests need.
Values were never edited, only removed.

| File | Source | Downloaded |
| --- | --- | --- |
| `companyfacts/<ticker>.json` | `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` | 2026-12-11 |
| `sec_company_tickers_exchange_sample.json` | `https://www.sec.gov/files/company_tickers_exchange.json` | 2026-12-11 |

**Company facts.** Each file keeps the tags this app reads (`RULE_TAGS`, `PERIOD_TAGS` and `VALUATION_TAGS`), from a
few reports only:

| File | Why this company | Reports kept |
| --- | --- | --- |
| `AAPL.json` | Technology; quarters have to be calculated | 10-K for FY2024 and FY2025, 10-Q for Q1 to Q3 FY2025 |
| `JPM.json` | A bank: no operating income, its own revenue definition | 10-K for FY2025 |
| `WMT.json` | Fiscal year ends in January; net sales aren't total revenue | 10-K for FY2026 |
| `IBM.json` | Restated its figures after a spin-off | 10-K for FY2020 and FY2021 |
| `ASML.json` | Foreign company: form 20-F, euros | 20-F for FY2025 |

`tests/test_real_companies.py` compares the app's results with the amounts printed in those
reports. If a rule starts using a new tag, add that tag to the files first, or the tests won't see
it.
