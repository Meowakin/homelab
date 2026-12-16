# 0011. Observability conventions: wide events, semantic conventions, versions, health checks

- **Status:** Accepted
- **Date:** 2026-12-09 (PR #41, closes #37); wide events written down 2026-12-11
- **Sources:** #34 comments, #37, PR #41, commits `683c98b`, `0d1ba00`, `53dae1d`, README "Observability"

## Context

With several services sending telemetry, names, versions and health had to
mean the same thing everywhere, so one query or board could cover them all.

## Decision

- **Wide events: add attributes freely.** Honeycomb bills per event, not per
  attribute, so add anything that might help later. Limits: never a secret
  (or anything that might hold one), never note or transcript content, and
  changing values go in values, not attribute names.
- **OpenTelemetry semantic conventions** are the naming source of truth;
  invented names are prefixed with the service name (`whisper.*`).
- **`service.name` and `service.version` on every service.** For our own
  services, `service.version` is the short commit of the last change to
  `stacks/<name>` (plus `-dirty`), so unrelated commits don't restart them.
  Ansible runs use `git describe --dirty` of the whole repo. Third-party tools
  report their own release.
- **`service.namespace = homelab`** on our own services (from
  `otel_service_namespace` in the inventory), set through
  `OTEL_RESOURCE_ATTRIBUTES`. (Since 2026-12-15, on *everything* the homelab
  sends, because the collector routes by it; see
  [0025](0025-dedicated-honeycomb-environment.md).)
- **Every container has a Docker `healthcheck:`**, which reaches Honeycomb
  through `docker_stats`, so one query covers every stack. The collector is
  the exception (its image has no shell or HTTP client).

## Alternatives considered (from #37)

- Semantic version numbers bumped by hand: readable, but easy to forget.
- A name prefix such as `hl-whisper` instead of `service.namespace`: noisier
  and a second naming scheme.
- A health endpoint per service as the main signal: kept as extra detail
  (Whisper's `/healthz` span) on top of the shared Docker health check.
  (Since 2026-12-15 Whisper's `/healthz` also answers 503 for problems that
  need a person, so the shared check covers them; see
  [0023](0023-server-side-and-user-side-instrumentation.md) for where its
  fields now go.)

## Consequences

- New stacks need a health check, `service.name`/`service.version`, and
  (if ours) `service.namespace`.
- The README lists what is not instrumented yet (Docker Engine, Ollama
  callers, journald logs, the runner's jobs).
