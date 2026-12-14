# 0006. Secrets in an Ansible Vault file in the repo

- **Status:** Superseded by [0007](0007-secrets-in-1password.md)
- **Date:** 2026-12-03 (PR #21, closes #8); superseded 2026-12-11 (PR #44)
- **Sources:** #8, PR #13, PR #21, PR #44

## Context

The Honeycomb key was copied by hand into the collector's `.env` on trixie
(PR #13). #8 asked for secrets as code, choosing between Ansible Vault and
SOPS, so that a fresh deploy needs no manual secret handling.

## Decision (at the time)

Ansible Vault: an encrypted `group_vars/all/vault.yml` committed to the repo,
with `vault_*` variables mapped to plain names in `vars.yml`. The vault
password was a file on the PC, mounted into the dev container. Playbooks
wrote `.env` files on the host (mode 600, `no_log`).

SOPS was not chosen because Ansible Vault is built into Ansible and needs no
extra tool ("as few tools as possible"; confirmed by the owner 2026-12-14).

## Why it was superseded

The repo is public. An encrypted file in a public repo can be downloaded and
attacked offline for as long as anyone likes, and stays in the history after
it is removed. See 0007.

## Consequences that remain

The old `vault.yml` is still in git history, so its contents are only as safe
as the vault password was. If that password wasn't long and random, the
secrets should be rotated (PR #44, "What this doesn't fix").
