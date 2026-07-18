# Second Brain Scheduler

MVP status: local Docker deployment with Telegram chat, deterministic scheduling, SQLite persistence, retry-safe mutations, Google Calendar synchronization, and structured morning briefs.

A deterministic scheduling core designed to run behind OpenClaw and Telegram. Natural-language interpretation happens in OpenClaw; this package owns task/goal persistence, conflict checking, capacity limits, and replanning.

## Local quick start

Requires Python 3.11 or newer.

```bash
python3 -m secondbrain.cli --db data/second-brain.sqlite3 add-task \
  --title "Draft investor memo" --minutes 180 \
  --deadline "2026-07-16T17:00:00" --work-type deep --energy high
```

Every mutation returns the complete replacement plan as JSON. The OpenClaw skill is in `skills/second-brain-scheduler`.

## Current scope

- SQLite persistence
- Tasks, recurring goals, and fixed calendar events
- Automatic replanning after every mutation
- All-life schedulable hours, preferred work windows, deadline, daily-capacity, and conflict constraints
- Explicit reporting of work that cannot fit
- Precomputed availability-grid replanning (about 35 ms for 100 active tasks in the local benchmark)
- Reproducible plan versions for identical inputs and planning time
- Google Calendar busy-time import and managed-block reconciliation
- Structured morning brief data for Telegram delivery
- Atomic natural-language daily planning for multiple activities

## Daily timetable planning

A single Telegram message can describe a full day. OpenClaw collects any missing durations once, then sends one validated activity batch to the deterministic scheduler. The batch is inserted atomically, replanned once, protected against Telegram retries, and returned as a chronological timetable with explicit capacity conflicts.

Time preferences such as morning, afternoon, and evening affect placement without pretending they are fixed appointments. Hard earliest-start and deadline constraints remain available when the user supplies them.

Weather, news, expenses, and production deployment remain future integration layers.

## Google Calendar safety model

The calendar sync reads configured source calendars and imports opaque busy intervals into `fixed_events`. Transparent events do not block time. Generated schedule blocks are written only to a dedicated calendar configured by `GOOGLE_WRITE_CALENDAR_ID`.

Second Brain marks generated events with a private `secondBrainManaged=true` extended property. Reconciliation updates or deletes only marked events. It never modifies appointments from source calendars or unmarked events on the output calendar.

```bash
python3 -m secondbrain.cli --db data/second-brain.sqlite3 sync-calendar
python3 -m secondbrain.cli --db data/second-brain.sqlite3 morning-brief
```

Calendar OAuth settings are supplied through environment variables and must never be committed.

## Typed OpenClaw tools

`plugins/second-brain-tools` defines typed model-callable tools for task, goal, fixed-event, completion, replan, and agenda operations. Tool arguments are passed to Python with `execFile` as an argument array, never through a shell. The behavioral skill explains when to call these tools; the plugin validates their structure and invokes the deterministic engine.

The same plugin records GPT-5.4 mini token usage in SQLite after each model output and blocks new model runs after the configured monthly hard cap (9 USD by default). OpenAI's project budget should separately be set to 10 USD with alerts at 50%, 80%, and 100%.

## Deployment scaffold

The `deploy` directory contains a private-by-default Docker Compose blueprint for a Linux VPS. It builds the scheduler into the official OpenClaw image, persists gateway and scheduling state in named volumes, and binds the Control UI only to VPS loopback for SSH/Tailscale access.
