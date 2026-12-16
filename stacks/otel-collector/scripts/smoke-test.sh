#!/usr/bin/env bash
# Sends one test span to a collector over OTLP/HTTP.
# Usage: smoke-test.sh [collector-host]   (defaults to localhost)
# Then look for service "collector-smoke-test" in Honeycomb.
set -euo pipefail

HOST="${1:-}"
if [ -z "$HOST" ]; then
  echo "Warning: no host given, using localhost. Usage: $0 <collector-host>" >&2
  HOST=localhost
fi

now=$(date +%s%N)
curl -sS -f -X POST "http://${HOST}:4318/v1/traces" \
  -H 'Content-Type: application/json' \
  -d '{"resourceSpans":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"collector-smoke-test"}},{"key":"service.namespace","value":{"stringValue":"homelab"}}]},"scopeSpans":[{"scope":{"name":"smoke"},"spans":[{"traceId":"'"$(openssl rand -hex 16)"'","spanId":"'"$(openssl rand -hex 8)"'","name":"smoke-test","kind":1,"startTimeUnixNano":"'"$now"'","endTimeUnixNano":"'"$((now+1000000))"'"}]}]}]}'
echo
echo "Sent to ${HOST}. Check that host's collector logs, and Honeycomb for service collector-smoke-test."