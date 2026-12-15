# Phase coverage and evidence

The repository started empty (only `README.md` and `LICENSE`). There was no
Phase 1 code to preserve. This implementation covers Phase 1, Phase 2 and the
final self-evolution phase in one integrated codebase.

Backend test command and result:

```bash
cd backend
.venv/bin/python -m pytest -q
# 61 passed
```

Frontend check:

```bash
cd frontend
npm run build
# compiled successfully, 11 static routes
```

## Phase 1 — Infrastructure and security

| Requirement | Implementation | Test / check |
|---|---|---|
| FastAPI backend | `backend/app/main.py` | API tests, `/healthz` |
| PostgreSQL + SQLAlchemy | `db.py`, `models.py` | session and model tests |
| Docker + Compose | `backend/Dockerfile`, `docker-compose.yml` | compose file review |
| Nginx TLS proxy | `infra/nginx/nginx.conf` | config review |
| Structured logging | `logging_setup.py` with secret scrubbing | import and use in services |
| Owner and customer auth | `security.py`, `api/auth.py`, `deps.py` | login, role protection |
| Immutable audit log | `services/audit.py` | hash-chain tamper test |
| Secrets from environment | `config.py`, `.env.example` | no keys in code |

## Phase 2 — Provider manager and orchestration

| Requirement | Implementation | Test |
|---|---|---|
| Multi-provider AI manager | `services/ai_providers.py` | provider selection logic, cost table |
| Fallback + circuit per model | same | code path with per-task cap |
| Token and cost recording | `ai_usage` table | used by finance aggregates |
| Ten agents | `agents/implementations.py` | `test_all_ten_agents_are_registered` |
| Task queue, priority, retries | `services/tasks.py` | `test_priority_order_and_retry_policy` |
| Circuit breaker | `services/tasks.py` | `test_circuit_breaker_pauses_agent` |
| Agent-to-agent messages | `agent_messages` | `test_delegation_records_message` |
| Persistent memory | `services/memory.py` | `test_memory_persists_across_sessions` |
| Permission separation | `agents/base.py` | `test_agents_cannot_use_permissions...` |

## Phase 3 — Business intelligence

| Requirement | Implementation | Test |
|---|---|---|
| Internet research with sources | `services/research.py` | `test_research_stores_sources...` |
| SSRF and robots protection | `research.fetch_page` | `test_fetch_page_blocks_private_addresses` |
| Opportunity records with evidence | research agent | `test_market_research_discovers...` |
| Deterministic scoring and selection | strategy agent | `test_strategy_selects_best...` |
| Missing service creates owner request | acquisition + owner requests | `test_missing_search_provider...` |
| Resume blocked task | `owner_requests.resolve` | same test |

## Phase 4 — Autonomous lifecycle

| Requirement | Implementation | Test |
|---|---|---|
| Startup sequence | `lifecycle.startup` | `test_startup_registers_agents...` |
| Runs once per period | Setting keys | `test_ensure_started_runs_once`, `test_daily_loop_is_idempotent` |
| Daily, weekly, monthly loops | `worker.py`, `celery_app.py` | daily loop test |
| Recovery of stale work | `Orchestrator.recover_stale` | code path in recovery job |
| Pause and shutdown | commands + DB setting | `/pause` via API test |

## Phase 5 — Finance and profit

| Requirement | Implementation | Test |
|---|---|---|
| Confirmed-only revenue | `services/finance.py` | `test_pending_payment_is_not_revenue` |
| Fees, refunds, taxes, net profit | same | `test_confirmed_payment...`, `test_refund_reduces_profit` |
| Reserve floor and spend limits | `check_spend` | `test_spend_blocks_above_limit_and_reserve` |
| Owner-approved spend | `finance.spend` | `test_owner_approved_spend...` |
| Budget snapshot and AI budget | `budget_snapshot` | API budget test |
| Profit policy approval | `propose_policy`, `approve_policy` | `test_policy_requires_owner_approval...` |
| Allocation math | `split_profit`, `record_allocation` | `test_profit_split_and_validation` |
| Withdrawals | `request_withdrawal`, `confirm_withdrawal` | `test_withdrawal_cannot_exceed_distributable` |
| Project budgets | `services/portfolio.py` | `test_project_budget_approval...` |

## Phase 6 — Telegram

| Requirement | Implementation | Test |
|---|---|---|
| All required commands | `services/commands.py` | `/status`, `/budget` via API and bot |
| Owner id check | `api/telegram.py`, `bots/telegram_bot.py` | `test_telegram_webhook_checks_owner` |
| Webhook secret | `expected_secret` | bad secret returns 401 |
| Natural language | `services/owner_qa.py` (`/ask` and free text) | answers from live data with or without AI |
| Notifications | `services/notifications.py` | queued and delivered by worker |

## Phase 7 — Customers and payments

| Requirement | Implementation | Test |
|---|---|---|
| Registration and login | `api/auth.py` | `test_customer_portal_order_flow` |
| Storefront | `api/customers.py` | product listing test |
| Orders and invoices | same | order flow test |
| Customer data separation | per-customer queries | second customer sees no orders |
| Support tickets | `support_tickets` + support agent | portal test, escalation test |
| Stripe checkout and webhook | `services/payments.py` | signature verification, confirm flow |
| PayPal support | same | configured-only endpoint |
| Reconciliation | `mark_settled` | finance API |

## Phase 8 — Dashboard and monitoring

| Requirement | Implementation | Check |
|---|---|---|
| Owner dashboard | Next.js pages | production build passed |
| Company metrics | `/api/dashboard/summary` | shape test |
| Arabic and mobile layout | RTL layout, responsive CSS | build |
| Storefront and portal | `/store`, `/portal` | build |
| Prometheus metrics | `/metrics` | endpoint test |
| Grafana dashboard | `infra/grafana` | JSON provisioning |
| Daily/weekly/monthly reports | lifecycle + commands | report generation test |

## Final phase — self-evolution and portfolio

| Requirement | Implementation | Test |
|---|---|---|
| Repeated-failure detection | `services/improvements.py` | `test_improvement_detection...` |
| Safe apply with rollback | allow-list and rollback | `test_protected_settings_cannot_be_changed...` |
| Multi-business portfolio | projects with own budgets | `test_project_launch_requires_a_ready_product` |
| Stop criteria | `portfolio.evaluate`, `stop` | `test_project_stop_records_reason` |
| Long-term memory | memory and knowledge tables | persistence test |
| Autonomous governance | owner-only finance and security | finance tests |
| Emergency pause | `/pause`, `/shutdown`, API | pause test |
| Per-agent self-development | `services/self_development.py` | `test_self_development_reviews_failures...` |
| Private browser per agent | `services/browser.py` | `test_browser_profiles_are_private...` |
| Owner-approved website signup | `services/browser.py`, `secrets_vault.py` | `test_signup_waits_for_owner...` |
| Owner Q&A | `services/owner_qa.py`, `/ask`, `/api/qa` | `test_owner_qa_answers_from_live_data...` |

## Not yet verified

- A live call to OpenAI, Anthropic, Gemini, Tavily, Stripe or PayPal. No real
  keys exist in this environment, so those code paths are covered by structure
  and signature tests, not live requests.
- Docker image build and `docker compose up` on a real VPS.
- The Telegram bot against the real Bot API.
- A real Playwright Chromium run against a live signup page. Browser tests use
  a fake engine for the signup flow; URL guards, encryption and task flow are
  covered.
- Payments end to end with provider test cards.
- Grafana rendering inside a running stack.

Run those checks on your VPS after you add your own keys.
