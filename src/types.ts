export interface ToolDef {
  name: string;
  description: string;
  input_schema: {
    type: "object";
    properties: Record<string, any>;
    required: string[];
  };
  execute: (input: any, ctx: ToolContext) => Promise<string>;
}

export interface ToolContext {
  sessionId: string;
  workspaceDir: string;
  channel: string;
  sendMessage: (text: string) => Promise<void>;
  spawnSubagent: (task: string) => Promise<string>;
}

export interface Session {
  id: string;
  channel: string;
  peerId: string;
  depth: SessionDepth;
  messages: Message[];
  status: "idle" | "thinking" | "tool_exec" | "interrupted";
  createdAt: number;
  lastActiveAt: number;
  metadata: Record<string, unknown>;
}

export type SessionDepth = "shallow" | "deep";

export interface Message {
  role: "user" | "assistant";
  content: string | ContentBlock[];
  timestamp: number;
}

export type ContentBlock =
  | { type: "text"; text: string }
  | { type: "tool_use"; id: string; name: string; input: any }
  | { type: "tool_result"; tool_use_id: string; content: string; is_error?: boolean };

export interface Skill {
  name: string;
  description: string;
  content: string;
  path: string;
}
