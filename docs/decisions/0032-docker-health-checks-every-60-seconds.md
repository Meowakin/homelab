# 0032. Docker health checks every 60 seconds, to halve health-check telemetry

- **Status:** Accepted
- **Date:** 2026-12-18
- **Sources:** the owner's request in a Claude Code project thread
  (2026-12-18), [0011](0011-observability-conventions.md),
  [0026](0026-alert-only-on-out-of-sight-failures.md),
  [0028](0028-tail-sampling-and-infra-naming-in-the-collector.md)

## Context

Every container has a Docker `healthcheck:` (0011), and until now each ran
every 30 s. Whisper's check calls `GET /healthz`, and each call is one wide
span in Honeycomb (about 86,000 a month). With the setup now more or less
stable, the owner asked to reduce telemetry volume: run the health checks
every 60 s instead of 30 s, and keep the collector's debug exporter at
`basic`.

## Decision

- Every Docker health check runs with `interval: 60s`: Whisper, the Ollama
  proxy, Ollama and the Docker socket proxy. 60 s is the default for new
  stacks too. `timeout` and `start_period` are unchanged.
- The collector's debug exporter stays at `verbosity: basic`
  (`otel_debug_verbosity`), as 0028 already set it. Nothing changes there.

## Alternatives considered

- **Sample health-check spans in the collector instead**
  (`otel_health_check_sample_rate`, 0028). It cuts Honeycomb events but not
  the checks themselves, and the "no data from Whisper" trigger counts these
  spans, so sampling makes a false silence alert more likely. Fewer checks
  is simpler and keeps every check visible.
- **Only Whisper at 60 s.** Only Whisper's check reaches Honeycomb as a span,
  but one interval for every stack is easier to remember and the other
  checks gain nothing from running more often **(inferred)**.
- **Longer than 60 s.** Would slow failure detection further for little
  gain; the owner asked for 60 s.

## Consequences

- About half as many `GET /healthz` spans in the `whisper` dataset (about
  43,000 a month), and the Whisper board's health-check panels have one
  point a minute.
- Docker marks a container unhealthy after 3 failed checks, so detection
  takes about 3 minutes instead of about 90 s. The "a container is
  unhealthy" trigger still looks back 10 minutes, so it still fires, a
  little later.
- The "no data from Whisper" trigger still has 10 checks in each 10-minute
  window. Keep `otel_health_check_sample_rate` at 1 while that trigger
  counts them (see [otel-collector](../services/otel-collector.md)).
- The docs, the Whisper board's text and the trigger descriptions no
  longer state the interval ([0033](0033-docs-name-settings-not-values.md));
  run `ansible-playbook ansible/honeycomb.yml` to update that text in
  Honeycomb.
