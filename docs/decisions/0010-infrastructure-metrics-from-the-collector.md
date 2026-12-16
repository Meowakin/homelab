# 0010. Infrastructure metrics come from the collector, with no Prometheus

- **Status:** Accepted
- **Date:** 2026-12-07 (PR #28, closes #26 and #17)
- **Sources:** #26, PR #28, `stacks/otel-collector/README.md`

## Context

There was no host or container telemetry to build boards or triggers on.

## Decision

The existing collector scrapes metrics itself and pushes them to Honeycomb's
`metrics` dataset (Honeycomb routes OTLP metrics there; no dataset header):

- `host_metrics` (CPU, load, memory, disk, filesystem, network, paging,
  process counts) every 60 s, reading the host's `/` mounted read-only.
- `docker_stats` per container, including the Docker health-check result.
- `prometheus/self` for the collector's own metrics (export failures).
- A separate `metrics/infra` pipeline without the debug exporter.
- The collector never gets the Docker socket: `tecnativa/docker-socket-proxy`
  allows only read-only calls to the containers, events, ping and version
  endpoints, on loopback only.
- The collector moved to the host network, so `host_metrics` sees the
  host's interfaces (this also triggered 0008).

## Alternatives considered

- A Prometheus server: not needed, nothing exposes only a Prometheus
  endpoint. Grafana is the fallback only if Honeycomb metrics don't fit.
- Mounting the Docker socket into the collector: root-equivalent, rejected.

## Consequences

- Anything on trixie's loopback can read container details (including
  environment variables) through the proxy; today only users already in the
  `docker` group.
- Per-process metrics are off; which metrics to collect is open (#31).
- Since [0028](0028-tail-sampling-and-infra-naming-in-the-collector.md)
  these metrics carry `service.name = homelab-infra`.
