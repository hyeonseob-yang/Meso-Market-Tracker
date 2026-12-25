# Architecture

How the parts of the Tracker fit together. Read when a change crosses a boundary (frontend ↔ backend, backend ↔ database, schedules, alerts). Domain terms are in `GLOSSARY.md`.

## Parts

| Part | Where it runs | Code |
|---|---|---|
| Frontend | Next.js 16 on Vercel | `frontend/` |
| Backend | Flask + Strawberry GraphQL, a container image on AWS Lambda (us-east-1) via the Lambda Web Adapter, behind API Gateway | `backend/` |
| Database | Supabase Postgres | migrations in `backend/sql/` |
| Infra | Terraform: Lambda, API Gateway, EventBridge schedules, watchdog | `backend/infra/` |
| Watchdog | A separate Lambda, stdlib-only Python deployed as a zip | `backend/infra/watchdog/` |
| Collector | A separate program, not in this repo, that posts one Price Reading an hour | - |

## How they talk

- The frontend calls the backend's GraphQL endpoint at `/price` from server code (`BACKEND_URL`). Logins are Supabase Auth, and the backend checks the user's JWT.
- The Collector calls the `recordPrice` mutation with the `x-record-price-secret` header. When saving fails, the backend answers 503 on purpose.
- Every data read and write goes through the backend's own Postgres role. RLS is enabled on every table with no policies, so the public Supabase anon key can't read tables directly. That state lives in Supabase, not in this repo. A table read directly from the Supabase client would need its own policy.

## Schedules (UTC)

EventBridge invokes the backend Lambda at `/internal/trigger` (the adapter's pass-through path), with an `action` in the body:

| Action | When | Does |
|---|---|---|
| `precompute` | :10 every hour | fits the Forecast and saves it to `forecast_cache` |
| `snapshot_daily` | 00:30 | saves the day's Archived Snapshot |
| `scrape_news` | 17:00 | collects News Posts and Game Events |
| `warm` | every 5 min | keep-warm ping, does nothing |

A 500 from a scheduled run counts as a Lambda failure (`AWS_LWA_ERROR_STATUS_CODES=500`), so Lambda retries it up to twice.

The watchdog sends Health Alerts to a Discord webhook, and Price Alerts to each user's own webhook:

| Checks | When | Covers |
|---|---|---|
| `prices` | :10 every hour | stale Price Readings, Price Alerts |
| `health` | :30 every hour | stale Forecast, Fallback Forecast from a model failure |
| `snapshot` | 01:00 | missing Archived Snapshot, news scrape |

It keeps no state between runs. Reminder timing comes from the age of what it checks.

## Gotchas

- The app scrolls inside `<main>` (`frontend/src/app/components/wrapper.tsx`), not the window.
- In Next 16, a `"use server"` file may only export async functions, and `searchParams` is a Promise.
- Flask's `jsonify` turns `Decimal` (Postgres `NUMERIC`) into a string. Plain-dict internal routes need an explicit `float(...)`. GraphQL-typed fields convert it already.
- The watchdog's query fails as a whole if it asks for a field the backend doesn't have yet, so deploy the backend first (see `runbook.md`).
