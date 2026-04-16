import { createInterface } from "node:readline/promises";
import { stdin as input, stdout as output } from "node:process";
import { runInterruptibleLoop, createInterruptChannel } from "./interruptible-loop";
import { IntentEngine, registerIntentTool } from "./intent-engine";
import type { Session } from "./types";

const memory: string[] = [];
const engine = new IntentEngine();
registerIntentTool(engine);

async function main() {
  const rl = createInterface({ input, output });
  const prompt = await rl.question("Agent OS> ");
  const session: Session = {
    id: `session_${Date.now()}`,
    channel: "cli",
    peerId: "local",
    depth: "deep",
    messages: [{ role: "user", content: prompt, timestamp: Date.now() }],
    status: "idle",
    createdAt: Date.now(),
    lastActiveAt: Date.now(),
    metadata: {},
  };

  const interruptChannel = createInterruptChannel();
  await runInterruptibleLoop({
    session,
    model: process.env.ANTHROPIC_MODEL || "claude-sonnet-4-5",
    workspaceDir: process.cwd(),
    sendToChannel: async (text) => console.log(text),
    onStatusChange: () => {},
    onCheckpoint: () => {},
    searchMemory: (q) => memory.filter((m) => m.toLowerCase().includes(q.toLowerCase())).map((content) => ({ content })),
    saveMemory: (content) => memory.push(content),
    spawnSubagent: async (task) => `subagent placeholder: ${task}`,
    interruptChannel,
  });

  const last = session.messages.at(-1);
  console.log("\n--- Agent Output ---");
  console.log(typeof last?.content === "string" ? last.content : JSON.stringify(last?.content, null, 2));
  rl.close();
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
