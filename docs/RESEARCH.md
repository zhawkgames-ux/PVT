# The research assistant

How the Research page finds notable changes, how the assistant answers, and what stops it from making
things up. The code is in `backend/app/research/`, `backend/app/filings/` and
`backend/app/services/company_research.py`.

## Notable changes

Found by fixed rules, without a language model. The latest fiscal year is compared with the year before,
and the latest quarter with the same quarter a year earlier (a quarter has seasons). A change is listed when:

| Figure | Changed by at least | And the change is at least |
| --- | --- | --- |
| Revenue growth | 10 points | |
| Operating margin | 4 points | |
| Net margin | 5 points | |
| Effective tax rate | 8 points | |
| Free cash flow | 30%, or the sign changed | 3% of revenue |
| Capital expenditures | 35% | 2% of revenue |
| Cash and equivalents | 35% | 5% of revenue |
| Total debt | 25% | 5% of revenue |
| Shares outstanding | 4% | |

The limits are our judgment, not a standard. The last column keeps out small items: a tiny debt that
triples isn't news. A missing figure is never a change.

## How a question is answered

1. The backend collects the sources: the figures of six years and five quarters, each with an id such as
   `F12`, the DCF with the saved assumptions where it matters, and the sections *Business*, *Risk Factors*
   and *Management's Discussion and Analysis* of the latest 10-K.
2. One request goes to Claude with these sources and the question. The answer is a list of claims.
3. Each claim is checked. What fails is left out, and the page says how many claims and why.
4. The answer is stored with its figures, so it stays as it was shown.

### The checks

| Rule | What it prevents |
| --- | --- |
| The model writes `{F12}`, and the app puts the stored figure there | Invented or mistyped figures |
| A claim needs a figure or a quote | Opinions and outside knowledge |
| A quote has to be in the source word for word (20 to 600 characters; only typography may differ) | Invented quotes |
| Any other number has to be in the claim's quotes with the same scale. `$6.7 billion` doesn't support `$6.7 million`. A year may also come from the period of a figure. Words like "doubled" count as numbers | Own calculations and wrong numbers |

### What the checks can't do

- **Meaning.** A correct quote can be read wrongly, "rose" can be written where "fell" is right, and a
  figure can be placed in the wrong sentence. That's why figures link to their source and quotes are
  printed below each claim.
- **Completeness.** Nothing tells you what the assistant left out.
- **The report itself.** It is the company's own view of itself.

## Reading the 10-K

The SEC publishes reports as web pages, without marking the sections. `annual_report.py` looks for the
headings ("Item 1A. Risk Factors") and takes the candidate with the most text, because the table of
contents and cross-references use the same words.

Tried with 25 large companies on 2026-12-12: about 20 had all three sections. Known gaps:

- Intel and General Electric use their own headings, so no section is found.
- JPMorgan Chase and ExxonMobil print their discussion elsewhere in the document; *Business* and *Risk
  Factors* work.
- Foreign companies such as ASML file other forms (20-F) and have no 10-K.

The page says so in each case, and questions that need a missing section are switched off. Long
reports: at most 600,000 characters are sent. A section that doesn't fit is left out whole, and the answer says so.

## Cost and limits

- The key comes from `ANTHROPIC_API_KEY` in `backend/.env`. Each question is billed to its owner. A Claude
  subscription doesn't include it.
- Roughly 10 to 50 US cents per question with `claude-opus-5-5` ($4 per million input tokens and $20 per
  million output tokens, checked 2026-12-12). This is calculated from the length of the reports, not measured.
  A very long report can cost about a dollar. Each answer shows its own estimate.
- `RESEARCH_DAILY_LIMIT` (20) limits the questions within 24 hours. Failed and deleted ones count too,
  because they may have been billed. A spending limit in the Claude Console is a good second safeguard.

## Privacy

Sent to Anthropic: the question, the company's public figures and report, and for DCF questions and free
questions the saved DCF assumptions. Not sent: share prices (Finnhub doesn't allow sharing them),
peers, or anything from `.env` except the API key itself.

## Not tested yet

Everything up to the request, and everything after the answer, is tested with recorded or scripted answers.
No question has been sent to the real Claude API yet, because that needs a key. How often good claims are
wrongly left out is therefore unknown.
