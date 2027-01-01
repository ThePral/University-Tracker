"""Program-linked schedule and all-day iCalendar export for University Tracker."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from uuid import NAMESPACE_URL, uuid4, uuid5


PLAN = "Planner Items"
ALERT = "Application Reminder Days"
PLANNER_FIELDS = (PLAN, ALERT)
KINDS = ("Task", "Scholarship", "Documents", "Interview", "Enrollment", "Deposit", "Other")
PRIMARY = "Application"
DEFAULT = -2
OFF = -1


def check_lead(days):
    if type(days) is not int or not DEFAULT <= days <= 365:
        raise ValueError("Choose a reminder between 0 and 365 days.")


def application_lead(record):
    raw = record.get(ALERT, "")
    days = int(raw) if raw else DEFAULT
    check_lead(days)
    return days


def read_items(raw):
    if not raw:
        return []
    items = json.loads(raw)
    if not isinstance(items, list):
        raise ValueError("Planner Items must be a list.")
    ids = set()
    for item in items:
        if not isinstance(item, dict) or set(item) != {"id", "title", "kind", "due", "notes", "done", "lead"}:
            raise ValueError("Invalid planner item.")
        if not all(isinstance(item[k], str) for k in ("id", "title", "due", "notes", "kind")):
            raise ValueError("Invalid planner text.")
        if (not item["title"].strip() or item["kind"] not in KINDS or type(item["done"]) is not bool
                or not re.fullmatch("[0-9a-f]{32}", item["id"]) or item["id"] in ids):
            raise ValueError("Invalid or duplicate planner item.")
        ids.add(item["id"])
        check_lead(item["lead"])
        if item["due"] or item["kind"] != "Task":
            date.fromisoformat(item["due"])
    return items


def validate_plan(record):
    try:
        application_lead(record)
        read_items(record.get(PLAN))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Check the planner data for {record.get('University', '')}. {exc}") from exc


def write_item(record, key, values):
    """Replace by stable item ID. None removes an item, an empty key adds one."""
    items = read_items(record.get(PLAN))
    if key:
        index = next(i for i, item in enumerate(items) if item["id"] == key)
        if values is None:
            del items[index]
        else:
            items[index].update(values)
    else:
        items.append({**values, "id": uuid4().hex})
    raw = json.dumps(items, ensure_ascii=False, separators=(",", ":")) if items else ""
    read_items(raw)
    if len(raw) > 32767:
        raise ValueError("The planner has reached the Excel cell limit. Shorten notes or remove completed items.")
    record[PLAN] = raw


@dataclass(frozen=True)
class Event:
    index: int
    key: str
    program: str
    kind: str
    title: str
    due: date | None
    notes: str
    done: bool
    lead: int

    def reminder(self, default):
        return default if self.lead == DEFAULT else self.lead

    def uid(self):
        return uuid5(NAMESPACE_URL, json.dumps([self.program, self.key])).hex + "@university-tracker"


def program_name(record):
    return " · ".join(record.get(k, "") for k in ("University", "Program Name", "Country"))


def schedule(records, parse_deadline, terminal):
    events = []
    errors = []
    for index, record in enumerate(records):
        name = program_name(record)
        due = parse_deadline(record.get("Application Deadline"))
        try:
            lead = application_lead(record)
        except (TypeError, ValueError):
            lead = DEFAULT
            errors.append(name)
        if due and record.get("Application Status") not in terminal:
            events.append(Event(index, "", name, PRIMARY, "Application deadline", due,
                                record.get("Deadline Reminder", ""), False, lead))
        try:
            items = read_items(record.get(PLAN))
        except ValueError:
            errors.append(name)
            continue
        for item in items:
            due = date.fromisoformat(item["due"]) if item["due"] else None
            events.append(Event(index, item["id"], name, item["kind"], item["title"], due,
                                item["notes"], item["done"], item["lead"]))
    events.sort(key=lambda e: (e.done, e.due or date.max, e.program.casefold(), e.title.casefold()))
    return events, errors


def reminder_batch(events, today, default, sent):
    """Catch up within the reminder window and notify again on the due date."""
    pending = {}
    for event in events:
        days = event.reminder(default)
        if event.done or not event.due or days < 0:
            continue
        remaining = (event.due - today).days
        if 0 <= remaining <= days:
            key = f"{event.uid()}|{event.due}|{days}|{'today' if not remaining else 'early'}"
            if key not in sent:
                pending[key] = event
    return pending


def _escape(value):
    return (value.replace("\\", "\\\\").replace("\r\n", "\n").replace("\r", "\n")
            .replace("\n", "\\n").replace(";", "\\;").replace(",", "\\,"))


def _fold(line):
    """Fold long content lines at UTF-8 character boundaries, including continuation spaces."""
    part = bytearray()
    for character in line:
        encoded = character.encode("utf-8")
        if len(part) + len(encoded) > 75:
            yield bytes(part)
            part = bytearray(b" ")
        part.extend(encoded)
    yield bytes(part)


def calendar_file(events, default):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//University Tracker//Planner//EN", "CALSCALE:GREGORIAN"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for event in events:
        if event.done or not event.due:
            continue
        summary = _escape(f"{event.title} · {event.program}")
        lines.extend(["BEGIN:VEVENT", f"UID:{event.uid()}", f"DTSTAMP:{stamp}",
                      f"DTSTART;VALUE=DATE:{event.due:%Y%m%d}", f"SUMMARY:{summary}",
                      f"DESCRIPTION:{_escape(event.notes)}", f"CATEGORIES:{event.kind}", "TRANSP:TRANSPARENT"])
        lead = event.reminder(default)
        if lead >= 0:
            trigger = f"-P{lead}D" if lead else "PT0S"
            lines.extend(["BEGIN:VALARM", f"TRIGGER:{trigger}", "ACTION:DISPLAY",
                          f"DESCRIPTION:{summary}", "END:VALARM"])
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return b"".join(part + b"\r\n" for line in lines for part in _fold(line))
