# 0005. Passphrase-protected Ansible key, used through the Windows ssh-agent

- **Status:** Accepted
- **Date:** 2026-12-02 (merged in PR #21, closes #5)
- **Sources:** #5, PR #21, README "One-time setup on your PC"

## Context

The Ansible SSH key was unencrypted on disk and mounted into the container.

## Decision

The key (`%USERPROFILE%\.ssh\ansible_homelab`) has a passphrase and is
loaded once into the Windows OpenSSH agent. VS Code forwards that agent into
the dev container, so the key file is no longer mounted and there is no
passphrase prompt per run. Keep only this key in the agent, because servers
disconnect after a few failed key attempts.

The dev container pins trixie's host key in the repo's `known_hosts`
(`StrictHostKeyChecking=accept-new`).

## Consequences

- A stolen key file is useless without the passphrase.
- Anything running in the dev container can ask the agent for signatures
  while it is forwarded **(inferred)**; relevant if AI agents get more
  autonomy (#43).
- A future CI deploy would need its own restricted key, not this one (#40).
