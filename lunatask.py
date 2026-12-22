#!/usr/bin/python3
"""Script behind the Lunatask workflow for Alfred.

Alfred runs `lunatask.py <command> [arguments]`. The workflow's configuration
arrives as environment variables. Commands print JSON for Alfred.

Runs on the Python 3.9 that comes with Apple's command line tools, standard
library only.
"""

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
from datetime import date, timedelta
from typing import Callable, NamedTuple

API_URL = "https://api.lunatask.app/v1/"


class WorkflowError(Exception):
    """An error message to show to the user."""


# ---------------------------------------------------------------- configuration

ID_PATTERN = re.compile(
    r"(?:lunatask://\S*?)?"
    r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})",
    re.IGNORECASE,
)


class Entry(NamedTuple):
    """An item from the configuration, such as an area or a habit.

    The API never returns names, because they are end-to-end encrypted, so the
    configuration is the only place they can come from.
    """

    name: str
    id: str


def parse_entry(text: str, kind: str, number: int) -> Entry:
    """Read "name:ID". The name is optional, and a Lunatask link works as the ID."""
    match = ID_PATTERN.search(text)
    if not match:
        raise WorkflowError(
            f"'{text}' in the workflow's configuration has no {kind} ID. "
            "It should look like name:ID, with the ID copied from Lunatask."
        )
    name = text[: match.start()].strip().rstrip(":").strip()
    return Entry(name or f"{kind.capitalize()} {number}", match.group(1).lower())


def numbered_entries(variable: str, kind: str) -> "list[Entry]":
    """Entries with a field each: area1, area2 and so on. Blank fields are skipped."""
    numbers = sorted(
        int(key[len(variable):])
        for key, value in os.environ.items()
        if re.fullmatch(variable + r"\d+", key) and value.strip()
    )
    return [parse_entry(os.environ[f"{variable}{n}"].strip(), kind, n) for n in numbers]


def listed_entries(variable: str, kind: str) -> "list[Entry]":
    """Entries sharing one field, one per line."""
    lines = [line.strip() for line in os.environ.get(variable, "").splitlines()]
    return [parse_entry(line, kind, n) for n, line in enumerate(filter(None, lines), 1)]


def require(entries: "list[Entry]", kind: str) -> "list[Entry]":
    if not entries:
        raise WorkflowError(f"The workflow's configuration needs at least one {kind}.")
    return entries


def areas() -> "list[Entry]":
    return require(numbered_entries("area", "area"), "area of life")


def notebooks() -> "list[Entry]":
    return require(numbered_entries("notebook", "notebook"), "notebook")


def goal_options(in_areas: "list[Entry]") -> "list[dict]":
    """Goals are entered as "area name:goal name:ID" and only offered in that area.

    Lunatask accepts a goal from the wrong area, so the area has to be checked here.
    """
    options = []
    for goal in numbered_entries("goal", "goal"):
        area = next((a for a in in_areas if goal.name.startswith(a.name + ":")), None)
        if not area:
            raise WorkflowError(
                f"The goal '{goal.name}' in the workflow's configuration doesn't match an area. "
                "It should look like area name:goal name:ID."
            )
        name = goal.name[len(area.name) + 1:].strip()
        options.append({"label": name, "value": goal.id, "parent": area.id})
    return options


# -------------------------------------------------------------------------- API

STATUS_MESSAGES = {
    401: "Lunatask rejected the access token. Check it in the workflow's configuration.",
    402: "You have reached a limit of Lunatask's free plan.",
    404: "Lunatask could not find that item. Check its ID in the workflow's configuration.",
    503: "Lunatask is down for maintenance. Try again later.",
}


def post(path: str, body: dict) -> None:
    """Send a request, leaving out blank values so that Lunatask applies its defaults."""
    request = urllib.request.Request(
        API_URL + path,
        data=json.dumps({k: v for k, v in body.items() if v not in ("", None)}).encode(),
        headers={
            "Authorization": "bearer " + os.environ.get("token", "").strip(),
            "Content-Type": "application/json",
        },
    )
    try:
        urllib.request.urlopen(request, timeout=20).close()
    except urllib.error.HTTPError as error:
        raise WorkflowError(STATUS_MESSAGES.get(error.code) or describe(error)) from error
    except OSError as error:
        reason = getattr(error, "reason", error)
        raise WorkflowError(f"Could not reach Lunatask: {reason}") from error


def describe(error: urllib.error.HTTPError) -> str:
    detail = error.read().decode(errors="replace")
    try:
        reply = json.loads(detail)
        detail = "; ".join(reply.get("errors", [])) or reply.get("message") or reply["error"]
    except (ValueError, LookupError, TypeError, AttributeError):
        pass
    return f"Lunatask answered with error {error.code}: {detail}"


def source() -> dict:
    """Marks an item as created here, so that it can be looked up through the API."""
    name = os.environ.get("source", "")
    return {"source": name, "source_id": str(uuid.uuid4())} if name else {}


# ----------------------------------------------------------------- form contents

DATE_HINT = "today, tomorrow, fri, +3 or 2027-01-31"


def field(key: str, label: str, kind: str = "text", required: bool = False, value: str = "",
          hint: str = "", integer: bool = False) -> dict:
    """A field of kind text, multiline or date."""
    return {"key": key, "label": label, "kind": kind, "required": required, "value": value,
            "hint": hint, "integer": integer}


def choice(key: str, label: str, options: list, value: str = "", parent: str = "",
           integer: bool = False) -> dict:
    """A menu. Options are entries, (label, value) pairs or ready-made dicts.

    If parent names another field, options with a "parent" value are only offered
    while that field has that value.
    """
    options = [o if isinstance(o, dict) else {"label": o[0], "value": o[1]} for o in options]
    return {"key": key, "label": label, "kind": "choice", "options": options,
            "value": value or options[0]["value"], "parent": parent, "integer": integer}


def date_field(key: str, label: str, required: bool = False) -> dict:
    return field(key, label, "date", required, "today" if required else "", DATE_HINT)


def task_fields() -> "list[dict]":
    in_areas = areas()
    return [
        field("name", "Name", required=True),
        choice("area_id", "Area of life", in_areas),
        choice("goal_id", "Goal", [("None", "")] + goal_options(in_areas), parent="area_id"),
        choice("status", "Status", [
            ("Later", "later"), ("Next", "next"), ("In progress", "started"),
            ("Waiting", "waiting"), ("Completed", "completed"),
        ]),
        date_field("scheduled_on", "Scheduled for"),
        choice("priority", "Priority", [
            ("Highest", "2"), ("High", "1"), ("Normal", "0"), ("Low", "-1"), ("Lowest", "-2"),
        ], value="0", integer=True),
        choice("motivation", "Motivation", [
            ("None", "unknown"), ("Must", "must"), ("Should", "should"), ("Want", "want"),
        ]),
        choice("eisenhower", "Eisenhower matrix", [
            ("Uncategorized", "0"), ("Urgent and important", "1"),
            ("Urgent, not important", "2"), ("Important, not urgent", "3"),
            ("Neither urgent nor important", "4"),
        ], integer=True),
        field("estimate", "Estimate (minutes)", integer=True),
        field("note", "Note", "multiline"),
    ]


def note_fields() -> "list[dict]":
    return [
        field("name", "Name", required=True),
        choice("notebook_id", "Notebook", notebooks()),
        date_field("date_on", "Date"),
        field("content", "Note", "multiline"),
    ]


def journal_fields() -> "list[dict]":
    return [
        date_field("date_on", "Date", required=True),
        field("name", "Title", hint="Optional, the date if left empty"),
        field("content", "Entry", "multiline", required=True),
    ]


def person_fields() -> "list[dict]":
    return [
        field("first_name", "First name", required=True),
        field("last_name", "Last name"),
        choice("relationship_strength", "Relationship", [
            ("Family", "family"), ("Extended family", "extended-family"),
            ("Intimate friends", "intimate-friends"), ("Close friends", "close-friends"),
            ("Casual friends", "casual-friends"), ("Acquaintances", "acquaintances"),
            ("Business contacts", "business-contacts"), ("Almost strangers", "almost-strangers"),
        ], value="casual-friends"),
    ]


def timeline_note_fields() -> "list[dict]":
    people = require(listed_entries("people", "person"), "relationship")
    return [
        choice("person_id", "Person", people),
        date_field("date_on", "Date", required=True),
        field("content", "Note", "multiline", required=True),
    ]


class Form(NamedTuple):
    title: str
    fields: "Callable[[], list[dict]]"
    path: str
    """Where the API takes what was entered."""
    done: str
    """Title of the notification afterwards."""
    summary: str
    """Text of the notification, naming fields in braces."""
    has_source: bool = True


FORMS = {
    "task": Form("Create task", task_fields, "tasks", "Task created", "{name}"),
    "note": Form("Create note", note_fields, "notes", "Note created", "{name}"),
    "journal": Form("Write journal entry", journal_fields, "journal_entries",
                    "Journal entry created", "{name} {date_on}", has_source=False),
    "person": Form("Add relationship", person_fields, "people",
                   "Relationship added", "{first_name} {last_name}"),
    "timeline-note": Form("Add relationship note", timeline_note_fields, "person_timeline_notes",
                          "Relationship note added", "{person_id} {date_on}", has_source=False),
}


# ----------------------------------------------------------------- reading values

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def parse_date(text: str) -> str:
    """Turn what someone typed into YYYY-MM-DD. Weekdays mean the next one after today."""
    today, text = date.today(), text.strip().lower()
    weekday = next((n for n, d in enumerate(WEEKDAYS) if len(text) > 2 and d.startswith(text)), None)
    relative = {"yesterday": -1, "today": 0, "tomorrow": 1}
    if text in relative:
        days = relative[text]
    elif re.fullmatch(r"[+-]\d{1,4}", text):
        days = int(text)
    elif weekday is not None:
        days = (weekday - today.weekday() - 1) % 7 + 1
    else:
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            raise WorkflowError(f"'{text}' is not a date. Try {DATE_HINT}.") from None
    return (today + timedelta(days=days)).isoformat()


def read_value(described: dict, text: str):
    """Check one field and convert it to what the API expects."""
    if not text.strip():
        if described.get("required"):
            raise WorkflowError(f"'{described['label']}' cannot be empty.")
        return ""
    if described["kind"] == "date":
        return parse_date(text)
    if described["integer"]:
        try:
            return int(text)
        except ValueError:
            raise WorkflowError(f"'{described['label']}' must be a whole number.") from None
    return text


def display_value(described: dict, value) -> str:
    """The label for a choice, or the value itself for anything else."""
    labels = {o["value"]: o["label"] for o in described.get("options", [])}
    return labels.get(value, str(value))


# --------------------------------------------------------------------- Alfred UI
#
# form.alfredui draws every form. Alfred passes it the description made by
# describe_form and it calls the form-* commands below, which answer with the
# changes to make to the window ("JSON actions" in Alfred's documentation).


def require_alfred_6() -> None:
    """Alfred 5 does nothing when it reaches the form, so show a message instead."""
    version = os.environ.get("alfred_version", "6")
    if int(version.split(".")[0]) < 6:
        subprocess.run(["/usr/bin/osascript", "-e", (
            'display alert "This form needs Alfred 6" message "In Alfred 5, turn off Advanced '
            'Task Creation and All Notebooks in the workflow configuration to create tasks '
            'and notes without a form."'
        )])
        sys.exit()


def describe_form(kind: str) -> dict:
    """The title and fields for form.alfredui, or an error for it to show."""
    require_alfred_6()
    form = FORMS[kind]
    try:
        described = {"kind": kind, "title": form.title, "message": "", "fields": form.fields()}
    except WorkflowError as error:
        described = {"kind": kind, "title": form.title, "message": str(error), "fields": []}
    return {"alfredworkflow": {"arg": json.dumps(described)}}


def offered(described: dict, parent_value: str) -> "list[dict]":
    """Menu items for a choice, given the value of the field it depends on."""
    return [
        {"text": o["label"], "value": o["value"]}
        for o in described["options"]
        if o.get("parent", parent_value) == parent_value
    ]


def script_event(trigger: str, *arguments: str) -> dict:
    return {"triggers": trigger, "action": {
        "type": "script", "src": "../lunatask.py", "args": [arguments[0], "{var:form}", *arguments[1:]],
    }}


def save_actions(described: dict) -> "list[dict]":
    """Show "Saving…", then save in the background."""
    values = [
        "{value:%s.%s}" % (f["key"], "selected.value" if f["kind"] == "choice" else "text")
        for f in described["fields"]
    ]
    save = script_event("actioned", "form-save", *values)["action"]
    return [{"type": "json", "src": show_message("Saving…", busy=True)}, {**save, "async": True}]


def show_message(text: str, busy: bool = False) -> dict:
    colour = "secondaryLabelColor" if busy else "systemRedColor"
    return {"update": {"relayout": True, "ids": {
        "message": {"text": text, "colour": colour}, "save": {"enabled": not busy},
    }}}


def component(described: dict, form: dict) -> dict:
    kind, key = described["kind"], described["key"]
    if kind == "choice":
        parent = next((f for f in form["fields"] if f["key"] == described["parent"]), None)
        picker = {
            "id": key, "type": "picker", "selected": described["value"],
            "items": offered(described, parent["value"] if parent else ""),
        }
        if any(f.get("parent") == key for f in form["fields"]):
            picker["events"] = [
                script_event("changed", "form-options", key, "{value:self.selected.value}")
            ]
        return picker
    if kind == "multiline":
        return {
            "id": key, "type": "textarea", "text": described["value"], "editable": True,
            "bordertype": "solid", "textinsets": {"horizontal": 4, "vertical": 6},
            "constraints": {"size": {"height": 130}},
        }
    return {
        "id": key, "type": "textfield", "text": described["value"],
        "placeholder": described["hint"],
        "events": [{"triggers": "actioned", "action": save_actions(form)}],
    }


def form_show(description: str) -> dict:
    """Add the fields to the empty window."""
    form = json.loads(description)
    rows = []
    for number, described in enumerate(form["fields"]):
        star = " *" if described.get("required") else ""
        top = described["kind"] == "multiline"
        rows += [
            {"type": "label", "text": described["label"] + star,
             "constraints": {"position": "topright" if top else "right"}},
            {**component(described, form), "focus": number == 0},
        ]
    return {
        "insert": {"ids": {"fields": rows}},
        "update": {"relayout": True, "ids": {
            "title": {"text": form["title"]},
            "message": {"text": form["message"]},
            "save": {"hidden": not rows, "events": [
                {"triggers": "actioned", "action": save_actions(form)}
            ]},
        }},
    }


def form_options(description: str, key: str, value: str) -> dict:
    """A choice changed, so update the choices that depend on it."""
    form = json.loads(description)
    children = {}
    for described in form["fields"]:
        if described.get("parent") == key:
            items = offered(described, value)
            children[described["key"]] = {"items": items, "selected": items[0]["value"]}
    return {"update": {"ids": children}}


def form_save(description: str, *texts: str) -> dict:
    """Save and close the form, or keep it open and show the error."""
    described = json.loads(description)
    form, fields = FORMS[described["kind"]], described["fields"]
    try:
        values = {f["key"]: read_value(f, text) for f, text in zip(fields, texts)}
        post(form.path, {**values, **(source() if form.has_source else {})})
    except WorkflowError as error:
        return show_message(str(error))
    names = {f["key"]: display_value(f, values[f["key"]]) for f in fields}
    return {"finish": {
        "args": [form.summary.format(**names).strip()], "variables": {"title": form.done},
    }}


# --------------------------------------------------------------------- commands


def notification(title: str, text: str) -> dict:
    return {"alfredworkflow": {"arg": text, "variables": {"title": title}}}


def keep_on_clipboard(typed: str, save) -> None:
    """Run save and copy the typed text to the clipboard if it fails."""
    try:
        save()
    except WorkflowError as error:
        subprocess.run(
            ["/usr/bin/pbcopy"], input=typed, text=True, env={**os.environ, "LC_CTYPE": "UTF-8"}
        )
        raise WorkflowError(f"{str(error).rstrip('.')}. Your text is on the clipboard.") from error


def create_task(name: str) -> dict:
    keep_on_clipboard(
        name, lambda: post("tasks", {"area_id": areas()[0].id, "name": name, **source()})
    )
    return notification("Task created", name)


def create_note(content: str) -> dict:
    name = os.environ.get("noteName", "")
    keep_on_clipboard(content, lambda: post(
        "notes",
        {"notebook_id": notebooks()[0].id, "name": name, "content": content, **source()},
    ))
    return notification("Note created", name)


def list_habits() -> dict:
    """Alfred results for choosing a habit to track."""
    today = date.today()

    def tracking(habit: Entry, day: date, when: str) -> dict:
        return {
            "arg": habit.id,
            "subtitle": f"Track for {when}",
            "variables": {"habitName": habit.name, "performedOn": day.isoformat(), "when": when},
        }

    try:
        habits = require(listed_entries("habits", "habit"), "habit")
    except WorkflowError as error:
        return {"items": [{"title": "Cannot track habits", "subtitle": str(error), "valid": False}]}
    return {"items": [
        {
            "uid": habit.id,
            "title": habit.name,
            **tracking(habit, today, "today"),
            "mods": {"cmd": tracking(habit, today - timedelta(days=1), "yesterday")},
        }
        for habit in habits
    ]}


def track_habit(habit_id: str) -> dict:
    post(f"habits/{habit_id}/track", {"performed_on": os.environ["performedOn"]})
    return notification("Habit tracked", f"{os.environ['habitName']}, {os.environ['when']}")


COMMANDS = {
    "task": create_task,
    "note": create_note,
    "form": describe_form,
    "form-show": form_show,
    "form-options": form_options,
    "form-save": form_save,
    "habits": list_habits,
    "track-habit": track_habit,
}


def main() -> None:
    command, *arguments = sys.argv[1:]
    try:
        output = COMMANDS[command](*arguments)
    except WorkflowError as error:
        output = notification("Lunatask workflow failed", str(error))
    print(json.dumps(output))


if __name__ == "__main__":
    main()
