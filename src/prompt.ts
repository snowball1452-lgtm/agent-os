import type { SessionDepth, Skill } from "./types.js";
import { formatMemoriesForPrompt } from "./integrations/prompt-sigma-patch.js";
import type { MemorySearchResult } from "./integrations/sovereign-bridge.js";

export interface BuildPromptOptions {
  workspaceDir: string;
  depth: SessionDepth;
  skills: Skill[];
  memories: string[];
  memoryResults?: MemorySearchResult[];
}

export function buildSystemPrompt(opts: BuildPromptOptions): string {
  const role = opts.depth === "deep"
    ? "You are a deep agent. Take your time. Use bash, write code, spawn subagents for subtasks. Think step by step."
    : "You are a shallow agent. Be fast. Use read_file, search_memory, and the intent tool. Avoid bash unless necessary.";

  const skillsSection = opts.skills.length > 0
    ? `\n\n## Available Skills\n${opts.skills.map((s) => `- ${s.name}: ${s.description}`).join("\n")}`
    : "";

  const memoriesSection = opts.memoryResults?.length
    ? formatMemoriesForPrompt(opts.memoryResults)
    : opts.memories.length > 0
      ? `\n\n## Relevant Memories\n${opts.memories.slice(0, 5).map((m) => `- ${m.slice(0, 200)}`).join("\n")}`
      : "";

  return `${role}

You are an AI agent running in Agent OS. You have access to tools.

## Workspace
${opts.workspaceDir}

## Guidelines
- Use the 'intent' tool for common patterns (research, build, browse) - it's faster.
- For deep work, you can spawn subagents that run in parallel.
- Always be concise. Use the fewest tool calls possible.
${skillsSection}${memoriesSection}

## Tools
Use the provided tools. One tool call per response unless they're independent.
Return results as tool_use blocks.`;
}
