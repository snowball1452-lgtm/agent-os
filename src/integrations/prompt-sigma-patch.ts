import type { MemorySearchResult } from "./sovereign-bridge.js";

let sigmaPatchApplied = false;

export function patchPromptWithSigma(): void {
  sigmaPatchApplied = true;
}

export function isPromptSigmaPatchApplied(): boolean {
  return sigmaPatchApplied;
}

export function formatMemoriesForPrompt(memories: MemorySearchResult[]): string {
  if (!memories.length) return "";
  const lines = memories.map((m) => {
    const confidence = m.sigma <= 0.5 ? "HIGH" : m.sigma <= 1.2 ? "MED" : "LOW";
    const integrity = m.verified ? "✓" : "⚠ UNVERIFIED";
    return `[${confidence} confidence, σ=${m.sigma}, ${integrity}] ${m.content}`;
  });
  return `\n## Retrieved Memories (uncertainty-aware)\n${lines.join("\n")}\n`;
}
