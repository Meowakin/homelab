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
   (with secrets read from 1Password), Docker Compose, GitHub, Traefik and
   CoreDNS (the way in to web pages at home), and OpenTofu (only for
   Honeycomb boards and triggers, run from the dev container).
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
| `ansible/jaeger.yml` | Deploys Jaeger, a local web page for recent traces and a service map (localhost only) |
| `ansible/coredns.yml` | Deploys CoreDNS, DNS for the home network |
| `ansible/traefik.yml` | Deploys Traefik, the HTTPS front door for web pages, with its certificate |
| `ansible/ollama.yml` | Deploys the Ollama local LLM (localhost only) and its telemetry proxy, pulls its models, runs a smoke test |
| `ansible/github-runner.yml` | Self-hosted GitHub Actions runner for Meowakin/notes (own user, sandboxed service) |
| `ansible/duckdb.yml` | DuckDB CLI (pinned, checksum verified) and the folder for a copy of the notes that each merge updates (see [docs/services/duckdb.md](docs/services/duckdb.md)) |
| `ansible/honeycomb.yml` | Runs the Honeycomb OpenTofu stack from the dev container (`--check` = plan). Not part of `site.yml` |
| `ansible/whisper.yml` | Deploys the Whisper speech-to-text service for voice notes (see `stacks/whisper/README.md`) |
| `ansible/workflow-timers.yml` | Timers on trixie that start GitHub Actions workflows on schedule, because GitHub's own scheduler runs late, and that send finished runs to Honeycomb as traces (see [Timers that start GitHub workflows](#timers-that-start-github-workflows)) |
| `ansible/architecture-diagram.yml` | Timer on trixie that draws [docs/architecture.md](docs/architecture.md) from telemetry and opens a pull request when it changes (see [Architecture diagram from telemetry](#architecture-diagram-from-telemetry)) |
| `ansible/inventories/home/` | The home environment: hosts and per-host settings (`inventory.yml`), and shared settings (`group_vars/all/vars.yml`, which also says where each secret comes from in 1Password) |
| `stacks/` | One folder per Docker Compose stack |
| `opentofu/honeycomb/` | Honeycomb boards and triggers as code (see its README) |
| `hosts/desktop/` | OTel collector for the Windows desktop's host metrics (install script, not Ansible) |
| `Dockerfile`, `.devcontainer/` | The Ansible control environment (also has OpenTofu) |
| `docs/architecture.md` | Which service calls which, drawn from telemetry |
| `docs/decisions/` | Decision records: what was chosen and why (see [docs/](docs/README.md)) |
| `docs/services/` | One page per service or host: what it does, where it runs, config, dependencies |

Every infrastructure change updates the matching page in `docs/services/` in
the same pull request, and adds a record to `docs/decisions/` when it makes or
reverses a choice. Docs name the setting that controls something (an
inventory variable, a compose key, a script constant) rather than its current
value, so tuning a setting never makes them stale.

## One-time setup on your PC

You need two files outside the repo. Neither is ever committed.

1. **The SSH key** at `%USERPROFILE%\.ssh\ansible_homelab`, protected with a
   passphrase. To add a passphrase to an existing key:
   `ssh-keygen -p -f $env:USERPROFILE\.ssh\ansible_homelab`
2. **The 1Password service account token** in
   `%USERPROFILE%\.ansible\homelab_op_token`: one line. It lets the dev
   container read the Homelab vault in 1Password and nothing else. See
   [Secrets](#secrets-1password) for how to make it.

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

## Secrets (1Password)

Secrets live in 1Password, in a vault called **Homelab**, and nowhere else:
not in this repo, and not in a file on your PC. Each one is a **Password**
item named exactly like the Ansible variable that uses it. `vars.yml` reads
them with a lookup, for example:

```yaml
honeycomb_homelab_api_key: "{{ lookup('community.general.onepassword', 'honeycomb_homelab_api_key', vault=op_vault) }}"
```

A playbook calls the 1Password CLI (`op`, installed in the dev container) when
it uses the value, so changing a secret is: edit it in 1Password, rerun the
playbook. Playbooks then write secrets onto the host where a service needs
them (for example a stack's `.env`, mode 600). Never create or edit those
files on the host by hand.

Why not Ansible Vault in the repo: this repo is public. An encrypted file in a
public repo can be downloaded and attacked offline for as long as anyone
likes, and stays in the history after it's removed. The old `vault.yml` is
still in this repo's history, so its contents are only as safe as the vault
password was.

**How the dev container signs in.** A 1Password *service account* is a
non-human account with its own token, limited to the vaults you choose. Ours
can only **read** the Homelab vault; it can't see your other vaults (service
accounts can never see Private or Personal vaults) and can't change anything.
The token is a file on your PC, mounted read-only into the container;
`.devcontainer/shell-init.sh` puts it in `OP_SERVICE_ACCOUNT_TOKEN`, where
`op` looks for it. Anyone with that file can read the Homelab vault, so treat
it like the old vault password.

**One-time setup:**

1. In 1Password, create a vault named `Homelab`.
2. Add one **Password** item per secret below, named exactly as listed, with
   the secret in its password field. Move or copy the values from wherever
   they're saved now.
3. Create the service account: on 1Password.com, open **Developer** >
   **Service accounts** (or **Directory** > **Other**, depending on the plan),
   name it `homelab-dev-container`, give it **read** access to `Homelab` only,
   and set an expiry if offered. Copy the token it shows once.
4. Save the token as `%USERPROFILE%\.ansible\homelab_op_token` (one line,
   nothing else), and also as an item in 1Password so you can find it again.
5. Rebuild the dev container, then check: `op whoami` shows the service
   account, and `op item list --vault Homelab` lists the items.

**If the token leaks**, delete the service account in 1Password (that revokes
it at once) and make a new one. The secrets themselves only need rotating if
someone could have used it.

Current secrets (item names in the Homelab vault):

| Item | What it is |
|---|---|
| `honeycomb_homelab_api_key` | Ingest key for the OTel collector, for the Honeycomb environment `homelab` |
| `honeycomb_config_key` | Configuration key for OpenTofu (opentofu/honeycomb), same environment |
| `honeycomb_default_api_key` | Ingest key for the `test` environment: telemetry the collector receives with no namespace, or an unlisted one |
| `honeycomb_swt_api_key` | Ingest key for the game's (`swt`) Honeycomb environment; only needed while `honeycomb_swt_namespaces` lists something |
| `honeycomb_alert_email` | Address Honeycomb triggers email (personal data, so not in the repo) |
| `whisper_api_token` | The phone's token for the Whisper service (32+ random chars) |
| `whisper_collector_token` | The notes runner's Whisper token (32+ random chars, different) |
| `github_dispatch_token` | Fine-grained GitHub token: Actions read/write on the notes repo only |
| `github_diagram_token` | Fine-grained GitHub token: Contents and Pull requests read/write on this repo only |
| `homelab_domain` | What the sites' names end in, like `home.example.com` (personal data, so not in the repo) |
| `cloudflare_dns_token` | Cloudflare API token: read and edit DNS on that domain only |
| `traefik_login_password` | The shared login for sites without their own (16+ characters). The user name isn't secret: it is the value of `traefik_login_user` in `vars.yml` |

To add a secret: create the item in the Homelab vault, then add a line in
`vars.yml` that looks it up by the same name.

## The domain and its Cloudflare token

1. The domain is registered at Cloudflare, which also hosts its DNS, so there
   is nothing to set up for that.
2. In the Cloudflare dashboard, open My Profile > API Tokens > Create Token,
   and choose the "Edit zone DNS" template.
3. Permissions: **Zone / DNS / Edit** and **Zone / Zone / Read**. Zone
   resources: **Include / Specific zone**, and pick only this domain.
4. Save the token as `cloudflare_dns_token` in 1Password. If you set an expiry,
   note the date: renewals stop working when the token expires.
5. Save `homelab_domain` as a name under the domain, like `home.example.com`,
   not the domain itself. Local DNS answers for everything below that name,
   which would hide a public site or mail on the domain. Nothing has to be
   created at Cloudflare for it.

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

**The token.** The timers need one GitHub token, stored in
1Password as the item `github_dispatch_token`. Make it a fine-grained token that can do as
little as possible:

1. GitHub > Settings > Developer settings > Personal access tokens >
   Fine-grained tokens > Generate new token.
2. Repository access: **Only select repositories**, and pick only the repos in
   `workflow_timers`.
3. Repository permissions: **Actions: Read and write**. Leave everything else
   at "No access" (Metadata: read is added automatically).
4. Pick an expiry and note the date. When it expires, the timers' runs fail
   with HTTP 401 in the journal; make a new token, replace the old one in 1Password and rerun the playbook.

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
(main): <link to the run>`, and the run appears in the repo's Actions tab
within seconds, marked as started by `workflow_dispatch`.

**In Honeycomb**, each start is one `dispatch workflow` span in the
`workflow-timers` dataset: the timer, repo, workflow and ref, whether a timer
or a person started it (`workflow_timer.trigger`), GitHub's status code, how
many tries it took, and the run's ID and link (`cicd.pipeline.run.*`). A start
that failed is an error span with GitHub's message. The script
(`ansible/files/dispatch-workflow.py`) retries network errors and GitHub
408/429/5xx answers (`TRIES` and `RETRY_DELAY_SECONDS` at the top of the
script).

**Joining the workflow's trace (optional).** With `send_traceparent: true` on
a `workflow_timers` entry, the start also passes its trace context to the
workflow as an input named `traceparent`, so the workflow's own spans can join
the same trace. The workflow must declare that input under
`workflow_dispatch: inputs:` first: GitHub refuses inputs a workflow doesn't
declare (HTTP 422).

**Tracing the runs.** The same playbook adds `trace-workflow-runs.timer`:
on the schedule in `workflow_run_traces.on_calendar` it asks GitHub for runs that finished since its last look,
in the repos in `workflow_run_traces`, and sends each one as a trace (run,
jobs, steps) to the `notes-workflows` dataset, where the notes scripts add
their own spans. It uses the same token and keeps the ids of sent runs in a
systemd state folder, so nothing is sent twice. Traces arrive up to one poll
after a run ends. It replaced a notes workflow that did this as one extra
Actions run per run ([decision 0030](docs/decisions/0030-trace-workflow-runs-from-a-timer-on-trixie.md));
see [docs/services/workflow-timers.md](docs/services/workflow-timers.md) for
the fields and how to send a missed run by hand.

## Observability (Honeycomb)

Everything sends OpenTelemetry to the collector on trixie
(`stacks/otel-collector`), which holds the Honeycomb key and forwards it to
the dedicated `homelab` environment (not `test`, which holds unrelated
experiments). Each `service.name` becomes its own dataset in Honeycomb;
metrics share the `metrics` dataset.

For instrumentation decisions (what gets a span, which attributes, how to
record errors, sampling), follow Honeycomb's
[`otel-instrumentation` skill](https://github.com/honeycombio/agent-skills/blob/main/honeycomb/skills/otel-instrumentation/SKILL.md).
Where it and the conventions below differ, the skill wins, except for the
limits on secrets and note or transcript content, which always apply.

**Alerts.** Two Honeycomb triggers email when something meant to stay out of
sight breaks: *a container is unhealthy* (any Docker health check failing,
which includes Whisper's stuck backlog or failed note) and *no data from
Whisper* for the trigger's whole time window (trixie, Docker, the collector
or the export is down). The free plan allows only 2; see
[decision 0026](docs/decisions/0026-alert-only-on-out-of-sight-failures.md)
before adding one, and `opentofu/honeycomb/triggers.tf` for the queries.

| Source | What arrives | Service / dataset |
| --- | --- | --- |
| Ansible runs (dev container) | One trace per playbook run, one span per task per host (#33) | `ansible` |
| Workflow timers (`workflow-timers.yml`) | One span per workflow start, with GitHub's answer and the run's link; one span per run-tracing poll | `workflow-timers` |
| Run tracing (`workflow-timers.yml`) | One trace per finished notes workflow run: run, jobs and steps, up to one poll after it ends | `notes-workflows` |
| GitHub runner service (`github-runner.yml`) | One span each time the service stops, with systemd's reason | `github-runner` |
| OpenTofu (`ansible/honeycomb.yml`) | A few spans per run (init, plan, apply) | `OpenTofu CLI` |
| Whisper | One wide span per request (FastAPI's request span plus Whisper's `whisper.*` fields) and per background transcription | `whisper` |
| Ollama, through its proxy (`stacks/ollama/proxy`) | A span per API request: model, token counts, Ollama's timings, outcome; never prompt or response text | `ollama` |
| Jaeger (`stacks/jaeger`) | A span per request to its web page | `jaeger` |
| Traefik (`stacks/traefik`) | Two spans per request (its arrival, and the call to the service behind it), and request metrics | `traefik`, `metrics` |
| CoreDNS (`stacks/coredns`) | Counts and timings of DNS lookups, never the names | `metrics` |
| Collector `host_metrics`, `docker_stats` | Host and per-container metrics, trixie and the desktop | `metrics` |
| Collector `docker_stats` | Every container's Docker health-check result, state, uptime and restarts | `metrics` (`container.state.*`) |

Every span of an Ansible run also carries details about the run, added by
`ansible/callback_plugins/run_context.py` (the full list is at the top of that
file): `ansible.check_mode` and `ansible.diff_mode`, the playbooks, `--limit`,
tags, the *names* of `-e` variables (never their values), the git branch and
whether the tree was dirty, whether the dev container was up to date, and tool
versions. All values are text, for example `ansible.check_mode = "true"`. In a
dry run, "changed" tasks and handlers only mean they *would* have run, so
filter `ansible.check_mode = "false"` to see what really changed.
`service.version` is the commit that ran.

**Ansible traces.** The `community.general.opentelemetry` callback
(`ansible.cfg`) builds the trace when the run ends. The dev container turns it
on and points it at `http://192.168.150.8:4318` (`remoteEnv` in
`.devcontainer/devcontainer.json`; update it there too if trixie's address
changes). Failed tasks have `error = true` and the module's message in
`ansible.task.message`; filter on `ansible.task.host.status` for `ok`,
`failed`, `skipped`, `ignored` or `unreachable`. A task that changed something
still says `ok` there, so `ansible/callback_plugins/task_changes.py` adds
`ansible.task.changed` (true or false) to each task span, and counts to the
run's root span: `ansible.tasks.total`, `.ok`, `.changed`, `.failed`,
`.skipped` and `.ignored` (counted like the PLAY RECAP: ok includes changed),
plus `ansible.changed` = true if anything changed (#46). These are real
numbers and booleans, unlike the run details above. It also fills in
`ansible.task.message` for failed loops, which the callback leaves empty.
Spans carry the task's arguments as written in the
playbook (before templating, so `{{ honeycomb_homelab_api_key }}`, never the key) but
not task results. If the collector is down (for example while rebuilding
trixie), the run still succeeds and the trace is dropped after the OTLP
timeout set in `remoteEnv`.
Outside the dev container, the callback stays off unless
`ANSIBLE_OPENTELEMETRY_ENABLED=true`.

### Convention: wide events, so add attributes freely

Honeycomb is built on arbitrarily wide events: it bills per event (span), not
per attribute, and every attribute can be filtered, grouped and compared by
BubbleUp. So when adding or changing anything that emits telemetry (a
playbook, `run_context.py`, the Whisper app, a new stack), add any attribute
that *might* help answer a question later, without asking whether it's needed
today: inputs, settings, versions, sizes, counts, durations of sub-steps,
which branch of the code ran, IDs that tie events together. A missing
attribute can't be added to past events; an unused one costs nothing.

The only limits:
- **Never a secret**, or anything that might hold one (a token, a `.env`
  value, an `-e` value). Attributes reach Honeycomb as plain text.
- **Never note or transcript content.** Names, sizes and timings only (see
  `stacks/whisper/README.md`, "Privacy").
- **Put changing values in attribute values, not names.** `host.name =
  "trixie"`, not `trixie.up = true`: each new attribute name becomes a column,
  and a dataset's number of columns is limited.

### Source of truth: OpenTelemetry semantic conventions

When naming attributes, spans or metrics, use the
[OpenTelemetry semantic conventions specification](https://opentelemetry.io/docs/specs/semconv/)
first (`service.name`, `service.version`, `http.request.method`,
`error.type`...). Invent a name only when no convention covers it, and then
prefix it with the service's name (as Whisper does with `whisper.*`).

### Convention: every container has a Docker health check

Health comes from one place for every stack: the `healthcheck:` in its compose
file. Docker runs it on the `interval:` set there (the same for every stack,
[decision 0032](docs/decisions/0032-docker-health-checks-every-60-seconds.md)), and the collector's `docker_stats` receiver
reports the result for each container as `container.state.health.status`
(1 on the current state: `healthy`, `unhealthy` or `starting`), next to
`container.state.status`, `container.restarts` and `container.uptime`. So one
Honeycomb query or trigger covers every stack, for example
`MAX(container.state.health.status)` where `container.state.health.state =
unhealthy`, grouped by `container.name`. The **Homelab health** board
(`opentofu/honeycomb/health-board.tf`) has this and the rest of the
at-a-glance view. A container without a healthcheck
reports no health at all, so add one to every new stack: call the service's
own health endpoint if it has one, else a cheap command that needs the service
to be answering (for example `ollama ls`).

Whisper's health check calls its `/healthz`, whose `GET /healthz` span carries
the service's own numbers (queue, inbox, counters). `/healthz` also answers
503 when a note failed or the backlog is stuck, so those show up as an
unhealthy container: the shared signal covers them too.

The exception is the collector itself: its image has no shell or HTTP client
to run a check with. Its health is its own metrics (`prometheus/self`), and
if it's down, nothing reaches Honeycomb at all.

### Convention: every service reports `service.name` and `service.version`

Set both as OpenTelemetry resource attributes, so every span and metric
carries them without per-span code.

- **Our own services** (Whisper, the Ollama proxy): `service.version` is the short git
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
- **Third-party tools** report their own release (OpenTofu sends its own
  version by itself).

**Everything the homelab sends sets `service.namespace`** (#37), from
`otel_service_namespace` in the inventory. Service names
stay plain (`whisper`). trixie's collector routes by it
([decision 0025](docs/decisions/0025-dedicated-honeycomb-environment.md)):
`homelab` goes to the homelab environment, the namespaces in
`honeycomb_swt_namespaces` (the game, `swt`) to their own, and
anything else, including no namespace, to `test`. So data missing the tag
is missing from the homelab boards. Pass it in through the standard
`OTEL_RESOURCE_ATTRIBUTES` variable (see Whisper's compose file), which every
OpenTelemetry SDK reads; the dev container sets it for Ansible and OpenTofu,
and the desktop collector adds it to its metrics.

### Not instrumented yet

Harder than the items above, roughly easiest first:

- **Docker Engine.** Recent dockerd versions can export traces of their API
  calls, configured with the standard `OTEL_EXPORTER_OTLP_*` variables in the
  daemon's systemd environment (not yet tried here). A drop-in in `docker.yml`
  would turn it on, but applying it restarts every container, and it
  would trace each `docker_stats` poll and health check, so it needs a look at
  volume and a sampling rule in the collector first.
- **System logs** (sshd logins, unattended-upgrades, nftables drops). They're
  in journald, and the contrib collector image has no `journalctl` for the
  `journald` receiver, so this needs a custom image or a forwarder.
- **The GitHub Actions runner's jobs.** No built-in exporter. The runner
  service itself reports each stop (see the table above); what a job does is
  for the workflows to instrument (the notes repo), and a timer can hand them
  its trace context (`send_traceparent`).
- **Linking OpenTofu into the Ansible trace.** OpenTofu honors `TRACEPARENT`,
  but the callback only creates its spans after the run ends, so there's no
  task span ID to hand over while OpenTofu runs.

## Rebuilding the mini-PC from scratch

1. Install Debian with a user `meowakin` and an SSH key for it.
2. Create the `ansible` account, its sudoers file and its authorized key (by
   hand for now, see Known gaps).
3. Reserve the host's IP on the router and update `inventory.yml` if it changed.
4. Run `ansible-playbook ansible/site.yml -e runner_token=XXXX`, with a fresh
   runner registration token from the notes repo (Settings > Actions >
   Runners > New self-hosted runner). It expires after an hour and is only
   needed while the runner isn't registered, so later runs can leave it off.

## Architecture diagram from telemetry

[docs/architecture.md](docs/architecture.md) shows which service calls which.
Nobody draws it: the collector counts the calls it sees in traces, and a timer
on trixie redraws the diagram and opens a pull request when it changed. Merging
that pull request is the review. Boxes carry the services' own names from
telemetry; groups, and links telemetry can't show, are in `architecture_diagram` in `group_vars/all/vars.yml`. How it works is in
[docs/services/architecture-diagram.md](docs/services/architecture-diagram.md).

**The token.** It needs its own GitHub token, stored in 1Password as a
**Password** item named `github_diagram_token`:

1. GitHub > Settings > Developer settings > Personal access tokens >
   Fine-grained tokens > Generate new token.
2. Repository access: **Only select repositories**, and pick only this repo.
3. Repository permissions: **Contents: Read and write** and **Pull requests:
   Read and write**. Leave everything else at "No access" (Metadata: read is
   added automatically).
4. Pick an expiry and note the date. When it expires, the runs fail with HTTP
   401; make a new token, replace the old one in 1Password and rerun the
   playbook.

The ruleset on `main` (repo Settings > Rules > Rulesets) requires a pull
request, so this token can't push there directly. It requires no approvals,
though, so a leaked token could still open a pull request and merge it. The
script never merges.

## Known gaps

- The `ansible` service account is still created by hand (#2).
- There's no teardown playbook yet.
- The Windows desktop's collector is installed by a script (`hosts/desktop/`),
  not Ansible.
- The desktop collector's own health isn't forwarded to Honeycomb, so if it
  stops, the desktop's metrics just stop with nothing to say why.
- The collector's export failures aren't on the health board. The collector
  only reports `otelcol_exporter_send_failed_*` after a failure has happened
  (so a fresh Honeycomb environment has no such columns, and a query naming
  them can't be saved), and it reports them through the same export that is
  failing. The "no data from Whisper" trigger covers a dead export instead.
- An Ansible run that is interrupted (Ctrl-C, a crash, or a playbook that
  breaks the collector) sends no trace at all, because the callback builds
  the trace when the run ends. Fixing it needs a different callback.

Logs and signals that stay on a host by design (container logs, the systemd
journal, the runner's and timers' output) are listed on each
[service page](docs/services/README.md) under "Telemetry and health", not
here.
