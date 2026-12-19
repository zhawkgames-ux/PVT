# Decision log

Short records of the important technical choices: what we picked, why, what it costs us, and
when we'd revisit it. New decisions go at the bottom. A changed decision gets a new entry that
points to the old one; old entries are never rewritten.

---

### D1. One repository, two apps (`frontend/` + `backend/`)
- **Why:** the frontend (TypeScript) and backend (Python) have different toolchains, but they change
  together, e.g. a new API field and the UI that shows it. One repository keeps them in sync and makes
  a single portfolio link.
- **Cost:** two dependency setups (`npm`, `pip`). The `Makefile` hides most of that.

### D2. All financial math lives in the Python backend
- **Why:** the brief requires deterministic, tested calculations in one dedicated module. Python
  (pandas/NumPy) is the standard for financial analysis, and one implementation means one place to
  test and audit. The frontend only *formats* numbers.
- **Cost:** every recalculation is an HTTP round trip (~10 ms locally), which is fast enough for interactive inputs.

### D3. Next.js forwards `/api/*` to FastAPI (rewrites) instead of calling it cross-origin
- **Why:** the browser only ever talks to one origin, so there's no CORS configuration to get wrong.
  The backend address is a single server-side setting (`API_BASE_URL`).
- **Cost:** in development, an extra hop through the Next.js server.
- **Revisit:** if the backend is ever exposed to other clients, add CORS then.

### D4. SQLite now, Postgres later, via SQLAlchemy
- **Why:** SQLite is one file with no server to install or run. SQLAlchemy 2.0 keeps queries portable,
  so switching to Postgres means changing `DATABASE_URL` and installing a driver.
- **Cost:** SQLite handles concurrent writes poorly, which doesn't matter for one local user.
- **Revisit:** deployment (Phase 7), or once several users write at the same time.

### D5. Small capability interfaces for data providers
- **Why:** no single free source has everything. The SEC has filings but no prices. Separate
  `Protocol`s (directory, fundamentals, market data, documents) let us combine providers without fake
  "not implemented" methods. Each interface arrives in the phase that needs it.
- **Cost:** a few more small types.

### D6. Phase 1 search uses the SEC company ticker directory
- **Why:** it's official, free, needs no API key, and maps about 10,000 tickers to company name, CIK and
  exchange. That makes the search real from day one. It's identity data only, with no financials.
- **Source:** `https://www.sec.gov/files/company_tickers_exchange.json`.
- **Note:** we use the file's row order only as a tie-breaker (see D12).

### D7. Mock data: fictional, kept in code, never stored, always flagged
- **Why:** the brief says to use mock data when live data is unavailable *and* to never present fake
  data as real. Fictional names and tickers (`DEMO1`…) can't be mistaken for real issuers.
  Keeping mock data out of the database means it can never mix with the real cache.
  `source.is_mock` drives a visible MOCK badge.

### D8. Freshness policy: serve real cached data before mock data
- **Order:** (1) fresh SEC cache; (2) stale SEC cache with a visible notice; (3) mock data with a notice
  explaining why.
- **Refresh:** when the cache is older than 24 hours, in a background thread at startup and on demand
  afterwards. After a failure we wait 5 minutes before retrying, so a dead network doesn't make every
  request slow.

### D9. Simple synchronous endpoints (`def`, not `async def`)
- **Why:** easier to read and debug while learning. FastAPI runs `def` endpoints in a thread pool, so
  they don't block each other. Our I/O is light, since almost everything is served from the cache.
- **Revisit:** if Phase 2 needs many parallel SEC requests (`httpx2` has an async client).

### D10. The SEC User-Agent is configuration, never hard-coded
- **Why:** the SEC's fair-access policy requires every automated client to identify itself with a name
  and contact email. We verified that a generic User-Agent gets **HTTP 403**. The value is personal, so
  it lives in `backend/.env` (git-ignored). Without it, the app still runs on cached or mock data and
  says why.

### D11. Tooling: Python `venv` + `pip` with pinned requirements; Node.js through `nvm`
- **Python:** the built-in `venv` and `pip`. Nothing extra to install (Python 3.12 was already on the
  machine), and it's the most common setup, so tutorials and error messages apply directly. Pinned
  versions make installs reproducible.
- **Node.js:** installed with `nvm` (no admin password, easy version switching). The version is pinned
  in `.nvmrc`, so `nvm use` selects it. Next.js 16 needs Node 20.9 or newer; we use the current LTS, Node 26.
- **Revisit:** if Python dependency management gets painful, consider `uv` (faster installs and a lockfile).

### D12. Deterministic search ranking
- **Order:** exact ticker → ticker or name starts with the query → a later word starts with it → the
  name contains it. Ties go to the SEC file's row order, then shorter ticker, then alphabetical.
- **The SEC's row order** (checked on the real file, 2026-12-11): companies roughly from largest to
  smallest, one row each, then their extra listings such as `GOOG`, `BRK-A` and preferred shares. So a
  tie goes to the larger company, and to its main listing.
- **Why:** predictable. Typing a ticker always lands on that ticker, and `app` offers Apple near the top
  because ticker and name matches compete on size.
- **Matching follows how people type, not how the SEC writes.** Case, punctuation, apostrophes, "and"
  and "the" are ignored, so `brk.b` finds `BRK-B`, `mcdonald's` finds MCDONALDS CORP and
  `johnson and johnson` finds JOHNSON & JOHNSON. "Contains" also ignores spaces: `jp morgan` finds JPMORGAN.
- **Trade-off:** `ross` puts the exact ticker ROSS (BPGC Acquisition Corp.) above Ross Stores (`ROST`).
  Both are shown, and terminals usually work this way.
- **Limit:** the file has current legal names only. `google` finds nothing, so the empty result says
  that Google is listed as Alphabet.

### D13. Floating-point math for valuation models (decided ahead of Phase 3)
- **Why:** valuation models are estimates, not ledgers. Float64 (what Excel uses) is the standard, and
  results are rounded only for display. Tests compare with a tolerance (`pytest.approx`).
- **Revisit:** if we ever do exact accounting arithmetic, use `Decimal` there.

### D14. HTTP client: `httpx2` (the maintained successor of `httpx`)
- **Why:** Starlette 1.x, which FastAPI is built on, moved its `TestClient` to `httpx2` and deprecated
  `httpx`. `httpx2` comes from the same author and is maintained under the Pydantic organization, with
  the same API. Using it for both the SEC client and the tests keeps a single HTTP library.
- **Cost:** most tutorials still say `httpx`. The code is identical apart from the import.

### D15. Store the SEC's files as received, and calculate on every read
- **Why:** an improved mapping rule applies at once, without new downloads, and every figure can be
  traced to what the SEC sent. Reading and mapping a large company takes less than 0.1 s.
- **Cost:** about 0.5 MB per company, limited to 300 companies.
- **Revisit:** when a screen needs many companies at once (Phase 4), store the results too.

### D16. A rule per metric instead of a list of tags
- **Why:** taking the first tag that exists gives wrong numbers, because companies use the same tag
  for totals and for parts. The rules compare the candidates within a report
  ([DATA_MAPPING.md](DATA_MAPPING.md)).
- **Cost:** more code and more tests, above all for debt.

### D17. Blank or flagged, never estimated
- **Why:** a wrong number that looks right is worse than a gap. Operating income is the clearest case:
  the usual stand-in was off by more than 24% at one company in four.
- **Cost:** about a quarter of operating income figures, and the EBITDA based on them, are blank.

### D18. Only annual and quarterly reports count
- **Why:** the SEC's file also has numbers from merger and proxy documents. Some describe another
  company or are in the wrong scale.
- **Cost:** foreign companies report their quarters on other forms, so they have annual figures only.

### D19. Earlier SEC numbers are linked by hand
- **Why:** a company that reorganizes under a new holding company gets a new SEC number, and its history
  would seem to start from zero. ExxonMobil did this in 2026. The SEC's data doesn't link the two, so
  `PREDECESSOR_FILERS` lists cases confirmed by a filing (Form 8-K12B).
- **Cost:** other companies need an entry when they're noticed. A note warns when reports stop.

### D20. Alembic postponed (changes the Phase 2 plan; replaced by D38)
- **Why:** Phase 2 only added a table, which SQLAlchemy creates by itself, and everything stored can be
  downloaded again. Migrations matter once users save their own work.
- **Revisited in Phase 5:** still postponed. Saving added one new table whose content is JSON, and
  adding a table needs no migration. It becomes necessary when a table's columns change.

### D21. pandas for ratios, plain Python for the mapping
- **Why:** ratios are calculations on columns, and pandas carries missing values through them. The
  mapping is a series of decisions about single figures that must keep their source, which plain
  typed objects express more clearly.

### D22. Recharts, with separate charts for revenue and margins
- **Why Recharts:** the planned library. It's made for React and can be used with the keyboard.
- **Why separate charts:** one chart with two scales suggests relationships that only come from how the
  scales line up.
- **Gaps:** a missing figure and a bar of height zero look the same, so each chart says in words what is
  missing or doubtful. More than 30 periods with two series become lines, because bars get too thin.
- **Colors:** blue and magenta, checked for color-blind readers. Green, red and amber keep their meaning.
- **Cost:** `react-is` is pinned to the React version, because Recharts would otherwise get an old one
  that doesn't recognize React 19 elements. Update the two together.

### D23. Sector means the SEC's industry group, not a GICS sector
- **Choice:** the industry is the SIC code the SEC assigned. The sector is the SEC's industry group that
  reviews the company's filings, such as Technology or Finance.
- **Why:** GICS, which most financial websites use, is licensed. Translating SIC codes into similar
  sectors ourselves would put our own guesses next to official data.
- **Cost:** some results surprise. Visa is in Trade & Services, and Netflix's industry is video tape
  rental. The page says that the groups differ from GICS.
- **Coverage:** of 400 companies checked, 364 had a sector and 367 an industry. Those without are funds
  and foreign companies that don't file full reports.
- **For comparable companies (Phase 4):** the SIC code can suggest candidates, but a person should pick.

### D24. Returns use average balances and four quarters of income
- **Choice:** returns divide a year's income by the average of two balance sheets. Quarterly columns add
  up the last four quarters.
- **Why:** both are common practice among analysts. A single quarter's return would look four times too
  low next to a yearly one.
- **Alternative:** the year-end balance, as some websites use. It needs one year less of history but
  mixes a year's income with a single day. Figures elsewhere can therefore differ from ours.
- **Blank instead of adjusted:** when the tax rate makes no sense, return on invested capital stays
  blank. Assuming a normal rate would mix an estimate into reported history. The DCF model in Phase 3
  will have assumptions of its own, clearly marked as such.

### D25. The DCF runs in the backend after every change
- **Choice:** the browser sends all assumptions and gets a full result. It calculates nothing itself.
- **Why:** there's only one implementation of the formulas, and it's the tested one. A second copy in
  TypeScript would react a little faster but could drift apart from the first.
- **Cost:** a pause of about a quarter of a second, and no results while the backend is down.

### D26. The same 9% discount rate for every company, clearly marked
- **Why:** a WACC needs market data: the share price, its volatility (beta) and interest rates. The SEC
  has none of these. A number per industry would look precise without being so.
- **Alternative:** leave it blank. Then nobody would see a result before knowing what a WACC is.
- **Revisit:** Phase 4 brings share prices, which make a WACC builder possible.

### D27. D&A and capital expenditures converge after the projection
- **Why:** the terminal value is most of the result, and today's gap between the two can't last forever.
  Details and the numbers behind it are in [VALUATION.md](VALUATION.md).
- **Alternative:** the textbook shortcut, last year's cash flow plus growth. It undervalues companies
  that are expanding and overstates the tax benefit of old acquisitions.

### D28. Finnhub for share prices, and entering them by hand
- **Choice:** Finnhub's free plan. Its website states 60 requests per minute and US coverage (checked
  2026-12-12). The key is optional, because every price can also be typed in.
- **Why:** a comparison needs a price for each company at once. 60 per minute covers the largest group
  (13 companies) several times. Finnhub also suggests similar companies.
- **Alternatives:** Tiingo allows 50 requests per hour, which a few comparisons use up. Alpha Vantage
  allows about 25 per day, according to third-party comparisons. Unofficial Yahoo Finance libraries need no
  key but aren't an agreed service and can stop working any day.
- **Cost:** personal use only, so a public version can't show these prices (see ROADMAP, Phase 7).
- **Safety:** the key is sent in a header. The address of each download is stored in the database, and a key
  in it would be stored too.

### D29. A person chooses the peers
- **Why:** which companies are comparable is the main judgment in this method, and no list makes it well.
  Suggestions fill the page once, and after that the choice stays in the page's address.

### D30. Multiples without meaning are left out, never shown as numbers
- **Why:** a loss gives a negative P / E, which would count as the cheapest company of the group. Details are
  in [COMPS.md](COMPS.md).

### D31. Only the user's changes are saved, not the whole model
- **Why:** after a new quarterly report, a full copy would silently keep the old revenue and debt. This way
  the saved assumptions apply to the new figures, and the Valuation page says when that happened.
- **Saving is a button,** not automatic. Trying something out shouldn't change the summary.

### D32. Scenarios change the base by percentage points
- **Choice:** bear and bull move growth, margin, WACC and terminal growth by a number of points.
- **Why:** when the base changes, they move with it. Three separate sets of assumptions drift apart.
- **The first values are general,** the same rule for every company, and the page says so.

### D33. No average of all methods and no price target
- **Why:** an average needs weights that nobody can justify, and one number hides how much the methods
  disagree. The page counts how many ranges the share price is below, within or above.

### D34. The assistant gets all sources in one request and answers with claims that are checked
- **Choice:** numbered figures and report sections go into one request. The answer is a list of claims,
  which ordinary code checks before anyone sees them ([RESEARCH.md](RESEARCH.md)).
- **Why:** asking a model to be careful isn't a guarantee. With placeholders it can't get a figure wrong,
  and a quote is either in the report or not. One request also has a predictable cost.
- **Alternatives:** letting the model call our API needs several requests per question and still lets it
  write a wrong number afterwards. A search index (embeddings) helps with many documents. Here it is one
  report, and it fits.
- **Cost:** correct claims are lost when the wording of a quote differs slightly.

### D35. Claude through the official SDK, with a key only from this app's settings
- **Why a key and nothing else:** the SDK would also use other credentials it finds on the computer. A
  program that spends money per question must not choose an account by itself.
- **Model:** `claude-opus-5-5`, changeable with `RESEARCH_MODEL`. If a safety filter declines a question, the
  API may pass it to another Claude model ("fallbacks"). The answer shows which model wrote it.

### D36. Notable changes come from fixed rules, not from the model
- **Why:** the same figures always give the same list, for free and without a key, and the limits can be
  discussed. The assistant only looks for the company's explanation.

### D37. Vercel, Render and Neon for a free public version
- **Why:** each is free for a project like this one and runs the code as it is. Vercel was made for
  Next.js. Render runs Python without a Docker image. Neon keeps the data while Render sleeps.
- **Cost:** the backend sleeps after 15 minutes, so the first visit after that waits about a minute.
  Paid plans start at about $7 a month. Details in [DEPLOYMENT.md](DEPLOYMENT.md).

### D38. Migrations with Alembic (replaces D20)
- **Why now:** PostgreSQL online and SQLite on your computer need the same tables, and a database
  with saved models must never be recreated. A database from before migrations is recognized and kept.

### D39. A public mode instead of accounts
- **Choice:** `PUBLIC_MODE=true` switches off saving, the assistant and Finnhub prices.
- **Why:** with saving, visitors would overwrite each other's models; with the assistant, they would
  spend the owner's money; and Finnhub's free plan doesn't allow showing its prices. Accounts would fix the
  first, but cost a lot of work and personal data for a portfolio project.
