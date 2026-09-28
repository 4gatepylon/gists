#!/usr/bin/env sh
# Hit a running server end to end. Usage: ./smoke.sh [base_url]
set -eu
BASE="${1:-http://127.0.0.1:8000}"

set -x
curl -sf "$BASE/"
curl -sf "$BASE/health"
curl -sf -X POST "$BASE/items" -H 'Content-Type: application/json' -d '{"name":"widget"}'
curl -sf "$BASE/items"
