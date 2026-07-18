from __future__ import annotations

import json
import math
import hashlib
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Iterable
from zoneinfo import ZoneInfo

from .db import Database


@dataclass(frozen=True)
class Interval:
    start: datetime
    end: datetime

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


def parse_dt(value: str | None, timezone: ZoneInfo) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone)
    return parsed.astimezone(timezone)


def at(day: date, hhmm: str, timezone: ZoneInfo) -> datetime:
    return datetime.combine(day, time.fromisoformat(hhmm), tzinfo=timezone)


def overlaps(a: Interval, b: Interval) -> bool:
    return a.start < b.end and b.start < a.end


class AvailabilityGrid:
    """A compact slot map built once per replan and updated as work is placed."""

    def __init__(self, profile: dict, now: datetime, horizon: datetime, occupied: Iterable[Interval]):
        self.profile = profile
        self.now = now
        self.horizon = horizon
        self.slot_minutes = profile["slot_minutes"]
        self.timezone = ZoneInfo(profile["timezone"])
        self.days: dict[date, list[bool]] = {}
        day = now.date()
        while at(day, profile["schedule_start"], self.timezone) < horizon:
            start = at(day, profile["schedule_start"], self.timezone)
            end = min(at(day, profile["schedule_end"], self.timezone), horizon)
            count = max(0, int((end - start).total_seconds() // 60) // self.slot_minutes)
            self.days[day] = [False] * count
            day += timedelta(days=1)
        for interval in occupied:
            self.reserve(interval)

    def day_start(self, day: date) -> datetime:
        return at(day, self.profile["schedule_start"], self.timezone)

    def reserve(self, interval: Interval) -> None:
        """Mark every grid slot touched by an interval as occupied."""
        day = interval.start.date()
        while day <= interval.end.date():
            slots = self.days.get(day)
            if slots is not None:
                start = self.day_start(day)
                for index in range(len(slots)):
                    cell = Interval(start + timedelta(minutes=index * self.slot_minutes), start + timedelta(minutes=(index + 1) * self.slot_minutes))
                    if overlaps(cell, interval):
                        slots[index] = True
            day += timedelta(days=1)

    def is_free(self, day: date, start_index: int, slot_count: int) -> bool:
        slots = self.days.get(day, [])
        return start_index >= 0 and start_index + slot_count <= len(slots) and not any(slots[start_index:start_index + slot_count])

    def interval(self, day: date, start_index: int, slot_count: int) -> Interval:
        start = self.day_start(day) + timedelta(minutes=start_index * self.slot_minutes)
        return Interval(start, start + timedelta(minutes=slot_count * self.slot_minutes))


class Scheduler:
    """Greedy, reproducible scheduler with hard conflict and capacity constraints."""

    def __init__(self, db: Database):
        self.db = db

    def replan(self, now: datetime | None = None) -> dict:
        profile = self.db.profile()
        timezone = ZoneInfo(profile["timezone"])
        if now is None:
            now = datetime.now(timezone)
        elif now.tzinfo is None:
            now = now.replace(tzinfo=timezone)
        else:
            now = now.astimezone(timezone)
        now = now.replace(second=0, microsecond=0)
        horizon = now + timedelta(days=profile["planning_days"])
        with self.db.connect() as conn:
            preserved = [
                Interval(parse_dt(r["starts_at"], timezone), parse_dt(r["ends_at"], timezone))
                for r in conn.execute(
                    "SELECT starts_at, ends_at FROM schedule_blocks WHERE status='completed' AND ends_at>?",
                    (now.isoformat(),),
                )
            ]
            fixed = [
                Interval(parse_dt(r["starts_at"], timezone), parse_dt(r["ends_at"], timezone))
                for r in conn.execute(
                    "SELECT starts_at, ends_at FROM fixed_events WHERE ends_at>? AND starts_at<?",
                    (now.isoformat(), horizon.isoformat()),
                )
            ]
            conn.execute("DELETE FROM schedule_blocks WHERE status='planned' AND starts_at>=?", (now.isoformat(),))
            goals = [dict(r) for r in conn.execute("SELECT * FROM goals WHERE active=1 ORDER BY priority DESC, id")]
            tasks = [dict(r) for r in conn.execute(
                "SELECT * FROM tasks WHERE status IN ('todo','scheduled','in_progress') ORDER BY CASE WHEN deadline IS NULL THEN 1 ELSE 0 END, deadline, priority DESC, created_at"
            )]

            occupied = fixed + preserved
            grid = AvailabilityGrid(profile, now, horizon, occupied)
            blocks: list[dict] = []
            daily_load: dict[date, int] = {}

            for goal in goals:
                acceptable = set(json.loads(goal["acceptable_days"]))
                placed_days: set[date] = set()
                for _ in range(goal["sessions_per_week"] * math.ceil(profile["planning_days"] / 7)):
                    slot = self._find_slot(
                        duration=goal["session_minutes"], now=now, horizon=horizon,
                        grid=grid, daily_load=daily_load, profile=profile,
                        acceptable_days=acceptable, preferred_time=goal["preferred_time"],
                        work_type="deep" if goal["energy"] == "high" else "shallow",
                        context="personal",
                        excluded_days=placed_days,
                    )
                    if not slot:
                        break
                    placed_days.add(slot.start.date())
                    self._append(blocks, grid, daily_load, slot, "goal", goal)

            unscheduled: list[dict] = []
            for task in tasks:
                remaining = task["duration_minutes"]
                deadline = parse_dt(task["deadline"], timezone) or horizon
                task_horizon = min(deadline, horizon)
                earliest = max(now, parse_dt(task["earliest_start"], timezone) or now)
                task_blocks: list[Interval] = []
                while remaining > 0:
                    if task["splittable"]:
                        duration = min(remaining, max(task["min_block_minutes"], 90 if task["work_type"] == "deep" else 60))
                    else:
                        duration = remaining
                    slot = self._find_slot(
                        duration=duration, now=earliest, horizon=task_horizon,
                        grid=grid, daily_load=daily_load, profile=profile,
                        acceptable_days=set(profile["schedule_days"]), preferred_time=task["preferred_time"],
                        work_type=task["work_type"], context=task["context"], excluded_days=set(),
                    )
                    if not slot and task["splittable"] and duration > task["min_block_minutes"]:
                        duration = min(remaining, task["min_block_minutes"])
                        slot = self._find_slot(
                            duration=duration, now=earliest, horizon=task_horizon,
                            grid=grid, daily_load=daily_load, profile=profile,
                            acceptable_days=set(profile["schedule_days"]), preferred_time=task["preferred_time"],
                            work_type=task["work_type"], context=task["context"], excluded_days=set(),
                        )
                    if not slot:
                        break
                    task_blocks.append(slot)
                    self._append(blocks, grid, daily_load, slot, "task", task)
                    remaining -= slot.minutes
                if remaining:
                    unscheduled.append({"id": task["id"], "title": task["title"], "remaining_minutes": remaining, "deadline": task["deadline"]})
                elif task_blocks:
                    conn.execute("UPDATE tasks SET status='scheduled', updated_at=CURRENT_TIMESTAMP WHERE id=?", (task["id"],))

            version_input = json.dumps({"now": now.isoformat(), "scheduled": blocks, "unscheduled": unscheduled}, sort_keys=True, separators=(",", ":"))
            version = hashlib.sha256(version_input.encode()).hexdigest()[:16]
            for block in blocks:
                block["plan_version"] = version
            conn.executemany(
                "INSERT INTO schedule_blocks (task_id,goal_id,title,starts_at,ends_at,block_type,plan_version) VALUES (?,?,?,?,?,?,?)",
                [(b.get("task_id"), b.get("goal_id"), b["title"], b["starts_at"], b["ends_at"], b["block_type"], version) for b in blocks],
            )

        return {"plan_version": version, "scheduled": blocks, "unscheduled": unscheduled}

    def _find_slot(self, *, duration: int, now: datetime, horizon: datetime,
                   grid: AvailabilityGrid, daily_load: dict[date, int], profile: dict,
                   acceptable_days: set[int], preferred_time: str, work_type: str,
                   context: str = "personal",
                   excluded_days: set[date]) -> Interval | None:
        slot_minutes = grid.slot_minutes
        duration = math.ceil(duration / slot_minutes) * slot_minutes
        day = now.date()
        candidates: list[tuple[int, Interval]] = []
        while at(day, profile["schedule_start"], grid.timezone) < horizon:
            if day.weekday() not in acceptable_days or day in excluded_days:
                day += timedelta(days=1)
                continue
            day_start = grid.day_start(day)
            earliest = max(day_start, now)
            start_index = max(0, math.ceil((earliest - day_start).total_seconds() / 60 / slot_minutes))
            slot_count = duration // slot_minutes
            for index in range(start_index, len(grid.days.get(day, [])) - slot_count + 1):
                if daily_load.get(day, 0) + duration <= profile["max_daily_minutes"] and grid.is_free(day, index, slot_count):
                    candidate = grid.interval(day, index, slot_count)
                    score = self._score(candidate, profile, preferred_time, work_type, context, now.date())
                    candidates.append((score, candidate))
            day += timedelta(days=1)
        return min(candidates, key=lambda item: (item[0], item[1].start))[1] if candidates else None

    @staticmethod
    def _score(slot: Interval, profile: dict, preferred_time: str, work_type: str, context: str, planning_date: date) -> int:
        score = (slot.start.date() - planning_date).days * 10
        hour = slot.start.hour
        if preferred_time == "morning" and hour >= 12: score += 30
        if preferred_time == "afternoon" and not 12 <= hour < 17: score += 30
        if preferred_time == "evening" and hour < 17: score += 30
        deep_start = time.fromisoformat(profile["deep_work_start"])
        deep_end = time.fromisoformat(profile["deep_work_end"])
        if work_type == "deep" and not (deep_start <= slot.start.time() and slot.end.time() <= deep_end): score += 40
        work_start = time.fromisoformat(profile["work_start"])
        work_end = time.fromisoformat(profile["work_end"])
        inside_work = slot.start.weekday() in profile["work_days"] and work_start <= slot.start.time() and slot.end.time() <= work_end
        if context == "work" and not inside_work: score += 50
        if context == "personal" and inside_work: score += 15
        return score

    @staticmethod
    def _append(blocks: list[dict], grid: AvailabilityGrid, daily_load: dict[date, int],
                slot: Interval, kind: str, item: dict) -> None:
        grid.reserve(slot)
        daily_load[slot.start.date()] = daily_load.get(slot.start.date(), 0) + slot.minutes
        blocks.append({
            f"{kind}_id": item["id"], "title": item["title"],
            "starts_at": slot.start.isoformat(), "ends_at": slot.end.isoformat(),
            "block_type": kind,
        })
