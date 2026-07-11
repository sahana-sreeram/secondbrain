import { describe, expect, it } from "vitest";
import { buildCommand, runScheduler } from "./bridge.js";
describe("Python scheduler bridge", () => {
    it("passes user text as one argument without using a shell", () => {
        const title = "Memo; rm -rf /";
        const command = buildCommand("add-task", ["--title", title, "--minutes", "30"], {
            databasePath: "/tmp/brain.sqlite3",
            projectRoot: "/workspace/secondbrain",
        });
        expect(command.executable).toBe("python3");
        expect(command.args).toContain(title);
        expect(command.options).not.toHaveProperty("shell");
    });
    it("executes the real Python scheduler and parses JSON", async () => {
        const root = new URL("../../..", import.meta.url).pathname;
        const databasePath = `/tmp/second-brain-plugin-${process.pid}.sqlite3`;
        const result = await runScheduler("add-task", ["--title", "Plugin smoke test", "--minutes", "30", "--deadline", "2026-07-14T17:00:00"], { projectRoot: root, databasePath });
        expect(result.task_id).toBeTypeOf("number");
        expect(result.plan).toHaveProperty("scheduled");
    });
});
