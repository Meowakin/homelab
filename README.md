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
| `ansible/inventories/home/` | The home environment: hosts and per-host settings (`inventory.yml`), shared settings (`group_vars/all/vars.yml`) and the encrypted vault |
| `stacks/` | One folder per Docker Compose stack |
| `terraform/honeycomb/` | Honeycomb boards as code (see its README) |
| `hosts/desktop/` | OTel collector for the Windows desktop's host metrics (install script, not Ansible) |
| `Dockerfile`, `.devcontainer/` | The Ansible control environment (also has Terraform) |

## One-time setup on your PC

You need two files outside the repo. Neither is ever committed.

1. **The SSH key** at `%USERPROFILE%\.ssh\ansible_homelab`, protected with a
   passphrase. To add a passphrase to an existing key:
   `ssh-keygen -p -f $env:USERPROFILE\.ssh\ansible_homelab`
2. **The vault password** in `%USERPROFILE%\.ansible\homelab_vault_pass`: one
   line, a long random password. Keep a copy in your password manager; without
   it the secrets in the repo can't be decrypted.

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

After changing `devcontainer.json` or the `Dockerfile`, run "Dev Containers:
Rebuild Container"; mounts and features only change on a rebuild.

The dev container can also build Docker images (`docker build ...`). It uses
Docker Desktop's engine through the docker-outside-of-docker feature, so built
images show up in Docker Desktop. `moby: false` is set because Microsoft's moby
packages aren't published for Debian trixie, which the base image uses.

Run a single playbook the same way, for example `ansible-playbook ansible/hardening.yml`.
Add `--check --diff` to preview changes without making them.

## Secrets (Ansible Vault)

Secrets live in `ansible/inventories/home/group_vars/all/vault.yml`, encrypted
with Ansible Vault and committed to git. Ansible decrypts it automatically using
the vault password file.

- Each secret is named `vault_<name>` in `vault.yml` and mapped to `<name>` in
  `vars.yml` beside it, so a search for the name finds both ends.
- Ansible Vault ships with Ansible, so it runs inside the same container. You
  don't install anything on your PC. In the dev container terminal:
  - Create the file the first time: `ansible-vault create ansible/inventories/home/group_vars/all/vault.yml`
  - Edit it later: `ansible-vault edit ansible/inventories/home/group_vars/all/vault.yml`

  These open the decrypted text in a VS Code tab; save and close the tab to
  re-encrypt.
- Playbooks write secrets onto the host (for example a stack's `.env`, mode
  600). Never create or edit those files on the host by hand.

Current secrets:

```yaml
vault_honeycomb_api_key: "..."   # Ingest key for the OTel collector
vault_honeycomb_config_key: "..." # Configuration key for Terraform (terraform/honeycomb)
vault_whisper_api_token: "..."   # Bearer token for the Whisper service (32+ random chars)
```

Before committing, check that `vault.yml` starts with `$ANSIBLE_VAULT;`. A
plain-text `vault.yml` must never be committed.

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
