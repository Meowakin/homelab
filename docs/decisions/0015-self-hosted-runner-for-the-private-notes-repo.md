# 0015. A sandboxed self-hosted GitHub Actions runner, for the private notes repo only

- **Status:** Accepted
- **Date:** 2026-12-07 (PR #25)
- **Sources:** PR #25, PR #34, #40, `ansible/github-runner.yml`

## Context

Workflows in the notes repo need to reach Ollama (0014) and Whisper (0016),
which only listen on trixie or the home LAN.

## Decision

- A GitHub Actions runner on trixie, registered **only to the private
  `Meowakin/notes` repo** (`runner_repo` in the inventory), labelled with the
  host name.
- It runs as a `github-runner` system user with no password, no sudo and
  **no docker group**.
- It runs as our own systemd service with sandboxing: jobs can write only to
  the runner's home and a private `/tmp`.
- Installed once, checked against GitHub's published SHA-256; after that it
  updates itself. The registration token is passed with `-e` on the first
  run only and never stored.
- It only makes outgoing HTTPS connections; nothing new listens.

## Why only the private repo

Anyone who can trigger a workflow can run code on trixie. GitHub advises
against self-hosted runners on public repos, because fork PRs could run code
on them. This repo is public, so deploys from CI (#40) would need a separate,
locked-down setup.

## Consequences

- The runner holds the Whisper collector token
  (`~github-runner/.config/whisper-collector.env`, mode 600).
- The runner's jobs aren't traced yet.
