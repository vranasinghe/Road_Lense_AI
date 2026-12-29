#!/bin/bash
# The only thing that the key of the GitHub workflow may do: server-setup.sh ties the key to this
# script. Whoever steals the key can start one of our own commits, but gets no shell.
set -euo pipefail
[[ "${SSH_ORIGINAL_COMMAND:-}" =~ ^cd\ roadlens\ \&\&\ \./infrastructure/deploy\.sh\ ([0-9a-f]{40})$ ]] ||
  { echo "This key can only deploy" >&2; exit 1; }
commit=${BASH_REMATCH[1]}
cd "$(dirname "$0")/.."
git fetch --quiet origin main
git merge-base --is-ancestor "$commit" origin/main || { echo "Not on main" >&2; exit 1; }
exec ./infrastructure/deploy.sh "$commit"
