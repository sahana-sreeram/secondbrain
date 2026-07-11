from __future__ import annotations

import json
from datetime import datetime

from .db import Database
from .scheduler import Scheduler


class SecondBrain:
    def __init__(self, db_path: str):
        self.db = Database(db_path)
        self.scheduler = Scheduler(self.db)

    def _cached_mutation(self, request_id: str | None, operation: str) -> dict | None:
        if not request_id:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT operation,result_json FROM mutation_requests WHERE request_id=?",
                (request_id,),
            ).fetchone()
        if not row:
            return None
        if row["operation"] != operation:
            raise ValueError("Request ID was already used for a different operation")
        result = json.loads(row["result_json"])
        result["idempotent_replay"] = True
        return result

    def _store_mutation(self, request_id: str | None, operation: str, result: dict) -> dict:
        if request_id:
            with self.db.connect() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO mutation_requests (request_id,operation,result_json) VALUES (?,?,?)",
                    (request_id, operation, json.dumps(result, separators=(",", ":"))),
                )
        return result

    def add_task(self, request_id: str | None = None, **task) -> dict:
        cached = self._cached_mutation(request_id, "add_task")
        if cached:
            return cached
        fields = ["title", "duration_minutes", "deadline", "earliest_start", "priority", "energy", "work_type", "context", "min_block_minutes", "splittable"]
        values = {k: task[k] for k in fields if task.get(k) is not None}
        with self.db.connect() as conn:
            columns = ",".join(values)
            marks = ",".join("?" for _ in values)
            cur = conn.execute(f"INSERT INTO tasks ({columns}) VALUES ({marks})", tuple(values.values()))
            task_id = cur.lastrowid
        plan = self.scheduler.replan()
        return self._store_mutation(request_id, "add_task", {"task_id": task_id, "plan": plan})

    def add_goal(self, request_id: str | None = None, **goal) -> dict:
        cached = self._cached_mutation(request_id, "add_goal")
        if cached:
            return cached
        fields = ["title", "sessions_per_week", "session_minutes", "preferred_time", "priority", "energy", "acceptable_days"]
        values = {k: goal[k] for k in fields if goal.get(k) is not None}
        if isinstance(values.get("acceptable_days"), list):
            values["acceptable_days"] = json.dumps(values["acceptable_days"])
        with self.db.connect() as conn:
            columns = ",".join(values)
            marks = ",".join("?" for _ in values)
            cur = conn.execute(f"INSERT INTO goals ({columns}) VALUES ({marks})", tuple(values.values()))
            goal_id = cur.lastrowid
        plan = self.scheduler.replan()
        return self._store_mutation(request_id, "add_goal", {"goal_id": goal_id, "plan": plan})

    def add_event(self, *, title: str, starts_at: str, ends_at: str, external_id: str | None = None,
                  source: str = "manual", request_id: str | None = None) -> dict:
        cached = self._cached_mutation(request_id, "add_event")
        if cached:
            return cached
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO fixed_events (external_id,title,starts_at,ends_at,source) VALUES (?,?,?,?,?) ON CONFLICT(external_id) DO UPDATE SET title=excluded.title,starts_at=excluded.starts_at,ends_at=excluded.ends_at,source=excluded.source",
                (external_id, title, starts_at, ends_at, source),
            )
        return self._store_mutation(request_id, "add_event", self.scheduler.replan())

    def complete_task(self, task_id: int, request_id: str | None = None) -> dict:
        cached = self._cached_mutation(request_id, "complete_task")
        if cached:
            return cached
        with self.db.connect() as conn:
            conn.execute("UPDATE tasks SET status='done',updated_at=CURRENT_TIMESTAMP WHERE id=?", (task_id,))
            conn.execute("UPDATE schedule_blocks SET status='completed' WHERE task_id=? AND starts_at<=?", (task_id, datetime.now().isoformat()))
            conn.execute("DELETE FROM schedule_blocks WHERE task_id=? AND status='planned'", (task_id,))
        return self._store_mutation(request_id, "complete_task", self.scheduler.replan())

    def agenda(self, start: str, end: str) -> list[dict]:
        with self.db.connect() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM schedule_blocks WHERE starts_at>=? AND starts_at<? ORDER BY starts_at", (start, end)
            )]

    def record_model_usage(self, *, provider: str, model: str, input_tokens: int,
                           cached_input_tokens: int, output_tokens: int) -> dict:
        rates = {
            "gpt-5.4-mini": {"input": 0.75, "cached": 0.075, "output": 4.50},
        }
        rate = rates.get(model)
        if not rate:
            raise ValueError(f"No configured price for model: {model}")
        uncached = max(0, input_tokens - cached_input_tokens)
        cost = (uncached * rate["input"] + cached_input_tokens * rate["cached"] + output_tokens * rate["output"]) / 1_000_000
        micros = round(cost * 1_000_000)
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO model_usage (provider,model,input_tokens,cached_input_tokens,output_tokens,cost_micros) VALUES (?,?,?,?,?,?)",
                (provider, model, input_tokens, cached_input_tokens, output_tokens, micros),
            )
        return self.budget_status()

    def budget_status(self, hard_cap_usd: float = 9.0) -> dict:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(cost_micros),0) AS spent FROM model_usage WHERE date(occurred_at) >= date('now','start of month')"
            ).fetchone()
        spent = row["spent"] / 1_000_000
        return {"spent_usd": round(spent, 6), "hard_cap_usd": hard_cap_usd, "remaining_usd": round(max(0.0, hard_cap_usd - spent), 6), "allowed": spent < hard_cap_usd}
