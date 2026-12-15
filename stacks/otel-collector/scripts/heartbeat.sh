#!/usr/bin/env bash
# Temporary heartbeat: sends one span every N seconds (default 5) to a collector over OTLP/HTTP
# until Ctrl-C. Leave it running while troubleshooting; look for service "collector-heartbeat" in Honeycomb.
# Usage: heartbeat.sh [seconds] [collector-host]   (host defaults to localhost)
set -euo pipefail
interval=${1:-5}
HOST="${2:-}"

if ! [[ "$interval" =~ ^[0-9]+$ ]]; then
  echo "Error: interval must be a whole number of seconds, got '$interval'." >&2
  echo "Usage: $0 [seconds] [collector-host]" >&2
  exit 1
fi

if [ -z "$HOST" ]; then
  echo "Warning: no host given, using localhost. Usage: $0 [seconds] <collector-host>" >&2
  HOST=localhost
fi

n=0
trap 'echo; echo "stopped after $n beats"' INT TERM
echo "Sending to ${HOST}:4318 every ${interval}s (Ctrl-C to stop)"
while true; do
  n=$((n+1))
  now=$(date +%s%N)
  code=$(curl -sS -o /dev/null -w '%{http_code}' -X POST "http://${HOST}:4318/v1/traces" \
    -H 'Content-Type: application/json' \
    -d '{"resourceSpans":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"collector-heartbeat"}},{"key":"service.namespace","value":{"stringValue":"homelab"}}]},"scopeSpans":[{"scope":{"name":"heartbeat"},"spans":[{"traceId":"'"$(openssl rand -hex 16)"'","spanId":"'"$(openssl rand -hex 8)"'","name":"heartbeat","kind":1,"startTimeUnixNano":"'"$now"'","endTimeUnixNano":"'"$((now+1000000))"'","attributes":[{"key":"beat","value":{"intValue":"'"$n"'"}}]}]}]}]}' || echo "curl-failed")
  echo "$(date +%T) beat $n -> HTTP $code"
  sleep "$interval"
done