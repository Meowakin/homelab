# 0037. Review every new service in telemetry, in the nightly notes review

- **Status:** Accepted
- **Date:** 2026-12-30
- **Sources:** the owner's request (a new service should "trigger a
  notification of some kind for me to review", also as "a good security
  practice"), the owner's pick of the nightly notes review,
  [0025](0025-dedicated-honeycomb-environment.md),
  [0026](0026-alert-only-on-out-of-sight-failures.md),
  [0034](0034-service-graph-from-the-collector.md)

## Context

The architecture diagram leaves out services that aren't in its settings, and
only its journal and span said so. An unknown service sending telemetry is also
worth a look for security. Nobody would have noticed either.

## Decision

- The collector lists **every service that sends it anything**, in any
  namespace (the `count` connector), on the same loopback page as the service
  graph.
- The nightly job in the private notes repo, which already runs on trixie,
  compares that list with a file of known services in its own repo. New names
  are added to the file in the review pull request the owner reads every night.
  Merging it means "I know this one".
- Nothing is listed by hand, and names stay out of this public repo.

## Alternatives considered

- **An issue in this repo:** public, so it couldn't say which service, and the
  diagram's token would need another permission.
- **A Honeycomb trigger:** both free ones are taken (0026).
- **Only the service graph's unlisted names:** misses services that call nobody
  and aren't called.

## Consequences

- News arrives up to a day late, and not while the notes review is broken.
- The list starts empty when the collector restarts. A service that sent
  something only between the last review and a restart is missed until it sends
  again.
- This finds services that send telemetry. It doesn't find a device or program
  that sends none, and a service can claim a known name.
