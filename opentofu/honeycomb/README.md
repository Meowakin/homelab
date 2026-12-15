# Honeycomb as code

OpenTofu stack for Honeycomb boards, their queries and the triggers (alerts).
Everything lives in the dedicated **`homelab`** Honeycomb environment; the
plan stops if the configuration key belongs to any other environment
(`environment.tf`).

- **Homelab health** board (`health-board.tf`): every stack at a glance.
  Docker health checks, restarts and uptime per container, disk, memory and
  CPU per host, the collector's exports, and Ansible runs and failed tasks.
- **Whisper** board (`whisper-board.tf`): the speech-to-text service in detail.
- **Two triggers** (`triggers.tf`), emailing the address in 1Password:
  *a container is unhealthy*, and *no data from Whisper* for 10 minutes. The
  free plan allows only 2 triggers across all environments; see
  [decision 0026](../../docs/decisions/0026-alert-only-on-out-of-sight-failures.md)
  before adding or changing one.

It runs on the desktop, inside the dev container, driven by Ansible. Nothing
about it lives on the mini-PC: OpenTofu only talks to Honeycomb's API, so
it is started from scratch for each run and nothing needs to stay running.

| File | What it is |
| --- | --- |
| `versions.tf` | OpenTofu and provider version pins |
| `providers.tf` | The `honeycombio` provider (credentials come from the environment only) |
| `variables.tf` | Dataset slugs, the environment's slug, the alert email address |
| `environment.tf` | Stops the plan unless the key is for the right environment and has the needed permissions |
| `health-board.tf` | The Homelab health board |
| `whisper-board.tf` | The Whisper board: one query spec per panel, then the board |
| `triggers.tf` | The email recipient and the two triggers |
| `columns.tf` | Columns some queries name before any data has created them (rare events: a transcribed note, a failed export) |
| `modules/query-panel/` | A query plus its annotation (panel name and description) |
| `outputs.tf` | The boards' URLs |
| `.terraform.lock.hcl` | Provider checksums (committed) |

Tool choices: **OpenTofu** (`tofu`), pinned in the `Dockerfile` and in
`versions.tf`
([decision 0024](../../docs/decisions/0024-opentofu-instead-of-terraform.md));
provider
[`honeycombio/honeycombio`](https://search.opentofu.org/provider/honeycombio/honeycombio/latest)
`~> 0.58.0`, the same provider Honeycomb publishes for Terraform. Boards are
`honeycombio_flexible_board` (classic boards are being retired). The files
keep the `.tf` extension and the `terraform {}` block: that is the language's
name, which OpenTofu reads as is.

## Plan and apply

In the dev container terminal (rebuild the container first if the
`Dockerfile` changed, so OpenTofu is installed):

```sh
ansible-playbook ansible/honeycomb.yml --check   # tofu plan: shows whether anything would change
ansible-playbook ansible/honeycomb.yml           # tofu apply
```

The playbook prints the boards' URLs at the end. Each run does a fresh
`tofu init`, with providers downloaded to `/tmp/opentofu/honeycomb` inside
the container (`TF_DATA_DIR`), so the repo folder only holds the config, the
lock file and the state.

Apply only after the collector has sent data to the environment for a few
minutes: Honeycomb refuses a query or trigger on a dataset it hasn't seen
yet, or a column it doesn't know. Columns that only appear with a rare event
are created up front in `columns.tf`; when a new query names one, add it
there. An apply that fails part-way can simply be run again: it creates
what is still missing.

To see the full plan output, add `-v`. To run OpenTofu by hand, for
example `tofu import` or `tofu state list`:

```sh
export HONEYCOMB_API_KEY="$(op read 'op://Homelab/honeycomb_config_key/password')"
export TF_VAR_alert_email="$(op read 'op://Homelab/honeycomb_alert_email/password')"
export TF_DATA_DIR=/tmp/opentofu/honeycomb
cd opentofu/honeycomb
tofu init && tofu plan
unset HONEYCOMB_API_KEY TF_VAR_alert_email
```

## The environment and its keys

The homelab has its own Honeycomb environment, `homelab`
([decision 0025](../../docs/decisions/0025-dedicated-honeycomb-environment.md)),
so experiments in `test` can't show up on its boards and this stack's key
can't touch them. Creating an environment needs a team-level management key,
so it is a one-time step in the UI rather than code:

1. In Honeycomb, open **Environments** (the environment menu, *Manage
   Environments*) and create **`homelab`**. Check that its slug is `homelab`.
2. In that environment's **API Keys**, create an **ingest key** named
   `homelab-collector`. Put it in 1Password as a new Password item
   `honeycomb_homelab_api_key`. (The collector's other keys,
   `honeycomb_default_api_key` for `test` and `honeycomb_swt_api_key` for the
   game, are described in `stacks/otel-collector/README.md`.)
3. Create a **configuration key** named `homelab-opentofu` with these
   permissions: *Manage Queries and Columns*, *Manage Boards*, *Manage
   Triggers*, *Manage Recipients*. Leave the rest off. Put it in 1Password as
   the password of the existing item `honeycomb_config_key`.
4. Create a new 1Password **Password** item `honeycomb_alert_email`, with the
   address alerts should go to as its password.

The playbook refuses to run if the two keys are the same, and the plan
refuses a configuration key from another environment or without those
permissions. Both keys are passed only as environment variables and are
never written to `*.tf`, `*.tfvars` or the state. The API host comes from
`honeycomb_endpoint` in `vars.yml` (`HONEYCOMB_API_ENDPOINT`).

## Where the state lives

Local state: `opentofu/honeycomb/terraform.tfstate`, in the repo folder on
the desktop, gitignored (as are `.terraform/`, `*.tfvars` and crash logs). It
holds Honeycomb object IDs, query specs and the alert email address, never
a key. It should be included in backups (#35).

If it is lost, nothing in Honeycomb breaks. Either import the existing
objects (`tofu import honeycombio_flexible_board.whisper <board id>`,
and the same for each panel's query and annotation, the triggers and the
recipient), or delete them in the UI and apply again to recreate them. A
remote backend is only worth adding if something other than this desktop
needs to apply, for example CI (#9).

## The lock file

`.terraform.lock.hcl` pins the provider's checksums and is committed. It
records the provider under `registry.opentofu.org`, where `tofu` gets it. If
it is missing, or after changing the provider version, run the playbook once,
then refresh it for every platform the dev container may run on and commit
it:

```sh
cd opentofu/honeycomb
TF_DATA_DIR=/tmp/opentofu/honeycomb tofu providers lock -platform=linux_amd64 -platform=linux_arm64
```

## Editing the Whisper board

Change it here, not in the UI: the next apply overwrites UI edits to the
board, its queries and their names.

- To change a panel, edit its `honeycombio_query_specification` block. The
  arguments mirror the
  [query specification](https://docs.honeycomb.io/api/query-specification/).
  A changed spec creates a new query; the board is updated to point at it.
- To add a panel, add a query spec, an entry in `local.whisper_panels` (name,
  description, spec) and its key in `local.whisper_panel_order`. Panels are
  laid out two per row in that order.
- Check a query first in the Honeycomb UI or query builder, then copy it here.
  Use `whisper.note_status`, not the older `whisper.status`.

## Adding a board for another service

1. Add a dataset variable in `variables.tf`, and a matching
   `honeycomb_<service>_dataset` setting in `vars.yml`, passed through the
   `variables:` of the OpenTofu task in `ansible/honeycomb.yml`.
2. Copy `whisper-board.tf` to `<service>-board.tf` and rename the locals,
   data sources, module and board.
3. Add an output for the board's URL.

A new service needs no trigger of its own if it has a Docker health check:
the unhealthy-container trigger covers every container. SLOs as code are a
possible follow-up.
