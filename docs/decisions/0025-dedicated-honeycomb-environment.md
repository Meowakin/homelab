# 0025. A dedicated `homelab` Honeycomb environment

- **Status:** Accepted
- **Date:** 2026-12-15
- **Sources:** the 2026-12-15 instrumentation audit (finding 11, owner's
  review), #19, [0009](0009-otel-collector-as-the-only-path-to-honeycomb.md)

## Context

All homelab telemetry went to the Honeycomb environment `test`, which also
holds unrelated experiments (22 datasets, about 7 of them homelab). Every
OTLP metric lands in one `metrics` dataset per environment, so any
experiment that sets `host.name` would appear on the homelab boards, and the
configuration key the board code used could change anything in `test`.

## Decision

- The homelab gets its own environment, **`homelab`**. It holds trixie's and
  the desktop's host and container metrics, the collector, the homelab
  services, Ansible and OpenTofu traces, the boards and the triggers.
- Both keys are for that environment: the collector's ingest key
  (`honeycomb_api_key`) and the OpenTofu configuration key
  (`honeycomb_config_key`), in the same 1Password items as before.
  `honeycomb_environment: homelab` in `vars.yml` names it.
- The OpenTofu plan reads the configuration key's own metadata and **stops
  unless the key belongs to `homelab`** and has the permissions the stack
  needs (`opentofu/honeycomb/environment.tf`).
- The environment itself is created once, by hand, in the Honeycomb UI
  (steps in `opentofu/honeycomb/README.md`).
- An experiment running on trixie sends its own traces to its own
  environment; the `homelab` environment is opened next to it for host
  context.

## Alternatives considered

- **Keep `test`:** no work, but keeps the mixing and the broad key.
- **Create the environment with OpenTofu** (`honeycombio_environment`): needs
  a team-wide management key in the dev container, which can create and
  delete environments and keys, for a step done once. Not worth the stronger
  credential **(inferred)**.
- **Send infrastructure metrics to several environments:** metrics are
  billed per data point, so it doubles that part of the usage; leave it
  until an experiment needs host context inside its own queries (audit).

## Consequences

- Moving is a one-time step: create the environment and keys, rerun
  `ansible/otel-collector.yml`, wait for data, then apply the OpenTofu stack.
  History stays in `test`; the new environment starts empty.
- The old boards in `test` are not deleted automatically; remove them by
  hand.
- 0009's "a dataset in the `test` environment" now reads `homelab`.
