# Valuation Terminal

A research and valuation workspace for US public companies: dark, dense and keyboard-friendly.
It has company search and up to 20 years of historical financials from SEC EDGAR, where every figure
links to the filing it came from. It values companies with a DCF model, scenarios and comparable
companies, side by side on one page. An optional AI research assistant has to prove every claim with a
figure or a quote from the annual report.

> Portfolio project, for research and education. Not investment advice.

## Status

**All seven phases are built:** the application foundation, company financials, the DCF valuation
model, comparable companies, the valuation page, the research assistant, and everything needed to put
it online. It isn't online yet, because that needs your own accounts ([how](docs/DEPLOYMENT.md)).
The assistant hasn't been tried with the live Claude API yet, only with scripted answers.

![Financials page: Apple's revenue, margins, free cash flow and debt over ten years](docs/images/financials.png)

| | |
| --- | --- |
| ![The DCF page](docs/images/dcf.png) | ![The Valuation page with ranges by method](docs/images/valuation.png) |
| ![The Research page with notable changes](docs/images/research.png) | ![The dashboard](docs/images/dashboard.png) |

*Screenshots of the public version, which saves nothing and has no prices or AI.*

What works today:

- **Company search** by ticker or name over the SEC's directory of about 10,000 tickers (Nasdaq,
  NYSE, OTC and others). Press `/` or `⌘K` anywhere. Type names the way you'd say them: `BRK.B` finds
  `BRK-B`, and `mcdonald's` finds MCDONALDS CORP.
- **Company page**: ticker, name, exchange, sector, industry, SEC CIK and a link to the company's
  EDGAR filings, with tabs for the modules that later phases add.
- **Financials page**: the main lines of the income statement, cash flow statement and balance sheet,
  by year or quarter, plus growth, margins, EBITDA, free cash flow, net debt, return on equity,
  return on invested capital and leverage.
- **Charts** of revenue, margins, free cash flow, net income, cash and debt, for years or quarters.
- **A source for every figure**: select a number to see the tags and amounts it consists of and a
  link to the filing. Doubtful figures carry a warning, and missing ones a reason.
- **DCF model**: a discounted cash flow valuation that starts from the company's own figures. Every
  assumption can be changed and says where it comes from. With a projection table, the steps from
  enterprise value to value per share, and a sensitivity table ([method](docs/VALUATION.md)).
- **Comps**: the company next to peers you choose, with five multiples, their statistics and the value
  per share they imply. Prices come from Finnhub or are entered by hand ([method](docs/COMPS.md)).
- **Valuation page**: the DCF, bear and bull scenarios and the peers' multiples as ranges on one scale
  next to the share price, with a print version ([method](docs/VALUATION.md#the-valuation-page)).
- **Research page**: notable changes found by fixed rules, and an assistant that answers from the company's
  figures and its 10-K. The app fills in every figure itself, looks up every quote, and leaves out claims
  that fail ([method](docs/RESEARCH.md)).
- **Saving**: your DCF assumptions, peers, prices and scenarios are kept for each company.
- **Dashboard**: directory coverage, recently viewed companies, data-source health with setup
  help, and the module roadmap.
- **Provenance everywhere**: every API response says where its data came from and when. When real
  data is unavailable, the app falls back to six *fictional* companies (`DEMO1` to `DEMO6`),
  labelled **Mock data** in amber wherever they appear.

## Quick start (macOS)

Requirements: Python 3.12+, Node.js 24.15+ ([nvm](https://github.com/nvm-sh/nvm) reads `.nvmrc`), and
`make` (included with the Xcode command line tools). Everything except the AI
assistant is free, and API keys are optional.

```bash
nvm install
```

```bash
make setup
```

The SEC requires every program that downloads its data to identify itself with a name and a
contact email ([fair-access policy](https://www.sec.gov/os/accessing-edgar-data)). Open
`backend/.env` (created by `make setup`) and set:

```text
SEC_USER_AGENT="Your Name your.email@example.com"
```

Share prices are optional. The Comps page also accepts prices entered by hand. To load them
automatically, get a free key at [finnhub.io](https://finnhub.io/register) (personal use only) and add
it to the same file. The file is git-ignored, so the key stays on your computer:

```text
FINNHUB_API_KEY=your_key
```

The assistant on the Research page is optional too, and **each question costs money**, roughly 10 to 50 US
cents. It needs a key from the [Claude Console](https://platform.claude.com/settings/keys):

```text
ANTHROPIC_API_KEY=your_key
```

Then start the two apps in two terminals:

```bash
make dev-backend
```

```bash
make dev-frontend
```

Open <http://localhost:3000>. API documentation is at <http://localhost:3000/api/docs>. Without
`SEC_USER_AGENT` everything still runs, on mock data that is clearly labelled as such.

## Commands

| Command | What it does |
|---|---|
| `make setup` | Install everything (first run) |
| `make dev-backend` | Run the API at http://127.0.0.1:8000 (reloads on save) |
| `make dev-frontend` | Run the web app at http://localhost:3000 (reloads on save) |
| `make test` | Run every test suite (pytest and Vitest) |
| `make lint` | Lint and type-check both apps |
| `cd backend && .venv/bin/alembic revision --autogenerate -m "…"` | Write a migration step after changing a table ([how](docs/DEPLOYMENT.md#database-changes)) |
| `make refresh-directory` | Download the SEC company directory into the local cache now |

## How it fits together

```text
Browser ──► Next.js (frontend/, :3000) ──/api/*──► FastAPI (backend/, :8000) ──► SEC EDGAR
            pages, UI, formatting                   providers · cache (SQLite) · calculations      (and, with keys,
                                                                               Finnhub and Claude)
```

The browser only ever talks to Next.js, which forwards `/api/*` to FastAPI. The backend owns all
data and every calculation. The frontend displays numbers; it never computes a financial figure.
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full design and
[docs/DECISIONS.md](docs/DECISIONS.md) for why each choice was made.

## Data integrity rules

- Real and mock data are never mixed, and mock data is always labelled.
- A missing value is shown as `—`, never as `0`.
- Valuation math runs only in the backend's tested `finance/` module. The AI assistant may
  explain numbers but never produces them, and claims without a checked source aren't shown.
- Every reported figure can be traced to a filing. How SEC tags become standard metrics, how that was
  checked and where it's still wrong: [docs/DATA_MAPPING.md](docs/DATA_MAPPING.md).
- Assumptions are inputs you can edit, not facts.

## Tech stack

Next.js 16 · React 19 · TypeScript · Tailwind CSS 4 · Recharts · Vitest — Python 3.12 ·
FastAPI · Pydantic · SQLAlchemy · Alembic · Pandas · SQLite or PostgreSQL · pytest · Ruff ·
GitHub Actions.

## Data sources

Company data comes from [SEC EDGAR](https://www.sec.gov/edgar), which is public. This project follows
the SEC's fair-access rules (an identifying User-Agent and at most 10 requests per second) and is
not affiliated with the SEC.
