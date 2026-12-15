# 0014. Ollama as the local LLM: CPU only, localhost only, a small instruct model

- **Status:** Accepted
- **Date:** 2026-12-03 (PR #24); model changed 2026-12-07 (`346ff44`)
- **Sources:** project goal, PR #24 and its comment, commit `346ff44`, `stacks/ollama/README.md`

## Context

The plan was a local LLM on trixie that GitHub Actions jobs can call for
minor admin tasks, such as organizing and categorizing notes in the private
notes repo, without sending them to an outside service. Privacy is the
reason (confirmed by the owner 2026-12-14): these jobs are meant to process
sensitive notes regularly. AI coding agents also have access to the notes repo,
so this limits routine exposure rather than removing it. trixie has a Ryzen 5
5400U, 15 GiB RAM and an iGPU that Ollama doesn't support.

## Decision

- **Ollama** (`ollama/ollama`, pinned) as a Compose stack.
- **Localhost only** (`127.0.0.1:11434`): the API has no authentication, and
  its only callers (the self-hosted runner's jobs, 0015) are on the same host.
- **CPU-friendly limits:** one model loaded, one request at a time, unload
  after 10 idle minutes.
- **Models on `/home/ollama`**, because `/var` is too small.
- **Model `qwen3:4b-instruct`.** The first choice, `qwen3:4b`, now points at a
  "thinking" build that writes out its reasoning first, which is slow on CPU
  and noise in the output (seen in the first smoke test).
- Ansible pulls missing models from `ollama_models` and runs a one-line smoke
  test.

## Consequences

- Ollama has no telemetry of its own; request traces must come from callers.
  (Update 2026-12-15: a localhost proxy now records them on the homelab
  side, see [0027](0027-trace-ollama-through-a-localhost-proxy.md).)
- Small models only. Running the actual note jobs lives in the notes repo.
- If AI agents on trixie get more autonomy, sandboxing them is an open
  question (#43).
