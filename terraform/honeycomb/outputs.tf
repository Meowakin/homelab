# outputs.tf: values Terraform reports back after an apply.
#
# Outputs are how a stack hands information to whoever ran it. The playbook
# reads this one to print a link to the board. To see it by hand, run
# `terraform output` in this folder.

output "whisper_board_url" {
  description = "Link to the Whisper board in the Honeycomb UI."
  # board_url is filled in by Honeycomb when the board is created; it isn't
  # something we set ourselves.
  value = honeycombio_flexible_board.whisper.board_url
}

output "health_board_url" {
  description = "Link to the Homelab health board in the Honeycomb UI."
  value       = honeycombio_flexible_board.health.board_url
}
