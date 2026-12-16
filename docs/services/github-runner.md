# github-runner

## What it does

A self-hosted GitHub Actions runner that runs the private notes repo's
workflows on trixie, so they can reach [Ollama](ollama.md) and
[Whisper](whisper.md).

## Where it runs

trixie, as `github-runner.service` (systemd, not a container), deployed by
`ansible/github-runner.yml`. Installed in `/home/github-runner/actions-runner`.

## Configuration

- `runner_repo` in `vars.yml` (today `Meowakin/notes`); name and label
  default to the host name (`trixie`).
- User `github-runner`: no password, no sudo, **not** in the docker group.
- Sandboxing: `ProtectSystem=strict`, `ProtectHome=read-only`, writable only
  in its home and a private `/tmp`, `NoNewPrivileges`.
- Installed once, checked against GitHub's SHA-256; updates itself after that.

## Secrets

- Registration token: `-e runner_token=...` on the first run only (expires in
  an hour, never stored).
- `whisper_collector_token` → `~github-runner/.config/whisper-collector.env`
  (mode 600), for the "Collect transcripts" workflow.

## Depends on

Outgoing HTTPS to GitHub. Jobs use Ollama and Whisper on trixie.
Jobs are started by the [workflow-timers](workflow-timers.md) or by hand.

## Telemetry and health

**In Honeycomb**

Nothing. The runner and its jobs are not instrumented.

**Only on trixie and GitHub**

- Runner service log on trixie: `journalctl -u github-runner`, plus the
  runner's own `_diag` folder in its install directory.
- Job logs and runner status (Idle / Active / Offline) are on GitHub: the
  notes repo's Actions runs and its Settings > Actions > Runners page.

## Operating it

- Register again: get a token from the notes repo's "New self-hosted runner"
  page and run `ansible-playbook ansible/github-runner.yml -e runner_token=XXXX`.
- `systemctl status github-runner`, `journalctl -u github-runner`.

## Decisions

[0015](../decisions/0015-self-hosted-runner-for-the-private-notes-repo.md)
