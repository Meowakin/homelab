# 0002. Run Ansible (and Terraform) only from the VS Code dev container

- **Status:** Accepted
- **Date:** 2026-12-03 (`run.ps1` removed, PR #21)
- **Sources:** PR #1 comment, PR #21, commits `4350c0e`, `8687748`, `4193880`, `75ed912`, README "Running Ansible"

## Context

The control machine is a Windows desktop. Ansible doesn't run natively on
Windows, and the owner wanted to practise dev containers and "establish good
habits re: 'it works on my machine'" (PR #1 comment). Early on there were two
ways in: a `run.ps1` wrapper around a Docker image, and the dev container.

## Decision

The VS Code dev container (built from the root `Dockerfile`) is the only way
to run Ansible. It pins ansible-core, ansible-lint, collections, the
OpenTelemetry packages, Terraform (checksum-verified) and the 1Password CLI
(signing-key fingerprint checked). `run.ps1` and the image entrypoint were
removed.

Supporting choices:

- The docker-outside-of-docker feature (`moby: false`, because Microsoft's
  moby packages aren't published for Debian trixie) lets the container build
  images on Docker Desktop's engine.
- Every new terminal warns when the `Dockerfile` or requirements changed since
  the image was built, because "Reopen in Container" doesn't rebuild.
- Every file is checked out with LF endings (`.gitattributes`), because
  scripts with CRLF fail on Linux.

## Alternatives considered

- `run.ps1` plus a plain container: removed to keep one path **(inferred:
  two ways to run the same thing drift apart)**.
- Installing Ansible in WSL or on the PC: not discussed; contrary to the
  reproducibility goal **(inferred)**.

## Consequences

- Same tool versions every run; Dependabot can later bump them in one place
  (#36).
- Changing the image needs "Rebuild Container".
- The container is not a security boundary for AI agents (noted in #43).
