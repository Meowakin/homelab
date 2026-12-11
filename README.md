# homelab

My home infrastructure, managed as code: a Debian mini-PC (`trixie`) configured
with Ansible, running services as Docker Compose stacks. It is a place to build
proofs of concept and to run a few small personal admin jobs.

## Principles

Every change to this repo should follow these. When something can't yet, it is
listed under [Known gaps](#known-gaps).

1. **Everything is code.** Users, packages, config files, firewall rules,
   containers and secrets are all defined in this repo and applied by Ansible.
   Nothing on the host is changed by hand. If a manual step is unavoidable, it
   is written down here and tracked as an issue.
2. **One click to rebuild or tear down.** `ansible-playbook ansible/site.yml`
   brings a freshly installed host to the full working state. Every playbook is
   safe to rerun: a second run makes no changes. Tearing the stack down should be
   just as easy (see Known gaps).
3. **As few tools as possible.** Before adding a new tool, check whether one
   already in the stack can do the job. Today the stack is: Debian, Ansible
   (including Ansible Vault for secrets), Docker Compose, GitHub, and
   Terraform (only for Honeycomb boards, run from the dev container).
4. **Nothing exposed to the internet.** Services listen on localhost or the
   LAN only. Anything that has to talk to the outside world connects outward
   (for example, a GitHub Actions self-hosted runner polls GitHub).
5. **Playbooks are environment-agnostic.** Playbooks target the `homelab`
   group, never a host by name, and hold no IPs, usernames, repo names or disk
   layouts. Anything that would change in a different environment lives in the
   inventory (`ansible/inventories/<env>/`), so pointing the same playbooks at
   another set of machines means writing a new inventory, not editing playbooks.
   A playbook asserts the inventory values it needs, so a missing one fails
   with a clear message. Fixed implementation details (ports, install paths)
   stay in the playbook.

## Layout

| Path | What it is |
| --- | --- |
| `ansible/site.yml` | Entry point that builds everything, in order |
| `ansible/hardening.yml` | SSH lockdown, firewall (nftables), automatic security updates |
| `ansible/docker.yml` | Installs Docker |
| `ansible/otel-collector.yml` | Deploys the OpenTelemetry collector stack |
| `ansible/ollama.yml` | Deploys the Ollama local LLM (localhost only), pulls its models, runs a smoke test |
| `ansible/github-runner.yml` | Self-hosted GitHub Actions runner for Meowakin/notes (own user, sandboxed service) |
| `ansible/honeycomb.yml` | Runs the Honeycomb Terraform stack from the dev container (`--check` = plan). Not part of `site.yml` |
| `ansible/whisper.yml` | Deploys the Whisper speech-to-text service for voice notes (see `stacks/whisper/README.md`) |
| `ansible/workflow-timers.yml` | Timers on trixie that start GitHub Actions workflows on schedule, because GitHub's own scheduler runs late (see [Timers that start GitHub workflows](#timers-that-start-github-workflows)) |
| `ansible/inventories/home/` | The home environment: hosts and per-host settings (`inventory.yml`), shared settings (`group_vars/all/vars.yml`) and the encrypted vault |
| `stacks/` | One folder per Docker Compose stack |
| `terraform/honeycomb/` | Honeycomb boards as code (see its README) |
| `hosts/desktop/` | OTel collector for the Windows desktop's host metrics (install script, not Ansible) |
| `Dockerfile`, `.devcontainer/` | The Ansible control environment (also has Terraform) |

## One-time setup on your PC

You need three things outside the repo. None of them is ever committed.

1. **The SSH key** at `%USERPROFILE%\.ssh\ansible_homelab`, protected with a
   passphrase. To add a passphrase to an existing key:
   `ssh-keygen -p -f $env:USERPROFILE\.ssh\ansible_homelab`
2. **The vault password** in `%USERPROFILE%\.ansible\homelab_vault_pass`: one
   line, a long random password. Keep a copy in your password manager; without
   it the secrets in the repo can't be decrypted.
3. **The vault itself** in the folder `%USERPROFILE%\.ansible\homelab-secrets\`,
   as `vault.yml` (encrypted). The dev container mounts this folder at
   `ansible/inventories/home/group_vars/all/secrets/`, where Ansible picks it
   up. Create the folder before opening the container, even if it's empty:
   Docker won't start the container if a mounted folder is missing. Back it up
   with the password, for example as an attachment in your password manager.

Load the key into the Windows ssh-agent once (it remembers keys across
reboots), from an admin PowerShell. Keep only this key in the agent: SSH tries
every key the agent offers, and servers disconnect after a few failures.

```powershell
Get-Service ssh-agent | Set-Service -StartupType Automatic
Start-Service ssh-agent
ssh-add $env:USERPROFILE\.ssh\ansible_homelab
```

## Running Ansible

Ansible runs inside the VS Code dev container, with the pinned versions from
`requirements.txt` and `requirements.yml`. Docker Desktop must be running first.

Open the repo, run "Dev Containers: Reopen in Container", then run
`ansible-playbook ansible/site.yml` in its terminal. VS Code forwards your
Windows ssh-agent and git credentials, so there's no passphrase prompt.

**"Reopen in Container" does not rebuild.** It reuses the existing container,
so after `devcontainer.json`, the `Dockerfile`, `requirements.txt` or
`requirements.yml` change (including by switching branches), run "Dev
Containers: Rebuild Container". The terminal prints a yellow warning when the
`Dockerfile` or requirements files differ from what the container was built
from.

The dev container can also build Docker images (`docker build ...`). It uses
Docker Desktop's engine through the docker-outside-of-docker feature, so built
images show up in Docker Desktop. `moby: false` is set because Microsoft's moby
packages aren't published for Debian trixie, which the base image uses.

Run a single playbook the same way, for example `ansible-playbook ansible/hardening.yml`.
Add `--check --diff` to preview changes without making them.

## Secrets (Ansible Vault)

Secrets live in `vault.yml`, encrypted with Ansible Vault, in a folder on your
PC (`%USERPROFILE%\.ansible\homelab-secrets\`), **not in git**. The dev
container mounts that folder at
`ansible/inventories/home/group_vars/all/secrets/`, and Ansible reads every
file under `group_vars/all/`, subfolders included, so playbooks see the
secrets as before. Ansible decrypts it automatically using the vault password
file.

Why not in git: this repo is public. An encrypted file in a public repo can
be downloaded and attacked offline for as long as anyone likes, and stays in
the history even after it's removed. Keeping it off GitHub means an attacker
needs your PC, not just a good guess at the password.

- Each secret is named `vault_<name>` in `vault.yml` and mapped to `<name>` in
  `vars.yml` beside it, so a search for the name finds both ends.
- Ansible Vault ships with Ansible, so it runs inside the same container. You
  don't install anything on your PC. In the dev container terminal:
  - Create the file the first time: `ansible-vault create ansible/inventories/home/group_vars/all/secrets/vault.yml`
  - Edit it later: `ansible-vault edit ansible/inventories/home/group_vars/all/secrets/vault.yml`

  These open the decrypted text in a VS Code tab; save and close the tab to
  re-encrypt.
- Playbooks write secrets onto the host (for example a stack's `.env`, mode
  600). Never create or edit those files on the host by hand.

Current secrets:

```yaml
vault_honeycomb_api_key: "..."   # Ingest key for the OTel collector
vault_honeycomb_config_key: "..." # Configuration key for Terraform (terraform/honeycomb)
vault_whisper_api_token: "..."   # Bearer token for the Whisper service (32+ random chars)
vault_whisper_collector_token: "..." # The notes runner's Whisper token (32+ random chars, different)
vault_github_dispatch_token: "..." # Fine-grained GitHub token: Actions read/write on the notes repo only
```

`vault.yml` should always start with `$ANSIBLE_VAULT;`, so even the copy on
your PC is never plain text. The `secrets/` folder is in `.gitignore`; if
`git status` ever lists a file from it, stop and find out why before
committing.

## Timers that start GitHub workflows

GitHub's scheduler (`on: schedule` in a workflow) is best effort. In December
2026 it started the notes repo's nightly consolidation 12 to 17 hours late and
skipped most hourly transcript collections, while runs started by hand always
worked. So `ansible/workflow-timers.yml` gives trixie a systemd timer per
workflow that presses "Run workflow" through GitHub's API. The workflow still
runs on whatever runner it names; the timer only starts it. The notes
workflows have no `schedule:` of their own (notes PR 39), so these timers are
the only thing that starts them on a schedule. Those jobs run on trixie's
runner anyway, so a GitHub-side schedule couldn't run them while trixie is
off. "Run workflow" in the Actions tab still works by hand.

The list of timers is `workflow_timers` in `group_vars/all/vars.yml`. Times
are systemd calendar times with a time zone, for example
`*-*-* 21:00:00 America/New_York`; check one with
`systemd-analyze calendar "..."`. If trixie was off at the set time, the
workflow starts as soon as it's back on.

**The token.** The timers need one GitHub token, stored as
`vault_github_dispatch_token`. Make it a fine-grained token that can do as
little as possible:

1. GitHub > Settings > Developer settings > Personal access tokens >
   Fine-grained tokens > Generate new token.
2. Repository access: **Only select repositories**, and pick only the repos in
   `workflow_timers` (today `Meowakin/notes`).
3. Repository permissions: **Actions: Read and write**. Leave everything else
   at "No access" (Metadata: read is added automatically).
4. Pick an expiry and note the date. When it expires, the timers' runs fail
   with HTTP 401 in the journal; make a new token and put it in the vault.

With only this permission, the token can start, re-run and cancel workflow
runs on those repos and read their run logs, but can't read or change the
repos' files, issues or settings.

**Checking on it** (on trixie):

```sh
systemctl list-timers 'workflow-timer-*'          # next and last start of each
journalctl -u 'workflow-timer-*' --since today      # what each start said
sudo systemctl start workflow-timer-notes-consolidate.service   # start it now
```

A successful start logs `Started consolidate-notes.yml on Meowakin/notes
(main)`, and the run appears in the repo's Actions tab within seconds, marked
as started by `workflow_dispatch`.

## Observability (Honeycomb)

Everything sends OpenTelemetry to the collector on trixie
(`stacks/otel-collector`), which holds the Honeycomb key and forwards it. Each
`service.name` becomes its own dataset in Honeycomb; metrics share the
`metrics` dataset.

| Source | What arrives | Service / dataset |
| --- | --- | --- |
| Ansible runs (dev container) | One trace per playbook run, one span per task per host (#33) | `ansible` |
| Terraform (`ansible/honeycomb.yml`) | A few spans per run (init, plan, apply) | `Terraform CLI` |
| Whisper | A span per request, per background transcription, and per `/healthz` call | `whisper` |
| Collector `host_metrics`, `docker_stats` | Host and per-container metrics, trixie and the desktop | `metrics` |
| Collector `docker_stats` | Every container's Docker health-check result, state, uptime and restarts | `metrics` (`container.state.*`) |

**Ansible traces.** The `community.general.opentelemetry` callback
(`ansible.cfg`) builds the trace when the run ends. The dev container turns it
on and points it at `http://192.168.150.8:4318` (`remoteEnv` in
`.devcontainer/devcontainer.json`; update it there too if trixie's address
changes). Failed tasks have `error = true` and the module's message in
`ansible.task.message`; filter on `ansible.task.host.status` for `ok`,
`failed`, `skipped`, `ignored` or `unreachable` (the callback doesn't tell
"changed" apart from `ok`). Spans carry the task's arguments as written in the
playbook (before templating, so `{{ honeycomb_api_key }}`, never the key) but
not task results. If the collector is down (for example while rebuilding
trixie), the run still succeeds and the trace is dropped after about 5 s.
Outside the dev container, the callback stays off unless
`ANSIBLE_OPENTELEMETRY_ENABLED=true`.

### Source of truth: OpenTelemetry semantic conventions

When naming attributes, spans or metrics, use the
[OpenTelemetry semantic conventions specification](https://opentelemetry.io/docs/specs/semconv/)
first (`service.name`, `service.version`, `http.request.method`,
`error.type`...). Invent a name only when no convention covers it, and then
prefix it with the service's name (as Whisper does with `whisper.*`).

### Convention: every container has a Docker health check

Health comes from one place for every stack: the `healthcheck:` in its compose
file. Docker runs it (every 30 s), and the collector's `docker_stats` receiver
reports the result for each container as `container.state.health.status`
(1 on the current state: `healthy`, `unhealthy` or `starting`), next to
`container.state.status`, `container.restarts` and `container.uptime`. So one
Honeycomb query or trigger covers every stack, for example
`MAX(container.state.health.status)` where `container.state.health.state =
unhealthy`, grouped by `container.name`. The **Homelab health** board
(`terraform/honeycomb/health-board.tf`) has this and the rest of the
at-a-glance view. A container without a healthcheck
reports no health at all, so add one to every new stack: call the service's
own health endpoint if it has one, else a cheap command that needs the service
to be answering (for example `ollama ls`).

Whisper's health check calls its `/healthz`, which also sends a wide `healthz`
span with the service's own numbers (queue, inbox, counters). That's extra
detail on top of the shared signal, not a replacement for it.

The exception is the collector itself: its image has no shell or HTTP client
to run a check with. Its health is its own metrics (`prometheus/self`), and
if it's down, nothing reaches Honeycomb at all.

### Convention: every service reports `service.name` and `service.version`

Set both as OpenTelemetry resource attributes, so every span and metric
carries them without per-span code.

- **Our own services** (Whisper so far): `service.version` is the short git
  commit of the last change to the service's own folder (`stacks/<name>`), with
  `-dirty` added when that folder had uncommitted changes at deploy time. The
  playbook works it out from the checkout it runs from and passes it in as
  `<NAME>_VERSION`; the service also reports it in its health endpoint.
  Scoping it to the folder means commits elsewhere don't change it, so they
  don't restart the service.
- **Ansible runs**: the commit of the whole repo (`git describe --dirty`),
  refreshed before every prompt in the dev container's shell
  (`.devcontainer/shell-init.sh`). The ansible-core version is in
  `ansible.version`.
- **Third-party tools** report their own release (Terraform sends
  `service.version` 1.17.3 by itself).

**Our own services also set `service.namespace`** (#37), from
`otel_service_namespace` in the inventory (`homelab` today). Service names
stay plain (`whisper`), and filtering on `service.namespace` separates our
code from third-party tools in Honeycomb. Third-party tools and Ansible runs
don't set it. Pass it in through the standard `OTEL_RESOURCE_ATTRIBUTES`
variable (see Whisper's compose file), which every OpenTelemetry SDK reads.

### Not instrumented yet

Harder than the items above, roughly easiest first:

- **Docker Engine.** Recent dockerd versions can export traces of their API
  calls, configured with the standard `OTEL_EXPORTER_OTLP_*` variables in the
  daemon's systemd environment (not yet tried here). A drop-in in `docker.yml`
  would turn it on, but applying it restarts every container, and it
  would trace each `docker_stats` poll and health check, so it needs a look at
  volume and a sampling rule in the collector first.
- **Ollama.** The server has no OpenTelemetry of its own. Request-level traces
  (model, tokens, duration) have to come from the callers, for example the
  notes jobs, with an Ollama client instrumentation library. Its Docker health
  check and `docker_stats` metrics are what exists today.
- **System logs** (sshd logins, unattended-upgrades, nftables drops). They're
  in journald, and the contrib collector image has no `journalctl` for the
  `journald` receiver, so this needs a custom image or a forwarder.
- **The GitHub Actions runner's jobs.** No built-in exporter; and the plan is
  to move CI off GitHub Actions anyway.
- **Linking Terraform into the Ansible trace.** Terraform honors `TRACEPARENT`,
  but the callback only creates its spans after the run ends, so there's no
  task span ID to hand over while Terraform runs.

## Rebuilding the mini-PC from scratch

1. Install Debian with a user `meowakin` and an SSH key for it.
2. Create the `ansible` account, its sudoers file and its authorized key (by
   hand for now, see Known gaps).
3. Reserve the host's IP on the router and update `inventory.yml` if it changed.
4. Run `ansible-playbook ansible/site.yml -e runner_token=XXXX`, with a fresh
   runner registration token from the notes repo (Settings > Actions >
   Runners > New self-hosted runner). It expires after an hour and is only
   needed while the runner isn't registered, so later runs can leave it off.

## Known gaps

- The `ansible` service account is still created by hand (#2).
- There's no teardown playbook yet.
- The Windows desktop's collector is installed by a script (`hosts/desktop/`),
  not Ansible.
