# ollama

A local LLM server for small admin jobs (for example sorting notes), called by
GitHub Actions jobs running on this host's self-hosted runner.

- **Localhost only.** The API listens on `127.0.0.1:11434`. It has no
  authentication, so it must never be published on the LAN or internet.
- **CPU only.** The Ryzen's Radeon Vega iGPU isn't supported by Ollama, so
  stick to small models. The default is `qwen3:4b-instruct`, which answers
  directly; plain `qwen3:4b` is a "thinking" model that writes out its
  reasoning first, which is slow on CPU.
- **Models live in `/home/ollama`** on the host, because `/var` is too small.

Deployed by `ansible/ollama.yml`, which also pulls the models listed in
`ollama_models` and runs a one-line smoke test.

## Try it on the host

```
curl -s http://127.0.0.1:11434/api/tags          # models that are pulled
curl -s http://127.0.0.1:11434/api/generate \
  -d '{"model":"qwen3:4b-instruct","prompt":"Say hi","stream":false}'
```
