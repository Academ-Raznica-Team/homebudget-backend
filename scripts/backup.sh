#!/bin/bash
set -euo pipefail

cd -- "$(dirname -- "$0")/.."
umask 077
mkdir -p backups

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
temporary="$(mktemp "backups/.homebudget-${stamp}-XXXXXX")"
destination="backups/homebudget-${stamp}-${temporary##*-}.dump"
trap 'rm -f -- "$temporary"' EXIT

# -T is essential: a pseudo-terminal can corrupt a binary dump.
docker compose exec -T db sh -c 'exec pg_dump --format=custom --username="$POSTGRES_USER" --dbname="$POSTGRES_DB"' > "$temporary"
# Validate the dump's table of contents before making it available.
docker compose exec -T db pg_restore --list < "$temporary" > /dev/null
test -s "$temporary"
mv -- "$temporary" "$destination"
printf 'Backup saved: %s\n' "$destination"
