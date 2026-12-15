# Agent capabilities

This page covers the expanded agent tools: owner Q&A, self-development, the
private browser per agent, and website signups. All four work from Telegram,
the owner API and the task queue.

## 1. Owner Q&A

Write free text in Telegram or send `/ask <question>` (also `POST /api/qa` with
`{"question": "..."}`). The CEO agent answers in the owner's language.

- With an AI key, the CEO gets a live snapshot of money, agents, projects,
  tasks, opportunities, owner requests, browser accounts and self-development
  as context, then answers from those facts.
- Without an AI key, a deterministic router picks the right section and replies
  with real numbers from the database. It never says "AI unavailable" and never
  invents data.
- Topics: money, agents, projects, tasks, opportunities, owner requests,
  browser accounts and self-development. Anything else gets a status snapshot.
- Every question is recorded in the audit log as `owner.question` with the
  chosen topic and answer source. The question text is not stored.

## 2. Self-development

Every agent reviews itself. The review runs:

- weekly from the weekly lifecycle, for all ten agents;
- on demand with `/selfdev` (all agents) or `/selfdev <agent>`;
- through `POST /api/agents/<agent>/self-develop`.

A review (`services/self_development.py`) reads the agent's completed and failed
tasks, failure kinds and performance score, then:

1. Writes lessons to its long-term memory under `focus`.
2. Publishes a review to the shared knowledge base.
3. Turns each failing task kind into an improvement proposal with
   `improvements.propose` (status `proposed`, area = agent slug).
4. Saves a `self_development_runs` row and an `agent.self_develop` audit entry.

Agents can change only operational settings in the existing allow-list
(`MAX_TASK_ATTEMPTS`, circuit breaker, `MAX_TASKS_PER_CYCLE`, research sources,
AI cost cap, daily loop hour). Reserve, spend limit, profit split, owner
password, owner Telegram id, secrets and privileges are always blocked.

## 3. Private browser per agent

Each agent owns a separate persistent Chromium profile under
`DATA_DIR/browser/<agent>`. Cookies and site storage never mix between agents.
The Docker image installs Playwright Chromium; locally run
`.venv/bin/playwright install chromium` to enable the full engine.

| Engine | When | Can read | Can screenshot | Can sign up |
|---|---|---|---|---|
| `playwright` | Playwright and Chromium are installed | yes | yes | yes |
| `http` | Fallback using the safe research fetcher | yes | no | no |
| `disabled` | `BROWSER_ENABLED=false` | no | no | no |

Commands: `/browser [agent]` prints the engine status and profiles,
`/browse <url>` queues a read task for the research agent (it saves the page
text to the knowledge base). The browser only accepts public `http(s)` URLs and
blocks private and loopback addresses. Every read, blocked attempt, screenshot
and signup is written to `browser_activity` and the audit log.

Environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `BROWSER_ENABLED` | `true` | Master switch |
| `BROWSER_HEADLESS` | `true` | Run Chromium headless |
| `BROWSER_TIMEOUT_SECONDS` | `30` | Page timeout |
| `BROWSER_ALLOWED_DOMAINS` | empty | Comma-separated domains where signup needs no owner request |

## 4. Website signups

An agent signs up on a website through the `register_account` task kind.
Telegram command: `/register <url> [agent]` (allowed agents: research,
developer, marketing, sales). `/accounts` lists all accounts without secrets.

Flow:

1. The agent checks the URL and domain. A domain in `BROWSER_ALLOWED_DOMAINS`
   continues immediately; any other domain creates an owner request
   (`Website signup: <site>`) and the task becomes `blocked`.
2. The owner approves with `/owner_approve <REF>` or rejects with
   `/owner_reject <REF>`. On approval the task resumes and repeats the check.
3. The agent generates a username and email under `COMPANY_DOMAIN`, and a
   random password. It fills the signup form with its private browser and
   submits it.
4. If the site asks for email confirmation or a CAPTCHA, the account status is
   `verification_required`, a second owner request is created, and the task
   waits for the owner. The agent never tries to bypass a human check.
5. On success the account status is `active`. The password is encrypted with
   Fernet using a key derived from `SECRET_KEY` and stored in
   `web_accounts.password_secret`. It is never written to the audit log, never
   included in API views (`GET /api/accounts`, `GET /api/capabilities`) and
   never sent in Telegram.
6. Signup never enters payment data. If Playwright Chromium is missing, the
   task blocks with a clear reason instead of pretending to succeed.

## Endpoints

All routes need the owner token.

| Route | Purpose |
|---|---|
| `GET /api/capabilities` | Engine status, allowed domains, profiles, accounts, self-development runs, Q&A state |
| `POST /api/qa` | Ask a question (`{"question": "..."}`) |
| `POST /api/agents/<slug>/self-develop` | Queue a self-development review for one agent |
| `GET /api/browser/profiles` | Browser profiles per agent |
| `GET /api/browser/activity?agent=&limit=` | Recent browser actions |
| `GET /api/accounts` | Website accounts without credentials |
