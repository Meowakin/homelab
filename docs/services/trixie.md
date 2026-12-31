# trixie (the mini-PC)

## What it does

The one homelab server: a Debian (trixie) mini-PC that runs every Docker
Compose stack and the systemd services below. Named after its Debian release.

## Where it runs

At home on the LAN. Address, SSH user and disk layout are in
`ansible/inventories/home/inventory.yml`; it is the only host in the
`homelab` group. Hardware (from #22): Ryzen 5 5400U, 15 GiB RAM, a small
`/var` (6.6 GB) and a large `/home`.

## Configuration

| Area | What is set | Where |
| --- | --- | --- |
| SSH | No root, no passwords, public keys only, `AllowUsers` from `ssh_allowed_users`; refuses to run if an allowed user has no key | `ansible/hardening.yml` |
| Firewall | nftables `table inet homelab`, default drop. Open: SSH, ICMP, DHCP replies; OTLP 4317/4318 from `firewall_otlp_allowed_sources`; Whisper 9000 from `firewall_whisper_allowed_sources`; HTTPS 443 from `firewall_https_allowed_sources`; DNS 53 from `firewall_dns_allowed_sources` | `ansible/hardening.yml`, `vars.yml` |
| Updates | unattended-upgrades, daily | `ansible/hardening.yml` |
| Docker | Docker CE from Docker's apt repo; log rotation; `data-root` and containerd `root` on `/home` (`docker_data_root`, `containerd_root`); `docker_users` in the docker group | `ansible/docker.yml`, inventory |
| Stacks | Copied to `/opt/stacks/<name>/` | each stack's playbook |

Accounts: `ansible` (runs playbooks, sudo), `meowakin` (the owner), plus
service accounts created by playbooks (`github-runner`, `whisper` uid 10001).

## Secrets

None of its own. Playbooks write service secrets as mode-600 files where
needed (see each service page).

## Depends on

The dev container to configure it; the LAN; GitHub and Docker Hub for
outgoing pulls and the runner.

## Telemetry and health

**In Honeycomb**

- Host metrics (CPU, load, memory, disk, filesystem, network, paging,
  process counts) every `collection_interval` through the [otel-collector](otel-collector.md)
  into the `metrics` dataset, `host.name = trixie`,
  `service.name = homelab-infra`.
- Per-container metrics and health come from the collector's
  `docker_stats` (see each service page).
- Board: **Homelab health** ([honeycomb-boards](honeycomb-boards.md)).

**Only on trixie**

- The systemd journal: sshd and sudo, unattended-upgrades, the Docker
  daemon, the [workflow-timers](workflow-timers.md) and the
  [github-runner](github-runner.md) service. The contrib collector image has
  no `journalctl` for the `journald` receiver.
- Container logs, in Docker's `local` log driver (rotation in `daemon.json`, set by `ansible/docker.yml`).

## Operating it

- Rebuild from scratch: README, "Rebuilding the mini-PC from scratch".
- Still manual: the `ansible` account, its sudoers file and key (#2); a DHCP
  reservation for its IP (#11).

## Decisions

[0001](../decisions/0001-manage-everything-as-code-with-ansible.md),
[0003](../decisions/0003-docker-compose-stacks-with-storage-on-home.md),
[0004](../decisions/0004-harden-ssh-and-the-host.md),
[0005](../decisions/0005-passphrase-protected-key-through-ssh-agent.md),
[0008](../decisions/0008-host-network-and-nftables-instead-of-published-ports.md)
