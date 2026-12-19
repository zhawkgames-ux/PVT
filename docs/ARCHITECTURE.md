# Architecture

> **Status:** Phase 7 (deployment) built; all phases complete. This document describes the target system and marks
> what exists today. Update it whenever a phase changes the design.

## 1. The big picture

The terminal is two applications that talk to each other over HTTP:

- **Frontend** (`frontend/`): Next.js, React, TypeScript and Tailwind. It renders the UI,
  formats numbers for display and collects user input. It **never calculates a financial figure itself**.
- **Backend** (`backend/`): Python and FastAPI. It fetches and caches source data, normalizes it,
  and runs every financial calculation in a dedicated, tested module.

```text
┌──────────────────────────────────────────────┐
│ Browser: React UI                            │
│ search · tables · charts · assumption inputs │
└──────────────────────┬───────────────────────┘
                       │ same-origin requests to /api/*
┌──────────────────────▼───────────────────────┐
│ Next.js server   (frontend/, port 3000)      │
│ renders pages · proxies /api/* to FastAPI    │
└──────────────────────┬───────────────────────┘
                       │ HTTP + JSON
┌──────────────────────▼───────────────────────┐
│ FastAPI          (backend/, port 8000)       │
│  api/        routes: validate input, shape   │
│              output, HTTP status codes       │
│  services/   caching, freshness, fallbacks   │
│  financials/ SEC tags → standard metrics     │
│  finance/    valuation models                │
│  providers/  one adapter per data source     │
│  db/         SQLAlchemy models + sessions    │
└──────────┬──────────────────────┬────────────┘
           │ SQLAlchemy           │ httpx2
┌──────────▼──────────┐  ┌────────▼─────────────────────────────┐
│ SQLite (→ Postgres) │  │ External data                        │
│ cached source data, │  │ SEC company ticker directory  P1 ✓   │
│ saved models      ✓ │  │ SEC Company Facts             P2 ✓   │
└─────────────────────┘  │ SEC company profiles          P2 ✓   │
                         │ Finnhub: share prices, peers         │
                         │ SEC filing documents (for AI)    P6  │
                         └──────────────────────────────────────┘
```

### Who owns what

| Layer | Owns | Must never |
| --- | --- | --- |
| Frontend | Layout, navigation, number formatting, charts, user input | Compute valuation outputs or call the SEC directly |
| `api/` | Input validation, response schemas, status codes | Contain business logic |
| `services/` | Orchestration: caching, freshness, choosing a data source | Parse external file formats |
| `providers/` | Talking to one external source and translating its format | Know about HTTP routes or the UI |
| `financials/` | Mapping, periods, checks and ratios, as pure functions | Do I/O (network, database) |
| `finance/` | Deterministic math on plain inputs | Do I/O (network, database) |
| `db/` | Persistence | Be imported by `finance/` |

Keeping the math in `finance/`, with no network or database access, is what makes it testable:
a function that only takes numbers in and gives numbers back can be checked against a hand
calculation.

## 2. Walk-through: what happens when you search

1. You type `appl` in the top-bar search. After a 150 ms pause, the browser requests
   `GET /api/companies/search?q=appl&limit=8` from the **Next.js** server (same origin, so no CORS).
2. Next.js forwards the request to FastAPI (`frontend/next.config.ts` → `rewrites`).
3. The route (`app/api/routes/companies.py`) validates `q` (1–64 characters) and `limit` (1–25)
   and calls `CompanyDirectoryService.search`.
4. The service checks how old its cached copy of the SEC ticker directory is. If it's missing or
   older than 24 hours, it re-downloads it. After a failure it waits 5 minutes before retrying.
5. It runs up to five small SQL queries, one per match type, and ranks the candidates with the pure
   function `rank_companies` (`app/services/company_search.py`).
6. The JSON response has the `results`, plus a `source` block that says where the data came from,
   when it was retrieved, and whether it's stale or mock.
7. The UI renders the results. If `source.is_mock` is true it shows an amber **MOCK** badge, and if
   `source.notice` is set it shows that caveat.

### What happens when you open a Financials page

1. The browser requests `GET /api/companies/AAPL/financials?frequency=annual`.
2. `CompanyFinancialsService` looks up the ticker in the directory to get the company's SEC number.
3. `DocumentCache` returns the stored Company Facts file if it's younger than 24 hours, and downloads
   it otherwise. If the SEC can't be reached, the old copy is used and marked stale. Without any
   copy the request fails with a clear message: mock figures never stand in for a real company.
4. `app/financials` does the rest in memory: read the facts, work out the periods, apply the
   mapping rules, run the checks, calculate the ratios ([DATA_MAPPING.md](DATA_MAPPING.md)).
5. The response has every figure with its parts, notes and filings. The page formats and shows it.

### What happens when you change a DCF assumption

1. Opening the page requests `GET /api/companies/AAPL/dcf`. `CompanyDcfService` reads the same cached
   SEC file as the Financials page, and `derive_starting_point` turns it into starting assumptions, each
   with its explanation. The response already contains the first valuation.
2. When you change a number, the browser waits 250 ms and sends all assumptions to
   `POST /api/valuation/dcf`. If you keep typing, the earlier request is cancelled.
3. The backend calculates the valuation and the sensitivity table from the request alone. It stores
   nothing. Impossible assumptions, such as terminal growth above the WACC, get a 422 with a sentence
   that the page shows as is.

### What happens on the Comps page

1. The peers are in the page's address, for example `?peers=MSFT,GOOGL`, so they survive a reload. If there
   are none, `GET /api/companies/AAPL/peers` asks Finnhub for suggestions.
2. `POST /api/companies/AAPL/comps` sends the peers and everything the user entered. `CompsService` reads
   up to six companies at a time and keeps their figures in memory, so that a changed price is quick.
3. Prices are cached for 15 minutes. If one peer fails, its row says why and the others still work.

### What happens on the Valuation page

1. **Save** on the DCF or Comps page sends the entries to `PUT /api/companies/AAPL/saved/dcf` or
   `/saved/comps`. Only what the user changed is stored, as one JSON text per company and kind.
2. `POST /api/companies/AAPL/valuation` puts those entries on top of the latest figures. It uses the same
   functions as the DCF and Comps pages, so the results can't differ. Nothing saved means starting
   assumptions and suggested peers.
3. Editing a scenario sends the same request with the scenarios in it. They are stored only on Save.

### What happens on the Research page

1. `GET /api/companies/AAPL/research` returns the notable changes, the state of the annual report and earlier
   answers. `AnnualReportService` downloads the 10-K, keeps only the three sections, and stores them for seven days.
2. A question goes to `POST` on the same address. `CompanyResearchService` numbers the figures, asks Claude
   once, and passes each claim through `research/check.py`. Only checked claims are stored and returned.
3. One question at a time, and at most `RESEARCH_DAILY_LIMIT` within 24 hours. Next.js waits up to 250 seconds
   for an answer (`proxyTimeout`).

### Sector and industry

The Overview page asks for `GET /api/companies/AAPL/profile` separately, so a problem there never
blocks the rest of the page. `CompanyProfileService` works like the financials service, with copies
kept for seven days. The stored copy leaves out the list of filings, which is most of the download.

## 3. Data provider interface

Sources differ in what they can do. The SEC has filings but no share prices. A market-data API has
prices but no XBRL facts. So instead of one big `FinancialDataProvider` class, every capability gets
its own small interface (a Python `Protocol`), and a provider implements only the ones it really
supports:

| Capability (Protocol) | Phase | Implementations |
| --- | --- | --- |
| `CompanyDirectoryProvider`: who exists? ticker, name, CIK, exchange | P1 | `SecCompanyDirectoryProvider` ✓, `MockCompanyDirectoryProvider` ✓ |
| `FundamentalsProvider`: reported statement facts | P2 | `SecFundamentalsProvider` ✓, `MockFundamentalsProvider` ✓ |
| `CompanyProfileProvider`: sector and industry | P2 | `SecProfileProvider` ✓, `MockCompanyProfileProvider` ✓ |
| `MarketDataProvider`: prices, for market cap and multiples | P4 | ✓ Finnhub (optional key), mock |
| `AnnualReportProvider`: text of the 10-K, for the assistant | P6 | `SecAnnualReportProvider` ✓ |
| `LanguageModel`: answers from given sources | P6 | `ClaudeModel` ✓ (optional key) |

```python
class CompanyDirectoryProvider(Protocol):
    info: ProviderInfo          # id, display name, is_mock, verification URL
    source_url: str | None      # exact dataset URL, for provenance

    def fetch_companies(self) -> list[CompanyRecord]: ...
```

**Adding a provider:** implement the protocol in `app/providers/<name>.py`, wire it in the
composition root (`app/main.py → build_services`), and add tests that use a recorded
fixture and `httpx2.MockTransport`. Tests never touch the network.

## 4. Data integrity rules (the accuracy contract)

These rules apply to every phase. Code review should reject changes that break them.

1. **Provenance on every response.** Each data response carries a `source` block:
   `provider_id`, `provider_name`, `is_mock`, `retrieved_at`, `is_stale`, `notice`,
   `dataset_url`, `provider_url`. Every reported number also carries its SEC tags, period, form type,
   filing date and accession number.
2. **Mock data is fictional and kept apart.** Mock companies have invented names and
   tickers (`DEMO1`–`DEMO6`). They live only in code (`app/providers/mock.py`), are never written to
   the database, are never mixed with real data in one response, and are always flagged
   `is_mock: true` and shown with a MOCK badge.
3. **Real but old beats fake.** If the SEC is unreachable, the API serves its cached SEC data,
   flagged `is_stale`, before it falls back to mock data.
4. **Missing is not zero.** Unavailable values are `null` in JSON, `None` in Python and `NaN` in
   pandas, with a reason attached. We never call `fillna(0)` on financial facts. A derived metric with
   a missing input is itself missing.
5. **Units and currency are explicit.** Values are stored in full units (USD, not USD thousands)
   with a unit or currency code. Scaling for display (K/M/B) happens only in the frontend formatter.
   No arithmetic mixes currencies. Non-USD filers are flagged until FX handling is designed.
6. **Enterprise value and equity value are never confused.** Enterprise value (EV) is the value
   of operations to *all* capital providers. Equity value = EV − debt − preferred stock −
   non-controlling interests + cash and non-operating assets. Per-share value always divides
   **equity** value by **diluted** shares. API fields say which one they are (`enterprise_value`,
   `equity_value`), never just `value`.
7. **The DCF is internally consistent.** Unlevered free cash flow (cash available to all capital
   providers) is discounted at WACC (the return all capital providers require). Levered cash flows
   are never discounted at WACC. Terminal growth must be below WACC, and this is validated.
8. **Assumptions are not facts.** Reported figures are read-only. Forecast inputs are
   editable *assumptions*, labelled as such, and the way their defaults are derived is documented
   (for example, "3-year average EBIT margin").
9. **Calculations are deterministic.** The same inputs always produce the same outputs. Valuation
   math lives in `backend/app/finance/` as pure, unit-tested functions. The AI assistant may
   explain results but never produces numbers. Claims without a checked source are left out
   ([RESEARCH.md](RESEARCH.md)).

## 5. Folder structure

`✓` = exists now.

```text
.
├── README.md                    ✓ quick start + project status
├── render.yaml                  ✓ backend settings for Render
├── .github/workflows/checks.yml ✓ CI: lint, types, tests, build
├── Makefile                     ✓ one-word commands: make setup / dev-backend / test …
├── docs/
│   ├── ARCHITECTURE.md          ✓ this file
│   ├── ROADMAP.md               ✓ milestone plan + checklists
│   ├── DATA_MAPPING.md          ✓ from SEC tags to standard metrics, accuracy, known limits
│   ├── COMPS.md                 ✓ comparable companies: formulas, prices, limits
│   ├── RESEARCH.md              ✓ the assistant: sources, checks, costs, limits
│   ├── VALUATION.md             ✓ the DCF model: formulas, starting assumptions, limits
│   └── DECISIONS.md             ✓ why we chose what we chose
├── backend/
│   ├── pyproject.toml           ✓ tool config (pytest, ruff)
│   ├── alembic.ini              ✓ for writing migration steps
│   ├── requirements.txt         ✓ pinned runtime dependencies
│   ├── requirements-dev.txt     ✓ + test and lint tools
│   ├── .env.example             ✓ documented settings (copy to .env)
│   ├── data/                    ✓ SQLite database file (git-ignored)
│   ├── app/
│   │   ├── main.py              ✓ app factory + wiring (the "composition root")
│   │   ├── config.py            ✓ settings from environment variables
│   │   ├── cli.py               ✓ maintenance commands (refresh the cache)
│   │   ├── api/
│   │   │   ├── deps.py          ✓ FastAPI dependencies
│   │   │   └── routes/          ✓ health.py, companies.py, research.py, saved.py, valuation.py
│   │   ├── schemas/             ✓ Pydantic models = the API contract
│   │   ├── services/            ✓ company_directory.py, company_search.py, company_profile.py, company_financials.py, company_dcf.py, company_comps.py, company_valuation.py, company_research.py, annual_reports.py, saved_models.py, market_data.py, document_cache.py
│   │   ├── providers/           ✓ base.py, sec_edgar.py, mock.py, mock_fundamentals.py, finnhub.py, claude.py
│   │   ├── db/                  ✓ models.py, session.py, migrations/ (Alembic steps)
│   │   ├── filings/             ✓ annual_report.py: sections of a 10-K
│   │   ├── research/            ✓ facts.py, changes.py, questions.py, check.py (decides which claims are shown)
│   │   ├── financials/          ✓ facts, periods, rules, debt, statements, checks, ratios, valuation_items
│   │   └── finance/             ✓ latest.py, dcf.py, starting_point.py, scenarios.py, comps.py (pure functions)
│   └── tests/
│       ├── fixtures/            ✓ small recorded samples of real source payloads
│       └── test_*.py            ✓
└── frontend/
    ├── next.config.ts           ✓ /api/* → FastAPI proxy
    ├── .env.example             ✓
    └── src/
        ├── app/                 ✓ routes (Next.js App Router)
        │   ├── layout.tsx       ✓ fonts, metadata, providers, app shell
        │   ├── page.tsx         ✓ dashboard
        │   ├── not-found.tsx    ✓ 404 page
        │   ├── error.tsx        ✓ last-resort error page (expected errors are shown in place)
        │   └── companies/[ticker]/
        │       ├── page.tsx     ✓ overview · ✓ financials/ · ✓ dcf/ · ✓ comps/ · ✓ valuation/ · ✓ research/
        │       └── not-found.tsx ✓ unknown ticker
        ├── components/
        │   ├── layout/          ✓ AppShell, TopBar, Sidebar (drawer on mobile), StatusBar, DataModeBadge
        │   ├── providers/       ✓ SystemStatusProvider: polls /api/status, shared by every indicator
        │   ├── search/          ✓ CompanySearch (ARIA combobox, `/` and ⌘K)
        │   ├── dashboard/       ✓ coverage, recently viewed, data sources, modules panels
        │   ├── financials/      ✓ charts, table, details of the selected figure, notes
        │   ├── comps/           ✓ table of peers, values at their multiples, chart
        │   ├── valuation/       ✓ ranges by method, scenarios, summary
        │   ├── research/        ✓ notable changes, questions, answers with their sources
        │   ├── dcf/             ✓ projection, assumptions, steps to the value per share, sensitivity
        │   ├── company/         ✓ CompanyFrame (header + module tabs), overview, sector and industry, skeleton
        │   └── ui/              ✓ Panel, Badge, SourceBadge, Notice, Stat, … (shared building blocks)
        ├── hooks/               ✓ useNow (clock outside render), useRecentCompanies (localStorage), useIsClient
        └── lib/                 plain TypeScript, unit-tested with Vitest (*.test.ts beside each file)
            ├── api/             ✓ typed API client + response types
            ├── charts.ts        ✓ what the Financials charts show, including gaps and warnings
            ├── data-mode.ts     ✓ live / stale / mock / offline, derived from /api/status
            ├── comps.ts         ✓ the Comps page: peers, entries, and the request to the backend
            ├── dcf.ts           ✓ the DCF form: entries, missing values, and the request to the backend
            ├── format.ts        ✓ number and date formatting
            ├── modules.ts       ✓ navigation config: modules and their phases
            ├── research.ts      ✓ the Research page: questions, labels, figures
            ├── saved.ts         ✓ whether the entries on a page are the saved ones
            ├── valuation.ts     ✓ the Valuation page: scale, labels, and the scenario form
            └── recent-companies.ts ✓ recently-viewed list logic
```

## 6. Configuration

All configuration comes from environment variables. For local development, put them in
`backend/.env` and `frontend/.env.local`, which are git-ignored. Templates are in the `.env.example` files.

| Variable | Where | Default | Purpose |
| --- | --- | --- | --- |
| `SEC_USER_AGENT` | backend | *(empty)* | **Required for live SEC data.** Name + contact email, per the SEC fair-access policy. Requests without one get HTTP 403. |
| `DATA_PROVIDER` | backend | `sec` | `sec` = real data (mock only as a labelled fallback); `mock` = fictional demo data only |
| `DIRECTORY_MAX_AGE_HOURS` | backend | `24` | Refresh the cached ticker directory after this many hours |
| `FINANCIALS_MAX_AGE_HOURS` | backend | `24` | Download a company's financial data again after this many hours |
| `FINANCIALS_CACHE_MAX_COMPANIES` | backend | `300` | Companies to keep; the oldest downloads are dropped |
| `FINNHUB_API_KEY` | backend | *(empty)* | Optional. Share prices and suggested peers; without it, prices are entered by hand |
| `QUOTE_MAX_AGE_MINUTES` | backend | `15` | Ask for a share price again after this many minutes |
| `ANTHROPIC_API_KEY` | backend | *(empty)* | Optional. The research assistant; **each question is billed** |
| `RESEARCH_MODEL` | backend | `claude-opus-5-5` | The language model that answers |
| `RESEARCH_DAILY_LIMIT` | backend | `20` | Most questions within 24 hours |
| `PUBLIC_MODE` | backend | `false` | For a version anyone can open: nothing is saved; the assistant and Finnhub prices are off |
| `DATABASE_URL` | backend | SQLite at `backend/data/terminal.db` | Any SQLAlchemy URL. PostgreSQL: `postgresql://…` |
| `TEST_DATABASE_URL` | tests | *(empty)* | An empty PostgreSQL database to run the tests on (CI) |
| `API_BASE_URL` | frontend | `http://127.0.0.1:8000` | Where Next.js sends `/api/*` requests |

## 7. Database

- **Now:** one SQLite file. SQLAlchemy 2.0 keeps the code database-neutral, so moving to Postgres
  means changing `DATABASE_URL` and installing a driver.
- **Tables (P1):** `companies` holds the cached SEC directory, real data only. `dataset_syncs`
  records when each cached dataset was refreshed and from where.
- **Tables (P2):** `cached_documents` holds downloaded Company Facts files, compressed and unchanged.
- **Tables (P5):** `saved_models` holds what the user saved: one JSON text per company and kind.
  **Unlike everything else in the file, it can't be downloaded again.** Deleting
  `backend/data/terminal.db` deletes it. Entries for demo companies are stored under `mock:`.
- **Tables (P6):** `research_answers` holds the answers as they were shown, and counts questions for the limit.
- **Migrations (P7):** Alembic steps in `app/db/migrations/versions` run on every start. A database
  from before Phase 7 is recognized and kept. Times are always returned in UTC (`UtcDateTime`), because
  PostgreSQL returns them in its server's time zone.
- **Online:** PostgreSQL on Neon ([DEPLOYMENT.md](DEPLOYMENT.md)).

## 8. Testing strategy

| What | How |
| --- | --- |
| Providers | Recorded fixtures + `httpx2.MockTransport`; no network in tests |
| Services | Fake providers, a temporary SQLite file (or PostgreSQL with `TEST_DATABASE_URL`), and a fake clock |
| Migrations | The steps must build the same tables as the models; old databases keep their entries |
| CI | GitHub Actions runs everything above, on SQLite and PostgreSQL, on every push |
| Mapping rules | Small invented reports per rule, and real trimmed SEC files compared with printed statements |
| API | FastAPI `TestClient` against a fully wired app |
| Finance engine (P3+) | Hand-calculated textbook examples, invariants (higher WACC ⇒ lower value), error cases |
| Frontend logic | Vitest for pure functions (formatting, storage) |
| Frontend build | ESLint, TypeScript strict mode, `next build` |
