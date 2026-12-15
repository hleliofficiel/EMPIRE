#!/bin/sh
# Daily PostgreSQL dump + data directory archive. Retention: 14 days.
set -eu

RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
STAMP="$(date -u +%Y%m%dT%H%MZ)"
DB="${POSTGRES_DB:-empire}"
USER="${POSTGRES_USER:-empire}"

mkdir -p /backups

echo "[backup] $STAMP database"
PGPASSWORD="${PGPASSWORD}" pg_dump -h postgres -U "$USER" -d "$DB" -Fc -f "/backups/db-$STAMP.dump"

echo "[backup] $STAMP data directory"
tar -czf "/backups/data-$STAMP.tar.gz" -C /data . 2>/dev/null || true

echo "[backup] removing files older than $RETENTION_DAYS days"
find /backups -type f -mtime "+$RETENTION_DAYS" -delete

echo "[backup] done"
# Optional off-site copy: install rclone and add
#   rclone copy /backups remote:empire-backups --min-age 0
while true; do sleep 86400; done
