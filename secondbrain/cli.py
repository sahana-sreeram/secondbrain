from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta

from .brief import build_morning_brief
from .google_calendar import GoogleCalendarClient, GoogleCalendarConfig, GoogleCalendarError, GoogleCalendarSync
from .service import SecondBrain


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="second-brain")
    p.add_argument("--db", default=os.environ.get("SECOND_BRAIN_DB", "data/second-brain.sqlite3"))
    sub = p.add_subparsers(dest="command", required=True)

    task = sub.add_parser("add-task")
    task.add_argument("--title", required=True)
    task.add_argument("--minutes", type=int, required=True, dest="duration_minutes")
    task.add_argument("--deadline")
    task.add_argument("--earliest-start")
    task.add_argument("--priority", type=int, choices=range(1, 6), default=3)
    task.add_argument("--energy", choices=["low", "medium", "high"], default="medium")
    task.add_argument("--work-type", choices=["deep", "shallow", "passive"], default="shallow")
    task.add_argument("--context", choices=["work", "personal", "any"], default="personal")
    task.add_argument("--preferred-time", choices=["morning", "afternoon", "evening", "any"], default="any")
    task.add_argument("--min-block-minutes", type=int, default=30)
    task.add_argument("--not-splittable", action="store_false", dest="splittable")
    task.add_argument("--request-id")

    goal = sub.add_parser("add-goal")
    goal.add_argument("--title", required=True)
    goal.add_argument("--sessions-per-week", type=int, required=True)
    goal.add_argument("--session-minutes", type=int, required=True)
    goal.add_argument("--preferred-time", choices=["morning", "afternoon", "evening", "any"], default="any")
    goal.add_argument("--priority", type=int, choices=range(1, 6), default=3)
    goal.add_argument("--energy", choices=["low", "medium", "high"], default="medium")
    goal.add_argument("--request-id")

    event = sub.add_parser("add-event")
    event.add_argument("--title", required=True)
    event.add_argument("--starts-at", required=True)
    event.add_argument("--ends-at", required=True)
    event.add_argument("--external-id")
    event.add_argument("--source", default="manual")
    event.add_argument("--request-id")

    replan = sub.add_parser("replan")
    replan.add_argument("--now")
    complete = sub.add_parser("complete-task")
    complete.add_argument("task_id", type=int)
    complete.add_argument("--request-id")
    agenda = sub.add_parser("agenda")
    agenda.add_argument("--start")
    agenda.add_argument("--end")
    usage = sub.add_parser("record-usage")
    usage.add_argument("--provider", required=True)
    usage.add_argument("--model", required=True)
    usage.add_argument("--input-tokens", type=int, required=True)
    usage.add_argument("--cached-input-tokens", type=int, default=0)
    usage.add_argument("--output-tokens", type=int, required=True)
    budget = sub.add_parser("budget-status")
    budget.add_argument("--hard-cap-usd", type=float, default=9.0)
    calendar = sub.add_parser("sync-calendar")
    calendar.add_argument("--now")
    brief = sub.add_parser("morning-brief")
    brief.add_argument("--date")
    day_plan = sub.add_parser("plan-day")
    day_plan.add_argument("--date", required=True, dest="day")
    day_plan.add_argument("--activities-json", required=True)
    day_plan.add_argument("--now")
    day_plan.add_argument("--request-id")
    return p


def main() -> None:
    args = parser().parse_args()
    brain = SecondBrain(args.db)
    data = vars(args)
    command = data.pop("command")
    data.pop("db")
    if command == "add-task":
        result = brain.add_task(**data)
    elif command == "add-goal":
        result = brain.add_goal(**data)
    elif command == "add-event":
        result = brain.add_event(**data)
    elif command == "complete-task":
        result = brain.complete_task(data["task_id"], data["request_id"])
    elif command == "replan":
        result = brain.scheduler.replan(datetime.fromisoformat(data["now"]) if data["now"] else None)
    elif command == "record-usage":
        result = brain.record_model_usage(**data)
    elif command == "budget-status":
        result = brain.budget_status(data["hard_cap_usd"])
    elif command == "sync-calendar":
        try:
            config = GoogleCalendarConfig.from_env()
            result = GoogleCalendarSync(brain.db, GoogleCalendarClient(config), config).sync(
                datetime.fromisoformat(data["now"]) if data["now"] else None
            )
        except GoogleCalendarError as error:
            result = {"ok": False, "error": str(error)}
    elif command == "morning-brief":
        result = build_morning_brief(
            brain.db,
            datetime.fromisoformat(data["date"]).date() if data["date"] else None,
        )
    elif command == "plan-day":
        result = brain.plan_day(
            day=data["day"],
            activities=json.loads(data["activities_json"]),
            now=data["now"],
            request_id=data["request_id"],
        )
    else:
        now = datetime.now()
        result = brain.agenda(data["start"] or now.isoformat(), data["end"] or (now + timedelta(days=1)).isoformat())
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
