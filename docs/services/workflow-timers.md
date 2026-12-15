# workflow-timers

## What it does

Starts GitHub Actions workflows on a schedule by calling GitHub's "run
workflow" API, because GitHub's own scheduler ran them hours late or not at
all. Today it starts the notes repo's "Collect transcripts" (hourly at :41)
and "Consolidate notes" (21:00 America/New_York).

## Where it runs

trixie, as systemd units `workflow-timer-<name>.timer` and
`workflow-timer-<name>.service`, deployed by `ansible/workflow-timers.yml`.
The services run `/usr/local/libexec/dispatch-workflow` as a `DynamicUser`.

## Configuration

`workflow_timers` in `vars.yml`: `name`, `repo`, `workflow` and `on_calendar`
(a systemd calendar time with a time zone). Entries removed from the list are
stopped and deleted on the next run.

## Secrets

`github_dispatch_token` (1Password): a fine-grained token with only Actions
read/write on the listed repos. Stored in a root-only file and passed to the
services as a systemd credential.

## Depends on

Outgoing HTTPS to GitHub; the workflows themselves run on the
[github-runner](github-runner.md).

## Telemetry and health

**In Honeycomb**

Nothing. Dispatches are not instrumented, so a failed start (expired token,
GitHub errors after retries) is not visible there.

**Only on trixie**

What each start said, including the HTTP status, is in the journal:
`journalctl -u 'workflow-timer-*'`. `systemctl list-timers` shows the last
and next run.

## Operating it

```sh
systemctl list-timers 'workflow-timer-*'
journalctl -u 'workflow-timer-*' --since today
sudo systemctl start workflow-timer-notes-consolidate.service
```

HTTP 401 in the journal means the token expired: replace it in 1Password and
rerun the playbook.

## Decisions

[0018](../decisions/0018-start-workflows-from-timers-on-trixie.md)
