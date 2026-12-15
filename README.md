<div align="center">

# AUTONOMOUS AI EMPIRE

### A self-running digital business organization for your Linux VPS

**Eleven AI agents research markets, choose projects, build products, market and sell them, manage money, answer your questions on Telegram, develop themselves, use a private browser, and run a self-correcting software factory. You stay the owner and keep final control.**

[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](backend/requirements.txt)
[![Next.js](https://img.shields.io/badge/Next.js-14-black?logo=nextdotjs)](frontend/package.json)
[![Tests](https://img.shields.io/badge/tests-83%20passed-brightgreen)](docs/PHASES.md)
[![Languages](https://img.shields.io/badge/languages-8-informational)](#languages)
[![Docker](https://img.shields.io/badge/Docker%20Compose-ready-2496ED?logo=docker&logoColor=white)](docker-compose.yml)

[Overview](#overview) · [Agents](#the-ten-agents) · [Capabilities](docs/CAPABILITIES.md) · [Quick start](#quick-start) · [Docs](#documentation)

</div>

---

## Overview

This repository is a working implementation, not a design document. It turns one Linux server into a digital business:

- **Researches** public sources and keeps the source URLs for every opportunity.
- **Scores and selects** projects with a documented formula, or rejects them with a reason.
- **Builds and tests** a real product site inside a sandbox before publishing.
- **Markets and sells** with campaign plans, a storefront and a customer portal.
- **Manages money** with project budgets, a reserve floor, a spend limit and an owner-approved profit split.
- **Reports to you** on Telegram, answers your questions with live data, and asks for approval when a human action is needed.
- **Improves itself**: each agent reviews its own results weekly, records lessons and proposes safe improvements.
- **Uses a private browser** per agent to read public pages, take screenshots and sign up on websites after your approval.

<img src="docs/screenshot-dashboard.png" alt="AUTONOMOUS AI EMPIRE owner dashboard" width="760">

<sub>The owner dashboard: active agents, audit chain status and owner requests in one place.</sub>

## The eleven agents

| Agent | Main duty |
|---|---|
| CEO | Daily cycle, priorities, delegation, reports, owner Q&A |
| Market Research | Search public sources, use the private browser, record evidence |
| Business Strategy | Score opportunities, choose projects, stop failing ones |
| Developer | Build and test product sites in a sandbox |
| Product | Define the sellable product and its price |
| Marketing | Campaign plan, launch content, site accounts |
| Sales | Quotes, orders, follow-up, site accounts |
| Customer Support | Answer from verified knowledge, escalate the rest |
| Finance | Budget, costs, allocation, monthly close |
| Risk & Compliance | Audit chain, permissions, spending controls |
| Software Factory | Write, test and repair code in a sandbox with evidence |

Agents coordinate through a database task queue with priorities, retries, deduplication keys, circuit breakers and an internal message log. Each agent has an explicit permission list. See [docs/CAPABILITIES.md](docs/CAPABILITIES.md) for owner Q&A, self-development, the private browser and website signups.

## Languages

English is the primary language. The dashboard, store, customer portal and Telegram owner bot also support Arabic (RTL), French, German, Turkish, Chinese, Russian and Spanish — eight complete languages. Switch from the UI menu or with `/language <code>` in Telegram. To add a language, add `frontend/lib/locales/<code>.js`, register it in `frontend/lib/i18n.js`, and add its catalog in `backend/app/services/i18n.py`.

## Architecture

```text
backend/                     FastAPI, agents, services, tests
  app/agents/                11 agents, registry, base permissions and shared tools
  app/services/              finance, research, AI providers, tasks, memory,
                             lifecycle, payments, acquisition, improvements,
                             sandbox, owner requests, orchestration, browser,
                             self_development, secrets_vault, owner_qa,
                             cognitive (memory cortex, knowledge graph, tool
                             registry, tracing, approvals, specialists,
                             reflection), vector store (Qdrant + fallback),
                             software factory, observability, workflows,
                             MCP gateway, model intelligence, code agent
  app/api/                   owner API, customer portal, webhooks, dashboard, capabilities
  app/bots/telegram_bot.py   long-polling bot
  app/worker.py              APScheduler loops (queue, notifications, daily/weekly/monthly)
  app/celery_app.py          optional Redis/Celery alternative
  tests/                     pytest suite (83 tests)
frontend/                    Next.js dashboard, storefront and customer portal
infra/                       Nginx, Prometheus, Grafana, backup script
docker-compose.yml           PostgreSQL, Redis, Qdrant, API, worker, Nginx, monitoring
docs/                        install, API keys, Telegram, payments, backup, architecture, capabilities
```

**Stack:** Python 3.12 · FastAPI · SQLAlchemy 2 · PostgreSQL · Redis · Qdrant · LiteLLM · Playwright Chromium · Next.js 14 · Docker Compose · Nginx (TLS) · Prometheus · Grafana · Telegram Bot API · Stripe / PayPal.

## Quick start

Full steps: [docs/INSTALL.md](docs/INSTALL.md).

```bash
git clone https://github.com/hleliofficiel/EMPIRE.git empire && cd empire
cp backend/.env.example .env        # fill in real values, keep the file private
mkdir -p infra/nginx/certs          # put fullchain.pem and privkey.pem here
docker compose up -d --build
docker compose logs -f api worker
```

Then:

1. Set the Telegram webhook or use polling: [docs/TELEGRAM.md](docs/TELEGRAM.md).
2. Add AI and search keys: [docs/API_KEYS.md](docs/API_KEYS.md).
3. Add a payment provider in test mode: [docs/PAYMENTS.md](docs/PAYMENTS.md).
4. Open the dashboard at `https://your-domain/` and sign in with `OWNER_PASSWORD`.
5. Approve the profit policy and the first project in Telegram or the dashboard.

The Docker image installs Playwright Chromium, so the private browser can sign up on websites. Without Chromium, the browser falls back to safe HTTP reading only.

### Local development

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium    # optional: enables signup locally
.venv/bin/python -m pytest -q
.venv/bin/uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend
npm ci
API_URL=http://localhost:8000 npm run dev
```

The API reference is at `/api/docs`. Health checks: `/healthz`, `/readyz`, `/metrics`.

## Money rules the code enforces

1. Only provider-confirmed payments count as revenue.
2. Cash counts as settled only after your bank reconciliation.
3. Spending stops at the reserve floor.
4. Spending above `AUTO_SPEND_LIMIT_CENTS` needs owner approval.
5. Agents cannot change the reserve, the spend limit, the profit policy or owner privileges.
6. Profits are split by an owner-approved policy; the owner receives the rounding remainder.
7. Withdrawals are requests. The system never moves money to any account.
8. The audit chain detects any change to past entries.

## Security summary

- Owner-only Telegram control, checked by Telegram user id.
- Owner-only dashboard API with signed tokens and login rate limiting.
- Customers see only their own orders, invoices and tickets.
- Generated code runs in a separate directory with CPU, memory, file-size and time limits, a scrubbed environment and no outbound proxy.
- Page fetching blocks private addresses (SSRF) and respects `robots.txt`.
- Each agent has an isolated browser profile; browser actions are audited.
- Website signup needs owner approval unless the domain is in `BROWSER_ALLOWED_DOMAINS`. The agent never enters payment data. Account passwords are random, encrypted at rest and never returned in replies or logs.
- Secrets come from environment variables; log scrubbing removes secret-like keys.

## Documentation

- [Capabilities: owner Q&A, self-development, private browser, signups](docs/CAPABILITIES.md)
- [Install on a VPS](docs/INSTALL.md)
- [API keys and secrets](docs/API_KEYS.md)
- [Telegram bot and commands](docs/TELEGRAM.md)
- [Payments and reconciliation](docs/PAYMENTS.md)
- [Backup, restore and upgrades](docs/BACKUP.md)
- [Architecture and data model](docs/ARCHITECTURE.md)
- [Phase coverage and tests](docs/PHASES.md)

## Limits you should know

- The system needs at least one AI provider and one search provider to operate fully. Without them it raises owner requests, answers you from live data, and stays idle instead of inventing data.
- Payment webhooks are verified with the Stripe signing secret. The PayPal endpoint accepts events only when PayPal credentials are configured; verify webhooks in your PayPal account settings.
- Website signup fills common signup forms. Sites with CAPTCHA or email confirmation wait for the owner instead of bypassing the check.
- Vector memory uses Qdrant when available and falls back to an in-process cosine store. Embeddings are deterministic hashing (offline).
- Legal, tax and accounting decisions stay with you.

## Keywords

`ai-agents` · `autonomous-agents` · `multi-agent-systems` · `agentic-ai` · `ai-automation` · `autonomous-business` · `llm` · `litellm` · `fastapi` · `nextjs` · `python` · `telegram-bot` · `playwright` · `browser-automation` · `self-improvement` · `docker` · `self-hosted` · `postgresql` · `qdrant` · `stripe` · `prometheus` · `grafana` · `open-source` · `i18n` · `multilingual` · `rtl`

## License

Apache 2.0. See [LICENSE](LICENSE).
