# variables.tf: the inputs this stack accepts.
#
# A variable is a value the caller can pass in instead of it being written
# into the code. ansible/honeycomb.yml passes these from the inventory, so the
# same code could point at another environment's datasets. Inside the code a
# variable is read as var.<name>, for example var.whisper_dataset.

variable "whisper_dataset" {
  description = "Slug of the Whisper service's dataset in the target Honeycomb environment."
  type        = string
  # Used if nothing is passed in, for example when running tofu by hand.
  default = "whisper"
}

variable "metrics_dataset" {
  description = "Slug of the dataset OTLP metrics land in (Honeycomb puts all of an environment's metrics in one)."
  type        = string
  default     = "metrics"
}

variable "ansible_dataset" {
  description = "Slug of the dataset holding the Ansible run traces (service.name ansible)."
  type        = string
  default     = "ansible"
}

variable "environment" {
  description = "Slug of the Honeycomb environment this stack manages. The plan fails if the configuration key belongs to any other environment (environment.tf)."
  type        = string
  default     = "homelab"
}

variable "alert_email" {
  description = "Email address the triggers notify. Comes from 1Password (honeycomb_alert_email) through ansible/honeycomb.yml; never written in the repo."
  type        = string
  # Keeps the address out of plan output and logs. It is still stored in the
  # local state file, which is gitignored.
  sensitive = true

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.alert_email))
    error_message = "alert_email must be an email address (1Password item honeycomb_alert_email)."
  }
}
