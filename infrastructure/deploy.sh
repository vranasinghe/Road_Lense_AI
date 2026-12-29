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
free=$(df --output=avail -BG "$(docker info --format '{{.DockerRootDir}}' 2>/dev/null)" 2>/dev/null | tail -n 1 | tr -dc 0-9 || true)
[ "${free:-99}" -ge 6 ] || { echo "Only $free GB of disk left. Remove old images first" >&2; exit 1; }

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

# An earlier version refuses tables that it does not know. So the newer one first undoes its own
# changes to them. That stops, and changes nothing, if data would no longer fit.
back() { # FROM TO
  [ "$1" != "$2" ] && git merge-base --is-ancestor "$2" "$1" || return 0
  git diff --quiet "$2" "$1" -- backend/migrations/versions && return 0
  local head
  head=$(git ls-tree --name-only "$2" backend/migrations/versions/ | grep -oE '/[0-9]{4}_' | sort | tail -n 1 | tr -dc 0-9)
  run "$1" stop backend
  run "$1" run --rm -T migrate python -m alembic downgrade "$head"
}

running=$(run "$before" ps --quiet db)
if [ -n "$running" ]; then
  echo "Backup: $(run "$before" run --rm -T backup 2>/dev/null)"
fi
if { [ -z "$running" ] || back "$before" "$commit"; } && start "$commit"; then
  echo "Running $commit"
  exit 0
fi
echo "$commit did not get healthy." >&2
run "$commit" logs --tail 40 backend migrate >&2 || true
if [ -n "$running" ] && [ "$before" != "$commit" ]; then
  if { back "$commit" "$before" || true; } && start "$before"; then
    echo "Returned to $before" >&2
  else
    echo "THE SITE IS DOWN: $before did not start either. See Rollback in docs/DEPLOYMENT.md" >&2
  fi
fi
exit 1
