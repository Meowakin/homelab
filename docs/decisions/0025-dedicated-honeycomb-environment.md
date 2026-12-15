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
  (`honeycomb_homelab_api_key`) and the OpenTofu configuration key
  (`honeycomb_config_key`). Each ingest key's 1Password item is named for
  the data it carries (owner, 2026-12-15): `honeycomb_homelab_api_key`,
  `honeycomb_swt_api_key`, `honeycomb_default_api_key`.
  `honeycomb_environment: homelab` in `vars.yml` names it.
- The OpenTofu plan reads the configuration key's own metadata and **stops
  unless the key belongs to `homelab`** and has the permissions the stack
  needs (`opentofu/honeycomb/environment.tf`).
- The environment itself is created once, by hand, in the Honeycomb UI
  (steps in `opentofu/honeycomb/README.md`).
- Experiments also send through trixie's collector (the game simulation,
  Stars With Telemetry, does), so the collector **routes apps' OTLP data by
  `service.namespace`** with its `routing` connectors (decided by the owner,
  2026-12-15):
  - `homelab` (`otel_service_namespace`) → the `homelab` environment
    (`honeycomb_homelab_api_key`);
  - a namespace in `honeycomb_swt_namespaces` (today `swt`) → that
    experiment's own environment (`honeycomb_swt_api_key`);
  - anything else, **including no namespace** → `test`
    (`honeycomb_default_api_key`), so a new experiment needs no setup.
- So **everything the homelab sends is tagged `service.namespace=homelab`**:
  our services (as before), Ansible and OpenTofu runs (the dev container's
  `OTEL_RESOURCE_ATTRIBUTES`), the desktop collector's host metrics, and the
  collector test scripts. trixie's own host and container metrics are not
  routed and always go to `homelab`, so it is opened next to an
  experiment's environment for host context.

## Alternatives considered

- **Keep `test`:** no work, but keeps the mixing and the broad key.
- **Create the environment with OpenTofu** (`honeycombio_environment`): needs
  a team-wide management key in the dev container, which can create and
  delete environments and keys, for a step done once. Not worth the stronger
  credential **(inferred)**.
- **Route by `service.name`** instead of namespace: every experiment
  service would need its own entry; one namespace per experiment is one line
  on each side **(inferred)**.
- **Untagged data to `homelab`**, experiments routed out: nothing in the
  homelab needs a new tag, but an experiment that forgets its namespace
  pollutes the homelab boards, which is what this decision fixes. The owner
  preferred untagged data to land in `test`.
- **Send infrastructure metrics to several environments:** metrics are
  billed per data point, so it doubles that part of the usage; leave it
  until an experiment needs host context inside its own queries (audit).

## Consequences

- A homelab component that forgets `service.namespace=homelab` lands in
  `test`: it is missing from the homelab boards rather than wrong on them.
  New homelab telemetry must set it (AGENTS.md).
- `service.namespace` no longer separates our own code from third-party
  tools, as [0011](0011-observability-conventions.md) intended; filter on
  `service.name` for that.
- An experiment gets its own environment by setting a namespace, listing it
  in `honeycomb_swt_namespaces` and adding the key; a second
  dedicated experiment environment needs another exporter and route in the
  collector config.
- Moving is a one-time step: create the environment and keys, rerun
  `ansible/otel-collector.yml`, wait for data, then apply the OpenTofu stack.
  History stays in `test`; the new environment starts empty.
- The old boards in `test` are not deleted automatically; remove them by
  hand.
- 0009's "a dataset in the `test` environment" now reads `homelab`.
