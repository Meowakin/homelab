# modules/query-panel: one board panel's worth of Honeycomb objects.
#
# A module is a reusable bundle of Terraform code, a bit like a function: it
# takes inputs (variables), creates some resources, and returns outputs. The
# Whisper board calls this module once per panel (see `module "whisper_panel"`
# in whisper-board.tf), so the two resources below exist once per panel.
#
# Why two resources? On a Honeycomb board, a query panel points at:
#   1. a saved query: what to calculate (the numbers), and
#   2. a query annotation: the panel's title and description (the words).

# A module declares the providers it uses, just like the root stack does in
# versions.tf. The version pin lives there, so it isn't repeated here.
terraform {
  required_providers {
    honeycombio = {
      source = "honeycombio/honeycombio"
    }
  }
}

# --- Inputs ------------------------------------------------------------------

variable "dataset" {
  description = "Dataset slug the query runs against."
  type        = string
}

variable "name" {
  description = "Panel title."
  type        = string
}

variable "description" {
  description = "Panel description: what to look for in it."
  type        = string
  default     = ""
}

variable "query_json" {
  description = "Query specification JSON, usually from a honeycombio_query_specification data source."
  type        = string
}

# --- Resources ---------------------------------------------------------------
# A resource is one object Terraform creates and then keeps in line with the
# code. The two labels are the resource type ("honeycombio_query") and a local
# name ("this"); together they make the address, honeycombio_query.this.

# The saved query. Honeycomb queries can't be edited, so when query_json
# changes Terraform creates a new query, and the board is updated to use it.
resource "honeycombio_query" "this" {
  dataset    = var.dataset
  query_json = var.query_json
}

# The panel's title and description, attached to the query above. Referring to
# honeycombio_query.this.id also tells Terraform to create the query first.
resource "honeycombio_query_annotation" "this" {
  dataset     = var.dataset
  query_id    = honeycombio_query.this.id
  name        = var.name
  description = var.description
}

# --- Outputs -----------------------------------------------------------------
# The two IDs the board needs, read by the caller as
# module.whisper_panel["<key>"].query_id and .annotation_id.

output "query_id" {
  value = honeycombio_query.this.id
}

output "annotation_id" {
  value = honeycombio_query_annotation.this.id
}
