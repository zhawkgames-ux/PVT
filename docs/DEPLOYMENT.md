# Putting the app online

The plan for a public version that costs nothing. **Not done yet:** it needs accounts that only you
can create. Everything in the repository is ready for it and was tried on this computer with
PostgreSQL 16, public mode and a production build (2026-12-15).

```text
Visitor ──► Vercel (Next.js, frontend/) ──/api/*──► Render (FastAPI, backend/) ──► Neon (PostgreSQL)
                                                                         └──────► SEC EDGAR
```

## The hosts, and what their free plans allow

Checked on 2026-12-15. Free plans change, so look at each pricing page before you start.

| Part | Host | Free plan | What it means here |
| --- | --- | --- | --- |
| Website | [Vercel](https://vercel.com/docs/plans/hobby) Hobby | Personal, non-commercial use. A forwarded request may take up to 120 seconds ([limits](https://vercel.com/docs/limits)). | Fits a portfolio project. |
| Backend | [Render](https://render.com/docs/faq) free web service | 750 hours a month, 512 MB memory. It sleeps after 15 minutes without visitors and takes about a minute to wake. Local files are lost on restart. | The first visit after a quiet period is slow. That's why the data lives in Neon. |
| Database | [Neon](https://neon.com/faqs/free-plan-limits-and-quotas) Free | 1 GB of storage, 100 compute hours a month. It pauses after 5 minutes. | `FINANCIALS_CACHE_MAX_COMPANIES=150` keeps the downloads to a few hundred MB. |

Render's own free database is deleted after 30 days, so it isn't used.

## What the public version leaves out

`PUBLIC_MODE=true` (set in `render.yaml`) makes the app safe to open for anyone:

- **Nothing is saved.** Otherwise every visitor would share one set of saved models and could overwrite yours.
- **No AI assistant**, even with a key. Every question would be paid from your account.
- **No Finnhub prices.** Its free plan is for personal use only. Prices can still be typed in.

Run the app on your computer for the full version.

## Steps

1. **GitHub.** Create an account and an empty repository, and push this project. Before that, you can
   switch the commits to GitHub's private "noreply" address, so that your email isn't public.
   `.github/workflows/checks.yml` then runs all checks on every push.
2. **Neon.** Create a project and copy its connection string (`postgresql://…`). The app adds its driver
   itself.
3. **Render.** New → Blueprint, and choose the repository. Render reads `render.yaml` and asks for
   two values: `SEC_USER_AGENT` (your name and email, which only the SEC receives) and `DATABASE_URL`
   (from Neon). The tables are created on the first start. Then open `https://<service>.onrender.com/api/health`.
4. **Vercel.** Import the repository, set the *Root Directory* to `frontend`, and add the environment
   variable `API_BASE_URL=https://<service>.onrender.com`. Then deploy.

Each push to `main` then updates both. Render waits until the GitHub checks pass.

## Database changes

The app runs the migration steps in `backend/app/db/migrations/versions` on every start. To change
a table, edit `app/db/models.py`, then run:

```bash
cd backend && .venv/bin/alembic revision --autogenerate -m "what changes"
```

Check the new file, and run the tests. `tests/test_migrations.py` fails if the steps and the models disagree.
To run all tests against PostgreSQL, set `TEST_DATABASE_URL` to an empty database. CI does this.
