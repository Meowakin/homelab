"""Fix a bug in community.general's opentelemetry callback (14.1.0).

Any task with a literal URL argument (e.g. get_url in docker.yml) makes the
callback fail when the run ends:

  Callback dispatch 'v2_playbook_on_stats' failed ...: 'list' object has no
  attribute 'geturl'

and the whole trace is lost. The callback passes a parsed URL (a namedtuple)
through mask_secret_values(), which turns tuples into lists. The fix masks the
URL string instead. Run by the Dockerfile after the collections are installed.

Reported upstream: https://github.com/ansible-collections/community.general/issues/13540

When a release fixes it, this script fails the build ("not found"): delete it
and its line in the Dockerfile.
"""

import importlib.util
import sys
from pathlib import Path

import ansible_collections.community.general.plugins.callback.opentelemetry as plugin

BUGGY = """\
        redacted_url = mask_secret_values(self.parse_and_redact_url_if_possible(task_data.args))
        if redacted_url:
            span.set_attribute("http.url", redacted_url.geturl())
"""
FIXED = """\
        redacted_url = self.parse_and_redact_url_if_possible(task_data.args)
        if redacted_url:
            span.set_attribute("http.url", mask_secret_values(redacted_url.geturl()))
"""

path = Path(plugin.__file__)
source = path.read_text()
if BUGGY not in source:
    sys.exit(f"{path}: the code this patch fixes was not found; the collection "
             "probably fixed it. Remove .devcontainer/patch-otel-callback.py and its "
             "line in the Dockerfile.")
path.write_text(source.replace(BUGGY, FIXED, 1))
# Drop the bytecode compiled from the old source, so it can't be used instead.
Path(importlib.util.cache_from_source(str(path))).unlink(missing_ok=True)
print(f"Patched {path}")
