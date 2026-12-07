#!/usr/bin/env bash
# Sends one audio file to the Whisper service and prints the JSON reply and timing.
# The token is read from the WHISPER_TOKEN environment variable (not an argument,
# so it stays out of shell history and `ps`):
#   read -rs WHISPER_TOKEN && export WHISPER_TOKEN
#   ./transcribe.sh test.m4a 192.168.150.8:9000 ["optional vocabulary prompt"]
# The host is required: Whisper listens on the mini-PC's LAN address, not localhost.
set -euo pipefail
FILE="${1:?Usage: $0 <audio-file> <host:port> [prompt]}"
HOST="${2:?Usage: $0 <audio-file> <host:port> [prompt]   e.g. 192.168.150.8:9000}"
PROMPT="${3:-}"
: "${WHISPER_TOKEN:?Set WHISPER_TOKEN first (read -rs WHISPER_TOKEN && export WHISPER_TOKEN)}"

args=(-sS --fail-with-body -w '\nHTTP %{http_code} in %{time_total}s\n'
      -H @- -F "file=@${FILE}")
[ -n "$PROMPT" ] && args+=(--form-string "prompt=${PROMPT}")
# The header is fed on stdin (-H @-) so the token never appears in the process list.
printf 'Authorization: Bearer %s\n' "$WHISPER_TOKEN" \
  | curl "${args[@]}" "http://${HOST}/v1/audio/transcriptions"
