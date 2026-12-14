#!/bin/bash
set -e
cd "$(dirname "$0")"
if curl --silent --fail http://127.0.0.1:8768/health | grep --quiet '"app":"little-days"'; then
  open http://127.0.0.1:8768
  exit 0
fi
echo "Little Days — keep this window open for live calendar lookups."
exec python3 server.py --port 8768 --open
