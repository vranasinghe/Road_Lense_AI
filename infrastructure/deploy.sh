#!/bin/bash
# deploy.sh COMMIT: runs that commit on this server. If it does not get healthy, the version from
# before comes back by itself. For a rollback, give the earlier commit.
set -euo pipefail
cd "$(dirname "$0")/.."
commit=$(git rev-parse --verify "${1:?full commit ID}^{commit}" 2>/dev/null) || {
  git fetch --quiet origin
  commit=$(git rev-parse --verify "$1^{commit}")
}
[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "This folder has changes" >&2; exit 1; }
before=$(git rev-parse HEAD)

run() { # COMMIT compose-arguments...
  local id=$1
  shift
  ROADLENS_COMMIT=$id ROADLENS_TAG=${id:0:12} \
    docker compose -f docker-compose.yml -f docker-compose.production.yml "$@"
}
start() { # COMMIT
  git checkout --quiet --detach "$1" || return 1
  docker image inspect "roadlens-backend:${1:0:12}" "roadlens-web:${1:0:12}" >/dev/null 2>&1 ||
    run "$1" build || return 1
  run "$1" up --detach --no-build --wait --wait-timeout 180 || return 1
  # What answers must be what was asked for. The page's own link shows the same commit.
  run "$1" exec -T backend python -c "
import json, urllib.request as u
assert json.load(u.urlopen('http://127.0.0.1:8000/api/v1/about'))['commit'] == '$1'"
}

running=$(run "$before" ps --quiet db)
if [ -n "$running" ]; then
  echo "Backup: $(run "$before" run --rm -T backup 2>/dev/null)"
fi
if start "$commit"; then
  echo "Running $commit"
  exit 0
fi
echo "$commit did not get healthy." >&2
run "$commit" logs --tail 40 backend migrate >&2 || true
if [ -n "$running" ] && [ "$before" != "$commit" ]; then
  start "$before" && echo "Returned to $before" >&2
fi
exit 1
