# 0009. One OpenTelemetry collector on trixie is the only path to Honeycomb

- **Status:** Accepted
- **Date:** 2026-12-01 (PR #13, closes #12)
- **Sources:** #12, PR #13, #27, #28 comments, #29, `stacks/otel-collector/README.md`

## Context

An OpenTelemetry collector already lived in a separate `local-otel-collector`
repo, forwarding OTLP to Honeycomb. The owner wanted it run from this repo.

## Decision

- The collector stack was vendored into `stacks/otel-collector/` (the old
  repo is archived) and deployed by Ansible.
- It uses the **contrib** image on purpose, so it can do attribute edits and
  sampling later.
- Every source sends OTLP to this collector, and only it holds the Honeycomb
  ingest key: services on trixie, Ansible runs from the dev container, and
  the desktop's own collector (0019). No other machine needs a Honeycomb key.
- Honeycomb is the observability backend; each `service.name` becomes a
  dataset in the `test` environment, and metrics share the `metrics` dataset.

## Alternatives considered

- Sending straight to Honeycomb from each source: puts the key on more
  machines (#27 lists it only as a fallback).
- A telemetry pipeline (gateway collector, Refinery, Honeycomb Telemetry
  Pipeline) in front of Honeycomb: open evaluation (#29), probably more than
  this environment needs. Switching later only means changing the
  collector's exporter endpoint and moving the key (confirmed in #28).
- Self-hosting a backend: only discussed for notes, for privacy (#22).

## Consequences

- If the collector is down, no telemetry arrives at all; senders must not
  fail when it's unreachable (Ansible runs drop the trace after about 5 s).
- The debug exporter logged every span at `detailed` (#14) until
  [0028](0028-tail-sampling-and-infra-naming-in-the-collector.md) set it to
  `basic`, which also added tail sampling here.
- Since 2026-12-15 the datasets are in the dedicated `homelab` environment,
  not `test` ([0025](0025-dedicated-honeycomb-environment.md)).
