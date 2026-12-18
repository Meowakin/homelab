# ollama

## What it does

A local LLM API for small admin jobs, such as sorting and categorizing notes,
called by GitHub Actions jobs on trixie's [self-hosted runner](github-runner.md).
A small telemetry proxy in front of it records one span per request, because
Ollama has no OpenTelemetry of its own.

## Where it runs

trixie, stack `stacks/ollama/` → `/opt/stacks/ollama/`, deployed by
`ansible/ollama.yml`. Two containers:

- **`ollama-proxy`** (ours, built on trixie from `stacks/ollama/proxy/`,
  never pulled): listens on `127.0.0.1:11434`, Ollama's usual address, so
  callers don't need to know it is there. Host network, loopback only.
- **`ollama`** (image `ollama/ollama`, pinned in the compose file): API on
  `127.0.0.1:11435`, reached only through the proxy.

Neither has authentication, so neither is ever on the LAN.

## Configuration

- Models: `ollama_models` in `ansible/ollama.yml`. Missing ones are pulled; others are left alone. The
  first is used for the smoke test.
- Limits: how many models stay loaded, how many requests run at once and
  how long an idle model stays in memory are the `OLLAMA_*` settings in the
  compose file. CPU only (the iGPU isn't supported).
- Storage: `/home/ollama` on the host.
- Proxy telemetry: `ollama_proxy_otlp_endpoint` and `otel_service_namespace`
  in the inventory, written to the stack's `.env`. Empty endpoint = the proxy
  still forwards but sends no spans.

## Secrets

None.

## Depends on

Docker on trixie; the Ollama model registry for pulls; the
[otel-collector](otel-collector.md) for the proxy's spans (requests still
work if it is down).

Used by: notes repo workflows on the [github-runner](github-runner.md).

## Telemetry and health

**In Honeycomb**

- **Dataset `ollama`**: one SERVER span per API request, from the proxy.
  Model calls are named `chat <model>`, `text_completion <model>` or
  `embeddings <model>`; anything else `GET /api/tags` and so on. Fields:
  - GenAI conventions: `gen_ai.operation.name`, `gen_ai.provider.name`
    (`ollama`), `gen_ai.request.model`, `gen_ai.response.model`,
    `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`,
    `gen_ai.response.finish_reasons`, request options (`temperature`,
    `top_p`, `top_k`, `seed`, `max_tokens`), `gen_ai.output.type` when JSON
    output was asked for, `gen_ai.conversation.id` if the caller sends
    `X-Conversation-Id`.
  - Ollama's own timings: `ollama.total_duration_ms`,
    `ollama.load_duration_ms`, `ollama.prompt_eval_duration_ms`,
    `ollama.eval_duration_ms`; derived `ollama.tokens_per_second`,
    `ollama.time_per_output_token_ms`, `ollama.cold_start` (load time over
    the threshold in `proxy.py`), `ollama.wait_ms` (time outside Ollama's own clock, mostly
    waiting for the single request slot; an estimate).
  - Streaming: `ollama.request.stream`, `ollama.time_to_first_chunk_ms`,
    `ollama.response.chunks`.
  - Sizes, never text: `ollama.request.messages` (and per role),
    `ollama.request.chars`, `ollama.request.images`, `ollama.request.tools`,
    `http.request.body.size`, `http.response.body.size`.
  - HTTP fields, `user_agent.original`, and `ollama.outcome`: `ok`,
    `client_disconnected` (the caller hung up mid-answer; Ollama is told to
    stop), `upstream_error` or `upstream_unreachable` (502). Failures set
    the span status to ERROR with `error.type`.
  - A caller's `traceparent` header is honored, so its spans and these join
    into one trace ([decision 0023](../decisions/0023-server-side-and-user-side-instrumentation.md)).
- **Dataset `metrics`**: both containers' CPU, memory and Docker health
  through `docker_stats`. Ollama's check is `ollama ls`; the proxy's is its
  own `/proxy/healthz` (not forwarded, not traced), so an unhealthy
  container says which of the two is broken.

**Only on trixie**

- Ollama's own log (requests, model loads) and the proxy's log (one start
  line; it doesn't log requests): `docker compose logs ollama` or
  `docker compose logs ollama-proxy` in the stack folder, Docker's `local`
  log driver (rotation set in `ansible/docker.yml`).
- Requests sent straight to `127.0.0.1:11435` bypass the proxy and aren't
  traced.

## Operating it

On trixie:

```
curl -s http://127.0.0.1:11434/api/tags
curl -s http://127.0.0.1:11434/api/generate -d '{"model":"<a model from ollama_models>","prompt":"Say hi","stream":false}'
curl -s http://127.0.0.1:11434/proxy/healthz
cd /opt/stacks/ollama && docker compose ps
```

If calls fail with `{"error":"ollama is not reachable"}` (502), the proxy is
up but Ollama isn't: check the `ollama` container.

## Decisions

[0014](../decisions/0014-ollama-cpu-only-localhost-only.md),
[0023](../decisions/0023-server-side-and-user-side-instrumentation.md) (server-side vs user-side instrumentation),
[0027](../decisions/0027-trace-ollama-through-a-localhost-proxy.md),
[0032](../decisions/0032-docker-health-checks-every-60-seconds.md)
