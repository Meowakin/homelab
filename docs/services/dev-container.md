# dev-container (the control environment)

## What it does

The only place Ansible and OpenTofu run. Every playbook, including the
OpenTofu stack, is started from its terminal.

## Where it runs

On the Windows desktop, in Docker Desktop, opened with VS Code's "Reopen in
Container". The repo is mounted at `/work`.

## Configuration

- Image: root `Dockerfile` (a slim Python base image), with pinned ansible-core,
  ansible-lint and OpenTelemetry packages (`requirements.txt`), collections
  (`requirements.yml`), OpenTofu (checksum-verified) and the 1Password CLI
  `op` (signing-key fingerprint checked).
- `.devcontainer/devcontainer.json`: docker-outside-of-docker
  (`moby: false`); `remoteEnv` turns on Ansible tracing and sets the
  collector's OTLP endpoint, protocol and timeout.
- `.devcontainer/shell-init.sh`: exports the 1Password token, refreshes
  `service.version` (`git describe --dirty`) and sets
  `service.namespace=homelab` (for the collector's routing) before every
  prompt, and warns
  when the image is older than its `Dockerfile` or requirements.
- `.devcontainer/patch-otel-callback.py`: fixes a URL bug in the
  opentelemetry callback at build time.
- `ansible.cfg`: inventory, callbacks (`community.general.opentelemetry`,
  `run_context`, `task_changes`).

## Secrets

- The 1Password service account token, mounted read-only from
  `%USERPROFILE%\.ansible\homelab_op_token`. It can only read the Homelab
  vault. Never read, print or copy it.
- The SSH key is not mounted: VS Code forwards the Windows ssh-agent.

## Depends on

Docker Desktop, VS Code, the Windows ssh-agent with the Ansible key loaded,
1Password (Homelab vault), and the collector on trixie for traces (optional).

## Telemetry and health

**In Honeycomb**

- Each Ansible run is one trace in dataset `ansible`: one span per task per
  host, with run details from `ansible/callback_plugins/run_context.py` on
  every span (all as text, so booleans are filtered as `"true"`).
  `ansible/callback_plugins/task_changes.py` adds `ansible.task.changed` to
  each task and `ansible.tasks.*` counts (numbers) plus `ansible.changed` to
  the root span (#46). The callback builds the trace when the run ends, so an
  interrupted run sends nothing.
- OpenTofu runs are traced as `OpenTofu CLI` (see
  [honeycomb-boards](honeycomb-boards.md)).
- Container rebuilds are not traced (#45).

**Only on the desktop**

- Ansible's and OpenTofu's terminal output; nothing is written to a log
  file.

## Operating it

- After `Dockerfile`, `devcontainer.json` or requirements change (also by
  switching branches): "Dev Containers: Rebuild Container".
- Check 1Password: `op whoami`, `op item list --vault Homelab`.
- Preview any playbook with `--check --diff`.

## Decisions

[0002](../decisions/0002-run-ansible-only-from-the-dev-container.md),
[0005](../decisions/0005-passphrase-protected-key-through-ssh-agent.md),
[0007](../decisions/0007-secrets-in-1password.md),
[0012](../decisions/0012-trace-ansible-runs.md),
[0024](../decisions/0024-opentofu-instead-of-terraform.md)
