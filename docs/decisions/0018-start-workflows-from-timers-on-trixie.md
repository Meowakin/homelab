# 0018. Start the notes workflows from systemd timers on trixie, not GitHub's scheduler

- **Status:** Accepted
- **Date:** 2026-12-11 (PR #42)
- **Sources:** PR #42, `ansible/workflow-timers.yml`, README "Timers that start GitHub workflows"

## Context

GitHub's `on: schedule` is best effort. In December 2026 it started the notes
repo's nightly consolidation 12 to 17 hours late and skipped most hourly
transcript collections, while runs started by hand always worked.

## Decision

- trixie gets one systemd timer per entry in `workflow_timers` (inventory).
  Each starts a one-shot service that calls GitHub's "run workflow" API once,
  retrying network errors for about 2 minutes.
- The token is a fine-grained GitHub token with only **Actions: read and
  write** on the listed repos (`github_dispatch_token` in 1Password). systemd
  hands it to the service as a credential from a root-only file, so it is
  never in a unit file, command line or the journal. The service runs as a
  throwaway `DynamicUser`.
- Times carry a time zone, so they stay right across daylight saving; missed
  runs start when trixie is back on.
- The notes workflows have no `schedule:` of their own any more (notes PR 39);
  these timers are the only scheduled trigger.
- Timers removed from the inventory are stopped and deleted.

## Alternatives considered

- Keep GitHub's scheduler: unreliable, and the jobs run on trixie's runner
  anyway, so they can't run while trixie is off.
- Run the jobs directly from cron on trixie: not discussed **(inferred:
  keeping them as workflows keeps their logs, history and the "Run workflow"
  button in GitHub)**.

## Consequences

- When the token expires, runs fail with HTTP 401 in the journal; replace it
  in 1Password and rerun the playbook.
