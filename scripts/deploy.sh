#!/bin/sh
# Build the site and upload it to the production server set in .env.
# Usage: scripts/deploy.sh [--dry-run]
#   --dry-run  build and list the files, but upload nothing
set -eu
cd "$(dirname "$0")/.."

dry=0
case "${1:-}" in
  "") ;;
  --dry-run) dry=1 ;;
  *) echo "Usage: $0 [--dry-run]" >&2; exit 1 ;;
esac

if [ ! -f .env ]; then
  echo "No .env file: copy .env.example to .env and fill it in." >&2
  exit 1
fi
. ./.env
: "${DEPLOY_HOST:?not set in .env}" "${DEPLOY_PATH:?not set in .env}" "${DEPLOY_URL:?not set in .env}"

# The deploy uses the files on disk, so point out anything not in git.
if [ -n "$(git status --porcelain -- content data layouts static hugo.toml publications.bib)" ]; then
  echo "Note: this build includes uncommitted changes." >&2
fi

out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
trap 'exit 1' HUP INT TERM

python3 scripts/build-publications.py
hugo --minify --baseURL "${DEPLOY_URL%/}/" -d "$out"

if [ "$dry" -eq 1 ]; then
  (cd "$out" && find . -type f | sort)
  echo "Dry run: nothing uploaded to $DEPLOY_HOST:$DEPLOY_PATH"
  exit 0
fi

# scp overwrites but never deletes: remove old pages on the server by hand.
scp -r "$out"/* "$DEPLOY_HOST:${DEPLOY_PATH%/}/"
echo "Deployed to ${DEPLOY_URL%/}/"
