#!/usr/bin/python3
"""Send finished GitHub Actions runs to Honeycomb as traces. Managed by Ansible.

Installed as /usr/local/libexec/trace-workflow-runs by
ansible/workflow-timers.yml and run every few minutes by
trace-workflow-runs.timer. It replaces the notes repo's "Send run traces to
Honeycomb" workflow (trace-runs.yml), which cost one extra Actions run, and
7 to 9 seconds of job setup on trixie's runner, for every run it traced.

Each poll lists the latest finished runs of every repo given on the command
line, and for each run attempt it hasn't sent yet, reads the run and its jobs
from GitHub and posts one trace to the collector:

  Consolidate notes            the run: from the moment GitHub got the
  |                            "Run workflow" press until the last job ended
  +-- merge                    one span per job, from start to end
  |   +-- Set up job           one span per step inside the job
  |   +-- Merge notes ...
  +-- tag
      +-- Tag new notes

service.name is "notes-workflows" for Meowakin/notes (the Honeycomb dataset
the old workflow used), "<repo>-workflows" for any other repo. The trace and
span ids are built from the repo, run id and attempt with the same recipe as
before (make_id below), and the notes scripts add their own spans to the same
trace while they run (notes .github/scripts/tracing.py builds the same ids:
change both together). Traces arrive up to one poll interval after a run ends.

Only timings, names and results go out. No note text, file names, commit
messages or workflow inputs are read or sent (see AGENTS.md).

Each poll also sends one "trace workflow runs" span about itself (through
/usr/local/libexec/otel-span, service.name from OTEL_SERVICE_NAME): how many
runs it saw, sent and skipped, GitHub's answer, and any error.

Usage:
  trace-workflow-runs [--skip-workflow NAME]... [--dry-run] OWNER/REPO...
      Poll: send every finished run not sent yet. The first poll on a fresh
      host only records the time and sends nothing, so it never re-sends old
      runs. Runs whose workflow "name:" is passed with --skip-workflow are
      never sent.
  trace-workflow-runs --run RUN_ID[/ATTEMPT] [--dry-run] OWNER/REPO
      Send one run by hand (for one missed while trixie or the collector was
      down). Sending a run twice puts its spans in the same trace twice.
  --dry-run prints the traces as JSON instead of sending them, and keeps no
  state (a dry poll prints the runs that finished in the last day).

The GitHub token needs Actions: read on the repos. It is read from systemd's
credential folder (LoadCredential=github-token) under systemd, otherwise
from GITHUB_TOKEN, otherwise from /etc/workflow-timers/github-token (so
`sudo trace-workflow-runs --run ...` works). It never appears on a command
line, in an attribute or in the journal.

What was sent is kept in $STATE_DIRECTORY/sent.json (StateDirectory=), so a
restart doesn't send runs twice.

Settings, as standard OpenTelemetry environment variables:
  OTEL_EXPORTER_OTLP_ENDPOINT  the collector (required unless --dry-run)
  OTEL_RESOURCE_ATTRIBUTES     service.namespace and service.version; the
                               namespace is copied onto the run traces
  OTEL_SERVICE_NAME            service.name of the poll span

Python standard library only: it writes OTLP/HTTP JSON by hand.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote
from zoneinfo import ZoneInfo

API = "https://api.github.com"
OTEL_SPAN = "/usr/local/libexec/otel-span"
TOKEN_FILE = "/etc/workflow-timers/github-token"
TIMEOUT_SECONDS = 30
# Finished runs read per repo and poll. The notes repo has about 25 a day, so
# this covers several days of trixie being off.
RUNS_PER_POLL = 100
# How long to remember a sent run. Runs this old are no longer in the list.
KEEP_SENT_DAYS = 30

# The notes timers are set in Eastern time (collect at minute 41,
# consolidate at 9:00pm), so start times are also given in that zone.
EASTERN = ZoneInfo("America/New_York")

# GitHub's run and job "conclusion" values, mapped to the values the
# OpenTelemetry CI/CD conventions use for cicd.pipeline.result. Anything not
# listed (e.g. "neutral") is passed through as GitHub wrote it.
RESULTS = {
    "success": "success",
    "failure": "failure",
    "cancelled": "cancellation",
    "skipped": "skip",
    "timed_out": "timeout",
    "startup_failure": "error",
    "action_required": "error",
}


class GitHubError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------------------
# Settings and GitHub
# ---------------------------------------------------------------------------

def read_token():
    credentials = os.environ.get("CREDENTIALS_DIRECTORY")
    if credentials:
        with open(os.path.join(credentials, "github-token")) as f:
            return f.read().strip()
    if os.environ.get("GITHUB_TOKEN"):
        return os.environ["GITHUB_TOKEN"].strip()
    with open(TOKEN_FILE) as f:
        return f.read().strip()


def resource_attributes():
    """OTEL_RESOURCE_ATTRIBUTES as a dict."""
    attrs = {}
    for pair in os.environ.get("OTEL_RESOURCE_ATTRIBUTES", "").split(","):
        if "=" in pair:
            key, value = pair.split("=", 1)
            attrs[key.strip()] = unquote(value.strip())
    return attrs


def github(token, path):
    """GET one GitHub REST API path and return the decoded reply."""
    request = urllib.request.Request(f"{API}{path}", headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "homelab-trace-workflow-runs",
    })
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            message = json.loads(exc.read()).get("message")
        except (ValueError, AttributeError):
            message = None
        raise GitHubError(exc.code, f"HTTP {exc.code}: {(message or 'no message')[:300]}") from None
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise GitHubError(None, f"{type(reason).__name__}: {reason}") from None


# ---------------------------------------------------------------------------
# Building a run's trace (moved from notes .github/scripts/trace-run.py)
# ---------------------------------------------------------------------------

def parse_time(timestamp):
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00"))


def nanos(timestamp):
    """'2026-12-12T02:00:05Z' -> nanoseconds since 1970, as OTLP wants.

    GitHub gives whole seconds, so very short steps show as 0 or 1 second.
    """
    return int(parse_time(timestamp).timestamp()) * 1_000_000_000


def make_id(*parts, length):
    """A stable hex id built from the given parts.

    The same recipe as tracing.py in the notes repo, which adds the scripts'
    own spans to these traces: keep the two in step. length is in hex
    characters: 32 for a trace id, 16 for a span id.
    """
    text = "/".join(str(part) for part in parts)
    return hashlib.sha256(text.encode()).hexdigest()[:length]


def attributes(values):
    """{'key': value} -> the OTLP list of {"key", "value": {...}} pairs."""
    pairs = []
    for key, value in values.items():
        if value is None:
            continue
        if isinstance(value, bool):
            pairs.append({"key": key, "value": {"boolValue": value}})
        elif isinstance(value, int):
            pairs.append({"key": key, "value": {"intValue": str(value)}})
        else:
            pairs.append({"key": key, "value": {"stringValue": str(value)}})
    return pairs


def span(trace_id, span_id, parent_id, name, start, end, conclusion, values):
    """One OTLP span. start and end are nanoseconds; conclusion is GitHub's."""
    # A skipped or cancelled job is not an error, so it gets 0 (unset).
    if conclusion in ("failure", "timed_out", "startup_failure"):
        status = {"code": 2, "message": conclusion}
    elif conclusion == "success":
        status = {"code": 1}
    else:
        status = {"code": 0}
    return {
        "traceId": trace_id,
        "spanId": span_id,
        "parentSpanId": parent_id or "",
        "name": name,
        "kind": 1,
        "startTimeUnixNano": str(start),
        # A span can't end before it starts (GitHub sometimes rounds that way).
        "endTimeUnixNano": str(max(start, end)),
        "attributes": attributes(values),
        "status": status,
    }


def service_name(repo):
    name = repo.partition("/")[2].lower()
    return f"{name}-workflows"


def build_trace(repo, run, jobs, sent_ns):
    """Turn GitHub's run and job details into one OTLP trace (a dict)."""
    attempt = run["run_attempt"]
    trace_id = make_id(repo, run["id"], attempt, length=32)
    root_id = make_id(repo, run["id"], attempt, "run", length=16)
    created = nanos(run["created_at"])      # when GitHub got the "Run workflow" press
    spans = []

    # Jobs that actually ran. A job skipped by its "if:" still appears, with
    # a start time; it becomes a short span marked "skip".
    started_jobs = [job for job in jobs if job.get("started_at")]

    for job in started_jobs:
        # Built from the job's name, not its number, so the scripts can work
        # out the same id from GITHUB_JOB while they run (see tracing.py).
        job_id = make_id(repo, run["id"], attempt, "job", job["name"], length=16)
        job_start = nanos(job["started_at"])
        job_end = nanos(job["completed_at"]) if job.get("completed_at") else job_start
        spans.append(span(
            trace_id, job_id, root_id, job["name"], job_start, job_end,
            job.get("conclusion"),
            {
                "cicd.pipeline.task.name": job["name"],
                "cicd.pipeline.task.run.id": job["id"],
                "cicd.pipeline.task.run.result": RESULTS.get(job.get("conclusion"), job.get("conclusion")),
                "cicd.worker.name": job.get("runner_name"),
                "github.job.labels": ",".join(job.get("labels") or []),
                "github.job.steps": len(job.get("steps") or []),
                # The first step that failed, so a red run says where at a glance.
                "github.job.failed_step": next(
                    (step["name"] for step in job.get("steps") or [] if step.get("conclusion") == "failure"),
                    None),
                # Time between GitHub creating the job and a runner picking
                # it up: long waits mean the runner was busy or offline.
                "github.job.queued_ms": (job_start - nanos(job["created_at"])) // 1_000_000,
            },
        ))

        for step in job.get("steps", []):
            # Steps that never ran (an earlier step failed) have no times.
            if not step.get("started_at"):
                continue
            step_start = nanos(step["started_at"])
            step_end = nanos(step["completed_at"]) if step.get("completed_at") else step_start
            spans.append(span(
                trace_id,
                make_id(repo, run["id"], attempt, "job", job["name"], "step", step["number"], length=16),
                job_id, step["name"], step_start, step_end,
                step.get("conclusion"),
                {
                    "cicd.pipeline.task.name": job["name"],
                    "github.step.number": step["number"],
                    "github.step.result": RESULTS.get(step.get("conclusion"), step.get("conclusion")),
                },
            ))

    # The run itself, from the dispatch to the end of the last job. GitHub's
    # own "updated_at" can move later for unrelated reasons, so the jobs
    # decide the end when there are any.
    ends = [nanos(job["completed_at"]) for job in started_jobs if job.get("completed_at")]
    run_end = max(ends) if ends else nanos(run["updated_at"])
    first_start = min((nanos(job["started_at"]) for job in started_jobs), default=None)
    created_eastern = parse_time(run["created_at"]).astimezone(EASTERN)
    spans.insert(0, span(
        trace_id, root_id, None, run["name"], created, run_end,
        run.get("conclusion"),
        {
            "cicd.pipeline.name": run["name"],
            "cicd.pipeline.run.id": run["id"],
            "cicd.pipeline.run.url.full": run.get("html_url"),
            "cicd.pipeline.result": RESULTS.get(run.get("conclusion"), run.get("conclusion")),
            # What started it: "workflow_dispatch" for trixie's timers and the
            # "Run workflow" button, "push" for Export Markdown.
            "github.event": run.get("event"),
            "github.run.number": run.get("run_number"),
            "github.run.attempt": attempt,
            # When the run was started, in Eastern time ("21:00:02"), and the
            # minute of the hour (41 for every hourly collection).
            "github.run.created_local_time": created_eastern.strftime("%H:%M:%S"),
            "github.run.created_minute": created_eastern.minute,
            "github.run.duration_ms": (run_end - created) // 1_000_000,
            "github.run.jobs": len(jobs),
            "github.run.jobs_skipped": sum(1 for job in jobs if job.get("conclusion") == "skipped"),
            "github.run.failed_job": next(
                (job["name"] for job in jobs if job.get("conclusion") == "failure"), None),
            "github.workflow.path": run.get("path"),
            # From the dispatch to the first job starting: how long the run
            # waited for the runner (or for a concurrency group to free up).
            "github.run.queued_ms": (first_start - created) // 1_000_000 if first_start else None,
            # From the end of the run to this trace being sent: the poll delay.
            "github.run.traced_after_ms": max(0, sent_ns - run_end) // 1_000_000,
            "vcs.owner.name": repo.partition("/")[0],
            "vcs.repository.name": repo.partition("/")[2],
            "vcs.ref.head.name": run.get("head_branch"),
            "vcs.ref.head.revision": run.get("head_sha"),
        },
    ))

    resource = {
        "service.name": service_name(repo),
        "service.namespace": resource_attributes().get("service.namespace"),
        # The commit the run ran, as tracing.py sets it.
        "service.version": run.get("head_sha"),
    }
    return {
        "resourceSpans": [{
            "resource": {"attributes": attributes(resource)},
            "scopeSpans": [{
                "scope": {
                    "name": "homelab.trace-workflow-runs",
                    "version": resource_attributes().get("service.version", ""),
                },
                "spans": spans,
            }],
        }],
    }


def send_trace(trace):
    """POST a trace to the collector's OTLP/HTTP endpoint. Raises on failure."""
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").rstrip("/")
    if not endpoint:
        raise RuntimeError("OTEL_EXPORTER_OTLP_ENDPOINT is not set (use --dry-run to only print)")
    request = urllib.request.Request(
        f"{endpoint}/v1/traces",
        method="POST",
        data=json.dumps(trace).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        response.read()


def trace_run(token, repo, run_id, attempt, dry_run):
    """Read one run attempt from GitHub and send (or print) its trace.

    Returns the number of spans."""
    base = f"/repos/{repo}/actions/runs/{run_id}/attempts/{attempt}"
    run = github(token, base)
    jobs = github(token, f"{base}/jobs?per_page=100")["jobs"]
    trace = build_trace(repo, run, jobs, time.time_ns())
    if dry_run:
        print(json.dumps(trace, indent=2))
    else:
        send_trace(trace)
    return len(trace["resourceSpans"][0]["scopeSpans"][0]["spans"])


# ---------------------------------------------------------------------------
# Polling
# ---------------------------------------------------------------------------

def state_path():
    directory = os.environ.get("STATE_DIRECTORY")
    return os.path.join(directory, "sent.json") if directory else None


def load_state(path):
    if path and os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return None


def save_state(path, state):
    tmp = f"{path}.tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def poll(token, repos, skip_workflows, dry_run):
    """Send every finished run not sent yet. Returns (span attributes, error)."""
    now = datetime.now(timezone.utc)
    path = None if dry_run else state_path()
    state = load_state(path)
    # Each becomes trace_workflow_runs.runs.<name> on the poll span.
    counts = {"listed": 0, "sent": 0, "skipped_workflow": 0, "already_sent": 0,
              "before_start": 0, "failed": 0}
    spans_sent = 0
    first_poll = state is None
    if first_poll:
        # Nothing sent from here yet: start from now, so old runs (which the
        # notes workflow already traced) aren't sent again.
        # A dry run keeps no state, so it shows the last day's runs instead.
        start = now - timedelta(days=1) if dry_run else now
        state = {"since": start.isoformat(), "sent": {}}
    since = datetime.fromisoformat(state["since"])
    errors = []
    delays = []
    oldest_unsent = None

    for repo in repos:
        try:
            listed = github(token, f"/repos/{repo}/actions/runs?status=completed&per_page={RUNS_PER_POLL}")
        except GitHubError as exc:
            errors.append((exc.status, f"{repo}: {exc}"))
            continue
        # Oldest first, so the state and the traces follow the runs' order.
        for run in reversed(listed.get("workflow_runs", [])):
            counts["listed"] += 1
            key = f"{repo}/{run['id']}/{run['run_attempt']}"
            if key in state["sent"]:
                counts["already_sent"] += 1
                continue
            if run.get("name") in skip_workflows:
                counts["skipped_workflow"] += 1
                continue
            if parse_time(run["updated_at"]) < since:
                counts["before_start"] += 1
                continue
            try:
                spans_sent += trace_run(token, repo, run["id"], run["run_attempt"], dry_run)
            except (GitHubError, urllib.error.URLError, OSError, RuntimeError) as exc:
                # GitHub or the collector had a problem: try again next poll.
                counts["failed"] += 1
                if isinstance(exc, GitHubError):
                    errors.append((exc.status, f"{key}: {exc}"))
                else:
                    errors.append((None, f"{key}: sending the trace failed: {exc}"))
                updated = parse_time(run["updated_at"])
                oldest_unsent = min(oldest_unsent or updated, updated)
                continue
            counts["sent"] += 1
            delays.append(int((time.time() - parse_time(run["updated_at"]).timestamp()) * 1000))
            state["sent"][key] = run["updated_at"]
            print(f"Sent {run['name']} run {run['id']} attempt {run['run_attempt']} ({repo})")

    # Forget runs too old to be listed again.
    cutoff = now - timedelta(days=KEEP_SENT_DAYS)
    state["sent"] = {k: v for k, v in state["sent"].items() if parse_time(v) >= cutoff}
    if path:
        save_state(path, state)

    span_attributes = {
        "trace_workflow_runs.repos": ",".join(repos),
        "trace_workflow_runs.first_poll": first_poll,
        "trace_workflow_runs.since": state["since"],
        "trace_workflow_runs.remembered": len(state["sent"]),
        "trace_workflow_runs.max_delay_ms": max(delays) if delays else None,
        # The oldest run that failed to send this poll (it is retried).
        "trace_workflow_runs.oldest_unsent_age_s":
            int((now - oldest_unsent).total_seconds()) if oldest_unsent else None,
        "trace_workflow_runs.spans_sent": spans_sent,
        "trace_workflow_runs.dry_run": dry_run,
    }
    span_attributes.update({f"trace_workflow_runs.runs.{name}": value for name, value in counts.items()})
    statuses = [status for status, _ in errors if status]
    if statuses:
        span_attributes["http.response.status_code"] = statuses[0]
    error = None
    if errors:
        error = "; ".join(message for _, message in errors)[:1000]
        span_attributes["error.type"] = str(statuses[0]) if statuses else "send_failed"
        span_attributes["trace_workflow_runs.errors"] = len(errors)
    return span_attributes, error


def send_poll_span(span_data):
    try:
        subprocess.run([OTEL_SPAN], input=json.dumps(span_data), text=True, timeout=15, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"Could not send the poll span: {exc}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description="Send finished GitHub Actions runs to Honeycomb as traces.")
    parser.add_argument("--skip-workflow", action="append", default=[], metavar="NAME")
    parser.add_argument("--run", metavar="RUN_ID[/ATTEMPT]")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("repos", nargs="+", metavar="OWNER/REPO")
    args = parser.parse_args()
    token = read_token()

    if args.run:
        if len(args.repos) != 1:
            parser.error("--run takes exactly one OWNER/REPO")
        run_id, _, attempt = args.run.partition("/")
        count = trace_run(token, args.repos[0], run_id, attempt or "1", args.dry_run)
        if not args.dry_run:
            print(f"Sent run {args.run} of {args.repos[0]} as {count} spans")
        return 0

    start_ns = time.time_ns()
    span_attributes, error = poll(token, args.repos, set(args.skip_workflow), args.dry_run)
    span_attributes.update({
        "trace_workflow_runs.trigger": os.environ.get("TRIGGER_UNIT") or "manual",
        "systemd.invocation_id": os.environ.get("INVOCATION_ID"),
        "server.address": "api.github.com",
    })
    if not args.dry_run:
        send_poll_span({
            "name": "trace workflow runs",
            "kind": "client",
            "start_ns": start_ns,
            "end_ns": time.time_ns(),
            "attributes": span_attributes,
            "error": error,
        })
    if error:
        print(f"Some runs were not sent (tried again next poll): {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
