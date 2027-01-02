"""Where the timeline's events come from.

- Notes: the JSON Lines files in the copy of the notes repo on this host
  (ansible/duckdb.yml), which every merge updates. Read again when they change.
- The notes repo's history: merges and commits, from the same copy's git log.
  The repo is private, and this way no GitHub token is needed for it.
- GitHub: issues, pull requests and commits of public repos, from GitHub's API
  without a token. GitHub allows that a limited number of times an hour, so it
  is read on a timer (PORTAL_GITHUB_MINUTES).

Nothing is stored. All of it can be read again, so a restart starts from
scratch. Notes are private: telemetry gets counts and timings, never any text.
"""

import calendar
import json
import logging
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode

from events import Event, Timeline

log = logging.getLogger("portal")
tracer = trace.get_tracer("portal")

API = "https://api.github.com"
MAX_PAGES = 20               # of 100 items each, per list and repo
MERGE_RE = re.compile(r"Merge pull request #(\d+) from ")


def mark_error(span: trace.Span, exc: BaseException) -> None:
    """The type of the error only: its message could quote a note."""
    span.set_attribute("error.type", type(exc).__name__)
    span.set_status(Status(StatusCode.ERROR, type(exc).__name__))


# --- Notes --------------------------------------------------------------------

def read_notes(folder: Path) -> list[Event]:
    events = []
    for path in sorted((folder / "notes").glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                note = json.loads(line)
                events.append(Event(note.pop("time"), "note", note.pop("text"), note))
    return events


def read_history(folder: Path, repo: str) -> list[Event]:
    """Merges and commits on main. --first-parent leaves out the commits inside
    a merged pull request, which the merge already stands for."""
    out = subprocess.run(
        # The folder belongs to another user, which git refuses unless told it's fine.
        ["git", "-c", f"safe.directory={folder}", "-C", str(folder), "log", "--first-parent",
         "-z", "--format=%h%x1f%cI%x1f%an%x1f%s%x1f%b"],
        check=True, capture_output=True, text=True, timeout=60).stdout
    return [commit_event(repo, *entry.split("\x1f", 4)) for entry in out.split("\0") if entry]


def commit_event(repo: str, sha: str, when: str, author: str, subject: str, body: str) -> Event:
    fields = {"repo": repo, "commit": sha, "user": author}
    if merge := MERGE_RE.match(subject):
        # GitHub puts the pull request's title on the first line below.
        fields |= {"action": "merged", "number": int(merge[1]),
                   "url": f"https://github.com/{repo}/pull/{merge[1]}"}
        return Event(when, "merge", body.strip().split("\n")[0] or subject, fields)
    fields["url"] = f"https://github.com/{repo}/commit/{sha}"
    return Event(when, "commit", subject, fields)


# --- GitHub -------------------------------------------------------------------

def get_all(path: str) -> list[dict]:
    """Every page of a list. One span per page: the calls are a link in the
    architecture diagram (server.address)."""
    items: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        url = f"{API}{path}{'&' if '?' in path else '?'}per_page=100&page={page}"
        with tracer.start_as_current_span("GET", kind=SpanKind.CLIENT, attributes={
                "http.request.method": "GET", "url.full": url,
                "server.address": "api.github.com", "server.port": 443}) as span:
            request = urllib.request.Request(url, headers={
                "Accept": "application/vnd.github+json", "User-Agent": "homelab-portal",
                "X-GitHub-Api-Version": "2022-11-28"})
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    span.set_attribute("http.response.status_code", response.status)
                    left = response.headers.get("X-RateLimit-Remaining", "")
                    if left.isdigit():
                        span.set_attribute("github.rate_limit.remaining", int(left))
                    batch = json.load(response)
            except urllib.error.HTTPError as e:
                span.set_attribute("http.response.status_code", e.code)
                raise
            span.set_attribute("portal.github.items", len(batch))
        items += batch
        if len(batch) < 100:
            break
    return items


def hours_between(start: str, end: str) -> float:
    seconds = [calendar.timegm(time.strptime(t, "%Y-%m-%dT%H:%M:%SZ")) for t in (start, end)]
    return round((seconds[1] - seconds[0]) / 3600, 1)


def read_github(repo: str) -> list[Event]:
    events = []
    for item in get_all(f"/repos/{repo}/issues?state=all"):    # includes pull requests
        pull = item.get("pull_request")
        kind = "pull request" if pull else "issue"
        fields = {"repo": repo, "number": item["number"], "url": item["html_url"],
                  "user": item["user"]["login"], "labels": [x["name"] for x in item["labels"]]}
        events.append(Event(item["created_at"], kind, item["title"], {**fields, "action": "opened"}))
        if item["closed_at"]:
            merged = bool(pull and pull.get("merged_at"))
            events.append(Event(item["closed_at"], "merge" if merged else kind, item["title"], {
                **fields, "action": "merged" if merged else "closed",
                "hours_open": hours_between(item["created_at"], item["closed_at"])}))
    for item in get_all(f"/repos/{repo}/commits"):
        if len(item["parents"]) < 2:       # merges are above, with more about them
            commit = item["commit"]
            events.append(commit_event(repo, item["sha"][:7], commit["committer"]["date"],
                                       (item.get("author") or {}).get("login") or commit["author"]["name"],
                                       commit["message"].split("\n")[0], ""))
    return events


# --- Keeping them current -----------------------------------------------------

class Feed(threading.Thread):
    """Reads one source now and then again every `seconds`, if `changed` says
    it changed. When a reading fails, the last good one stays."""

    def __init__(self, db: Timeline, name: str, seconds: float, read, changed=None, **attributes):
        super().__init__(daemon=True, name=name)
        self.db, self.feed, self.seconds, self.read, self.changed = db, name, seconds, read, changed
        self.attributes = {"portal.feed": name, **attributes}
        self.state = "starting"            # then "ok" or "failing"
        self.events = 0

    def run(self) -> None:
        seen = None
        while True:
            try:
                now = self.changed() if self.changed else object()
            except OSError:
                now = object()             # let the reading below report it
            if now != seen and self.refresh():
                seen = now
            time.sleep(self.seconds)

    def refresh(self) -> bool:
        with tracer.start_as_current_span("read feed", attributes=self.attributes) as span:
            try:
                events = self.read()
                self.db.replace(self.feed, events)
            except Exception as e:
                mark_error(span, e)
                # Once per outage, not once per try.
                if self.state != "failing":
                    log.warning("Can't read %s: %s", self.feed, type(e).__name__)
                self.state = "failing"
                return False
            span.set_attribute("portal.feed.events", len(events))
            span.set_attribute("portal.feed.events_added", len(events) - self.events)
            self.state, self.events = "ok", len(events)
            log.info("Read %s: %d events", self.feed, len(events))
            return True


def copy_state(folder: Path):
    """Changes whenever the notes copy is updated."""
    files = [*(folder / "notes").glob("*.jsonl"), folder / ".git" / "logs" / "HEAD"]
    return [(str(f), f.stat().st_mtime_ns, f.stat().st_size) for f in sorted(files)]
