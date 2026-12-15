# Telegram control center

Telegram is the main channel for the owner. Only the user id in
`OWNER_TELEGRAM_ID` can send commands. The bot checks the numeric id, not the
username, because usernames can change.

## 1. Create the bot

1. Open Telegram and start a chat with **@BotFather**.
2. Send `/newbot`, choose a name and a username ending in `bot`.
3. Copy the token into `.env` as `TELEGRAM_BOT_TOKEN`.
4. Send `/setcommands` to BotFather and paste the command list below if you want hints.

## 2. Find your numeric user id

Start **@userinfobot** and send any message. It replies with your id.
Put it in `.env` as `OWNER_TELEGRAM_ID`.

## 3. Choose webhook or polling

`TELEGRAM_POLLING=true` (default) lets the worker container receive messages
without a public webhook. This is the simplest option on a VPS.

If you prefer the webhook:

1. Set `TELEGRAM_POLLING=false`.
2. Compute the secret: `printf '%s' "$TELEGRAM_BOT_TOKEN" | sha256sum`
   (or set your own `TELEGRAM_WEBHOOK_SECRET`).
3. Register it:

```bash
curl -X POST "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/setWebhook" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://your-domain.com/api/telegram/webhook","secret_token":"THE_SECRET"}'
```

4. Check it: `curl "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/getWebhookInfo"`.

The webhook endpoint rejects requests with a wrong secret header and ignores
messages from any user other than the owner.

## 4. Commands

| Command | Action |
|---|---|
| `/start` | Greeting and command list |
| `/status` | Company status |
| `/agents` | All agents, status and scores |
| `/projects` | Projects with budget and revenue |
| `/opportunities` | Discovered opportunities with scores |
| `/research <topic>` | Queue a research task now |
| `/revenue` | Confirmed revenue, refunds, fees |
| `/expenses` | Operating, AI and infrastructure costs |
| `/profit` | Net profit and distributable balance |
| `/budget` | Cash, reserve, spend limit, AI budget, policy |
| `/customers` | Customer list |
| `/sales` | Orders and payments |
| `/tasks` | Open tasks |
| `/logs` | Audit chain status and recent entries |
| `/report` | Full financial and operational report |
| `/pause` | Stop new non-essential work |
| `/resume` | Continue |
| `/shutdown` | Graceful stop of scheduling |
| `/withdrawals` | Distributable balance and requests |
| `/withdraw <amount>` | Create a withdrawal request |
| `/confirm_withdrawal <id>` | Mark a transfer as paid by you |
| `/services` | Service coverage and requirements |
| `/owner_requests` | Pending owner requests |
| `/owner_approve <REF>` | Approve a request and resume its task |
| `/owner_reject <REF>` | Reject a request |
| `/policy_approve <id>` | Approve a profit policy |
| `/project_approve <id>` | Approve a project budget |
| `/project_stop <id>` | Stop a project |
| `/improvements` | Self-improvement proposals |
| `/ask <question>` | Ask the agent team (money, agents, projects, tasks, requests, accounts, self-development) |
| `/selfdev [agent]` | Queue a self-development review for one agent or all agents |
| `/browser [agent]` | Private browser engine status and profiles |
| `/browse <url>` | Queue a browse task for the research agent |
| `/accounts` | Website accounts the agents created (no passwords) |
| `/register <url> [agent]` | Queue a website signup; the agent asks for approval first |
| `/language <code>` | Set the bot language: `en`, `ar`, `fr`, `de`, `tr`, `zh`, `ru`, `es` |
| `/languages` | List supported languages |

### Bot languages

English is the default and the main language. Send `/language ar` (or `fr`, `de`,
`tr`, `zh`, `ru`, `es`) to make the bot reply in that language. The choice is
saved in the settings table as `owner_language` and applies to every command
reply and pause/resume notification. The CEO agent answers free text in the
language the owner uses.

Any other text is a question for the CEO agent, same as `/ask <question>`.
With an AI key the CEO answers from a live snapshot of company data. Without
an AI key the bot still answers with real numbers from the database by picking
the right topic. See [CAPABILITIES.md](CAPABILITIES.md).

## 5. Notifications the system sends by itself

- Startup report.
- New business opportunity record.
- Owner request (service, payment account, identity, project approval).
- Confirmed payment (amount, provider, fee).
- Low liquidity warning.
- Monthly financial report.
- Project stopped by its kill criteria.
- Security alerts (admin permission revoked, audit chain problem).
- Task blocked because an agent is paused.

Routine data is grouped into the daily, weekly and monthly reports to avoid noise.

## 6. Test the connection

1. Send `/start` to your bot. You should get the command list.
2. Send `/status`. You should get real numbers from the database.
3. From another Telegram account, send `/status`. The bot must reply "Unauthorized".

If the bot is silent, check `docker compose logs -f worker` and confirm
`TELEGRAM_BOT_TOKEN` and `OWNER_TELEGRAM_ID` are set.
