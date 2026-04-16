const HIGH_RISK_TOOLS = new Set(["send_email", "deploy", "delete_file", "push_code", "execute_bash", "transfer_funds", "publish"]);

interface WitnessRequest {
  taskId: string;
  tool: string;
  description: string;
  witnessProof: string;
  rootHash: string;
}

export async function checkWitnessGate(
  toolName: string,
  taskId: string,
  description: string,
  memoryApiUrl: string,
  requestApproval: (req: WitnessRequest) => Promise<boolean>,
): Promise<boolean> {
  if (!HIGH_RISK_TOOLS.has(toolName)) return true;

  const resp = await fetch(`${memoryApiUrl}/memory/verify`, { method: "POST" });
  if (!resp.ok) return false;
  const integrity = await resp.json();
  if (!integrity.forest_clean) return false;

  const witnessProof = await generateWitnessHash(taskId, toolName, integrity.root_hash || "");
  return requestApproval({
    taskId,
    tool: toolName,
    description,
    witnessProof: witnessProof.slice(0, 16),
    rootHash: (integrity.root_hash || "").slice(0, 16),
  });
}

async function generateWitnessHash(taskId: string, tool: string, rootHash: string): Promise<string> {
  const data = new TextEncoder().encode(`${taskId}:${tool}:${rootHash}:${Date.now()}`);
  const hash = await crypto.subtle.digest("SHA-256", data);
  return Array.from(new Uint8Array(hash)).map((b) => b.toString(16).padStart(2, "0")).join("");
}
