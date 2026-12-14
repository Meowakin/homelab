# 0021. Open proposals: code scanning, approval-gated deploys, backups, telemetry pipeline

- **Status:** Proposed (none of these is decided or built yet)
- **Date:** 2026-12-14 (collected from open issues)
- **Sources:** #9, #29, #35, #36, #40, #43

These have been written up in issues but not decided. Each will get its own
record once it is. Listed so nobody mistakes them for current behaviour.

## Code scanning and Dependabot (#36)

Proposal: grouped weekly Dependabot updates for pip, Docker, Compose images
and GitHub Actions; security alerts and updates; CodeQL for Python and
workflows; secret scanning with push protection. Pairs with CI checks on PRs
(#9: ansible-lint and syntax check) so update PRs can be judged safely.

## Approval-gated deploys from GitHub Actions (#40)

Proposal, mainly to learn CI/CD: a `workflow_dispatch` workflow that runs
plan (`--check --diff`), waits on a GitHub environment with a required
reviewer, applies, then verifies that a second `--check` shows no changes.
Start with `honeycomb.yml`. Open points: where it runs (this repo is public,
so a self-hosted runner here needs strict limits; see 0015), how it gets the
1Password token and a CI-only SSH key, and shared Terraform state with
locking. (#40 predates 0007 and still mentions the Vault password.)

## Backups (#35)

Scope, per the owner: mainly Whisper's audio archive, which has no second
copy (transcripts already end up in the notes repo), plus future service
data and the Terraform state. Open: destination, tool (rsync vs.
restic/borg), encryption before anything leaves the house, retention, and a
restore test.

## Telemetry pipeline (#29)

Whether to put a gateway collector, Refinery or nothing between the
collector and Honeycomb. Today: nothing (0009). Probably more than this
environment needs; the point is learning what each adds.

## Sandboxing AI agents (#43)

Low priority: assess Docker Sandboxes if agents on the homelab get more
autonomy.
