#!/usr/bin/python3
"""Keep a repo's architecture diagram in step with telemetry. Managed by Ansible.

Installed as /usr/local/libexec/architecture-diagram by
ansible/architecture-diagram.yml and run by architecture-diagram.timer.

What one run does:

  1. Reads how often each service called each other service from the
     collector's service graph page (metrics_url; docs/decisions/0034).
  2. Adds what's new to what it remembers. A link is drawn once it has been
     called min_calls times, and dropped when it hasn't been called for
     forget_after_days.
  3. Draws the links as a Mermaid diagram, with the groups and hand-kept
     links from the settings. A box's name is the service's own name.
  4. Compares it with the diagram in the repo (the part of the file between
     the two marker comments). If they differ, it opens a pull request, or
     updates the one it already has open. It never pushes to the base branch.

The repo is public, so only services listed under a group's "members" in the
settings are ever drawn. The names of any others go to this run's span and the
journal, to be added to a group or to "ignore" by hand.

Details worth knowing:

  - The collector's counts start from 0 when it restarts, so a count lower
    than last time is taken as all new.
  - Days only pass while this script can read the counts. If trixie or the
    collector is off for a month, no link is forgotten because of it.
  - A link in the repo's diagram that it has never seen (all of them on a new
    host) counts as seen now, instead of being proposed for deletion.
  - A caller that sends no spans is named by what the called service recorded
    about it (caller_labels), if anything. Behind a proxy (proxies) it is drawn
    calling the proxy.
  - If a pull request is closed without merging, the same diagram isn't
    proposed again. A different one is.

Usage:
  architecture-diagram [--dry-run] SETTINGS.json
  --dry-run prints the diagram and what it would do; it saves nothing and
  changes nothing on GitHub.

Settings: see architecture_diagram in the inventory. The GitHub token is read
from systemd's credential folder (LoadCredential=github-token), or from
GITHUB_TOKEN when run by hand. Memory is in $STATE_DIRECTORY/state.json.

Telemetry: one "update architecture diagram" span per run, through
/usr/local/libexec/otel-span. Python standard library only.
"""

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("GITHUB_API_URL", "https://api.github.com")
OTEL_SPAN = "/usr/local/libexec/otel-span"
TIMEOUT_SECONDS = 30
BEGIN = "<!-- architecture-diagram: begin (generated, don't edit by hand) -->"
END = "<!-- architecture-diagram: end -->"
METRIC = "traces_service_graph_request_total"
# The connector's name for a caller that sent no span.
UNKNOWN_CALLER = "user"
# The most time one gap between runs counts for, so time off isn't "unseen".
MAX_GAP_DAYS = 2
DAY = 86400


class Failure(Exception):
    """Something that ends the run, with a message for the journal and span."""


# ---------------------------------------------------------------------------
# What the collector counted
# ---------------------------------------------------------------------------

def read_counts(url, caller_labels, proxies=()):
    """{(client, server): calls} from the collector's metrics page.

    A caller that sent no span takes its name from the first of caller_labels
    the count has: what the called service knows about it. If the call came
    through one of the proxies, that caller is counted as calling the proxy."""
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS) as response:
            page = response.read().decode()
    except OSError as exc:
        raise Failure(f"Can't read the service graph at {url}: {getattr(exc, 'reason', exc)}") from None
    counts = {}
    for line in page.splitlines():
        match = re.fullmatch(METRIC + r"\{(.*)\} (\S+)(?: \d+)?", line)
        if not match:
            continue
        labels = dict(re.findall(r'(\w+)="((?:[^"\\]|\\.)*)"', match[1]))
        client = labels.get("client", "")
        named = next((labels[label] for label in caller_labels if labels.get(label)), None)
        links = [(client, labels.get("server", ""))]
        if named and client == UNKNOWN_CALLER:
            links = [(named, labels.get("server", ""))]
        elif named and client in proxies:
            links.append((named, client))
        # Successful and failed calls are separate lines; both are links.
        for link in links:
            counts[link] = counts.get(link, 0) + int(float(match[2]))
    return counts


def learn(state, diagram, settings):
    """Take links in the repo's diagram that this script never saw as seen now.

    That is all of them on a new host. Later it's one added by hand, for
    example because a service was renamed. A dropped link stays in the state
    with 0 calls, so the diagram can't bring it back here."""
    listed = box_ids(settings)
    for a, b in links_in(diagram, settings):
        if a in listed and b in listed:
            state["links"].setdefault(f"{a} > {b}", {"calls": settings["min_calls"], "day": state["days"]})


def remember(state, counts, settings, now):
    """Add the new counts to the state. Returns the service names not listed."""
    gap = (now - state["last_run"]) / DAY if state.get("last_run") else 0
    state["days"] += min(max(gap, 0), MAX_GAP_DAYS)
    state["last_run"] = now
    listed = box_ids(settings)
    unlisted = set()
    for link, total in counts.items():
        client, server = link
        key = f"{client} > {server}"
        if not client or not server or {client, server, key} & set(settings.get("ignore", [])):
            continue
        if client not in listed or server not in listed:
            # Its count isn't stored, so it is all still new once it's listed.
            if server not in listed:
                unlisted.add(server)
            if client not in listed:
                unlisted.add(client if client != UNKNOWN_CALLER else f"{UNKNOWN_CALLER} (calling {server})")
            continue
        before = state["counts"].get(key, 0)
        new = total - before if total >= before else total
        state["counts"][key] = total
        if new and client != server:
            seen = state["links"].setdefault(key, {"calls": 0})
            seen["calls"] += new
            seen["day"] = state["days"]
    for seen in state["links"].values():
        if state["days"] - seen["day"] > settings["forget_after_days"]:
            seen["calls"] = 0            # dropped, until it's called min_calls times again
    return sorted(unlisted)


# ---------------------------------------------------------------------------
# The diagram
# ---------------------------------------------------------------------------

def text(value):
    """A label that can't end its quotes or start HTML in Mermaid."""
    for char, code in (("&", "#amp;"), ('"', "#quot;"), ("<", "#lt;"), (">", "#gt;")):
        value = value.replace(char, code)
    return " ".join(value.split())


def box_ids(settings):
    """{name: Mermaid id} for everything in the groups' members, in order."""
    ids = {}
    for group in settings["groups"].values():
        for name in group["members"]:
            box = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
            # Mermaid reads a bare "end" as the end of a group.
            if box in ("", "end") or box in ids.values() or box in settings["groups"]:
                raise Failure(f"Can't make a Mermaid id for {name!r} in the settings: it's empty, reserved or taken")
            ids[name] = box
    return ids


def draw(links, settings):
    """The Markdown between the markers. links is a set of (caller, called)."""
    ids, groups = box_ids(settings), settings["groups"]
    links = {link for link in links if link[0] in ids and link[1] in ids}
    by_hand = [link for link in settings.get("extra_links", [])
               if (link["from"], link["to"]) not in links]
    used = {end for link in links for end in link}
    used |= {end for link in by_hand for end in (link["from"], link["to"])}

    def group_lines(group_id):
        """A group with its boxes and the groups inside it; nothing if empty."""
        inner = [f'{ids[name]}["{text(name)}"]' for name in groups[group_id]["members"] if name in used]
        for other, group in groups.items():
            if group.get("inside") == group_id:
                inner += group_lines(other)
        if not inner:
            return []
        return [f'subgraph {group_id}["{text(groups[group_id]["label"])}"]',
                *(f"  {line}" for line in inner), "end"]

    lines = ["```mermaid", "flowchart LR"]
    for group_id, group in groups.items():
        if not group.get("inside"):
            lines += [f"  {line}" for line in group_lines(group_id)]
    lines += [f"  {ids[a]} --> {ids[b]}" for a, b in sorted(links)]
    lines += [f'  {ids[link["from"]]} -. "{text(link["label"])}" .-> {ids[link["to"]]}' for link in by_hand]
    return "\n".join(lines + ["```"])


def split_page(page):
    """(before, diagram, after) of a page, around its markers."""
    start, end = page.find(BEGIN), page.find(END)
    if start < 0 or end < start:
        raise Failure("The page has no architecture-diagram markers")
    start += len(BEGIN)
    return page[:start], page[start:end].strip(), page[end:]


def links_in(diagram, settings):
    """{(caller, called)} of a diagram's solid links, by name."""
    names = {box: name for name, box in box_ids(settings).items()}
    # An id that's no longer in the settings stays as it is.
    return {(names.get(a, a), names.get(b, b))
            for a, b in re.findall(r"^\s*(\w+) --> (\w+)$", diagram, re.MULTILINE)}


def describe(old, new, settings):
    """What changed, as Markdown bullets for the pull request."""
    before, after = links_in(old, settings), links_in(new, settings)
    bullets = [f"- New: `{a}` calls `{b}`" for a, b in sorted(after - before)]
    bullets += [f"- Gone: `{a}` no longer calls `{b}`" for a, b in sorted(before - after)]
    return "\n".join(bullets) or "- Only boxes, groups or hand-kept links changed"


# ---------------------------------------------------------------------------
# GitHub
# ---------------------------------------------------------------------------

class GitHub:
    def __init__(self, token, settings):
        self.token = token
        self.repo = settings["repo"]
        self.base = settings["base"]
        self.branch = settings["branch"]
        self.path = settings["path"]

    def call(self, method, path, body=None, missing_ok=False):
        """One REST call on the repo. Returns the decoded reply (None for a 404)."""
        request = urllib.request.Request(
            f"{API}/repos/{self.repo}{path}", method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "homelab-architecture-diagram",
            })
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                reply = response.read()
                return json.loads(reply) if reply else {}
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and missing_ok:
                return None
            try:
                message = json.loads(exc.read()).get("message")
            except (ValueError, AttributeError):
                message = None
            where = path.partition("?")[0]
            raise Failure(f"GitHub {method} {where}: HTTP {exc.code}: {(message or 'no message')[:300]}") from None
        except OSError as exc:
            raise Failure(f"GitHub {method}: {getattr(exc, 'reason', exc)}") from None

    def page(self, ref):
        """(text, blob sha) of the diagram's file on a branch."""
        reply = self.call("GET", f"/contents/{urllib.parse.quote(self.path)}?ref={urllib.parse.quote(ref)}")
        return base64.b64decode(reply["content"]).decode(), reply["sha"]

    def open_pull(self):
        owner = self.repo.partition("/")[0]
        query = urllib.parse.urlencode({"state": "open", "base": self.base, "head": f"{owner}:{self.branch}"})
        pulls = self.call("GET", f"/pulls?{query}")
        return pulls[0] if pulls else None

    def write(self, page, sha):
        self.call("PUT", f"/contents/{urllib.parse.quote(self.path)}", {
            "message": "Update the architecture diagram from telemetry",
            "branch": self.branch,
            "content": base64.b64encode(page.encode()).decode(),
            "sha": sha,
        })

    def fresh_branch(self):
        """Point the script's own branch at the base branch's newest commit."""
        head = self.call("GET", f"/git/ref/heads/{self.base}")["object"]["sha"]
        if self.call("GET", f"/git/ref/heads/{self.branch}", missing_ok=True):
            # Left over from a merged or closed pull request.
            self.call("PATCH", f"/git/refs/heads/{self.branch}", {"sha": head, "force": True})
        else:
            self.call("POST", "/git/refs", {"ref": f"refs/heads/{self.branch}", "sha": head})


def pull_text(changes):
    return (
        "The calls between services seen in telemetry no longer match the diagram.\n\n"
        f"{changes}\n\n"
        "Merge this if the change is real. If you close it instead, the same diagram won't be "
        "proposed again.\n\n"
        "Groups and hand-kept links are in `architecture_diagram` in the inventory.\n\n"
        "_Opened by `architecture-diagram.timer` on the homelab host._\n")


def propose(github, state, diagram, settings, dry_run):
    """Bring GitHub in line with the diagram. Returns (result, pull number)."""
    page, sha = github.page(github.base)
    before, current, after = split_page(page)
    wanted = f"{before}\n{diagram}\n{after}"
    digest = hashlib.sha256(diagram.encode()).hexdigest()[:12]
    pull = github.open_pull()

    if diagram == current:
        if not pull:
            return "unchanged", None
        if not dry_run:
            # Telemetry agrees with the base branch again.
            github.call("PATCH", f"/pulls/{pull['number']}", {"state": "closed"})
            state.pop("proposed", None)
        return "closed", pull["number"]

    changes = describe(current, diagram, settings)
    if pull:
        branch_page, branch_sha = github.page(github.branch)
        branch_before, proposed, branch_after = split_page(branch_page)
        if proposed == diagram:
            return "waiting", pull["number"]
        if not dry_run:
            # Only the diagram changes: other edits on the branch are kept.
            github.write(f"{branch_before}\n{diagram}\n{branch_after}", branch_sha)
            github.call("PATCH", f"/pulls/{pull['number']}", {"body": pull_text(changes)})
            state["proposed"] = {"number": pull["number"], "digest": digest}
        return "updated", pull["number"]

    last = state.get("proposed")
    if last and last["digest"] == digest:
        closed = github.call("GET", f"/pulls/{last['number']}", missing_ok=True)
        if closed and closed["state"] == "closed" and not closed.get("merged"):
            return "declined", last["number"]
    if dry_run:
        return "opened", None
    github.fresh_branch()
    github.write(wanted, sha)
    pull = github.call("POST", "/pulls", {
        "title": "Update the architecture diagram from telemetry",
        "head": github.branch, "base": github.base, "body": pull_text(changes)})
    state["proposed"] = {"number": pull["number"], "digest": digest}
    return "opened", pull["number"]


# ---------------------------------------------------------------------------
# One run
# ---------------------------------------------------------------------------

def read_token():
    folder = os.environ.get("CREDENTIALS_DIRECTORY")
    if folder:
        with open(os.path.join(folder, "github-token")) as f:
            return f.read().strip()
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        raise Failure("No GitHub token: set GITHUB_TOKEN, or run the systemd service")
    return token


def load_state(path):
    if path and os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return None


def save_state(path, state):
    if not path:
        return
    with open(path + ".new", "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
    os.replace(path + ".new", path)      # all or nothing, if trixie loses power


def run(settings, dry_run, attributes):
    folder = os.environ.get("STATE_DIRECTORY")
    path = os.path.join(folder, "state.json") if folder else None
    github = GitHub(read_token(), settings)
    counts = read_counts(settings["metrics_url"], settings.get("caller_labels", []),
                         settings.get("proxies", []))

    state = load_state(path)
    attributes["architecture_diagram.new_memory"] = state is None
    if state is None:
        state = {"days": 0, "counts": {}, "links": {}}
    learn(state, split_page(github.page(github.base)[0])[1], settings)

    unlisted = remember(state, counts, settings, time.time())
    if not dry_run:
        save_state(path, state)          # the counts are used up, whatever GitHub says
    links = {tuple(name.split(" > ")) for name, seen in state["links"].items()
             if seen["calls"] >= settings["min_calls"] and set(name.split(" > ")) <= set(box_ids(settings))}
    attributes.update({
        "architecture_diagram.links.counted": len(counts),
        "architecture_diagram.links.drawn": len(links),
        "architecture_diagram.links.too_few_calls": sum(
            0 < seen["calls"] < settings["min_calls"] for seen in state["links"].values()),
        "architecture_diagram.links.by_hand": len(settings.get("extra_links", [])),
        "architecture_diagram.unlisted.count": len(unlisted),
        "architecture_diagram.unlisted.names": ", ".join(unlisted) or None,
        "architecture_diagram.days_observed": round(state["days"], 2),
    })
    if unlisted:
        print(f"Not in the settings, so not drawn: {', '.join(unlisted)}")

    diagram = draw(links, settings)
    if dry_run:
        print(diagram)
    result, number = propose(github, state, diagram, settings, dry_run)
    if not dry_run:
        save_state(path, state)
    attributes["architecture_diagram.result"] = result
    attributes["architecture_diagram.pull_request"] = number
    print(f"{'Would be: ' if dry_run else ''}{result}" + (f" (pull request {number})" if number else ""))


def main():
    parser = argparse.ArgumentParser(description="Update the architecture diagram from telemetry.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("settings")
    args = parser.parse_args()
    with open(args.settings) as f:
        settings = json.load(f)

    start_ns = time.time_ns()
    attributes = {
        "architecture_diagram.dry_run": args.dry_run,
        "architecture_diagram.min_calls": settings["min_calls"],
        "architecture_diagram.forget_after_days": settings["forget_after_days"],
        "architecture_diagram.trigger": os.environ.get("TRIGGER_UNIT") or "manual",
        "vcs.repository.url.full": f"https://github.com/{settings['repo']}",
        "server.address": urllib.parse.urlsplit(API).hostname,
        "systemd.invocation_id": os.environ.get("INVOCATION_ID"),
    }
    error = None
    try:
        run(settings, args.dry_run, attributes)
    except Failure as exc:
        error = str(exc)
        attributes["error.type"] = "Failure"
    except Exception as exc:             # a bug: still send the span, then show it
        error = attributes["error.type"] = type(exc).__name__
        raise
    finally:
        # A client span, so this script's own call to GitHub is a link too.
        span = {"name": "update architecture diagram", "kind": "client", "start_ns": start_ns,
                "end_ns": time.time_ns(), "attributes": attributes, "error": error}
        try:
            subprocess.run([OTEL_SPAN], input=json.dumps(span), text=True, timeout=15, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"Could not send the span: {exc}", file=sys.stderr)
    if error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
