# 0028. Tail sampling in the collector at keep-all; infrastructure is `homelab-infra`

- **Status:** Accepted
- **Date:** 2026-12-15
- **Sources:** instrumentation audit 2026-12-15 (findings 12, 13, 14, 17;
  step C of its plan), #14, #29,
  [0009](0009-otel-collector-as-the-only-path-to-honeycomb.md),
  [0010](0010-infrastructure-metrics-from-the-collector.md),
  [0025](0025-dedicated-honeycomb-environment.md)

## Context

The audit found three things in trixie's collector:

- **Volume.** About 99% of Whisper's spans are Docker health checks (2,870 a
  day against 15 uploads). Total volume is still tiny (low thousands of spans
  a day), so nothing needs to be thinned now, but there was no way to do it
  quickly if that changes.
- **No name on infrastructure metrics.** `host_metrics` and `docker_stats`
  points (trixie and the desktop) arrived with no `service.name`, and the
  collector's own metrics as `otelcol-contrib` with no
  `service.namespace`, so "all infrastructure" was not one filter.
- **Debug log noise.** The `debug` exporter printed every span, metric point
  and log record in full (`verbosity: detailed`, #14) weeks after data
  started flowing.

Blake decided (2026-12-15): volume control by tail sampling in the
collector, set to keep everything for now, with the rates in the inventory.
No filtering (dropping data outright) and no head sampling (in the SDKs).
Honeycomb's otel-instrumentation guidance agrees: start with no sampling, and
prefer tail sampling because it can keep errors and outliers.

## Decision

**Tail sampling** (`tail_sampling` processor) on the homelab's own traces
only (the `traces/homelab` pipeline, after routing by namespace), with three
policies that never overlap:

| Policy | Matches | Keeps | Inventory |
| --- | --- | --- | --- |
| `keep-errors` | any span with status ERROR | all | |
| `health-checks` | any span whose name matches a regex (`^GET /healthz$`) | 1 in N | `otel_health_check_sample_rate`, `otel_health_check_span_re` |
| `everything-else` | the rest | 1 in N | `otel_trace_sample_rate` |

Both rates are 1 today, so every trace is kept. Turning sampling on is one
inventory change and a run of `ansible/otel-collector.yml`.

**SampleRate.** Honeycomb weights COUNT, SUM, percentiles and heatmaps by a
span's `SampleRate` field (keep 1 in N → N). The tail sampling processor
doesn't write it: it can only mark the W3C `tracestate` threshold, which
Honeycomb's docs don't say it reads. So the collector's `recordpolicy`
feature gate (alpha since v0.120) records which policy kept a trace in the
scope attribute `tailsampling.policy`, and a `transform` processor sets
`SampleRate` from it (1 for `keep-errors`). Every kept homelab span now
carries `SampleRate`, and `tailsampling.policy` shows why it was kept.
Tested with the pinned collector (0.165.0): at rates 4 and 10 the right
spans were kept and tagged, errors were all kept, and data in other
namespaces was untouched.

**Infrastructure name.** Everything trixie's collector scrapes itself (host,
containers, its own `otelcol_*` metrics) gets `service.name = homelab-infra`
and `service.namespace = homelab`, and the desktop collector sets the same.
`host.name` says which machine and the scope (`library.name`) which
receiver.

**Debug exporter** at `verbosity: basic` (one line per batch with counts),
set by `otel_debug_verbosity` in the inventory (#14). `detailed` is for
debugging.

**No telemetry pipeline** (#29): no gateway collector or Refinery. Sampling
lives in the one collector ([0009](0009-otel-collector-as-the-only-path-to-honeycomb.md)).

## Alternatives considered

- **Filtering health checks** (a `filter` processor): drops data with no
  correction, so counts and the silence trigger would be wrong. Rejected
  by Blake.
- **Head sampling in the SDKs**: blind to errors that happen later in the
  trace, and per-service settings in many places. Rejected.
- **The collector's `tracestate` support** (`usetracestate` gate): writes the
  threshold Honeycomb may not read, and nothing upstream sets it. Revisit if
  Honeycomb documents support.
- **Honeycomb's adaptive tail sampling processor** (donated September 2026,
  built on Refinery): not in the contrib release yet (it ships in Honeycomb's
  own collector distribution). It sets rates automatically per key, which
  this volume doesn't need. Revisit when it's in contrib.
- **Refinery or a gateway collector** (#29): another service to run for
  volume this small.
- **`service.name` per receiver** (`host-metrics`, `docker`, ...): the scope
  already says that, and one name is one filter.

## Consequences

- Every homelab span waits about 30 s (`decision_wait`) in the collector
  before export, so traces show up in Honeycomb about half a minute later.
  The triggers look at 10-minute windows, so they are unaffected.
- Spans of one trace that arrive more than 30 s apart (for example a long
  OpenTofu run) are decided in separate batches. At rate 1 all are kept;
  with sampling on, the probabilistic policies hash the trace ID, so the
  pieces still agree, except where only one piece has an error.
- **Sampling health checks affects the silence trigger** ("no data from
  Whisper", fewer than 1 `GET /healthz` span in 10 minutes). With 20 checks
  per window, rate 2 almost never keeps none by chance, rate 4 about once a
  day. The inventory says so beside the setting.
- `recordpolicy` is an alpha feature gate: check the collector's changelog
  when upgrading the image. If it were removed, the collector would fail to
  start on the unknown gate rather than send wrong weights. **(inferred)**
- Queries that filtered infrastructure metrics on a missing `service.name`,
  or on `service.name = otelcol-contrib`, need `homelab-infra` now. None of
  the OpenTofu boards or triggers did.
- The desktop gets the new name only after `install-otel-collector.ps1` is
  rerun there.
- The debug log no longer shows span contents. Set
  `otel_debug_verbosity: detailed` and rerun the playbook to see them.
