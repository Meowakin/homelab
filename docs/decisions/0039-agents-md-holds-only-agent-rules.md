# 0039. AGENTS.md holds only agent rules and points to the docs

- **Status:** Accepted
- **Date:** 2026-12-31
- **Sources:** the owner's request in a Claude Code project thread
  (2026-12-31), [0020](0020-public-repo-and-agents-md.md)

## Context

[0020](0020-public-repo-and-agents-md.md) had AGENTS.md restate the secrets
model, principles and observability conventions from the README. It later
gained the definition of done and the documentation rules. The owner kept
seeing it change in pull requests about other things.

## Decision

- AGENTS.md keeps only rules for how agents work, and links to the file that
  owns each subject. The public-repo rules stay in it in full, because an
  agent must see them without following a link **(inferred)**.
- The definition of done and the documentation rules move to
  `docs/contributing.md`. Copies of README content are removed.
- Ideas and open questions are tracked as issues, and agents check the issues
  before making any change.
- Documentation changes of more than 5 lines are reviewed before the
  pull request, as a draft the owner can comment on or edit directly, because
  that makes corrections easier to give. The rule names no product, so it
  applies to any agent.

This replaces the parts of 0020 about restating the README. The rest of 0020
still holds.

## Consequences

- AGENTS.md should change only when a rule for agents changes.
- Agents have to follow links to see the principles and conventions
  **(inferred)**.
- A pull request with larger documentation changes waits for a draft review.
