# Honeycomb as code

Terraform stack for Honeycomb boards and their queries. It defines two boards
in the environment the configuration key belongs to (`test`):

- **Homelab health** (`health-board.tf`): every stack at a glance. Docker
  health checks, restarts and uptime per container, disk, memory and CPU per
  host, the collector's exports, and Ansible runs and failed tasks.
- **Whisper** (`whisper-board.tf`): the speech-to-text service in detail.

It runs on the desktop, inside the dev container, driven by Ansible. Nothing
about it lives on the mini-PC: Terraform only talks to Honeycomb's API, so
it is started from scratch for each run and nothing needs to stay running.

| File | What it is |
| --- | --- |
| `versions.tf` | Terraform and provider version pins |
| `providers.tf` | The `honeycombio` provider (credentials come from the environment only) |
| `variables.tf` | Dataset slugs |
| `health-board.tf` | The Homelab health board |
| `whisper-board.tf` | The Whisper board: one query spec per panel, then the board |
| `modules/query-panel/` | A query plus its annotation (panel name and description) |
| `outputs.tf` | The boards' URLs |
| `.terraform.lock.hcl` | Provider checksums (committed) |

Tool choices: **Terraform** (not OpenTofu), pinned in the `Dockerfile` and in
`versions.tf`; provider
[`honeycombio/honeycombio`](https://registry.terraform.io/providers/honeycombio/honeycombio/latest/docs)
`~> 0.58.0`. Boards are `honeycombio_flexible_board` (classic boards are being
retired).

## Plan and apply

In the dev container terminal (rebuild the container first if the
`Dockerfile` changed, so Terraform and `community.general` are installed):

```sh
ansible-playbook ansible/honeycomb.yml --check   # terraform plan: shows whether anything would change
ansible-playbook ansible/honeycomb.yml           # terraform apply
```

The playbook prints the boards' URLs at the end. Each run does a fresh
`terraform init`, with providers downloaded to `/tmp/terraform/honeycomb`
inside the container (`TF_DATA_DIR`), so the repo folder only holds the
config, the lock file and the state.

To see the full plan output, add `-v`. To run Terraform by hand, for
example `terraform import` or `terraform state list`:

```sh
export HONEYCOMB_API_KEY="$(ansible-vault view ansible/inventories/home/group_vars/all/secrets/vault.yml \
  | sed -n 's/^vault_honeycomb_config_key: *"\{0,1\}\([^"]*\)"\{0,1\} *$/\1/p')"
export TF_DATA_DIR=/tmp/terraform/honeycomb
cd terraform/honeycomb
terraform init && terraform plan
unset HONEYCOMB_API_KEY
```

## The API key

Terraform needs a Honeycomb **configuration key** for the environment, with
permission to manage queries, columns and boards (created under the
environment's settings, *API Keys*, as a configuration key).
This is a different key from the collector's ingest key
(`vault_honeycomb_api_key`); the playbook refuses to run if they are the same.

It lives only in Ansible Vault:

```yaml
# ansible/inventories/home/group_vars/all/secrets/vault.yml
vault_honeycomb_config_key: "..."
```

`vars.yml` maps it to `honeycomb_config_key`, and the playbook passes it to
Terraform as the `HONEYCOMB_API_KEY` environment variable. It is never written
to `*.tf`, `*.tfvars` or the state. The API host comes from
`honeycomb_endpoint` in `vars.yml` (`HONEYCOMB_API_ENDPOINT`).

## Where the state lives

Local state: `terraform/honeycomb/terraform.tfstate`, in the repo folder on
the desktop, gitignored (as are `.terraform/`, `*.tfvars` and crash logs). It
holds only Honeycomb object IDs and query specs, never the key. It should be
included in backups (#35).

If it is lost, nothing in Honeycomb breaks. Either import the existing
objects (`terraform import honeycombio_flexible_board.whisper <board id>`,
and the same for each panel's query and annotation), or delete the board in
the UI and apply again to recreate it. A remote backend is only worth adding
if something other than this desktop needs to apply, for example CI (#9).

## The lock file

`.terraform.lock.hcl` pins the provider's checksums and is committed. If it
is missing, or after changing the provider version, run the playbook once,
then refresh it for every platform the dev container may run on and commit
it:

```sh
cd terraform/honeycomb
TF_DATA_DIR=/tmp/terraform/honeycomb terraform providers lock -platform=linux_amd64 -platform=linux_arm64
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
   `variables:` of the Terraform task in `ansible/honeycomb.yml`.
2. Copy `whisper-board.tf` to `<service>-board.tf` and rename the locals,
   data sources, module and board.
3. Add an output for the board's URL.

Triggers and SLOs as code are a planned follow-up.
