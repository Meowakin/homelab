# columns.tf: columns the boards need before any data has filled them.
#
# Honeycomb refuses to save a query that names a column its dataset has never
# seen. Most columns appear within minutes of data arriving, but some only
# arrive with a rare event: a transcribed voice note, or a failed export. In a
# fresh environment (like the move to "homelab") the board queries using them
# would fail until that event happens. So this declares them up front; data
# that arrives later simply fills them.
#
# import_on_conflict (providers.tf) adopts a column that already exists
# instead of failing, so it is safe to list one that data has created.
#
# prevent_destroy: deleting a Honeycomb column also deletes its data. Taking
# an entry out of this list therefore fails the plan on purpose. To stop
# managing a column without deleting it, run
#   tofu state rm 'honeycombio_column.expected["<dataset key>/<column>"]'
# (see README.md, "Running OpenTofu by hand") and then remove the entry.

locals {
  expected_columns = {
    # Written on transcribe_note spans, so only after a voice note is
    # transcribed.
    "whisper/whisper.note_status" = {
      dataset     = var.whisper_dataset
      name        = "whisper.note_status"
      type        = "string"
      description = "Outcome of a queued voice note: ready or failed."
    }
    "whisper/whisper.seconds" = {
      dataset     = var.whisper_dataset
      name        = "whisper.seconds"
      type        = "float"
      description = "Seconds spent transcribing."
    }
    # Replaces whisper.seconds once the Whisper telemetry change (PR 52) is
    # deployed; the real-time-factor panel reads it.
    "whisper/whisper.transcribe_seconds" = {
      dataset     = var.whisper_dataset
      name        = "whisper.transcribe_seconds"
      type        = "float"
      description = "Seconds spent transcribing."
    }
    # The collector only reports these once an export has failed.
    "metrics/otelcol_exporter_send_failed_spans" = {
      dataset     = var.metrics_dataset
      name        = "otelcol_exporter_send_failed_spans"
      type        = "float"
      description = "Spans the collector failed to export."
    }
    "metrics/otelcol_exporter_send_failed_metric_points" = {
      dataset     = var.metrics_dataset
      name        = "otelcol_exporter_send_failed_metric_points"
      type        = "float"
      description = "Metric points the collector failed to export."
    }
  }
}

resource "honeycombio_column" "expected" {
  for_each = local.expected_columns

  dataset     = each.value.dataset
  name        = each.value.name
  type        = each.value.type
  description = each.value.description

  lifecycle {
    prevent_destroy = true
  }
}
