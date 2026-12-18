# 0031. DuckDB on trixie, over a copy of the notes that each merge updates

- **Status:** Accepted
- **Date:** 2026-12-18
- **Sources:** [0022](0022-notes-stay-in-git-no-notes-database.md) and the
  notes plan's step 8 ("Where DuckDB runs: trixie, installed by Ansible");
  the owner's choice of a git clone on trixie brought up to date with
  `git pull` on every merge to main (2026-12-18); `ansible/duckdb.yml`

## Context

[0022](0022-notes-stay-in-git-no-notes-database.md) kept the notes in git as
JSON Lines instead of a database, with DuckDB as the way to ask questions
across them ("how often did a cat cough this month"). The plan settled that
DuckDB runs on trixie. That left two questions: how to install it the way
everything else is installed (pinned, checked, as code), and how trixie
gets the notes. The notes repo is private, and trixie has no credential
that can read its contents. It does have the self-hosted runner, which
already checks out the repo for the notes workflows.

## Decision

- **Install:** `ansible/duckdb.yml` installs the DuckDB CLI at a version
  pinned in the inventory (`duckdb.version`, 2.0.1 LTS today), downloaded
  from PyPI as the DuckDB Foundation's `duckdb-cli` wheel and checked
  against a SHA-256 pinned next to it. Only the program is unzipped out of
  the wheel; Python and pip are not involved. Each version goes in its own
  folder under `/usr/local/lib`, with `/usr/local/bin/duckdb` linked to it.
- **The copy:** `notes_copy_dir` (`/srv/notes`) is an ordinary git clone of
  the notes repo's `main`. The notes repo's "Update the trixie copy"
  workflow runs on trixie's runner on every push to `main` (each merge),
  checks out `main` as any job does, and runs
  `git pull --ff-only <its own checkout>` in the copy (a `git clone` the
  first time). The pull reads from the local checkout, not from GitHub, so
  no credential for it is stored on trixie.
- **Access:** the folder belongs to the runner's user and the group
  `notes_copy_group` (mode 2750, setgid); `notes_copy_readers` are in the
  group and can read the copy and run DuckDB over it, but not change it.
  `safe.directory` is set system-wide for that one folder so their `git`
  commands work in it.
- **The runner's sandbox:** the runner service (`ProtectSystem=strict`) may
  also write `notes_copy_dir`. systemd sets that up when the service starts
  and skips the path if it doesn't exist yet, so `duckdb.yml` restarts the
  runner when it first creates the folder (`site.yml` sets up the runner
  first). Found on the first deploy, 2026-12-18.

## Alternatives considered

- **A clone that pulls from GitHub itself** (a deploy key or a fine-grained
  token with Contents: read, and a timer to poll for changes). A new secret
  on trixie and in 1Password, and either polling or missed merges, for
  something the runner already does after each merge.
- **Reading the runner's own checkout.** No new parts, but its branch
  switches between `main` and `notes-review` while jobs run, so queries
  could see unreviewed notes, and it can change mid-query.
- **The GitHub release zip instead of the PyPI wheel.** The canonical
  download, but its SHA-256 couldn't be read from where this was written
  (GitHub's API for other repositories is blocked there), so it could only
  have been checked against GitHub's own digest at install time, not
  pinned in the repo. The wheel holds the same CLI from the same publisher,
  with a published hash to pin. **(inferred: same binary build)**
- **A DuckDB database file** loaded from the notes. A second copy of the
  data to keep in sync; DuckDB reads the JSON Lines files directly and fast
  enough at this size.

## Consequences

- One command answers a question over everything you've merged:
  `cd /srv/notes && duckdb -f queries/<query>.sql`. The saved queries live
  in the notes repo's `queries/` folder, so they arrive with the copy.
- The copy lags `main` by one short runner job after each merge, and only
  updates when the runner is up. If the runner is down, the next merge
  catches up.
- The notes now live in one more place on trixie (they were already in the
  runner's work folder). The folder is closed to everyone outside the group.
- Upgrading DuckDB is three inventory values changed together (version,
  URL, SHA-256) from the package's PyPI page.
