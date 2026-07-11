# Scheduling policy

1. Preserve fixed events, elapsed blocks, and completed work.
2. Schedule recurring goal commitments before flexible tasks.
3. Schedule deadline-bearing tasks before undated tasks, then by descending priority.
4. Place deep work inside the configured deep-work window when capacity permits.
5. Respect all-life schedulable hours, earliest starts, deadlines, minimum block sizes, and maximum daily minutes.
6. Prefer work-context tasks during work windows and personal tasks outside them, but permit either elsewhere when urgency or capacity requires it.
7. Never overlap generated blocks with fixed or preserved blocks.
8. Place at most one session of the same goal per day.
9. Return every unplaced minute as an explicit capacity conflict.

The language model may interpret user intent and explain results. It must not bypass these constraints or fabricate schedule output.

The engine builds one slot-based availability grid per replan, marks fixed and preserved intervals once, and reserves cells as goals and tasks are placed. Identical inputs at the same planning time must return the same plan and plan version.
