# desktop-otel-collector

## What it does

Sends the Windows desktop's host metrics (CPU, memory, disk, filesystem,
network, paging, every `collection_interval`) to trixie's [collector](otel-collector.md),
which forwards them to Honeycomb's `metrics` dataset.

## Where it runs

On the desktop, as the Windows service `otelcol-contrib` (LocalSystem), in
`C:\Program Files\otelcol-contrib`. Not managed by Ansible.

## Configuration

- `hosts/desktop/otel-collector.yaml`: `host_metrics`, resource detection
  (`host.name`, `os.type`), `service.namespace = homelab` (so trixie routes
  it to the homelab environment), `service.name = homelab-infra` (like
  trixie's infrastructure metrics), OTLP/HTTP exporter to trixie. It also
  sends its own traces, as `desktop-otel-collector`, for the
  [architecture diagram](../architecture.md).
- Installed or upgraded with `hosts/desktop/install-otel-collector.ps1`
  (pinned version, SHA-256 checked, config validated first; `-Version`,
  `-Uninstall`).
- trixie must list the desktop's IP in `firewall_otlp_allowed_sources`.

## Secrets

None. The Honeycomb key stays on trixie.

## Depends on

trixie's collector and firewall rule; a fixed IP for the desktop (#11).

## Telemetry and health

**In Honeycomb**

- Host metrics every `collection_interval` into `metrics`: filter on `host.name` or
  `os.type = windows`. They carry `service.name = homelab-infra`.
- Nothing about the collector itself: its own metrics are not forwarded, and
  trixie uses its traces only to count calls, so
  if it stops, the desktop's metrics just stop (a known gap).

**Only on the desktop**

- Its own metrics at `http://127.0.0.1:8888/metrics`.
- Its log in Event Viewer, source `otelcol-contrib`.

## Operating it

From an admin PowerShell in `hosts\desktop`: `.\install-otel-collector.ps1`
(rerun after changing the config).

## Decisions

[0019](../decisions/0019-desktop-metrics-through-trixie-by-script.md),
[0009](../decisions/0009-otel-collector-as-the-only-path-to-honeycomb.md),
[0028](../decisions/0028-tail-sampling-and-infra-naming-in-the-collector.md),
[0036](../decisions/0036-name-more-of-the-diagram-from-telemetry.md)
