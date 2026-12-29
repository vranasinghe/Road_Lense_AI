#!/bin/sh
# restore.sh NAME: replaces everything in the database by a backup, or changes nothing if it fails.
# What visitors deleted after the backup is deleted again before anyone can see it. That is known
# from the database being replaced and from /backups/deletions.tsv, whichever exist.
set -eu -o pipefail
PGPASSWORD="$(cat /run/roadlens/app)"
export PGPASSWORD
query() { psql -v ON_ERROR_STOP=1 --host=db --username=roadlens -Atc "$1" roadlens; }
name=$(basename "${1:?name of the backup, such as roadlens-20270101T000000Z.sql.gz}")
cd /backups
sha256sum -c "$name.sha256"

# A database that was made anew is empty and cannot know what was deleted from the lost one.
known=no
if [ "$(query "SELECT to_regclass('public.deletions') IS NOT NULL")" = t ]; then
  here=t
  [ "$(cat "$name.database" 2>/dev/null)" != "$(query 'SELECT system_identifier FROM pg_control_system()')" ] || known=yes
else
  here=f
fi
if [ -f deletions.tsv ]; then
  # Its first line says when it was written. Names of backups hold their time in the same form.
  written=$(sed -n '1s/^# \([0-9]\{8\}T[0-9]\{6\}Z\)$/\1/p' deletions.tsv)
  made=$(expr "$name" : 'roadlens-\([0-9]\{8\}T[0-9]\{6\}Z\)\.sql\.gz$')
  [ -n "$written" ] || { echo "deletions.tsv is damaged" >&2; exit 1; }
  if [ "$(printf '%s\n' "$made" "$written" | sort | tail -n 1)" = "$written" ]; then known=yes; fi
fi
if [ "$known" = no ] && [ "${WITHOUT_DELETIONS:-}" != yes ]; then
  echo "Nothing here says what visitors deleted after this backup, so it could bring that back." >&2
  echo "Copy the newest deletions.tsv into the backups volume first. docs/DEPLOYMENT.md has the steps." >&2
  exit 1
fi

{
  echo 'CREATE TEMPORARY TABLE known (id uuid, deleted_at timestamptz);'
  [ "$here" = f ] || echo 'INSERT INTO known SELECT id, deleted_at FROM public.deletions;'
  if [ -f deletions.tsv ]; then
    echo 'COPY known FROM STDIN;'
    sed '1d' deletions.tsv
    echo '\.'
  fi
  echo 'DROP TABLE IF EXISTS'
  query "SELECT string_agg(format('%I.%I', schemaname, tablename), ', ') FROM pg_tables WHERE schemaname = 'public'"
  echo 'CASCADE;'
  gunzip -c "$name"
  cat <<'SQL'
DELETE FROM public.monitoring_sessions WHERE id IN (SELECT id FROM pg_temp.known);
DELETE FROM public.workspaces WHERE id IN (SELECT id FROM pg_temp.known);
SELECT to_regclass('public.deletions') IS NOT NULL AS remembers \gset
\if :remembers
INSERT INTO public.deletions SELECT id, min(deleted_at) FROM pg_temp.known GROUP BY id
ON CONFLICT DO NOTHING;
\endif
SQL
} | psql -v ON_ERROR_STOP=1 --quiet --single-transaction --host=db --username=roadlens roadlens >/dev/null
echo "Restored $name"
