# 0038. Let a repo draw its own diagram from the collector's page

- **Status:** Accepted
- **Date:** 2026-12-31
- **Sources:** the owner's goal (diagram files in each repo, drawn from
  telemetry, to have less documentation to keep by hand), the owner's pick of
  "workflows, scripts and services" for the notes repo's diagram,
  [0034](0034-service-graph-from-the-collector.md),
  [0035](0035-architecture-diagram-from-telemetry-by-pull-request.md)

## Context

The service graph knows the notes repo as one service, `notes-workflows`. Its
own diagram should show the inside: which workflow runs which script, and what
each script calls. The spans for that already pass through the collector, but
nothing kept the relation.

## Decision

- The service graph also keeps **which script made a call**
  (`code.file.path` as a dimension).
- A second `count` connector lists **which scripts each workflow runs**, from
  `cicd.pipeline.name` and `code.file.path`.
- Both are on the loopback page the collector already serves. **The notes repo
  draws its own diagram** from it, in its nightly job on trixie, with that
  job's own GitHub token. This repo knows nothing about its contents.

The attribute names are OpenTelemetry's, so another repo's workflows only have
to record the same two.

## Alternatives considered

- **`architecture-diagram.timer` draws every repo's diagram:** its token would
  have to write to the private notes repo, and the settings for a private
  repo's diagram would sit in this public one.
- **Reading the workflow files instead:** shows what should run, not what does,
  and can't know what a script calls.

## Consequences

- Only scripts that send spans are drawn. A workflow on a GitHub-hosted runner
  shows up without its scripts, because they can't reach the collector.
- The service graph has one line per calling script, in Honeycomb too. Add the
  lines up for a service's total, as `architecture-diagram` does.
