#!/usr/bin/env sh
# Hit a running server end to end. Usage: ./smoke.sh [base_url]
# Creates its own restaurant, so it works on an empty or seeded DB. Needs curl and jq.
set -eu
BASE="${1:-http://127.0.0.1:8000}"
DAY=$(python3 -c 'import datetime as d; print(d.date.today() + d.timedelta(days=1))')

post() { curl -sf -X "${3:-POST}" "$BASE$1" -H 'Content-Type: application/json' -d "$2"; }

echo "== health"
curl -sf "$BASE/health"; echo

echo "== admin: restaurant, hours (17:00-23:00 daily), tables 2/4/8"
R=$(post /restaurants '{"name":"Smoke Bistro","timezone":"UTC"}' | jq -r .id)
HOURS=$(jq -nc '[range(7) | {weekday: ., open_time: "17:00", close_time: "23:00"}]')
post "/restaurants/$R/hours" "$HOURS" PUT | jq -c 'length'
for t in '{"name":"T2","seats":2}' '{"name":"T4","seats":4}' '{"name":"T8","seats":8}'; do
  post "/restaurants/$R/tables" "$t" | jq -c '{id, name, seats}'
done

echo "== search $DAY 18:00-21:00 for 3 guests"
curl -sf "$BASE/restaurants/$R/availability?start=${DAY}T18:00&end=${DAY}T21:00&party_size=3" \
  | jq -c '.[] | {start_at, tables: [.tables[].name]}'

book() { post "/restaurants/$R/reservations" "{\"start_at\":\"${DAY}T$1\",\"party_size\":$2,\"guest_name\":\"Smoke\"}"; }

echo "== book 19:00 for 3 (best fit: T4), then 19:30 for 3 (T4 busy: T8)"
ID=$(book 19:00 3 | jq -r .id)
book 19:30 3 | jq -c '{id, table_id, start_at, end_at}'

echo "== 20:00 for 3 again: expect 409"
CODE=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$BASE/restaurants/$R/reservations" \
  -H 'Content-Type: application/json' \
  -d "{\"start_at\":\"${DAY}T20:00\",\"party_size\":3,\"guest_name\":\"Smoke\"}")
echo "$CODE"; [ "$CODE" = 409 ]

echo "== cancel #$ID, then 20:00 for 3 succeeds"
post "/restaurants/$R/reservations/$ID/cancel" '' | jq -c '{id, status}'
book 20:00 3 | jq -c '{id, table_id, start_at}'

echo "OK"
