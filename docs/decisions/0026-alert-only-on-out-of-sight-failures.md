# 0026. Alert only on out-of-sight failures, with two triggers

- **Status:** Accepted
- **Date:** 2026-12-15
- **Sources:** the 2026-12-15 instrumentation audit (findings 1 and 2,
  owner's review), `opentofu/honeycomb/triggers.tf`

## Context

Honeycomb had no triggers or SLOs, so a stuck transcription queue, an
unhealthy container or a dead collector was only noticed by looking at a
board. The free Honeycomb plan allows **2 triggers across all
environments**. The collector reports its own export failures through the
same exporter that is failing, so when Honeycomb is unreachable its panel
goes quiet rather than red.

## Decision

- **Triggers are only for things meant to stay out of sight.** Anything
  looked at every day (for example the desktop's disk) gets no trigger.
- The two triggers, as code in `opentofu/honeycomb/triggers.tf`, each
  checking every 5 minutes over the last 10 and emailing once on firing and
  once on recovery:
  1. **A container is unhealthy:** `MAX(container.state.health.status)`
     where `container.state.health.state = unhealthy`, by `container.name`,
     above 0. Every container has a Docker health check, so this covers every
     stack. It also covers Whisper's transcription backlog: `/healthz`
     answers 503 (`"status": "unhealthy"`, with `problems` naming
     `failed_notes` or `backlog_stuck`) when a note is in `failed/` or the
     oldest pending note is older than `whisper_backlog_stuck_seconds`
     (inventory, default 900 s). Docker marks the container unhealthy after
     3 failed checks (about 90 s), and this trigger fires on that.
  2. **No data from Whisper:** `COUNT` of `GET /healthz` spans in `whisper`
     below 1. Docker calls it every 30 s, and Honeycomb treats no data as 0,
     so this fires when Whisper, Docker, trixie, the collector or the export
     is down.
- Alerts go to one email recipient, whose address lives in 1Password
  (`honeycomb_alert_email`), never in the repo.

## Alternatives considered

- **Unhealthy containers plus a backlog trigger** (the owner's first pick):
  neither fires when no data arrives at all, so a dead collector or trixie
  would go unnoticed.
- **Disk filling** on trixie: dropped to stay within 2 triggers; disk is on
  the health board.
- **Anomaly detection** (free plan, 5 signals) for a drop to zero: not
  checked how it behaves; not used for now.
- **The `healthz` child span** for the silence check: it is going away as
  Whisper's health fields move onto FastAPI's `GET /healthz` request span,
  which stays.

## Consequences

- A third alert needs either a paid plan or folding the condition into an
  existing one, for example into a service's health check so the container
  trigger sees it. When more services arrive, revisit the scope of both
  triggers.
- The backlog is covered through Whisper's health check (the Whisper
  telemetry change), not by a trigger of its own; a failed note keeps the
  container unhealthy, and so the trigger firing, until the note is dealt
  with.
- The silence trigger depends on Whisper: if Whisper is retired or its
  health check changes name, the trigger must move to another always-on
  signal.
- The OpenTofu configuration key needs *Manage Triggers* and *Manage
  Recipients* as well as the board permissions.
