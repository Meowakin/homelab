"""Whisper transcription service.

One endpoint, shaped like OpenAI's so clients only need to read `text`:

    POST /v1/audio/transcriptions   (multipart/form-data)
      file    the audio (.m4a, .wav, .mp3, ...; decoded by PyAV, no ffmpeg needed)
      prompt  optional vocabulary hint; WHISPER_DEFAULT_PROMPT is used when empty
    Header: Authorization: Bearer <WHISPER_API_TOKEN>
    -> 200 {"text": "..."}

    GET /healthz  -> 200 {"status": "ok", ...} once the model is loaded (no auth).
      Also the service's metrics: settings, uptime, counters since start, and
      file counts/sizes of every folder (numbers only). Each call is also one
      wide "healthz" span with all of that as attributes; Docker's health check
      calls it every 30 s, so Honeycomb gets a steady stream of snapshots.

Voice-note inbox (see notes.py), when WHISPER_DATA_DIR is set:

    POST /v1/notes          (multipart: file, name=yyyy-MM-dd_HHmmss, optional prompt)
      Header: Authorization: Bearer <WHISPER_API_TOKEN>      (the phone's token)
      -> 202 {"status": "accepted" | "duplicate", "name": ...} as soon as it's saved
    GET  /v1/notes/ready    -> {"notes": [{"name": ..., "text": ...}, ...]}
    POST /v1/notes/ack      JSON {"names": [...]} -> {"acked": [...]}
      Header: Authorization: Bearer <WHISPER_COLLECTOR_TOKEN> (the notes runner's token)

The model is loaded once at startup and requests are transcribed one at a time
(a lock), because a single transcription already uses every CPU core.

How the pieces fit (all in this one process; there is no separate model server):
  uvicorn         the web server: owns the port and turns raw HTTP into Python calls.
  FastAPI         the framework: routes each URL to a function below and parses the
                  upload, form fields and bearer token from the function signature.
  this file       the app logic: auth, upload, queueing, calling the model, logging.
  faster-whisper  runs the model; the heavy lifting is in CTranslate2's C++ code.

Design notes:
- Why the OpenAI shape: it was the simplest contract for the iOS shortcut (one
  multipart POST, read `text` back), it is a documented format that existing
  OpenAI clients can point at, and the backend can be swapped without touching
  the shortcut. The shape is a convenience; the bearer token is the security.
- Why FastAPI + uvicorn: FastAPI does the multipart parsing, validation and
  bearer-header handling in a few lines (plain Starlette, which it is built on,
  would need that written by hand), and runs plain `def` endpoints in a thread.
  uvicorn is the server FastAPI documents; one process is enough because the
  model only does one transcription at a time anyway. Alternatives considered:
  Flask (+ gunicorn), Starlette, a compiled Go/Rust wrapper around whisper.cpp
  (smaller image, fewer dependencies, but a new language and fiddly bindings),
  and whisper.cpp's own server (not OpenAI-shaped, no token check).
- Why faster-whisper: OpenAI's original weights on a faster inference engine,
  int8-quantized for CPU. This exact setup is what was measured against Apple's
  transcription before building this.
"""

import hmac
import json
import logging
import os
import shutil
import tempfile
import threading
import time
from contextlib import asynccontextmanager, nullcontext
from importlib.metadata import version

from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from faster_whisper import WhisperModel

from notes import Inbox

log = logging.getLogger("whisper")
logging.basicConfig(level=logging.INFO, format="%(message)s")


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or value == "":
        raise SystemExit(f"{name} must be set")
    return value


MODEL_DIR = env("WHISPER_MODEL_DIR", "/models/whisper-large-v3-turbo-ct2")
API_TOKEN = env("WHISPER_API_TOKEN")
DEFAULT_PROMPT = os.environ.get("WHISPER_DEFAULT_PROMPT", "").strip()
LANGUAGE = os.environ.get("WHISPER_LANGUAGE", "en").strip() or None  # empty = auto-detect
BEAM_SIZE = int(os.environ.get("WHISPER_BEAM_SIZE", "5"))
CPU_THREADS = int(os.environ.get("WHISPER_CPU_THREADS", "0"))  # 0 = all cores
VAD_FILTER = os.environ.get("WHISPER_VAD_FILTER", "false").lower() == "true"
MAX_UPLOAD_BYTES = int(os.environ.get("WHISPER_MAX_UPLOAD_MB", "100")) * 1024 * 1024
# This service's own version: the git commit it was deployed from (set by
# ansible/whisper.yml). Reported as service.version on every span and in /healthz.
VERSION = os.environ.get("WHISPER_VERSION", "").strip() or "unknown"

if len(API_TOKEN) < 32:
    raise SystemExit("WHISPER_API_TOKEN is too short (use at least 32 characters)")

# The voice-note inbox is optional. It needs a writable data folder and its own
# token for the collector, separate from the phone's: a leaked phone token can
# upload notes but can't read anyone's transcripts.
DATA_DIR = os.environ.get("WHISPER_DATA_DIR", "").strip()
COLLECTOR_TOKEN = os.environ.get("WHISPER_COLLECTOR_TOKEN", "")
if DATA_DIR and len(COLLECTOR_TOKEN) < 32:
    raise SystemExit("WHISPER_COLLECTOR_TOKEN must be set (32+ characters) when WHISPER_DATA_DIR is")
if DATA_DIR and hmac.compare_digest(COLLECTOR_TOKEN, API_TOKEN):
    raise SystemExit("WHISPER_COLLECTOR_TOKEN must differ from WHISPER_API_TOKEN")


# --- Optional telemetry -------------------------------------------------------
# With OTEL_EXPORTER_OTLP_ENDPOINT set (e.g. http://192.168.150.8:4318), each
# request becomes one span sent to the OTel collector. The SDK reads the
# endpoint, OTEL_SERVICE_NAME and OTEL_RESOURCE_ATTRIBUTES (service.namespace)
# from the environment itself. service.version is added here. Both are resource
# attributes, so every span carries them without setting them per span.
tracer = None
if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import SERVICE_VERSION, Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({SERVICE_VERSION: VERSION}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    tracer = trace.get_tracer("whisper")


def span(name: str):
    return tracer.start_as_current_span(name) if tracer else nullcontext()


# --- Model --------------------------------------------------------------------
model: WhisperModel | None = None
model_lock = threading.Lock()
inbox: Inbox | None = None

# Counters since the process started, reported by /healthz. They reset on a
# restart; uptime_seconds next to them says how long they cover. (Honeycomb
# keeps the history, so nothing needs storing here.)
STARTED_AT = time.time()
counters_lock = threading.Lock()
counters = {
    "transcriptions": 0,        # successful, direct endpoint and inbox together
    "transcription_errors": 0,  # audio that couldn't be decoded or transcribed
    "audio_seconds": 0.0,       # length of all audio transcribed
    "busy_seconds": 0.0,        # time the model spent working
    "uploads_accepted": 0,
    "uploads_duplicate": 0,
    "uploads_rejected": 0,      # bad name or too large
    "notes_acked": 0,
}
facts: dict = {}  # fixed at startup: versions, model size, load time


def count(**changes) -> None:
    with counters_lock:
        for key, value in changes.items():
            counters[key] += value


def dir_size(path: str) -> int:
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, files in os.walk(path) for f in files)


def run_whisper(path: str, prompt: str) -> dict:
    """Transcribe one audio file. Shared by the direct endpoint and the inbox
    worker; the lock makes them take turns, since one transcription already
    uses every core."""
    started = time.monotonic()
    with model_lock:
        waited = time.monotonic() - started
        try:
            segments, info = model.transcribe(
                path,
                language=LANGUAGE,
                beam_size=BEAM_SIZE,
                initial_prompt=prompt.strip() or DEFAULT_PROMPT or None,
                vad_filter=VAD_FILTER,
            )
            # segments is a generator: the work happens while joining.
            text = " ".join(seg.text.strip() for seg in segments).strip()
        except Exception:
            count(transcription_errors=1, busy_seconds=time.monotonic() - started - waited)
            raise
    count(transcriptions=1, audio_seconds=info.duration,
          busy_seconds=time.monotonic() - started - waited)
    return {"text": text, "audio_seconds": round(info.duration, 2), "queue_seconds": round(waited, 2)}


@asynccontextmanager
async def lifespan(_: FastAPI):
    global model
    started = time.monotonic()
    model = WhisperModel(
        MODEL_DIR,
        device="cpu",
        compute_type="int8",
        cpu_threads=CPU_THREADS,
        local_files_only=True,  # never download: the weights are mounted in
    )
    facts.update({
        "model_name": os.path.basename(MODEL_DIR.rstrip("/")),
        "model_bytes": dir_size(MODEL_DIR),
        "model_load_seconds": round(time.monotonic() - started, 1),
        "faster_whisper_version": version("faster-whisper"),
        "ctranslate2_version": version("ctranslate2"),
        "av_version": version("av"),
    })
    log.info(json.dumps({"event": "model_loaded", "model_dir": MODEL_DIR,
                         "seconds": facts["model_load_seconds"]}))
    if DATA_DIR:
        global inbox
        inbox = Inbox(DATA_DIR, run_whisper, MAX_UPLOAD_BYTES, span)
        inbox.start()  # also picks up anything left pending before a restart
        log.info(json.dumps({"event": "inbox_started", **inbox.counts()}))
    yield


app = FastAPI(title="whisper", lifespan=lifespan, docs_url=None, redoc_url=None)
# Reads "Authorization: Bearer <token>", the same header OpenAI's API uses, so
# OpenAI clients work unchanged. auto_error=False lets require_token send the 401.
bearer = HTTPBearer(auto_error=False)


def _check(creds: HTTPAuthorizationCredentials | None, expected: str) -> None:
    # compare_digest takes the same time whether the first or last character
    # differs, so the token can't be guessed one character at a time.
    if creds is None or not hmac.compare_digest(creds.credentials.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Missing or wrong bearer token",
                            headers={"WWW-Authenticate": "Bearer"})


def require_token(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
    _check(creds, API_TOKEN)


def require_collector(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
    _check(creds, COLLECTOR_TOKEN)


def require_inbox() -> Inbox:
    if inbox is None:
        raise HTTPException(status_code=404, detail="The voice-note inbox is not enabled")
    return inbox


# "healthz": the trailing z is a Google/Kubernetes convention for endpoints meant
# for machines (health checks), so it can't clash with a real app route.
@app.get("/healthz")
def healthz():
    if model is None:
        raise HTTPException(status_code=503, detail="Model is loading")
    # Numbers and settings only: no note names or text, and never a token.
    with counters_lock:
        since_start = {k: round(v, 1) if isinstance(v, float) else v for k, v in counters.items()}
    body = {
        "status": "ok",
        "version": VERSION,
        "uptime_seconds": round(time.time() - STARTED_AT),
        "busy": model_lock.locked(),  # transcribing right now?
        "model": {
            **facts,
            "compute_type": "int8",
            "cpu_threads": CPU_THREADS or os.cpu_count(),
            "beam_size": BEAM_SIZE,
            "language": LANGUAGE or "auto",
            "vad_filter": VAD_FILTER,
            "default_prompt_chars": len(DEFAULT_PROMPT),
            "max_upload_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
        },
        "since_start": since_start,
    }
    if inbox:
        stats = inbox.stats()
        body["notes"] = stats.pop("notes")  # kept at the top: the quick glance
        body["inbox"] = stats
        disk = shutil.disk_usage(DATA_DIR)
        body["inbox"]["disk_free_bytes"] = disk.free
        body["inbox"]["disk_total_bytes"] = disk.total
    # The same snapshot as one wide event: every number becomes a span
    # attribute (whisper.inbox.archive.bytes, whisper.since_start.transcriptions,
    # ...), so Honeycomb can graph any of them over time.
    with span("healthz") as s:
        if s is not None:
            for key, value in flatten(body).items():
                # Skip "status": it's always "ok" here, and whisper.status is
                # already the HTTP code (a number) on transcribe spans. One
                # column with two types breaks it in Honeycomb.
                if key != "status":
                    s.set_attribute(f"whisper.{key}", value)
    return body


def flatten(d: dict, prefix: str = "") -> dict:
    """{"inbox": {"ready": {"files": 2}}} -> {"inbox.ready.files": 2}"""
    out = {}
    for key, value in d.items():
        if isinstance(value, dict):
            out.update(flatten(value, f"{prefix}{key}."))
        else:
            out[f"{prefix}{key}"] = value
    return out


# A plain `def` endpoint: FastAPI runs it in a worker thread, so the slow,
# CPU-bound transcription doesn't block the server from answering /healthz.
@app.post("/v1/audio/transcriptions", dependencies=[Depends(require_token)])
def transcribe(
    file: UploadFile = File(...),
    prompt: str = Form(""),
    # Sent by OpenAI clients; accepted and ignored (there is only one model).
    model_name: str = Form("", alias="model"),
):
    started = time.monotonic()
    result = {"event": "transcription", "upload_name": file.filename}
    with span("transcribe") as s, tempfile.NamedTemporaryFile(suffix=".audio") as tmp:
        # Copy the upload to disk with a size cap; PyAV decodes from the file.
        copied = 0
        while chunk := file.file.read(1024 * 1024):
            copied += len(chunk)
            if copied > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="File too large")
            tmp.write(chunk)
        tmp.flush()

        try:
            out = run_whisper(tmp.name, prompt)
            text = out["text"]
        except Exception as exc:  # undecodable audio, mostly
            log.info(json.dumps({**result, "status": 400, "error": type(exc).__name__}))
            raise HTTPException(status_code=400, detail="Could not decode or transcribe the audio") from exc

        result.update({
            "status": 200,
            "bytes": copied,
            "audio_seconds": out["audio_seconds"],
            "queue_seconds": out["queue_seconds"],
            "seconds": round(time.monotonic() - started, 2),
            "custom_prompt": bool(prompt.strip()),
            "chars": len(text),
        })
        if s is not None:
            for key, value in result.items():
                if key != "event" and value is not None:
                    s.set_attribute(f"whisper.{key}", value)
    # The transcript itself is never logged or sent as telemetry.
    log.info(json.dumps(result))
    return {"text": text}


# --- Voice-note inbox endpoints (notes.py does the work) ---------------------

# Returns as soon as the upload is safely on disk; transcription happens later.
@app.post("/v1/notes", status_code=202, dependencies=[Depends(require_token)])
def upload_note(
    file: UploadFile = File(...),
    name: str = Form(...),
    prompt: str = Form(""),
    box: Inbox = Depends(require_inbox),
):
    try:
        status = box.accept(name.strip(), file.filename, file.file, prompt)
    except ValueError as exc:
        count(uploads_rejected=1)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except OverflowError as exc:
        count(uploads_rejected=1)
        raise HTTPException(status_code=413, detail="File too large") from exc
    count(**{f"uploads_{status}": 1})
    return {"status": status, "name": name.strip()}


@app.get("/v1/notes/ready", dependencies=[Depends(require_collector)])
def ready_notes(box: Inbox = Depends(require_inbox)):
    return {"notes": box.ready()}


@app.post("/v1/notes/ack", dependencies=[Depends(require_collector)])
def ack_notes(names: list[str] = Body(..., embed=True), box: Inbox = Depends(require_inbox)):
    acked = box.ack(names)
    count(notes_acked=len(acked))
    return {"acked": acked}
