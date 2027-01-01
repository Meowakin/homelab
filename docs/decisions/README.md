# Decision records

Short records of the decisions that shaped this homelab, in the spirit of
[Architecture Decision Records](https://adr.github.io/). Each says what was
decided, why, and what it costs, so a later change can tell whether the
reasons still hold.

The first batch (0001 to 0021) was written on 2026-12-14 from the git history,
merged pull requests, issues and READMEs. Where a record states a reason that
none of those sources spell out, it is marked **(inferred)**. Correct it if
it is wrong.

## Index

| # | Decision | Status |
| --- | --- | --- |
| [0001](0001-manage-everything-as-code-with-ansible.md) | Manage the homelab as code with Ansible, under five principles | Accepted |
| [0002](0002-run-ansible-only-from-the-dev-container.md) | Run Ansible (and Terraform) only from the VS Code dev container | Accepted |
| [0003](0003-docker-compose-stacks-with-storage-on-home.md) | Run services as Docker Compose stacks, with Docker's storage on `/home` | Accepted |
| [0004](0004-harden-ssh-and-the-host.md) | Harden SSH and the host: keys only, nftables, automatic security updates | Accepted |
| [0005](0005-passphrase-protected-key-through-ssh-agent.md) | Passphrase-protected Ansible key, used through the Windows ssh-agent | Accepted |
| [0006](0006-secrets-in-ansible-vault.md) | Secrets in an Ansible Vault file in the repo | Superseded by 0007 |
| [0007](0007-secrets-in-1password.md) | Secrets in 1Password, read by a read-only service account | Accepted |
| [0008](0008-host-network-and-nftables-instead-of-published-ports.md) | LAN services use the host network and nftables allowlists, not Docker-published ports | Accepted |
| [0009](0009-otel-collector-as-the-only-path-to-honeycomb.md) | One OpenTelemetry collector on trixie is the only path to Honeycomb | Accepted |
| [0010](0010-infrastructure-metrics-from-the-collector.md) | Infrastructure metrics come from the collector, with no Prometheus | Accepted |
| [0011](0011-observability-conventions.md) | Observability conventions: wide events, semantic conventions, versions, health checks | Accepted |
| [0012](0012-trace-ansible-runs.md) | Trace every Ansible run with the opentelemetry callback | Accepted |
| [0013](0013-honeycomb-boards-as-terraform.md) | Honeycomb boards as Terraform, run from the dev container through Ansible | Superseded by 0024 |
| [0014](0014-ollama-cpu-only-localhost-only.md) | Ollama as the local LLM: CPU only, localhost only, a small instruct model | Accepted |
| [0015](0015-self-hosted-runner-for-the-private-notes-repo.md) | A sandboxed self-hosted GitHub Actions runner, for the private notes repo only | Accepted |
| [0016](0016-whisper-speech-to-text-service.md) | Whisper speech-to-text as our own small service with an upload-and-forget inbox | Accepted |
| [0017](0017-remote-access-home-wifi-only-for-now.md) | Remote access to Whisper: home Wi-Fi only for now | Accepted (revisit) |
| [0018](0018-start-workflows-from-timers-on-trixie.md) | Start the notes workflows from systemd timers on trixie, not GitHub's scheduler | Accepted |
| [0019](0019-desktop-metrics-through-trixie-by-script.md) | Desktop host metrics through trixie's collector, installed by a script | Accepted |
| [0020](0020-public-repo-and-agents-md.md) | The repo is public; AI agents follow AGENTS.md | Accepted |
| [0021](0021-proposed-next-decisions.md) | Open proposals: code scanning, approval-gated deploys, backups, telemetry pipeline | Proposed |
| [0022](0022-notes-stay-in-git-no-notes-database.md) | Notes stay in git as structured records; no notes database for now | Accepted |
| [0023](0023-server-side-and-user-side-instrumentation.md) | Server-side (homelab) and user-side (callers) instrumentation, joined by traceparent and shared IDs | Accepted |
| [0024](0024-opentofu-instead-of-terraform.md) | OpenTofu instead of Terraform for Honeycomb as code | Accepted |
| [0025](0025-dedicated-honeycomb-environment.md) | A dedicated `homelab` Honeycomb environment | Accepted |
| [0026](0026-alert-only-on-out-of-sight-failures.md) | Alert only on out-of-sight failures, with two triggers | Accepted |
| [0027](0027-trace-ollama-through-a-localhost-proxy.md) | Trace Ollama through a small localhost proxy, one span per request, never text | Accepted |
| [0028](0028-tail-sampling-and-infra-naming-in-the-collector.md) | Tail sampling in the collector at keep-all; infrastructure is `homelab-infra` | Accepted |
| [0029](0029-telemetry-for-systemd-units-and-ansible-changes.md) | Plain systemd units send spans with a small script; Ansible "changed" is added by wrapping the callback in memory | Accepted |
| [0030](0030-trace-workflow-runs-from-a-timer-on-trixie.md) | Trace finished workflow runs from a timer on trixie, not from a GitHub workflow | Accepted |
| [0031](0031-duckdb-on-trixie-over-a-notes-copy-updated-on-merge.md) | DuckDB on trixie, over a copy of the notes that each merge updates | Accepted |
| [0032](0032-docker-health-checks-every-60-seconds.md) | Docker health checks every 60 seconds, to halve health-check telemetry | Accepted |
| [0033](0033-docs-name-settings-not-values.md) | Docs name the setting, not its current value | Accepted |
| [0034](0034-service-graph-from-the-collector.md) | Count calls between services in the collector, without Prometheus | Accepted |
| [0035](0035-architecture-diagram-from-telemetry-by-pull-request.md) | Draw the architecture diagram from telemetry and change it by pull request | Accepted |
| [0036](0036-name-more-of-the-diagram-from-telemetry.md) | Name the collectors and the phone in the diagram from telemetry | Accepted |
| [0037](0037-review-every-new-service-in-telemetry.md) | Review every new service in telemetry, in the nightly notes review | Accepted |
| [0038](0038-let-a-repo-draw-its-own-diagram.md) | Let a repo draw its own diagram from the collector's page | Accepted |
| [0039](0039-agents-md-holds-only-agent-rules.md) | AGENTS.md holds only agent rules and points to the docs | Accepted |
| [0040](0040-jaeger-for-local-traces.md) | Try Jaeger for local traces, in memory, next to Honeycomb | Accepted |
| [0041](0041-traefik-as-the-https-front-door.md) | Traefik as the HTTPS front door, with a real domain | Accepted |
| [0042](0042-local-dns-on-trixie-with-coredns.md) | DNS for the home network on trixie, with CoreDNS | Accepted |
| [0043](0043-whisper-only-through-traefik.md) | Reach Whisper only through Traefik | Accepted |

## Adding a record

1. Copy [template.md](template.md) to `NNNN-short-title.md` with the next
   number, and add a row to the index above.
2. Fill in Context, Decision and Consequences. Link the issue or PR it came
   from. Mark anything you are assuming rather than quoting as **(inferred)**.
3. If it replaces an earlier decision, set that record's status to
   `Superseded by NNNN` and link both ways. Don't delete or rewrite the old
   record's reasoning: it is history.
4. Update the affected pages in [../services/](../services/) in the same
   change.

Statuses: `Proposed` (written down, not yet decided or built), `Accepted`,
`Superseded by NNNN`, `Rejected`.
