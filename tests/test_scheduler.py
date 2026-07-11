from datetime import datetime, timedelta
from time import perf_counter

from secondbrain.db import Database
from secondbrain.scheduler import Scheduler
from secondbrain.service import SecondBrain


def test_task_avoids_fixed_event_and_splits(tmp_path):
    brain = SecondBrain(str(tmp_path / "brain.sqlite3"))
    brain.add_event(
        title="Meeting",
        starts_at="2026-07-13T09:00:00",
        ends_at="2026-07-13T10:00:00",
        external_id="meeting-1",
    )
    with brain.db.connect() as conn:
        conn.execute(
            "INSERT INTO tasks (title,duration_minutes,deadline,priority,energy,work_type) VALUES (?,?,?,?,?,?)",
            ("Write memo", 180, "2026-07-14T17:00:00", 5, "high", "deep"),
        )
    plan = brain.scheduler.replan(datetime.fromisoformat("2026-07-13T08:00:00"))
    blocks = [b for b in plan["scheduled"] if b["block_type"] == "task"]
    assert sum((datetime.fromisoformat(b["ends_at"]) - datetime.fromisoformat(b["starts_at"])).seconds // 60 for b in blocks) == 180
    assert all(not (b["starts_at"] < "2026-07-13T10:00:00" and b["ends_at"] > "2026-07-13T09:00:00") for b in blocks)
    assert plan["unscheduled"] == []


def test_reports_impossible_workload(tmp_path):
    db = Database(tmp_path / "brain.sqlite3")
    with db.connect() as conn:
        conn.execute("UPDATE profile SET max_daily_minutes=60, schedule_start='09:00', schedule_end='10:00', planning_days=1 WHERE id=1")
        conn.execute(
            "INSERT INTO tasks (title,duration_minutes,deadline,min_block_minutes) VALUES (?,?,?,?)",
            ("Impossible task", 180, "2026-07-13T10:00:00", 30),
        )
    plan = Scheduler(db).replan(datetime.fromisoformat("2026-07-13T08:00:00"))
    assert plan["unscheduled"][0]["remaining_minutes"] == 120


def test_goal_and_task_do_not_overlap(tmp_path):
    db = Database(tmp_path / "brain.sqlite3")
    with db.connect() as conn:
        conn.execute("UPDATE profile SET planning_days=2 WHERE id=1")
        conn.execute("INSERT INTO goals (title,sessions_per_week,session_minutes,preferred_time) VALUES ('Run',1,60,'morning')")
        conn.execute("INSERT INTO tasks (title,duration_minutes,deadline) VALUES ('Admin',60,'2026-07-14T17:00:00')")
    plan = Scheduler(db).replan(datetime.fromisoformat("2026-07-13T08:00:00"))
    intervals = [(datetime.fromisoformat(b["starts_at"]), datetime.fromisoformat(b["ends_at"])) for b in plan["scheduled"]]
    for index, current in enumerate(intervals):
        for other in intervals[index + 1:]:
            assert current[0] >= other[1] or other[0] >= current[1]


def test_personal_task_can_schedule_on_weekend_outside_work_hours(tmp_path):
    db = Database(tmp_path / "brain.sqlite3")
    with db.connect() as conn:
        conn.execute("UPDATE profile SET planning_days=1, schedule_start='07:00', schedule_end='22:00' WHERE id=1")
        conn.execute(
            "INSERT INTO tasks (title,duration_minutes,deadline,context) VALUES (?,?,?,?)",
            ("Practice violin", 120, "2026-07-11T22:00:00", "personal"),
        )
    plan = Scheduler(db).replan(datetime.fromisoformat("2026-07-11T12:00:00"))
    blocks = [b for b in plan["scheduled"] if b["title"] == "Practice violin"]
    assert blocks
    assert sum((datetime.fromisoformat(b["ends_at"]) - datetime.fromisoformat(b["starts_at"])).seconds // 60 for b in blocks) == 120
    assert all(datetime.fromisoformat(b["starts_at"]).weekday() == 5 for b in blocks)


def test_timezone_aware_task_dates_schedule_without_mixing_datetime_types(tmp_path):
    db = Database(tmp_path / "brain.sqlite3")
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO tasks (title,duration_minutes,earliest_start,deadline,priority,context) VALUES (?,?,?,?,?,?)",
            (
                "Practice violin",
                30,
                "2026-07-12T09:00:00-04:00",
                "2026-07-12T20:00:00-04:00",
                5,
                "personal",
            ),
        )
    plan = Scheduler(db).replan(datetime.fromisoformat("2026-07-12T08:00:00-04:00"))
    block = next(item for item in plan["scheduled"] if item["title"] == "Practice violin")
    assert block["starts_at"] >= "2026-07-12T09:00:00-04:00"
    assert block["ends_at"] <= "2026-07-12T20:00:00-04:00"


def test_identical_inputs_produce_identical_plan_version(tmp_path):
    db = Database(tmp_path / "brain.sqlite3")
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO tasks (title,duration_minutes,deadline,context) VALUES (?,?,?,?)",
            ("Deterministic task", 60, "2026-07-14T17:00:00", "work"),
        )
    scheduler = Scheduler(db)
    now = datetime.fromisoformat("2026-07-13T08:00:00")
    first = scheduler.replan(now)
    second = scheduler.replan(now)
    assert first == second


def test_replans_one_hundred_tasks_under_half_a_second(tmp_path):
    db = Database(tmp_path / "brain.sqlite3")
    now = datetime.fromisoformat("2026-07-13T07:00:00")
    with db.connect() as conn:
        conn.execute("UPDATE profile SET planning_days=14, max_daily_minutes=720 WHERE id=1")
        rows = [
            (
                f"Task {index}",
                30 + (index % 4) * 30,
                (now + timedelta(days=1 + index % 13)).replace(hour=21).isoformat(),
                1 + index % 5,
                "deep" if index % 4 == 0 else "shallow",
                "work" if index % 2 == 0 else "personal",
            )
            for index in range(100)
        ]
        conn.executemany(
            "INSERT INTO tasks (title,duration_minutes,deadline,priority,work_type,context) VALUES (?,?,?,?,?,?)",
            rows,
        )
    started = perf_counter()
    Scheduler(db).replan(now)
    elapsed = perf_counter() - started
    assert elapsed < 0.5


def test_gpt_mini_usage_is_recorded_against_monthly_cap(tmp_path):
    brain = SecondBrain(str(tmp_path / "brain.sqlite3"))
    status = brain.record_model_usage(
        provider="openai", model="gpt-5.4-mini",
        input_tokens=1_000_000, cached_input_tokens=0, output_tokens=1_000_000,
    )
    assert status["spent_usd"] == 5.25
    assert status["remaining_usd"] == 3.75
    assert status["allowed"] is True
    status = brain.record_model_usage(
        provider="openai", model="gpt-5.4-mini",
        input_tokens=1_000_000, cached_input_tokens=0, output_tokens=1_000_000,
    )
    assert status["spent_usd"] == 10.5
    assert status["remaining_usd"] == 0
    assert status["allowed"] is False


def test_retried_task_mutation_returns_original_result_without_duplicate(tmp_path):
    brain = SecondBrain(str(tmp_path / "brain.sqlite3"))
    request_id = "telegram:default:123:456:0:second_brain_add_task"
    first = brain.add_task(
        request_id=request_id,
        title="Practice violin",
        duration_minutes=60,
        deadline="2026-07-14T20:00:00-04:00",
    )
    second = brain.add_task(
        request_id=request_id,
        title="Violin practice with different model wording",
        duration_minutes=90,
        deadline="2026-07-14T21:00:00-04:00",
    )
    with brain.db.connect() as conn:
        task_count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    assert task_count == 1
    assert second["task_id"] == first["task_id"]
    assert second["idempotent_replay"] is True
