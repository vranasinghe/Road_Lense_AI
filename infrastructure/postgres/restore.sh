#!/bin/sh
# restore.sh NAME: replaces everything in the database by a backup, or changes nothing if it fails.
set -eu -o pipefail
PGPASSWORD="$(cat /run/roadlens/app)"
export PGPASSWORD
name=$(basename "${1:?name of the backup, such as roadlens-20270101T000000Z.sql.gz}")
cd /backups
sha256sum -c "$name.sha256"
{
  echo 'DROP TABLE IF EXISTS'
  psql --host=db --username=roadlens -Atc \
    "SELECT string_agg(format('%I.%I', schemaname, tablename), ', ') FROM pg_tables WHERE schemaname = 'public'" roadlens
  echo 'CASCADE;'
  gunzip -c "$name"
} | psql -v ON_ERROR_STOP=1 --quiet --single-transaction --host=db --username=roadlens roadlens >/dev/null
echo "Restored $name"
