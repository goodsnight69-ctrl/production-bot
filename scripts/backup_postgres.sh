#!/usr/bin/env bash
set -euo pipefail

mkdir -p storage/backups
STAMP="$(date -u +%Y%m%d-%H%M%S)"
pg_dump "$DATABASE_URL" > "storage/backups/postgres-$STAMP.sql"
echo "Backup created: storage/backups/postgres-$STAMP.sql"

