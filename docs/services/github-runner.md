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
  in its home, `notes_copy_dir` (the notes copy for [duckdb](duckdb.md)) and
  a private `/tmp`, `NoNewPrivileges`.
- Installed once, checked against GitHub's SHA-256; updates itself after that.
- Started by `bin/runsvc.sh` (GitHub's service wrapper, which passes the
  stop signal on), with `KillMode=process` so a running job can finish.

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

Dataset `github-runner`: each time the service stops (crash, restart,
deploy, shutdown), its `ExecStopPost=` sends one `service stopped` span
through `/usr/local/libexec/otel-span`: `systemd.service.result` (`success`
for a clean stop), `systemd.exit_code`, `process.exit.code` or
`systemd.exit_signal`, `systemd.restarts`, and a duration covering how long
the runner had been running. Anything but a clean stop is an error span. The
settings reach only that command, not the jobs. service.version is the last
commit of the playbook and the span sender, not the runner's own release (it
updates itself). The jobs are not instrumented; that is the notes repo's
work.

**Only on trixie and GitHub**

- Runner service log on trixie: `journalctl -u github-runner`, plus the
  runner's own `_diag` folder in its install directory.
- Job logs and runner status (Idle / Active / Offline) are on GitHub: the
  notes repo's Actions runs and its Settings > Actions > Runners page.

## Operating it

- Register again: get a token from the notes repo's "New self-hosted runner"
  page and run `ansible-playbook ansible/github-runner.yml -e runner_token=XXXX`.
- `systemctl status github-runner`, `journalctl -u github-runner`.
- Only one `Runner.Listener` should show under the service's CGroup in
  `systemctl status`. Before 2026-12-18 the unit started `run.sh`, which
  ignores the stop signal, so each restart left the old listener running
  (still holding GitHub's session: "A session for this runner already
  exists"). It now starts `bin/runsvc.sh`, as GitHub's own installer does.
  To clear leftovers: `sudo systemctl stop github-runner`, then
  `sudo pkill -u github-runner -f Runner.Listener`, then start it again.

## Decisions

[0015](../decisions/0015-self-hosted-runner-for-the-private-notes-repo.md),
[0029](../decisions/0029-telemetry-for-systemd-units-and-ansible-changes.md)
