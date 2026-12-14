# 0001. Manage the homelab as code with Ansible, under five principles

- **Status:** Accepted
- **Date:** 2026-11-24 (Ansible setup, PR #1); principles written down 2026-12-03 (PR #21), principle 5 added 2026-12-07 (PR #30)
- **Sources:** PR #1, #2 (comment), #10, PR #21, PR #30, README "Principles"

## Context

The homelab is a Debian mini-PC (`trixie`) used for proofs of concept and a
few small personal admin jobs. The goal from the first commit was to be able
to rebuild it from scratch from this repo "with a single command and
requiring no dependencies to already be installed" (#2).

## Decision

Ansible configures the host, and everything follows the README's principles:

1. **Everything is code.** Nothing on the host is changed by hand; any
   unavoidable manual step is written down and tracked as an issue.
2. **One click to rebuild or tear down.** `ansible-playbook ansible/site.yml`
   brings a fresh host to the full state, and every playbook is idempotent.
3. **As few tools as possible.** Today: Debian, Ansible, 1Password, Docker
   Compose, GitHub, and Terraform for Honeycomb boards only.
4. **Nothing exposed to the internet.** Services listen on localhost or the
   LAN; anything that talks to the outside connects outward.
5. **Playbooks are environment-agnostic.** They target the `homelab` group,
   never a host by name, and read IPs, users, repos and disk layouts from the
   inventory (`ansible/inventories/<env>/`), asserting what they need.

## Alternatives considered

- Hand-configuring the host: rejected by principle 1.
- Roles instead of flat playbooks: wanted for practice, still open (#20).
- Agentless alternatives or other config tools were not discussed in the
  sources. Ansible was chosen up front in PR #1, **(inferred)** partly as a
  learning goal, since the project is explicitly for practice.

## Consequences

- `site.yml` is the single entry point; new services get a playbook and are
  imported there (except `honeycomb.yml`, which runs locally; see 0013).
- Remaining manual steps are listed under "Known gaps" in the README: the
  `ansible` account is still created by hand (#2), there is no teardown
  playbook yet, and the desktop collector is a script (0019).
- Every change should keep `--check --diff` working and a second run at
  `changed=0`.
