# duckdb

## What it does

DuckDB, a database that runs as a single program with no server, to ask
questions across the notes in SQL (notes plan step 8). It reads the notes
repo's JSON Lines files (`notes/yyyy-mm.jsonl`) directly, from a copy of the
repo on trixie that every merge to `main` updates.
Decision: [0031](../decisions/0031-duckdb-on-trixie-over-a-notes-copy-updated-on-merge.md).

## Where it runs

trixie, deployed by `ansible/duckdb.yml`.

| Path on trixie | What |
| --- | --- |
| `/usr/local/lib/duckdb-<version>/duckdb_cli/duckdb` | The program, one folder per version |
| `/usr/local/bin/duckdb` | Link to the installed version, on everyone's PATH |
| `notes_copy_dir` | A git clone of the notes repo's `main`, owned by the runner's user, group `notes_copy_group`, mode 2750 |

## Configuration

- `vars.yml`: `duckdb.version`, `duckdb.wheel_url` (the `duckdb-cli`
  manylinux x86_64 wheel on PyPI) and `duckdb.sha256`, changed together to
  upgrade; `notes_copy_dir`, `notes_copy_group`, `notes_copy_readers`.
- The copy is updated by the notes repo's "Update the trixie copy" workflow
  on this host's runner, after every push to `main`: a fast-forward
  `git pull` from the job's own checkout (a `git clone` the first time).
- `safe.directory` is set in `/etc/gitconfig` for `notes_copy_dir`, so
  readers can run `git` in a folder another user owns.
- The saved queries live in the notes repo's `queries/` folder.

## Secrets

None. The copy is pulled from the runner job's local checkout, not from
GitHub.

## Depends on

The [github-runner](github-runner.md) (its user owns the copy; its jobs
update it) and the notes repo's workflow. PyPI (`files.pythonhosted.org`)
for the download, only when the version changes.

## Telemetry and health

**In Honeycomb**

- Each update of the copy is a notes workflow run, so it is traced like
  every other run, in dataset `notes-workflows`
  ([workflow-timers](workflow-timers.md) sends the run outline).
- Ansible runs that change this playbook's tasks show up as described in
  [0029](../decisions/0029-telemetry-for-systemd-units-and-ansible-changes.md).
- DuckDB itself sends nothing: it is a program you run by hand.

**Only on trixie**

- `git -C <notes_copy_dir> log -1` shows which merge the copy is at.

## Operating it

- Ask a question: `cd /srv/notes && duckdb -f queries/cat-coughs-this-month.sql`.
  Interactive: `cd /srv/notes && duckdb`, then `.read queries/notes.sql` and
  plain SQL against the `notes` view.
- Copy out of date: check the notes repo's latest "Update the trixie copy"
  run. Run it by hand (Actions › Update the trixie copy) to catch up.
- Copy broken (a pull that can't fast-forward): delete the folder's
  contents as the runner's user and run the workflow; it clones again.
- Don't edit files in the copy: it is read-only for readers, and the next
  pull would refuse to overwrite local changes.

## Decisions

- [0031](../decisions/0031-duckdb-on-trixie-over-a-notes-copy-updated-on-merge.md)
  DuckDB on trixie, over a copy of the notes updated on each merge.
- [0022](../decisions/0022-notes-stay-in-git-no-notes-database.md) Notes stay
  in git, no notes database.
