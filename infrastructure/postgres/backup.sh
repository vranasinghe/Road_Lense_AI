#!/bin/sh
# Saves the database, which holds totals and crossings but no pictures. While a session runs, its
# crossings also have a temporary vehicle number. That one is left out, so no backup can follow a
# vehicle.
set -eu -o pipefail
umask 077
PGPASSWORD="$(cat /run/roadlens/app)"
export PGPASSWORD
file=/backups/roadlens-$(date -u +%Y%m%dT%H%M%SZ).sql.gz
pg_dump --no-owner --host=db --username=roadlens roadlens | awk -F '\t' -v OFS='\t' '
  /^COPY public\.crossing_events \(/ {
    found = 0
    columns = $0
    gsub(/^[^(]*\(|\).*$/, "", columns)
    count = split(columns, names, ", ")
    for (i = 1; i <= count; i++) if (names[i] == "track_id") found = i
    if (!found) exit 1
    inside = 1; print; next
  }
  inside && /^\\\.$/ { inside = 0 }
  inside { $found = "\\N" }
  { print }
' | gzip >"$file.part"
# A complete dump ends with this line.
gunzip -c "$file.part" | tail -n 5 | grep -q 'PostgreSQL database dump complete'
# restore.sh compares this number of the database, to know whether it is still the same one.
psql -v ON_ERROR_STOP=1 --host=db --username=roadlens -Atc \
  'SELECT system_identifier FROM pg_control_system()' roadlens >"$file.database"
mv "$file.part" "$file"
(cd /backups && sha256sum "$(basename "$file")" >"$(basename "$file").sha256")
# A deleted session must not live on in old backups for ever. docs/PRIVACY.md states this time.
find /backups -name 'roadlens-*.sql.gz*' -mtime "+${KEEP_DAYS:-14}" -delete
sh /roadlens/deletions.sh
basename "$file"
