"""The portal: one page to open everything the homelab runs, and one timeline
of notes and GitHub activity to ask questions of.

How the pieces fit:
  main.py       this file: the web server's routes, who may use them, telemetry
  login.py      the password, the lock and the sessions
  events.py     the timeline itself: a DuckDB table and the questions asked of it
  sources.py    reads notes and GitHub into that table, and keeps it current
  static/       the page: plain HTML, CSS and JavaScript, no build step

    GET  /login, POST /login, POST /logout
    GET  /                 the page
    GET  /api/home         the links, and how the sources are doing
    POST /api/timeline     chart, events and fields for what was picked
    POST /api/sql          a question of your own
    GET  /healthz          no login: 503 when the notes can't be read

Searches are sent in the body, never in the address, because addresses end up
in traces (Traefik's too).

Telemetry: a span per request, with counts, sizes and field names. Never a
note, a search, a filter's value, a question's SQL or an error that could quote one.
"""

import json
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qs

from opentelemetry import propagate, trace
from opentelemetry.trace import SpanKind, Status, StatusCode
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

import sources
from events import BadQuestion, Timeline, timeline
from login import COOKIE, Login

log = logging.getLogger("portal")
logging.basicConfig(level=logging.INFO, format="%(message)s")


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name) or default
    if not value:
        raise SystemExit(f"{name} must be set")
    return value


ORIGIN = env("PORTAL_ORIGIN")                      # https://portal.<domain>
TIMEZONE = env("PORTAL_TIMEZONE")
NOTES_DIR = Path(env("PORTAL_NOTES_DIR", "/notes"))
NOTES_REPO = env("PORTAL_NOTES_REPO")
GITHUB_REPOS = env("PORTAL_GITHUB_REPOS").split(",")
LINKS = json.loads(Path(env("PORTAL_LINKS_FILE", "/config/links.json")).read_text(encoding="utf-8"))
VERSION = env("PORTAL_VERSION", "unknown")
STATIC = Path(__file__).parent / "static"
MAX_BODY_BYTES = 64 * 1024

# The file is "<user>:<bcrypt hash>", written by Ansible's htpasswd module.
login = Login(Path(env("PORTAL_PASSWORD_FILE", "/config/password")).read_text().strip().split(":", 1)[1],
              lock_tries=int(env("PORTAL_LOCK_TRIES")),
              lock_minutes=float(env("PORTAL_LOCK_MINUTES")),
              session_days=float(env("PORTAL_SESSION_DAYS")))
db = Timeline(TIMEZONE, timeout_seconds=float(env("PORTAL_QUERY_SECONDS", "10")), memory_mb=256)


# --- Optional telemetry -------------------------------------------------------
# Same pattern as Whisper: with OTEL_EXPORTER_OTLP_ENDPOINT set, the SDK reads
# the endpoint, OTEL_SERVICE_NAME and OTEL_RESOURCE_ATTRIBUTES itself. Without
# it, spans do nothing.
if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import SERVICE_VERSION, Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({SERVICE_VERSION: VERSION}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
tracer = trace.get_tracer("portal")


# --- Sources ------------------------------------------------------------------
notes_feed = sources.Feed(
    db, "notes", 30, lambda: sources.read_notes(NOTES_DIR), lambda: sources.copy_state(NOTES_DIR))
feeds = [
    notes_feed,
    sources.Feed(db, f"history of {NOTES_REPO}", 30, lambda: sources.read_history(NOTES_DIR, NOTES_REPO),
                 lambda: sources.copy_state(NOTES_DIR)),
    *(sources.Feed(db, f"GitHub: {repo}", float(env("PORTAL_GITHUB_MINUTES")) * 60,
                   lambda repo=repo: sources.read_github(repo)) for repo in GITHUB_REPOS),
]


# --- Every request ------------------------------------------------------------
# No login needed: the login page and what it looks like, and the health check.
PUBLIC = {"/login", "/static/portal.css", "/static/icon.svg", "/healthz"}

HEADERS = {
    # Only the portal's own files may run or load, and no other page may frame
    # it. A note or an issue title can't turn into a script even if the page's
    # own code had a mistake.
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                               "img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    # Not no-referrer: that would also blank the Origin header checked below.
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",       # notes don't belong in the browser's cache
}


def refuse(request: Request) -> Response | None:
    """The one place that decides who may do what."""
    # Another website can make the browser send a request here. The browser
    # says where such a request came from, and a page can't fake that.
    if request.method not in ("GET", "HEAD") and request.headers.get("origin") != ORIGIN:
        return JSONResponse({"error": "That request didn't come from the portal."}, 403)
    if request.url.path in PUBLIC or login.logged_in(request.cookies.get(COOKIE)):
        return None
    if request.url.path.startswith("/api/"):
        return JSONResponse({"error": "Log in again."}, 401)
    return RedirectResponse("/login", 303)


class Front:
    """Around every route: the check above, the headers, and the request's span."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope, receive)
        status = 500

        async def send_with_headers(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                ours = [(k.lower().encode(), v.encode()) for k, v in HEADERS.items()]
                names = {k for k, _ in ours}
                message["headers"] = [h for h in message["headers"] if h[0].lower() not in names] + ours
            await send(message)

        if request.url.path == "/healthz":     # Docker's check; docker_stats reports the result
            return await self.app(scope, receive, send_with_headers)

        # A path that isn't a route could be anything, so it isn't a name.
        route = request.url.path if request.url.path in ROUTE_PATHS else None
        with tracer.start_as_current_span(
                f"{request.method} {route}" if route else request.method,
                context=propagate.extract(dict(request.headers)), kind=SpanKind.SERVER,
                attributes={"http.request.method": request.method, "url.path": request.url.path,
                            "url.scheme": "https", "server.address": "portal",
                            "client.address": request.client.host if request.client else "",
                            "user_agent.original": request.headers.get("user-agent", "")[:256]}) as span:
            if route:
                span.set_attribute("http.route", route)
            try:
                refused = refuse(request)
                span.set_attribute("portal.refused", refused is not None)
                await (refused or self.app)(scope, receive, send_with_headers)
            finally:
                span.set_attribute("http.response.status_code", status)
                if status >= 500:
                    span.set_status(Status(StatusCode.ERROR))


class TooLarge(Exception):
    pass


async def body(request: Request) -> bytes:
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BODY_BYTES:
            raise TooLarge
    return data


def as_json(value) -> Response:
    def other(v):
        return v.isoformat() if isinstance(v, (date, datetime)) else str(v)
    return Response(json.dumps(value, default=other, ensure_ascii=False), media_type="application/json")


# --- Routes -------------------------------------------------------------------
async def login_page(request: Request) -> Response:
    if request.method != "POST":       # GET, or HEAD, which must never count as a try
        if login.logged_in(request.cookies.get(COOKIE)):
            return RedirectResponse("/", 303)
        return FileResponse(STATIC / "login.html")
    form = parse_qs((await body(request)).decode("utf-8", "replace"))
    # bcrypt is slow on purpose, so not on the thread that serves everyone.
    result, token = await run_in_threadpool(login.try_password, form.get("password", [""])[0])
    trace.get_current_span().set_attribute("portal.login.result", result)
    if result != "ok":
        page = (STATIC / "login.html").read_text(encoding="utf-8")
        message = ("That password isn't right." if result == "wrong" else
                   "Too many wrong tries. Logging in is locked for a while, even with the right password.")
        return Response(page.replace("<!-- message -->", f'<p role="alert">{message}</p>'),
                        401 if result == "wrong" else 429, media_type="text/html")
    response = RedirectResponse("/", 303)
    response.set_cookie(COOKIE, token, max_age=login.session_seconds, path="/",
                        secure=True, httponly=True, samesite="strict")
    return response


async def logout(request: Request) -> Response:
    login.log_out(request.cookies.get(COOKIE))
    response = RedirectResponse("/login", 303)
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return response


async def home(request: Request) -> Response:
    return as_json({"links": LINKS, "timezone": TIMEZONE,
                    "feeds": [{"name": f.feed, "state": f.state, "events": f.events} for f in feeds]})


async def question(request: Request) -> Response:
    span = trace.get_current_span()
    try:
        ask = json.loads(await body(request))
        if not isinstance(ask, dict):
            raise ValueError
    except ValueError:
        return JSONResponse({"error": "That isn't a question the portal understands."}, 400)
    started = time.monotonic()
    try:
        if request.url.path == "/api/sql":
            answer = await run_in_threadpool(db.ask, str(ask.get("sql") or ""))
            span.set_attribute("portal.question.rows", len(answer["rows"]))
            span.set_attribute("portal.question.columns", len(answer["columns"]))
        else:
            answer = await run_in_threadpool(timeline, db, ask)
            # Names of fields only, and only ones that passed the check above.
            span.set_attribute("portal.question.group", ask.get("group") or "kind")
            span.set_attribute("portal.question.filters", [f["field"] for f in ask.get("filters") or []])
            span.set_attribute("portal.question.contains", bool(ask.get("contains")))
            span.set_attribute("portal.question.unit", answer["unit"])
            span.set_attribute("portal.question.events", answer["total"])
        return as_json(answer)
    except BadQuestion as e:
        span.set_attribute("error.type", "BadQuestion")
        return JSONResponse({"error": str(e)}, 400)
    finally:
        span.set_attribute("portal.question.seconds", round(time.monotonic() - started, 4))


async def healthz(request: Request) -> Response:
    # GitHub being unreachable is not a fault here, so it doesn't count.
    failing = notes_feed.state == "failing"
    return JSONResponse({"status": "unhealthy" if failing else "ok", "version": VERSION,
                         "feeds": {f.feed: f.state for f in feeds}}, 503 if failing else 200)


async def too_large(request: Request, exc: Exception) -> Response:
    return JSONResponse({"error": "That's too long."}, 413)


def static(name: str):
    async def send(request: Request) -> Response:
        return FileResponse(STATIC / name)
    return send


@asynccontextmanager
async def lifespan(app):
    for feed in feeds:
        feed.start()
    yield


routes = [
    Route("/", static("index.html")),
    Route("/static/portal.js", static("portal.js")),
    Route("/static/portal.css", static("portal.css")),
    Route("/static/icon.svg", static("icon.svg")),
    Route("/login", login_page, methods=["GET", "POST"]),
    Route("/logout", logout, methods=["POST"]),
    Route("/api/home", home),
    Route("/api/timeline", question, methods=["POST"]),
    Route("/api/sql", question, methods=["POST"]),
    Route("/healthz", healthz),
]
ROUTE_PATHS = {r.path for r in routes}
app = Front(Starlette(routes=routes, lifespan=lifespan, exception_handlers={TooLarge: too_large}))
