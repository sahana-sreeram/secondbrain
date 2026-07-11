from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .db import Database


def build_morning_brief(db: Database, day: date | None = None) -> dict:
    profile = db.profile()
    timezone = ZoneInfo(profile["timezone"])
    day = day or datetime.now(timezone).date()
    start = datetime.combine(day, time.min, timezone)
    end = start + timedelta(days=1)
    with db.connect() as conn:
        schedule = [dict(row) for row in conn.execute(
            "SELECT title,starts_at,ends_at,block_type,status FROM schedule_blocks "
            "WHERE starts_at>=? AND starts_at<? ORDER BY starts_at",
            (start.isoformat(), end.isoformat()),
        )]
        fixed = [dict(row) for row in conn.execute(
            "SELECT title,starts_at,ends_at,source FROM fixed_events "
            "WHERE ends_at>? AND starts_at<? ORDER BY starts_at",
            (start.isoformat(), end.isoformat()),
        )]
        goals = [dict(row) for row in conn.execute(
            "SELECT title,priority FROM goals WHERE active=1 ORDER BY priority DESC,title"
        )]
        due = [dict(row) for row in conn.execute(
            "SELECT id,title,deadline,priority,status FROM tasks "
            "WHERE status NOT IN ('done','cancelled') AND deadline IS NOT NULL AND deadline<? "
            "ORDER BY deadline,priority DESC",
            (end.isoformat(),),
        )]
        active_tasks = [dict(row) for row in conn.execute(
            "SELECT id,title,duration_minutes,deadline,priority,status FROM tasks "
            "WHERE status NOT IN ('done','cancelled') ORDER BY priority DESC,deadline"
        )]
        planned_minutes = {
            row["task_id"]: row["minutes"]
            for row in conn.execute(
                "SELECT task_id,CAST(ROUND(SUM((julianday(ends_at)-julianday(starts_at))*1440)) AS INTEGER) AS minutes "
                "FROM schedule_blocks WHERE task_id IS NOT NULL AND status='planned' AND ends_at>? GROUP BY task_id",
                (start.isoformat(),),
            )
        }
    unscheduled = []
    for task in active_tasks:
        remaining = max(0, task["duration_minutes"] - planned_minutes.get(task["id"], 0))
        if remaining:
            unscheduled.append({**task, "remaining_minutes": remaining})
    total_minutes = sum(
        int((datetime.fromisoformat(item["ends_at"]) - datetime.fromisoformat(item["starts_at"])).total_seconds() // 60)
        for item in schedule
    )
    return {
        "date": day.isoformat(),
        "timezone": str(timezone),
        "fixed_events": fixed,
        "scheduled_blocks": schedule,
        "active_goals": goals,
        "due_or_overdue_tasks": due,
        "unscheduled_tasks": unscheduled,
        "scheduled_minutes": total_minutes,
        "capacity_warning": bool(unscheduled or any(item["status"] in {"waiting", "blocked"} for item in due)),
    }
