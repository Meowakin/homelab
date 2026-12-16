"""Ollama telemetry proxy.

Ollama emits no OpenTelemetry, so this small proxy sits in front of it on
trixie and records one wide span per request: the endpoint, the model, the
token counts and the timings that Ollama returns in each response. Callers use
http://127.0.0.1:11434 exactly as before; Ollama itself now listens on
127.0.0.1:11435 and only this proxy talks to it.

Privacy: Ollama processes private notes. This proxy never puts prompt,
message, system-prompt or response text on a span, in a log line or anywhere
else. It records names, counts, sizes and timings only. Bodies pass through
in memory and are dropped as soon as they have been forwarded.

Streaming (the reason this is more than a plain pass-through):
- By default Ollama streams its answer as many small JSON lines, a word or
  so at a time, and the token counts and timings arrive only in the last line
  ("done": true). Each chunk is forwarded to the caller the moment it
  arrives, so the caller still sees the answer word by word. Meanwhile the
  proxy reads the lines as they go past, keeps only the numbers from the
  last one, and writes them onto the span when the stream ends.
- A caller can hang up partway. The span is then still recorded, with
  ollama.outcome = "client_disconnected", and the connection to Ollama is
  closed so that Ollama stops generating instead of finishing an answer
  nobody will read.
- The OpenAI-compatible endpoints (/v1/...) stream Server-Sent Events
  ("data: {...}" lines). They are handled the same way; their token counts
  arrive only if the caller asks for usage (stream_options.include_usage).

Health: GET /proxy/healthz answers 200 from the proxy itself (no span, not
forwarded). Ollama's own health check stays on the Ollama container, so an
unhealthy container says which of the two is broken.
"""

import json
import logging
import os
import time
from contextlib import asynccontextmanager

import httpx
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

log = logging.getLogger("ollama-proxy")
logging.basicConfig(level=logging.INFO, format="%(message)s")
# httpx logs every upstream request at INFO; the spans already cover that.
logging.getLogger("httpx").setLevel(logging.WARNING)

UPSTREAM = os.environ.get("OLLAMA_UPSTREAM", "http://127.0.0.1:11435").rstrip("/")
VERSION = os.environ.get("OLLAMA_PROXY_VERSION", "").strip() or "unknown"
# Stop parsing (not forwarding) a response once a single line is bigger than
# this; the numbers are always in a short final line, so this only guards
# memory against an odd endpoint returning a huge body in one piece.
MAX_PARSE_BYTES = 16 * 1024 * 1024

# Hop-by-hop headers (RFC 9110 7.6.1) are per connection and never forwarded.
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "transfer-encoding", "upgrade", "host",
}

# Endpoints that run a model, and their GenAI operation names.
GENAI_OPERATIONS = {
    "/api/chat": "chat",
    "/api/generate": "text_completion",
    "/api/embed": "embeddings",
    "/api/embeddings": "embeddings",
    "/v1/chat/completions": "chat",
    "/v1/completions": "text_completion",
    "/v1/embeddings": "embeddings",
    "/v1/responses": "chat",
}

# Request options worth recording (numbers and flags, never text).
REQUEST_OPTIONS = {
    "temperature": "gen_ai.request.temperature",
    "top_p": "gen_ai.request.top_p",
    "top_k": "gen_ai.request.top_k",
    "seed": "gen_ai.request.seed",
    "num_predict": "gen_ai.request.max_tokens",
    "max_tokens": "gen_ai.request.max_tokens",
    "presence_penalty": "gen_ai.request.presence_penalty",
    "frequency_penalty": "gen_ai.request.frequency_penalty",
    "num_ctx": "ollama.request.num_ctx",
    "num_thread": "ollama.request.num_thread",
    "repeat_penalty": "ollama.request.repeat_penalty",
    "min_p": "ollama.request.min_p",
}


# --- Optional telemetry -------------------------------------------------------
# Same pattern as Whisper: with OTEL_EXPORTER_OTLP_ENDPOINT set, the SDK reads
# the endpoint, OTEL_SERVICE_NAME and OTEL_RESOURCE_ATTRIBUTES itself, and
# service.version is added here. Without it the proxy still forwards requests.
tracer = None
provider = None
if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
    from opentelemetry import propagate, trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import SERVICE_VERSION, Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.trace import SpanKind, Status, StatusCode

    provider = TracerProvider(resource=Resource.create({SERVICE_VERSION: VERSION}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    tracer = trace.get_tracer("ollama-proxy", VERSION)


class Record:
    """The attributes of one request, set on the span when it ends.

    Collected in a dict rather than written to the span as they come, so that
    the span can be started and ended in one place even though a streamed
    response finishes long after the handler has returned."""

    def __init__(self, request: Request):
        self.started = time.monotonic()
        self.start_ns = time.time_ns()
        self.path = request.url.path
        self.method = request.method
        self.operation = GENAI_OPERATIONS.get(self.path) if self.method == "POST" else None
        self.model = None
        self.status = None
        self.error_type = None
        self.outcome = "ok"
        self.finished = False
        self.attrs: dict = {
            "http.request.method": self.method,
            "url.path": self.path,
            "http.route": self.path,
            "url.scheme": "http",
            "server.address": "127.0.0.1",
            "server.port": request.url.port or 11434,
            "network.protocol.version": request.scope.get("http_version", ""),
            "ollama.upstream": UPSTREAM,
        }
        client = request.client
        if client:
            self.attrs["client.address"] = client.host
        if ua := request.headers.get("user-agent"):
            self.attrs["user_agent.original"] = ua[:256]
        # Callers may tie their calls together (GenAI conventions). An ID only.
        if conv := request.headers.get("x-conversation-id"):
            self.attrs["gen_ai.conversation.id"] = conv[:128]
        self.carrier = dict(request.headers)
        # Streaming counters.
        self.first_chunk_at = None
        self.chunks = 0
        self.response_bytes = 0

    def set(self, key: str, value) -> None:
        if value is not None:
            self.attrs[key] = value

    # --- Request body: numbers and flags only ------------------------------
    def read_request(self, body: bytes) -> None:
        self.attrs["http.request.body.size"] = len(body)
        if not self.operation or not body:
            return
        try:
            req = json.loads(body)
        except ValueError:
            self.attrs["ollama.request.parse_error"] = True
            return
        if not isinstance(req, dict):
            return
        self.model = req.get("model") if isinstance(req.get("model"), str) else None
        self.set("gen_ai.request.model", self.model)
        stream = req.get("stream")
        # Ollama's own endpoints stream unless told not to; OpenAI's don't.
        self.attrs["ollama.request.stream"] = (
            bool(stream) if stream is not None else self.path.startswith("/api/")
        )
        for key in ("think", "raw"):
            if isinstance(req.get(key), (bool, str)):
                self.attrs[f"ollama.request.{key}"] = str(req[key]).lower()
        if "keep_alive" in req:
            self.attrs["ollama.request.keep_alive"] = str(req["keep_alive"])
        # Structured output: Ollama's "format" ("json" or a JSON schema) or
        # OpenAI's response_format. Record the kind, never the schema itself.
        fmt = req.get("format")
        if not fmt and isinstance(req.get("response_format"), dict):
            fmt = req["response_format"].get("type")
        if fmt:
            self.attrs["gen_ai.output.type"] = "text" if fmt == "text" else "json"
        # Sizes of what was sent, never the text.
        if isinstance(req.get("messages"), list):
            msgs = req["messages"]
            self.attrs["ollama.request.messages"] = len(msgs)
            roles = [m.get("role") for m in msgs if isinstance(m, dict)]
            for role in ("system", "user", "assistant", "tool"):
                if n := roles.count(role):
                    self.attrs[f"ollama.request.messages.{role}"] = n
            self.attrs["ollama.request.chars"] = sum(
                len(m["content"]) for m in msgs
                if isinstance(m, dict) and isinstance(m.get("content"), str))
            images = sum(len(m.get("images") or []) for m in msgs if isinstance(m, dict))
            if images:
                self.attrs["ollama.request.images"] = images
        for key in ("prompt", "input"):
            val = req.get(key)
            if isinstance(val, str):
                self.attrs["ollama.request.chars"] = len(val)
            elif isinstance(val, list):
                self.attrs["ollama.request.inputs"] = len(val)
        if isinstance(req.get("system"), str):
            self.attrs["ollama.request.system_prompt"] = True
        if isinstance(req.get("images"), list) and req["images"]:
            self.attrs["ollama.request.images"] = len(req["images"])
        if isinstance(req.get("tools"), list):
            self.attrs["ollama.request.tools"] = len(req["tools"])
        options = req.get("options") if isinstance(req.get("options"), dict) else {}
        for source in (options, req):  # Ollama puts them in options, OpenAI at the top
            for key, attr in REQUEST_OPTIONS.items():
                if isinstance(source.get(key), (int, float)) and not isinstance(source.get(key), bool):
                    self.attrs[attr] = source[key]
        if isinstance(req.get("stream_options"), dict):
            self.attrs["ollama.request.include_usage"] = bool(req["stream_options"].get("include_usage"))

    # --- Response: keep only the numbers ------------------------------------
    def read_response_line(self, obj) -> None:
        """Called for every JSON object in the response. Text fields are
        never kept; only the counters and timings from the final object."""
        if not isinstance(obj, dict):
            return
        if isinstance(obj.get("error"), (str, dict)):
            err = obj["error"]
            # Ollama's error strings describe the failure (model not found,
            # out of memory), not the content, but keep them short anyway.
            msg = err if isinstance(err, str) else str(err.get("type") or err.get("code") or "error")
            self.attrs["ollama.error"] = msg[:120]
            self.error_type = self.error_type or "ollama_error"
        if isinstance(obj.get("model"), str):
            self.attrs["gen_ai.response.model"] = obj["model"]
        # Native API: the final line has done=true and the statistics.
        if obj.get("done") is True:
            self.attrs["ollama.done"] = True
            if obj.get("done_reason"):
                self.attrs["gen_ai.response.finish_reasons"] = [str(obj["done_reason"])]
        for key in ("total_duration", "load_duration", "prompt_eval_duration", "eval_duration"):
            if isinstance(obj.get(key), int):
                self.attrs[f"ollama.{key}_ms"] = round(obj[key] / 1e6, 3)
        if isinstance(obj.get("prompt_eval_count"), int):
            self.attrs["gen_ai.usage.input_tokens"] = obj["prompt_eval_count"]
        if isinstance(obj.get("eval_count"), int):
            self.attrs["gen_ai.usage.output_tokens"] = obj["eval_count"]
        if isinstance(obj.get("embeddings"), list):
            self.attrs["ollama.response.embeddings"] = len(obj["embeddings"])
        # OpenAI-compatible API.
        usage = obj.get("usage")
        if isinstance(usage, dict):
            for src, attr in (("prompt_tokens", "gen_ai.usage.input_tokens"),
                              ("input_tokens", "gen_ai.usage.input_tokens"),
                              ("completion_tokens", "gen_ai.usage.output_tokens"),
                              ("output_tokens", "gen_ai.usage.output_tokens")):
                if isinstance(usage.get(src), int):
                    self.attrs[attr] = usage[src]
        if isinstance(obj.get("id"), str) and self.path.startswith("/v1/"):
            self.attrs["gen_ai.response.id"] = obj["id"][:128]
        if isinstance(obj.get("choices"), list):
            reasons = [c.get("finish_reason") for c in obj["choices"]
                       if isinstance(c, dict) and c.get("finish_reason")]
            if reasons:
                self.attrs["gen_ai.response.finish_reasons"] = [str(r) for r in reasons]

    def finish(self) -> None:
        """Work out the derived timings and emit the span (once)."""
        if self.finished:
            return
        self.finished = True
        end_ns = time.time_ns()
        wall_ms = (time.monotonic() - self.started) * 1000
        a = self.attrs
        a["ollama.outcome"] = self.outcome
        a["http.response.body.size"] = self.response_bytes
        a["ollama.response.chunks"] = self.chunks
        if self.status is not None:
            a["http.response.status_code"] = self.status
        if self.first_chunk_at is not None:
            a["ollama.time_to_first_chunk_ms"] = round((self.first_chunk_at - self.started) * 1000, 3)
        if self.operation:
            a["gen_ai.operation.name"] = self.operation
            a["gen_ai.provider.name"] = "ollama"
            total = a.get("ollama.total_duration_ms")
            load = a.get("ollama.load_duration_ms")
            evald = a.get("ollama.eval_duration_ms")
            out = a.get("gen_ai.usage.output_tokens")
            if total is not None:
                # Time spent before Ollama's own clock started: mostly waiting
                # for the one request slot (OLLAMA_NUM_PARALLEL=1) (inferred).
                a["ollama.wait_ms"] = round(max(wall_ms - total, 0), 3)
            if load is not None:
                # A warm model "loads" in well under a second; a cold one
                # takes seconds. 500 ms is the line (inferred threshold).
                a["ollama.cold_start"] = load > 500
            if evald and out:
                a["ollama.tokens_per_second"] = round(out / (evald / 1000), 3)
                a["ollama.time_per_output_token_ms"] = round(evald / out, 3)
            if a.get("gen_ai.usage.input_tokens") is not None or out is not None:
                a["ollama.usage.total_tokens"] = (a.get("gen_ai.usage.input_tokens") or 0) + (out or 0)
        if self.status is not None and self.status >= 500:
            self.error_type = self.error_type or str(self.status)
        elif self.status is not None and self.status >= 400 and self.operation:
            # A model call the caller got wrong still failed from its point of view.
            self.error_type = self.error_type or str(self.status)
        if self.error_type:
            a["error.type"] = self.error_type

        if tracer is None:
            return
        if self.operation:
            name = f"{self.operation} {self.model}" if self.model else self.operation
        else:
            name = f"{self.method} {self.path}"
        ctx = propagate.extract(self.carrier)
        span = tracer.start_span(name, context=ctx, kind=SpanKind.SERVER,
                                 start_time=self.start_ns, attributes=a)
        if self.error_type:
            span.set_status(Status(StatusCode.ERROR, self.error_type))
        span.end(end_time=end_ns)


class LineReader:
    """Splits a streamed body into lines and hands each JSON object to the
    record, keeping nothing but an unfinished last line between chunks."""

    def __init__(self, record: Record):
        self.record = record
        self.buf = b""
        self.gave_up = False

    def feed(self, chunk: bytes) -> None:
        if self.gave_up:
            return
        self.buf += chunk
        if len(self.buf) > MAX_PARSE_BYTES:
            self.buf = b""
            self.gave_up = True
            self.record.attrs["ollama.response.parse_skipped"] = True
            return
        *lines, self.buf = self.buf.split(b"\n")
        for line in lines:
            self._line(line)

    def close(self) -> None:
        if self.buf and not self.gave_up:
            self._line(self.buf)
        self.buf = b""

    def _line(self, line: bytes) -> None:
        line = line.strip()
        if line.startswith(b"data:"):  # Server-Sent Events (OpenAI-compatible)
            line = line[5:].strip()
        if not line or line == b"[DONE]" or line[:1] not in (b"{", b"["):
            return
        try:
            obj = json.loads(line)
        except ValueError:
            return
        self.record.read_response_line(obj)
        # obj (which may hold generated text) goes out of scope here.


client: httpx.AsyncClient | None = None


@asynccontextmanager
async def lifespan(_):
    global client
    # No read timeout: a cold model load or a big pull can take minutes, and
    # the caller decides how long it is willing to wait.
    client = httpx.AsyncClient(base_url=UPSTREAM,
                               timeout=httpx.Timeout(None, connect=5.0))
    log.info(json.dumps({"event": "start", "upstream": UPSTREAM, "version": VERSION,
                         "telemetry": tracer is not None}))
    yield
    await client.aclose()
    if provider is not None:
        provider.shutdown()  # flushes the last spans


async def healthz(_: Request) -> Response:
    return JSONResponse({"status": "ok", "version": VERSION})


async def proxy(request: Request) -> Response:
    record = Record(request)
    body = await request.body()
    try:
        record.read_request(body)
    except Exception:  # telemetry must never break a call
        record.attrs["ollama.request.parse_error"] = True

    headers = [(k, v) for k, v in request.headers.items()
               if k.lower() not in HOP_BY_HOP and k.lower() not in ("content-length", "accept-encoding")]
    url = httpx.URL(path=request.url.path, query=request.url.query.encode())
    try:
        upstream_req = client.build_request(request.method, url, headers=headers, content=body)
        upstream = await client.send(upstream_req, stream=True)
    except httpx.HTTPError as exc:
        record.status = 502
        record.outcome = "upstream_unreachable"
        record.error_type = type(exc).__name__
        record.finish()
        return JSONResponse({"error": "ollama is not reachable"}, status_code=502)

    record.status = upstream.status_code
    reader = LineReader(record)

    async def relay():
        finished = False
        try:
            async for chunk in upstream.aiter_raw():
                if record.first_chunk_at is None:
                    record.first_chunk_at = time.monotonic()
                record.chunks += 1
                record.response_bytes += len(chunk)
                try:
                    reader.feed(chunk)
                except Exception:
                    reader.gave_up = True
                yield chunk  # to the caller right away, unchanged
            finished = True
        except httpx.HTTPError as exc:
            record.outcome = "upstream_error"
            record.error_type = type(exc).__name__
            raise
        finally:
            # Reached on normal end, on an upstream error, and when the caller
            # hangs up (the generator is cancelled or closed mid-stream).
            if not finished and record.outcome == "ok":
                record.outcome = "client_disconnected"
            try:
                reader.close()
            except Exception:
                pass
            await upstream.aclose()  # tells Ollama to stop if we stopped early
            record.finish()

    async def cleanup():
        # Safety net: if the caller hangs up before the first chunk, the
        # relay generator may never start, so its finally never runs.
        # Starlette runs this after the response either way.
        if not record.finished:
            if record.outcome == "ok":
                record.outcome = "client_disconnected"
            await upstream.aclose()
            record.finish()

    out_headers = {k: v for k, v in upstream.headers.items() if k.lower() not in HOP_BY_HOP}
    return StreamingResponse(relay(), status_code=upstream.status_code, headers=out_headers,
                             background=BackgroundTask(cleanup))


METHODS = ["GET", "POST", "PUT", "DELETE", "HEAD", "PATCH", "OPTIONS"]
app = Starlette(
    routes=[
        Route("/proxy/healthz", healthz, methods=["GET"]),
        Route("/{path:path}", proxy, methods=METHODS),
    ],
    lifespan=lifespan,
)
