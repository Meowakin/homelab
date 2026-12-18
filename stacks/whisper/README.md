# whisper

A private speech-to-text service for iPhone voice notes. It runs OpenAI's
Whisper **large-v3-turbo** model with [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
(CTranslate2, int8, CPU only) behind a tiny HTTP API shaped like OpenAI's, so
the iOS shortcut only has to read one field, `text`. Tracked on the Notes side
as Meowakin/notes#7.

## How it fits together

Voice notes use the **inbox**: the phone uploads and moves on, and the
transcript reaches GitHub within the hour.

```
iPhone shortcut "Git Note v2"
  │  POST /v1/notes   (multipart: file=<recording>, name=yyyy-MM-dd_HHmmss)
  │  Authorization: Bearer <phone token>
  ▼                                         nftables: home subnet only
trixie 192.168.150.8:9000 ── whisper container (host network)
  │  1. checks the token, saves the recording to /home/whisper/inbox/pending
  │  2. answers 202 Accepted (under a second; the phone is done)
  │  3. background worker transcribes the queue one note at a time
  │     → inbox/ready/<name>.txt (+ <name>.json: model, confidence, timings)
  ▼
notes repo workflow "Collect transcripts" (hourly, on trixie's runner)
  │  GET  /v1/notes/ready   (collector token, from ~/.config on trixie)
  │  writes voice-notes/<name>.md, commits, pushes
  │  POST /v1/notes/ack     → Whisper moves audio + transcript + facts to inbox/archive/
  ▼
nightly "Consolidate notes" merges and tags them, as before
```

The direct endpoint is still there for tests, the backfill and anything else
that wants a transcript straight back:
`POST /v1/audio/transcriptions` (OpenAI-shaped, phone token) → `{"text": ...}`.

Each request and each background transcription is one wide span in
Honeycomb (service `whisper`); see [Telemetry](#telemetry).

Why each piece is the way it is:

- **OpenAI-shaped API.** It was the simplest contract for the iOS shortcut:
  one multipart POST, then read `text` from the JSON. It's also a documented
  format, so existing OpenAI clients can point here, and the backend can be
  swapped without changing the shortcut. The shape is a convenience; the bearer
  token is the security (it happens to use the same header OpenAI does).
- **FastAPI on uvicorn.** uvicorn is the web server (the port, raw HTTP);
  FastAPI routes requests and parses the upload, form fields and token from the
  function signature. Plain Starlette (what FastAPI is built on) or Flask would
  work but need more hand-written parsing; a Go/Rust wrapper around whisper.cpp
  would give a smaller image with fewer dependencies, at the cost of a new
  language and C bindings. The model runs inside the same process, not as a
  separate server.
- **`/healthz`.** The trailing z is a Google/Kubernetes convention for endpoints
  meant for machines, so they don't clash with real routes.
- **Own small app instead of a ready-made server image.** The app is about 200
  lines (`app/main.py`) you can read end to end. Pre-built Whisper servers
  usually download models from third-party mirrors on first start, which is the
  thing we want to avoid.
- **Weights are not in the image.** The image holds code only. The model lives
  in `/home/whisper/models/` on the host (`/home` is the big partition on trixie;
  the stack's small files stay in `/opt/stacks/whisper/`) and is mounted read-only, so
  rebuilding the image never re-downloads 1.6 GB, and the container runs with
  `HF_HUB_OFFLINE=1` and `local_files_only=True` so it *cannot* fetch weights.
- **Weights from OpenAI, converted locally.** Ansible runs
  `scripts/convert-model.sh` on the mini-PC the first time. It starts a
  throwaway `python:3.13-slim` container, installs the converter
  (`ctranslate2` + `transformers` + CPU-only `torch`), downloads
  `openai/whisper-large-v3-turbo` **pinned to commit `41f01f3f…`**, converts it
  to int8, and writes `SOURCE.txt` next to the model recording exactly what was
  used. The container is then deleted, so none of that tooling stays on the
  host. Converting into a temp folder and renaming at the end means a failed
  run never looks finished.
- **One request at a time.** A single transcription already uses every core,
  so requests queue behind a lock instead of fighting for CPU. The log line
  shows `queue_seconds` if that ever matters.
- **Least privilege container.** Runs as a non-root user, read-only
  filesystem except a 256 MB `/tmp`, all Linux capabilities dropped, 3 GB memory
  cap.
- **Upload and forget, but never lose a note.** The `202` is only sent once
  the recording is fully written and synced to disk, and files move between
  `pending/`, `ready/` and `failed/` by rename, which is atomic. After a crash
  or reboot the worker carries on with whatever is still pending. A note only
  leaves `ready/` after the notes repo has pushed it and acknowledged it.
  Re-sending the same name is answered with `"duplicate"`, not a second note.
- **Two tokens.** The phone's token can upload and transcribe. The collector
  token, which lives only on trixie (`~github-runner/.config/whisper-collector.env`),
  can read and acknowledge transcripts. A leaked phone token can't be used to
  read your notes.
- **Who commits to GitHub.** The notes repo's own hourly workflow, running on
  trixie's runner with GitHub's built-in per-run token. Whisper holds no GitHub
  credential, and the phone no longer needs one.
- **Keep the recordings.** Collected notes move to
  `archive/yyyy-MM/<name>.m4a` plus `<name>.txt` (the transcript as committed)
  instead of being deleted. That lets you re-run a note without the phone, and
  builds a ready-made test set if you ever compare another transcription
  engine. At about 1 MB per minute of Normal-quality audio this grows slowly;
  nothing prunes it, so delete old months by hand if you ever need the space.
  The archive lives only on trixie's disk and isn't backed up anywhere.
- **Privacy.** The inbox and archive are in a folder only the container's user
  can read (mode 700). They're never logged or sent as
  telemetry. Logs and spans hold only names, sizes and timings.

## Secrets

Two secrets in 1Password's Homelab vault (see the main README, "Secrets"),
both 32+ random characters and different from each other:

- `whisper_api_token`: the **phone's** token. It goes into the iOS
  shortcut too.
- `whisper_collector_token`: the **notes runner's** token. Ansible writes
  it to `~github-runner/.config/whisper-collector.env` (mode 600) for the
  "Collect transcripts" workflow. You never type it anywhere else.

Ansible writes both to `/opt/stacks/whisper/secrets.env` (mode 600). The
non-secret settings go to `.env` beside it, which Compose reads automatically.
Neither token goes in chat, git or a command line.

## Deploy (first time)

Run these in the dev container's terminal (the only place Ansible runs; see
the main README), after the 1Password setup there is in place.

1. **Make two tokens and put them in 1Password.** In the Homelab vault,
   create two Password items, `whisper_api_token` and
   `whisper_collector_token`, and use 1Password's generator for each (32+
   characters, letters and digits). The phone's token also goes into the
   iOS shortcut, so you can copy it from 1Password there.
2. **Dry run:** `ansible-playbook ansible/whisper.yml --check --diff`
3. **Deploy:** `ansible-playbook ansible/whisper.yml`
   The first run converts the model, which downloads about 1.6 GB of weights
   plus about 1 GB of tooling and needs ~4 GB of free RAM; expect 10 to 30
   minutes. The play waits until `/healthz` answers.

   **Disk:** everything big lands on `/home`: Docker's storage (moved there
   in `docker.yml`) and the model folder. The first run needs about 6 GB free
   there at its peak; afterwards Whisper keeps about 2.3 GB (the 0.8 GB model
   and a CPU-only image with no CUDA libraries). The converter container,
   torch and the download are deleted when conversion finishes. The play
   checks free space on `/home` first and stops with a clear message if there
   isn't enough.
4. **Run it again.** The second run should report no changes (idempotent).
   `site.yml` also includes this playbook, so a full rebuild deploys it too.

## Test it

From your PC or the mini-PC, with a short recording copied over from the phone (any common
audio format works; the examples call it `test.m4a`):

```
read -rs WHISPER_TOKEN && export WHISPER_TOKEN    # paste the token; nothing is echoed
stacks/whisper/scripts/transcribe.sh test.m4a 192.168.150.8:9000
```

Expected: `{"text":"..."}` and a line like `HTTP 200 in 7.4s` for a ~20 s note.
Without the token you get `HTTP 401`. On Windows PowerShell:

```
$t = Read-Host -AsSecureString "token"
$h = "Authorization: Bearer " + [Net.NetworkCredential]::new('', $t).Password
curl.exe -sS -H $h -F "file=@test.m4a" http://192.168.150.8:9000/v1/audio/transcriptions
```

Watch it work: `ssh trixie 'cd /opt/stacks/whisper && sudo docker compose logs -f'`
shows one JSON line per request with `audio_seconds` and `transcribe_seconds`. In
Honeycomb, look for service `whisper`, span `POST /v1/audio/transcriptions`. Every span carries
`service.version`: the git commit of the last change to `stacks/whisper` that
was deployed, with `-dirty` if it was deployed with uncommitted changes (see
the convention in the main README). `/healthz` reports the same as `version`.

## Configuration

Non-secret settings live in `ansible/inventories/home/group_vars/all/vars.yml`.
The host's address and model folder (`whisper_bind_addr`, `whisper_models_dir`)
are per-host values in `inventory.yml`. The port, 9000, is fixed in
`whisper.yml` and in the firewall rule in `hardening.yml`.

| Variable | Default | Notes |
| --- | --- | --- |
| `whisper_default_prompt` | homelab vocabulary | Used when a request sends no `prompt`. Spell names the way you want them back |
| `whisper_language` | `en` | Empty = auto-detect (slower, can guess wrong on short notes) |
| `whisper_beam_size` | `5` | `1` is faster, `5` slightly more accurate |
| `whisper_cpu_threads` | `0` | `0` = all cores |
| `whisper_backlog_stuck_seconds` | `900` | `/healthz` answers 503 (unhealthy) once the oldest pending note has waited this long |
| `whisper_otlp_endpoint` | the local collector | Empty string turns telemetry off |
| `firewall_whisper_allowed_sources` | `192.168.150.0/24` | Who may connect to port 9000. The whole home subnet, because the iPhone's Wi-Fi address changes; the token keeps other devices out. `[]` = only the mini-PC itself |

Change one, rerun the playbook, and the container is recreated.

## For the Notes project (shortcut contract)

**Voice notes (the inbox):**
- **URL:** `http://192.168.150.8:9000/v1/notes` (home Wi-Fi only for now; see
  remote access below)
- **Method:** POST, `multipart/form-data`, fields `file` = the recording and
  `name` = its `yyyy-MM-dd_HHmmss` timestamp (the note's filename, from when it
  was recorded). Optional `prompt` overrides the default vocabulary prompt.
- **Auth:** header `Authorization: Bearer <phone token>`.
- **Success:** HTTP 202, `{"status": "accepted" | "duplicate", "name": ...}`.
  "duplicate" means that name was already received; nothing more to do.
- **Errors:** 401 wrong token, 422 bad or missing `name`, 413 too large. If the
  phone can't connect at all, the recording is still in iCloud and can be sent
  later.
- **Where it ends up:** `voice-notes/<name>.md` in the notes repo within the
  hour (the "Collect transcripts" workflow), then the monthly file overnight.

**Collecting (the notes repo's side):** `GET /v1/notes/ready` (collector
token) answers `{"notes": [{"name", "text", "stt_model", "stt_confidence",
"audio_seconds", "queue_seconds"}, ...]}`. The four extra fields use the
notes repo's own field names, so it can store them on the note as they are.
Each is left out when unknown: notes transcribed before this was added have
none, and a recording with no speech has no `stt_confidence`.
`queue_seconds` is the whole wait, from upload to the start of
transcription.

**`stt_confidence`, from 0 to 1:** while decoding, Whisper gives every token
it writes a probability. faster-whisper reports the average log probability
of each segment (`avg_logprob`); the service averages those across the
recording, weighted by each segment's token count, and turns the result back
into a probability: roughly the probability of a typical token. Clear speech
should score high; mumbling, noise and unfamiliar names pull it down, so a
low value flags a note worth re-reading. It is not accuracy: a confidently
misheard word still scores high. Telemetry also gets
`whisper.lowest_segment_confidence`, the weakest segment alone, so one
misheard sentence in a long note shows up there.

**Both endpoints:**
- **Audio format:** anything common works; the service decodes it with PyAV.
  Record Audio at **Very High** quality saves uncompressed `.wav`: roughly
  5.5 MB per minute (mono) to 11 MB per minute (stereo). **Normal** saves
  compressed `.m4a` at about 1 MB per minute. Whisper resamples everything to
  16 kHz mono before transcribing, so Very High doesn't improve the transcript;
  it only makes uploads and the iCloud copy bigger. Either works.
- **Limits:** 100 MB per file (about 9 minutes of stereo Very High `.wav`,
  much longer as `.m4a`); one transcription at a time.

**Checking on the service:** `curl -s http://192.168.150.8:9000/healthz | python3 -m json.tool`
is the service's dashboard. Besides `"status": "ok"` (or `"unhealthy"`, see
below) it shows how many notes
are pending, ready and failed; file counts and sizes for every inbox folder
and the archive; how long the oldest pending note has waited; free disk space;
the model's settings and versions; and counters since the last restart
(transcriptions, errors, minutes of audio, uploads, duplicates, collected
notes). Numbers only: no note names or text, because it needs no token.
Each call is also one wide `GET /healthz` span in Honeycomb with every value as a
`whisper.*` attribute. Docker's health check calls it every 60 seconds, so
that's a snapshot every minute (about 43,000 events a month, well inside
Honeycomb's free 20 million), and you can graph any of them over time, for
example `MAX(whisper.inbox.archive.bytes)` or `MAX(whisper.inbox.pending.oldest_seconds)`. Failed recordings (for
example a corrupt file) stay in `/home/whisper/inbox/failed/` with a `.error`
file explaining why; move the audio back into `pending/` to retry, or delete
both files once you've looked.
Collected recordings are in `/home/whisper/inbox/archive/yyyy-MM/`
(`sudo ls` it; the folder belongs to the container's user).

**Unhealthy means a person is needed.** `/healthz` answers **503** with
`"status": "unhealthy"` and a `problems` list when:

- `failed_notes`: a note is in `failed/`. It stays unhealthy until the note is
  retried or removed, so a failure can't be missed.
- `backlog_stuck`: the oldest note in `pending/` has waited longer than
  `whisper_backlog_stuck_seconds` (15 minutes). A note takes seconds, so the
  worker is stuck: `docker compose restart` usually clears it, and the logs
  say why.

The service keeps working while unhealthy. Docker marks the container
unhealthy after three failed checks (about 90 seconds), and Honeycomb's
container-health trigger alerts on that. `ansible/whisper.yml` reports the
problems at the end of a deploy instead of failing.

## Telemetry

Spans go to the OTel collector on trixie (`whisper_otlp_endpoint`), then to
Honeycomb, dataset `whisper`. This is the **server side** of the voice-note
journey; callers such as the notes repo instrument their own side and join it
with a `traceparent` header and shared IDs
([decision 0023](../../docs/decisions/0023-server-side-and-user-side-instrumentation.md)).

**One wide span per request.** FastAPI (0.165+) traces every request itself:
a server span named after the route (`POST /v1/notes`, `GET /healthz`) with
`http.route`, `http.response.status_code` and the duration, and small child
spans for the token check, the endpoint and serialization. Whisper writes its
own `whisper.*` fields onto that request span (`main.py`, `request_span()`),
so one row in Honeycomb has the route, status, duration and Whisper's details.
A `traceparent` header from the caller is picked up automatically, so a
caller's trace continues into Whisper's.

| Span | Whisper's fields |
| --- | --- |
| `GET /healthz` (every 60 s) | The whole `/healthz` body flattened: `whisper.notes.*`, `whisper.inbox.*`, `whisper.since_start.*`, `whisper.model.*`, `whisper.health.status`, `whisper.problems` |
| `POST /v1/notes` (upload) | `whisper.note.name`, `whisper.upload.result` (accepted, duplicate, rejected), `whisper.upload.reject_reason`, `whisper.upload.bytes`, `whisper.upload.format`, `whisper.custom_prompt` |
| `transcribe_note` (background, its own trace) | `whisper.note.name`, `whisper.note.wait_seconds` (upload to start), `whisper.note.bytes`, `whisper.note.format`, `whisper.custom_prompt`, `whisper.queue_seconds` (waiting for the model), `whisper.transcribe_seconds`, `whisper.audio_seconds`, `whisper.language`, `whisper.chars`, `whisper.segments`, `whisper.confidence` and `whisper.lowest_segment_confidence` (left out when there was no speech), `whisper.note_status` (ready, failed). A span link points back to the upload request |
| `GET /v1/notes/ready` | `whisper.notes.count`, `whisper.note.names` |
| `POST /v1/notes/ack` | `whisper.ack.requested`, `whisper.ack.acked`, `whisper.note.names`, `whisper.ack.since_upload_{max,sum}_seconds`, `whisper.ack.since_ready_{max,sum}_seconds` |
| `POST /v1/audio/transcriptions` | `whisper.upload_name`, `whisper.format`, `whisper.bytes`, `whisper.custom_prompt`, and the same transcription numbers as `transcribe_note` |
| Any route with a token | `whisper.auth.credential` (phone or collector) and `whisper.auth.result` (ok, missing, wrong). Never the token |

**Following one note.** `whisper.note.name` (the recording's
`yyyy-MM-dd_HHmmss` name) is on the upload, the transcription, and in the
`whisper.note.names` list of the collection and ack spans. It is the same
value as the `recording` field of the note in the notes repo, so it joins a
note in git to its traces. Filter `whisper.note.name = <name>` for the upload
and transcription, and `whisper.note.names contains <name>` for the rest.

**Errors.** A failed transcription sets the span status to ERROR and
`error.type` to the exception class (never its message), on both
`transcribe_note` and the direct endpoint, even though the direct endpoint
answers 400. An unhealthy `/healthz` answers 503, which FastAPI marks as an
error too.

**Never in telemetry:** tokens, prompts, transcripts. Note names are
timestamps and are recorded; an upload's `name` is only recorded once it is
valid.

**Not in Honeycomb:** the JSON log lines (one per request or note) stay in
Docker's log on trixie (`docker compose logs`). They carry no trace ID.

## Networking and remote access

The container uses the host's network and listens on `whisper_bind_addr:9000`
directly, instead of a Docker-published port. Docker-published ports skip the
host firewall, so this way nftables (`ansible/hardening.yml`) decides who can
connect, the same as for the OTel collector. That also lets Whisper send its
telemetry straight to the collector on the same host.

**Decision (2026-12-07): home Wi-Fi only for now.** Away from home the
shortcut can't reach trixie, so the recording is only saved to iCloud and has
to be sent once you're back (the catch-up/backfill script is the planned tool
for that). Options for later:

| Option | Cost | New moving parts | Exposure |
| --- | --- | --- | --- |
| Tailscale | Free (personal plan) | Tailscale on the mini-PC and the iPhone, a Tailscale account | Only your own devices; no open ports |
| Plain WireGuard | Free | A router port forward, keys you manage, a dynamic-DNS name if your IP changes | One UDP port open to the internet |
| Cloudflare Tunnel | Free | `cloudflared` container, a domain on Cloudflare | Public internet URL; conflicts with principle 4 |

Plain WireGuard is pinned for a fuller write-up before deciding.
