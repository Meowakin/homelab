# providers.tf: settings for the Honeycomb provider.
#
# No credentials here. The provider reads them from environment variables,
# which keeps the API key out of every file OpenTofu reads or writes:
#
#   HONEYCOMB_API_KEY       the configuration key for the target Honeycomb
#                           environment (the key decides which environment;
#                           environment.tf refuses any but var.environment)
#   HONEYCOMB_API_ENDPOINT  the API host: US (default) or EU
#
# ansible/honeycomb.yml sets both: the key from 1Password, the endpoint
# from vars.yml.
provider "honeycombio" {
  features {
    # columns.tf declares columns that data may already have created; adopt
    # such a column instead of failing on the conflict.
    column {
      import_on_conflict = true
    }
  }
}
