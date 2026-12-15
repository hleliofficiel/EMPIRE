# Install on a Linux VPS

Tested layout: Ubuntu 22.04 or 24.04, 2 vCPU, 4 GB RAM, 40 GB disk.

## 1. Server basics

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y git ufw curl
sudo timedatectl set-timezone UTC

# Firewall: only SSH, HTTP and HTTPS
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

Create a non-root user if you do not have one, then work as that user.

## 2. Docker

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
newgrp docker
docker compose version
```

## 3. Get the code

```bash
git clone https://github.com/hleliofficiel/EMPIRE.git ~/empire
cd ~/empire
```

## 4. Configure secrets

```bash
cp backend/.env.example .env
chmod 600 .env
nano .env
```

Set at minimum:

- `SECRET_KEY` (64 random hex characters: `openssl rand -hex 32`)
- `OWNER_PASSWORD` (long, unique)
- `OWNER_TELEGRAM_ID` and `TELEGRAM_BOT_TOKEN`
- `DATABASE_URL` with a strong `POSTGRES_PASSWORD`
- one AI provider key and one search provider key
- `POSTGRES_PASSWORD`, `POSTGRES_USER`, `POSTGRES_DB` for the database container

Keep `.env` out of Git. The repository ignores it.

## 5. TLS certificates

For a real domain, use Let's Encrypt:

```bash
sudo apt install -y certbot
sudo certbot certonly --standalone -d your-domain.com
mkdir -p infra/nginx/certs
sudo cp /etc/letsencrypt/live/your-domain.com/fullchain.pem infra/nginx/certs/
sudo cp /etc/letsencrypt/live/your-domain.com/privkey.pem infra/nginx/certs/
sudo chown "$USER" infra/nginx/certs/*
```

Set a renewal hook that copies the files again and reloads Nginx:

```bash
echo '#!/bin/sh
cp /etc/letsencrypt/live/your-domain.com/fullchain.pem /home/USER/empire/infra/nginx/certs/
cp /etc/letsencrypt/live/your-domain.com/privkey.pem /home/USER/empire/infra/nginx/certs/
docker compose -f /home/USER/empire/docker-compose.yml exec nginx nginx -s reload' | sudo tee /etc/letsencrypt/renewal-hooks/deploy/empire.sh
sudo chmod +x /etc/letsencrypt/renewal-hooks/deploy/empire.sh
```

For a first test you may use a self-signed certificate:

```bash
openssl req -x509 -nodes -days 30 -newkey rsa:2048 \
  -keyout infra/nginx/certs/privkey.pem \
  -out infra/nginx/certs/fullchain.pem \
  -subj "/CN=localhost"
```

## 6. Start the stack

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f api worker
```

Wait until `api` reports healthy. Database tables are created on first start.

## 7. Verify

```bash
curl -fsS https://your-domain.com/healthz
curl -fsS https://your-domain.com/readyz
```

Open `https://your-domain.com/` and sign in with `OWNER_PASSWORD`.
Open the API docs at `https://your-domain.com/api/docs`.

## 8. First-run sequence

On the first start the backend:

1. Creates the ten agents and their internal email identities.
2. Checks AI, search and payment configuration.
3. Reads the budget and reserve settings.
4. Seeds the knowledge base with the operating principles.
5. Queues a discovery task, a budget review and a risk review.
6. Sends a startup report to Telegram.

If a search API is missing, the research agent creates an owner request instead of
inventing market data. Approve it in Telegram with `/owner_approve REF`.

## 9. Operating commands

```bash
docker compose logs -f api          # API logs
docker compose logs -f worker       # background loops
docker compose restart worker       # restart the scheduler
docker compose down                 # stop everything (data stays in volumes)
docker compose up -d                # start again
```

Pause and resume autonomy from Telegram (`/pause`, `/resume`) or the dashboard.
Those commands stop new work but keep data and containers running.

## 10. Monitoring

- Prometheus: internal only, scrapes `api:8000/metrics`.
- Grafana: `https://your-domain.com/grafana/`, login `admin` and `GRAFANA_PASSWORD`.
- The provisioned dashboard is called "AUTONOMOUS AI EMPIRE - API".

## Troubleshooting

| Symptom | Check |
|---|---|
| `readyz` returns 503 | `docker compose logs postgres`, database URL and password |
| No Telegram messages | bot token, owner id, `/start` sent to the bot once |
| Research tasks blocked | no search API key; approve the owner request after adding the key |
| AI replies unavailable | provider key missing or monthly budget exhausted (`/budget`) |
| Nginx 502 | `docker compose ps`, then `docker compose logs api frontend` |
