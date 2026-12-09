# versions.tf: which versions of Terraform and of the provider this stack needs.
#
# Terraform itself knows nothing about Honeycomb. A "provider" is a plugin that
# teaches it how to talk to one service's API. `terraform init` downloads the
# providers listed here from the Terraform registry, then records the exact
# version it picked, plus that release's checksums, in .terraform.lock.hcl, so
# later runs refuse any other build.

terraform {
  # The Terraform CLI version this code is written for. "~> 1.17.0" means
  # "1.17.anything", but not 1.18. The Dockerfile installs a matching version
  # (TERRAFORM_VERSION); bump both together.
  required_version = "~> 1.17.0"

  required_providers {
    # "honeycombio" is the local name the rest of the code uses for this
    # provider; every resource type it offers starts with "honeycombio_".
    honeycombio = {
      # Where to download it from: registry.terraform.io/honeycombio/honeycombio
      source = "honeycombio/honeycombio"
      # Accept bug-fix releases (0.58.x) automatically; anything bigger is a
      # deliberate change made here (or in a Dependabot PR, #36).
      version = "~> 0.58.0"
    }
  }

  # No "backend" block, so Terraform keeps its state in a local file,
  # terraform.tfstate, in this folder. State is Terraform's memory of what it
  # has created (here, the IDs of the board and queries in Honeycomb); it
  # compares that with the code to work out what to change. The file is
  # gitignored and never holds the API key. See README.md.
}
