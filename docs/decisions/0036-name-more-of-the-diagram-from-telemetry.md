# 0036. Name the collectors and the phone in the diagram from telemetry

- **Status:** Accepted
- **Date:** 2026-12-30
- **Sources:** the owner's request ("minimizing how many of these items are
  manually defined"), [0034](0034-service-graph-from-the-collector.md),
  [0035](0035-architecture-diagram-from-telemetry-by-pull-request.md)

## Context

The diagram's first version had five boxes named by hand, because telemetry
didn't know them: the iPhone, the Windows desktop, trixie's collector, the dev
container and 1Password.

## Decision

- **Both collectors trace themselves** (`service.telemetry.traces`), so
  desktop to collector to Honeycomb is measured. trixie's collector gives these
  traces only to the service graph and never exports them.
- **The phone is named by the Whisper token it uses.** Whisper already recorded
  that (`whisper.auth.credential`); the service graph now adds it to its counts
  as a dimension. Nothing changes on the phone.
- **The dev container is a group**, not a caller: it is where Ansible and
  OpenTofu run. The arrow from it to Ansible is gone.
- **1Password stays named by hand.** Ansible would need custom code around its
  secret lookups, for one link that rarely changes.

## Alternatives considered

- **A header with the phone's name, sent by the shortcut:** a change on the
  phone, and anyone could claim the name. The token is already checked.
- **A `traceparent` header from the phone:** without a span from the phone too,
  the service graph drops the call instead of counting it.
- **The collectors' traces in Honeycomb:** a steady stream of events about
  telemetry itself, with little use.

## Consequences

- The collector's own tracing is experimental, so check its documentation when
  upgrading. If it breaks, the diagram loses links but telemetry keeps flowing.
- Receiving its own traces makes the collector create more of them. It settles
  at a small constant stream, because they are sent in timed batches.
- Anything else that uses the phone's token is drawn as `phone`.
