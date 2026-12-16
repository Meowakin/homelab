# 0012. Trace every Ansible run with the opentelemetry callback

- **Status:** Accepted
- **Date:** 2026-12-09 (PR #41, closes #33)
- **Sources:** #33, PR #41, PR #44, #46, `ansible.cfg`, `ansible/callback_plugins/run_context.py`

## Context

Deploys should show up in Honeycomb next to the services they change, as a
first step toward CI/CD observability (#33).

## Decision

- `community.general.opentelemetry` is enabled in `ansible.cfg`, gated on
  `ANSIBLE_OPENTELEMETRY_ENABLED`, which only the dev container sets (with
  the collector address and a 5 s export timeout).
- One trace per run, one span per task per host, service `ansible`.
- **No secrets in spans:** `disable_logs = true`, so task results are never
  sent. Arguments are sent as written, before templating.
- A local callback, `run_context.py`, adds run details as resource
  attributes: check/diff mode, playbooks, limit, tags, the *names* of `-e`
  variables (never values), git branch and dirtiness, whether the dev
  container is up to date, tool versions.
- If the collector is unreachable, the run still succeeds and the trace is
  dropped.
- community.general 14.1.0's callback crashes on tasks with a literal URL;
  `.devcontainer/patch-otel-callback.py` fixes that line at image build and
  fails the build once upstream changes it (upstream report linked in the
  patch).

## Consequences

- "changed" isn't distinguished from "ok" in spans yet (#46). *Update
  2026-12-15:* `task_changes.py` adds it, plus per-run counts, by wrapping
  the callback's methods in memory at run time rather than patching its
  file. See [0029](0029-telemetry-for-systemd-units-and-ansible-changes.md).
- Terraform's own traces aren't linked into the Ansible trace (no task span
  ID exists while the task runs).
