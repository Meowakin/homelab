# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, Copilot and others)
working in this repo. The [README](README.md) is the full reference; this file
restates what matters most. Where they differ, the README wins, and this file
should be fixed to match.

## This repo is public

**Meowakin/homelab is a public GitHub repository.** Anything committed here can
be read, copied and indexed by anyone, and stays in the git history even after
it is deleted. Treat every commit, PR description, issue and comment as
published to the internet.

Never commit, paste or print into a tracked file, a commit message, a PR or an
issue:

- **Secrets of any kind**: API keys, tokens, passwords, private keys,
  certificates, session cookies, `.env` contents, runner registration tokens.
- **Secret files, even encrypted**: Ansible Vault files, vault passwords, the
  1Password service account token, SSH keys, OpenTofu state (`*.tfstate`) or
  `*.tfvars`. An encrypted file in a public repo can be attacked offline
  forever.
- **Personal data**: note or transcript content, email addresses, phone
  numbers, real names beyond the GitHub username, locations, account IDs.
- **Network details beyond what is already public**: no new internal
  hostnames, IPs, MAC addresses, Wi-Fi names, router details or port layouts.
  Reuse only what the repo already contains.

Before committing, check the diff (`git diff --staged`) for any of the above.
`.gitignore` blocks common secret files as a backstop, not a guarantee. If
something sensitive is committed, stop and tell the person: removing it from
history is not enough, the secret has to be rotated.

## Secrets model

- Secrets live in the **Homelab** vault in 1Password, and nowhere else. Each
  is a Password item named exactly like the Ansible variable that uses it.
- `ansible/inventories/home/group_vars/all/vars.yml` reads them with the
  `community.general.onepassword` lookup at run time.
- The dev container signs in with a read-only 1Password service account token
  at `%USERPROFILE%\.ansible\homelab_op_token` on the person's PC, mounted
  read-only into the container (`.devcontainer/shell-init.sh` puts it in
  `OP_SERVICE_ACCOUNT_TOKEN`). Never read, print or copy it.
- Ansible Vault was removed (PR 44). Don't reintroduce it, and don't add any
  other way of storing secrets in the repo.
- To add a secret: the person creates the item in 1Password; you add a lookup
  line in `vars.yml`. Never put a value, even a placeholder that looks real,
  in the repo.

## Principles

Every change follows these. When something can't yet, add it to "Known gaps"
in the README.

1. **Everything is code.** Users, packages, config, firewall rules, containers
   and secrets are defined here and applied by Ansible. Nothing on the host is
   changed by hand; an unavoidable manual step is written down in the README
   and tracked as an issue.
2. **One click to rebuild or tear down.** `ansible-playbook ansible/site.yml`
   brings a fresh host to the full working state. Every playbook is safe to
   rerun: a second run makes no changes.
3. **As few tools as possible.** Before adding a tool, check whether Debian,
   Ansible, 1Password, Docker Compose, GitHub or OpenTofu (Honeycomb boards
   and triggers only) can already do the job.
4. **Nothing exposed to the internet.** Services listen on localhost or the
   LAN only. Anything talking to the outside world connects outward.
5. **Playbooks are environment-agnostic.** Target the `homelab` group, never a
   host by name. No IPs, usernames, repo names or disk layouts in playbooks;
   those live in the inventory (`ansible/inventories/<env>/`). Playbooks
   assert the inventory values they need.

## Observability conventions

For instrumentation decisions (what gets a span, which attributes, how to
record errors, sampling), follow Honeycomb's
[`otel-instrumentation` skill](https://github.com/honeycombio/agent-skills/blob/main/honeycomb/skills/otel-instrumentation/SKILL.md). Where
the skill and the rules below differ, the skill wins, except for the limits on
secrets and note or transcript content, which always apply.

- **Wide events: add attributes freely.** When touching anything that emits
  telemetry, add any attribute that might help answer a question later
  (inputs, settings, versions, sizes, counts, sub-step durations, code paths,
  correlating IDs). An unused attribute costs nothing; a missing one can't be
  added to past events. The only limits:
  - **Never a secret**, or anything that might hold one (a token, a `.env`
    value, an `-e` value). Attributes reach Honeycomb as plain text.
  - **Never note or transcript content.** Names, sizes and timings only.
  - **Changing values go in attribute values, not names**
    (`host.name = "trixie"`, not `trixie.up = true`).
- Use OpenTelemetry semantic convention names first; prefix invented names
  with the service name (`whisper.*`).
- Every container has a Docker `healthcheck:`.
- Every service sets `service.name` and `service.version`, and everything
  the homelab sends sets `service.namespace` (`otel_service_namespace`,
  `homelab`): trixie's collector routes by it, and data without it lands in
  Honeycomb's `test` environment, not the homelab's.

## Working in the repo

- Ansible runs in the VS Code dev container with the pinned versions in
  `requirements.txt` and `requirements.yml`. Preview with `--check --diff`.
- When you change how something works, update the README in the same change.

## Definition of done

A change is done when all of these hold, or the PR says which one doesn't
and why:

1. **It works and reruns cleanly.** Previewed with `--check --diff` (or run)
   where you can; otherwise the PR says exactly what to run. A second run of
   any playbook changes nothing.
2. **It's instrumented, where at all possible.** Anything new or changed that
   runs (a service, a container, a script, a systemd unit, a timer, a
   playbook) sends telemetry through the collector on trixie, following the
   observability conventions above: a span per unit of work with the inputs,
   result and errors marked; `service.name`, `service.version` and (if ours)
   `service.namespace`; a Docker health check for containers. Plain systemd
   units without an SDK use `/usr/local/libexec/otel-span`
   (`ansible/tasks/otel-span.yml`). Something that really can't be
   instrumented yet is listed under "Not instrumented yet" in the README,
   with the reason.
3. **Its telemetry is checked**, when it can be: a test run's span or metric
   is visible in Honeycomb with the expected attributes, or the PR says what
   to look for after deploying.
4. **Lint passes**: `ansible-lint` for playbooks.
5. **Docs match**: the README, `docs/services/` and `docs/decisions/` (next
   section), and "Known gaps" for anything left undone.
6. **The public-repo rules hold**: the diff has no secrets, personal data or
   new network details.

## Keep docs/ current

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
- The public-repo rules above apply here too: no secrets, personal data or
  new hostnames or IPs.
