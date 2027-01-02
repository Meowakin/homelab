"""The timeline: one DuckDB table, in memory, that every question is asked of.

    events
      time    when it happened
      kind    note, merge, commit, issue, pull request
      text    the note itself, or the title on GitHub
      fields  everything else about it, as JSON: {"topics": [...], "repo": ...}
      feed    which source it was read from (sources.py replaces a feed at a time)

Events of different kinds have different fields, and a new field needs no
change here. Two helpers read them:

    one(fields, 'repo')      the field's value as text, or NULL
    each(fields, 'topics')   its values as a list, for a field that can have several

DuckDB can't open files or the network here, and its settings are locked, so
the worst a question can do is read this table. Each one also has a time limit.
"""

import json
import re
import threading
from dataclasses import dataclass, field
from datetime import date

import duckdb

SETUP = """
CREATE TABLE events (time TIMESTAMPTZ, kind VARCHAR, text VARCHAR, fields JSON, feed VARCHAR);
CREATE MACRO one(f, k) AS json_extract_string(f, k);
CREATE MACRO each(f, k) AS CASE
    WHEN json_type(f, k) = 'ARRAY' THEN json_extract_string(f, '$."' || k || '"[*]')
    ELSE [json_extract_string(f, k)] END;
"""

COLUMNS = ("kind",)          # what can be grouped and filtered by besides the fields
FIELD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,99}")
PAGE = 50                    # events per page of the list
MAX_ROWS = 1000              # most rows a question of your own returns


class BadQuestion(Exception):
    """Something to tell the person asking. May quote their question, so it
    never goes into telemetry."""


@dataclass
class Event:
    time: str                # ISO 8601 with an offset
    kind: str
    text: str
    fields: dict = field(default_factory=dict)


def quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


class Timeline:
    def __init__(self, timezone: str, timeout_seconds: float, memory_mb: int):
        self._timeout = timeout_seconds
        self._db = duckdb.connect(":memory:", config={"enable_external_access": "false"})
        self._db.execute(f"SET GLOBAL TimeZone = {quote(timezone)}")
        self._db.execute(f"SET GLOBAL memory_limit = '{memory_mb}MB'")
        self._db.execute(SETUP)
        self._db.execute("SET GLOBAL lock_configuration = true")
        self._write = threading.Lock()

    def replace(self, feed: str, events: list[Event]) -> None:
        """Swap everything from one source for a new reading of it, in one step."""
        rows = []
        for e in events:
            # An empty value is the same as not having the field.
            fields = {k: v for k, v in e.fields.items() if v not in (None, "", [], {})}
            rows.append({"time": e.time, "kind": e.kind, "text": e.text,
                         "fields": json.dumps(fields, ensure_ascii=False), "feed": feed})
        with self._write:
            con = self._db.cursor()
            con.begin()
            try:
                con.execute("DELETE FROM events WHERE feed = ?", [feed])
                con.execute("""
                    INSERT INTO events
                    SELECT e.time::TIMESTAMPTZ, e.kind, e.text, e.fields::JSON, e.feed
                    FROM (SELECT unnest(from_json(?::JSON,
                        '[{"time":"VARCHAR","kind":"VARCHAR","text":"VARCHAR","fields":"VARCHAR","feed":"VARCHAR"}]')) AS e)
                    """, [json.dumps(rows, ensure_ascii=False)])
                con.commit()
            except BaseException:
                con.rollback()
                raise

    def ask(self, sql: str, limit: int = MAX_ROWS) -> dict:
        """Run one question. Everything the page shows comes through here, so
        the SQL it displays is exactly what ran."""
        con = self._db.cursor()
        timed_out = threading.Event()

        def stop():
            timed_out.set()
            con.interrupt()

        timer = threading.Timer(self._timeout, stop)
        try:
            statements = con.extract_statements(sql)
            if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
                raise BadQuestion("Ask one question at a time, starting with SELECT.")
            timer.start()
            result = con.execute(statements[0])
            columns = [c[0] for c in result.description]
            rows = result.fetchmany(limit + 1)
        except duckdb.Error as e:
            if timed_out.is_set():
                raise BadQuestion(f"Stopped: it took longer than {self._timeout:g} seconds.") from None
            raise BadQuestion(str(e)) from None
        finally:
            timer.cancel()
            con.close()
        return {"columns": columns, "rows": rows[:limit], "more": len(rows) > limit}


# --- The page's own questions -------------------------------------------------

def expression(name: str) -> str:
    """The SQL for a column or field as a list of values. Checked, because it
    ends up inside the SQL."""
    if name in COLUMNS:
        return f"[{name}]"
    if not isinstance(name, str) or not FIELD_RE.fullmatch(name):
        raise BadQuestion("That isn't a field name.")
    return f"each(fields, {quote(name)})"


def conditions(ask: dict) -> list[str]:
    """Turns what was picked on the page into WHERE conditions."""
    out = []
    try:
        if ask.get("from"):
            out.append(f"time >= {quote(date.fromisoformat(ask['from']).isoformat())}::DATE")
        if ask.get("to"):    # up to and including that day
            out.append(f"time < {quote(date.fromisoformat(ask['to']).isoformat())}::DATE + 1")
    except (TypeError, ValueError):
        raise BadQuestion("That isn't a date.") from None
    if words := str(ask.get("contains") or "").strip():
        out.append(f"contains(lower(text), lower({quote(words)}))")
    filters = ask.get("filters") or []
    if not isinstance(filters, list) or not all(isinstance(f, dict) for f in filters):
        raise BadQuestion("Those aren't filters.")
    for f in filters:
        name, value = f.get("field"), f.get("value")
        if value is None:
            out.append(f"{expression(name)}[1] IS NULL")
        elif name in COLUMNS:
            out.append(f"{name} = {quote(str(value))}")
        else:
            out.append(f"list_contains({expression(name)}, {quote(str(value))})")
    return out


def where(parts: list[str], indent: str = "") -> str:
    return f"{indent}WHERE " + f"\n{indent}  AND ".join(parts) + "\n" if parts else ""


def unit_for(first: date, last: date) -> str:
    days = (last - first).days + 1
    return "day" if days <= 62 else "week" if days <= 366 else "month"


def timeline(db: Timeline, ask: dict) -> dict:
    """The chart, the list and the fields, for what was picked on the page."""
    parts = conditions(ask)
    group = ask.get("group") or "kind"
    values = expression(group)

    first, last, total = db.ask(
        f"SELECT min(time)::DATE, max(time)::DATE, count(*) FROM events\n{where(parts)}")["rows"][0]
    # The picked days decide how wide a bar is, so that empty days show too.
    first = date.fromisoformat(ask["from"]) if ask.get("from") else first
    last = date.fromisoformat(ask["to"]) if ask.get("to") else last
    unit = unit_for(first, last) if first and last else "day"

    chart_sql = (f"SELECT {unit}, value, count(*) AS events\n"
                 f"FROM (\n  SELECT date_trunc('{unit}', time)::DATE AS {unit}, unnest({values}) AS value\n"
                 f"  FROM events\n{where(parts, '  ')})\nGROUP BY ALL\nORDER BY {unit}, events DESC")
    try:
        offset = max(0, int(ask.get("offset") or 0))
    except (TypeError, ValueError):
        raise BadQuestion("That isn't a page.") from None
    events = db.ask(f"SELECT time, kind, text, fields, {values} AS grouped FROM events\n"
                    f"{where(parts)}ORDER BY time DESC\nLIMIT {PAGE} OFFSET {offset}")["rows"]
    # Every field there is, with how many events have it, for "Group by".
    fields = db.ask("SELECT field, count(*) AS events\n"
                    "FROM (SELECT unnest(json_keys(fields)) AS field FROM events)\n"
                    "GROUP BY ALL ORDER BY events DESC, field")["rows"]
    return {
        "total": total, "unit": unit, "first": first, "last": last,
        "sql": chart_sql,
        "bars": db.ask(chart_sql, limit=50_000)["rows"],
        "events": [{"time": t, "kind": k, "text": x, "fields": json.loads(f), "grouped": g}
                   for t, k, x, f, g in events],
        "fields": [{"name": n, "events": c} for n, c in fields],
    }
