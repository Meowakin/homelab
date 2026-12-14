# 0004. Harden SSH and the host: keys only, nftables, automatic security updates

- **Status:** Accepted
- **Date:** 2026-12-02 (merged in PR #21 on 2026-12-03, closes #4)
- **Sources:** #4, PR #21, `ansible/hardening.yml`

## Context

Secrets management and SSH hardening were named as top priorities for the
project. The host started with a default Debian SSH setup.

## Decision

`ansible/hardening.yml`, first in `site.yml`:

- **sshd drop-in** (`/etc/ssh/sshd_config.d/10-hardening.conf`, validated
  with `sshd -t`): no root login, no passwords or keyboard-interactive,
  public keys only, and `AllowUsers` from `ssh_allowed_users` in the
  inventory.
- **Lockout guard:** the play refuses to run if any allowed user has no
  `authorized_keys`.
- **Firewall:** nftables, default-drop input chain, in its own
  `table inet homelab`. It allows established traffic, loopback, ICMP, DHCP
  replies, SSH, and per-service allowlists (see 0008). Debian's default
  `nftables.conf` starts with `flush ruleset`, which would wipe Docker's
  rules, so the file is replaced and only our table is reset, and stopping
  the service deletes only our table.
- **unattended-upgrades** with daily security updates.
- Handlers run even if a later task fails (`force_handlers`), so a changed
  sshd or firewall file always takes effect.

## Alternatives considered

- `ufw` (named in #4 alongside nftables): the owner left this choice to
  Claude, which picked nftables; the owner confirmed it on 2026-12-14. Reasons:
  nftables is Debian's native firewall, so it adds no tool; ufw is a front
  end on top of it, Docker-published ports bypass ufw's rules, and ufw expects
  to own the whole ruleset. ufw's friendlier syntax matters little because
  the rules are written once in Ansible and rarely edited by hand.
- `DOCKER-USER` chain rules for published ports (#18): replaced by not
  publishing LAN ports at all (0008).

## Consequences

- Password logins are refused; a rerun is `changed=0` (verified on trixie,
  PR #21).
- Every new LAN-facing port needs an explicit rule here.
- Still manual: creating the `ansible` account and its sudoers file (#2).
