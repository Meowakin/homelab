"""Whisper transcription service.

One endpoint, shaped like OpenAI's so clients only need to read `text`:

    POST /v1/audio/transcriptions   (multipart/form-data)
      file    the audio (.m4a, .wav, .mp3, ...; decoded by PyAV, no ffmpeg needed)
      prompt  optional vocabulary hint; WHISPER_DEFAULT_PROMPT is used when empty
    Header: Authorization: Bearer <WHISPER_API_TOKEN>
    -> 200 {"text": "..."}

    GET /healthz  -> 200 {"status": "ok", ...} once the model is loaded (no auth).
      Also the service's metrics: settings, uptime, counters since start, and
      file counts/sizes of every folder (numbers only). Each call's span
      ("GET /healthz") carries all of that as attributes; Docker's health check
      calls it every 30 s, so Honeycomb gets a steady stream of snapshots.
      -> 503 {"status": "unhealthy", "problems": [...]} when a note failed or
      the backlog is stuck, so Docker marks the container unhealthy.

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
import math
import os
import shutil
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from contextvars import ContextVar
from importlib.metadata import version

from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from faster_whisper import WhisperModel
from opentelemetry import propagate, trace
from opentelemetry.trace import Status, StatusCode

from notes import NAME_RE, Inbox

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
# /healthz answers 503 (unhealthy) once the oldest note has waited this long
# for transcription. A note takes seconds, so 15 minutes means a stuck worker.
BACKLOG_STUCK_SECONDS = int(os.environ.get("WHISPER_BACKLOG_STUCK_SECONDS", "900"))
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
# With OTEL_EXPORTER_OTLP_ENDPOINT set (e.g. http://192.168.150.8:4318), spans go
# to the OTel collector. The SDK reads the endpoint, OTEL_SERVICE_NAME and
# OTEL_RESOURCE_ATTRIBUTES (service.namespace) from the environment itself.
# service.version is added here. Both are resource attributes, so every span
# carries them without setting them per span.
#
# Without the endpoint no provider is set, and the OpenTelemetry API hands out
# spans that do nothing: the code below can set attributes unconditionally.
#
# Where Whisper's fields go: FastAPI (0.165+) traces every request itself once
# a tracer provider exists. Its request span ("POST /v1/notes", "GET /healthz")
# has the route, status code and duration, so Whisper writes its own whisper.*
# fields onto that same span: one wide row per request in Honeycomb, instead of
# the HTTP facts on one span and Whisper's on a child. FastAPI's smaller
# operation spans (token check, endpoint, serialization) stay as children for
# the waterfall. Background transcriptions (notes.py) are their own root span.
if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import SERVICE_VERSION, Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({SERVICE_VERSION: VERSION}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
tracer = trace.get_tracer("whisper")

# The current request's span, as FastAPI started it. Inside an endpoint the
# "current" span is FastAPI's operation span for the endpoint function, so the
# request span is captured one level up, by the middleware below, and read from
# here. A ContextVar follows the request into the worker thread that runs a
# plain `def` endpoint. Outside a request it is a do-nothing span.
_request_span: ContextVar[trace.Span] = ContextVar("request_span", default=trace.INVALID_SPAN)


def request_span() -> trace.Span:
    return _request_span.get()


def mark_error(s: trace.Span, exc: BaseException) -> None:
    """Mark a span as failed, the OpenTelemetry way: status ERROR plus
    error.type (the exception class, never its message, which could quote a
    file name or path). FastAPI only does this itself for 5xx responses."""
    s.set_attribute("error.type", type(exc).__name__)
    s.set_status(Status(StatusCode.ERROR, type(exc).__name__))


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
    uses every core.

    Returns the text plus numbers for telemetry: audio_seconds (length of the
    recording), queue_seconds (waiting for the lock, i.e. for another
    transcription to finish), transcribe_seconds (the model's own time), and
    confidence and lowest_segment_confidence (see confidence() below)."""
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
            # segments is a generator: the work happens while listing it.
            segments = list(segments)
            text = " ".join(seg.text.strip() for seg in segments).strip()
        except Exception:
            count(transcription_errors=1, busy_seconds=time.monotonic() - started - waited)
            raise
    busy = time.monotonic() - started - waited
    count(transcriptions=1, audio_seconds=info.duration, busy_seconds=busy)
    return {"text": text, "audio_seconds": round(info.duration, 2),
            "queue_seconds": round(waited, 2), "transcribe_seconds": round(busy, 2),
            "language": info.language, "segments": len(segments),
            **confidence(segments)}


def confidence(segments) -> dict:
    """How sure the model was of what it wrote, from 0 to 1.

    While decoding, Whisper gives every token it writes a probability. For
    each segment, faster-whisper reports avg_logprob: the average of the log
    of those probabilities. Averaging across the recording (weighted by each
    segment's token count, so a long segment counts for more) and turning the
    log back into a probability gives "confidence": roughly the probability
    of a typical token. Clear speech scores around 0.8 to 0.95; mumbling,
    background noise or unusual names pull it down.

    lowest_segment_confidence is the same for the weakest segment alone, so
    one misheard sentence in a long note still shows up.

    Neither is a measure of correctness: a confidently misheard word scores
    high. Both are None when there was no speech (no segments)."""
    weighted = [(seg.avg_logprob, len(seg.tokens)) for seg in segments if seg.tokens]
    total = sum(n for _, n in weighted)
    if not total:
        return {"confidence": None, "lowest_segment_confidence": None}
    average = sum(logprob * n for logprob, n in weighted) / total
    lowest = min(logprob for logprob, _ in weighted)
    return {"confidence": round(math.exp(average), 3),
            "lowest_segment_confidence": round(math.exp(lowest), 3)}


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
        inbox = Inbox(DATA_DIR, run_whisper, MAX_UPLOAD_BYTES, tracer, mark_error,
                      model_name=facts["model_name"])
        inbox.start()  # also picks up anything left pending before a restart
        log.info(json.dumps({"event": "inbox_started", **inbox.counts()}))
    yield


app = FastAPI(
    title="whisper", lifespan=lifespan, docs_url=None, redoc_url=None,
    # FastAPI's own telemetry: request spans and operation spans on (the
    # defaults). Its exception logs are off: they can quote request data, and
    # nothing here sets up a log pipeline for them anyway.
    telemetry={"logs": False},
)


class CaptureRequestSpan:
    """Remember FastAPI's request span (current at this point, before any
    operation span starts) so endpoints can add Whisper's fields to it. A
    plain ASGI middleware: it only sets a ContextVar around the request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        token = _request_span.set(trace.get_current_span())
        try:
            await self.app(scope, receive, send)
        finally:
            _request_span.reset(token)


app.add_middleware(CaptureRequestSpan)


# Reads "Authorization: Bearer <token>", the same header OpenAI's API uses, so
# OpenAI clients work unchanged. auto_error=False lets require_token send the 401.
bearer = HTTPBearer(auto_error=False)


def _check(creds: HTTPAuthorizationCredentials | None, expected: str, credential: str) -> None:
    # Which credential the route wanted ("phone" or "collector") and how the
    # check went, so a misconfigured shortcut or runner is easy to tell apart
    # in Honeycomb. Never the token itself.
    s = request_span()
    s.set_attribute("whisper.auth.credential", credential)
    # compare_digest takes the same time whether the first or last character
    # differs, so the token can't be guessed one character at a time.
    if creds is None or not hmac.compare_digest(creds.credentials.encode(), expected.encode()):
        s.set_attribute("whisper.auth.result", "missing" if creds is None else "wrong")
        raise HTTPException(status_code=401, detail="Missing or wrong bearer token",
                            headers={"WWW-Authenticate": "Bearer"})
    s.set_attribute("whisper.auth.result", "ok")


def require_token(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
    _check(creds, API_TOKEN, "phone")


def require_collector(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
    _check(creds, COLLECTOR_TOKEN, "collector")


def require_inbox() -> Inbox:
    if inbox is None:
        raise HTTPException(status_code=404, detail="The voice-note inbox is not enabled")
    return inbox


def set_attributes(s: trace.Span, values: dict, prefix: str = "whisper.") -> None:
    """Set each non-None value as a span attribute named prefix + key."""
    for key, value in values.items():
        if value is not None:
            s.set_attribute(f"{prefix}{key}", value)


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
        "problems": [],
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
            "backlog_stuck_seconds": BACKLOG_STUCK_SECONDS,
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
        # Unhealthy (503) when something needs a person: Docker then marks the
        # container unhealthy, which the container-health trigger in Honeycomb
        # alerts on. The service itself keeps working either way.
        if stats["pending"]["oldest_seconds"] > BACKLOG_STUCK_SECONDS:
            body["problems"].append("backlog_stuck")
        if body["notes"]["failed"] > 0:
            body["problems"].append("failed_notes")
    if body["problems"]:
        body["status"] = "unhealthy"

    # The same snapshot as one wide event on FastAPI's "GET /healthz" span:
    # every number becomes an attribute (whisper.inbox.archive.bytes,
    # whisper.since_start.transcriptions, ...), so Honeycomb can graph any of
    # them over time. "status" goes in as whisper.health.status: the older
    # whisper.status column held HTTP codes (numbers), and one column with two
    # types breaks it in Honeycomb.
    snapshot = flatten(body)
    snapshot["health.status"] = snapshot.pop("status")
    set_attributes(request_span(), snapshot)
    return JSONResponse(body, status_code=503 if body["problems"] else 200)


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
    s = request_span()
    result = {"event": "transcription", "upload_name": file.filename,
              "custom_prompt": bool(prompt.strip()),
              "format": os.path.splitext(file.filename or "")[1].lstrip(".").lower() or None}
    set_attributes(s, {k: v for k, v in result.items() if k != "event"})
    with tempfile.NamedTemporaryFile(suffix=".audio") as tmp:
        # Copy the upload to disk with a size cap; PyAV decodes from the file.
        copied = 0
        while chunk := file.file.read(1024 * 1024):
            copied += len(chunk)
            if copied > MAX_UPLOAD_BYTES:
                s.set_attribute("whisper.bytes", copied)
                raise HTTPException(status_code=413, detail="File too large")
            tmp.write(chunk)
        tmp.flush()
        result["bytes"] = copied
        s.set_attribute("whisper.bytes", copied)

        try:
            out = run_whisper(tmp.name, prompt)
        except Exception as exc:  # undecodable audio, mostly
            # A 400 alone would leave the span's status unset (FastAPI only
            # marks 5xx as errors), but a failed transcription is exactly what
            # error queries should find.
            mark_error(s, exc)
            log.info(json.dumps({**result, "status": 400, "error": type(exc).__name__}))
            raise HTTPException(status_code=400, detail="Could not decode or transcribe the audio") from exc

    text = out.pop("text")
    result.update({"status": 200, **out, "chars": len(text)})
    set_attributes(s, {**out, "chars": len(text)})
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
    s = request_span()
    name = name.strip()
    # The name is the note's timestamp (yyyy-MM-dd_HHmmss), not content. It is
    # the key that joins this upload, its transcription, its collection and
    # the note in the notes repo (its `recording` field).
    # Only a valid name is recorded: anything else is client input of unknown shape.
    set_attributes(s, {"note.name": name if NAME_RE.match(name) else None,
                       "custom_prompt": bool(prompt.strip())})
    try:
        # The upload's trace context goes into the inbox with the note, so the
        # background transcription can link back to this request.
        status = box.accept(name, file.filename, file.file, prompt, traceparent(s))
    except ValueError as exc:
        count(uploads_rejected=1)
        set_attributes(s, {"upload.result": "rejected", "upload.reject_reason": "bad_name"})
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except OverflowError as exc:
        count(uploads_rejected=1)
        set_attributes(s, {"upload.result": "rejected", "upload.reject_reason": "too_large"})
        raise HTTPException(status_code=413, detail="File too large") from exc
    count(**{f"uploads_{status['result']}": 1})
    set_attributes(s, {f"upload.{k}": v for k, v in status.items()})
    return {"status": status["result"], "name": name}


def traceparent(s: trace.Span) -> str | None:
    """The W3C traceparent header value for a span, or None without telemetry."""
    carrier: dict = {}
    propagate.inject(carrier, context=trace.set_span_in_context(s))
    return carrier.get("traceparent")


@app.get("/v1/notes/ready", dependencies=[Depends(require_collector)])
def ready_notes(box: Inbox = Depends(require_inbox)):
    notes = box.ready()
    s = request_span()
    set_attributes(s, {
        "notes.count": len(notes),
        # Names are timestamps, not content; the transcripts are never sent.
        "note.names": [n["name"] for n in notes],
    })
    return {"notes": notes}


@app.post("/v1/notes/ack", dependencies=[Depends(require_collector)])
def ack_notes(names: list[str] = Body(..., embed=True), box: Inbox = Depends(require_inbox)):
    acked, ages = box.ack(names)
    count(notes_acked=len(acked))
    set_attributes(request_span(), {
        "ack.requested": len(names),
        "ack.acked": len(acked),
        "note.names": acked,
        **ages,
    })
    return {"acked": acked}
