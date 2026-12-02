# local-otel-collector

A local OpenTelemetry Collector that forwards everything to Honeycomb. **Intended for testing OpenTelemetry instrumentation locally.** It uses the `contrib` image on purpose: the collector itself will do attribute edits and sampling, which need contrib-only processors (`attributes`, `tail_sampling`, ...). Apps (e.g. Polygon Defense) only need to emit OTLP to it; no collector code or API key lives in the app.

```
app --OTLP :4317 (gRPC) / :4318 (HTTP)--> Collector --> Honeycomb
```

## Run

```
cp .env.example .env      # local runs only; on the homelab Ansible writes .env from the vault
docker compose up -d
./scripts/smoke-test.sh   # sends one span; look for service "collector-smoke-test" in Honeycomb
./scripts/heartbeat.sh    # while troubleshooting: one span every 5s (Ctrl-C to stop; arg = seconds)
docker compose logs -f otel-collector
```

## Point an app at it

```
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318      # HTTP/protobuf
# or  OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317 with OTEL_EXPORTER_OTLP_PROTOCOL=grpc
```

## Troubleshooting: no data in Honeycomb

- The debug exporter runs at `verbosity: detailed`, so `docker compose logs -f otel-collector` shows every span received. Spans in the log but not in Honeycomb means the export failed: look for `otlphttp/honeycomb` errors (401/403 = bad key; the smoke test cannot catch this).
- Check `.env` still has a real `HONEYCOMB_API_KEY`, and the right US/EU endpoint.
- A Classic-environment key needs a dataset header (`x-honeycomb-dataset`); modern keys use `service.name`.

Config: `otel-collector.yaml`. Use an Ingest-capable Honeycomb API key.
