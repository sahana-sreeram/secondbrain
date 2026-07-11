export interface BridgeConfig {
    pythonPath?: string;
    databasePath?: string;
    projectRoot?: string;
}
export declare function buildCommand(command: string, args: string[], config: BridgeConfig): {
    executable: string;
    args: string[];
    options: {
        cwd: string | undefined;
        env: {
            PYTHONPATH?: string | undefined;
        };
        maxBuffer: number;
    };
};
export declare function runScheduler(command: string, args: string[], config: BridgeConfig): Promise<any>;
