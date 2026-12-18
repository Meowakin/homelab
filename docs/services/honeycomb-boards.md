# honeycomb-boards (Honeycomb as code, OpenTofu)

## What it does

Defines the homelab's Honeycomb boards, their queries and its triggers
(alerts) as OpenTofu code, so they can be reviewed and rebuilt. Boards today:
**Homelab health** (containers' health, restarts and uptime; disk, memory
and CPU per host; collector exports; Ansible runs and failed tasks) and
**Whisper**. Triggers: **a container is unhealthy** and **no data from
Whisper**, both emailing one recipient.

## Where it runs

In the [dev container](dev-container.md), started fresh for each run by
`ansible/honeycomb.yml` (on `localhost`). It only talks to Honeycomb's API;
nothing runs on trixie. Code in `opentofu/honeycomb/`. Everything it manages
is in the Honeycomb environment `homelab`.

## Configuration

- OpenTofu and provider `honeycombio/honeycombio` pinned in `versions.tf`,
  the `Dockerfile` (`TOFU_VERSION`) and `.terraform.lock.hcl`.
- `honeycomb_environment` in `vars.yml`: the plan stops unless
  the configuration key belongs to it and can manage boards, queries,
  triggers and recipients (`environment.tf`).
- Dataset slugs from `vars.yml` (`honeycomb_*_dataset`), API host from
  `honeycomb_endpoint`.
- Triggers (`triggers.tf`): how often they run and how far back they look
  are `trigger_frequency` and `trigger_window` there. The free plan allows
  only these 2 across all environments.
- `TF_DATA_DIR` in `/tmp/opentofu/honeycomb` inside the container.
- State: local `opentofu/honeycomb/terraform.tfstate` on the desktop,
  gitignored. It holds object IDs, query specs and the alert email address.

## Secrets

- `honeycomb_config_key` (1Password): a configuration key for the `homelab`
  environment, passed only as `HONEYCOMB_API_KEY`. Must differ from the
  ingest key.
- `honeycomb_alert_email` (1Password): where alerts go. Personal data, not a
  secret; passed only as `TF_VAR_alert_email` and marked sensitive.

## Depends on

Honeycomb's API, 1Password, the dev container. The triggers need data
flowing from the [otel-collector](otel-collector.md) into `homelab`.

## Telemetry and health

**In Honeycomb**

OpenTofu's own traces (init, plan, apply) go to the `OpenTofu CLI`
dataset through the collector when the dev container has a collector
address. They are not linked to the Ansible run that started them. The two
triggers are this stack's output, not its health: they watch the rest of
the homelab.

**Only on the desktop**

OpenTofu's plan and apply output in the terminal, and its local state file.

## Operating it

```sh
ansible-playbook ansible/honeycomb.yml --check   # plan
ansible-playbook ansible/honeycomb.yml           # apply; prints board URLs
```

See `opentofu/honeycomb/README.md` for creating the environment and its
keys, running OpenTofu by hand and recovering lost state.

## Decisions

[0013](../decisions/0013-honeycomb-boards-as-terraform.md) (superseded),
[0024](../decisions/0024-opentofu-instead-of-terraform.md),
[0025](../decisions/0025-dedicated-honeycomb-environment.md),
[0026](../decisions/0026-alert-only-on-out-of-sight-failures.md)
