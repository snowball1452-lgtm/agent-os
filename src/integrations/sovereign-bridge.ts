const MEMORY_API = process.env.SOVEREIGN_MEMORY_URL || "http://localhost:8765";

export interface MemoryWriteResult {
  address: string;
  leaf_hash: string;
  root_hash?: string;
}

export interface MemorySearchResult {
  address: string;
  content: string;
  relevance: number;
  sigma: number;
  modality: string;
  source: string;
  verified: boolean;
  corruption_detected?: boolean;
}

export interface MemoryProof {
  address: string;
  leaf_hash: string;
  root_hash: string;
  valid: boolean;
  failure_reason: string;
}

export async function isHealthy(): Promise<boolean> {
  try {
    const resp = await fetch(`${MEMORY_API}/health`, { method: "GET" });
    return resp.ok;
  } catch {
    return false;
  }
}

export async function saveMemory(content: string, embedding?: number[], sigma = 0.5, modality = "text", source = "agent"): Promise<MemoryWriteResult> {
  const resp = await fetch(`${MEMORY_API}/memory/write`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content, embedding, sigma, modality, source }),
  });
  if (!resp.ok) throw new Error(`Memory write failed: ${resp.status}`);
  return resp.json();
}

export async function search(query: string, queryEmbedding?: number[], topK = 5, querySigma = 1.0): Promise<MemorySearchResult[]> {
  const resp = await fetch(`${MEMORY_API}/memory/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query_text: query, query_embedding: queryEmbedding, top_k: topK, query_sigma: querySigma }),
  });
  if (!resp.ok) throw new Error(`Memory query failed: ${resp.status}`);
  return resp.json();
}

export async function prove(address: string): Promise<MemoryProof> {
  const resp = await fetch(`${MEMORY_API}/memory/prove/${address}`);
  if (!resp.ok) throw new Error(`Memory prove failed: ${resp.status}`);
  return resp.json();
}

export async function verifyAll(): Promise<{ forest_clean: boolean; root_hash?: string }> {
  const resp = await fetch(`${MEMORY_API}/memory/verify`, { method: "POST" });
  if (!resp.ok) throw new Error(`Memory verify failed: ${resp.status}`);
  return resp.json();
}
