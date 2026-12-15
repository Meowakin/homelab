# whisper

## What it does

Private speech-to-text for iPhone voice notes. The phone uploads a recording
and moves on; Whisper transcribes it in the background, and the notes repo's
hourly workflow collects the transcript. Full details: `stacks/whisper/README.md`.

## Where it runs

trixie, stack `stacks/whisper/` → `/opt/stacks/whisper/`, deployed by
`ansible/whisper.yml`. Image `homelab/whisper:local`, built on the host.
Host network, port 9000 on `whisper_bind_addr`, reachable from
`firewall_whisper_allowed_sources` (the home subnet).

| Path on trixie | What |
| --- | --- |
| `whisper_models_dir` | The converted model (mounted read-only) |
| `whisper_data_dir` | The inbox: `incoming/`, `pending/`, `ready/`, `failed/`, `archive/yyyy-MM/` (mode 700, uid 10001) |

## Configuration

- App: FastAPI + faster-whisper, `large-v3-turbo`, int8, CPU, one
  transcription at a time, 100 MB upload cap.
- Endpoints: `POST /v1/notes` (phone token), `GET /v1/notes/ready` and
  `POST /v1/notes/ack` (collector token), `POST /v1/audio/transcriptions`
  (phone token), `GET /healthz` (no token, numbers only).
- `vars.yml`: `whisper_default_prompt`, `whisper_language`,
  `whisper_beam_size`, `whisper_cpu_threads`, `whisper_otlp_endpoint`.
- Container: non-root, read-only filesystem, all capabilities dropped, 3 GB
  memory cap, offline (cannot download weights).
- First deploy converts the model with `scripts/convert-model.sh` in a
  throwaway container (needs about 6 GB free on `/home`).

## Secrets

`whisper_api_token` (the phone's) and `whisper_collector_token` (the notes
runner's), from 1Password, written to `/opt/stacks/whisper/secrets.env`
(mode 600). The collector token is also written for the
[github-runner](github-runner.md).

## Depends on

Docker on trixie, the [otel-collector](otel-collector.md) for telemetry.
Used by the iOS shortcut on home Wi-Fi, and the notes repo's "Collect
transcripts" workflow (started by [workflow-timers](workflow-timers.md)).

## Telemetry and health

**In Honeycomb**

- Traces in dataset `whisper`. Every request has FastAPI's own server span
  (route, status code, duration) with three operation children. Two routes
  add a child span of Whisper's own: `transcribe` (direct transcriptions)
  and `healthz` (about 43 `whisper.*` numbers: queue, inbox sizes, disk,
  counters). The upload, ready and ack routes have only FastAPI's spans. Each
  background transcription is a separate `transcribe_note` trace. The four
  steps of a voice note (upload, `transcribe_note`, ready, ack) are not
  linked yet.
- Resource: `service.name = whisper`, `service.version` = last commit to
  `stacks/whisper` (+ `-dirty`), `service.namespace = homelab`.
- Docker health check calls `/healthz` every 30 s; the result reaches the
  `metrics` dataset through the collector's `docker_stats`, with container
  CPU and memory.
- Board: **Whisper** ([honeycomb-boards](honeycomb-boards.md)).
- Never logs or sends note content.

**Only on trixie**

- The app's JSON log lines (`model_loaded`, `inbox_started`,
  `note_accepted`, `note_transcribed`, `note_failed`, `notes_archived`, and
  one line per direct transcription), with no trace ID. Docker's `local` log
  driver keeps the last 30 MB: `docker compose logs whisper` in the stack
  folder. Uvicorn's access log is off.

## Operating it

- Dashboard: `curl -s http://<whisper_bind_addr>:9000/healthz`.
- Retry a failed note: move its audio from `failed/` back to `pending/`.
- The archive is not pruned or backed up (#35).

## Decisions

[0008](../decisions/0008-host-network-and-nftables-instead-of-published-ports.md),
[0011](../decisions/0011-observability-conventions.md),
[0016](../decisions/0016-whisper-speech-to-text-service.md),
[0017](../decisions/0017-remote-access-home-wifi-only-for-now.md)
