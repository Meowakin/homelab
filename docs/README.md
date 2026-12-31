# docs

**[architecture.md](architecture.md)** shows which service calls which, drawn
from telemetry.

Two more kinds of documentation live here, next to the [README](../README.md)
(the how-to reference), [AGENTS.md](../AGENTS.md) (rules for AI agents)
and [contributing.md](contributing.md) (what a finished change includes):

- **[decisions/](decisions/)**: one record per decision about this
  environment: what was chosen, why, and what was ruled out. Records are
  append-only history: when a decision changes, a new record supersedes the
  old one instead of rewriting it.
- **[services/](services/)**: one page per service or host: what it does,
  where it runs, how it is configured and what it depends on. These describe
  the environment **as it is now**, so they are edited in place.

Both are kept current with every infrastructure change (see
[contributing.md](contributing.md#keep-the-docs-current)).
