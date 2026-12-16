# 0024. OpenTofu instead of Terraform for Honeycomb as code

- **Status:** Accepted
- **Date:** 2026-12-15
- **Sources:** the 2026-12-15 instrumentation audit (owner's review), #38,
  [0013](0013-honeycomb-boards-as-terraform.md), `opentofu/honeycomb/README.md`

## Context

[0013](0013-honeycomb-boards-as-terraform.md) put the Honeycomb boards in
Terraform. #38 offered OpenTofu as a drop-in, but Terraform was picked with
no reason recorded. The instrumentation audit compared the two again before
the stack grew triggers and moved to a new environment: same HCL, state
format and provider protocol; Terraform is under the BSL 1.1 licence and
owned by HashiCorp (IBM), OpenTofu is MPL 2.0 under the Linux Foundation.
Neither licence restricts a homelab.

## Decision

- **OpenTofu (`tofu`) replaces Terraform**, because the owner prefers
  open-source governance. It is a swap, not an extra tool: Terraform is
  removed.
- Everything else in 0013 stays: the official `honeycombio/honeycombio`
  provider (`~> 0.58.0`, now fetched from the OpenTofu registry, which lists
  the same releases), flexible boards, a run from the dev container through
  `ansible/honeycomb.yml`, a separate configuration key passed only as an
  environment variable, and local, gitignored state.
- OpenTofu is pinned in the `Dockerfile` (`TOFU_VERSION`, with the SHA-256
  checksums from the release's `SHA256SUMS`) and in `versions.tf`
  (`required_version`). The lock file records the provider under
  `registry.opentofu.org`.
- `community.general.terraform` still runs it, with `binary_path` pointing
  at `tofu`. No new Ansible collection.
- The stack moved from `terraform/honeycomb/` to `opentofu/honeycomb/`. Files
  keep the `.tf` extension and the `terraform {}` block, which is the
  language OpenTofu reads.
- OpenTofu's own OpenTelemetry tracing replaces Terraform's: the same
  `OTEL_*` variables, service `OpenTofu CLI`.

## Alternatives considered

- **Stay on Terraform:** works today and is Honeycomb's documented path. No
  licence problem for a homelab; it lost on the owner's preference for open
  governance.
- **Rename nothing** (keep `terraform/honeycomb/`): avoids a moved folder,
  but the name would point at a tool that is no longer used **(inferred)**.

## Consequences

- The dev container must be rebuilt to get `tofu`.
- The first OpenTofu apply starts from new state, because it also moves to a
  new environment ([0025](0025-dedicated-honeycomb-environment.md)). An old
  `terraform/honeycomb/terraform.tfstate` on the desktop can be deleted once
  the old boards in `test` are removed.
- OpenTofu makes no version-check call home, so `CHECKPOINT_DISABLE` is gone.
- OpenTofu's tracing is experimental, as Terraform's was.
- Terraform mentions in older records (0001, 0002) are history; the tool
  list in the README and AGENTS.md now says OpenTofu.
