# One board panel: a saved query plus the annotation that gives it a name and
# description. Boards only reference the two IDs this module outputs.

terraform {
  required_providers {
    honeycombio = {
      source = "honeycombio/honeycombio"
    }
  }
}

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

resource "honeycombio_query" "this" {
  dataset    = var.dataset
  query_json = var.query_json
}

resource "honeycombio_query_annotation" "this" {
  dataset     = var.dataset
  query_id    = honeycombio_query.this.id
  name        = var.name
  description = var.description
}

output "query_id" {
  value = honeycombio_query.this.id
}

output "annotation_id" {
  value = honeycombio_query_annotation.this.id
}
