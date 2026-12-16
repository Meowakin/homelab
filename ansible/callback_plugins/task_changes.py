"""Show in each Ansible trace what a run changed (#46).

The community.general.opentelemetry callback (ansible.cfg) records "ok" for a
task whether it changed something or not, so a run that changed nothing looks
the same as one that rebuilt a service. This callback adds:

On every task span:
  ansible.task.changed   true if the task changed something on that host
                         (in --check mode: would change). For a loop, true if
                         any item changed.

On the run's root span (the playbook), counted over task spans the way
Ansible's PLAY RECAP counts them (ok includes changed):
  ansible.tasks.total    task spans in the run
  ansible.tasks.ok       tasks that succeeded
  ansible.tasks.changed  tasks that changed something
  ansible.tasks.failed   tasks that failed (including unreachable hosts)
  ansible.tasks.skipped  tasks skipped by a "when" or similar
  ansible.tasks.ignored  failures ignored with ignore_errors
  ansible.changed        true if any task changed something

For a failed loop, it also fills in ansible.task.message, which upstream
leaves empty: in ansible-core 2.22 (the pinned version) the items of a loop result no longer
carry "failed", so upstream finds no failed item to take a message from
(#46, "Related").

How: it doesn't edit the upstream callback's file. When Ansible loads this
plugin it wraps four methods of that callback's OpenTelemetrySource class, in
memory and for this run only. Each wrapper adds attributes, then calls the
original. If the upstream code changes so that a method is missing, the run
prints a warning and the trace is sent without these attributes. Nothing here
can fail a run.

Never add a secret or anything that might hold one: these values reach
Honeycomb as plain text. Only Ansible's own "changed" and "failed" flags and
counts are read; task results themselves are never sent (disable_logs).
"""

import functools

from ansible.plugins.callback import CallbackBase

DOCUMENTATION = """
name: task_changes
type: aggregate
short_description: Adds changed status and per-run counts to the OpenTelemetry trace
description:
  - Wraps community.general.opentelemetry so each task span carries ansible.task.changed and the root span carries counts of ok, changed, failed, skipped and ignored tasks.
"""

UPSTREAM = "ansible_collections.community.general.plugins.callback.opentelemetry"
MARKER = "_homelab_task_changes"


def _changed(host_data):
    """Ansible's "changed" for one task on one host, or None if unknown."""
    result = getattr(host_data, "result", None)
    res = getattr(result, "_result", None)
    if not isinstance(res, dict):
        return None
    if "changed" in res:
        return bool(res["changed"])
    items = res.get("results")
    if isinstance(items, list):
        return any(isinstance(i, dict) and i.get("changed") for i in items)
    return None


def _loop_failure_message(host_data, action):
    """A message for a failed loop, from the first item that looks failed."""
    res = getattr(getattr(host_data, "result", None), "_result", None)
    if not isinstance(res, dict) or not isinstance(res.get("results"), list):
        return None
    for item in res["results"]:
        if isinstance(item, dict) and any(item.get(k) for k in ("failed", "failed_when_result", "exception")):
            return f"{action}({item.get('item', 'none')}) - {item.get('msg', 'failed')}"
    return res.get("msg")


def _counts(tasks_data):
    counts = {"total": 0, "ok": 0, "changed": 0, "failed": 0, "skipped": 0, "ignored": 0}
    for task in tasks_data.values():
        for host_data in task.host_data.values():
            status = host_data.status
            if status == "included":
                continue  # an include, not a task that ran
            counts["total"] += 1
            if status in counts:
                counts[status] += 1
            if status == "ok" and _changed(host_data):
                counts["changed"] += 1
    return counts


def _root_attributes_processor(attributes):
    """A span processor that sets attributes on the first span started: the root."""
    from opentelemetry.sdk.trace import SpanProcessor

    class RootAttributes(SpanProcessor):
        done = False

        def on_start(self, span, parent_context=None):
            if not self.done:
                self.done = True
                span.set_attributes(attributes)

    return RootAttributes()


def _install(display):
    import importlib

    module = importlib.import_module(UPSTREAM)
    source = module.OpenTelemetrySource
    if getattr(source, MARKER, False):
        return
    missing = [m for m in ("update_span_data", "set_span_attributes", "generate_distributed_traces",
                           "traceparent_context")
               if not hasattr(source, m)]
    if missing:
        display.warning(f"task_changes callback: {UPSTREAM} has no {', '.join(missing)}; "
                        "traces won't show changed tasks. Update ansible/callback_plugins/task_changes.py.")
        return

    original_update = source.update_span_data
    original_set_attributes = source.set_span_attributes
    original_generate = source.generate_distributed_traces
    original_traceparent = source.traceparent_context

    # Called once per task span. Works out this task's extra attributes and
    # keeps them for set_span_attributes below, which the upstream code calls
    # from inside update_span_data while the span is still open.
    @functools.wraps(original_update)
    def update_span_data(self, task_data, host_data, span, *args, **kwargs):
        extra = {}
        try:
            changed = _changed(host_data)
            if changed is not None:
                extra["ansible.task.changed"] = changed
            if host_data.status == "failed":
                extra["fallback_message"] = _loop_failure_message(host_data, task_data.action)
        except Exception as exc:  # never break a run over telemetry
            display.warning(f"task_changes callback: {exc}")
        self._homelab_task_extra = extra
        try:
            return original_update(self, task_data, host_data, span, *args, **kwargs)
        finally:
            self._homelab_task_extra = None

    # Adds the extra attributes to the ones upstream is about to set, and
    # fills in an empty failure message.
    @functools.wraps(original_set_attributes)
    def set_span_attributes(self, span, attributes, *args, **kwargs):
        extra = getattr(self, "_homelab_task_extra", None)
        if extra and isinstance(attributes, dict):
            try:
                attributes = dict(attributes)
                fallback = extra.get("fallback_message")
                if fallback and not attributes.get("ansible.task.message"):
                    attributes["ansible.task.message"] = str(fallback)
                attributes.update({k: v for k, v in extra.items() if k != "fallback_message"})
            except Exception as exc:
                display.warning(f"task_changes callback: {exc}")
        return original_set_attributes(self, span, attributes, *args, **kwargs)

    # Called once at the end of the run, with every task's results. Counts are
    # worked out here and handed to the root span when it starts.
    @functools.wraps(original_generate)
    def generate_distributed_traces(self, otel_service_name, ansible_playbook, tasks_data, *args, **kwargs):
        try:
            counts = _counts(tasks_data)
            attributes = {f"ansible.tasks.{k}": v for k, v in counts.items()}
            attributes["ansible.changed"] = counts["changed"] > 0
            self._homelab_root_attributes = attributes
        except Exception as exc:
            display.warning(f"task_changes callback: {exc}")
        return original_generate(self, otel_service_name, ansible_playbook, tasks_data, *args, **kwargs)

    # Called just before the root span starts, after the tracer provider is
    # set up: the one point where a span processor can still see the root.
    @functools.wraps(original_traceparent)
    def traceparent_context(self, *args, **kwargs):
        attributes = getattr(self, "_homelab_root_attributes", None)
        if attributes:
            try:
                from opentelemetry import trace

                trace.get_tracer_provider().add_span_processor(_root_attributes_processor(attributes))
            except Exception as exc:
                display.warning(f"task_changes callback: {exc}")
            self._homelab_root_attributes = None
        return original_traceparent(self, *args, **kwargs)

    source.update_span_data = update_span_data
    source.set_span_attributes = set_span_attributes
    source.generate_distributed_traces = generate_distributed_traces
    source.traceparent_context = traceparent_context
    setattr(source, MARKER, True)


class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "aggregate"
    CALLBACK_NAME = "task_changes"
    # Turned on by name in ansible.cfg (callbacks_enabled).
    CALLBACK_NEEDS_ENABLED = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            _install(self._display)
        except Exception as exc:  # e.g. the collection or OpenTelemetry isn't installed
            self._display.warning(f"task_changes callback: {exc}")
