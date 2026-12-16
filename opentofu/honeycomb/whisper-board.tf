# whisper-board.tf: the Honeycomb board for the Whisper speech-to-text
# service (stacks/whisper).
#
# The file has three parts, top to bottom:
#   1. Query specifications: one per panel, describing what to calculate.
#   2. A list of panels: a title and description for each query spec.
#   3. The board itself, which lays the panels out in a grid.
#
# OpenTofu doesn't care about the order of blocks in a file (or which .tf
# file they're in); it works out the order to create things from the
# references between them. The order here is just for reading.
#
# Where the data comes from: most panels read the `GET /healthz` span (FastAPI's
# request span for Docker's health check, every 30 seconds), which carries the
# queue, inbox, disk and since-start counters as whisper.* fields (see
# stacks/whisper/README.md, "Telemetry"). The rest read the spans for API
# requests and transcriptions.
#
# To add a panel: write a honeycombio_query_specification below, add an entry
# to local.whisper_panels, and add its key to local.whisper_panel_order.

# "locals" are named values used inside this stack, read as local.<name>. They
# keep repeated values in one place; unlike variables, callers can't set them.
locals {
  # Time windows, in seconds, for how far back each panel looks. healthz arrives every 30s, so a day is plenty of detail.
  # Notes are few (a handful a day), so their panels look back a week.
  day  = 86400
  week = 604800

  # The filter "span name is GET /healthz", used by most panels below.
  healthz = {
    column = "name"
    op     = "="
    value  = "GET /healthz"
  }

  # Spans that do the transcribing: the request span of the synchronous
  # /v1/audio/transcriptions API, and `transcribe_note` for queued voice notes.
  transcribe_spans = "POST /v1/audio/transcriptions,transcribe_note"
}

# --- 1. Query specifications -------------------------------------------------
#
# A `data` block reads or computes something rather than creating anything.
# honeycombio_query_specification is a helper that turns the blocks below into
# the JSON format Honeycomb's query API expects (its `.json` attribute). It
# runs locally and makes no API calls. The blocks mirror the query builder in
# the Honeycomb UI:
#
#   calculation  what to compute: an operation (MAX, P95, COUNT, HEATMAP...)
#                over a column. Each calculation becomes its own graph line.
#   filter       which spans to include (the UI's WHERE). Filters are AND-ed
#                unless filter_combination = "OR".
#   breakdowns   columns to group by (the UI's GROUP BY); one line per value.
#   time_range   how far back to look, in seconds.
#   calculated_field  a temporary column computed from others with a formula,
#                usable in calculations and filters of this query only.

# --- Queue and inbox ---------------------------------------------------------

data "honeycombio_query_specification" "whisper_queue_depth" {
  time_range = local.day

  calculation {
    op     = "MAX"
    column = "whisper.notes.pending"
  }
  calculation {
    op     = "MAX"
    column = "whisper.notes.ready"
  }
  calculation {
    op     = "MAX"
    column = "whisper.notes.failed"
  }

  filter {
    column = local.healthz.column
    op     = local.healthz.op
    value  = local.healthz.value
  }
}

data "honeycombio_query_specification" "whisper_oldest_pending" {
  time_range = local.day

  calculation {
    op     = "MAX"
    column = "whisper.inbox.pending.oldest_seconds"
  }

  filter {
    column = local.healthz.column
    op     = local.healthz.op
    value  = local.healthz.value
  }
}

data "honeycombio_query_specification" "whisper_inbox_files" {
  time_range = local.day

  # A `dynamic` block writes one `calculation` block per item in for_each.
  # This is the same as four hand-written MAX calculations, one per folder;
  # calculation.value is the current item ("incoming", "pending", ...).
  dynamic "calculation" {
    for_each = ["incoming", "pending", "ready", "failed"]
    content {
      op     = "MAX"
      column = "whisper.inbox.${calculation.value}.files"
    }
  }

  filter {
    column = local.healthz.column
    op     = local.healthz.op
    value  = local.healthz.value
  }
}

data "honeycombio_query_specification" "whisper_inbox_bytes" {
  time_range = local.week

  dynamic "calculation" {
    for_each = ["incoming", "pending", "ready", "failed", "archive"]
    content {
      op     = "MAX"
      column = "whisper.inbox.${calculation.value}.bytes"
    }
  }

  filter {
    column = local.healthz.column
    op     = local.healthz.op
    value  = local.healthz.value
  }
}

data "honeycombio_query_specification" "whisper_disk_free" {
  time_range = local.week

  # Free space as a percentage: free / total * 100, worked out per span.
  calculated_field {
    name       = "whisper_disk_free_pct"
    expression = "MUL(DIV($whisper.inbox.disk_free_bytes, $whisper.inbox.disk_total_bytes), 100)"
  }

  # MIN, so a brief dip in free space isn't averaged away.
  calculation {
    op     = "MIN"
    column = "whisper_disk_free_pct"
  }
  calculation {
    op     = "MIN"
    column = "whisper.inbox.disk_free_bytes"
  }

  filter {
    column = local.healthz.column
    op     = local.healthz.op
    value  = local.healthz.value
  }
}

# --- Transcription -----------------------------------------------------------

data "honeycombio_query_specification" "whisper_transcription_latency" {
  time_range = local.week
  breakdowns = ["name"]

  calculation {
    op     = "HEATMAP"
    column = "duration_ms"
  }
  calculation {
    op     = "P95"
    column = "duration_ms"
  }
  calculation {
    op = "COUNT"
  }

  # "in" matches any value in a comma-separated list (no spaces).
  filter {
    column = "name"
    op     = "in"
    value  = local.transcribe_spans
  }
}

# Seconds of compute per second of audio. Below 1 means faster than real time.
# whisper.transcribe_seconds is the model's own time, without the upload or
# waiting for another transcription to finish.
data "honeycombio_query_specification" "whisper_real_time_factor" {
  time_range = local.week
  breakdowns = ["name"]

  calculated_field {
    name       = "whisper_real_time_factor"
    expression = "DIV($whisper.transcribe_seconds, $whisper.audio_seconds)"
  }

  calculation {
    op     = "P50"
    column = "whisper_real_time_factor"
  }
  calculation {
    op     = "MAX"
    column = "whisper_real_time_factor"
  }
  calculation {
    op     = "SUM"
    column = "whisper.audio_seconds"
  }

  filter {
    column = "name"
    op     = "in"
    value  = local.transcribe_spans
  }
  # Skip empty recordings, which would mean dividing by zero.
  filter {
    column = "whisper.audio_seconds"
    op     = ">"
    value  = "0"
  }
}

# --- Requests and errors -----------------------------------------------------

# Every API call except the 30s health check, by route and status code.
data "honeycombio_query_specification" "whisper_requests" {
  time_range = local.week
  breakdowns = ["name", "http.response.status_code"]

  calculation {
    op = "COUNT"
  }

  # Root spans only (spans with no parent): one per incoming request, not
  # the internal steps inside it.
  filter {
    column = "trace.parent_id"
    op     = "does-not-exist"
  }
  filter {
    column = "name"
    op     = "!="
    value  = "GET /healthz"
  }
  # transcribe_note is also a root span, but it's background work, not a
  # request.
  filter {
    column = "name"
    op     = "!="
    value  = "transcribe_note"
  }

  # Busiest routes first in the results table.
  order {
    op    = "COUNT"
    order = "descending"
  }
}

# Spans with OpenTelemetry status ERROR (status_code 2), plus notes that ended
# up failed. Uses whisper.note_status only: the older whisper.status field
# mixed HTTP codes with note states and is not used here.
data "honeycombio_query_specification" "whisper_errors" {
  time_range         = local.week
  breakdowns         = ["name", "whisper.note_status"]
  filter_combination = "OR"

  calculation {
    op = "COUNT"
  }

  filter {
    column = "status_code"
    op     = "="
    value  = "2"
  }
  filter {
    column = "whisper.note_status"
    op     = "="
    value  = "failed"
  }
}

# Counters since the service started. They reset to 0 on a restart.
data "honeycombio_query_specification" "whisper_counters" {
  time_range = local.week

  dynamic "calculation" {
    for_each = [
      "transcriptions",
      "transcription_errors",
      "uploads_accepted",
      "uploads_rejected",
      "uploads_duplicate",
      "notes_acked",
    ]
    content {
      op     = "MAX"
      column = "whisper.since_start.${calculation.value}"
    }
  }

  filter {
    column = local.healthz.column
    op     = local.healthz.op
    value  = local.healthz.value
  }
}

# --- Service health ----------------------------------------------------------

data "honeycombio_query_specification" "whisper_healthz_latency" {
  time_range = local.day

  calculation {
    op     = "P95"
    column = "duration_ms"
  }
  calculation {
    op = "COUNT"
  }

  filter {
    column = "name"
    op     = "="
    value  = "GET /healthz"
  }
}

# Uptime drops back to 0 on every restart. Grouped by version and model, so a
# deploy of new code or a model change shows up as a new line.
data "honeycombio_query_specification" "whisper_uptime" {
  time_range = local.week
  breakdowns = ["service.version", "whisper.model.model_name"]

  calculation {
    op     = "MIN"
    column = "whisper.uptime_seconds"
  }

  filter {
    column = local.healthz.column
    op     = local.healthz.op
    value  = local.healthz.value
  }
}

# --- 2. Panels ---------------------------------------------------------------

locals {
  # One entry per panel. The key on the left (queue_depth, ...) is just a name
  # for OpenTofu to tell the panels apart; it is never shown in Honeycomb.
  # `name` and `description` are what the board shows on the panel.
  whisper_panels = {
    queue_depth = {
      name        = "Queue depth"
      description = "Voice notes waiting to be transcribed (pending), waiting to be collected (ready) and failed."
      query_json  = data.honeycombio_query_specification.whisper_queue_depth.json
    }
    oldest_pending = {
      name        = "Oldest pending note (s)"
      description = "Age of the oldest note still waiting to be transcribed. A line that keeps climbing means the queue is stuck."
      query_json  = data.honeycombio_query_specification.whisper_oldest_pending.json
    }
    inbox_files = {
      name        = "Inbox files by stage"
      description = "Files in each inbox folder: incoming, pending, ready and failed."
      query_json  = data.honeycombio_query_specification.whisper_inbox_files.json
    }
    inbox_bytes = {
      name        = "Inbox and archive size (bytes)"
      description = "Disk used by each inbox folder and by the archive of collected recordings."
      query_json  = data.honeycombio_query_specification.whisper_inbox_bytes.json
    }
    disk_free = {
      name        = "Disk free on the inbox volume"
      description = "Free space on the volume holding the inbox, as a percentage and in bytes."
      query_json  = data.honeycombio_query_specification.whisper_disk_free.json
    }
    transcription_latency = {
      name        = "Transcription latency"
      description = "How long each transcription took, for the synchronous API (POST /v1/audio/transcriptions, including the upload) and queued voice notes (transcribe_note)."
      query_json  = data.honeycombio_query_specification.whisper_transcription_latency.json
    }
    real_time_factor = {
      name        = "Real-time factor"
      description = "Seconds of compute per second of audio. Below 1 is faster than real time."
      query_json  = data.honeycombio_query_specification.whisper_real_time_factor.json
    }
    requests = {
      name        = "Requests by route and status"
      description = "API calls other than the health check, grouped by route and HTTP status code."
      query_json  = data.honeycombio_query_specification.whisper_requests.json
    }
    errors = {
      name        = "Errors"
      description = "Spans with error status, and notes that ended up failed (whisper.note_status = failed)."
      query_json  = data.honeycombio_query_specification.whisper_errors.json
    }
    counters = {
      name        = "Counters since start"
      description = "Running totals since the service last started: transcriptions, errors, uploads and acknowledged notes. They reset on restart."
      query_json  = data.honeycombio_query_specification.whisper_counters.json
    }
    healthz_latency = {
      name        = "Health check latency"
      description = "P95 latency of GET /healthz, which Docker's health check calls every 30 seconds."
      query_json  = data.honeycombio_query_specification.whisper_healthz_latency.json
    }
    uptime = {
      name        = "Uptime (restarts)"
      description = "Seconds since the service started, by deployed version. Drops to 0 on each restart."
      query_json  = data.honeycombio_query_specification.whisper_uptime.json
    }
  }

  # Board order, read left to right, two panels per row. A map like
  # whisper_panels above has no order of its own, so this list sets it.
  whisper_panel_order = [
    "queue_depth", "oldest_pending",
    "transcription_latency", "real_time_factor",
    "requests", "errors",
    "inbox_files", "inbox_bytes",
    "disk_free", "counters",
    "healthz_latency", "uptime",
  ]

  # Panel size in board grid units. The board is 12 units wide.
  panel_width  = 6
  panel_height = 6
  intro_height = 2
}

# Create a saved query and its title for every entry in local.whisper_panels.
# for_each runs the module once per entry: each.key is the entry's key and
# each.value its contents. The result is addressed as
# module.whisper_panel["queue_depth"], module.whisper_panel["errors"], and so on.
module "whisper_panel" {
  source   = "./modules/query-panel"
  for_each = local.whisper_panels

  dataset     = var.whisper_dataset
  name        = each.value.name
  description = each.value.description
  query_json  = each.value.query_json

  # Columns some queries name before data has created them (columns.tf).
  depends_on = [honeycombio_column.expected]
}

# --- 3. The board -------------------------------------------------------------
#
# This is the only thing you see directly in Honeycomb (Boards > Whisper). It
# holds no queries itself: each panel just points at a saved query and its
# title, created by the module above.
resource "honeycombio_flexible_board" "whisper" {
  name        = "Whisper"
  description = "Speech-to-text service for voice notes (stacks/whisper). Managed by OpenTofu in opentofu/honeycomb: edits made in the UI are overwritten on the next apply."

  # Labels for finding boards in the UI. Keys must be lowercase letters only.
  tags = {
    service   = "whisper"
    managedby = "opentofu"
  }

  # A filter box at the top of the board that applies to every panel, here
  # to narrow all panels to one span name.
  preset_filter {
    column = "name"
    alias  = "Span name"
  }

  # A text panel across the top, explaining the board. Position is in grid
  # units: x across (0-11), y down, starting at the top-left corner.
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
        **Whisper** transcribes voice notes from the phone. Most panels read the
        `GET /healthz` span the service emits every 30 seconds. A stuck queue shows up
        as a climbing *Oldest pending note*; failures show up under *Errors*.
      EOT
    }
  }

  # One query panel per key in whisper_panel_order, in that order. Inside the
  # block, panel.key is the position in the list (0, 1, 2, ...) and
  # panel.value is the panel's key ("queue_depth", ...).
  dynamic "panel" {
    for_each = local.whisper_panel_order
    content {
      type = "query"
      # Two per row: even positions go on the left (x = 0), odd ones on the
      # right (x = 6). Each pair of panels starts a new row below the last,
      # under the text panel.
      position {
        x_coordinate = (panel.key % 2) * local.panel_width
        y_coordinate = local.intro_height + floor(panel.key / 2) * local.panel_height
        width        = local.panel_width
        height       = local.panel_height
      }
      query_panel {
        query_id            = module.whisper_panel[panel.value].query_id
        query_annotation_id = module.whisper_panel[panel.value].annotation_id
        # "graph" shows only the chart; "combo" adds the results table under
        # it, useful where the panel breaks results down by group.
        query_style = panel.value == "transcription_latency" || panel.value == "requests" || panel.value == "errors" ? "combo" : "graph"
      }
    }
  }
}
