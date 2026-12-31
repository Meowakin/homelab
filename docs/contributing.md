# Making a change

How a change to this repo gets finished, for people and AI agents alike. Rules
only for agents are in [AGENTS.md](../AGENTS.md).

Ansible runs in the VS Code dev container ([how](../README.md#running-ansible)).
Preview any playbook with `--check --diff`.

## Definition of done

A change is done when all of these hold, or the PR says which one doesn't
and why:

1. **It works and reruns cleanly.** Previewed with `--check --diff` (or run)
   where you can; otherwise the PR says exactly what to run. A second run of
   any playbook changes nothing.
2. **It's instrumented, where at all possible.** Anything new or changed that
   runs (a service, a container, a script, a systemd unit, a timer, a
   playbook) sends telemetry through the collector on trixie, following the
   [observability conventions](../README.md#observability-honeycomb): a span
   per unit of work with the inputs, result and errors marked; `service.name`, `service.version` and (if ours)
   `service.namespace`; a Docker health check for containers. Plain systemd
   units without an SDK use `/usr/local/libexec/otel-span`
   (`ansible/tasks/otel-span.yml`). Something that really can't be
   instrumented yet is listed under "Not instrumented yet" in the README,
   with the reason.
3. **Its telemetry is checked**, when it can be: a test run's span or metric
   is visible in Honeycomb with the expected attributes, or the PR says what
   to look for after deploying.
4. **Lint passes**: `ansible-lint` for playbooks.
5. **Docs match**: the README, `docs/services/` and `docs/decisions/` (see
   [Keep the docs current](#keep-the-docs-current)), and "Known gaps" for
   anything left undone.
6. **The [public-repo rules](../AGENTS.md#this-repo-is-public) hold**: the diff
   has no secrets, personal data or new network details.

## Keep the docs current

When you change how something works, update the README in the same PR.

`docs/decisions/` (one record per decision) and `docs/services/` (one page
per service or host) must match the environment. In the same PR as any
infrastructure change (a playbook, stack, firewall rule, secret, host,
tool, or telemetry setup):

- **Update the affected `docs/services/` page**, or add one for a new
  service and list it in `docs/services/README.md`. Remove or mark pages for
  services that are gone.
- **Add a decision record** in `docs/decisions/` when the change makes or
  reverses a choice (a new tool, a new way of doing something, a trade-off).
  Copy `template.md`, take the next number, and add it to the index. When it
  replaces an earlier decision, mark the old one `Superseded by NNNN`; don't
  rewrite its reasoning.
- **Name settings, not their values.** Docs (the README, `docs/services/`,
  stack READMEs, board and trigger text) point to the setting that controls
  something (an inventory variable, a compose key such as `interval:`, a
  constant in a script, a local in OpenTofu) instead of stating its current
  value: no intervals, schedules, timeouts, sizes, retry counts or current
  variable values. Then a setting can be tuned without the docs falling out
  of date. Decision records are the exception: they may quote the values
  chosen at the time, as history. Text that OpenTofu sends to Honeycomb can
  interpolate a local (`${local.trigger_window / 60}`) instead.
- Mark any reason you are assuming rather than quoting from the person, an
  issue or a PR as **(inferred)**.
- The [public-repo rules](../AGENTS.md#this-repo-is-public) apply here too:
  no secrets, personal data or new hostnames or IPs.
