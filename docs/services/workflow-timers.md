# workflow-timers

## What it does

Starts GitHub Actions workflows on a schedule by calling GitHub's "run
workflow" API, because GitHub's own scheduler ran them hours late or not at
all. Today it starts the notes repo's "Collect transcripts" (hourly at :41)
and "Consolidate notes" (21:00 America/New_York).

## Where it runs

trixie, as systemd units `workflow-timer-<name>.timer` and
`workflow-timer-<name>.service`, deployed by `ansible/workflow-timers.yml`.
The services run `/usr/local/libexec/dispatch-workflow`
(`ansible/files/dispatch-workflow.py`, Python standard library only) as a
`DynamicUser`.

## Configuration

`workflow_timers` in `vars.yml`: `name`, `repo`, `workflow` and `on_calendar`
(a systemd calendar time with a time zone); optional `ref` (default `main`)
and `send_traceparent` (default false: pass the trace context to the workflow
as the input `traceparent`, which the workflow must declare). Entries removed
from the list are stopped and deleted on the next run. Spans go to
`otel_otlp_endpoint`.

## Secrets

`github_dispatch_token` (1Password): a fine-grained token with only Actions
read/write on the listed repos. Stored in a root-only file and passed to the
services as a systemd credential.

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

**Only on trixie**

The journal (`journalctl -u 'workflow-timer-*'`) has the same result lines
and any retry messages. `systemctl list-timers` shows the last and next run.

## Operating it

```sh
systemctl list-timers 'workflow-timer-*'
journalctl -u 'workflow-timer-*' --since today
sudo systemctl start workflow-timer-notes-consolidate.service
```

HTTP 401 (in the journal, or as `http.response.status_code` on an error span
in Honeycomb) means the token expired: replace it in 1Password and
rerun the playbook.

## Decisions

[0018](../decisions/0018-start-workflows-from-timers-on-trixie.md),
[0029](../decisions/0029-telemetry-for-systemd-units-and-ansible-changes.md)
