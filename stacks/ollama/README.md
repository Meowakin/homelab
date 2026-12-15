# ollama

A local LLM server for small admin jobs (for example sorting notes), called by
GitHub Actions jobs running on this host's self-hosted runner, with a small
telemetry proxy in front of it.

- **Localhost only.** Callers use `127.0.0.1:11434`, which is the telemetry
  proxy. Ollama itself listens on `127.0.0.1:11435`, and only the proxy
  should talk to it. Neither has authentication, so they must never be
  published on the LAN or internet.
- **CPU only.** The Ryzen's Radeon Vega iGPU isn't supported by Ollama, so
  stick to small models. The default is `qwen3:4b-instruct`, which answers
  directly; plain `qwen3:4b` is a "thinking" model that writes out its
  reasoning first, which is slow on CPU.
- **Models live in `/home/ollama`** on the host, because `/var` is too small.

Deployed by `ansible/ollama.yml`, which also builds the proxy, pulls the
models listed in `ollama_models` and runs a one-line smoke test.

## The telemetry proxy (`proxy/`)

Ollama has no OpenTelemetry, so `proxy/proxy.py` forwards every request to it
unchanged and sends one span per request to the OTel collector (service
`ollama`): endpoint, model, token counts, Ollama's own timings, time to the
first chunk, and whether the caller hung up. **It never records prompt or
response text**; bodies pass through in memory only. Streamed answers are
passed on chunk by chunk as they arrive, and the numbers are read from the
last line. The top of `proxy.py` explains the details, and
[decision 0024](../../docs/decisions/0024-trace-ollama-through-a-localhost-proxy.md)
explains why.

Callers can join their own trace by sending a W3C `traceparent` header, and
tie calls into one conversation with an `X-Conversation-Id` header (an ID,
never text).

## Try it on the host

```
curl -s http://127.0.0.1:11434/api/tags          # models that are pulled
curl -s http://127.0.0.1:11434/api/generate \
  -d '{"model":"qwen3:4b-instruct","prompt":"Say hi","stream":false}'
curl -s http://127.0.0.1:11434/proxy/healthz     # the proxy alone
curl -s http://127.0.0.1:11435/api/version       # Ollama directly (not traced)
```
