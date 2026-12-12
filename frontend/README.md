# Frontend

The Valuation Terminal web app: Next.js 16 (App Router), React 19, TypeScript and Tailwind CSS 4.
Setup and the overall design are in the [root README](../README.md) and
[docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md).

## Commands

Run these from this folder, or use the `make` targets at the repository root.

| Command | What it does |
|---|---|
| `npm run dev` | Development server at http://localhost:3000 (needs the backend for data) |
| `npm run build` | Production build; also catches prerendering mistakes |
| `npm run lint` | ESLint, including React's hook and purity rules |
| `npm run typecheck` | Generates route types, then runs the TypeScript compiler |
| `npm test` | Vitest unit tests (`src/**/*.test.ts`) |

`API_BASE_URL` in `.env.local` (copy `.env.example`) is the FastAPI address. Next.js forwards every
`/api/*` request there, so the browser never needs it.

## Conventions

- **Server Components by default.** A file gets `"use client"` only when it needs state, effects,
  or browser APIs.
- **All API calls go through `src/lib/api/client.ts`.** Its errors carry messages that are safe to
  show to users, and `src/lib/api/types.ts` mirrors the backend's response models.
- **All number and date formatting goes through `src/lib/format.ts`.** Missing values render as
  `—`, never as `0`.
- **Show where data comes from.** Anything that displays API data shows its `source`, using
  `SourceBadge` or a notice. Mock and stale data use the amber "caution" color, which is reserved
  for that purpose.
- **No financial calculations here.** The backend computes; the frontend displays.
- **Design tokens** (colors, fonts) live in `src/app/globals.css` under `@theme`.

## Next.js 16 notes

This version differs from older Next.js tutorials. The docs that ship with the installed version are
in `node_modules/next/dist/docs/` (see `AGENTS.md`). Points that matter in this codebase:

- `cacheComponents` is on: data fetching is dynamic unless cached. A page is served as a static
  shell, and its dynamic parts stream in inside `<Suspense>` boundaries.
- Route `params` are a Promise. Read them inside a Suspense boundary, as
  `src/app/companies/[ticker]/page.tsx` does.
- Client Components must not read the clock while rendering. Use the `useNow` hook.
- `usePathname` needs a Suspense boundary on routes with dynamic segments (see `Sidebar`).
