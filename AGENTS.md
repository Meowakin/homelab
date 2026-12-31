# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, Copilot and others)
working in this repo. This file holds only rules for how agents work, and
points to where everything else is documented. Don't add documentation here:
put it in the file that owns the subject (see [Where things are
documented](#where-things-are-documented)).

## This repo is public

**Meowakin/homelab is a public GitHub repository.** Anything committed here can
be read, copied and indexed by anyone, and stays in the git history even after
it is deleted. Treat every commit, PR description, issue and comment as
published to the internet.

Never commit, paste or print into a tracked file, a commit message, a PR or an
issue:

- **Secrets of any kind**: API keys, tokens, passwords, private keys,
  certificates, session cookies, `.env` contents, runner registration tokens.
- **Secret files, even encrypted**: Ansible Vault files, vault passwords, the
  1Password service account token, SSH keys, OpenTofu state (`*.tfstate`) or
  `*.tfvars`. An encrypted file in a public repo can be attacked offline
  forever.
- **Personal data**: note or transcript content, email addresses, phone
  numbers, real names beyond the GitHub username, locations, account IDs.
- **Network details beyond what is already public**: no new internal
  hostnames, IPs, MAC addresses, Wi-Fi names, router details or port layouts.
  Reuse only what the repo already contains.

Before committing, check the diff (`git diff --staged`) for any of the above.
`.gitignore` blocks common secret files as a backstop, not a guarantee. If
something sensitive is committed, stop and tell the person: removing it from
history is not enough, the secret has to be rotated.

Never read, print or copy the 1Password service account token, and never add
another way of storing secrets to the repo. How secrets work:
[README, Secrets](README.md#secrets-1password).

## Check the issues first

Ideas, open questions and follow-up work are tracked as
[GitHub issues](https://github.com/Meowakin/homelab/issues), not in docs, code
comments or this file.

- **Before making any change**, search the open issues for related ones and
  read them, comments included. Tell the person what you found when it affects
  the work, and link the related issues in the PR (`Closes #N` when the PR
  finishes one).
- **When an idea or open question comes up** that the current change won't
  settle, open an issue for it, or comment on the one that already covers it.
- Issues are public, so the rules above apply to them.

## Draft larger documentation changes first

When a change adds or edits **more than 5 lines of documentation** in total
(any Markdown file in this repo, including this one), show the person a draft
they can comment on or edit directly, and get their approval **before**
opening the PR or pushing the text to an open one.

- Work that doesn't depend on the text can carry on while the draft is
  reviewed.
- Use whatever your tools offer for this, such as an artifact, a canvas or a
  shared document. If you have nothing like that, put the full draft in the
  conversation.
- `docs/architecture.md` is exempt: it is generated, and its PR is the review.

## Where things are documented

Read what applies before you start.

| Subject | Where |
| --- | --- |
| Principles every change follows | [README, Principles](README.md#principles) |
| Repo layout, setup and running Ansible | [README](README.md) |
| Secrets | [README, Secrets](README.md#secrets-1password) |
| Telemetry rules | [README, Observability](README.md#observability-honeycomb) |
| Making a change: definition of done, which docs to update and how to write them | [docs/contributing.md](docs/contributing.md) |
| What runs today | [docs/services/](docs/services/README.md) |
| Why it is that way | [docs/decisions/](docs/decisions/README.md) |

Every change must meet the
[definition of done](docs/contributing.md#definition-of-done).
