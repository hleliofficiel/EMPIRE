# API keys and secrets

All secrets live in the `.env` file on the server. Never put a key in code,
in a Git commit, or in a Telegram message.

## AI providers (at least one)

| Provider | Variable | Where to get a key |
|---|---|---|
| OpenAI | `OPENAI_API_KEY` | https://platform.openai.com/api-keys |
| Anthropic | `ANTHROPIC_API_KEY` | https://console.anthropic.com/settings/keys |
| Google Gemini | `GEMINI_API_KEY` | https://aistudio.google.com/app/apikey |

The provider manager uses `AI_FALLBACK_CHAIN` in order. If a model fails, it is
skipped for five minutes and the next model is tried. Every call is recorded in
`ai_usage` with tokens and cost.

Limits:

- `AI_MONTHLY_BUDGET_USD` stops all AI calls when the month's spend reaches the cap.
- `AI_MAX_COST_PER_TASK_USD` rejects a single call that would be too expensive.

Check the remaining budget with `/budget` in Telegram.

## Search providers (at least one)

| Provider | Variables | Free tier |
|---|---|---|
| Tavily | `TAVILY_API_KEY` | yes, small |
| Google Programmable Search | `GOOGLE_CSE_API_KEY`, `GOOGLE_CSE_CX` | 100 queries/day |
| SerpAPI | `SERPAPI_API_KEY` | no |

Google setup: create a Custom Search Engine at https://programmablesearchengine.google.com/,
copy the search engine id into `GOOGLE_CSE_CX`, then enable the Custom Search API
in Google Cloud and create an API key.

Without a search provider the research agent creates an owner request and blocks
the task. It does not invent data.

## Payment providers

See [PAYMENTS.md](PAYMENTS.md). Variables: `STRIPE_SECRET_KEY`,
`STRIPE_WEBHOOK_SECRET`, `STRIPE_PUBLISHABLE_KEY`, `PAYPAL_CLIENT_ID`,
`PAYPAL_CLIENT_SECRET`, `PAYPAL_MODE`.

## Owner and application secrets

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | signs owner and customer tokens. Change it to log everyone out |
| `OWNER_PASSWORD` | dashboard login |
| `OWNER_TELEGRAM_ID` | the only Telegram user allowed to control the bot |
| `TELEGRAM_BOT_TOKEN` | bot credential from BotFather |
| `TELEGRAM_WEBHOOK_SECRET` | optional; default is SHA-256 of the bot token |

## Rules

1. Use separate keys per environment. Never reuse a production key in tests.
2. Restrict keys in the provider dashboard where possible (spend limits, allowed APIs).
3. Rotate `SECRET_KEY` and `OWNER_PASSWORD` if a device is lost.
4. Rotating a payment key requires updating the webhook secret too.
5. Do not paste keys into chat, logs or screenshots. The API never returns them.

## After changing keys

```bash
nano .env
docker compose up -d api worker
```

Check the result:

```bash
curl -fsS https://your-domain.com/healthz
```

Then send `/status` to the bot and confirm the provider sections show "configured".
