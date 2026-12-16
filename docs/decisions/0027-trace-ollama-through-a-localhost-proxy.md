# 0027. Trace Ollama through a small localhost proxy that records one span per request

- **Status:** Accepted
- **Date:** 2026-12-15
- **Sources:** homelab instrumentation audit, finding 16 (approved by the
  owner 2026-12-15: "build the Ollama proxy"); the owner's note that it is
  separate from the reverse proxy question in #7; decision
  [0023](0023-server-side-and-user-side-instrumentation.md) (server-side vs user-side instrumentation)

## Context

Ollama (0014) emits no OpenTelemetry and has no metrics endpoint. Every OTel
option for Ollama instruments the *calling* application, so until now the
homelab only saw container CPU, memory and the health check. The homelab is
the provider of Ollama, so under 0023 it should see what Ollama does whoever
calls it. Ollama does return the useful numbers in every response: model,
prompt and output token counts, and total, model-load, prompt and generation
durations.

Ollama processes private notes (0014), so whatever records its traffic must
never keep or send prompt or response text.

This is not the reverse proxy in #7, which is about putting a front door
(Caddy or Traefik, TLS, names) in front of LAN services. This proxy is
loopback-only, has one upstream, and exists only to observe.

## Decision

- A small homelab-owned service, `stacks/ollama/proxy/` (Python, Starlette,
  uvicorn, httpx, the OpenTelemetry SDK: the same stack as Whisper plus
  httpx), runs in the Ollama stack and is deployed by `ansible/ollama.yml`.
- **It takes Ollama's usual address, `127.0.0.1:11434`**, and Ollama moves to
  `127.0.0.1:11435` behind it. Callers (the notes jobs on the runner) keep
  the address they already use, so nothing in the notes repo has to change.
- **One wide SERVER span per request**, named by the GenAI conventions
  (`chat qwen3:4b-instruct`, `embeddings ...`) for model calls and
  `GET /api/tags` style for the rest. It carries the HTTP fields, the GenAI
  fields (`gen_ai.operation.name`, `gen_ai.request.model`,
  `gen_ai.usage.input_tokens`/`output_tokens`, finish reason, request
  options such as temperature and max tokens), Ollama's own timings as
  `ollama.*_ms`, time to first chunk, tokens per second, an estimated wait
  for the one request slot, a cold-start flag, and the outcome. A
  `traceparent` from the caller is honored, so the span joins the caller's
  trace (0023). `service.name = ollama`, because the spans describe Ollama.
- **Never text.** Prompts, messages, system prompts, schemas and responses
  are forwarded in memory and dropped. Only counts and sizes are recorded
  (number of messages by role, characters sent, images, tools). Tested by
  sending marked text through it and checking no span contained it.
- **Streaming-safe.** See below.
- Its health check is the proxy's own `/proxy/healthz`, so an unhealthy
  container says whether the proxy or Ollama is broken.

### What "streaming needs care" means

By default Ollama doesn't send its answer in one piece. It streams it: a
series of small JSON lines, a word or so each, sent as the model generates
them, so a caller can show the answer as it is written. The token counts and
timings arrive only in the very last line (`"done": true`). A naive proxy
would wait for the whole answer before passing it on, which makes the caller
wait for everything and loses the word-by-word output, and would hold the
whole answer in memory. This proxy instead:

1. passes every chunk on to the caller the moment it arrives, unchanged;
2. reads each line as it goes past, keeps only the numbers, and throws the
   text away;
3. ends the span when the stream ends, which can be minutes after the
   request started;
4. if the caller hangs up partway, still records the span (outcome
   `client_disconnected`) and closes its connection to Ollama, so Ollama
   stops generating an answer nobody will read.

The OpenAI-compatible endpoints (`/v1/...`) stream Server-Sent Events
(`data: {...}` lines) and are handled the same way.

## Alternatives considered

- **Container metrics only (as before).** Shows CPU and memory, not which
  model, how many tokens or why a call was slow.
- **The collector's `httpcheck` receiver on the API.** Up/down and latency of
  a probe only; nothing about real requests.
- **Client-side GenAI spans in the notes repo only.** That is the user's view
  (why it called the model) and still wanted later (0023), but it misses
  every other caller and puts the provider's view in someone else's code.
- **A general reverse proxy (Caddy, Traefik, #7).** Would add a tool, and
  can't read Ollama's response statistics into spans.
- **Keep Ollama on 11434 and put the proxy on a new port.** Every caller would
  have to change, and anything that missed the change would go untraced.

## Consequences

- One more small service of ours to keep pinned and patched (about 450
  lines, one image built on trixie, never pulled).
- Every request takes one extra loopback hop; negligible next to CPU
  inference (inferred).
- Anything that talks to `127.0.0.1:11435` directly bypasses the telemetry.
  Only the proxy is meant to.
- `ollama.wait_ms` (wall time minus Ollama's own `total_duration`) and
  `ollama.cold_start` (model load over 500 ms) are estimates (inferred
  thresholds); check them against real traffic.
- Health checks of the proxy itself are not traced; Ansible's pulls and
  smoke test go through it, so each deploy leaves a few spans.
