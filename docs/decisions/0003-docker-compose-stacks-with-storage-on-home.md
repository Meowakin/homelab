# 0003. Run services as Docker Compose stacks, with Docker's storage on `/home`

- **Status:** Accepted
- **Date:** 2026-12-01 (first stack, PR #13); storage moved 2026-12-03 (PR #24)
- **Sources:** PR #13, PR #24, `ansible/docker.yml`, `stacks/`

## Context

Services need to be deployable, replaceable and rebuildable from the repo.
trixie's `/var` is only 6.6 GB; `/home` is the large partition. The Ollama
image filled `/var` on its first pull.

## Decision

- Each service is a Docker Compose stack in `stacks/<name>/`, copied to
  `/opt/stacks/<name>/` on the host and started by its playbook with
  `community.docker.docker_compose_v2`.
- Images are pinned to exact versions; our own images are built locally as
  `homelab/<name>:local`.
- Docker's `data-root` and containerd's `root` live under `/home`
  (`docker_data_root`, `containerd_root` in the inventory). Large service data
  (models, the Whisper inbox) is also on `/home`.
- Docker's daemon config sets log rotation.

## Alternatives considered

- Kubernetes or another orchestrator: not considered in the sources;
  Compose fits "as few tools as possible" on one host **(inferred)**.
- Resizing partitions: not discussed; moving storage was the code-only fix
  **(inferred)**.

## Consequences

- The Docker group is root-equivalent, so only `ansible` and `meowakin` are
  in it (`docker_users`), and the GitHub runner user deliberately is not.
- Moving Docker's storage meant every container was recreated once.
