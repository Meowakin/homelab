# 0029. Plain systemd units send spans with a small script; Ansible "changed" is added by wrapping the callback in memory

- **Status:** Accepted
- **Date:** 2026-12-15
- **Sources:** #46, homelab instrumentation audit (2026-12-15, findings 3
  and 8, implementation step D), owner's review of the audit, `AGENTS.md`
  "Definition of done"

## Context

The audit found two blind spots:

- The workflow timers and the GitHub runner service sent nothing. The timers
  exist because GitHub skipped or delayed scheduled runs, yet a failed start
  (expired token, GitHub errors after retries) only reached the journal.
- Ansible traces said `ok` for every successful task, so a run that changed
  nothing looked the same as one that rebuilt a service (#46). The value lives
  inside community.general's `opentelemetry` callback, which this repo
  already patches once for a crash (`.devcontainer/patch-otel-callback.py`).

The owner approved both fixes, asked that upstream code not be patched unless
strictly necessary, and asked for a definition of done saying everything is
instrumented where possible.

## Decision

- **Plain systemd units send spans with `/usr/local/libexec/otel-span`**
  (`ansible/files/otel-span.py`, installed by `ansible/tasks/otel-span.yml`).
  It is a Python script using only the standard library: it posts one span as
  OTLP/HTTP JSON to the trixie collector, reads the standard `OTEL_*`
  variables, and never fails its caller.
- **The workflow dispatch script is now Python** (`dispatch-workflow.py`),
  replacing the shell script around curl. It keeps the same behavior (5 tries
  30 s apart for network errors and GitHub 5xx, token from the systemd
  credential) and adds one `dispatch workflow` span per start, with GitHub's
  answer, the tries it took, and the run ID and link (the API's
  `return_run_details`). An opt-in `send_traceparent` passes the trace
  context to the workflow, following [0023](0023-server-side-and-user-side-instrumentation.md):
  the homelab instruments the start, the notes repo its own work.
- **The runner reports each stop through `ExecStopPost=`**, not `OnFailure=`.
  With `Restart=always` and a 10 s delay, systemd never puts the runner in
  the failed state (it restarts it first), so `OnFailure=` would never fire.
  `ExecStopPost=` runs after every stop with systemd's reason, so crashes and
  restarts both show up, and a clean stop is a normal span.
- **Ansible's "changed" comes from a local callback, `task_changes.py`,
  that wraps the upstream callback's methods in memory at run time.** No file
  in the collection is edited. It adds `ansible.task.changed` per task,
  `ansible.tasks.*` counts and `ansible.changed` on the root span, and a
  message for failed loops (ansible-core 2.22's loop items no longer carry
  `failed`, so upstream leaves it empty). If upstream renames a wrapped
  method, the run warns and the trace goes out without these attributes.
- **Definition of done** in `AGENTS.md`: new or changed things that run are
  instrumented where possible, or listed under "Not instrumented yet" with
  the reason.

## Alternatives considered

- **curl in the shell script, as the audit first suggested** (like
  `heartbeat.sh`): building JSON, timing and reading GitHub's answer in `sh`
  is fragile, and Python is already on every host Ansible manages, so it adds
  no tool.
- **An OpenTelemetry SDK on the host**: a pip install outside Debian's
  packages for two scripts that send one span each.
- **Shipping the journal instead**: needs a journald receiver the collector
  image can't run (README, "Not instrumented yet"), and log lines are not
  wide events.
- **For "changed": another file patch** next to the `geturl` fix: simpler,
  but it is the upstream patching the owner wanted to avoid, and it fails
  the image build whenever upstream moves the code. **Contributing it
  upstream** (#46 option 1) is still worth doing, and would let this callback
  go; it doesn't help until a release ships. **Run details as resource
  attributes**, like `run_context.py`: they are the same on every span, so
  they can't carry per-task values.

## Consequences

- Workflow starts and runner stops are visible in Honeycomb as datasets
  `workflow-timers` and `github-runner`; a failed start is an error span, so
  it can feed a trigger or a board later.
- Board queries can graph changed tasks per run and find tasks that change
  on every run (not idempotent), without relational fields.
- `task_changes.py` depends on the names of three upstream methods; a
  community.general upgrade needs a test run that checks the attributes are
  still there **(inferred)**: the warning only shows in the console.
- The runner's `service.version` is our config's commit, not the runner's
  release, because the runner updates itself.
- The runner reports only when it stops: a runner that hangs while still
  running, or loses its connection to GitHub, still shows only on GitHub's
  runners page.
