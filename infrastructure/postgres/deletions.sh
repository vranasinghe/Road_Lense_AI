#!/bin/sh
# Writes what visitors deleted to /backups/deletions.tsv: random IDs and times, nothing else.
# It is copied off the server far more often than the backups, so that a restore elsewhere knows it.
set -eu -o pipefail
umask 077
PGPASSWORD="$(cat /run/roadlens/app)"
export PGPASSWORD
file=/backups/deletions.tsv
{
  date -u '+# %Y%m%dT%H%M%SZ' # before reading, so that it never claims too much
  psql -v ON_ERROR_STOP=1 --host=db --username=roadlens -Atc \
    'COPY (SELECT id, deleted_at FROM deletions ORDER BY deleted_at) TO STDOUT' roadlens
} >"$file.part"
mv "$file.part" "$file"
