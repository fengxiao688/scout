#!/usr/bin/env bash
# Deploy Scout on a Sprite.
#
# Run this from your own machine with the Sprites CLI installed and logged
# in (sprite login), after:
#   1. Creating a Sprite whose name starts with the prefix you grant the
#      connectors (this script assumes the name passed as $1, default
#      "scout-1", and that both connectors allow that prefix).
#   2. Enabling the OpenRouter connector (managed, one click) and the
#      Tavily connector in the dashboard, and copying each connector's
#      gateway URL from its detail page.
#
# Usage:
#   SCOUT_LLM_GATEWAY_URL=https://api.sprites.dev/v1/gateway/openrouter/<id> \
#   SCOUT_SEARCH_GATEWAY_URL=https://api.sprites.dev/v1/gateway/tavily/<id> \
#   ./deploy/deploy.sh [sprite-name]
set -euo pipefail

SPRITE="${1:-scout-1}"
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"

: "${SCOUT_LLM_GATEWAY_URL:?Set SCOUT_LLM_GATEWAY_URL to the OpenRouter connector gateway URL from its dashboard detail page}"
: "${SCOUT_SEARCH_GATEWAY_URL:?Set SCOUT_SEARCH_GATEWAY_URL to the Tavily connector gateway URL from its dashboard detail page}"

echo "==> Copying code to sprite '$SPRITE'"
# sprite exec copies files with --file local:remote; ship a tarball for speed.
tar -czf /tmp/scout.tgz -C "$REPO_DIR" --exclude=data --exclude='__pycache__' .
sprite exec -s "$SPRITE" --file /tmp/scout.tgz:/tmp/scout.tgz -- \
  bash -c 'mkdir -p ~/scout && tar -xzf /tmp/scout.tgz -C ~/scout'

echo "==> Registering the Scout service (HTTP on 8080)"
sprite exec -s "$SPRITE" -- \
  sprite-env services create scout \
    --cmd python3 \
    --args "server.py" \
    --dir /home/sprite/scout \
    --http-port 8080 \
    --env "PORT=8080,SCOUT_DATA_DIR=/home/sprite/scout/data,SCOUT_LLM_GATEWAY_URL=${SCOUT_LLM_GATEWAY_URL},SCOUT_SEARCH_GATEWAY_URL=${SCOUT_SEARCH_GATEWAY_URL}"

echo "==> Done. Your Sprite URL is shown by:  sprite list"
echo "    Make it public for the demo link:  sprite config update --url-auth public -s $SPRITE"
