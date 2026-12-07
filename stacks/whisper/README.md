# whisper

A private speech-to-text service for iPhone voice notes. It runs OpenAI's
Whisper **large-v3-turbo** model with [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
(CTranslate2, int8, CPU only) behind a tiny HTTP API shaped like OpenAI's, so
the iOS shortcut only has to read one field, `text`. Tracked on the Notes side
as Meowakin/notes#7.

## How it fits together

```
iPhone shortcut "Git Note v2"
  │  POST /v1/audio/transcriptions   (multipart: file=<.wav or .m4a>, optional prompt)
  │  Authorization: Bearer <token>
  ▼
nftables: allowed from the home subnet only (firewall_whisper_allowed_sources)
  ▼
trixie 192.168.150.8:9000 ── whisper container (host network)
                                            │ FastAPI (app/main.py)
                                            │  1. checks the bearer token
                                            │  2. saves the upload to /tmp (100 MB cap)
                                            │  3. faster-whisper decodes the audio and transcribes
                                            │     with the default vocabulary prompt
                                            │  4. returns {"text": "..."}
                                            │
                                            ├── reads the model from /home/whisper/models (read-only)
                                            └── one span per request ──▶ OTel collector :4318 ──▶ Honeycomb
  ◀── {"text": "..."}  (on timeout or any error the shortcut falls back to Apple's transcription)
```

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
- **Privacy.** Transcripts are returned and forgotten: not stored, not logged,
  not sent as telemetry. Logs and spans hold only sizes and timings.

## Secrets

One secret, `vault_whisper_api_token`, stored in the Ansible Vault like the
Honeycomb key. Ansible writes it to `/opt/stacks/whisper/secrets.env` (mode 600). The
non-secret settings go to `.env` beside it, which Compose reads automatically. The
same token goes into the iOS shortcut. It never goes in chat, git (unencrypted)
or a command line.

## Deploy (first time)

Run these in the dev container's terminal (the only place Ansible runs; see
the main README), after the Vault setup there is in place.

1. **Make a token and put it in the vault.** Generate it locally and paste it
   straight into the vault editor:
   ```
   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
   ansible-vault edit ansible/inventories/home/group_vars/all/vault.yml
   ```
   Add the line `vault_whisper_api_token: "<the token>"`, save and close the
   editor tab (Ansible re-encrypts the file then), and also save
   the token in your password manager (you'll need it for the shortcut).
   Commit the still-encrypted `vault.yml`.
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
shows one JSON line per request with `audio_seconds` and `seconds`. In
Honeycomb, look for service `whisper`, span `transcribe`.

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
| `whisper_otlp_endpoint` | the local collector | Empty string turns telemetry off |
| `firewall_whisper_allowed_sources` | `192.168.150.0/24` | Who may connect to port 9000. The whole home subnet, because the iPhone's Wi-Fi address changes; the token keeps other devices out. `[]` = only the mini-PC itself |

Change one, rerun the playbook, and the container is recreated.

## For the Notes project (shortcut contract)

- **URL:** `http://192.168.150.8:9000/v1/audio/transcriptions` (home Wi-Fi
  only for now; see remote access below)
- **Method:** POST, `multipart/form-data`, field `file` = the recording. Optional
  field `prompt` overrides the default vocabulary prompt.
- **Auth:** header `Authorization: Bearer <token>`.
- **Success:** HTTP 200, JSON `{"text": "single plain-text string"}`.
- **Fallback:** treat anything else (no connection, timeout, 401, 400, 413,
  5xx) as "use Apple Transcribe Audio". A 20-second timeout on the request is
  a sensible limit.
- **Audio format:** anything common works; the service decodes it with PyAV.
  "Git Note v2" records with Record Audio at **Very High** quality, which saves
  uncompressed `.wav`: roughly 5.5 MB per minute (mono) to 11 MB per minute
  (stereo). **Normal** quality saves compressed `.m4a` at about 1 MB per minute.
  Whisper resamples everything to 16 kHz mono before transcribing, so Very High
  doesn't improve the transcript. It only makes uploads and the iCloud copy
  bigger. Either works.
- **Limits:** 100 MB per file (about 9 minutes of stereo Very High `.wav`,
  much longer as `.m4a`); one transcription at a time.

## Networking and remote access

The container uses the host's network and listens on `whisper_bind_addr:9000`
directly, instead of a Docker-published port. Docker-published ports skip the
host firewall, so this way nftables (`ansible/hardening.yml`) decides who can
connect, the same as for the OTel collector. That also lets Whisper send its
telemetry straight to the collector on the same host.

**Decision (2026-12-07): home Wi-Fi only for now.** Away from home, the
shortcut falls back to Apple's transcription. Options for later:

| Option | Cost | New moving parts | Exposure |
| --- | --- | --- | --- |
| Tailscale | Free (personal plan) | Tailscale on the mini-PC and the iPhone, a Tailscale account | Only your own devices; no open ports |
| Plain WireGuard | Free | A router port forward, keys you manage, a dynamic-DNS name if your IP changes | One UDP port open to the internet |
| Cloudflare Tunnel | Free | `cloudflared` container, a domain on Cloudflare | Public internet URL; conflicts with principle 4 |

Plain WireGuard is pinned for a fuller write-up before deciding.
