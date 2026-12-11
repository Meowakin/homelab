"""Label each Ansible trace with how the run was started (dry run or real).

The opentelemetry callback (ansible.cfg) builds its trace when the run ends,
and takes OpenTelemetry "resource attributes" from the OTEL_RESOURCE_ATTRIBUTES
environment variable at that moment. Resource attributes are copied onto
every span, so in Honeycomb any span of a run can be filtered on them.

This callback runs when the playbook starts and adds to that variable:

  ansible.check_mode  true for --check (a dry run: nothing should change,
                      and "changed" or a handler in the trace only means it
                      *would* have happened), false for a real run
  ansible.diff_mode   true for --diff

So in Honeycomb, filter ansible.check_mode = false to see only real changes.
It only changes this ansible-playbook process's environment, nothing else.
"""

import os

from ansible import context
from ansible.plugins.callback import CallbackBase

DOCUMENTATION = """
name: run_mode
type: aggregate
short_description: Adds ansible.check_mode and ansible.diff_mode to the OpenTelemetry trace
description:
  - Appends ansible.check_mode and ansible.diff_mode to OTEL_RESOURCE_ATTRIBUTES at playbook start.
"""


class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "aggregate"
    CALLBACK_NAME = "run_mode"
    # Turned on by name in ansible.cfg (callbacks_enabled).
    CALLBACK_NEEDS_ENABLED = True

    def v2_playbook_on_start(self, playbook):
        check = bool(context.CLIARGS.get("check", False))
        diff = bool(context.CLIARGS.get("diff", False))
        ours = f"ansible.check_mode={str(check).lower()},ansible.diff_mode={str(diff).lower()}"
        # Keep what's already there (the dev container sets service.version).
        existing = os.environ.get("OTEL_RESOURCE_ATTRIBUTES", "")
        os.environ["OTEL_RESOURCE_ATTRIBUTES"] = f"{existing},{ours}" if existing else ours
