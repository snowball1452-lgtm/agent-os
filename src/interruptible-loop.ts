import Anthropic from "@anthropic-ai/sdk";
import { registry } from "./tools.js";
import { buildSystemPrompt } from "./prompt.js";
import type { Session, ToolDef, ToolContext, ContentBlock } from "./types.js";

export interface Checkpoint { id: string; step: number; phase: "pre_llm" | "post_llm" | "pre_tool" | "post_tool" | "complete"; messages: any[]; pendingToolCalls: any[]; completedToolResults: any[]; timestamp: number; metadata: Record<string, unknown> }
export interface InterruptSignal { type: "user_message" | "cancel" | "redirect" | "timeout"; payload?: string; timestamp: number }

export interface InterruptibleLoopOpts {
  session: Session;
  model: string;
  workspaceDir: string;
  sendToChannel: (text: string) => Promise<void>;
  onStatusChange: (status: Session["status"], detail?: string) => void;
  onCheckpoint: (checkpoint: Checkpoint) => void;
  searchMemory: (query: string) => Array<{ content: string }>;
  saveMemory: (content: string) => void;
  spawnSubagent: (task: string) => Promise<string>;
  interruptChannel: ReturnType<typeof createInterruptChannel>;
  resumeFrom?: Checkpoint;
}

export async function runInterruptibleLoop(opts: InterruptibleLoopOpts): Promise<Session> {
  const { session, model, workspaceDir, sendToChannel, onStatusChange, onCheckpoint, searchMemory, saveMemory, spawnSubagent, interruptChannel, resumeFrom } = opts;
  const tools = registry.forDepth(session.depth);
  const toolMap = new Map(tools.map((t) => [t.name, t]));

  const toolCtx: ToolContext = { sessionId: session.id, workspaceDir, channel: session.channel, sendMessage: sendToChannel, spawnSubagent };
  const lastUserText = getLastUserText(session.messages);
  const relevantMemories = lastUserText ? searchMemory(lastUserText).map((m) => m.content) : [];

  const systemPrompt = buildSystemPrompt({ workspaceDir, depth: session.depth, skills: [], memories: relevantMemories });

  const MAX_ITERATIONS = 50;
  let step = resumeFrom?.step ?? 0;
  while (step < MAX_ITERATIONS) {
    step++;
    const interrupt = interruptChannel.shift();
    if (interrupt) return handleInterrupt(interrupt, session, step, { messages: session.messages, pendingToolCalls: [], completedToolResults: [], onCheckpoint, sendToChannel, onStatusChange });

    onStatusChange("thinking");
    onCheckpoint(makeCheckpoint(step, "pre_llm", session.messages, [], []));

    const anthropic = new Anthropic({ apiKey: process.env.ANTHROPIC_API_KEY });
    const response = await anthropic.messages.create({ model, max_tokens: 8192, system: systemPrompt, messages: toAnthropicMessages(session.messages), tools: toAnthropicTools(tools) });

    session.messages.push({ role: "assistant", content: response.content as ContentBlock[], timestamp: Date.now() });
    onCheckpoint(makeCheckpoint(step, "post_llm", session.messages, [], []));

    const toolUseBlocks = response.content.filter((block): block is Anthropic.ToolUseBlock => block.type === "tool_use");
    if (toolUseBlocks.length === 0) break;

    onStatusChange("tool_exec");
    const toolResults: ContentBlock[] = [];

    for (const block of toolUseBlocks) {
      const tool = toolMap.get(block.name);
      if (!tool) {
        toolResults.push({ type: "tool_result", tool_use_id: block.id, content: `Error: tool \"${block.name}\" not found`, is_error: true });
        continue;
      }
      try {
        const result = await tool.execute(block.input, toolCtx);
        toolResults.push({ type: "tool_result", tool_use_id: block.id, content: result });
      } catch (e: any) {
        toolResults.push({ type: "tool_result", tool_use_id: block.id, content: `Error: ${e.message}`, is_error: true });
      }
    }

    session.messages.push({ role: "user", content: toolResults, timestamp: Date.now() });
    saveMemory(JSON.stringify(toolResults).slice(0, 2000));
  }

  session.lastActiveAt = Date.now();
  onStatusChange("idle");
  onCheckpoint(makeCheckpoint(step, "complete", session.messages, [], []));
  return session;
}

async function handleInterrupt(signal: InterruptSignal, session: Session, step: number, ctx: { messages: any[]; pendingToolCalls: any[]; completedToolResults: any[]; onCheckpoint: (cp: Checkpoint) => void; sendToChannel: (text: string) => Promise<void>; onStatusChange: (status: Session["status"], detail?: string) => void }): Promise<Session> {
  const checkpoint = makeCheckpoint(step, "pre_llm", ctx.messages, ctx.pendingToolCalls, ctx.completedToolResults);
  ctx.onCheckpoint(checkpoint);
  if (signal.type === "cancel") await ctx.sendToChannel("[Cancelled. Your progress has been saved.]");
  if (signal.type === "timeout") await ctx.sendToChannel("[Session timed out. State saved - send a message to resume.]");
  if (signal.type === "user_message" || signal.type === "redirect") session.messages.push({ role: "user", content: signal.payload ?? "[interrupt]", timestamp: signal.timestamp });
  ctx.onStatusChange("idle");
  session.lastActiveAt = Date.now();
  session.metadata.lastCheckpoint = checkpoint;
  return session;
}

export function createInterruptChannel() {
  const queue: InterruptSignal[] = [];
  const waiters: Array<(signal: InterruptSignal) => void> = [];
  return {
    push(signal: InterruptSignal) { const waiter = waiters.shift(); if (waiter) waiter(signal); else queue.push(signal); },
    shift(): InterruptSignal | null { return queue.shift() ?? null; },
    pending() { return queue.length > 0; },
    async next() { if (queue.length > 0) return { value: queue.shift()!, done: false }; return new Promise<IteratorResult<InterruptSignal>>((resolve) => waiters.push((signal) => resolve({ value: signal, done: false }))); },
    [Symbol.asyncIterator]() { return this; },
  };
}

function makeCheckpoint(step: number, phase: Checkpoint["phase"], messages: any[], pendingToolCalls: any[], completedToolResults: any[]): Checkpoint {
  return { id: `cp_${step}_${phase}_${Date.now()}`, step, phase, messages: messages.map((m) => ({ ...m })), pendingToolCalls: [...pendingToolCalls], completedToolResults: [...completedToolResults], timestamp: Date.now(), metadata: {} };
}
function getLastUserText(messages: any[]): string { const last = [...messages].reverse().find((m) => m.role === "user"); return typeof last?.content === "string" ? last.content : ""; }
function toAnthropicMessages(messages: any[]): Anthropic.MessageParam[] { return messages.map((m) => ({ role: m.role, content: m.content })); }
function toAnthropicTools(tools: ToolDef[]): Anthropic.Tool[] { return tools.map((t) => ({ name: t.name, description: t.description, input_schema: t.input_schema as Anthropic.Tool.InputSchema })); }
