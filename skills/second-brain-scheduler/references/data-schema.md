# Data schema

The persistent SQLite database contains:

- `profile`: timezone, waking/schedulable hours, preferred work/deep-work windows, planning horizon, daily capacity, and scheduling days.
- `tasks`: finite work with duration, deadline, earliest start, priority, energy, work type, life context (`work`, `personal`, or `any`), split policy, and lifecycle status.
- `goals`: recurring sessions with weekly cadence, duration, preferred time, acceptable weekdays, and active state.
- `fixed_events`: read-only calendar commitments imported from external calendars.
- `schedule_blocks`: generated task and goal blocks. Only these may sync to the dedicated Second Brain calendar.

Datetime strings are ISO-8601 local wall-clock values. The deployment must set the profile timezone and the `TZ` environment consistently. Calendar adapters are responsible for converting provider timestamps into the profile timezone.
