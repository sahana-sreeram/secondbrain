import { Type } from "typebox";
import { defineToolPlugin } from "openclaw/plugin-sdk/tool-plugin";
import { runScheduler } from "./bridge.js";
const configSchema = Type.Object({
    pythonPath: Type.Optional(Type.String({ description: "Python executable; defaults to python3." })),
    databasePath: Type.Optional(Type.String({ description: "Persistent SQLite database path." })),
    projectRoot: Type.Optional(Type.String({ description: "Directory containing the secondbrain Python package." })),
    hardCapUsd: Type.Optional(Type.Number({ minimum: 1, maximum: 100, description: "Application-enforced monthly model budget; defaults to 9 USD." })),
});
const isoDateTime = Type.String({ description: "ISO-8601 local datetime, for example 2026-07-16T17:00:00." });
const requestId = Type.Optional(Type.String({ description: "Host-controlled retry key. Do not set this value yourself." }));
function option(args, flag, value) {
    if (value !== undefined && value !== null)
        args.push(flag, String(value));
}
const plugin = defineToolPlugin({
    id: "second-brain-tools",
    name: "Second Brain Tools",
    description: "Typed tools for deterministic personal task, goal, calendar, and schedule operations.",
    configSchema,
    tools: (tool) => [
        tool({
            name: "second_brain_add_task",
            label: "Add and Schedule Task",
            description: "Create a finite task and immediately replan the schedule. Ask for duration before calling when it is unknown.",
            parameters: Type.Object({
                title: Type.String({ minLength: 1 }),
                durationMinutes: Type.Integer({ minimum: 5, maximum: 1440 }),
                deadline: Type.Optional(isoDateTime),
                earliestStart: Type.Optional(isoDateTime),
                priority: Type.Optional(Type.Integer({ minimum: 1, maximum: 5 })),
                energy: Type.Optional(Type.Union([Type.Literal("low"), Type.Literal("medium"), Type.Literal("high")])),
                workType: Type.Optional(Type.Union([Type.Literal("deep"), Type.Literal("shallow"), Type.Literal("passive")])),
                context: Type.Optional(Type.Union([Type.Literal("work"), Type.Literal("personal"), Type.Literal("any")])),
                preferredTime: Type.Optional(Type.Union([Type.Literal("morning"), Type.Literal("afternoon"), Type.Literal("evening"), Type.Literal("any")])),
                minBlockMinutes: Type.Optional(Type.Integer({ minimum: 5, maximum: 1440 })),
                splittable: Type.Optional(Type.Boolean()),
                requestId,
            }, { additionalProperties: false }),
            async execute(params, config, context) {
                context.signal?.throwIfAborted();
                const args = ["--title", params.title, "--minutes", String(params.durationMinutes)];
                option(args, "--deadline", params.deadline);
                option(args, "--earliest-start", params.earliestStart);
                option(args, "--priority", params.priority);
                option(args, "--energy", params.energy);
                option(args, "--work-type", params.workType);
                option(args, "--context", params.context);
                option(args, "--preferred-time", params.preferredTime);
                option(args, "--min-block-minutes", params.minBlockMinutes);
                if (params.splittable === false)
                    args.push("--not-splittable");
                option(args, "--request-id", params.requestId);
                return runScheduler("add-task", args, config);
            },
        }),
        tool({
            name: "second_brain_plan_day",
            label: "Plan a Day",
            description: "Atomically add multiple activities and return one prioritized timetable for the requested local date. Before calling, collect every missing duration in one concise question. Call once for the complete batch, not once per activity.",
            parameters: Type.Object({
                date: Type.String({ description: "Local date in YYYY-MM-DD format." }),
                now: Type.Optional(isoDateTime),
                activities: Type.Array(Type.Object({
                    title: Type.String({ minLength: 1 }),
                    durationMinutes: Type.Integer({ minimum: 5, maximum: 1440 }),
                    earliestStart: Type.Optional(isoDateTime),
                    deadline: Type.Optional(isoDateTime),
                    priority: Type.Optional(Type.Integer({ minimum: 1, maximum: 5 })),
                    energy: Type.Optional(Type.Union([Type.Literal("low"), Type.Literal("medium"), Type.Literal("high")])),
                    workType: Type.Optional(Type.Union([Type.Literal("deep"), Type.Literal("shallow"), Type.Literal("passive")])),
                    context: Type.Optional(Type.Union([Type.Literal("work"), Type.Literal("personal"), Type.Literal("any")])),
                    preferredTime: Type.Optional(Type.Union([Type.Literal("morning"), Type.Literal("afternoon"), Type.Literal("evening"), Type.Literal("any")])),
                    minBlockMinutes: Type.Optional(Type.Integer({ minimum: 5, maximum: 1440 })),
                    splittable: Type.Optional(Type.Boolean()),
                }, { additionalProperties: false }), { minItems: 1, maxItems: 30 }),
                requestId,
            }, { additionalProperties: false }),
            execute: (params, config, context) => {
                context.signal?.throwIfAborted();
                const activities = params.activities.map((activity) => ({
                    title: activity.title,
                    duration_minutes: activity.durationMinutes,
                    earliest_start: activity.earliestStart,
                    deadline: activity.deadline,
                    priority: activity.priority,
                    energy: activity.energy,
                    work_type: activity.workType,
                    context: activity.context,
                    preferred_time: activity.preferredTime,
                    min_block_minutes: activity.minBlockMinutes,
                    splittable: activity.splittable,
                }));
                const args = ["--date", params.date, "--activities-json", JSON.stringify(activities)];
                option(args, "--now", params.now);
                option(args, "--request-id", params.requestId);
                return runScheduler("plan-day", args, config);
            },
        }),
        tool({
            name: "second_brain_add_goal",
            label: "Add Recurring Goal",
            description: "Create a recurring personal goal and immediately replan. Ask for weekly frequency and session duration when unknown.",
            parameters: Type.Object({
                title: Type.String({ minLength: 1 }),
                sessionsPerWeek: Type.Integer({ minimum: 1, maximum: 14 }),
                sessionMinutes: Type.Integer({ minimum: 5, maximum: 720 }),
                preferredTime: Type.Optional(Type.Union([Type.Literal("morning"), Type.Literal("afternoon"), Type.Literal("evening"), Type.Literal("any")])),
                priority: Type.Optional(Type.Integer({ minimum: 1, maximum: 5 })),
                energy: Type.Optional(Type.Union([Type.Literal("low"), Type.Literal("medium"), Type.Literal("high")])),
                requestId,
            }, { additionalProperties: false }),
            async execute(params, config, context) {
                context.signal?.throwIfAborted();
                const args = ["--title", params.title, "--sessions-per-week", String(params.sessionsPerWeek), "--session-minutes", String(params.sessionMinutes)];
                option(args, "--preferred-time", params.preferredTime);
                option(args, "--priority", params.priority);
                option(args, "--energy", params.energy);
                option(args, "--request-id", params.requestId);
                return runScheduler("add-goal", args, config);
            },
        }),
        tool({
            name: "second_brain_add_fixed_event",
            label: "Add Fixed Calendar Event",
            description: "Add or update an immovable calendar event and replan generated blocks around it.",
            parameters: Type.Object({
                title: Type.String({ minLength: 1 }),
                startsAt: isoDateTime,
                endsAt: isoDateTime,
                externalId: Type.Optional(Type.String()),
                source: Type.Optional(Type.String()),
                requestId,
            }, { additionalProperties: false }),
            async execute(params, config, context) {
                context.signal?.throwIfAborted();
                const args = ["--title", params.title, "--starts-at", params.startsAt, "--ends-at", params.endsAt];
                option(args, "--external-id", params.externalId);
                option(args, "--source", params.source);
                option(args, "--request-id", params.requestId);
                return runScheduler("add-event", args, config);
            },
        }),
        tool({
            name: "second_brain_complete_task",
            label: "Complete Task",
            description: "Mark a task complete, remove its remaining generated blocks, and replan the freed time.",
            parameters: Type.Object({ taskId: Type.Integer({ minimum: 1 }), requestId }, { additionalProperties: false }),
            execute: (params, config, context) => {
                context.signal?.throwIfAborted();
                const args = [String(params.taskId)];
                option(args, "--request-id", params.requestId);
                return runScheduler("complete-task", args, config);
            },
        }),
        tool({
            name: "second_brain_replan",
            label: "Replan Schedule",
            description: "Rebuild all replaceable future schedule blocks from current tasks, goals, and fixed events.",
            parameters: Type.Object({ now: Type.Optional(isoDateTime) }, { additionalProperties: false }),
            execute: (params, config, context) => {
                context.signal?.throwIfAborted();
                const args = [];
                option(args, "--now", params.now);
                return runScheduler("replan", args, config);
            },
        }),
        tool({
            name: "second_brain_agenda",
            label: "Read Agenda",
            description: "Read generated schedule blocks for an ISO-8601 interval.",
            parameters: Type.Object({ start: Type.Optional(isoDateTime), end: Type.Optional(isoDateTime) }, { additionalProperties: false }),
            execute: (params, config, context) => {
                context.signal?.throwIfAborted();
                const args = [];
                option(args, "--start", params.start);
                option(args, "--end", params.end);
                return runScheduler("agenda", args, config);
            },
        }),
        tool({
            name: "second_brain_sync_calendar",
            label: "Sync Google Calendar",
            description: "Import busy events, replan around them, and reconcile generated blocks to the dedicated Second Brain Google Calendar.",
            parameters: Type.Object({ now: Type.Optional(isoDateTime) }, { additionalProperties: false }),
            execute: (params, config, context) => {
                context.signal?.throwIfAborted();
                const args = [];
                option(args, "--now", params.now);
                return runScheduler("sync-calendar", args, config);
            },
        }),
        tool({
            name: "second_brain_morning_brief",
            label: "Build Morning Brief",
            description: "Return authoritative structured data for the day's fixed events, generated schedule, goals, deadlines, unscheduled work, and capacity warning.",
            parameters: Type.Object({ date: Type.Optional(Type.String({ description: "Local date in YYYY-MM-DD format." })) }, { additionalProperties: false }),
            execute: (params, config, context) => {
                context.signal?.throwIfAborted();
                const args = [];
                option(args, "--date", params.date);
                return runScheduler("morning-brief", args, config);
            },
        }),
    ],
});
const registerTools = plugin.register;
plugin.register = (api) => {
    registerTools(api);
    const config = (api.pluginConfig ?? {});
    const hardCap = config.hardCapUsd ?? 9;
    const requestByRun = new Map();
    const requestBySession = new Map();
    const mutationOrdinalByRun = new Map();
    const mutationTools = new Set([
        "second_brain_add_task",
        "second_brain_plan_day",
        "second_brain_add_goal",
        "second_brain_add_fixed_event",
        "second_brain_complete_task",
    ]);
    api.on("message_received", (event, context) => {
        if (!event.messageId)
            return;
        const sessionKey = event.sessionKey ?? context.sessionKey;
        const requestKey = [
            context.channelId,
            context.accountId ?? "default",
            event.senderId ?? context.senderId ?? "unknown",
            event.messageId,
        ].join(":");
        if (event.runId)
            requestByRun.set(event.runId, requestKey);
        if (sessionKey)
            requestBySession.set(sessionKey, requestKey);
    });
    api.on("before_agent_run", async (_event, context) => {
        if (context.runId && context.sessionKey && !requestByRun.has(context.runId)) {
            const requestKey = requestBySession.get(context.sessionKey);
            if (requestKey)
                requestByRun.set(context.runId, requestKey);
        }
        const status = await runScheduler("budget-status", ["--hard-cap-usd", String(hardCap)], config);
        if (!status.allowed) {
            return {
                outcome: "block",
                reason: "Monthly model budget exhausted",
                message: `Your $${hardCap.toFixed(2)} monthly AI budget has been reached. Model-backed conversations are paused until next month.`,
                category: "cost_limit",
            };
        }
    }, { priority: 100 });
    api.on("before_tool_call", (event, context) => {
        if (!mutationTools.has(event.toolName) || !context.runId)
            return;
        const requestKey = requestByRun.get(context.runId);
        if (!requestKey)
            return;
        const ordinal = mutationOrdinalByRun.get(context.runId) ?? 0;
        mutationOrdinalByRun.set(context.runId, ordinal + 1);
        return {
            params: {
                ...event.params,
                requestId: `${requestKey}:${ordinal}:${event.toolName}`,
            },
        };
    });
    api.on("agent_end", (_event, context) => {
        if (!context.runId)
            return;
        requestByRun.delete(context.runId);
        mutationOrdinalByRun.delete(context.runId);
    });
    api.on("llm_output", async (event) => {
        if (event.provider !== "openai" || event.model !== "gpt-5.4-mini" || !event.usage)
            return;
        await runScheduler("record-usage", [
            "--provider", event.provider,
            "--model", event.model,
            "--input-tokens", String(event.usage.input ?? 0),
            "--cached-input-tokens", String(event.usage.cacheRead ?? 0),
            "--output-tokens", String(event.usage.output ?? 0),
        ], config);
    });
};
export default plugin;
