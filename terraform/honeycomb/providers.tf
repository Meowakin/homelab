# Credentials come from the environment only, never from these files:
#   HONEYCOMB_API_KEY       configuration key for the target environment
#   HONEYCOMB_API_ENDPOINT  US or EU API host (optional, defaults to US)
# ansible/honeycomb.yml sets both from the vault and the inventory.
provider "honeycombio" {}
