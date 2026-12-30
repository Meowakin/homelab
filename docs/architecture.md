# Architecture

Which service calls which in the homelab, drawn from telemetry.

- **Solid lines** are calls seen in traces. A timer on trixie redraws them and
  opens a pull request when they change, so this file's history is a log of
  architecture changes.
- **Dotted lines** are links telemetry can't show. They are kept by hand, with
  the names and groups, in `architecture_diagram` in the
  [inventory](../ansible/inventories/home/group_vars/all/vars.yml).

Don't edit the diagram here: the next run would undo it. How it works is on the
[architecture-diagram](services/architecture-diagram.md) page.

<!-- architecture-diagram: begin (generated, don't edit by hand) -->
```mermaid
flowchart LR
  subgraph home["At home"]
    iphone["iPhone shortcut"]
    desktop["Windows desktop"]
    dev_container["Dev container"]
    ansible["Ansible"]
  end
  subgraph trixie["trixie (mini-PC)"]
    notes["Notes workflows"]
    timers["Workflow timers"]
    whisper["Whisper"]
    ollama["Ollama"]
    collector["OpenTelemetry collector"]
  end
  subgraph outside["Outside services"]
    github["GitHub"]
    honeycomb["Honeycomb"]
    onepassword["1Password"]
  end
  dev_container --> ansible
  iphone --> whisper
  notes --> ollama
  notes --> whisper
  timers --> github
  github -. "runs jobs on trixie" .-> notes
  ansible -. "reads secrets" .-> onepassword
  desktop -. "host metrics" .-> collector
  collector -. "all telemetry" .-> honeycomb
```
<!-- architecture-diagram: end -->
