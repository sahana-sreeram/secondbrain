from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from hashlib import sha256
from typing import Any
from zoneinfo import ZoneInfo

from .db import Database
from .scheduler import Scheduler


GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_CALENDAR_API = "https://www.googleapis.com/calendar/v3"


class GoogleCalendarError(RuntimeError):
    pass


@dataclass(frozen=True)
class GoogleCalendarConfig:
    client_id: str
    client_secret: str
    refresh_token: str
    read_calendar_ids: tuple[str, ...]
    write_calendar_id: str

    @classmethod
    def from_env(cls) -> "GoogleCalendarConfig":
        values = {
            "client_id": os.environ.get("GOOGLE_CLIENT_ID", ""),
            "client_secret": os.environ.get("GOOGLE_CLIENT_SECRET", ""),
            "refresh_token": os.environ.get("GOOGLE_REFRESH_TOKEN", ""),
            "write_calendar_id": os.environ.get("GOOGLE_WRITE_CALENDAR_ID", ""),
        }
        missing = [name for name, value in values.items() if not value]
        if missing:
            raise GoogleCalendarError(f"Missing Google Calendar configuration: {', '.join(missing)}")
        read_ids = tuple(
            item.strip()
            for item in os.environ.get("GOOGLE_READ_CALENDAR_IDS", "primary").split(",")
            if item.strip()
        )
        return cls(read_calendar_ids=read_ids, **values)


class GoogleCalendarClient:
    def __init__(self, config: GoogleCalendarConfig):
        self.config = config
        self._access_token: str | None = None

    def _token(self) -> str:
        if self._access_token:
            return self._access_token
        body = urllib.parse.urlencode({
            "client_id": self.config.client_id,
            "client_secret": self.config.client_secret,
            "refresh_token": self.config.refresh_token,
            "grant_type": "refresh_token",
        }).encode()
        request = urllib.request.Request(GOOGLE_TOKEN_URL, data=body, method="POST")
        request.add_header("Content-Type", "application/x-www-form-urlencoded")
        payload = self._request(request)
        token = payload.get("access_token")
        if not token:
            raise GoogleCalendarError("Google token response did not contain an access token")
        self._access_token = token
        return token

    def _request(self, request: urllib.request.Request) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise GoogleCalendarError(f"Google Calendar API returned HTTP {error.code}: {detail[:500]}") from error
        except urllib.error.URLError as error:
            raise GoogleCalendarError(f"Google Calendar network error: {error.reason}") from error

    def api(self, method: str, path: str, *, query: dict[str, Any] | None = None,
            body: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{GOOGLE_CALENDAR_API}{path}"
        if query:
            url += "?" + urllib.parse.urlencode(query, doseq=True)
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        request.add_header("Authorization", f"Bearer {self._token()}")
        if body is not None:
            request.add_header("Content-Type", "application/json")
        return self._request(request)

    def list_events(self, calendar_id: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page_token: str | None = None
        while True:
            query: dict[str, Any] = {
                "timeMin": start.isoformat(),
                "timeMax": end.isoformat(),
                "singleEvents": "true",
                "showDeleted": "false",
                "maxResults": 2500,
            }
            if page_token:
                query["pageToken"] = page_token
            payload = self.api("GET", f"/calendars/{urllib.parse.quote(calendar_id, safe='')}/events", query=query)
            items.extend(payload.get("items", []))
            page_token = payload.get("nextPageToken")
            if not page_token:
                return items

    def create_event(self, calendar_id: str, event: dict[str, Any]) -> dict[str, Any]:
        return self.api("POST", f"/calendars/{urllib.parse.quote(calendar_id, safe='')}/events", body=event)

    def update_event(self, calendar_id: str, event_id: str, event: dict[str, Any]) -> dict[str, Any]:
        return self.api(
            "PUT",
            f"/calendars/{urllib.parse.quote(calendar_id, safe='')}/events/{urllib.parse.quote(event_id, safe='')}",
            body=event,
        )

    def delete_event(self, calendar_id: str, event_id: str) -> None:
        self.api(
            "DELETE",
            f"/calendars/{urllib.parse.quote(calendar_id, safe='')}/events/{urllib.parse.quote(event_id, safe='')}",
        )


def _event_interval(event: dict[str, Any], timezone: ZoneInfo) -> tuple[datetime, datetime] | None:
    start_data = event.get("start", {})
    end_data = event.get("end", {})
    if start_data.get("dateTime") and end_data.get("dateTime"):
        start = datetime.fromisoformat(start_data["dateTime"].replace("Z", "+00:00")).astimezone(timezone)
        end = datetime.fromisoformat(end_data["dateTime"].replace("Z", "+00:00")).astimezone(timezone)
        return start, end
    if start_data.get("date") and end_data.get("date"):
        start_day = date.fromisoformat(start_data["date"])
        end_day = date.fromisoformat(end_data["date"])
        return datetime.combine(start_day, time.min, timezone), datetime.combine(end_day, time.min, timezone)
    return None


def _managed_event_id(block: dict[str, Any]) -> str:
    identity = ":".join([
        str(block.get("task_id") or ""),
        str(block.get("goal_id") or ""),
        block["starts_at"],
        block["ends_at"],
    ])
    return "sb" + sha256(identity.encode()).hexdigest()[:40]


class GoogleCalendarSync:
    def __init__(self, db: Database, client: GoogleCalendarClient, config: GoogleCalendarConfig):
        self.db = db
        self.client = client
        self.config = config

    def sync(self, now: datetime | None = None) -> dict[str, Any]:
        profile = self.db.profile()
        timezone = ZoneInfo(profile["timezone"])
        now = now or datetime.now(timezone)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone)
        else:
            now = now.astimezone(timezone)
        end = now + timedelta(days=profile["planning_days"])
        imported = self._import_busy(now, end, timezone)
        plan = Scheduler(self.db).replan(now)
        exported = self._export_plan(now, end, timezone)
        return {"imported_busy_events": imported, "plan": plan, "calendar": exported}

    def _import_busy(self, start: datetime, end: datetime, timezone: ZoneInfo) -> int:
        seen: set[str] = set()
        rows: list[tuple[str, str, str, str, str]] = []
        for calendar_id in self.config.read_calendar_ids:
            if calendar_id == self.config.write_calendar_id:
                continue
            for event in self.client.list_events(calendar_id, start, end):
                if event.get("status") == "cancelled" or event.get("transparency") == "transparent":
                    continue
                interval = _event_interval(event, timezone)
                if not interval:
                    continue
                external_id = f"gcal:{calendar_id}:{event['id']}"
                seen.add(external_id)
                rows.append((external_id, event.get("summary") or "Busy", interval[0].isoformat(), interval[1].isoformat(), "google_calendar"))
        with self.db.connect() as conn:
            existing = {
                row["external_id"]
                for row in conn.execute(
                    "SELECT external_id FROM fixed_events WHERE source='google_calendar' AND ends_at>? AND starts_at<?",
                    (start.isoformat(), end.isoformat()),
                )
            }
            stale = existing - seen
            if stale:
                conn.executemany("DELETE FROM fixed_events WHERE external_id=?", [(item,) for item in stale])
            conn.executemany(
                "INSERT INTO fixed_events (external_id,title,starts_at,ends_at,source) VALUES (?,?,?,?,?) "
                "ON CONFLICT(external_id) DO UPDATE SET title=excluded.title,starts_at=excluded.starts_at,ends_at=excluded.ends_at,source=excluded.source",
                rows,
            )
        return len(rows)

    def _export_plan(self, start: datetime, end: datetime, timezone: ZoneInfo) -> dict[str, int]:
        calendar_id = self.config.write_calendar_id
        remote = {
            event["id"]: event
            for event in self.client.list_events(calendar_id, start, end)
            if event.get("extendedProperties", {}).get("private", {}).get("secondBrainManaged") == "true"
        }
        with self.db.connect() as conn:
            blocks = [dict(row) for row in conn.execute(
                "SELECT * FROM schedule_blocks WHERE status='planned' AND starts_at>=? AND starts_at<? ORDER BY starts_at",
                (start.isoformat(), end.isoformat()),
            )]
        desired: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
        for block in blocks:
            event_id = _managed_event_id(block)
            body = {
                "id": event_id,
                "summary": block["title"],
                "description": "Managed by Second Brain. Edit the task through the assistant.",
                "start": {"dateTime": block["starts_at"], "timeZone": str(timezone)},
                "end": {"dateTime": block["ends_at"], "timeZone": str(timezone)},
                "extendedProperties": {"private": {
                    "secondBrainManaged": "true",
                    "secondBrainBlockType": block["block_type"],
                    "secondBrainItemId": str(block.get("task_id") or block.get("goal_id")),
                }},
            }
            desired[event_id] = (block, body)
        deleted = 0
        for event_id in remote.keys() - desired.keys():
            self.client.delete_event(calendar_id, event_id)
            deleted += 1
        created = 0
        updated = 0
        for event_id, (block, body) in desired.items():
            if event_id in remote:
                self.client.update_event(calendar_id, event_id, body)
                updated += 1
            else:
                self.client.create_event(calendar_id, body)
                created += 1
            with self.db.connect() as conn:
                conn.execute("UPDATE schedule_blocks SET calendar_event_id=? WHERE id=?", (event_id, block["id"]))
        return {"created": created, "updated": updated, "deleted": deleted}
