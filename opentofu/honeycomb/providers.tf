# providers.tf: settings for the Honeycomb provider.
#
# The block is empty on purpose. With no settings here, the provider reads
# everything it needs from environment variables, which keeps the API key out
# of every file OpenTofu reads or writes:
#
#   HONEYCOMB_API_KEY       the configuration key for the target Honeycomb
#                           environment (the key decides which environment;
#                           environment.tf refuses any but var.environment)
#   HONEYCOMB_API_ENDPOINT  the API host: US (default) or EU
#
# ansible/honeycomb.yml sets both: the key from 1Password, the endpoint
# from vars.yml.
provider "honeycombio" {}
