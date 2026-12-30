# 0034. Count calls between services in the collector, without Prometheus

- **Status:** Accepted
- **Date:** 2026-12-29
- **Sources:** the owner's request for architecture diagrams drawn from
  telemetry ("the instrumentation *is* the living documentation"),
  [0009](0009-otel-collector-as-the-only-path-to-honeycomb.md),
  [0010](0010-infrastructure-metrics-from-the-collector.md),
  [0023](0023-server-side-and-user-side-instrumentation.md),
  [0028](0028-tail-sampling-and-infra-naming-in-the-collector.md)

## Context

The owner wants diagrams in the repos that update themselves from telemetry,
so the architecture isn't described a second time by hand. That needs a list
of which service calls which, that a script on trixie can read.

Honeycomb has the traces, but on the Free plan a script can't query it: the
Query Data API and the Service Map are Enterprise features. There is no
Prometheus here.

## Decision

- The collector's `service_graph` connector (contrib, alpha) pairs each
  caller's client span with the called service's server span and counts the
  pairs. It gets the homelab's traces before sampling, so a sampling rate
  never hides a call.
- The counts are served on trixie's loopback by the collector's `prometheus`
  exporter, for a script to read directly, and also sent to Honeycomb's
  `metrics` dataset.
- Health checks are left out, because they would count as calls from an
  unknown user.
- Only the homelab's own traces are counted, not the game's (`swt`).

## Alternatives considered

- **A Prometheus server** to store the counts: another service to run, when
  the diagram only needs to know when each call was last seen. The script can
  remember that itself **(inferred)**.
- **Coroot** (service map and network view): five containers, including
  Prometheus and ClickHouse. Left for later.
- **Grafana's service graph:** needs Grafana, Prometheus and a Tempo data
  source.
- **Honeycomb's Service Map:** Enterprise only.

## Consequences

- A call shows up only if the caller sends a client span with a `traceparent`
  header. Things that send no spans have to be added to the diagram by hand.
- Counts restart from 0 when the collector does, so whatever reads them has
  to remember what it saw.
- By default the connector also forgets a link 15 minutes after its last call.
  `cache_loop` turns that off (added 2026-12-30, before it cost the diagram any
  links).
- The connector is alpha: check the collector's changelog when upgrading.
- The script that draws the diagram is in
  [0035](0035-architecture-diagram-from-telemetry-by-pull-request.md).
