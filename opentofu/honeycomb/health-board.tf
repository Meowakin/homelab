# health-board.tf: the "Homelab health" board, an at-a-glance view across
# every stack. Laid out the same way as whisper-board.tf (query specs, then a
# list of panels, then the board); see that file for how the pieces work.
#
# Where the data comes from:
#   - Container health, restarts and uptime: the collector's docker_stats
#     receiver, which reports each container's Docker health-check result
#     (stacks/otel-collector/otel-collector.yaml). Metrics dataset.
#   - Disk, memory and CPU: the collector's host_metrics receiver, on trixie
#     and on the Windows desktop (hosts/desktop). Metrics dataset.
#   - Collector exports: the collector's own metrics (prometheus/self).
#   - Ansible runs: the trace of each playbook run (ansible.cfg).
#
# Queries on the metrics dataset follow Honeycomb's metrics rules: no plain
# COUNT, and counters (restarts, items sent) are turned into "how much it went
# up per time bucket" automatically, so SUM/MAX of them read as increases.

locals {
  # The two filters most container panels use.
  health_state_unhealthy = {
    column = "container.state.health.state"
    op     = "="
    value  = "unhealthy"
  }
  health_state_healthy = {
    column = "container.state.health.state"
    op     = "="
    value  = "healthy"
  }
}

# --- 1. Query specifications -------------------------------------------------

# --- Containers --------------------------------------------------------------

# container.state.health.status reports every state for every container that
# has a health check, with 1 on the current one. So filtered to "unhealthy",
# each line sits at 0 while things are fine and jumps to 1 when one isn't.
data "honeycombio_query_specification" "health_unhealthy" {
  time_range = local.day
  breakdowns = ["container.name"]

  calculation {
    op     = "MAX"
    column = "container.state.health.status"
  }

  filter {
    column = local.health_state_unhealthy.column
    op     = local.health_state_unhealthy.op
    value  = local.health_state_unhealthy.value
  }
}

# The same metric filtered to "healthy": one line per container at 1. A
# container missing from this panel has no health check (or isn't running).
data "honeycombio_query_specification" "health_healthy" {
  time_range = local.day
  breakdowns = ["container.name"]

  calculation {
    op     = "MAX"
    column = "container.state.health.status"
  }

  filter {
    column = local.health_state_healthy.column
    op     = local.health_state_healthy.op
    value  = local.health_state_healthy.value
  }
}

# Restarts that Docker did on its own (restart: unless-stopped). A deploy
# recreates the container instead, which shows under uptime.
data "honeycombio_query_specification" "health_restarts" {
  time_range = local.week
  breakdowns = ["container.name"]

  calculation {
    op     = "MAX"
    column = "container.restarts"
  }
}

# Seconds since each container started. Drops to 0 on every restart or
# redeploy, so a saw-tooth means something keeps restarting.
data "honeycombio_query_specification" "health_uptime" {
  time_range = local.week
  breakdowns = ["container.name"]

  calculation {
    op     = "MIN"
    column = "container.uptime"
  }
}

# --- Hosts -------------------------------------------------------------------

# Fraction of each filesystem in use (1 = full), per host and mount point.
data "honeycombio_query_specification" "health_disk" {
  time_range = local.day
  breakdowns = ["host.name", "mountpoint"]

  calculation {
    op     = "MAX"
    column = "system.filesystem.utilization"
  }

  order {
    op     = "MAX"
    column = "system.filesystem.utilization"
    order  = "descending"
  }
}

# Fraction of memory in use (state = used; the metric also reports cached,
# free and so on).
data "honeycombio_query_specification" "health_memory" {
  time_range = local.day
  breakdowns = ["host.name"]

  calculation {
    op     = "MAX"
    column = "system.memory.utilization"
  }

  filter {
    column = "state"
    op     = "="
    value  = "used"
  }
}

# Fraction of CPU time spent idle. The metric is split by state (user,
# system, idle...), and idle is the simplest single line: dips mean busy.
data "honeycombio_query_specification" "health_cpu_idle" {
  time_range = local.day
  breakdowns = ["host.name"]

  calculation {
    op     = "MIN"
    column = "system.cpu.utilization"
  }

  filter {
    column = "state"
    op     = "="
    value  = "idle"
  }
}

# --- Telemetry pipeline ------------------------------------------------------

# What the collector sent to Honeycomb. The collector has no Docker health
# check (its image has nothing to run one with); if every panel on the board
# goes quiet at once, the collector itself is down, and the "no data from
# Whisper" trigger fires. Export failures are not shown: the collector only
# reports them once one has happened, and through the same export that is
# failing (README, "Known gaps").
data "honeycombio_query_specification" "health_collector" {
  time_range = local.day

  dynamic "calculation" {
    for_each = [
      "otelcol_exporter_sent_spans",
      "otelcol_exporter_sent_metric_points",
    ]
    content {
      op     = "SUM"
      column = calculation.value
    }
  }
}

# --- Ansible -----------------------------------------------------------------

# One point per playbook run (the root span), by playbook.
data "honeycombio_query_specification" "health_ansible_runs" {
  time_range = local.week
  breakdowns = ["name"]

  calculation {
    op     = "MAX"
    column = "duration_ms"
  }
  calculation {
    op = "COUNT"
  }

  filter {
    column = "trace.parent_id"
    op     = "does-not-exist"
  }
}

# Tasks that failed (OpenTelemetry status ERROR), by task. The callback puts
# host, play and task in ansible.task.name, and the error in
# ansible.task.message.
data "honeycombio_query_specification" "health_ansible_failures" {
  time_range = local.week
  breakdowns = ["ansible.task.name", "ansible.task.message"]

  calculation {
    op = "COUNT"
  }

  filter {
    column = "status_code"
    op     = "="
    value  = "2"
  }
  filter {
    column = "trace.parent_id"
    op     = "exists"
  }
}

# --- 2. Panels ---------------------------------------------------------------

locals {
  health_panels = {
    unhealthy = {
      name        = "Unhealthy containers"
      description = "1 while a container's Docker health check is failing. Every line should sit at 0."
      dataset     = var.metrics_dataset
      query_json  = data.honeycombio_query_specification.health_unhealthy.json
    }
    healthy = {
      name        = "Healthy containers"
      description = "1 per container whose health check passes. A container missing here has no health check, or isn't running."
      dataset     = var.metrics_dataset
      query_json  = data.honeycombio_query_specification.health_healthy.json
    }
    restarts = {
      name        = "Container restarts"
      description = "Restarts Docker made on its own after a crash. Should stay at 0."
      dataset     = var.metrics_dataset
      query_json  = data.honeycombio_query_specification.health_restarts.json
    }
    uptime = {
      name        = "Container uptime (s)"
      description = "Seconds since each container started. Drops to 0 on a restart or redeploy."
      dataset     = var.metrics_dataset
      query_json  = data.honeycombio_query_specification.health_uptime.json
    }
    disk = {
      name        = "Disk used (fraction)"
      description = "Share of each filesystem in use, per host and mount point. 1 is full."
      dataset     = var.metrics_dataset
      query_json  = data.honeycombio_query_specification.health_disk.json
    }
    memory = {
      name        = "Memory used (fraction)"
      description = "Share of memory in use, per host."
      dataset     = var.metrics_dataset
      query_json  = data.honeycombio_query_specification.health_memory.json
    }
    cpu_idle = {
      name        = "CPU idle (fraction)"
      description = "Lowest share of CPU time spent idle, per host. Dips mean the host was busy."
      dataset     = var.metrics_dataset
      query_json  = data.honeycombio_query_specification.health_cpu_idle.json
    }
    collector = {
      name        = "Collector: sent to Honeycomb"
      description = "Spans and metric points the collector sent to Honeycomb. A drop to nothing means the collector or its export is down."
      dataset     = var.metrics_dataset
      query_json  = data.honeycombio_query_specification.health_collector.json
    }
    ansible_runs = {
      name        = "Ansible runs"
      description = "Duration of each playbook run, and how many ran."
      dataset     = var.ansible_dataset
      query_json  = data.honeycombio_query_specification.health_ansible_runs.json
    }
    ansible_failures = {
      name        = "Ansible failed tasks"
      description = "Tasks that failed, with their error message. Empty when every run succeeded."
      dataset     = var.ansible_dataset
      query_json  = data.honeycombio_query_specification.health_ansible_failures.json
    }
  }

  # Board order, two panels per row.
  health_panel_order = [
    "unhealthy", "healthy",
    "restarts", "uptime",
    "disk", "memory",
    "cpu_idle", "collector",
    "ansible_runs", "ansible_failures",
  ]

  # Panels shown with the results table under the graph: the ones where the
  # table (per container, per mount point, per task) is the useful part.
  health_combo_panels = ["disk", "ansible_runs", "ansible_failures"]
}

module "health_panel" {
  source   = "./modules/query-panel"
  for_each = local.health_panels

  dataset     = each.value.dataset
  name        = each.value.name
  description = each.value.description
  query_json  = each.value.query_json

  # Columns some queries name before data has created them (columns.tf).
  depends_on = [honeycombio_column.expected]
}

# --- 3. The board -------------------------------------------------------------

resource "honeycombio_flexible_board" "health" {
  name        = "Homelab health"
  description = "Health of every stack at a glance: Docker health checks, restarts, host resources, the collector and Ansible runs. Managed by OpenTofu in opentofu/honeycomb: edits made in the UI are overwritten on the next apply."

  tags = {
    service   = "homelab"
    managedby = "opentofu"
  }

  panel {
    type = "text"
    position {
      x_coordinate = 0
      y_coordinate = 0
      width        = 12
      height       = local.intro_height
    }
    text_panel {
      content = <<-EOT
        **Homelab health.** Top row first: *Unhealthy containers* should be flat
        at 0, and every container should appear under *Healthy containers*.
        Every container gets a Docker health check (see the README); the
        collector has none, so if the whole board goes quiet, check it first.
      EOT
    }
  }

  dynamic "panel" {
    for_each = local.health_panel_order
    content {
      type = "query"
      position {
        x_coordinate = (panel.key % 2) * local.panel_width
        y_coordinate = local.intro_height + floor(panel.key / 2) * local.panel_height
        width        = local.panel_width
        height       = local.panel_height
      }
      query_panel {
        query_id            = module.health_panel[panel.value].query_id
        query_annotation_id = module.health_panel[panel.value].annotation_id
        query_style         = contains(local.health_combo_panels, panel.value) ? "combo" : "graph"
      }
    }
  }
}
