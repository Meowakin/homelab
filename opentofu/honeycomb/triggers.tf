# triggers.tf: the alerts. Honeycomb runs a trigger's query on a schedule and
# emails when the result crosses a threshold, and again when it recovers.
#
# Policy (docs/decisions/0026): a trigger is only for something meant to stay
# out of sight, never for what is looked at every day (the desktop's disk, for
# example). Honeycomb's free plan allows 2 triggers across all environments,
# so these two have to cover as much as they can:
#
#   1. unhealthy_containers: any container whose Docker health check fails.
#      Every stack has one, so this covers every service at once. Whisper's
#      /healthz answers 503 when its backlog is stuck or a note failed, so
#      it covers the transcription backlog too.
#   2. whisper_silence: no Whisper health checks arrived in the window.
#      Docker calls /healthz on every health check, so silence means Whisper,
#      Docker, trixie, the collector or the export to Honeycomb is down. This
#      is the only alert that fires when no data arrives at all, because
#      trigger 1 only looks for bad values.
#
# Both run every trigger_frequency over the last trigger_window, and email once when they fire
# and once when they recover (alert_type on_change).

locals {
  trigger_window    = 600 # seconds of data each run looks at
  trigger_frequency = 300 # seconds between runs; at least window / 4

  trigger_tags = {
    service   = "homelab"
    managedby = "opentofu"
  }
}

# Where the alerts go. The address lives only in 1Password
# (honeycomb_alert_email) and the local state, never in the repo.
resource "honeycombio_email_recipient" "alerts" {
  address = var.alert_email
}

# --- 1. Unhealthy containers --------------------------------------------------

# The same query as the "Unhealthy containers" panel on the Homelab health
# board: 1 for each container whose health state is unhealthy, else nothing.
data "honeycombio_query_specification" "trigger_unhealthy" {
  time_range = local.trigger_window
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

resource "honeycombio_trigger" "unhealthy_containers" {
  name        = "Homelab: a container is unhealthy"
  description = "A container's Docker health check failed in the last ${local.trigger_window / 60} minutes. The email names the container. On trixie: docker ps, then docker logs <container>. For Whisper this also means its backlog is stuck or a note failed (curl its /healthz to see which). Managed by OpenTofu in opentofu/honeycomb."

  dataset    = var.metrics_dataset
  query_json = data.honeycombio_query_specification.trigger_unhealthy.json
  frequency  = local.trigger_frequency
  alert_type = "on_change"

  threshold {
    op    = ">"
    value = 0
  }

  recipient {
    id = honeycombio_email_recipient.alerts.id
  }

  tags = local.trigger_tags
}

# --- 2. Silence ----------------------------------------------------------------

# Health-check requests to Whisper. "GET /healthz" is FastAPI's request span,
# one per check. Whisper's own health numbers are moving onto it, so it
# outlives the older child span named "healthz". Honeycomb counts "no data" as
# 0, so this fires when nothing arrives at all.
data "honeycombio_query_specification" "trigger_silence" {
  time_range = local.trigger_window

  calculation {
    op = "COUNT"
  }

  filter {
    column = "name"
    op     = "="
    value  = "GET /healthz"
  }
}

resource "honeycombio_trigger" "whisper_silence" {
  name        = "Homelab: no data from Whisper"
  description = "No Whisper health checks reached Honeycomb in ${local.trigger_window / 60} minutes. Something on the path is down: Whisper, Docker, trixie, the OTel collector, or its export to Honeycomb. Check that trixie is up, then docker ps and docker logs otel-collector. Managed by OpenTofu in opentofu/honeycomb."

  dataset    = var.whisper_dataset
  query_json = data.honeycombio_query_specification.trigger_silence.json
  frequency  = local.trigger_frequency
  alert_type = "on_change"

  threshold {
    op    = "<"
    value = 1
  }

  recipient {
    id = honeycombio_email_recipient.alerts.id
  }

  tags = local.trigger_tags
}
