from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    timezone TEXT NOT NULL DEFAULT 'America/New_York',
    schedule_start TEXT NOT NULL DEFAULT '07:00',
    schedule_end TEXT NOT NULL DEFAULT '22:00',
    schedule_days TEXT NOT NULL DEFAULT '[0,1,2,3,4,5,6]',
    work_start TEXT NOT NULL DEFAULT '09:00',
    work_end TEXT NOT NULL DEFAULT '18:00',
    deep_work_start TEXT NOT NULL DEFAULT '09:00',
    deep_work_end TEXT NOT NULL DEFAULT '11:30',
    planning_days INTEGER NOT NULL DEFAULT 14,
    slot_minutes INTEGER NOT NULL DEFAULT 30,
    max_daily_minutes INTEGER NOT NULL DEFAULT 420,
    buffer_percent INTEGER NOT NULL DEFAULT 15,
    work_days TEXT NOT NULL DEFAULT '[0,1,2,3,4]'
);

INSERT OR IGNORE INTO profile (id) VALUES (1);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0),
    deadline TEXT,
    earliest_start TEXT,
    priority INTEGER NOT NULL DEFAULT 3 CHECK (priority BETWEEN 1 AND 5),
    energy TEXT NOT NULL DEFAULT 'medium' CHECK (energy IN ('low','medium','high')),
    work_type TEXT NOT NULL DEFAULT 'shallow' CHECK (work_type IN ('deep','shallow','passive')),
    context TEXT NOT NULL DEFAULT 'personal' CHECK (context IN ('work','personal','any')),
    preferred_time TEXT NOT NULL DEFAULT 'any' CHECK (preferred_time IN ('morning','afternoon','evening','any')),
    min_block_minutes INTEGER NOT NULL DEFAULT 30,
    splittable INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'todo' CHECK (status IN ('todo','scheduled','in_progress','waiting','blocked','snoozed','done','cancelled')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    sessions_per_week INTEGER NOT NULL CHECK (sessions_per_week > 0),
    session_minutes INTEGER NOT NULL CHECK (session_minutes > 0),
    preferred_time TEXT NOT NULL DEFAULT 'any' CHECK (preferred_time IN ('morning','afternoon','evening','any')),
    priority INTEGER NOT NULL DEFAULT 3 CHECK (priority BETWEEN 1 AND 5),
    energy TEXT NOT NULL DEFAULT 'medium' CHECK (energy IN ('low','medium','high')),
    acceptable_days TEXT NOT NULL DEFAULT '[0,1,2,3,4,5,6]',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS fixed_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id TEXT UNIQUE,
    title TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'manual'
);

CREATE TABLE IF NOT EXISTS schedule_blocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER REFERENCES tasks(id) ON DELETE CASCADE,
    goal_id INTEGER REFERENCES goals(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    block_type TEXT NOT NULL CHECK (block_type IN ('task','goal')),
    status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned','completed','skipped')),
    calendar_event_id TEXT,
    plan_version TEXT NOT NULL,
    CHECK ((task_id IS NOT NULL) != (goal_id IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS idx_blocks_start ON schedule_blocks(starts_at);
CREATE INDEX IF NOT EXISTS idx_events_start ON fixed_events(starts_at);

CREATE TABLE IF NOT EXISTS model_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    cached_input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_micros INTEGER NOT NULL CHECK (cost_micros >= 0)
);

CREATE INDEX IF NOT EXISTS idx_model_usage_month ON model_usage(occurred_at);

CREATE TABLE IF NOT EXISTS mutation_requests (
    request_id TEXT PRIMARY KEY,
    operation TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            self._migrate(conn)

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        """Apply additive MVP migrations to databases created by earlier versions."""
        profile_columns = {row[1] for row in conn.execute("PRAGMA table_info(profile)")}
        for name, definition in {
            "schedule_start": "TEXT NOT NULL DEFAULT '07:00'",
            "schedule_end": "TEXT NOT NULL DEFAULT '22:00'",
            "schedule_days": "TEXT NOT NULL DEFAULT '[0,1,2,3,4,5,6]'",
        }.items():
            if name not in profile_columns:
                conn.execute(f"ALTER TABLE profile ADD COLUMN {name} {definition}")
        task_columns = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
        if "context" not in task_columns:
            conn.execute("ALTER TABLE tasks ADD COLUMN context TEXT NOT NULL DEFAULT 'personal' CHECK (context IN ('work','personal','any'))")
        if "preferred_time" not in task_columns:
            conn.execute("ALTER TABLE tasks ADD COLUMN preferred_time TEXT NOT NULL DEFAULT 'any' CHECK (preferred_time IN ('morning','afternoon','evening','any'))")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def profile(self) -> dict:
        with self.connect() as conn:
            row = dict(conn.execute("SELECT * FROM profile WHERE id=1").fetchone())
        row["work_days"] = json.loads(row["work_days"])
        row["schedule_days"] = json.loads(row["schedule_days"])
        return row
