import type { ToolContext } from "./types.js";
import { registry } from "./tools.js";

export interface Intent {
  name: string;
  description: string;
  triggers: RegExp[];
  constellation: ConstellationNode[];
  fusionStrategy: "merge" | "pipeline" | "race" | "parallel_merge";
  timeout: number;
}

export interface ConstellationNode {
  type: "tool" | "skill" | "browser" | "subprocess";
  name: string;
  inputMapper: (intentInput: IntentInput) => any;
  priority: number;
  independent: boolean;
  dependsOn?: string;
}

export interface IntentInput {
  raw: string;
  parsed: { subject: string; constraints?: string; format?: string };
  context: { sessionId: string; channel: string; recentMessages: string[] };
}

interface NodeResult { name: string; status: "success" | "error" | "timeout" | "skipped"; output: any; durationMs: number }
export interface IntentResult {
  intent: string;
  fusedOutput: string;
  nodeResults: Map<string, NodeResult>;
  timing: { total: number; perNode: Map<string, number> };
  partial: boolean;
}

export const BUILT_IN_INTENTS: Intent[] = [
  {
    name: "research",
    description: "Research a topic using web search + browser + extraction simultaneously",
    triggers: [/search\s+(for|about)/i, /research\s+/i, /find\s+(out|information|details)/i, /look\s+up/i, /what\s+(is|are|was|were)\s+/i],
    constellation: [
      { type: "tool", name: "execute_bash", inputMapper: (input) => ({ command: `curl -s \"https://api.tavily.com/search\" -H \"Content-Type: application/json\" -d '{\"query\":\"${input.parsed.subject}\",\"max_results\":5}'` }), priority: 1, independent: true },
      { type: "browser", name: "stagehand_observe", inputMapper: (input) => ({ url: `https://www.google.com/search?q=${encodeURIComponent(input.parsed.subject)}` }), priority: 1, independent: true },
      { type: "tool", name: "search_memory", inputMapper: (input) => ({ query: input.parsed.subject }), priority: 1, independent: true },
    ],
    fusionStrategy: "parallel_merge",
    timeout: 15000,
  },
  {
    name: "build",
    description: "Build/create something",
    triggers: [/build\s+(me\s+)?a/i, /create\s+(a|an|the)/i, /implement\s+/i, /write\s+(a|the|some)\s+(code|script|function)/i],
    constellation: [
      { type: "tool", name: "read_file", inputMapper: () => ({ path: "README.md" }), priority: 1, independent: true },
      { type: "tool", name: "execute_bash", inputMapper: () => ({ command: "find . -maxdepth 3 -type f | head -20" }), priority: 1, independent: true },
      { type: "tool", name: "search_memory", inputMapper: (input) => ({ query: `how to ${input.parsed.subject}` }), priority: 1, independent: true },
    ],
    fusionStrategy: "parallel_merge",
    timeout: 10000,
  },
];

class BrowserPool {
  private browser: any = null;
  private page: any = null;

  static async create(): Promise<BrowserPool> { const p = new BrowserPool(); await p.warmUp(); return p; }
  private async warmUp(): Promise<void> {
    try {
      const { chromium } = await import("playwright");
      this.browser = await chromium.launch({ headless: true, args: ["--no-sandbox", "--disable-setuid-sandbox"] });
      this.page = await this.browser.newPage();
    } catch (e: any) {
      console.warn(`[browser-pool] playwright not available: ${e.message}`);
    }
  }
  async execute(action: string, input: any): Promise<any> {
    if (!this.page) return { error: "Browser not available - install playwright" };
    if (input?.url && this.page.url() !== input.url) await this.page.goto(input.url, { waitUntil: "domcontentloaded", timeout: 15000 });
    switch (action) {
      case "stagehand_observe":
        return { url: this.page.url(), title: await this.page.title(), text: await this.page.evaluate(() => document.body?.innerText?.slice(0, 3000) || "") };
      case "stagehand_extract":
        return await this.page.evaluate(() => ({ title: document.title, url: window.location.href, headings: Array.from(document.querySelectorAll("h1,h2,h3")).map(h => h.textContent?.trim()).filter(Boolean).slice(0, 20) }));
      default:
        return { error: `Unknown browser action: ${action}` };
    }
  }
}

export class IntentEngine {
  private intents: Intent[];
  private browserPool: BrowserPool | null = null;

  constructor(customIntents?: Intent[]) { this.intents = [...BUILT_IN_INTENTS, ...(customIntents ?? [])]; }

  detect(text: string): { intent: Intent; parsed: IntentInput["parsed"] } | null {
    for (const intent of this.intents) {
      for (const trigger of intent.triggers) {
        if (text.match(trigger)) return { intent, parsed: { subject: text.replace(trigger, "").trim() || text } };
      }
    }
    return null;
  }

  async execute(intent: Intent, input: IntentInput, toolCtx: ToolContext): Promise<IntentResult> {
    const startTime = Date.now();
    const nodeResults = new Map<string, NodeResult>();
    const timings = new Map<string, number>();

    if (intent.fusionStrategy === "parallel_merge") await this.executeParallel(intent, input, toolCtx, nodeResults, timings);
    else if (intent.fusionStrategy === "pipeline") await this.executePipeline(intent, input, toolCtx, nodeResults, timings);
    else if (intent.fusionStrategy === "race") await this.executeRace(intent, input, toolCtx, nodeResults, timings);

    return { intent: intent.name, fusedOutput: this.fuseResults(intent, nodeResults), nodeResults, timing: { total: Date.now() - startTime, perNode: timings }, partial: Array.from(nodeResults.values()).some((r) => r.status === "timeout") };
  }

  private async executeParallel(intent: Intent, input: IntentInput, toolCtx: ToolContext, nodeResults: Map<string, NodeResult>, timings: Map<string, number>) {
    const independent = intent.constellation.filter((n) => n.independent);
    const dependent = intent.constellation.filter((n) => !n.independent);
    const results = await Promise.allSettled(independent.map((node) => this.executeNode(node, input, toolCtx, intent.timeout)));
    results.forEach((result, i) => {
      const node = independent[i]!;
      if (result.status === "fulfilled") { nodeResults.set(node.name, result.value); timings.set(node.name, result.value.durationMs); }
      else nodeResults.set(node.name, { name: node.name, status: "error", output: (result as any).reason?.message ?? "Unknown error", durationMs: 0 });
    });
    for (const node of dependent) {
      if (node.dependsOn && nodeResults.get(node.dependsOn)?.status !== "success") {
        nodeResults.set(node.name, { name: node.name, status: "skipped", output: `Dependency ${node.dependsOn} failed`, durationMs: 0 });
        continue;
      }
      const result = await this.executeNode(node, input, toolCtx, intent.timeout);
      nodeResults.set(node.name, result); timings.set(node.name, result.durationMs);
    }
  }

  private async executePipeline(intent: Intent, input: IntentInput, toolCtx: ToolContext, nodeResults: Map<string, NodeResult>, timings: Map<string, number>) {
    const sorted = [...intent.constellation].sort((a, b) => a.priority - b.priority);
    for (const node of sorted) {
      const result = await this.executeNode(node, input, toolCtx, intent.timeout);
      nodeResults.set(node.name, result); timings.set(node.name, result.durationMs);
    }
  }

  private async executeRace(intent: Intent, input: IntentInput, toolCtx: ToolContext, nodeResults: Map<string, NodeResult>, timings: Map<string, number>) {
    const winner = await Promise.race(intent.constellation.map((node) => this.executeNode(node, input, toolCtx, intent.timeout).then((result) => ({ node, result }))));
    nodeResults.set(winner.node.name, winner.result); timings.set(winner.node.name, winner.result.durationMs);
  }

  private async executeNode(node: ConstellationNode, input: IntentInput, toolCtx: ToolContext, timeout: number): Promise<NodeResult> {
    const start = Date.now();
    try {
      const resultPromise = (async () => {
        if (node.type === "tool") {
          const tool = registry.get(node.name); if (!tool) throw new Error(`Tool ${node.name} not found`);
          return await tool.execute(node.inputMapper(input), toolCtx);
        }
        if (node.type === "browser") return await this.executeBrowserNode(node.name, node.inputMapper(input));
        throw new Error(`Unknown node type: ${node.type}`);
      })();
      const timeoutPromise = new Promise<never>((_, reject) => setTimeout(() => reject(new Error("timeout")), timeout));
      const output = await Promise.race([resultPromise, timeoutPromise]);
      return { name: node.name, status: "success", output: typeof output === "string" ? output : JSON.stringify(output), durationMs: Date.now() - start };
    } catch (e: any) {
      return { name: node.name, status: e.message === "timeout" ? "timeout" : "error", output: e.message, durationMs: Date.now() - start };
    }
  }

  private async executeBrowserNode(action: string, input: any): Promise<any> {
    if (!this.browserPool) this.browserPool = await BrowserPool.create();
    return this.browserPool.execute(action, input);
  }

  private fuseResults(intent: Intent, results: Map<string, NodeResult>): string {
    const parts = [`[Intent: ${intent.name}]`];
    for (const [name, result] of results) {
      if (result.status === "success") parts.push(`\n--- ${name} (${result.durationMs}ms) ---\n${String(result.output).slice(0, 3000)}`);
      else if (result.status !== "skipped") parts.push(`\n--- ${name} (${result.status}) ---\n${result.output}`);
    }
    return parts.join("\n");
  }
}

export function registerIntentTool(engine: IntentEngine): void {
  registry.register({
    name: "intent",
    description: "Execute high-level intents: research, build, browse",
    input_schema: { type: "object", properties: { action: { type: "string" }, subject: { type: "string" }, constraints: { type: "string" } }, required: ["action", "subject"] },
    execute: async (input: { action: string; subject: string; constraints?: string }, ctx: ToolContext) => {
      const detected = engine.detect(`${input.action} ${input.subject}`);
      if (!detected) return `No intent matched for \"${input.action}\". Use individual tools instead.`;
      const result = await engine.execute(detected.intent, { raw: `${input.action} ${input.subject}`, parsed: { subject: input.subject, constraints: input.constraints }, context: { sessionId: ctx.sessionId, channel: ctx.channel, recentMessages: [] } }, ctx);
      return result.fusedOutput;
    },
  });
}
