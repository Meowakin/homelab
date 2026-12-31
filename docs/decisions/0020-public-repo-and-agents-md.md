# 0020. The repo is public; AI agents follow AGENTS.md

- **Status:** Accepted; what AGENTS.md restates is superseded by
  [0039](0039-agents-md-holds-only-agent-rules.md)
- **Date:** 2026-12-11 (PR #47); docs/ rule added 2026-12-14
- **Sources:** PR #44, PR #47, `AGENTS.md`, `CLAUDE.md`

## Context

`Meowakin/homelab` is a public repository, and much of the work is done by AI
coding agents. Anything committed stays in the history and can be indexed.

## Decision

- `AGENTS.md` holds all instructions for AI agents; `CLAUDE.md` only points
  to it. The README is the full reference and wins if they differ.
- It opens with what must never be committed: secrets, secret files even when
  encrypted, personal data, and network details beyond what is already
  public.
- It restates the secrets model, the principles and the observability
  conventions.
- Since 2026-12-14 it also requires `docs/decisions/` and `docs/services/` to
  be updated with every infrastructure change.

## Consequences

- These docs follow the same rule: no secrets, no personal data, and no new
  hostnames or IPs beyond those already in the repo.
