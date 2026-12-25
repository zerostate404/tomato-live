#!/usr/bin/env bash

B=${BASE:-http://localhost:8000}; S=whsec_aiopen_r2_test

post() { curl -sS -m 30 "$B$1" -H "Authorization: Bearer $2" -H 'content-type: application/json' "${@:4}" -d "$3"; }

A=$(post /api/eval/actors x '{"riders":1,"restaurants":1,"customers":1,"near":{"lat":12.97,"lng":77.59}}')

get() { echo "$A" | jq -r "$1"; }

ID=$(get '.riders[0].id'); TK=$(get '.riders[0].token')

RT=$(get '.restaurants[0].token'); CT=$(get '.customers[0].token')

post /api/riders/$ID/location $TK '{"lat":12.971,"lng":77.591}'; echo

O=$(post /api/orders $CT "{\"restaurant_id\":\"$(get '.restaurants[0].id')\",\"total\":250}" \
    -H "Idempotency-Key: smoke-$RANDOM$RANDOM" | jq -r .id)

P="{\"id\":\"evt_$O\",\"type\":\"payment.succeeded\",\"data\":{\"order_id\":\"$O\",\"amount\":250}}"
TS=$(date +%s)
SIG=$(printf '%s.%s' "$TS" "$P" | openssl dgst -sha256 -hmac "$S" | awk '{print $NF}')

curl -sS -m 30 $B/api/payments/webhook -H "X-Signature: t=$TS,v1=$SIG" -d "$P"; echo

post /api/orders/$O/status $RT '{"status":"ACCEPTED"}' | jq -r .status
post /api/orders/$O/status $RT '{"status":"READY"}' | jq -r .status

for i in $(seq 1 20); do
  F=$(curl -sS -m 30 $B/api/riders/$ID/offers -H "Authorization: Bearer $TK")
  [ "$(echo "$F" | jq '.offers | length')" -gt 0 ] && break
  sleep 1
done
echo "after ${i}s: $F"

OF=$(echo "$F" | jq -r '.offers[0].offer_id')

post /api/riders/$ID/offers/$OF/accept $TK ''; echo

curl -sS -m 30 $B/api/orders/$O -H "Authorization: Bearer $CT" | jq '{status, rider_id}'

echo "--- live tracking"

( for i in 8 6 4 2 0; do sleep 2
    post /api/riders/$ID/location $TK "{\"lat\":12.970$i,\"lng\":77.590$i}" >/dev/null
  done
  post /api/orders/$O/status $TK '{"status":"PICKED_UP"}' >/dev/null; sleep 3
  post /api/orders/$O/status $TK '{"status":"DELIVERED"}' >/dev/null ) &

curl -sSN -m 60 $B/api/orders/$O/track -H "Authorization: Bearer $CT"

wait
