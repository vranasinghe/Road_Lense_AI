#!/bin/bash
# offsite.sh backup           makes a backup, and sends an encrypted copy away from this server
# offsite.sh deletions        sends what visitors deleted since. Runs every hour
# offsite.sh list             shows the copies
# offsite.sh fetch NAME KEY   brings one back into the backups volume, with the private key file KEY
#
# ROADLENS_OFFSITE is where to, as rclone names it, such as offsite:roadlens
# ROADLENS_OFFSITE_KEY is the public key from age-keygen. The private one must not be on this server,
# so whoever takes the server or the storage cannot read the copies.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
commit=$(git rev-parse HEAD)
[ -n "${ROADLENS_DOMAIN:-}" ] || unset ROADLENS_DOMAIN # then .env has it
state=${STATE_DIRECTORY:-$HOME/.local/state/roadlens}
mkdir -p "$state"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

run() {
  ROADLENS_COMMIT=$commit ROADLENS_TAG=${commit:0:12} \
    docker compose -f docker-compose.yml -f docker-compose.production.yml "$@" 2>"$work/errors" ||
    { cat "$work/errors" >&2; return 1; }
}
volume() { run run --rm -T --no-deps --entrypoint "$1" backup "${@:2}"; }
send() { # NAME files-in-the-volume...: encrypt, send, then read it back and compare
  local file=$work/$1
  volume tar -C /backups -cf - "${@:2}" | age --encrypt --recipient "$ROADLENS_OFFSITE_KEY" >"$file"
  rclone copyto "$file" "$ROADLENS_OFFSITE/$1"
  [ "$(rclone cat "$ROADLENS_OFFSITE/$1" | sha256sum)" = "$(sha256sum <"$file")" ] ||
    { echo "The copy of $1 differs from what was sent" >&2; return 1; }
}
configured() {
  [ -n "${ROADLENS_OFFSITE:-}" ] && [ -n "${ROADLENS_OFFSITE_KEY:-}" ] ||
    { echo "No place away from this server is set up. See docs/DEPLOYMENT.md" >&2; return 1; }
}

case "${1:-}" in
  backup)
    name=$(run run --rm -T backup | tail -n 1)
    [[ "$name" =~ ^roadlens-[0-9TZ]+\.sql\.gz$ ]] || { echo "No backup was made" >&2; exit 1; }
    touch "$state/backup"
    configured
    send "${name%.sql.gz}.tar.age" "$name" "$name.sha256" "$name.database"
    send deletions.tar.age deletions.tsv
    # As old as on the server itself. Only after a new copy has arrived.
    rclone delete "$ROADLENS_OFFSITE" --min-age "${ROADLENS_BACKUP_DAYS:-14}d" --include 'roadlens-*.tar.age'
    touch "$state/offsite" "$state/deletions"
    echo "Sent $name"
    ;;
  deletions)
    configured
    run run --rm -T deletions
    send deletions.tar.age deletions.tsv
    touch "$state/deletions"
    ;;
  list)
    configured
    rclone lsl "$ROADLENS_OFFSITE"
    ;;
  fetch)
    name=$(basename "${2:?name, such as roadlens-20270101T000000Z}")
    key=${3:?file with the private key}
    # First, so that a restore never runs without it
    for each in deletions "${name%%.*}"; do
      rclone cat "$ROADLENS_OFFSITE/$each.tar.age" | age --decrypt --identity "$key" >"$work/$each.tar"
      volume tar -C /backups -xf - <"$work/$each.tar"
    done
    echo "Fetched ${name%%.*}.sql.gz. Restore it, then remove the private key from this server."
    ;;
  *)
    sed -n '2,6p' "$0" >&2
    exit 2
    ;;
esac
