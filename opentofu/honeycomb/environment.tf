# environment.tf: a guard that this stack is pointed at the right place.
#
# A Honeycomb configuration key belongs to exactly one environment, and the
# provider simply works in whichever one that is. Before this stack moved to
# the dedicated "homelab" environment, its key was for "test", which also holds
# unrelated experiments. So the plan stops, before anything is created or
# changed, unless the key in 1Password belongs to var.environment and can do
# everything this stack needs.
#
# honeycombio_auth_metadata asks Honeycomb about the key itself; it changes
# nothing. A postcondition is checked as soon as the data is read, during the
# plan, and a false one fails the run with the message below.

data "honeycombio_auth_metadata" "current" {
  lifecycle {
    postcondition {
      condition     = self.environment.slug == var.environment
      error_message = "The configuration key in 1Password (honeycomb_config_key) is for the Honeycomb environment \"${coalesce(self.environment.slug, "classic")}\", not \"${var.environment}\". Create a configuration key in the ${var.environment} environment (see opentofu/honeycomb/README.md)."
    }
    postcondition {
      condition = alltrue([
        self.api_key_access.boards,
        self.api_key_access.columns,
        self.api_key_access.triggers,
        self.api_key_access.recipients,
      ])
      error_message = "The configuration key needs these permissions: Manage Boards, Manage Queries and Columns, Manage Triggers, Manage Recipients (see opentofu/honeycomb/README.md)."
    }
  }
}
