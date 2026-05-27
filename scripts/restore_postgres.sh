#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: scripts/restore_postgres.sh storage/backups/postgres.sql"
  exit 1
fi

psql "$DATABASE_URL" < "$1"
echo "Restore completed from $1"

