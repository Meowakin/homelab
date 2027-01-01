# whisper

## What it does

Private speech-to-text for iPhone voice notes. The phone uploads a recording
and moves on; Whisper transcribes it in the background, and the notes repo's
"Collect transcripts" workflow collects the transcript. Full details: `stacks/whisper/README.md`.

## Where it runs

trixie, stack `stacks/whisper/` → `/opt/stacks/whisper/`, deployed by
`ansible/whisper.yml`. Image `homelab/whisper:local`, built on the host.
Host network, port 9000 on `whisper_bind_addr`, which is loopback. The home
network reaches it through [traefik](traefik.md), as `https://whisper.<domain>`.

| Path on trixie | What |
| --- | --- |
| `whisper_models_dir` | The converted model (mounted read-only) |
| `whisper_data_dir` | The inbox: `incoming/`, `pending/`, `ready/`, `failed/`, `archive/yyyy-MM/` (mode 700, uid 10001). A transcribed note is its audio, `<name>.txt` and `<name>.json` (model, confidence, timings) |

## Configuration

- App: FastAPI + faster-whisper on the CPU, one transcription at a time.
  Model: `whisper_model_name` in `whisper.yml`. Upload cap:
  `WHISPER_MAX_UPLOAD_MB` (default in `app/main.py`).
- Endpoints: `POST /v1/notes` (phone token), `GET /v1/notes/ready` and
  `POST /v1/notes/ack` (collector token), `POST /v1/audio/transcriptions`
  (phone token), `GET /healthz` (no token, numbers only).
- `GET /v1/notes/ready` returns each note's `name` and `text` plus
  `stt_model`, `stt_confidence`, `audio_seconds` and `queue_seconds`, named
  like the notes repo's fields. `stt_confidence` (0 to 1) is the average
  token probability across the recording; a low value flags a probably
  misheard note. Details: `stacks/whisper/README.md`.
- `vars.yml`: `whisper_default_prompt`, `whisper_language`,
  `whisper_beam_size`, `whisper_cpu_threads`, `whisper_otlp_endpoint`,
  `whisper_backlog_stuck_seconds`.
- Container: non-root, read-only filesystem, all capabilities dropped, a
  memory cap (`mem_limit` in the compose file), offline (cannot download weights).
- First deploy converts the model with `scripts/convert-model.sh` in a
  throwaway container (needs about 6 GB free on `/home`).

## Secrets

`whisper_api_token` (the phone's) and `whisper_collector_token` (the notes
runner's), from 1Password, written to `/opt/stacks/whisper/secrets.env`
(mode 600). The collector token is also written for the
[github-runner](github-runner.md).

## Depends on

Docker on trixie, the [otel-collector](otel-collector.md) for telemetry.
Used by the iOS shortcut on home Wi-Fi, through [traefik](traefik.md) and
[coredns](coredns.md), and by the notes repo's "Collect transcripts" workflow,
which calls it directly on trixie (started by
[workflow-timers](workflow-timers.md)).

## Telemetry and health

**In Honeycomb**

- Dataset `whisper`: one wide span per request, which is FastAPI's own
  request span (`GET /healthz`, `POST /v1/notes`, ...) with Whisper's
  `whisper.*` fields written onto it, plus FastAPI's small operation spans
  as children. Background transcriptions are `transcribe_note` root spans,
  linked to their upload. Field list: `stacks/whisper/README.md`, "Telemetry".
- `GET /healthz` carries about 50 `whisper.*` numbers (queue, inbox sizes,
  disk, counters) and `whisper.health.status`.
- One note across all its spans: `whisper.note.name` (the recording name,
  the same as the notes repo's `recording` field); `whisper.note.names` on
  collection and ack. Server side only; the notes repo instruments its own
  side ([0023](../decisions/0023-server-side-and-user-side-instrumentation.md)).
- Failed transcriptions have span status ERROR and `error.type`.
- `service.version` = last commit to `stacks/whisper` (+ `-dirty`);
  `service.namespace = homelab`.
- Docker's health check calls `/healthz` on the compose file's
  `interval:`. It answers 503 (`"status": "unhealthy"`, with `problems`) when a note is in
  `failed/` or the oldest pending note is older than
  `whisper_backlog_stuck_seconds`, so after Docker's `retries` (default 3) failed
  checks in a row the container shows as unhealthy and the container-health
  trigger fires
  ([0026](../decisions/0026-alert-only-on-out-of-sight-failures.md)).
- Never logs or sends note content.
- Board: **Whisper** in Honeycomb ([honeycomb-boards](honeycomb-boards.md)).

**Only on trixie**

- The app's JSON log lines (`model_loaded`, `inbox_started`,
  `note_accepted`, `note_transcribed`, `note_failed`, `notes_archived`, and
  one line per direct transcription), with no trace ID. Docker's `local` log
  driver keeps what `ansible/docker.yml` sets: `docker compose logs whisper` in the stack
  folder. Uvicorn's access log is off.

## Operating it

- Dashboard: `curl -s https://whisper.<domain>/healthz`.
- Unhealthy container: `curl` `/healthz` and read `problems`.
- Retry a failed note: move its audio from `failed/` back to `pending/` (or
  delete it and its `.error` file). The container stays unhealthy until
  `failed/` is empty.
- Stuck backlog: `docker compose restart` in `/opt/stacks/whisper`, then check
  the logs.
- The archive is not pruned or backed up (#35).

## Decisions

[0008](../decisions/0008-host-network-and-nftables-instead-of-published-ports.md),
[0011](../decisions/0011-observability-conventions.md),
[0016](../decisions/0016-whisper-speech-to-text-service.md),
[0017](../decisions/0017-remote-access-home-wifi-only-for-now.md),
[0023](../decisions/0023-server-side-and-user-side-instrumentation.md),
[0026](../decisions/0026-alert-only-on-out-of-sight-failures.md),
[0032](../decisions/0032-docker-health-checks-every-60-seconds.md),
[0041](../decisions/0041-traefik-as-the-https-front-door.md),
[0043](../decisions/0043-whisper-only-through-traefik.md)
