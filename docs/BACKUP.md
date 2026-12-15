# Backup, restore and upgrades

## Automatic backups

The `backup` container runs `infra/backup/entrypoint.sh` at start, then every
24 hours. It writes to the `empire_backups` volume:

- `db-<UTC timestamp>.dump` — compressed PostgreSQL dump (`pg_dump -Fc`)
- `data-<UTC timestamp>.tar.gz` — the `/data` volume (sandbox sites, generated files)
- files older than `BACKUP_RETENTION_DAYS` (default 14) are deleted

Check the files:

```bash
docker compose exec backup ls -lh /backups
```

Copy them off the server (required for disaster recovery):

```bash
docker compose cp backup:/backups ./backups-local
```

Better: install `rclone` in the backup container and copy to remote storage, or
mount an external volume. Keep at least one copy outside the VPS provider.

## Manual backup

```bash
mkdir -p ~/empire-backups
docker compose exec -T postgres pg_dump -U "${POSTGRES_USER:-empire}" -d "${POSTGRES_DB:-empire}" -Fc \
  > ~/empire-backups/db-$(date -u +%Y%m%dT%H%MZ).dump
docker compose cp worker:/data ~/empire-backups/data
```

Back up `.env` separately in a password manager. It is not in Git.

## Restore

```bash
# Stop writers
docker compose stop api worker

# Restore the database (drops and recreates objects)
docker compose exec -T postgres dropdb -U "${POSTGRES_USER:-empire}" "${POSTGRES_DB:-empire}"
docker compose exec -T postgres createdb -U "${POSTGRES_USER:-empire}" "${POSTGRES_DB:-empire}"
docker compose exec -T postgres pg_restore -U "${POSTGRES_USER:-empire}" -d "${POSTGRES_DB:-empire}" \
  < ~/empire-backups/db-YYYYMMDDTHHMMZ.dump

# Restore files if needed
docker compose cp ~/empire-backups/data/. worker:/data

docker compose up -d api worker
```

Verify `/readyz`, `/status` and the audit chain (`/logs`). If the audit chain is
broken after a restore, stop and investigate before letting agents run.

## Upgrade

```bash
cd ~/empire
git pull
docker compose build
docker compose up -d
docker compose logs -f api worker
```

The API creates missing tables on start (`create_all`). It does not run
destructive migrations. For schema changes in future versions, take a database
dump before you upgrade.

## Rollback

```bash
git log --oneline -5
git checkout <previous-commit>
docker compose build
docker compose up -d
```

If the database schema changed, restore the matching dump from before the upgrade.

## Scheduled maintenance checklist

- Weekly: check `docker compose ps`, disk usage (`df -h`), and the backup folder.
- Weekly: read the Telegram weekly report and review stopped projects.
- Monthly: export financial reports, verify taxes, review subscriptions.
- Monthly: rotate `OWNER_PASSWORD` if the device changed, review API key spend.
- After any incident: read `/logs`, confirm `chain_ok: true`, document the cause.
