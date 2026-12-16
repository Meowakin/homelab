# workflow-timers

## What it does

Starts GitHub Actions workflows on a schedule by calling GitHub's "run
workflow" API, because GitHub's own scheduler ran them hours late or not at
all. Today it starts the notes repo's "Collect transcripts" (hourly at :41)
and "Consolidate notes" (21:00 America/New_York).

It also traces the runs: every few minutes a second timer asks GitHub for
runs that have finished since its last look and sends each one to Honeycomb
as a trace (run, jobs, steps). This replaced the notes repo's "Send run
traces to Honeycomb" workflow, which needed one extra Actions run per run.

## Where it runs

trixie, as systemd units `workflow-timer-<name>.timer` and
`workflow-timer-<name>.service`, deployed by `ansible/workflow-timers.yml`.
The services run `/usr/local/libexec/dispatch-workflow`
(`ansible/files/dispatch-workflow.py`, Python standard library only) as a
`DynamicUser`.

Run tracing is `trace-workflow-runs.timer` and `trace-workflow-runs.service`
(same playbook), running `/usr/local/libexec/trace-workflow-runs`
(`ansible/files/trace-workflow-runs.py`, standard library only) as a
`DynamicUser` with a systemd `StateDirectory` (`/var/lib/private/trace-workflow-runs/sent.json`)
that remembers which runs were sent.

## Configuration

`workflow_timers` in `vars.yml`: `name`, `repo`, `workflow` and `on_calendar`
(a systemd calendar time with a time zone); optional `ref` (default `main`)
and `send_traceparent` (default false: pass the trace context to the workflow
as the input `traceparent`, which the workflow must declare). Entries removed
from the list are stopped and deleted on the next run. Spans go to
`otel_otlp_endpoint`.

`workflow_run_traces` in `vars.yml`: `repos` (whose finished runs are
traced), `on_calendar` (how often to look) and `skip_workflows` (workflow
names never traced). The first poll on a fresh host only records the time;
runs that finished before it are never sent.

## Secrets

`github_dispatch_token` (1Password): a fine-grained token with only Actions
read/write on the listed repos (run tracing needs only read, so the repos in
`workflow_run_traces.repos` must be among them). Stored in a root-only file
and passed to the services as a systemd credential.

## Depends on

Outgoing HTTPS to GitHub; the workflows themselves run on the
[github-runner](github-runner.md).

## Telemetry and health

**In Honeycomb**

Dataset `workflow-timers`: one `dispatch workflow` span per start
(service.namespace `homelab`; service.version is the last commit of the
playbook and its scripts). Attributes: `workflow_timer.name`,
`workflow_timer.trigger` (the timer unit, or `manual`),
`workflow_timer.tries`, `cicd.pipeline.name`, `cicd.pipeline.run.id` and
`.url.full`, `vcs.repository.name`, `vcs.ref.head.name`,
`http.response.status_code`, `error.type`. A failed start is an error span
with GitHub's message. Sent by `/usr/local/libexec/otel-span`; if the
collector is down the start still happens and the journal notes the lost
span.

Dataset `notes-workflows` (`<repo>-workflows` for another repo): one trace
per finished run attempt, root span = the run, children = jobs, grandchildren
= steps, with `cicd.pipeline.*`, `github.run.*` (including `queued_ms` and
`traced_after_ms`, the poll delay), `github.job.*` and `github.step.*`.
service.version is the commit the run ran. Ids are built from the repo, run
id and attempt, the same recipe as the notes scripts' `tracing.py`, so their
spans land in the same trace. Never note text.

Dataset `workflow-timers`: one `trace workflow runs` span per poll with
`trace_workflow_runs.runs.*` counts (`listed`, `sent`, `already_sent`,
`skipped_workflow`, `before_start`, `failed`), `spans_sent`, `max_delay_ms`,
`oldest_unsent_age_s` and `remembered`. A poll where GitHub or the collector
failed is an error span; the runs it couldn't send are tried again next poll.

**Only on trixie**

The journal (`journalctl -u 'workflow-timer-*'`, `journalctl -u
trace-workflow-runs`) has the same result lines and any retry messages. `systemctl list-timers` shows the last and next run.

## Operating it

```sh
systemctl list-timers 'workflow-timer-*'
journalctl -u 'workflow-timer-*' --since today
sudo systemctl start workflow-timer-notes-consolidate.service

systemctl list-timers trace-workflow-runs.timer
journalctl -u trace-workflow-runs --since today
# Send one run by hand (e.g. one missed while the collector was down), with
# the service's collector settings:
sudo env $(systemctl show -p Environment --value trace-workflow-runs.service) \
  /usr/local/libexec/trace-workflow-runs --run RUN_ID Meowakin/notes
# Print the last day's traces without sending anything:
sudo /usr/local/libexec/trace-workflow-runs --dry-run Meowakin/notes
```

Run by hand, the script reads the token from `/etc/workflow-timers/github-token`
(hence `sudo`).

HTTP 401 (in the journal, or as `http.response.status_code` on an error span
in Honeycomb) means the token expired: replace it in 1Password and
rerun the playbook.

## Decisions

[0018](../decisions/0018-start-workflows-from-timers-on-trixie.md),
[0029](../decisions/0029-telemetry-for-systemd-units-and-ansible-changes.md),
[0030](../decisions/0030-trace-workflow-runs-from-a-timer-on-trixie.md)
