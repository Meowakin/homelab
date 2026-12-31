# 0040. Try Jaeger for local traces, in memory, next to Honeycomb

- **Status:** Accepted
- **Date:** 2026-12-28
- **Sources:** the owner's approval of a Jaeger trial,
  [0009](0009-otel-collector-as-the-only-path-to-honeycomb.md),
  [0034](0034-service-graph-from-the-collector.md), #7

## Context

The owner wants a live map of which service calls which. Honeycomb's Service
Map is an Enterprise feature. The diagram in this repo
([0035](0035-architecture-diagram-from-telemetry-by-pull-request.md)) is
redrawn on a timer and shows no individual traces.

## Decision

- Run **Jaeger** as a trial: one container, fed by the existing collector.
  Honeycomb stays, and what it receives doesn't change.
- Keep traces **in memory only**. The map only needs recent traces, and there
  is no data to store or back up **(inferred)**.
- Send it only the homelab's own traces, before sampling and without health
  checks. Health checks would push the useful traces out of memory
  **(inferred)**.
- Its web page has no login, so it listens on **loopback only**. It is opened
  through an SSH tunnel until the reverse proxy (#7) puts HTTPS and a login in
  front of it.

## Alternatives considered

- **Honeycomb's and Datadog's service maps:** paid.
- **Coroot:** has a service map too, but needs five containers (0034).
- **Grafana's service graph:** needs Grafana, Prometheus and a Tempo data
  source (0034).
- **Opening the page to the LAN through the firewall:** quicker to reach, but
  without a login, and it would be undone once the proxy exists.
- **Storage on disk:** traces would survive a restart. Not ruled out, but not
  being explored for now.

## Consequences

- One more tool to keep updated. If the map turns out not to be useful, remove
  the stack and the collector's `traces/jaeger` pipeline.
- The map covers only what is in memory. It starts empty after every restart or
  upgrade.
- It shows only services that send spans and pass on their trace context, the
  same limit as the diagram in 0034.
