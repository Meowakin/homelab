#!/usr/bin/env bash
# Temporary heartbeat: sends one span every N seconds (default 5) to the local collector over OTLP/HTTP
# until Ctrl-C. Leave it running while troubleshooting; look for service "collector-heartbeat" in Honeycomb.
set -euo pipefail
interval=${1:-5}
n=0
trap 'echo; echo "stopped after $n beats"' INT TERM
while true; do
  n=$((n+1))
  now=$(date +%s%N)
  code=$(curl -sS -o /dev/null -w '%{http_code}' -X POST http://localhost:4318/v1/traces \
    -H 'Content-Type: application/json' \
    -d '{"resourceSpans":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"collector-heartbeat"}}]},"scopeSpans":[{"scope":{"name":"heartbeat"},"spans":[{"traceId":"'"$(openssl rand -hex 16)"'","spanId":"'"$(openssl rand -hex 8)"'","name":"heartbeat","kind":1,"startTimeUnixNano":"'"$now"'","endTimeUnixNano":"'"$((now+1000000))"'","attributes":[{"key":"beat","value":{"intValue":"'"$n"'"}}]}]}]}]}' || echo "curl-failed")
  echo "$(date +%T) beat $n -> HTTP $code"
  sleep "$interval"
done
