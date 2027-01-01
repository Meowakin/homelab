# architecture-diagram

## What it does

Draws [the architecture diagram](../architecture.md) from telemetry. On a
schedule it reads which service called which from the
[otel-collector](otel-collector.md), redraws the diagram, and opens a pull
request if it changed.

## Where it runs

trixie, as `architecture-diagram.timer` and `architecture-diagram.service`,
deployed by `ansible/architecture-diagram.yml`. The service runs
`/usr/local/libexec/architecture-diagram`
(`ansible/files/architecture-diagram.py`, Python standard library only) as a
`DynamicUser`. What it remembers (when each link was last seen, the last pull
request) is in `/var/lib/private/architecture-diagram/state.json`. If that is
lost, it starts again from the diagram in the repo.

## Configuration

`architecture_diagram` in `vars.yml`:

- `repo`, `base`, `path`: where the diagram lives. `branch`: the script's own
  branch, which it resets for each new pull request.
- `on_calendar`: when it runs.
- `min_calls`, `forget_after_days`: when a link is drawn and dropped. Days when
  the counts couldn't be read don't count.
- `groups`: the large boxes, and in `members` every service that may be drawn.
  A traced service is listed by the name it has in telemetry (its
  `service.name`, or the host name of an outside service), and that name is
  what the diagram shows. Only things that send no telemetry have a made-up
  name. `inside` puts one group in another.
- `caller_labels`: what names a caller that sends no spans, from what the
  called service recorded about it. For Whisper that is which of its tokens
  the caller used.
- `proxies`: services that pass requests on. A caller named by `caller_labels`
  is then drawn as calling the proxy: phone, then Traefik, then Whisper.
- `extra_links`: links telemetry can't show, drawn dotted.
- `ignore`: services, or single links (`caller > called`), never to draw or
  report.

## Secrets

`github_diagram_token` (1Password): a fine-grained token with Contents and Pull
requests read/write on this repo only. Stored in a root-only file and passed to
the service as a systemd credential.

## Depends on

The collector's service graph page on loopback; outgoing HTTPS to GitHub.

## Telemetry and health

**In Honeycomb**

Dataset `architecture-diagram`: one `update architecture diagram` span per run.
`architecture_diagram.result` is `unchanged`, `opened`, `updated`, `waiting`
(its pull request already shows this diagram), `closed` (the change went away)
or `declined` (you closed the same diagram before). Also
`architecture_diagram.pull_request`, `.links.*` counts, `.days_observed`, and
`.unlisted.names`: services it saw that aren't in the inventory. A run that
couldn't read the counts or reach GitHub is an error span.

**Only on trixie**

The journal (`journalctl -u architecture-diagram`) has the same result, and any
unlisted names.

## Operating it

```sh
systemctl list-timers architecture-diagram.timer
sudo systemctl start architecture-diagram.service     # run it now
journalctl -u architecture-diagram -n 20
```

- **A service is missing.** Look at `architecture_diagram.unlisted.names`. If
  it's there, add that name to a group's `members`. If not, its calls aren't traced: the caller
  must send a client span and a `traceparent` header.
- **A link is wrong or unwanted.** Close the pull request, and add the service
  to `ignore` if it should never be drawn.
- **HTTP 401 or 403:** the token expired or lacks a permission.

## Decisions

[0034](../decisions/0034-service-graph-from-the-collector.md),
[0035](../decisions/0035-architecture-diagram-from-telemetry-by-pull-request.md),
[0036](../decisions/0036-name-more-of-the-diagram-from-telemetry.md),
[0043](../decisions/0043-whisper-only-through-traefik.md)
