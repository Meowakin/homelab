# local-otel-collector

A local OpenTelemetry Collector that forwards everything to Honeycomb. **Intended for testing OpenTelemetry instrumentation locally.** It uses the `contrib` image on purpose: the collector itself will do attribute edits and sampling, which need contrib-only processors (`attributes`, `tail_sampling`, ...). Apps (e.g. Polygon Defense) only need to emit OTLP to it; no collector code or API key lives in the app.

```
app --OTLP :4317 (gRPC) / :4318 (HTTP)--> Collector --> Honeycomb
```

## Infrastructure metrics

The collector also scrapes metrics itself and sends them to Honeycomb. No Prometheus server is involved. With Honeycomb's time-series metrics, all OTLP metrics in an environment land in its **`metrics`** dataset (Honeycomb routes them; an `x-honeycomb-dataset` header isn't needed), so app and infrastructure metrics share it and are told apart by attributes such as `host.name` and `service.name`.

| Receiver | What | Notes |
| --- | --- | --- |
| `host_metrics` | CPU, load, memory, disk, filesystem, network, paging, process counts | Reads the host's `/` mounted read-only at `/hostfs`. Per-process metrics are off. |
| `docker_stats` | CPU, memory, network, block I/O per container; state, uptime, restarts, and the Docker health-check result (`container.state.health.status`) | Talks to `docker-socket-proxy` on `127.0.0.1:2375`, never to the Docker socket directly. |
| `prometheus/self` | The collector's own metrics, e.g. `otelcol_exporter_send_failed_*` (#17) | Scrapes `127.0.0.1:8888`. |

It also counts calls between the homelab's services from their traces (the `service_graph` connector) and serves the counts on `127.0.0.1:8889`, for the architecture diagrams ([decision 0034](../../docs/decisions/0034-service-graph-from-the-collector.md)).

Everything is collected every `collection_interval` (set per receiver in `otel-collector.yaml`) and tagged with `host.name` by the `resource_detection/infra` processor. In Honeycomb, break the `metrics` dataset down by `host.name` and `container.name`.

Design choices:

- **Host network.** In a bridge network, `host_metrics` would report the container's network interfaces instead of the host's. On the host network nothing is Docker-published, so the host firewall in `ansible/hardening.yml` decides who reaches 4317/4318: by default only the host itself; add LAN senders to `firewall_otlp_allowed_sources`. (A container in a bridge network that sends to the host's IP is blocked by that firewall too.)
- **Socket proxy.** Access to the Docker socket is root on the host. `tecnativa/docker-socket-proxy` passes only read-only calls to the container, events, ping and version endpoints, and listens on loopback only. Anyone who can already reach the host's loopback can read container details (including environment variables) through it; on trixie those are the `ansible` and `meowakin` users, who are in the `docker` group anyway.
- Run locally under Docker Desktop, the host metrics describe Docker's Linux VM, not your PC.

## Run

```
cp .env.example .env      # local runs only; on the homelab Ansible writes .env from 1Password
docker compose up -d
./scripts/smoke-test.sh   # sends one span; look for service "collector-smoke-test" in Honeycomb
./scripts/heartbeat.sh    # while troubleshooting: one span every few seconds (Ctrl-C to stop; arg = seconds)
docker compose logs -f otel-collector
```

## Point an app at it

```
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318      # HTTP/protobuf
# or  OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317 with OTEL_EXPORTER_OTLP_PROTOCOL=grpc
```

## Troubleshooting: no data in Honeycomb

- The debug exporter's verbosity is `otel_debug_verbosity` in the inventory (`OTEL_DEBUG_VERBOSITY`): `basic` makes `docker compose logs -f otel-collector` show item counts per batch, `detailed` every span. Homelab traces appear there and in Honeycomb only after the tail sampler's `decision_wait`, because the tail sampler waits for the rest of the trace. Spans in the log but not in Honeycomb means the export failed: look for `otlphttp/honeycomb` errors (401/403 = bad key; the smoke test cannot catch this).
- Check `.env` still has a real `HONEYCOMB_HOMELAB_API_KEY` (and `HONEYCOMB_DEFAULT_API_KEY`, `HONEYCOMB_SWT_API_KEY`), and the right US/EU endpoint.
- A Classic-environment key needs a dataset header (`x-honeycomb-dataset`); modern keys use `service.name`.

Config: `otel-collector.yaml`. Use an Ingest-capable Honeycomb API key.

## Honeycomb environments

The `routing/*` connectors send apps' OTLP data by `service.namespace`:
`homelab` to the homelab environment, a namespace listed in
`honeycomb_swt_namespaces` (inventory) to that experiment's
environment, and anything else, including no namespace, to `test`. Set it
with `OTEL_RESOURCE_ATTRIBUTES=service.namespace=<name>`. The collector's own
infrastructure metrics are never routed and always go to the homelab
environment.
