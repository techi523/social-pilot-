#!/usr/bin/env bash
# SocialPilot AI — restore a database backup into a SCRATCH database first,
# verify it loads, then swap into the live one only on confirmation.
#
# Usage:
#   ./scripts/restore.sh backups/socialpilot-XXXX.dump.gz [--drop]
#   --drop  drop and recreate the target database (destructive!)
set -euo pipefail

FILE="${1:?usage: restore.sh <backup.dump.gz> [--drop]}"
MODE="${2:-}"
PGUSER="${POSTGRES_USER:-socialpilot}"
PGDB="${POSTGRES_DB:-socialpilot}"
SCRATCH="socialpilot_restore_check"
LIVE="socialpilot"

[ -f "$FILE" ] || { echo "backup file not found: $FILE" >&2; exit 1; }

echo "== Step 1: validate archive and restore into scratch DB '$SCRATCH' =="
gunzip -t "$FILE"  # integrity check

docker compose exec -T postgres psql -U "$PGUSER" -d postgres \
  -c "DROP DATABASE IF EXISTS $SCRATCH;" \
  -c "CREATE DATABASE $SCRATCH OWNER $PGUSER;"

gunzip -c "$FILE" | docker compose exec -T postgres pg_restore \
  -U "$PGUSER" -d "$SCRATCH" --no-owner --no-privileges --exit-on-error
echo "scratch restore OK"

echo "== Step 2: schema sanity checks =="
docker compose exec -T postgres psql -U "$PGUSER" -d "$SCRATCH" -tAc "
  SELECT (SELECT count(*) FROM information_schema.tables
          WHERE table_schema='public') AS tables;
  SELECT (SELECT count(*) FROM alembic_version) AS migration_rows;
"
echo "expected: non-zero tables, exactly 1 alembic_version row"

echo "== Step 3: promote? =="
if [ "$MODE" = "--drop" ]; then
  echo "Swapping LIVE database '$PGDB'..."
  docker compose stop api worker scheduler
  docker compose exec -T postgres psql -U "$PGUSER" -d postgres -c \
    "ALTER DATABASE $PGDB RENAME TO ${PGDB}_old_$$;"
  docker compose exec -T postgres psql -U "$PGUSER" -d postgres -c \
    "ALTER DATABASE $SCRATCH RENAME TO $PGDB;"
  docker compose start api worker scheduler
  echo "Done. Old database kept as ${PGDB}_old_$$ — drop it after verification:"
  echo "  docker compose exec -T postgres psql -U $PGUSER -d postgres -c 'DROP DATABASE ${PGDB}_old_$$;'"
else
  echo "Dry run only. Scratch DB '$SCRATCH' kept for inspection."
  echo "To promote for real, rerun with --drop (destructive)."
fi
