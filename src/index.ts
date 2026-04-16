import { createInterface } from "node:readline/promises";
import { stdin as input, stdout as output } from "node:process";
import { Worker } from "node:worker_threads";
import { runInterruptibleLoop, createInterruptChannel } from "./interruptible-loop.js";
import { IntentEngine, registerIntentTool } from "./intent-engine.js";
import { isHealthy as sovereignHealthy } from "./integrations/sovereign-bridge.js";
import { patchPromptWithSigma } from "./integrations/prompt-sigma-patch.js";
import { initSwarmSignals, shutdownSwarmSignals } from "./integrations/swarm-signals.js";
import type { Session } from "./types.js";

const memory: string[] = [];
const engine = new IntentEngine();
registerIntentTool(engine);

async function bootstrap(): Promise<void> {
  const memoryUrl = process.env.SOVEREIGN_MEMORY_URL || "http://localhost:8765";

  const memOk = await sovereignHealthy();
  if (!memOk) {
    console.error(`[BOOT] Sovereign memory unreachable at ${memoryUrl}`);
    console.error("[BOOT] Start backend first: ./start-backend.sh");
    process.exit(1);
  }
  console.log("[BOOT] Sovereign memory connected");

  patchPromptWithSigma();
  console.log("[BOOT] Prompt sigma patch applied");

  try {
    await initSwarmSignals(process.env.NATS_URL || "nats://localhost:4222");
    console.log("[BOOT] Swarm signals connected");
  } catch (error) {
    console.warn("[BOOT] NATS unavailable — running without swarm signal bridge");
  }
}

async function runAgentMode() {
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

function spawnWorkerWithSelfHealing(workerId: string, workers: Map<string, Worker>) {
  const worker = new Worker(new URL("./worker.js", import.meta.url), {
    workerData: { workerId },
  });

  worker.on("message", (msg: any) => {
    console.log(`[Worker ${workerId}] ${msg?.type ?? "message"}`, msg?.taskId ?? "");
  });

  worker.on("error", (err) => {
    console.error(`[Worker ${workerId}] crashed: ${err.message}`);
    workers.delete(workerId);
    setTimeout(() => spawnWorkerWithSelfHealing(workerId, workers), 1000);
  });

  worker.on("exit", (code) => {
    if (code !== 0) {
      console.error(`[Worker ${workerId}] exited unexpectedly with code ${code}. Respawning...`);
      workers.delete(workerId);
      setTimeout(() => spawnWorkerWithSelfHealing(workerId, workers), 1000);
    }
  });

  workers.set(workerId, worker);
}

async function runSwarmMode() {
  const maxWorkers = Number.parseInt(process.env.MAX_WORKERS || "3", 10);
  const workers = new Map<string, Worker>();

  for (let i = 0; i < maxWorkers; i++) {
    spawnWorkerWithSelfHealing(`w-${i}`, workers);
  }

  console.log(`[SWARM] ${maxWorkers} workers spawned`);

  const shutdown = async () => {
    console.log("[SWARM] Shutting down workers...");
    for (const [id, worker] of workers) {
      try {
        await worker.terminate();
        workers.delete(id);
      } catch {
        // Best effort shutdown.
      }
    }
    await shutdownSwarmSignals();
    process.exit(0);
  };

  process.once("SIGINT", shutdown);
  process.once("SIGTERM", shutdown);
}

async function main() {
  await bootstrap();
  const mode = process.argv[2] || "agent";

  if (mode === "swarm") {
    await runSwarmMode();
    return;
  }

  await runAgentMode();
  await shutdownSwarmSignals();
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
