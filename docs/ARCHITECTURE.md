# Architecture

## Components

| Component | Responsibility |
|---|---|
| FastAPI API | Owner API, customer portal, storefront, webhooks, metrics |
| Worker | APScheduler loops: queue, notifications, recovery, daily/weekly/monthly |
| Celery app | Optional Redis/Celery replacement for the worker loops |
| PostgreSQL | Source of truth: agents, tasks, money, customers, audit |
| Redis | Queue backend for the optional Celery mode |
| Qdrant | Reserved for vector search (not used by memory yet) |
| Next.js | Owner dashboard, storefront and customer portal |
| Nginx | TLS termination, routing, security headers, metrics restriction |
| Prometheus + Grafana | Uptime and request metrics |
| Backup container | Daily database dump and data archive |

## Autonomy loop

```
RESEARCH -> ANALYZE -> SELECT -> BUILD -> TEST -> MARKET -> SELL -> MEASURE -> IMPROVE
```

- **Research**: search API results, safe page fetch, sources saved to `knowledge` and `opportunities`.
- **Analyze/Select**: deterministic score from demand, competition, legal risk, complexity and margin. Rejections keep a reason.
- **Build/Test**: the developer agent writes a static site and a test into the sandbox, then runs the test before marking the product ready.
- **Market/Sell**: campaign plan from product facts; orders and quotes in the portal; payment links through the provider.
- **Measure/Improve**: project revenue compared with targets; repeated failures become improvement proposals; each agent runs a weekly self-development review.

The lifecycle runs on a schedule. Work is idempotent per day, week and month
(Setting keys), so a restart does not duplicate loops.

## Task queue

`tasks` table with:

- priority (1 is highest),
- status (`queued`, `running`, `blocked`, `done`, `failed`),
- attempts and max attempts,
- deduplication key (prevents endless duplicates),
- parent task (hand-off chain),
- JSON payload and result.

`tasks.fail()` retries while attempts remain, then marks the task failed and
updates the agent score. Repeated agent failures open the circuit breaker and
pause the agent until the cooldown ends. `recover_stale()` requeues tasks left
running by a crash.

## Agent permissions

Each agent has an explicit permission list in `agents.permissions` and checks it
before work (`BaseAgent.require`). Examples:

- Finance: `read_finance`, `propose_policy` — no `create_project`.
- Developer: `run_sandbox` — no finance access.
- Risk: `audit`, `pause_agent` — can remove an unexpected `admin` permission.

No agent can change security settings. The self-improvement module has an
allow-list of operational settings and a hard block list for security, finance
and owner-privilege settings.

## Money model

All amounts are integer cents.

```
net_profit = gross_revenue
           - refunds
           - payment_fees
           - operating_expenses
           - ai_costs
           - infrastructure
           - taxes
```

`available_cash` also subtracts owner withdrawals. The reserve floor
(`MIN_RESERVE_CENTS`) is never crossed by agent spending. Automatic spending is
off by default (`AUTO_SPEND_ENABLED=false`).

Profit policy percentages must total 100. Only an owner-approved policy produces
allocation records. The owner receives the rounding remainder.

## Audit trail

Every important action appends a row with `prev_hash` and `hash`, where

```
hash = sha256(prev_hash + canonical_json(entry))
```

`verify_chain()` recomputes the whole chain. The API exposes no update or delete
route for audit rows. A changed row breaks verification, which the risk agent
reports as a critical incident.

## Extended capabilities

- `services/owner_qa.py`: answers owner questions on Telegram and the API. With an AI key the CEO gets a live company snapshot; without a key a deterministic router replies from the database.
- `services/self_development.py`: per-agent review of completed and failed tasks, lessons in memory, knowledge entries, improvement proposals and `self_development_runs` records. Safe settings only; money and security stay blocked.
- `services/browser.py`: one Chromium profile per agent under `DATA_DIR/browser/<agent>` (Playwright engine) with a safe HTTP fallback. Public URLs only, audited actions, screenshots, owner-approved website signup.
- `services/secrets_vault.py`: Fernet encryption for generated account passwords, key derived from `SECRET_KEY`.
- Shared task kinds intercepted by `BaseAgent.execute`: `self_develop`, `browse_site`, `register_account`.

## Memory

- `agent_memory`: per-agent key/value with scopes `short_term`, `long_term`, `project`, `customer`.
- `knowledge`: shared documents with source URLs and author.
- `agent_messages`: internal hand-offs, notes and owner resolutions.
- Short-term memory is trimmed by age and count; long-term memory is kept.

## Data model (main tables)

`agents`, `tasks`, `agent_messages`, `agent_memory`, `knowledge`, `opportunities`,
`projects`, `products`, `customers`, `orders`, `payments`, `expenses`, `ai_usage`,
`owner_requests`, `service_requirements`, `profit_policies`, `allocations`,
`withdrawals`, `audit_log`, `settings`, `improvements`, `email_accounts`,
`email_messages`, `support_tickets`, `lifecycle_runs`, `notifications`,
`incidents`, `webhook_events`, `browser_profiles`, `browser_activity`,
`web_accounts`, `self_development_runs`.

## Isolation

- The developer agent runs generated code in `SANDBOX_ROOT/<slug>` via a child
  process with CPU, address-space and file-size limits, a 20–30 s timeout, a
  scrubbed environment and no proxy access.
- Container networks keep PostgreSQL, Redis and Qdrant off the public internet.
- Only Nginx exposes ports 80 and 443.
- Agent browsers accept public `http(s)` URLs only and block private and
  loopback addresses. Each agent has its own browser profile directory.
  Account passwords are encrypted at rest and never returned by the API.

## Failure handling

- Retries with limits, then a failed state with the error recorded.
- Circuit breaker per agent.
- Recovery job requeues stale running tasks and closes expired circuits.
- Notification queue keeps messages when the network is down and retries.
- Startup sequence is guarded by a setting, so restarts do not repeat it.
