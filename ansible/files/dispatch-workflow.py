#!/usr/bin/python3
"""Press "Run workflow" on one GitHub Actions workflow. Managed by Ansible.

Installed as /usr/local/libexec/dispatch-workflow by ansible/workflow-timers.yml
and run by the workflow-timer-<name>.service units.

Usage:
  dispatch-workflow [--timer NAME] [--send-traceparent] OWNER/REPO WORKFLOW_FILE REF

The GitHub token comes from systemd's credential folder (LoadCredential=), so
it never appears on a command line, in the environment or in the journal.

Retries: a network error, a timeout, or GitHub answering 408, 429 or 5xx is
tried again, 5 tries 30 seconds apart. Any other answer (a wrong or expired
token: 401/403/404; a bad ref or workflow: 422) fails at once, and the journal
shows GitHub's message.

Telemetry: each run sends one span, "dispatch workflow", through
/usr/local/libexec/otel-span to the collector (when the unit sets
OTEL_EXPORTER_OTLP_ENDPOINT): which timer, repo, workflow and ref, how it was
started (timer or by hand), GitHub's answer, the tries it took, and the run ID
and URL GitHub gives back. A failed dispatch is an error span. The token and
the request headers are never recorded.

--send-traceparent also passes this span's trace context to the workflow as
an input named "traceparent", so the workflow's own spans can join the same
trace. Only use it for workflows that declare that input: GitHub refuses
inputs a workflow doesn't declare (HTTP 422).
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

API = "https://api.github.com"
TRIES = 5
RETRY_DELAY_SECONDS = 30
TIMEOUT_SECONDS = 30
RETRY_STATUSES = {408, 429, 500, 502, 503, 504}
OTEL_SPAN = "/usr/local/libexec/otel-span"


def github_message(body):
    """GitHub's error message from a response body, shortened."""
    try:
        message = json.loads(body).get("message")
    except (ValueError, AttributeError):
        message = None
    return (message or body.decode(errors="replace").strip() or "no message")[:300]


def dispatch(url, token, payload):
    """POST the dispatch, retrying what's worth retrying.

    Returns (status, response JSON or None, error message or None, tries).
    status is GitHub's HTTP status, or None if no answer arrived.
    """
    data = json.dumps(payload).encode()
    status, error = None, None
    for attempt in range(1, TRIES + 1):
        request = urllib.request.Request(url, data=data, method="POST", headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "homelab-workflow-timers",
        })
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                body = response.read()
                try:
                    details = json.loads(body) if body else None
                except ValueError:
                    details = None
                return response.status, details, None, attempt
        except urllib.error.HTTPError as exc:
            status, error = exc.code, f"HTTP {exc.code}: {github_message(exc.read())}"
            if exc.code not in RETRY_STATUSES:
                return status, None, error, attempt
        except (urllib.error.URLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            status, error = None, f"{type(reason).__name__}: {reason}"
        if attempt < TRIES:
            print(f"Try {attempt} failed ({error}); trying again in {RETRY_DELAY_SECONDS} s", flush=True)
            time.sleep(RETRY_DELAY_SECONDS)
    return status, None, error, TRIES


def send_span(span):
    try:
        subprocess.run([OTEL_SPAN], input=json.dumps(span), text=True, timeout=15, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"Could not send the span: {exc}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description="Start a GitHub Actions workflow.")
    parser.add_argument("--timer", help="name of the timer entry that started this run")
    parser.add_argument("--send-traceparent", action="store_true")
    parser.add_argument("repo")
    parser.add_argument("workflow")
    parser.add_argument("ref")
    args = parser.parse_args()

    start_ns = time.time_ns()
    trace_id, span_id = os.urandom(16).hex(), os.urandom(8).hex()

    with open(os.path.join(os.environ["CREDENTIALS_DIRECTORY"], "github-token")) as f:
        token = f.read().strip()

    url = f"{API}/repos/{args.repo}/actions/workflows/{args.workflow}/dispatches"
    payload = {"ref": args.ref, "return_run_details": True}
    if args.send_traceparent:
        payload["inputs"] = {"traceparent": f"00-{trace_id}-{span_id}-01"}

    status, details, error, tries = dispatch(url, token, payload)
    details = details if isinstance(details, dict) else {}

    owner, _, name = args.repo.partition("/")
    attributes = {
        "workflow_timer.name": args.timer,
        # TRIGGER_UNIT is set by systemd when a timer started the service.
        "workflow_timer.trigger": os.environ.get("TRIGGER_UNIT") or "manual",
        "workflow_timer.tries": tries,
        "workflow_timer.traceparent_sent": args.send_traceparent,
        "cicd.pipeline.name": args.workflow,
        "cicd.pipeline.run.id": details.get("workflow_run_id"),
        "cicd.pipeline.run.url.full": details.get("html_url"),
        "vcs.owner.name": owner,
        "vcs.repository.name": name,
        "vcs.repository.url.full": f"https://github.com/{args.repo}",
        "vcs.ref.head.name": args.ref,
        "http.request.method": "POST",
        "http.response.status_code": status,
        "http.request.resend_count": tries - 1 if tries > 1 else None,
        "url.full": url,
        "server.address": "api.github.com",
        "systemd.invocation_id": os.environ.get("INVOCATION_ID"),
    }
    if error:
        attributes["error.type"] = str(status) if status else error.split(":", 1)[0]

    send_span({
        "name": "dispatch workflow",
        "kind": "client",
        "trace_id": trace_id,
        "span_id": span_id,
        "start_ns": start_ns,
        "end_ns": time.time_ns(),
        "attributes": attributes,
        "error": error,
    })

    if error:
        print(f"Could not start {args.workflow} on {args.repo} ({args.ref}): {error}", file=sys.stderr)
        return 1
    run = f": {details['html_url']}" if details.get("html_url") else ""
    print(f"Started {args.workflow} on {args.repo} ({args.ref}){run}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
