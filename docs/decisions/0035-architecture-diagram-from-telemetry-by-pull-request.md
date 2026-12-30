# 0035. Draw the architecture diagram from telemetry and change it by pull request

- **Status:** Accepted
- **Date:** 2026-12-30
- **Sources:** the owner's request ("Diagram files for repos would be the
  primary purpose in order to reduce documentation duplication (the
  instrumentation *is* the living documentation being the idea)"),
  [0034](0034-service-graph-from-the-collector.md),
  [0018](0018-start-workflows-from-timers-on-trixie.md)

## Context

A hand-drawn diagram repeats what the instrumentation already knows, and goes
stale. The collector now counts which service calls which (0034). Something has
to turn those counts into a file in the repo, and the owner reviews every change
to the repo.

## Decision

- A systemd timer on trixie runs a small script (Python standard library only)
  that reads the counts, draws a **Mermaid** diagram between two markers in
  `docs/architecture.md`, and opens a **pull request only when the diagram
  changed**. The file's history becomes a log of architecture changes.
- A link is drawn after 3 calls and dropped after 30 days without one. Both are
  inventory settings, chosen as starting points **(inferred)**.
- **Boxes carry the name telemetry uses** (`service.name`, or the host name of
  an outside service), so there is as little naming by hand as possible (the
  owner's request). Only things that send no telemetry get a name in the
  inventory.
- Groups, and links that telemetry can't show, are kept in the inventory.
  Hand-kept links are dotted, so it is clear which ones nothing checks.
- **Only listed services are drawn**, because this repo is public. An unlisted
  name goes to the script's span and journal instead.
- Closing a pull request without merging means "no": the same diagram isn't
  proposed again.
- The script has its own GitHub token, limited to this repo's contents and pull
  requests.

## Alternatives considered

- **Structurizr (C4 model):** needs a tool to render it. GitHub draws Mermaid
  by itself.
- **A GitHub workflow that opens the pull request:** trixie would only need
  permission to start it, which is a weaker token than one that can write to
  the repo. But the logic would be split between trixie and this repo, and the
  links would have to be passed in as workflow input. Worth revisiting if the
  token becomes a worry **(inferred)**.
- **Committing straight to `main`:** no review, and a tracing mistake would
  look like an architecture change.
- **Live maps** (Coroot, Grafana's service graph): need several more services.
  Left for later.

## Consequences

- The diagram is only as complete as the tracing: a new service appears once it
  sends spans, its callers send a `traceparent` header, and it is listed in the
  inventory.
- The token can write to this repo. The ruleset on `main` stops it pushing
  there directly, but not merging its own pull request if it leaked (README,
  "Architecture diagram from telemetry").
- A link that is used less than once in 30 days is dropped and comes back when
  it is used again.
