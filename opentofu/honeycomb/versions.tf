# versions.tf: which versions of OpenTofu and of the provider this stack needs.
#
# OpenTofu (the `tofu` command) runs this stack. It reads the same language as
# Terraform, which is why the files still end in .tf and the block below is
# still called "terraform". OpenTofu itself knows nothing about Honeycomb. A
# "provider" is a plugin that teaches it how to talk to one service's API.
# `tofu init` downloads the providers listed here from the OpenTofu registry,
# then records the exact version it picked, plus that release's checksums, in
# .terraform.lock.hcl, so later runs refuse any other build.

terraform {
  # The OpenTofu version this code is written for. "~> 1.13.0" means
  # "1.13.anything", but not 1.14. The Dockerfile installs a matching version
  # (TOFU_VERSION); bump both together.
  required_version = "~> 1.13.0"

  required_providers {
    # "honeycombio" is the local name the rest of the code uses for this
    # provider; every resource type it offers starts with "honeycombio_".
    honeycombio = {
      # Where to download it from: registry.opentofu.org/honeycombio/honeycombio
      # (the same releases Honeycomb publishes for Terraform)
      source = "honeycombio/honeycombio"
      # Accept bug-fix releases (0.58.x) automatically; anything bigger is a
      # deliberate change made here (or in a Dependabot PR, #36).
      version = "~> 0.58.0"
    }
  }

  # No "backend" block, so OpenTofu keeps its state in a local file,
  # terraform.tfstate, in this folder. State is OpenTofu's memory of what it
  # has created (here, the IDs of the boards, queries and triggers); it
  # compares that with the code to work out what to change. The file is
  # gitignored and never holds the API key (it does hold the alert email
  # address, which is why it must never be committed). See README.md.
}
