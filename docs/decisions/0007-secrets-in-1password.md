# 0007. Secrets in 1Password, read by a read-only service account

- **Status:** Accepted (supersedes [0006](0006-secrets-in-ansible-vault.md))
- **Date:** 2026-12-11 (PR #44)
- **Sources:** PR #44, README "Secrets (1Password)", AGENTS.md "Secrets model"

## Context

Ansible Vault kept an encrypted copy of every secret in a public repo (0006).
An intermediate commit (`51062bb`) moved the vault file onto the PC, but that
still left a secret file outside any password manager.

## Decision

- Secrets live only in the **Homelab** vault in 1Password, one Password item
  per secret, named exactly like the Ansible variable that uses it.
- `group_vars/all/vars.yml` reads each with the
  `community.general.onepassword` lookup at run time (item-name form; the
  `op://` form fails with a service account in community.general 14.1.0).
- The dev container signs in as a 1Password **service account** that can
  only read the Homelab vault. Its token is one file on the PC, mounted
  read-only and exported as `OP_SERVICE_ACCOUNT_TOKEN`.
- Playbooks write secrets onto the host only where a service needs them
  (mode 600, `no_log`).
- Ansible Vault must not be reintroduced, and no other way of storing secrets
  in the repo may be added.

## Alternatives considered

- Keep Ansible Vault, but outside the repo: an interim step, dropped in the
  same PR.
- SOPS, or a vault server: each would add a tool. The owner already used
  1Password for personal passwords, so it added no new tool (confirmed by the
  owner 2026-12-14).

## Consequences

- Changing a secret is: edit it in 1Password, rerun the playbook.
- The service account token is the one secret file left; if it leaks, delete
  the service account (revokes it at once).
- The current item list is in the README; add a lookup line in `vars.yml`
  when adding one. Never a value or a realistic placeholder in the repo.
