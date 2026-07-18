---
name: second-brain-scheduler
description: Capture personal tasks, recurring goals, fixed calendar events, completions, delays, and schedule-change requests; invoke the deterministic Second Brain scheduler after every mutation; and explain the resulting plan or capacity conflict. Use for requests to add, update, schedule, replan, complete, snooze, or review work and goals.
---

# Second Brain Scheduler

Use the typed `second_brain_*` tools for all schedule state. Do not invent, retain, or rearrange schedule blocks only in conversation memory. Use `scripts/second-brain` only for operator debugging when the typed tools are unavailable.

## Workflow

1. Translate the user's message into explicit task, goal, or fixed-event fields.
2. Ask one concise question only when a required value cannot be inferred safely. Duration is required for tasks; frequency and session duration are required for goals.
3. Convert relative dates to ISO local datetimes in the configured user timezone.
4. Call the appropriate typed tool: `second_brain_add_task`, `second_brain_add_goal`, `second_brain_add_fixed_event`, `second_brain_complete_task`, `second_brain_replan`, `second_brain_agenda`, `second_brain_sync_calendar`, or `second_brain_morning_brief`.
5. Treat the returned JSON as authoritative.
6. Report what was added, which blocks changed, and any unscheduled minutes.
7. Never claim work fits when the result includes `unscheduled` entries.

## Daily planning requests

When one message lists several activities for a day, use `second_brain_plan_day` rather than calling `second_brain_add_task` repeatedly.

1. Extract the complete activity list before mutating state.
2. Duration is required for every activity. If any are missing, ask one concise question listing all missing durations.
3. Infer ordinary priority, context, energy, work type, preferred time, and splittability when the user's wording supports it. Do not invent a fixed appointment time.
4. Submit the entire list in one `second_brain_plan_day` call.
5. Present the returned `timetable` chronologically and disclose every returned `unscheduled` item.
6. Do not run a second replan after `second_brain_plan_day`; the batch tool already replans once.

## Tool selection

- Use `second_brain_add_task` for finite work, including one-day extra practice or a deadline-bound commitment.
- Use `second_brain_plan_day` when the user lists multiple activities and wants a timetable for one day.
- Use `second_brain_add_goal` for recurring commitments with a weekly cadence.
- Use `second_brain_add_fixed_event` for immovable appointments or imported calendar events.
- Use `second_brain_complete_task` only after resolving the intended task to its numeric ID.
- Use `second_brain_replan` when constraints changed without another mutation tool already replanning.
- Use `second_brain_agenda` for schedule questions.
- Use `second_brain_sync_calendar` before calendar-sensitive schedule answers when the periodic sync may be stale.
- Use `second_brain_morning_brief` as the authoritative source for the daily brief. Never invent calendar items or claim unscheduled work fits.

## Operator fallback

```bash
scripts/second-brain add-task --title "Investor memo" --minutes 180 --deadline "2026-07-16T17:00:00" --priority 5 --energy high --work-type deep --context work
scripts/second-brain add-goal --title "Run" --sessions-per-week 3 --session-minutes 45 --preferred-time morning
scripts/second-brain add-event --title "Dentist" --starts-at "2026-07-14T14:00:00" --ends-at "2026-07-14T15:00:00" --external-id "calendar-id"
scripts/second-brain complete-task 12
scripts/second-brain replan
scripts/second-brain agenda --start "2026-07-14T00:00:00" --end "2026-07-15T00:00:00"
```

Set `SECOND_BRAIN_DB` to the persistent database path. Read `references/data-schema.md` when mapping integrations. Read `references/scheduling-policy.md` when explaining or modifying planning behavior. Never interpolate user text into a shell string; the fallback script must receive separately quoted arguments.

## Guardrails

- Write generated blocks only to the dedicated Second Brain calendar.
- Treat all other calendars as read-only fixed events.
- Preserve elapsed and completed blocks.
- Treat waking/schedulable hours as the hard boundary. Treat work hours only as a preference for work-context tasks, never as a boundary for the user's whole life.
- Replan after every state mutation.
- Ask before deleting a task or goal; prefer cancellation or deactivation.
- Surface overload explicitly with options, not false certainty.
