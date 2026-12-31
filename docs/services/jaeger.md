# jaeger

## What it does

Shows the homelab's recent traces on a local web page, mainly for its map of
which service calls which (**System Architecture**). It is a trial next to
Honeycomb, which is still where telemetry is kept and where alerts come from.

## Where it runs

trixie, stack `stacks/jaeger/` → `/opt/stacks/jaeger/`, deployed by
`ansible/jaeger.yml`. One container, `jaegertracing/jaeger` (pinned), on the
host network. Everything it listens on is loopback only:

| Address | What |
| --- | --- |
| `127.0.0.1:16686` | Web page and its API, over plain HTTP. No login of its own. [Traefik](traefik.md) adds HTTPS and a login. |
| `127.0.0.1:16685` | The same queries over gRPC (unused) |
| `127.0.0.1:14318` | OTLP over HTTP, from the collector |
| `127.0.0.1:13133` | Health |

## Configuration

- `stacks/jaeger/jaeger.yaml`: storage is memory only, holding up to
  `max_traces` traces. After that the oldest is dropped. A restart starts
  empty.
- `stacks/jaeger/docker-compose.yml`: the memory limit (`mem_limit`, with
  `GOMEMLIMIT` a little under it). Raise both if you raise `max_traces`.
- What it receives is decided in the [collector](otel-collector.md), by the
  `traces/jaeger` pipeline: the homelab's own traces, before sampling, without
  health checks. The game's traces and anything without a namespace are not
  sent.
- Inventory: `otel_bind_addr` and `otel_service_namespace`, for Jaeger's own
  spans.

## Secrets

None.

## Depends on

Docker on trixie, and the [otel-collector](otel-collector.md) for its data.
Nothing depends on Jaeger. If it is down, the collector retries briefly and
then drops Jaeger's copy.

## Telemetry and health

**In Honeycomb**

- **Dataset `jaeger`**: a span per request to its web page or API. They only
  appear when someone uses it.
- **Dataset `metrics`**: the container's CPU, memory and Docker health, through
  `docker_stats`. The collector's `otelcol_exporter_*` metrics for
  `otlp_http/jaeger` say what was sent and what failed.
- Jaeger can't trace the batches it receives, so its link in the
  [architecture diagram](../architecture.md) is one of the hand-kept ones
  (`extra_links`).

**Only on trixie**

- Its own log: `docker compose logs jaeger` in the stack folder.
- The traces it holds, until a restart.

## Operating it

Open `https://jaeger.<domain>` and log in. If Traefik is down, the SSH tunnel
still works. Open it from the desktop, then go to http://localhost:16686:

```
ssh -N -L 16686:127.0.0.1:16686 <user>@<trixie>
```

- **System Architecture** is the service map. A line needs a caller's span and
  the called service's span in the same trace. A service that calls nothing and
  isn't called has no line.
- No traces: check that the container is healthy, then look for
  `otlp_http/jaeger` errors in the collector's log.

## Decisions

[0040](../decisions/0040-jaeger-for-local-traces.md),
[0041](../decisions/0041-traefik-as-the-https-front-door.md),
[0008](../decisions/0008-host-network-and-nftables-instead-of-published-ports.md),
[0032](../decisions/0032-docker-health-checks-every-60-seconds.md),
[0034](../decisions/0034-service-graph-from-the-collector.md)
