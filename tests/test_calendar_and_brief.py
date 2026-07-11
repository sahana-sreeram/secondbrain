from datetime import datetime
from zoneinfo import ZoneInfo

from secondbrain.brief import build_morning_brief
from secondbrain.db import Database
from secondbrain.google_calendar import GoogleCalendarConfig, GoogleCalendarSync


class FakeGoogleClient:
    def __init__(self):
        self.events = {
            "primary": [
                {
                    "id": "meeting-1",
                    "summary": "Team meeting",
                    "start": {"dateTime": "2026-07-13T09:00:00-04:00"},
                    "end": {"dateTime": "2026-07-13T10:00:00-04:00"},
                },
                {
                    "id": "focus-placeholder",
                    "summary": "Available",
                    "transparency": "transparent",
                    "start": {"dateTime": "2026-07-13T10:00:00-04:00"},
                    "end": {"dateTime": "2026-07-13T11:00:00-04:00"},
                },
            ],
            "second-brain-calendar": [],
        }
        self.created = []
        self.updated = []
        self.deleted = []

    def list_events(self, calendar_id, start, end):
        return list(self.events.get(calendar_id, []))

    def create_event(self, calendar_id, event):
        self.created.append((calendar_id, event))
        return event

    def update_event(self, calendar_id, event_id, event):
        self.updated.append((calendar_id, event_id, event))
        return event

    def delete_event(self, calendar_id, event_id):
        self.deleted.append((calendar_id, event_id))


def calendar_config():
    return GoogleCalendarConfig(
        client_id="client",
        client_secret="secret",
        refresh_token="refresh",
        read_calendar_ids=("primary",),
        write_calendar_id="second-brain-calendar",
    )


def test_calendar_sync_imports_busy_time_and_exports_generated_blocks(tmp_path):
    db = Database(tmp_path / "brain.sqlite3")
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO tasks (title,duration_minutes,deadline,priority) VALUES (?,?,?,?)",
            ("Write proposal", 60, "2026-07-13T17:00:00-04:00", 5),
        )
    client = FakeGoogleClient()
    result = GoogleCalendarSync(db, client, calendar_config()).sync(
        datetime(2026, 7, 13, 8, 0, tzinfo=ZoneInfo("America/New_York"))
    )
    with db.connect() as conn:
        fixed = [dict(row) for row in conn.execute("SELECT * FROM fixed_events")]
    assert [item["title"] for item in fixed] == ["Team meeting"]
    assert result["imported_busy_events"] == 1
    assert client.created
    assert all(
        event["extendedProperties"]["private"]["secondBrainManaged"] == "true"
        for _, event in client.created
    )
    assert all(
        block["ends_at"] <= "2026-07-13T09:00:00-04:00"
        or block["starts_at"] >= "2026-07-13T10:00:00-04:00"
        for block in result["plan"]["scheduled"]
    )


def test_calendar_sync_deletes_only_managed_stale_events(tmp_path):
    db = Database(tmp_path / "brain.sqlite3")
    client = FakeGoogleClient()
    client.events["second-brain-calendar"] = [
        {"id": "managed-old", "extendedProperties": {"private": {"secondBrainManaged": "true"}}},
        {"id": "personal-event", "extendedProperties": {"private": {}}},
    ]
    GoogleCalendarSync(db, client, calendar_config()).sync(
        datetime(2026, 7, 13, 8, 0, tzinfo=ZoneInfo("America/New_York"))
    )
    assert client.deleted == [("second-brain-calendar", "managed-old")]


def test_morning_brief_reports_schedule_goals_and_capacity(tmp_path):
    db = Database(tmp_path / "brain.sqlite3")
    with db.connect() as conn:
        conn.execute("INSERT INTO goals (title,sessions_per_week,session_minutes,priority) VALUES ('Run',3,30,4)")
        conn.execute(
            "INSERT INTO tasks (title,duration_minutes,deadline,priority,status) VALUES (?,?,?,?,?)",
            ("Urgent task", 60, "2026-07-13T12:00:00-04:00", 5, "blocked"),
        )
    brief = build_morning_brief(db, datetime.fromisoformat("2026-07-13T08:00:00-04:00").date())
    assert brief["active_goals"][0]["title"] == "Run"
    assert brief["due_or_overdue_tasks"][0]["title"] == "Urgent task"
    assert brief["capacity_warning"] is True
