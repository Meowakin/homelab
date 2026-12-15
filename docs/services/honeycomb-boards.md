# honeycomb-boards (Terraform)

## What it does

Defines Honeycomb boards and their queries as Terraform, so they can be
reviewed and rebuilt. Boards today: **Homelab health** (containers' health,
restarts and uptime; disk, memory and CPU per host; collector exports;
Ansible runs and failed tasks) and **Whisper**.

## Where it runs

In the [dev container](dev-container.md), started fresh for each run by
`ansible/honeycomb.yml` (on `localhost`). It only talks to Honeycomb's API;
nothing runs on trixie. Code in `terraform/honeycomb/`.

## Configuration

- Terraform and provider `honeycombio/honeycombio` pinned in `versions.tf`,
  the `Dockerfile` and `.terraform.lock.hcl`.
- Dataset slugs from `vars.yml` (`honeycomb_*_dataset`), API host from
  `honeycomb_endpoint`.
- `TF_DATA_DIR` in `/tmp` inside the container; `CHECKPOINT_DISABLE=1`.
- State: local `terraform/honeycomb/terraform.tfstate` on the desktop,
  gitignored.

## Secrets

`honeycomb_config_key` (1Password), a configuration key for the `test`
environment, passed only as `HONEYCOMB_API_KEY`. Must differ from the ingest
key.

## Depends on

Honeycomb's API, 1Password, the dev container.

## Telemetry and health

**In Honeycomb**

Terraform's own traces (init, plan, apply) go to the `Terraform CLI`
dataset through the collector when the dev container has a collector
address. They are not linked to the Ansible run that started them.

**Only on the desktop**

Terraform's plan and apply output in the terminal, and its local state file.

## Operating it

```sh
ansible-playbook ansible/honeycomb.yml --check   # plan
ansible-playbook ansible/honeycomb.yml           # apply; prints board URLs
```

See `terraform/honeycomb/README.md` for running Terraform by hand and
recovering lost state.

## Decisions

[0013](../decisions/0013-honeycomb-boards-as-terraform.md)
