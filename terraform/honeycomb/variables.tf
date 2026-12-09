# variables.tf: the inputs this stack accepts.
#
# A variable is a value the caller can pass in instead of it being written
# into the code. ansible/honeycomb.yml passes these from the inventory, so the
# same code could point at another environment's datasets. Inside the code a
# variable is read as var.<name>, for example var.whisper_dataset.

variable "whisper_dataset" {
  description = "Slug of the Whisper service's dataset in the target Honeycomb environment."
  type        = string
  # Used if nothing is passed in, for example when running terraform by hand.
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
