# Architecture

Which service calls which in the homelab, drawn from telemetry.

- **Solid lines** are calls seen in traces. A timer on trixie redraws them and
  opens a pull request when they change, so this file's history is a log of
  architecture changes. Boxes carry the names the services have in telemetry.
- **Dotted lines** are links telemetry can't show. They are kept by hand, with
  the groups, in `architecture_diagram` in the
  [inventory](../ansible/inventories/home/group_vars/all/vars.yml).

Don't edit the diagram here: the next run would undo it. How it works is on the
[architecture-diagram](services/architecture-diagram.md) page.

<!-- architecture-diagram: begin (generated, don't edit by hand) -->
```mermaid
flowchart LR
  subgraph home["At home"]
    desktop_otel_collector["desktop-otel-collector"]
    phone["phone"]
    subgraph dev_container["Dev container"]
      ansible["ansible"]
    end
    subgraph trixie["trixie"]
      notes_workflows["notes-workflows"]
      workflow_timers["workflow-timers"]
      whisper["whisper"]
      ollama["ollama"]
      otel_collector["otel-collector"]
      jaeger["jaeger"]
      traefik["traefik"]
    end
  end
  subgraph outside["Outside services"]
    1password["1Password"]
    api_github_com["api.github.com"]
    api_honeycomb_io["api.honeycomb.io"]
  end
  desktop_otel_collector --> otel_collector
  notes_workflows --> api_github_com
  notes_workflows --> ollama
  notes_workflows --> whisper
  otel_collector --> api_honeycomb_io
  phone --> traefik
  phone --> whisper
  traefik --> jaeger
  traefik --> whisper
  workflow_timers --> api_github_com
  api_github_com -. "runs jobs on trixie" .-> notes_workflows
  ansible -. "reads secrets" .-> 1password
  otel_collector -. "copies traces" .-> jaeger
```
<!-- architecture-diagram: end -->
