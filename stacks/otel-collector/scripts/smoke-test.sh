#!/usr/bin/env bash
# Sends one test span to the local collector over OTLP/HTTP.
# Then look for service "collector-smoke-test" in Honeycomb.
set -euo pipefail
now=$(date +%s%N)
curl -sS -f -X POST http://localhost:4318/v1/traces \
  -H 'Content-Type: application/json' \
  -d '{"resourceSpans":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"collector-smoke-test"}}]},"scopeSpans":[{"scope":{"name":"smoke"},"spans":[{"traceId":"'"$(openssl rand -hex 16)"'","spanId":"'"$(openssl rand -hex 8)"'","name":"smoke-test","kind":1,"startTimeUnixNano":"'"$now"'","endTimeUnixNano":"'"$((now+1000000))"'"}]}]}]}'
echo
echo "Sent. Check: docker compose logs otel-collector | tail   (and Honeycomb, service collector-smoke-test)"
