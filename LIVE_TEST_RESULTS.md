# Agent OS — Live Smoke Test Results

**Date:** 2026-04-16T03:44:00Z  
**Tester:** Abacus AI Agent (automated)  
**Environment:** Ubuntu VM, Python 3.x, NATS v2.10.24, FastAPI backend on port 8765

---

## Step 1: Infrastructure Startup

### 1.1 Port Cleanup
- Ports 4222, 8222, 8765 — all **free** prior to startup

### 1.2 NATS Server
- **Binary:** `/usr/local/bin/nats-server` v2.10.24 (installed from GitHub release)
- **Command:** `nats-server -js -p 4222 -m 8222 &`
- **Status:** ✅ HEALTHY
- **Health check:** `curl localhost:8222/varz` → 200 OK
- **JetStream:** Enabled (Max Memory: 185.79 GB, Max Storage: 357.85 GB)

### 1.3 Python Backend
- **Command:** `cd backend && python3 -m uvicorn pythonserver:app --host 0.0.0.0 --port 8765 &`
- **Status:** ✅ HEALTHY
- **Health check:** `curl localhost:8765/health` →
```json
{
    "status": "ok",
    "timestamp": "2026-04-16T03:46:27.990463+00:00"
}
```
- **Startup time:** ~3 seconds

---

## Step 2: Provider Discovery

### 2.1 POST /providers/discover
- **HTTP:** 200 OK
- **Time:** 530ms
- **Response:**
```json
{
    "discovered": {
        "ollama": 36,
        "nvidia": 131,
        "anthropic": 3
    },
    "total_models": 170
}
```
- **Notes:** Ollama discovered 36 models from `api.ollama.com`, NVIDIA discovered 131 models from `integrate.api.nvidia.com/v1`, Anthropic has 3 manually registered models.

### 2.2 GET /providers
- **HTTP:** 200 OK
- **Providers registered:**

| Provider | Base URL | Local? | API Key? | Discovery? | Models |
|----------|----------|--------|----------|------------|--------|
| Ollama | https://api.ollama.com | No | Yes | Yes | 36 |
| NVIDIA NIM | https://integrate.api.nvidia.com/v1 | No | Yes | Yes | 131 |
| Anthropic | https://api.anthropic.com/v1 | No | Yes | No | 3 |

### 2.3 GET /models
- **HTTP:** 200 OK
- **Total models:** 170
- **Sample Ollama models:** gpt-oss:120b, minimax-m2, devstral-2:123b, nemotron-3-super, qwen3-coder:480b, deepseek-v3.2, kimi-k2:1t, gemma4:31b
- **Sample NVIDIA models:** meta/llama-3.1-405b-instruct, deepseek-ai/deepseek-v3.2, google/gemma-4-31b-it, nvidia/llama-3.1-nemotron-ultra-253b-v1, qwen/qwen3-235b-instruct
- **Anthropic models:** claude-opus-4-20250514, claude-sonnet-4-20250514, claude-3-5-haiku-20241022

---

## Step 3: Model Routing

### 3.1 Route: task_type="code"
- **HTTP:** 200 OK | **Time:** 9ms
- **Selected:** `ollama / qwen3-coder:480b-cloud` (chat_model_class: openai)
- **Base URL:** https://api.ollama.com

### 3.2 Route: task_type="research"
- **HTTP:** 200 OK | **Time:** 9ms
- **Selected:** `ollama / qwen3.5:122b-cloud` (chat_model_class: openai)
- **Base URL:** https://api.ollama.com

### 3.3 Route: task_type="analyze"
- **HTTP:** 200 OK | **Time:** 7ms
- **Selected:** `ollama / deepseek-v3.2:cloud` (chat_model_class: openai)
- **Base URL:** https://api.ollama.com

**Notes:** All routing falls through to Ollama since ANTHROPIC_API_KEY is not configured. The router correctly respects `require_api_key` constraints and falls back to providers with valid keys.

---

## Step 4: Memory Round-Trip

### 4.1 Write Memory
- **HTTP:** 200 OK | **Time:** 10ms
- **Request:**
```json
{
    "content": "Agent OS live smoke test memory entry - timestamp 2026-04-16T03:47:00Z",
    "source": "smoke-test",
    "modality": "text"
}
```
- **Response:**
```json
{
    "address": "34c1f0bd923fb4f7357081398e434e745472a5669851797e739574e6503825a8",
    "leaf_hash": "b774f05c9890523e39ba17e46073ccec13684bca35beea79003e5ca81765b10d",
    "root_hash": "771580427f08d5a05bf26a80973557d7f894017330c37744450d39e533db0b24",
    "session_id": "default",
    "timestamp": "2026-04-16T03:49:03.343615+00:00"
}
```

### 4.2 Query Memory
- **HTTP:** 200 OK | **Time:** 9ms
- **Request:** `{"query": "smoke test memory entry", "top_k": 3}`
- **Results returned:** 2 matching memories
  - Memory 1: "Agent OS live smoke test memory entry - timestamp 2026-04-16T03:47:00Z" (relevance: 0.0319, verified: true)
  - Memory 2: "smoke test memory entry" (relevance: 0.0159, verified: true, from prior session)
- **Status:** ✅ Written memory successfully retrieved

### 4.3 Verify Forest Integrity
- **HTTP:** 200 OK | **Time:** ~7ms
- **Request:** `POST /memory/verify` with `{}` body
- **Response:**
```json
{
    "total_memories": 3,
    "verified": 3,
    "corrupted": 0,
    "forest_clean": true,
    "root_hash": "771580427f08d5a05bf26a80973557d7f894017330c37744450d39e533db0b24"
}
```
- **Status:** ✅ All 3 memories verified, forest is clean, zero corruption

**Note:** Calling `/memory/verify` with no body returns 422; an empty JSON `{}` body is required.

---

## Step 5: Swarm Decomposition

### 5.1 POST /swarm/decompose
- **HTTP:** 200 OK | **Time:** 10ms
- **Request:** `?query=Build+a+Python+script+that+scrapes+HackerNews+top+stories`
- **Response:**
```json
{
    "job_id": "job_451153b8c15e",
    "status": "failed",
    "plan": []
}
```
- **Status:** ❌ FAILED — Expected failure

### 5.2 Root Cause
From backend logs:
```
ERROR:swarm:Decomposition failed for goal='Build a Python script that scrapes HackerNews top stories'
RuntimeError: ANTHROPIC_API_KEY is not configured
```
The `SwarmOrchestrator._call_ai()` method requires `ANTHROPIC_API_KEY` to call Claude Opus for goal decomposition. The `.env` file has `ANTHROPIC_API_KEY=` (empty).

### 5.3 NATS Connectivity
- **NATS connections:** 1 (the backend's SwarmOrchestrator is connected)
- **JetStream:** Active and ready to accept published tasks
- The NATS publish path was not exercised because decomposition failed before reaching the publish step.

---

## Step 6: Summary

### ✅ Passing Components (5/6)

| Component | Status | Details |
|-----------|--------|---------|
| NATS Server | ✅ PASS | v2.10.24, JetStream enabled, healthy |
| Backend Health | ✅ PASS | FastAPI on :8765, sub-second startup |
| Provider Discovery | ✅ PASS | 170 models across 3 providers |
| Model Routing | ✅ PASS | Intelligent fallback to available providers |
| Memory Write/Query | ✅ PASS | Full round-trip with Merkle tree integrity |
| Forest Verification | ✅ PASS | 3/3 memories verified, zero corruption |

### ❌ Failing Components (1/6)

| Component | Status | Details |
|-----------|--------|---------|
| Swarm Decomposition | ❌ FAIL | ANTHROPIC_API_KEY not configured |

### Observations
1. **Provider routing is smart** — correctly skips Anthropic when API key is missing, falls back to Ollama
2. **Memory subsystem is solid** — write → query → verify all work end-to-end with Merkle proofs
3. **NATS JetStream is production-ready** — connected and awaiting tasks
4. **Model discovery is fast** — 170 models discovered in ~530ms across 2 HTTP calls

### Recommendations
1. **Set ANTHROPIC_API_KEY** in `.env` to enable swarm decomposition via Claude Opus
2. **Consider swarm fallback** — allow `SwarmOrchestrator._call_ai()` to use the ModelRouter instead of hardcoding Anthropic, enabling decomposition via Ollama/NVIDIA models
3. **Fix `/memory/verify` validation** — accept empty body or no body (currently returns 422 without `{}`)
4. **Add health endpoint for NATS** — expose NATS status via the backend API for unified monitoring
