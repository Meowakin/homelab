terraform {
  # Pinned here and in the Dockerfile (TERRAFORM_VERSION). Bump both together.
  required_version = "~> 1.17.0"

  required_providers {
    honeycombio = {
      source = "honeycombio/honeycombio"
      # Patch updates only; minor bumps come through Dependabot (#36) as PRs.
      version = "~> 0.58.0"
    }
  }

  # State stays local, next to this file, and is gitignored (see README).
  # It holds board and query IDs only, never the API key.
}
