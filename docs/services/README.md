# Services

One page per service or host, describing the homelab **as it is now**. Edit a
page in the same change that alters the service. For *why* things are the
way they are, follow the links to [../decisions/](../decisions/).

| Page | What it is | Runs on | Deployed by |
| --- | --- | --- | --- |
| [trixie](trixie.md) | The Debian mini-PC: SSH, firewall, updates, Docker | mini-PC | `hardening.yml`, `docker.yml` |
| [dev-container](dev-container.md) | The control environment: Ansible, OpenTofu, 1Password CLI | desktop (Docker Desktop) | VS Code "Rebuild Container" |
| [otel-collector](otel-collector.md) | OpenTelemetry collector and Docker socket proxy; the only path to Honeycomb | trixie | `otel-collector.yml` |
| [jaeger](jaeger.md) | Recent traces and a service map, in memory (localhost only) | trixie | `jaeger.yml` |
| [traefik](traefik.md) | The HTTPS front door for web pages, with a login | trixie | `traefik.yml` |
| [coredns](coredns.md) | DNS for the home network | trixie | `coredns.yml` |
| [ollama](ollama.md) | Local LLM API (localhost only), behind a telemetry proxy | trixie | `ollama.yml` |
| [github-runner](github-runner.md) | Self-hosted Actions runner for the notes repo | trixie | `github-runner.yml` |
| [workflow-timers](workflow-timers.md) | systemd timers that start the notes workflows and trace their finished runs | trixie | `workflow-timers.yml` |
| [whisper](whisper.md) | Speech-to-text for voice notes, with an inbox | trixie | `whisper.yml` |
| [architecture-diagram](architecture-diagram.md) | Timer that draws [the architecture diagram](../architecture.md) from telemetry | trixie | `architecture-diagram.yml` |
| [duckdb](duckdb.md) | DuckDB CLI and a copy of the notes repo, for SQL over the notes | trixie | `duckdb.yml` |
| [honeycomb-boards](honeycomb-boards.md) | Honeycomb boards and triggers as OpenTofu | dev container (talks to Honeycomb's API) | `honeycomb.yml` (not in `site.yml`) |
| [desktop-otel-collector](desktop-otel-collector.md) | The Windows desktop's host metrics | desktop | `hosts/desktop/install-otel-collector.ps1` |

Outside services the homelab depends on: **GitHub** (repos, Actions),
**1Password** (the Homelab vault, see [decision 0007](../decisions/0007-secrets-in-1password.md)),
**Honeycomb** (environment `homelab`, see [decision 0025](../decisions/0025-dedicated-honeycomb-environment.md)),
**Cloudflare** (the domain and public DNS) and **Let's Encrypt** (the HTTPS certificate,
see [decision 0041](../decisions/0041-traefik-as-the-https-front-door.md)).

## Page layout

Each page uses the same headings: **What it does**, **Where it runs**,
**Configuration**, **Secrets**, **Depends on**, **Telemetry and health**,
**Operating it**, and **Decisions**.

**Telemetry and health** has two parts: **In Honeycomb** (what reaches
Honeycomb, in which dataset, and the health check) and **Only on** the host
or service that keeps the rest (logs and signals that never reach Honeycomb,
and where to read them). A log that stays on the host by design is
documented there, not in the README's Known gaps, which lists only gaps we
mean to fix.

Name settings, not their values: point to the inventory variable, compose
key, script constant or OpenTofu local that controls something, instead of
copying its current value (no intervals, schedules, timeouts, sizes or
current variable values), so tuning it never makes the page stale (see
[contributing.md](../contributing.md#keep-the-docs-current)). Never
put a secret value or a new IP or hostname here.
