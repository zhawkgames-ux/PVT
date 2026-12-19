# Roadmap

We build one phase at a time. A phase is **done when its exit criteria pass**, not when the code
"mostly works". Each phase updates `ARCHITECTURE.md`, `DECISIONS.md` and the README.

---

## Phase 1: Application foundation (complete)

**Goal:** a running full-stack skeleton with real company search.

- [x] Repository layout: `frontend/`, `backend/`, `docs/`, `Makefile`
- [x] FastAPI app: settings from environment variables, SQLite, `/api/health` and `/api/status`, JSON error handling
- [x] Provider interface, SEC EDGAR company-directory provider, and a mock (fictional) provider
- [x] Cached directory with a freshness policy: 24 h maximum age, background refresh, back-off after failures
- [x] Company search API (ranked; `BRK.B` = `BRK-B`) and company lookup by ticker
- [x] Next.js app shell: dark theme, top bar with global search (`/` shortcut), sidebar, status bar
- [x] Dashboard: directory coverage, recently viewed companies, data sources, module overview
- [x] Company page shell with module tabs (future modules visibly disabled)
- [x] Responsive layout (sidebar becomes a drawer on small screens)
- [x] Tests: pytest (backend), Vitest (frontend), ESLint, TypeScript, production build

**Exit criteria:** search a real company by ticker or name and open its page. Without SEC data, the
app keeps working on clearly labelled mock data. All checks pass.

**Status:** complete (2026-12-11). Checked in the browser, at desktop and phone sizes:
- **Real SEC data:** 10,338 tickers from 7,953 companies, every row usable. 102 well-known company
  names, typed the way people write them, each put the expected company first.
- **Degraded states:** mock data, stale data while the SEC is unreachable, API offline and recovery.

---

## Phase 2: Company financial profiles (complete)

**Goal:** trustworthy historical financials for companies that file with the SEC.

Part 1, data integration (complete, 2026-12-12)
- [x] SEC Company Facts client: rate limit (8 requests/second, the SEC allows 10), retries, clear errors
- [x] Document cache: 24 h maximum age, the old copy is served during an outage, size limit
- [x] Concept mapping with a rule per metric ([DATA_MAPPING.md](DATA_MAPPING.md))
- [x] Fiscal years and quarters from dates; calculated fourth quarters; restatements marked
- [x] Growth, operating and net margin, EBITDA, free cash flow, net debt
- [x] Plausibility checks, and a source, formula and notes for every figure
- [x] Financials page: annual and quarterly table, details of the selected figure
- [x] Tests against the printed statements of five companies

Part 2, the rest of the profile (complete, 2026-12-12)
- [x] Charts (Recharts): revenue, margins, free cash flow and net income, cash and debt
- [x] Sector and industry from the SEC `submissions` API (the SEC's own groups, see D23)
- [x] More ratios: effective tax rate, return on equity, return on invested capital, debt to equity, net debt to EBITDA

Later, if needed: IFRS tags for foreign companies; Alembic migrations once a table changes (D20).

**Exit criteria:** for five diverse companies, the key figures match the annual report.

| Kind of company | Checked with | Result |
| --- | --- | --- |
| Technology company | Apple, FY2025 and its four quarters | matches |
| Bank | JPMorgan Chase, FY2025 | matches; two figures don't exist there and are blank |
| Retailer with a non-December year | Walmart, FY2026 | matches |
| Company with restatements | IBM, FY2020 and FY2021 | matches |
| Foreign company | ASML, FY2025, in euros | matches |

`backend/tests/test_real_companies.py` repeats this comparison on every test run.

---

## Phase 3: DCF valuation model (complete, 2026-12-12)

**Goal:** an editable, transparent unlevered DCF. Method and limits: [VALUATION.md](VALUATION.md).

- `backend/app/finance/dcf.py`: pure functions on validated, typed inputs, with no I/O.
- Editable inputs:
  - 5 or 10 projection years, with growth and EBIT margin per year
  - tax rate
  - D&A and capex as % of revenue
  - ΔNWC as % of Δrevenue
  - WACC and terminal growth
  - mid-year convention toggle
- Outputs:
  - UFCF = EBIT × (1 − tax) + D&A − capex − ΔNWC, and the PV of each year
  - Terminal value by Gordon growth, UFCFₙ₊₁ / (WACC − g)
  - Enterprise value, and terminal value as a % of EV (a sanity check)
  - Bridge to equity value: − debt + cash − preferred − non-controlling interests
  - Implied value per diluted share
- Validation: g < WACC, rates within sane bounds, shares > 0. Breaking one returns a readable HTTP 422.
- Default assumptions are derived from history (with the method documented) and can always be overridden.
- Sensitivity table: implied share value across a WACC × terminal-growth grid.
- API: `POST /api/valuation/dcf` (stateless). UI: assumptions panel, projection table, EV → equity bridge, sensitivity grid.

Tests: a textbook example reproduced to the cent; invariants (higher WACC ⇒ lower value; higher g ⇒ higher
value); mid-year vs. end-of-year discounting; error cases. *Later options:* saving models (edits last until the page is reloaded), and a WACC builder
(CAPM cost of equity, after-tax cost of debt, target weights).

---

## Phase 4: Comparable company analysis (complete, 2026-12-12)

Method and limits: [COMPS.md](COMPS.md).

- **Market prices.** Add a `MarketDataProvider`. The SEC has no prices, so this needs a separate
  source: Finnhub's free plan with a key in `.env`, plus manual price entry labelled "yours".
- **Market cap and EV.** Market cap = price × diluted shares, with as-of dates.
  EV = market cap + debt + preferred + non-controlling interests − cash − investments.
- **Multiples.** Trailing-twelve-month (LTM) metrics come from quarterly data. Multiples: EV/Revenue,
  EV/EBITDA, EV/EBIT, P/E and P/B where meaningful. Negative or meaningless multiples show as "NM" and
  are excluded from statistics.
- **UI.** Peer picker, comps table, and mean, median and quartile multiples. Applying a multiple gives
  implied EV → equity value → value per share. Charts compare multiples across peers.

Tests: multiple math, NM rules, statistics with exclusions, the implied-value bridge.

---

## Phase 5: Valuation dashboard (complete, 2026-12-12)

Method: [VALUATION.md](VALUATION.md#the-valuation-page).

- Scenarios: bull, base and bear as named sets of assumption overrides, saved in the database.
- "Football field" chart: DCF range (one step around the middle of the sensitivity grid), comps range (25th–75th percentile multiples), scenario values.
- Valuation summary page: key assumptions, implied value range, methodology notes; print/PDF friendly.
- Saving DCF assumptions, peers and prices per company, because the summary is made from them.

Tests: scenario math by hand, ranges, saved entries giving the same value as the DCF and Comps pages.

---

## Phase 6: AI research assistant (complete, 2026-12-12)

Method, checks, costs and limits: [RESEARCH.md](RESEARCH.md).

- [x] Figures come from the backend: the model writes a placeholder, and the app fills in the stored value.
      The plan was to let the model call our API; sending numbered figures needs one request instead of many (D34).
- [x] Every claim needs a figure or a word-for-word quote. The backend leaves out claims that fail.
- [x] Text of the 10-K sections Business, Risk Factors and MD&A.
- [x] Explain performance, the business, risks and DCF assumptions, and answer free questions.
- [x] Notable changes found by fixed rules, explained by the assistant.
- [x] API key from an environment variable, a daily limit, and an estimated cost per answer.
- [ ] Try it with the live API. Needs a key.

Tests: every rule of the checks, sections and changes, the limit, and the request to Claude, without network.

---

## Phase 7: Deployment and portfolio polish (built, 2026-12-15; not online yet)

How to put it online: [DEPLOYMENT.md](DEPLOYMENT.md).

- [x] CI: `.github/workflows/checks.yml` runs lint, type checks, all tests (also on PostgreSQL) and the build.
- [x] PostgreSQL next to SQLite, with Alembic migrations that run on startup. Existing databases keep their data.
- [x] Public mode: nothing is saved, and the assistant and Finnhub prices are off.
- [x] Host settings: `render.yaml` for the backend; Vercel and Neon need no file.
- [x] Screenshots in the README.
- [ ] Create the accounts (GitHub, Neon, Render, Vercel) and deploy. Only you can do this.
- Left out: a Dockerfile. The chosen hosts run Python and Next.js directly, and Docker isn't installed here to test one.

Checked: all tests on SQLite and PostgreSQL 16, and a production build in public mode against PostgreSQL
with real SEC data. Not checked: the GitHub workflow and `render.yaml` themselves, which run only on
those services.
