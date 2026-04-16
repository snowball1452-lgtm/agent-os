/**
 * model-router.ts — TypeScript client for the Python model routing API.
 *
 * Calls the backend provider/model endpoints exposed by pythonserver.py.
 */

const BACKEND_URL = process.env.SOVEREIGN_MEMORY_URL || "http://localhost:8765";

// ── Types ──────────────────────────────────────────────────────────────

export interface ProviderInfo {
  id: string;
  name: string;
  base_url: string;
  is_local: boolean;
  require_api_key: boolean;
  support_model_discovery: boolean;
  chat_model_class: string;
  model_count: number;
}

export interface ModelInfo {
  id: string;
  name: string;
  provider_id: string;
  supports_multimodal: boolean;
  supports_image: boolean;
  supports_video: boolean;
  context_window: number;
  cost_per_1k_tokens: number;
}

export interface ModelRouting {
  provider_id: string;
  model_id: string;
  base_url: string;
  api_key: string;
  chat_model_class: string;
}

// ── API helpers ────────────────────────────────────────────────────────

async function apiGet<T>(path: string): Promise<T> {
  const resp = await fetch(`${BACKEND_URL}${path}`);
  if (!resp.ok) {
    const body = await resp.text().catch(() => "");
    throw new Error(`GET ${path} failed (${resp.status}): ${body}`);
  }
  return resp.json() as Promise<T>;
}

async function apiPost<T>(path: string, body: Record<string, unknown> = {}): Promise<T> {
  const resp = await fetch(`${BACKEND_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!resp.ok) {
    const text = await resp.text().catch(() => "");
    throw new Error(`POST ${path} failed (${resp.status}): ${text}`);
  }
  return resp.json() as Promise<T>;
}

// ── Exported functions ─────────────────────────────────────────────────

/**
 * List all registered providers.
 */
export async function listProviders(): Promise<ProviderInfo[]> {
  const data = await apiGet<{ providers: ProviderInfo[] }>("/providers");
  return data.providers;
}

/**
 * List all available models across all providers.
 */
export async function listModels(): Promise<ModelInfo[]> {
  const data = await apiGet<{ models: ModelInfo[] }>("/models");
  return data.models;
}

/**
 * List models for a specific provider.
 */
export async function listProviderModels(providerId: string): Promise<ModelInfo[]> {
  const data = await apiGet<{ provider_id: string; models: ModelInfo[] }>(
    `/providers/${encodeURIComponent(providerId)}/models`
  );
  return data.models;
}

/**
 * Trigger model discovery across all providers.
 * Returns a map of provider_id → number of models discovered.
 */
export async function discoverModels(): Promise<{ discovered: Record<string, number>; total_models: number }> {
  return apiPost("/providers/discover");
}

/**
 * Given a task type, return the recommended provider + model combo.
 */
export async function routeModel(
  taskType: string,
  budget: number = 0
): Promise<ModelRouting> {
  const data = await apiPost<{ routing: ModelRouting; task_type: string }>("/models/route", {
    task_type: taskType,
    budget,
  });
  return data.routing;
}
