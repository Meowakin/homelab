# 0013. Honeycomb boards as Terraform, run from the dev container through Ansible

- **Status:** Superseded by [0024](0024-opentofu-instead-of-terraform.md) (the tool: OpenTofu instead of Terraform; the rest carries over into 0024)
- **Date:** 2026-12-09 (PR #39, from #38; health board in PR #41)
- **Sources:** #26 follow-up, #38, PR #39, PR #41, `terraform/honeycomb/README.md`

## Context

Boards built by hand in Honeycomb can't be reviewed, rebuilt or extended
like the rest of the homelab. #26 named "Honeycomb as code with Terraform"
as the follow-up once data was flowing.

## Decision

- **Terraform**, not OpenTofu, with the official `honeycombio/honeycombio`
  provider pinned (`~> 0.58.0`) and its lock file committed. Terraform is
  pinned and checksum-verified in the dev container image.
- Terraform is added to the tool list **only for Honeycomb boards**.
- Boards are `honeycombio_flexible_board` (classic boards are being retired).
  Today: **Homelab health** and **Whisper**.
- It runs from the dev container through `ansible/honeycomb.yml`
  (`community.general.terraform`): `--check` is a plan, a normal run applies.
  It is not part of `site.yml`, since it only talks to Honeycomb's API.
- It uses a separate Honeycomb **configuration key** (`honeycomb_config_key`
  in 1Password), passed only as an environment variable. The playbook refuses
  to run if it equals the ingest key.
- **Local state**, gitignored, on the desktop. It holds only object IDs and
  query specs; if lost, objects can be imported again.

## Alternatives considered

- A wrapper script instead of a playbook: Ansible matches how everything
  else is run (#38).
- Remote state (a store on the homelab, or HCP Terraform): only if more than
  one machine needs to apply; revisit with CI deploys (#40).
- OpenTofu: offered as a drop-in in #38. Terraform was picked and written
  down, but no reason is recorded.

## Consequences

- The state file should be in backups (#35).
- Triggers and SLOs as code are a natural next step, not done yet.
