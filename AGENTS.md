# Meso Market Tracker

A web app that tracks and forecasts MapleStory meso prices, and lets users set Price Alerts and log their Trades.

## Authority

The user's latest instruction comes first, then the GitHub issue being worked on, then this file. When two conflict, quote both sides and ask. Continue with work that doesn't depend on the answer.

Read `GLOSSARY.md` before planning or coding, and use its terms in code, UI and issues.

## Read when relevant

- `docs/agents/architecture.md`: how the frontend, backend, database, schedules and watchdog connect. Read when a change crosses one of those boundaries.
- `docs/agents/runbook.md`: run locally, test commands, deploy order, AWS checks. Read before running, testing or deploying anything.

## Process

1. **Decide.** A grill session (`/grill-with-docs`) settles the decisions.
2. **Issue.** The issue is rewritten to be self-contained and labelled `ready-for-agent`.
3. **Build.** Add only what the issue needs, with tests (below).
4. **Local review.** Run it locally and hand it to the user to look at. This is the default; the user says when to skip it.
5. **Deploy** only when the user says so, in the runbook's order.
6. **Verify** on production.
7. **Close** the issue with a comment giving the results, after asking.

## Testing

- Every behaviour change ships with tests. They don't have to be written one at a time.
- A bug fix starts with a failing test that reproduces it.
- Fake only the network and the database. Check UI and charts in a browser.

## Rules

- **Stay in scope.** Make only the change asked for: no new params, extracted helpers or renames along the way. Apply it to the matching tests too. Propose a restructure separately.
- **Comments** state one non-obvious fact, briefly. No backstory, no "how we got here", no "see X" for something that could be stated inline. Give a magic number a name instead of a comment. Before writing a "why", check it against how the code is actually used.
- **Show code changes as targeted edits**: the changed lines plus a little context. A new file starts empty and gets its content in an edit.
- **Secrets.** Never print `.env` or `.tfvars` values, AWS keys, or AWS account IDs. Filter secret-risk commands from the start (see the runbook). `frontend/.env.test-account` is read only inside scripts.
- **Confirm each outward or hard-to-reverse action** before doing it: deploys, `terraform apply`, migrations on production, pushes, production data writes, closing or editing issues. Approval for one doesn't carry over to the next.
- **Alerts keep firing.** An alert repeats, at a spaced interval, for as long as the problem lasts. Never cap the number of reminders.

## Git

A committed Stop hook (`.claude/settings.json`) runs `git add -A` and commits at the end of every turn. Leave committing to it, and keep scratch files and downloads outside the repo. Push only when asked.

## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues for hyeonseob-yang/Meso-Market-Tracker, via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
