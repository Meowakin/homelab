# Desktop (Windows) host metrics

An OpenTelemetry Collector running as a Windows service on the desktop. It scrapes the PC's CPU, memory, disk, filesystem, network and paging metrics (every `collection_interval` in `otel-collector.yaml`) and sends them over OTLP to the collector on trixie, which forwards them to Honeycomb (#27).

```
desktop otelcol-contrib --OTLP/HTTP :4318--> trixie collector --> Honeycomb (metrics dataset)
```

- **No secrets on the desktop.** The Honeycomb key stays on trixie.
- **trixie must allow the desktop.** Its firewall only accepts OTLP from IPs in `firewall_otlp_allowed_sources` (`ansible/hardening.yml`), so the desktop needs a fixed IP (reserve it on the router).
- In Honeycomb, filter the `metrics` dataset on `host.name` (the Windows computer name) or `os.type = windows`.

## Install or update

This host isn't managed by Ansible (see Known gaps in the main README), so the install is a script. From an **admin PowerShell** in this folder:

```powershell
.\install-otel-collector.ps1
```

It downloads the pinned `otelcol-contrib` release from GitHub, checks it against the published SHA-256, validates `otel-collector.yaml` with it, and installs it as the `otelcol-contrib` service (automatic start, restart on failure). Rerun it after changing the config, or with `-Version x.y.z` to upgrade. `-Uninstall` removes the service and its files.

If PowerShell refuses to run the script, allow it for this one session first: `Set-ExecutionPolicy -Scope Process Bypass`.

## Troubleshooting

- `Get-Service otelcol-contrib` shows whether it runs; its logs are in Event Viewer > Windows Logs > Application, source `otelcol-contrib`.
- Running but nothing in Honeycomb: export errors (connection refused or timed out) in the event log usually mean trixie's firewall doesn't allow this PC's IP yet, or the IP changed.
- The collector's own metrics are at http://127.0.0.1:8888/metrics; `otelcol_exporter_send_failed_metric_points` counts failed sends.
