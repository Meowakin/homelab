#!/usr/bin/python3
"""Send one OpenTelemetry span to the collector. Managed by Ansible.

Installed as /usr/local/libexec/otel-span by ansible/tasks/otel-span.yml, for
pieces of the homelab that run as plain systemd units rather than as
instrumented services (the workflow timers, the GitHub runner). Uses only
Python's standard library: Python is on every host Ansible manages.

Two ways to call it:

  otel-span < span.json
      Sends the span described by a JSON object on standard input:
        name          span name (required)
        start_ns      start time, nanoseconds since 1970 (default: now)
        end_ns        end time (default: now)
        kind          "internal" (default), "server", "client", "producer"
                      or "consumer"
        error         a message if the work failed; marks the span as an error
        attributes    {"key": value}; values may be text, numbers, booleans
        trace_id      32 hex characters (default: a new trace)
        span_id       16 hex characters (default: new)
        parent_span_id  16 hex characters, if the span has a parent

  otel-span --service-stopped UNIT
      For a service's ExecStopPost=. Sends one "service stopped" span built
      from what systemd tells ExecStopPost= commands (SERVICE_RESULT,
      EXIT_CODE, EXIT_STATUS), timed from when the service's main process
      started. It is an error unless SERVICE_RESULT is "success".

Settings, as standard OpenTelemetry environment variables:
  OTEL_EXPORTER_OTLP_ENDPOINT  e.g. http://192.0.2.1:4318; if unset, nothing
                               is sent
  OTEL_SERVICE_NAME            service.name
  OTEL_RESOURCE_ATTRIBUTES     key=value,key=value (service.namespace,
                               service.version, ...)

It never fails its caller: if the collector can't be reached it prints one
line (to the journal, under systemd) and exits 0.

Never put a secret, or anything that might hold one, in an attribute: spans
reach Honeycomb as plain text.
"""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import unquote

KINDS = {"internal": 1, "server": 2, "client": 3, "producer": 4, "consumer": 5}
TIMEOUT_SECONDS = 5


def _value(value):
    if isinstance(value, bool):
        return {"boolValue": value}
    if isinstance(value, int):
        return {"intValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    return {"stringValue": str(value)}


def _attributes(mapping):
    return [{"key": k, "value": _value(v)} for k, v in mapping.items() if v is not None]


def _resource():
    attrs = {}
    for pair in os.environ.get("OTEL_RESOURCE_ATTRIBUTES", "").split(","):
        if "=" in pair:
            key, value = pair.split("=", 1)
            attrs[key.strip()] = unquote(value.strip())
    attrs["service.name"] = os.environ.get("OTEL_SERVICE_NAME") or attrs.get("service.name", "unknown_service")
    attrs.setdefault("host.name", socket.gethostname())
    return attrs


def send(span):
    """Send one span (a dict as described above). Returns True if accepted."""
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").rstrip("/")
    if not endpoint:
        return False
    now = time.time_ns()
    otlp_span = {
        "traceId": span.get("trace_id") or os.urandom(16).hex(),
        "spanId": span.get("span_id") or os.urandom(8).hex(),
        "name": span["name"],
        "kind": KINDS.get(span.get("kind", "internal"), 1),
        "startTimeUnixNano": str(span.get("start_ns") or now),
        "endTimeUnixNano": str(span.get("end_ns") or now),
        "attributes": _attributes(span.get("attributes", {})),
    }
    if span.get("parent_span_id"):
        otlp_span["parentSpanId"] = span["parent_span_id"]
    if span.get("error"):
        otlp_span["status"] = {"code": 2, "message": str(span["error"])}
    body = {
        "resourceSpans": [{
            "resource": {"attributes": _attributes(_resource())},
            "scopeSpans": [{"scope": {"name": "homelab.otel-span"}, "spans": [otlp_span]}],
        }]
    }
    request = urllib.request.Request(
        f"{endpoint}/v1/traces",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS):
            return True
    except (urllib.error.URLError, OSError) as exc:
        print(f"otel-span: could not send the span to {endpoint}: {exc}", file=sys.stderr)
        return False


def _unit_property(unit, prop):
    """One property of a unit from systemctl, or None."""
    try:
        out = subprocess.run(
            ["systemctl", "show", "--timestamp=unix", "--property", prop, "--value", unit],
            capture_output=True, text=True, timeout=5, check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return out or None


def service_stopped(unit):
    result = os.environ.get("SERVICE_RESULT", "unknown")
    exit_code = os.environ.get("EXIT_CODE")      # exited, killed or dumped
    exit_status = os.environ.get("EXIT_STATUS")  # a number, or a signal name
    attributes = {
        "systemd.unit": unit,
        "systemd.service.result": result,
        "systemd.exit_code": exit_code,
        "systemd.invocation_id": os.environ.get("INVOCATION_ID"),
    }
    if exit_code == "exited" and exit_status and exit_status.isdigit():
        attributes["process.exit.code"] = int(exit_status)
    elif exit_status:
        attributes["systemd.exit_signal"] = exit_status
    restarts = _unit_property(unit, "NRestarts")
    if restarts and restarts.isdigit():
        attributes["systemd.restarts"] = int(restarts)
    started = _unit_property(unit, "ExecMainStartTimestamp")  # "@1734300000"
    start_ns = None
    if started and started.startswith("@") and started[1:].isdigit():
        start_ns = int(started[1:]) * 1_000_000_000
    send({
        "name": "service stopped",
        "start_ns": start_ns,
        "attributes": attributes,
        "error": None if result == "success" else f"{unit} stopped: {result} ({exit_code} {exit_status})",
    })


def main(argv):
    if len(argv) == 2 and argv[0] == "--service-stopped":
        service_stopped(argv[1])
    elif not argv:
        send(json.load(sys.stdin))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as exc:  # never fail the caller over telemetry
        print(f"otel-span: {exc}", file=sys.stderr)
        sys.exit(0)
