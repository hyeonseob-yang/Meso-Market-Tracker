# Runbook

How to run, test and deploy each part. Read before running anything locally, running tests, deploying, or checking AWS.

## Run locally

- **Backend:** `cd backend && .venv/bin/flask run --port 5001`. It reads `backend/.env`, which points at the **production** database: anything you save or delete locally is real. Don't run a `precompute` locally, because it overwrites the live Forecast.
- **Frontend:** `cd frontend && BACKEND_URL=http://localhost:5001 npx next dev --port 3000`. Without the override, `frontend/.env` points at the production backend.
- **Logged-in checks:** `frontend/.env.test-account` has `TEST_EMAIL` and `TEST_PASSWORD`. Read it only inside a script (for example Playwright), and never print the values.

## Test

| Suite | Command |
|---|---|
| Backend | `cd backend && .venv/bin/python -m pytest -q` |
| Watchdog | `cd backend && .venv/bin/python -m pytest -q infra/watchdog` |
| Backend format | `cd backend && .venv/bin/black --check .` |
| Frontend | `cd frontend && npm test` |
| Frontend lint and format | `cd frontend && npm run lint && npx prettier --check src` |

CI fails on unformatted backend code. Run `.venv/bin/black .` from `backend` to fix it.

## Deploy

Deploy only when the user says so. Order matters when a change spans parts:

1. **Migration.** Add `backend/sql/NNN_name.sql`, then apply the same SQL to Supabase (the Supabase MCP `apply_migration`, or the dashboard's SQL editor). Keep migrations additive, so the code already running keeps working.
2. **Backend.** `backend/lambda_push.sh` builds the image, pushes it to ECR and updates the Lambda. It fails if the image digest didn't change.
3. **Infra and watchdog.** `cd backend/infra && terraform plan`, check it changes only what you expect, then `terraform apply`. The watchdog ships here, after the backend.
4. **Frontend.** Push `master` to GitHub, and Vercel deploys it.

Then check production. Look up the backend URL at runtime into a variable, and never print it:

```
URL=$(AWS_PROFILE=meso-deploy aws apigatewayv2 get-apis --region us-east-1 --query 'Items[0].ApiEndpoint' --output text)
curl -s "$URL/price" -H 'content-type: application/json' -d '{"query":"{ forecast { model updatedAt } }"}'
```

## AWS checks

- Use `AWS_PROFILE=meso-deploy` with region `us-east-1`. Terraform and `lambda_push.sh` already use that profile. The `default` profile is an expiring root login.
- **Logs:** CloudWatch Logs `/aws/lambda/meso-market-backend`. A `REPORT` line with `@initDuration` is a cold start.
- **Metrics:** use `aws cloudwatch get-metric-data`, because `get-metric-statistics` is denied for this profile.
- **Secrets:** anything that returns a Lambda's `Environment.Variables` (for example `aws lambda get-function`) needs a `--query` selecting only the fields you need. Never `cat` a `.env` or `.tfvars` file without hiding the values (`sed 's/=.*/=<hidden>/'`). Redact AWS account IDs in output you show.
