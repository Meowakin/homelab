# 0019. Desktop host metrics through trixie's collector, installed by a script

- **Status:** Accepted
- **Date:** 2026-12-07 (PR #30, closes #27)
- **Sources:** #27, PR #30, `hosts/desktop/README.md`

## Context

The Windows desktop's metrics should sit next to trixie's in the same
`metrics` dataset, without putting a Honeycomb key on the desktop.

## Decision

- `otelcol-contrib` runs as a Windows service (LocalSystem, so it can read
  every performance counter) with `host_metrics` and resource detection.
- It exports over OTLP/HTTP to trixie's collector, which holds the key; the
  desktop is in `firewall_otlp_allowed_sources`. It listens on no LAN ports.
- It is installed by `hosts/desktop/install-otel-collector.ps1`, which pins
  the version, checks the published SHA-256 and validates the config before
  installing. It is safe to rerun.

## Alternatives considered

- Managing Windows with Ansible over SSH/WinRM: more setup than a small
  script for one host; listed as a Known gap.
- Exporting straight to Honeycomb with a second key: kept only as a fallback.

## Consequences

- The desktop needs a fixed IP for the firewall rule (#11).
- Data has gaps whenever the desktop is off.
