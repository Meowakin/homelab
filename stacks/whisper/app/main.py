"""Whisper transcription service.

One endpoint, shaped like OpenAI's so clients only need to read `text`:

    POST /v1/audio/transcriptions   (multipart/form-data)
      file    the audio (.m4a, .wav, .mp3, ...; decoded by PyAV, no ffmpeg needed)
      prompt  optional vocabulary hint; WHISPER_DEFAULT_PROMPT is used when empty
    Header: Authorization: Bearer <WHISPER_API_TOKEN>
    -> 200 {"text": "..."}

    GET /healthz  -> 200 {"status": "ok"} once the model is loaded (no auth)

The model is loaded once at startup and requests are transcribed one at a time
(a lock), because a single transcription already uses every CPU core.
"""

import hmac
import json
import logging
import os
import tempfile
import threading
import time
from contextlib import asynccontextmanager, nullcontext

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from faster_whisper import WhisperModel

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

if len(API_TOKEN) < 32:
    raise SystemExit("WHISPER_API_TOKEN is too short (use at least 32 characters)")


# --- Optional telemetry -------------------------------------------------------
# With OTEL_EXPORTER_OTLP_ENDPOINT set (e.g. http://192.168.150.8:4318), each
# request becomes one span sent to the OTel collector. The SDK reads the
# endpoint and OTEL_SERVICE_NAME from the environment itself.
tracer = None
if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider()
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    tracer = trace.get_tracer("whisper")


def span(name: str):
    return tracer.start_as_current_span(name) if tracer else nullcontext()


# --- Model --------------------------------------------------------------------
model: WhisperModel | None = None
model_lock = threading.Lock()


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
    log.info(json.dumps({"event": "model_loaded", "model_dir": MODEL_DIR,
                         "seconds": round(time.monotonic() - started, 1)}))
    yield


app = FastAPI(title="whisper", lifespan=lifespan, docs_url=None, redoc_url=None)
bearer = HTTPBearer(auto_error=False)


def require_token(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
    # compare_digest takes the same time whether the first or last character
    # differs, so the token can't be guessed one character at a time.
    if creds is None or not hmac.compare_digest(creds.credentials.encode(), API_TOKEN.encode()):
        raise HTTPException(status_code=401, detail="Missing or wrong bearer token",
                            headers={"WWW-Authenticate": "Bearer"})


@app.get("/healthz")
def healthz():
    if model is None:
        raise HTTPException(status_code=503, detail="Model is loading")
    return {"status": "ok"}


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
            with model_lock:
                waited = time.monotonic() - started
                segments, info = model.transcribe(
                    tmp.name,
                    language=LANGUAGE,
                    beam_size=BEAM_SIZE,
                    initial_prompt=prompt.strip() or DEFAULT_PROMPT or None,
                    vad_filter=VAD_FILTER,
                )
                # segments is a generator: the work happens while joining.
                text = " ".join(seg.text.strip() for seg in segments).strip()
        except HTTPException:
            raise
        except Exception as exc:  # undecodable audio, mostly
            log.info(json.dumps({**result, "status": 400, "error": type(exc).__name__}))
            raise HTTPException(status_code=400, detail="Could not decode or transcribe the audio") from exc

        result.update({
            "status": 200,
            "bytes": copied,
            "audio_seconds": round(info.duration, 2),
            "queue_seconds": round(waited, 2),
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
