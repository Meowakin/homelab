# 0030. Trace finished workflow runs from a timer on trixie, not from a GitHub workflow

- **Status:** Accepted
- **Date:** 2026-12-16
- **Sources:** owner's approval in the notes restructure planning thread
  (2026-12-16), notes `.github/workflows/trace-runs.yml`,
  `ansible/files/trace-workflow-runs.py`

## Context

Every notes workflow run becomes one trace in Honeycomb (dataset
`notes-workflows`): the run, its jobs and its steps, with the scripts' own
spans joined in by shared ids. The outline can only be built after a run
ends, so the notes repo had a separate workflow, "Send run traces to
Honeycomb" (`trace-runs.yml`), started by GitHub's `workflow_run` event after
each traced run. That cost one extra Actions run for every run it described
(about 25 a day), each spending 7 to 9 seconds on job setup on trixie's
self-hosted runner, which the notes workflows share, and doubling the length
of the Actions list.

## Decision

- A systemd timer on trixie (`trace-workflow-runs.timer`, every
  `workflow_run_traces.on_calendar`, 5 minutes today) lists the latest
  finished runs of the repos in `workflow_run_traces.repos` and sends each run
  attempt it hasn't sent yet as a trace. The script moved from the notes repo
  (`trace-run.py`) to `ansible/files/trace-workflow-runs.py` with the same
  trace shape, attributes and id recipe, so the notes scripts' spans still
  join the same trace.
- It reuses the workflow timers' token (`github_dispatch_token`, Actions
  read/write on the notes repo; it only needs read) and their sandboxing, in
  the same playbook. Which runs were sent is kept in a systemd
  `StateDirectory`, so restarts don't send twice. The first poll on a fresh
  host sends nothing older than itself.
- Each poll sends one `trace workflow runs` span to `workflow-timers` with
  counts and any error, following
  [0029](0029-telemetry-for-systemd-units-and-ansible-changes.md).
- The owner accepted that traces now arrive up to one poll (about 5 minutes)
  after a run ends: "I'd rather the traces be late over spinning up a new
  container just for that purpose."

## Alternatives considered

- **Keep the workflow:** no delay, but one extra run and 7 to 9 s of runner
  time per traced run.
- **A final step or job inside each notes workflow:** a run can't describe
  itself until it has ended, and every workflow would need the same step
  **(inferred)**.
- **A GitHub webhook to trixie:** would need something reachable from the
  internet, against principle 4.

## Consequences

- No extra Actions runs; the notes repo loses `trace-runs.yml` (a notes PR
  after this is deployed).
- Run traces are up to 5 minutes late. Joining a run's trace to the timer's
  `dispatch workflow` span (traceparent) is still separate work.
- Adding a notes workflow needs no change here: every finished run is traced
  unless its name is in `workflow_run_traces.skip_workflows`.
- If trixie is off for more than a few days, runs older than the last 100
  aren't traced; `trace-workflow-runs --run ID` sends one by hand.
- The deploy order matters once: remove the notes workflow, then run the
  playbook, so no run is traced by both.
