#!/usr/bin/env bash
# Sends one audio file to the Whisper service and prints the JSON reply and timing.
# The token is read from the WHISPER_TOKEN environment variable (not an argument,
# so it stays out of shell history and `ps`):
#   read -rs WHISPER_TOKEN && export WHISPER_TOKEN
#   ./transcribe.sh test.m4a https://whisper.home.example.com ["optional vocabulary prompt"]
# The address is Whisper's name at home, or http://127.0.0.1:9000 on the mini-PC.
set -euo pipefail
FILE="${1:?Usage: $0 <audio-file> <url> [prompt]}"
URL="${2:?Usage: $0 <audio-file> <url> [prompt]   e.g. https://whisper.home.example.com}"
PROMPT="${3:-}"
: "${WHISPER_TOKEN:?Set WHISPER_TOKEN first (read -rs WHISPER_TOKEN && export WHISPER_TOKEN)}"

args=(-sS --fail-with-body -w '\nHTTP %{http_code} in %{time_total}s\n'
      -H @- -F "file=@${FILE}")
[ -n "$PROMPT" ] && args+=(--form-string "prompt=${PROMPT}")
# The header is fed on stdin (-H @-) so the token never appears in the process list.
printf 'Authorization: Bearer %s\n' "$WHISPER_TOKEN" \
  | curl "${args[@]}" "${URL%/}/v1/audio/transcriptions"
