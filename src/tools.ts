import type { SessionDepth, ToolDef } from "./types.js";
import { search as searchMemoryBridge, saveMemory } from "./integrations/sovereign-bridge.js";
import { checkWitnessGate } from "./integrations/witness-gate.js";

export class ToolRegistry {
  private tools = new Map<string, ToolDef>();

  register(tool: ToolDef): void { this.tools.set(tool.name, tool); }
  get(name: string): ToolDef | undefined { return this.tools.get(name); }
  list(): ToolDef[] { return Array.from(this.tools.values()); }

  forDepth(depth: SessionDepth): ToolDef[] {
    const all = this.list();
    if (depth === "shallow") return all.filter((t) => !t.name.startsWith("subagent") && t.name !== "execute_bash");
    return all;
  }
}

export const registry = new ToolRegistry();

async function defaultWitnessApproval(): Promise<boolean> {
  return (process.env.WITNESS_AUTO_APPROVE ?? "true").toLowerCase() === "true";
}

registry.register({
  name: "execute_bash",
  description: "Execute a bash command",
  input_schema: { type: "object", properties: { command: { type: "string" } }, required: ["command"] },
  execute: async (input, ctx) => {
    const memoryApi = process.env.SOVEREIGN_MEMORY_URL || "http://localhost:8765";
    const allowed = await checkWitnessGate("execute_bash", ctx.sessionId, `bash: ${input.command}`, memoryApi, defaultWitnessApproval);
    if (!allowed) return "Denied by witness gate";

    const { exec } = await import("child_process");
    return new Promise((resolve) => {
      exec(input.command, { cwd: ctx.workspaceDir, timeout: 30000 }, async (err, stdout, stderr) => {
        const out = err ? `Error: ${err.message}\n${stderr}` : stdout || "(no output)";
        try { await saveMemory(`Command: ${input.command}\nResult: ${out.slice(0, 2000)}`, undefined, 0.4, "event", "execute_bash"); } catch {}
        resolve(out);
      });
    });
  },
});

registry.register({
  name: "read_file",
  description: "Read a file from disk",
  input_schema: { type: "object", properties: { path: { type: "string" } }, required: ["path"] },
  execute: async (input, ctx) => {
    const { readFile } = await import("fs/promises");
    const { resolve } = await import("path");
    try {
      const content = await readFile(resolve(ctx.workspaceDir, input.path), "utf-8");
      return content.length > 10000 ? content.slice(0, 10000) + "\n...[truncated]" : content;
    } catch (e: any) {
      return `Error reading file: ${e.message}`;
    }
  },
});

registry.register({
  name: "write_file",
  description: "Write a file to disk",
  input_schema: { type: "object", properties: { path: { type: "string" }, content: { type: "string" } }, required: ["path", "content"] },
  execute: async (input, ctx) => {
    const { writeFile } = await import("fs/promises");
    const { resolve } = await import("path");
    await writeFile(resolve(ctx.workspaceDir, input.path), input.content);
    return `Written to ${input.path}`;
  },
});

registry.register({
  name: "search_memory",
  description: "Search agent memory for relevant information",
  input_schema: { type: "object", properties: { query: { type: "string" } }, required: ["query"] },
  execute: async (input) => {
    try {
      const results = await searchMemoryBridge(input.query);
      return JSON.stringify(results.slice(0, 5), null, 2);
    } catch (e: any) {
      return `Memory search failed: ${e.message}`;
    }
  },
});

registry.register({
  name: "spawn_subagent",
  description: "Spawn a deep subagent to handle a complex task",
  input_schema: { type: "object", properties: { task: { type: "string" } }, required: ["task"] },
  execute: async (input, ctx) => ctx.spawnSubagent(input.task),
});
