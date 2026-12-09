# Board for the Whisper speech-to-text service (stacks/whisper).
#
# Most panels read the `healthz` span: the service emits one every 30s with
# its queue, inbox, disk and since-start counters as whisper.* fields (see
# stacks/whisper/README.md). The rest read the request and work spans.
#
# To add a panel: write a honeycombio_query_specification below, add an entry
# to local.whisper_panels, and add its key to local.whisper_panel_order.

locals {
  # Time windows. healthz arrives every 30s, so a day is plenty of detail.
  # Notes are few (a handful a day), so their panels look back a week.
  day  = 86400
  week = 604800

  healthz = {
    column = "name"
    op     = "="
    value  = "healthz"
  }

  # Spans that do the transcribing: `transcribe` for the synchronous
  # /v1/audio/transcriptions API, `transcribe_note` for queued voice notes.
  transcribe_spans = "transcribe,transcribe_note"
}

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

  calculated_field {
    name       = "whisper_disk_free_pct"
    expression = "MUL(DIV($whisper.inbox.disk_free_bytes, $whisper.inbox.disk_total_bytes), 100)"
  }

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

  filter {
    column = "name"
    op     = "in"
    value  = local.transcribe_spans
  }
}

# Seconds of compute per second of audio. Below 1 means faster than real time.
data "honeycombio_query_specification" "whisper_real_time_factor" {
  time_range = local.week
  breakdowns = ["name"]

  calculated_field {
    name       = "whisper_real_time_factor"
    expression = "DIV($whisper.seconds, $whisper.audio_seconds)"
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

  filter {
    column = "trace.parent_id"
    op     = "does-not-exist"
  }
  filter {
    column = "name"
    op     = "!="
    value  = "GET /healthz"
  }
  filter {
    column = "name"
    op     = "!="
    value  = "transcribe_note"
  }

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

# Uptime drops back to 0 on every restart. Grouped by model so a model change
# shows up as a new line. Add service.version here once #37 lands.
data "honeycombio_query_specification" "whisper_uptime" {
  time_range = local.week
  breakdowns = ["whisper.model.model_name"]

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

# --- Panels and board --------------------------------------------------------

locals {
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
      description = "How long each transcription took, for the synchronous API (transcribe) and queued voice notes (transcribe_note)."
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
      description = "P95 latency of GET /healthz, which the collector calls every 30 seconds."
      query_json  = data.honeycombio_query_specification.whisper_healthz_latency.json
    }
    uptime = {
      name        = "Uptime (restarts)"
      description = "Seconds since the service started. Drops to 0 on each restart."
      query_json  = data.honeycombio_query_specification.whisper_uptime.json
    }
  }

  # Board order, two panels per row.
  whisper_panel_order = [
    "queue_depth", "oldest_pending",
    "transcription_latency", "real_time_factor",
    "requests", "errors",
    "inbox_files", "inbox_bytes",
    "disk_free", "counters",
    "healthz_latency", "uptime",
  ]

  panel_width  = 6 # the board is 12 units wide
  panel_height = 6
  intro_height = 2
}

module "whisper_panel" {
  source   = "./modules/query-panel"
  for_each = local.whisper_panels

  dataset     = var.whisper_dataset
  name        = each.value.name
  description = each.value.description
  query_json  = each.value.query_json
}

resource "honeycombio_flexible_board" "whisper" {
  name        = "Whisper"
  description = "Speech-to-text service for voice notes (stacks/whisper). Managed by Terraform in terraform/honeycomb: edits made in the UI are overwritten on the next apply."

  tags = {
    service   = "whisper"
    managedby = "terraform"
  }

  preset_filter {
    column = "name"
    alias  = "Span name"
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
        **Whisper** transcribes voice notes from the phone. Most panels read the
        `healthz` span the service emits every 30 seconds. A stuck queue shows up
        as a climbing *Oldest pending note*; failures show up under *Errors*.
      EOT
    }
  }

  dynamic "panel" {
    for_each = local.whisper_panel_order
    content {
      type = "query"
      position {
        x_coordinate = (panel.key % 2) * local.panel_width
        y_coordinate = local.intro_height + floor(panel.key / 2) * local.panel_height
        width        = local.panel_width
        height       = local.panel_height
      }
      query_panel {
        query_id            = module.whisper_panel[panel.value].query_id
        query_annotation_id = module.whisper_panel[panel.value].annotation_id
        query_style         = panel.value == "transcription_latency" || panel.value == "requests" || panel.value == "errors" ? "combo" : "graph"
      }
    }
  }
}
