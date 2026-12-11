"""Describe each Ansible run on every span of its OpenTelemetry trace.

The opentelemetry callback (ansible.cfg) builds its trace when the run ends,
and takes OpenTelemetry "resource attributes" from the OTEL_RESOURCE_ATTRIBUTES
environment variable at that moment. Resource attributes are copied onto every
span, so in Honeycomb any span of a run can be filtered or grouped by them.

This callback runs when the playbook starts and adds to that variable. It only
changes this ansible-playbook process's environment, nothing else. Values are
text. Anything that can't be worked out is left out rather than failing the
run.

How the run was started:
  ansible.check_mode     "true" for --check (a dry run: "changed" tasks and
                         handlers in the trace only mean they *would* run)
  ansible.diff_mode      "true" for --diff
  ansible.playbooks      the playbook file(s) named on the command line
  ansible.limit          --limit, if given
  ansible.tags           --tags, if given
  ansible.skip_tags      --skip-tags, if given
  ansible.extra_var_names  names (never values) of -e variables, and @files.
                         Values are left out because -e can carry a secret.
  ansible.verbosity      0 for no -v, 1 for -v, and so on
  ansible.forks          --forks
  ansible.start_at_task  --start-at-task, if given

Which code ran (service.version already holds the commit):
  vcs.branch             the checked-out branch ("HEAD" if detached)
  vcs.dirty              "true" if there were uncommitted changes
  vcs.commit_subject     first line of the commit message
  vcs.commit_time        when that commit was made (ISO 8601)

Which tools ran it:
  devcontainer.up_to_date  "false" if the Dockerfile or requirements changed
                           since the dev container was built
  ansible.collection.community_general  the installed version
  onepassword.cli_version  the 1Password CLI's version

To add one: put another self._add("name", value) in v2_playbook_on_start.
Never add a secret or anything that might hold one: these values reach
Honeycomb as plain text.
"""

import json
import os
import subprocess
from pathlib import Path
from urllib.parse import quote

from ansible import context
from ansible.plugins.callback import CallbackBase

DOCUMENTATION = """
name: run_context
type: aggregate
short_description: Adds details about the run to the OpenTelemetry trace
description:
  - Appends attributes about the run (check mode, limit, tags, git commit, tool versions) to OTEL_RESOURCE_ATTRIBUTES at playbook start.
"""

REPO = "/work"


def _run(*cmd):
    """Output of a quick local command, or None if it fails."""
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def _extra_var_names(extra_vars):
    names = []
    for item in extra_vars or ():
        item = item.strip()
        if item.startswith("@"):
            names.append(item)  # a vars file: its name, not its contents
        elif item.startswith("{"):
            try:
                names.extend(json.loads(item).keys())
            except ValueError:
                names.append("(unparsed json)")
        else:
            names.extend(part.split("=", 1)[0] for part in item.split() if "=" in part)
    return ",".join(names) or None


def _container_up_to_date():
    sums = Path("/etc/homelab-build.sha256")
    if not sums.exists():
        return None
    ok = subprocess.run(
        ["sha256sum", "--quiet", "-c", str(sums)], cwd=REPO, capture_output=True
    ).returncode == 0
    return str(ok).lower()


def _collection_version(namespace, name):
    try:
        module = __import__(f"ansible_collections.{namespace}.{name}", fromlist=["_"])
        manifest = Path(list(module.__path__)[0]) / "MANIFEST.json"
        return json.loads(manifest.read_text())["collection_info"]["version"]
    except Exception:
        return None


class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "aggregate"
    CALLBACK_NAME = "run_context"
    # Turned on by name in ansible.cfg (callbacks_enabled).
    CALLBACK_NEEDS_ENABLED = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._attrs = []

    def _add(self, key, value):
        if isinstance(value, bool):
            value = str(value).lower()
        if isinstance(value, (list, tuple)):
            value = ",".join(str(v) for v in value)
        if value is None or value == "":
            return
        # The variable is "key=value,key=value"; percent-encode the value so a
        # comma or "=" in it can't break the list. The SDK decodes it again.
        self._attrs.append(f"{key}={quote(str(value), safe='')}")

    def v2_playbook_on_start(self, playbook):
        try:
            args = context.CLIARGS
            self._add("ansible.check_mode", bool(args.get("check", False)))
            self._add("ansible.diff_mode", bool(args.get("diff", False)))
            self._add("ansible.playbooks", [os.path.relpath(p, REPO) if p.startswith(REPO) else p
                                            for p in args.get("args", ())])
            self._add("ansible.limit", args.get("subset"))
            tags = [t for t in args.get("tags", ()) if t != "all"]
            self._add("ansible.tags", tags)
            self._add("ansible.skip_tags", args.get("skip_tags", ()))
            self._add("ansible.extra_var_names", _extra_var_names(args.get("extra_vars")))
            self._add("ansible.verbosity", args.get("verbosity", 0))
            self._add("ansible.forks", args.get("forks"))
            self._add("ansible.start_at_task", args.get("start_at_task"))

            self._add("vcs.branch", _run("git", "-C", REPO, "rev-parse", "--abbrev-ref", "HEAD"))
            if _run("git", "-C", REPO, "rev-parse", "HEAD"):
                # Empty output from "status --porcelain" means a clean tree.
                self._add("vcs.dirty", bool(_run("git", "-C", REPO, "status", "--porcelain")))
            self._add("vcs.commit_subject", _run("git", "-C", REPO, "log", "-1", "--format=%s"))
            self._add("vcs.commit_time", _run("git", "-C", REPO, "log", "-1", "--format=%cI"))

            self._add("devcontainer.up_to_date", _container_up_to_date())
            self._add("ansible.collection.community_general", _collection_version("community", "general"))
            self._add("onepassword.cli_version", _run("op", "--version"))
        except Exception as exc:  # never break a run over telemetry
            self._display.warning(f"run_context callback: {exc}")

        existing = os.environ.get("OTEL_RESOURCE_ATTRIBUTES", "")
        ours = ",".join(self._attrs)
        if ours:
            os.environ["OTEL_RESOURCE_ATTRIBUTES"] = f"{existing},{ours}" if existing else ours
