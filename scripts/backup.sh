#!/usr/bin/env bash
# SocialPilot AI — database backup (pg_dump custom format, gzip).
#
# Usage:
#   ./scripts/backup.sh [output_dir]        # default ./backups
# Cron example (daily 02:30, keep 14 days):
#   30 2 * * * cd /srv/socialpilot-ai && ./scripts/backup.sh && find ./backups -name '*.dump.gz' -mtime +14 -delete
set -euo pipefail

OUT_DIR="${1:-./backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT_DIR"

FILE="$OUT_DIR/socialpilot-$STAMP.dump.gz"

# Runs pg_dump INSIDE the postgres container; no host postgres needed.
docker compose exec -T postgres pg_dump \
  -U "${POSTGRES_USER:-socialpilot}" \
  -d "${POSTGRES_DB:-socialpilot}" \
  -Fc --no-owner --no-privileges | gzip > "$FILE"

echo "backup written: $FILE"
ls -lh "$FILE"

# Basic sanity: the archive must be non-empty.
if [ ! -s "$FILE" ]; then
  echo "ERROR: backup file is empty" >&2
  exit 1
fi
