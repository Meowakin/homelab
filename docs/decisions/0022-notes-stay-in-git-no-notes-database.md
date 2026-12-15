# 0022. Notes stay in git as structured records; no notes database for now

- **Status:** Accepted
- **Date:** 2026-12-15 (planned 2026-12-14 and 2026-12-15)
- **Sources:** #22, Meowakin/notes#17 and #19 (private), the plan saved in the
  private notes repo as `docs/plans/notes-as-wide-events.md`

## Context

#22 proposed a self-hosted wide-event database for the notes, so they could be
explored like telemetry in Honeycomb: any number of fields per note, filter,
group by, counts over time. The notes today live in the private notes repo as
Markdown, with a source prefix and at most three hashtags per note, and every
change reaches `main` only through a nightly review pull request.

A database would have meant giving up things git already provides:

- **Review as the guardrail.** No agent or workflow changes the notes until the
  owner merges the review PR. Database permissions would need roles, an API
  layer and an audit log to come close.
- **Offsite backup.** GitHub is the only copy outside the house. A database on
  trixie would be the only copy until backups (#35) exist.
- **History of edits.** Notes are corrected and retagged often, which suits
  git and suits append-only columnar stores poorly.

The data is small (a few hundred notes so far, a few thousand a year), so
query speed doesn't matter.

## Decision

- **No database for notes for now.** Git stays the source of truth, and the
  nightly review PR stays the gate.
- **Each note becomes one structured record** in monthly JSON Lines files in
  the notes repo: fixed core fields, fields the pipeline fills in
  automatically, and open attributes from a registry that grows through
  suggestions approved in the review PR.
- **DuckDB will be the query tool**, installed on trixie by Ansible when that
  step is built. It reads the JSON files directly, so it has no data of its
  own to back up.
- **Notes never pass through the OTel collector.** It forwards to Honeycomb,
  can't call the local model and has no review step. The notes workflow is
  still described in pipeline terms (receive, process, enrich, gate, export).
- **A local database is still welcome for other needs.** The owner wants to
  learn to run one, and will start in a lower-stakes project.

## Alternatives considered

- **ClickHouse, OpenObserve, Quickwit or SigNoz on trixie** (#22): built for
  far more data, adds a service to run and back up, and handles edits badly.
- **YAML frontmatter on Markdown files:** the notes scripts may only use
  Python's standard library, which has no YAML parser.
- **SQLite:** built into Python and a fine choice for scripts, but clumsier for
  exploring fields that differ from note to note. It may still be used inside
  workflows.

## Consequences

- #22 is not pursued for notes. It stays relevant only if another need for a
  local database appears.
- Ollama (0014) gets more work: topics and attributes instead of tags alone,
  and token probabilities (`logprobs`) for a confidence value.
- Whisper (0016) will be asked to return its confidence per recording, a small
  change to the service.
- New homelab work later: a DuckDB install on trixie with its own service page
  and record.
- Everything that holds note content (the plan, the registry, the records)
  stays in the private notes repo. This record holds only the decision.
