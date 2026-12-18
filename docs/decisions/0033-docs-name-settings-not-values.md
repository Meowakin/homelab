# 0033. Docs name the setting, not its current value

- **Status:** Accepted
- **Date:** 2026-12-18
- **Sources:** the owner's request in a Claude Code project thread
  (2026-12-18), [0032](0032-docker-health-checks-every-60-seconds.md)

## Context

Changing the health-check interval (0032) meant editing "every 30 s" in a
dozen places: the README, three service pages, the Whisper README, the app's
docstring, and the text of a Honeycomb board and trigger. Any place missed
would quietly describe an environment that no longer exists. The owner
asked that docs stop stating intervals and current variable values, so that
they can be tuned without the docs falling out of sync.

## Decision

Docs (the README, `docs/services/`, stack and host READMEs, AGENTS.md, and
text that OpenTofu sends to Honeycomb) name the setting that controls a
behaviour instead of copying its value: the inventory variable, the compose
key (`interval:`, `mem_limit`), the script constant (`TRIES`), or the
OpenTofu local. No intervals, schedules, timeouts, sizes, retry counts or
current variable values. Honeycomb text may interpolate an OpenTofu local
(`${local.trigger_window / 60}`), since that stays correct by construction.

Decision records are the exception: they record what was chosen at the
time, values included, as history.

## Alternatives considered

- **Keep values and update them with every change.** The status quo. It
  depends on finding every copy each time, and the 30 s change showed how
  many there are.
- **Generate docs from the config.** Always current, but a new tool and
  build step for a small repo (principle 3, as few tools as possible)
  **(inferred)**.

## Consequences

- Tuning a setting touches only the setting (and a decision record when it
  is a real choice).
- To know a current value, read the named file. Docs say where to look, not
  what it says today.
- AGENTS.md ("Keep docs/ current") and `docs/services/README.md` carry the
  rule, so agents follow it in later changes.
- Facts that are not settings stay: hardware, HTTP status codes, file
  layouts, and the model a service is built around.
