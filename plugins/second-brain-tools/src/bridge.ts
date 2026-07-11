import { execFile } from "node:child_process";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);

export interface BridgeConfig {
  pythonPath?: string;
  databasePath?: string;
  projectRoot?: string;
}

export function buildCommand(command: string, args: string[], config: BridgeConfig) {
  const pythonPath = config.pythonPath ?? "python3";
  const databasePath = config.databasePath ?? process.env.SECOND_BRAIN_DB ?? "data/second-brain.sqlite3";
  return {
    executable: pythonPath,
    args: ["-m", "secondbrain.cli", "--db", databasePath, command, ...args],
    options: {
      cwd: config.projectRoot,
      env: {
        ...process.env,
        ...(config.projectRoot
          ? { PYTHONPATH: [config.projectRoot, process.env.PYTHONPATH].filter(Boolean).join(":") }
          : {}),
      },
      maxBuffer: 2 * 1024 * 1024,
    },
  };
}

export async function runScheduler(command: string, args: string[], config: BridgeConfig) {
  const invocation = buildCommand(command, args, config);
  const { stdout } = await execFileAsync(invocation.executable, invocation.args, invocation.options);
  try {
    return JSON.parse(stdout);
  } catch (error) {
    throw new Error(`Scheduler returned invalid JSON: ${error instanceof Error ? error.message : String(error)}`);
  }
}

