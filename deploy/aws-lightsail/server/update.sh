#!/usr/bin/env bash
# Build and (re)start Persistora Extract from a tag, branch or commit of the repository.
#   sudo /opt/persistora/update.sh v0.1.0-beta.2
# Data stays in the persistora-data volume; only the image is rebuilt.
set -euo pipefail

REF="${1:?usage: update.sh <tag|branch|commit>}"
ROOT=/opt/persistora
REPO_URL="$(cat "$ROOT/repo-url")"

cd "$ROOT"
if [ ! -d src/.git ]; then
  git clone --quiet "$REPO_URL" src
fi
git -C src fetch --quiet --tags --force origin
if git -C src rev-parse --verify --quiet "origin/$REF" >/dev/null; then
  git -C src checkout --quiet --force --detach "origin/$REF"
else
  git -C src checkout --quiet --force --detach "$REF"
fi

docker compose up -d --build --remove-orphans
docker image prune -f >/dev/null

echo "$REF $(git -C src rev-parse --short HEAD) $(date -u +%FT%TZ)" >> "$ROOT/deploy-history"
echo "Deployed $REF ($(git -C src rev-parse --short HEAD))"
