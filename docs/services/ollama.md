# ollama

## What it does

A local LLM API for small admin jobs, such as sorting and categorizing notes,
called by GitHub Actions jobs on trixie's [self-hosted runner](github-runner.md).

## Where it runs

trixie, stack `stacks/ollama/` → `/opt/stacks/ollama/`, deployed by
`ansible/ollama.yml`. Image `ollama/ollama` (pinned in the compose file).
API on `127.0.0.1:11434` only: no authentication, so never on the LAN.

## Configuration

- Models: `ollama_models` in `ansible/ollama.yml`, today
  `qwen3:4b-instruct`. Missing ones are pulled; others are left alone. The
  first is used for the smoke test.
- Limits (compose): one model loaded, one request at a time, unload after
  10 idle minutes. CPU only (the iGPU isn't supported).
- Storage: `/home/ollama` on the host.

## Secrets

None.

## Depends on

Docker on trixie; the Ollama model registry for pulls.

Used by: notes repo workflows on the [github-runner](github-runner.md).

## Telemetry and health

**In Honeycomb**

- Docker health check `ollama ls` (every 30 s), reported through
  `docker_stats`; container CPU and memory in the `metrics` dataset.
- No request traces: Ollama has no OpenTelemetry, so which model ran, token
  counts and timings are not recorded anywhere.

**Only on trixie**

- Ollama's own log (requests, model loads): `docker compose logs ollama` in
  the stack folder, Docker's `local` log driver (last 30 MB).

## Operating it

On trixie:

```
curl -s http://127.0.0.1:11434/api/tags
curl -s http://127.0.0.1:11434/api/generate -d '{"model":"qwen3:4b-instruct","prompt":"Say hi","stream":false}'
```

## Decisions

[0014](../decisions/0014-ollama-cpu-only-localhost-only.md)
