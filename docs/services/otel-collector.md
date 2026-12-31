# otel-collector

## What it does

Receives OTLP from everything in the homelab, scrapes host and container
metrics itself, and forwards it all to Honeycomb. It is the only component
that holds the Honeycomb ingest key. Includes a read-only Docker socket proxy
for container metrics. It also counts the calls between the homelab's services,
for the architecture diagrams.

## Where it runs

trixie, stack `stacks/otel-collector/` → `/opt/stacks/otel-collector/`,
deployed by `ansible/otel-collector.yml`.

| Container | Image | Network | Listens on |
| --- | --- | --- | --- |
| `otel-collector` | `otel/opentelemetry-collector-contrib` (pinned) | host | OTLP 4317 (gRPC), 4318 (HTTP) on `otel_bind_addr`; own metrics on `127.0.0.1:8888`, service graph on `127.0.0.1:8889` |
| `docker-socket-proxy` | `tecnativa/docker-socket-proxy` (pinned) | bridge | `127.0.0.1:2375` |

## Configuration

- `stacks/otel-collector/otel-collector.yaml`:
  - Receivers: `otlp`, `host_metrics` (reads the host's `/` at
    `/hostfs`, per-process off), `docker_stats` (through the proxy), both
    every `collection_interval`,
    `prometheus/self`, `prometheus/coredns` ([CoreDNS](coredns.md)'s metrics).
  - Processors: `memory_limiter`, `batch`, `resource_detection/infra`
    (`host.name`), `resource/infra` (`service.name = homelab-infra`,
    `service.namespace = homelab` on everything it scrapes),
    `tail_sampling` and `transform/sample_rate` on `traces/homelab` only
    (policies `keep-errors`, `health-checks`, `everything-else`; sets
    Honeycomb's `SampleRate`; see
    [0028](../decisions/0028-tail-sampling-and-infra-naming-in-the-collector.md)).
  - Connectors: `routing/traces`, `routing/metrics`, `routing/logs`, by
    the resource's `service.namespace`: `otel_service_namespace` →
    `*/homelab`; one in `honeycomb_swt_namespaces` →
    `*/swt`; anything else, including none → `*/default`.
    `metrics/infra` is not routed.
  - Connector `service_graph`: pairs a caller's client span with the called
    service's server span and counts each pair. It sees the homelab's traces
    before sampling, without health checks (`filter/health_checks`), and the
    collectors' own traces. See
    [0034](../decisions/0034-service-graph-from-the-collector.md).
  - Connector `count/services`: every service that sends anything over OTLP, in
    any namespace, with one count per signal. `prometheus/service_graph`
    serves the list too, for `metric_expiration` after a service last sent
    something. Only read whether a service is there: the numbers don't add up
    across a service's processes. See
    [0037](../decisions/0037-review-every-new-service-in-telemetry.md).
  - Connector `count/workflows`: which scripts each GitHub Actions workflow
    runs, from spans with `cicd.pipeline.name` and `code.file.path`. With the
    service graph's `client_code_file_path` label, that is what a repo needs to
    draw its own diagram. See
    [0038](../decisions/0038-let-a-repo-draw-its-own-diagram.md).
  - Its own traces (`service.telemetry.traces`, experimental) as
    `otel-collector`, sent to its own receiver. `routing/traces` gives them,
    and the desktop collector's, only to the service graph, not to Honeycomb.
    See [0036](../decisions/0036-name-more-of-the-diagram-from-telemetry.md).
  - Exporters: `otlp_http/honeycomb` (the `homelab` environment),
    `otlp_http/swt` (the game's environment), `otlp_http/default`
    (`test`), and `debug` on the routed pipelines but not `metrics/infra`,
    at `otel_debug_verbosity`. `prometheus/service_graph` serves the service
    graph's counts on loopback for the [architecture-diagram](architecture-diagram.md)
    timer to read; there is no Prometheus. `otlp_http/jaeger` sends
    [Jaeger](jaeger.md) the homelab's traces, before sampling and without
    health checks (`traces/jaeger`).
  - Feature gate `processor.tailsamplingprocessor.recordpolicy` (alpha, in
    `docker-compose.yml`): records which policy kept a trace.
- Inventory: `otel_bind_addr` (per host), `honeycomb_endpoint`,
  `otel_service_namespace`, `honeycomb_swt_namespaces`,
  `otel_trace_sample_rate` and `otel_health_check_sample_rate` (keep 1 in N;
  both 1 = keep everything), `otel_health_check_span_re`,
  `otel_debug_verbosity`.
- Firewall: OTLP is accepted only from trixie itself and
  `firewall_otlp_allowed_sources`.
- Proxy: allows only GET/HEAD to containers, events, ping and version.

## Secrets

Ingest keys from 1Password: `honeycomb_homelab_api_key` (environment `homelab`),
`honeycomb_default_api_key` (`test`) and `honeycomb_swt_api_key`
(the game's environment; only looked up while
`honeycomb_swt_namespaces` has entries) →
`/opt/stacks/otel-collector/.env` (mode 600), written by the playbook.

## Depends on

Docker on trixie; Honeycomb's API (outgoing HTTPS).

Sends to it: [Whisper](whisper.md), the [Ollama](ollama.md) proxy, Ansible
and OpenTofu runs from the [dev container](dev-container.md), the
[workflow timers](workflow-timers.md) (starts and run traces), the
[github-runner](github-runner.md) service's stop spans, the
[desktop collector](desktop-otel-collector.md), and the smoke-test scripts.

## Telemetry and health

**In Honeycomb**

- It forwards everything else's telemetry: traces and logs go to a dataset
  per `service.name`; all metrics go to `metrics`.
- What it scrapes itself, into `metrics`: trixie's host metrics
  (`host_metrics`, `host.name = trixie`), every container's CPU, memory,
  network, block I/O, state, uptime, restarts and health-check result
  (`docker_stats`), and its own `otelcol_*` metrics (`prometheus/self`).
  These carry `service.name = homelab-infra`.
- The service graph, into `metrics`: `traces_service_graph_request_total` and
  latency, by `client` and `server`. `connection_type = virtual_node` marks a
  side that sent no spans: an outside host, or `user` for a request whose
  caller sent none. `server_whisper_auth_credential` then says which Whisper
  token it used (`phone` is the iPhone), and `client_code_file_path` which
  script made the call, if the caller recorded it.
- Homelab traces carry `SampleRate` (1 while nothing is sampled) and the
  scope attribute `tailsampling.policy`. They reach Honeycomb only after
  the sampler's `decision_wait` has passed since they ended.
- The collector has **no Docker health check** (its image has no shell or
  HTTP client). Its export-failure metrics travel through the exporter that
  is failing, so when Honeycomb can't be reached the "Collector exports"
  panel goes quiet rather than red; if the collector is down, nothing
  reaches Honeycomb.
- The proxy's health check pings Docker through itself.

**Only on trixie**

- The collector's own log: the `debug` exporter's item counts per batch
  (full items with `otel_debug_verbosity: detailed`), and export errors. The socket proxy's log. Both in Docker's
  `local` log driver (rotation set in `ansible/docker.yml`): `docker compose logs` in the stack
  folder.

## Operating it

- Sampling: set `otel_trace_sample_rate` or `otel_health_check_sample_rate`
  in the inventory and run `ansible/otel-collector.yml`. Errors are always
  kept. Keep the health-check rate at 1 while the "no data from Whisper"
  trigger counts health checks: its window holds only a handful of them,
  so sampling could leave a window empty by chance and fire a false alert.

- `scripts/smoke-test.sh <host>` sends one span (`collector-smoke-test`);
  `scripts/heartbeat.sh <host>` sends one every few seconds.
- Service graph: on trixie, `curl -s http://127.0.0.1:8889/metrics | grep
  request_total`. Counts restart from 0 with the collector. A service that is
  missing isn't sending client spans with a `traceparent` header, or its
  callers aren't.
- Services it has heard from: on trixie, `curl -s
  http://127.0.0.1:8889/metrics | grep ^services_`. Also restarts empty.
- Workflows and their scripts: the same page, `grep ^workflows_`.
- Logs: `docker compose logs -f otel-collector` in the stack folder. 401/403
  from `otlp_http/honeycomb` means a bad key.

## Decisions

[0008](../decisions/0008-host-network-and-nftables-instead-of-published-ports.md),
[0009](../decisions/0009-otel-collector-as-the-only-path-to-honeycomb.md),
[0010](../decisions/0010-infrastructure-metrics-from-the-collector.md),
[0011](../decisions/0011-observability-conventions.md),
[0025](../decisions/0025-dedicated-honeycomb-environment.md),
[0028](../decisions/0028-tail-sampling-and-infra-naming-in-the-collector.md),
[0032](../decisions/0032-docker-health-checks-every-60-seconds.md),
[0036](../decisions/0036-name-more-of-the-diagram-from-telemetry.md),
[0037](../decisions/0037-review-every-new-service-in-telemetry.md),
[0038](../decisions/0038-let-a-repo-draw-its-own-diagram.md),
[0034](../decisions/0034-service-graph-from-the-collector.md),
[0040](../decisions/0040-jaeger-for-local-traces.md)
